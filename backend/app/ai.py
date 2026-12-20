"""AI layer: research note, stock Q&A chat, document reader, bull-vs-bear
debate and a Top Picks explainer.

Providers (switch in the app's ⚙️ Settings, or in backend/.env):
  * claude  — Anthropic Messages API      (needs ANTHROPIC_API_KEY)
  * openai  — OpenAI Chat Completions API (needs OPENAI_API_KEY)
  * gemini  — Google Gemini API           (needs GEMINI_API_KEY; has a free tier)
  * nvidia  — NVIDIA NIM (OpenAI-compatible, needs NVIDIA_API_KEY)
  * groq    — Groq (OpenAI-compatible, needs GROQ_API_KEY)
  * grok    — xAI Grok (OpenAI-compatible, needs XAI_API_KEY; paid, OFF by default)
  * ollama  — local models via Ollama      (free, runs on your laptop)
  * demo    — offline canned answers, for testing the screens

Provider fallback: the chosen provider answers first; on quota /
rate-limit / auth / connection / timeout / 5xx errors the next configured
provider is tried in the order Gemini -> NVIDIA -> Groq -> Claude ->
OpenAI -> Grok (only when explicitly enabled) -> Ollama (only when
enabled as a fallback) — every configured provider is in the chain,
free/cheap ones first, so a Gemini timeout can still fall back to a
configured Claude key. Demo is
never used as a silent fallback for a real provider. Per-provider daily
call caps (0 = no cap, Grok defaults to a small cap) skip exhausted
providers. The provider that actually answered is reported in labels.

Every prompt sends only EquityLens's own data for that stock (scores, flags,
financial tables, forensics, valuation, technicals, documents). The model is
told to stay inside that data and say when something isn't in it.
"""
from __future__ import annotations

import contextvars
import io
import json
import os
import re
import threading
import time
from typing import Optional

import requests

from . import accounts, config, store, vault

SETTINGS_FILE = config.DATA_DIR / "ai_settings.json"


def _env_bool(name: str, default: bool = False) -> bool:
    v = os.getenv(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    try:
        return max(0, int(os.getenv(name, "") or default))
    except ValueError:
        return default


DEFAULTS = {
    "provider": os.getenv("EQL_AI_PROVIDER", "demo" if config.DEMO else "claude"),
    "claude_model": os.getenv("EQL_CLAUDE_MODEL", "claude-sonnet-5-5"),
    "openai_model": os.getenv("EQL_OPENAI_MODEL", "gpt-5.6-terra"),
    "gemini_model": os.getenv("EQL_GEMINI_MODEL", "gemini-3.8-flash"),
    "nvidia_model": os.getenv("EQL_NVIDIA_MODEL", "meta/llama-3.3-70b-instruct"),
    "groq_model": os.getenv("EQL_GROQ_MODEL", "llama-3.3-70b-versatile"),
    "grok_model": os.getenv("EQL_GROK_MODEL", "grok-4"),
    "ollama_model": os.getenv("EQL_OLLAMA_MODEL", "llama3.1:8b"),
    "ollama_url": os.getenv("EQL_OLLAMA_URL", "http://localhost:11434"),
    "anthropic_api_key": os.getenv("ANTHROPIC_API_KEY", ""),
    "openai_api_key": os.getenv("OPENAI_API_KEY", ""),
    "gemini_api_key": os.getenv("GEMINI_API_KEY", ""),
    "nvidia_api_key": os.getenv("NVIDIA_API_KEY", ""),
    "groq_api_key": os.getenv("GROQ_API_KEY", ""),
    "xai_api_key": os.getenv("XAI_API_KEY", ""),
    "fallback_enabled": _env_bool("EQL_AI_FALLBACK", True),
    "grok_enabled": _env_bool("EQL_GROK_ENABLED", False),          # paid: explicit opt-in only
    "ollama_fallback_enabled": _env_bool("EQL_OLLAMA_FALLBACK", False),
    # Per-provider daily call caps (in-memory counters); 0 = no cap. Grok is paid, so it starts capped.
    "claude_daily_cap": _env_int("EQL_CLAUDE_DAILY_CAP", 0),
    "openai_daily_cap": _env_int("EQL_OPENAI_DAILY_CAP", 0),
    "gemini_daily_cap": _env_int("EQL_GEMINI_DAILY_CAP", 0),
    "nvidia_daily_cap": _env_int("EQL_NVIDIA_DAILY_CAP", 0),
    "groq_daily_cap": _env_int("EQL_GROQ_DAILY_CAP", 0),
    "grok_daily_cap": _env_int("EQL_GROK_DAILY_CAP", 20),
    "ollama_daily_cap": _env_int("EQL_OLLAMA_DAILY_CAP", 0),
    "max_tokens": _env_int("EQL_AI_MAX_TOKENS", 2500) or 2500,
}
SECRET_KEYS = ("anthropic_api_key", "openai_api_key", "gemini_api_key", "nvidia_api_key", "groq_api_key", "xai_api_key")
BOOL_KEYS = ("fallback_enabled", "grok_enabled", "ollama_fallback_enabled")
INT_KEYS = tuple(k for k in DEFAULTS if k.endswith("_daily_cap")) + ("max_tokens",)
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"

PROVIDERS = ("claude", "openai", "gemini", "nvidia", "groq", "grok", "ollama", "demo")
PROVIDER_LABELS = {"claude": "Claude", "openai": "OpenAI", "gemini": "Gemini", "nvidia": "NVIDIA",
                   "groq": "Groq", "grok": "Grok (xAI)", "ollama": "Ollama", "demo": "Demo (offline)"}
PROVIDER_KEY = {"claude": "anthropic_api_key", "openai": "openai_api_key", "gemini": "gemini_api_key",
                "nvidia": "nvidia_api_key", "groq": "groq_api_key", "grok": "xai_api_key"}
PROVIDER_MODEL = {"claude": "claude_model", "openai": "openai_model", "gemini": "gemini_model",
                  "nvidia": "nvidia_model", "groq": "groq_model", "grok": "grok_model", "ollama": "ollama_model"}
# OpenAI-compatible chat-completions endpoints (OpenAI itself keeps max_completion_tokens).
OPENAI_COMPAT = {"nvidia": "https://integrate.api.nvidia.com/v1/chat/completions",
                 "groq": "https://api.groq.com/openai/v1/chat/completions",
                 "grok": "https://api.x.ai/v1/chat/completions"}
FALLBACK_ORDER = ("gemini", "nvidia", "groq", "claude", "openai", "grok", "ollama")
# Streaming read timeout (seconds of silence before giving up on a provider and
# falling back). Non-streaming complete() keeps a generous 180s; Ollama keeps 600s (local, slow first token).
STREAM_TIMEOUT = 60


class AIError(Exception):
    """status: HTTP status when known. retryable: another provider may succeed (quota/auth/5xx/connection...)."""

    def __init__(self, message: str, status: Optional[int] = None, retryable: Optional[bool] = None):
        super().__init__(message)
        self.status = status
        self.retryable = (status in (401, 403, 404, 408, 429) or (status is not None and status >= 500)) if retryable is None else retryable


# ------------------------------------------------------------------ settings
def _coerce(s: dict) -> dict:
    """Fill defaults and normalise types (settings arrive from JSON, env and the Settings UI)."""
    out = dict(DEFAULTS)
    out.update({k: v for k, v in (s or {}).items() if k in DEFAULTS and v is not None})
    for k in BOOL_KEYS:
        out[k] = out[k] if isinstance(out[k], bool) else str(out[k]).strip().lower() in ("1", "true", "yes", "on")
    for k in INT_KEYS:
        try:
            out[k] = max(0, int(float(out[k])))
        except (TypeError, ValueError):
            out[k] = DEFAULTS[k]
    if out["provider"] not in PROVIDERS:
        out["provider"] = DEFAULTS["provider"] if DEFAULTS["provider"] in PROVIDERS else "demo"
    for k, v in out.items():
        if isinstance(v, str):
            out[k] = v.strip()
    return out


def _member() -> Optional[dict]:
    """A signed-in person who isn't the owner: they bring their own AI key and never see the owner's."""
    u = accounts.current()
    return u if u and not accounts.is_owner(u) else None


def load_settings() -> dict:
    if m := _member():
        s = {k: ("" if k in SECRET_KEYS else v) for k, v in DEFAULTS.items()}
        raw = accounts.get_data(m["id"], "ai_settings") or {}
        s.update({k: v for k, v in raw.items() if k in DEFAULTS and v is not None and v != ""})
        s["ollama_url"] = DEFAULTS["ollama_url"]          # members can't point the server at other addresses
        return _coerce(vault.decrypt_fields(s, SECRET_KEYS))
    s = dict(DEFAULTS)
    if SETTINGS_FILE.exists():
        try:
            s.update({k: v for k, v in json.loads(SETTINGS_FILE.read_text(encoding="utf-8")).items()
                      if k in DEFAULTS and v is not None and v != ""})
        except (OSError, json.JSONDecodeError):
            pass
    return _coerce(vault.decrypt_fields(s, SECRET_KEYS))


def save_settings(new: dict) -> dict:
    if m := _member():
        cur = vault.decrypt_fields(accounts.get_data(m["id"], "ai_settings") or {}, SECRET_KEYS)
        for k in DEFAULTS:
            if k in new and k != "ollama_url" and not (k == "provider" and new[k] not in PROVIDERS):
                v = new[k]
                if k in SECRET_KEYS and (v is None or "•" in str(v)):
                    continue
                cur[k] = v
        accounts.put_data(m["id"], "ai_settings", vault.encrypt_fields(cur, SECRET_KEYS))
        return public_settings()
    cur = {}
    if SETTINGS_FILE.exists():
        try:
            cur = vault.decrypt_fields(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")), SECRET_KEYS)
        except (OSError, json.JSONDecodeError):
            cur = {}
    for k in DEFAULTS:
        if k in new and not (k == "provider" and new[k] not in PROVIDERS):
            v = new[k]
            if k in SECRET_KEYS and (v is None or "•" in str(v)):
                continue  # masked value sent back unchanged: keep the stored key
            cur[k] = v
    SETTINGS_FILE.write_text(json.dumps(vault.encrypt_fields(cur, SECRET_KEYS), indent=2), encoding="utf-8")
    return public_settings()


def _mask(k: str) -> str:
    return (k[:7] + "•" * 8 + k[-4:]) if k and len(k) > 14 else ("•" * 8 if k else "")


def public_settings() -> dict:
    s = load_settings()
    out = {k: v for k, v in s.items() if k not in SECRET_KEYS}
    out.update({k: _mask(s[k]) for k in SECRET_KEYS})
    out["ready"] = _ready(s)
    out["providers_ready"] = {p: provider_ready(s, p) for p in PROVIDERS}
    out["fallback_chain"] = provider_chain(s)[1:]        # who would be tried after the chosen provider
    return out


def provider_ready(s: dict, p: str) -> bool:
    """Configured enough to try. Grok needs its explicit opt-in; Ollama-as-fallback needs its toggle
    (its URL/model defaults exist for everyone, so presence alone does not mean it is running)."""
    s = _coerce(s)
    if p == "demo":
        return True
    if p == "ollama":
        return bool(s["ollama_url"] and s["ollama_model"]) and (s["provider"] == "ollama" or s["ollama_fallback_enabled"])
    if p == "grok":
        return bool(s["grok_enabled"] and s["xai_api_key"])
    key = PROVIDER_KEY.get(p)
    return bool(key and s.get(key))


def provider_chain(s: dict) -> list:
    """[chosen provider, *fallbacks] — ready providers only, deduped. Demo never falls back or is fallen back to."""
    s = _coerce(s)
    primary = s["provider"]
    if primary == "demo":
        return ["demo"]
    chain = [primary] if provider_ready(s, primary) else []
    if s["fallback_enabled"]:
        chain += [p for p in FALLBACK_ORDER if p != primary and provider_ready(s, p)]
    return chain


def _ready(s: dict) -> bool:
    return bool(provider_chain(s))


def model_label(s: Optional[dict] = None, provider: Optional[str] = None) -> str:
    s = _coerce(s or load_settings())
    p = provider or s["provider"]
    if p == "demo":
        return "Demo (offline)"
    model = s.get(PROVIDER_MODEL.get(p, ""), "")
    return f"{PROVIDER_LABELS.get(p, p)} · {model}" if model else PROVIDER_LABELS.get(p, p)


_last_meta: contextvars.ContextVar = contextvars.ContextVar("eql_ai_last_meta", default=None)


def answered_label(s: Optional[dict] = None) -> str:
    """Label of the provider that actually answered last in this context (falls back to the chosen one)."""
    meta = _last_meta.get()
    return meta["label"] if meta and meta.get("label") else model_label(s)


def last_meta() -> Optional[dict]:
    return _last_meta.get()


# ------------------------------------------------------------------ providers
_budget_lock = threading.Lock()
_budget_counts: dict = {}          # (day, who, provider) -> calls today (in-memory; resets on restart)


def _budget_who() -> str:
    try:
        u = accounts.current()
    except Exception:  # noqa: BLE001
        u = None
    return str(u["id"]) if u and u.get("id") else "owner"


def _budget_take(s: dict, provider: str) -> bool:
    """Count one call against the provider's daily cap. False = cap reached, skip this provider."""
    cap = int(s.get(f"{provider}_daily_cap") or 0)
    if cap <= 0:
        return True
    key = (time.strftime("%Y-%m-%d"), _budget_who(), provider)
    with _budget_lock:
        if _budget_counts.get(key, 0) >= cap:
            return False
        _budget_counts[key] = _budget_counts.get(key, 0) + 1
        return True


def budget_used(provider: str) -> int:
    return _budget_counts.get((time.strftime("%Y-%m-%d"), _budget_who(), provider), 0)


def _complete_one(p: str, system: str, messages: list[dict], mt: int, s: dict) -> str:
    """One provider, no fallback. Raises AIError (retryable flags say whether fallback may help)."""
    try:
        if p == "claude":
            r = requests.post("https://api.anthropic.com/v1/messages", timeout=180, headers={
                "x-api-key": s["anthropic_api_key"], "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": s["claude_model"], "max_tokens": mt, "system": system, "messages": messages})
            _raise(r, "Claude")
            text = "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text").strip()
        elif p == "openai":
            r = requests.post("https://api.openai.com/v1/chat/completions", timeout=180, headers={
                "Authorization": f"Bearer {s['openai_api_key']}", "Content-Type": "application/json"},
                json={"model": s["openai_model"], "max_completion_tokens": mt,
                      "messages": [{"role": "system", "content": system}] + messages})
            _raise(r, "OpenAI")
            text = (r.json()["choices"][0]["message"].get("content") or "").strip()
        elif p in OPENAI_COMPAT:
            r = requests.post(OPENAI_COMPAT[p], timeout=180, headers={
                "Authorization": f"Bearer {s[PROVIDER_KEY[p]]}", "Content-Type": "application/json"},
                json={"model": s[PROVIDER_MODEL[p]], "max_tokens": mt,
                      "messages": [{"role": "system", "content": system}] + messages})
            _raise(r, PROVIDER_LABELS[p])
            text = (r.json()["choices"][0]["message"].get("content") or "").strip()
        elif p == "gemini":
            contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in messages]
            r = requests.post(f"{GEMINI_BASE}/models/{s['gemini_model']}:generateContent", timeout=180,
                              headers={"x-goog-api-key": s["gemini_api_key"], "Content-Type": "application/json"},
                              json={"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
                                    "generationConfig": {"maxOutputTokens": mt + 8000}})
            _raise(r, "Gemini")
            body = r.json()
            cands = body.get("candidates") or []
            if not cands:
                reason = (body.get("promptFeedback") or {}).get("blockReason", "no answer returned")
                raise AIError(f"Gemini returned no answer ({reason}).")
            text = "".join(pt.get("text", "") for pt in (cands[0].get("content") or {}).get("parts", [])).strip()
        elif p == "ollama":
            r = requests.post(s["ollama_url"].rstrip("/") + "/api/chat", timeout=600,
                              json={"model": s["ollama_model"], "stream": False, "options": {"num_predict": mt},
                                    "messages": [{"role": "system", "content": system}] + messages})
            _raise(r, "Ollama")
            text = (r.json().get("message") or {}).get("content", "").strip()
        elif p == "demo":
            return _demo_answer(system, messages)
        else:
            raise AIError(f"Unknown provider '{p}'")
    except requests.ConnectionError as e:
        hint = " Is Ollama running? Start it with `ollama serve`." if p == "ollama" else ""
        raise AIError(f"Can't reach {p}.{hint} ({e.__class__.__name__})", retryable=True) from e
    except requests.Timeout as e:
        raise AIError(f"{p} took too long to answer. Try again or use a smaller model.", retryable=True) from e
    if not text:
        raise AIError(f"{PROVIDER_LABELS.get(p, p)} returned an empty answer.", retryable=True)
    return text


def complete_with_meta(system: str, messages: list[dict], max_tokens: Optional[int] = None,
                       s: Optional[dict] = None, provider: Optional[str] = None) -> dict:
    """complete() plus who answered: {text, provider, model, label, warnings, tried}.
    provider= forces one provider (deep-mode second opinion); otherwise the fallback chain runs."""
    s = _coerce(s or load_settings())
    mt = max_tokens or s["max_tokens"]
    chain = [provider] if provider else provider_chain(s)
    if not chain or (provider and not provider_ready(s, provider)):
        raise AIError(f"No API key set for {provider or s['provider']}. Open ⚙️ Settings → AI and add it "
                      "(or add another provider key in Settings → AI for fallback).")
    warnings, errors = [], []
    for i, p in enumerate(chain):
        if p != "demo" and not _budget_take(s, p):
            warnings.append(f"{PROVIDER_LABELS[p]} skipped: daily cap of {s[f'{p}_daily_cap']} calls reached.")
            continue
        try:
            text = _complete_one(p, system, messages, mt, s)
        except AIError as e:
            errors.append(f"{PROVIDER_LABELS.get(p, p)}: {e}")
            if e.retryable and i < len(chain) - 1:
                warnings.append(f"{PROVIDER_LABELS.get(p, p)} failed ({str(e)[:120]}); trying {PROVIDER_LABELS.get(chain[i + 1], chain[i + 1])}.")
                continue
            if len(errors) > 1 or warnings:
                raise AIError("All configured AI providers failed. " + " | ".join(errors), status=e.status) from e
            raise
        meta = {"text": text, "provider": p, "model": s.get(PROVIDER_MODEL.get(p, ""), ""),
                "label": model_label(s, p), "warnings": warnings, "tried": chain[:i + 1]}
        _last_meta.set(meta)
        return meta
    raise AIError("All configured AI providers are at their daily cap. " + " ".join(warnings))


def complete(system: str, messages: list[dict], max_tokens: Optional[int] = None, s: Optional[dict] = None) -> str:
    """messages: [{role: user|assistant, content: str}] -> assistant text (fallback chain applies)"""
    return complete_with_meta(system, messages, max_tokens, s)["text"]


def second_provider(s: dict, exclude: str) -> Optional[str]:
    """Next configured provider for an explicit deep-mode second opinion (never demo, Grok only if enabled)."""
    s = _coerce(s)
    for p in FALLBACK_ORDER:
        if p != exclude and provider_ready(s, p):
            return p
    return None


def list_gemini_models() -> list[str]:
    """Models your Gemini key can use for text generation (newest names first)."""
    s = load_settings()
    if not s["gemini_api_key"]:
        raise AIError("Add your Gemini API key first.")
    r = requests.get(f"{GEMINI_BASE}/models", params={"pageSize": 1000},
                     headers={"x-goog-api-key": s["gemini_api_key"]}, timeout=30)
    _raise(r, "Gemini")
    names = [m["name"].split("/", 1)[-1] for m in r.json().get("models", [])
             if "generateContent" in (m.get("supportedGenerationMethods") or []) and "gemini" in m.get("name", "")
             and not any(x in m["name"] for x in ("image", "tts", "embedding", "audio", "live", "robotics"))]
    return sorted(set(names), reverse=True)


def _raise(r: requests.Response, name: str) -> None:
    if r.status_code == 200:
        return
    try:
        body = r.json()
        msg = (body.get("error") or {}).get("message") if isinstance(body.get("error"), dict) else body.get("error") or body
    except ValueError:
        msg = r.text[:300]
    hints = {401: " — the API key is wrong or expired.", 403: " — this key can't use that model.",
             404: " — model name not found; check it in Settings.", 429: " — rate limit or credit exhausted; wait or top up.",
             529: " — the service is overloaded; try again in a minute."}
    raise AIError(f"{name} error {r.status_code}{hints.get(r.status_code, '')} {msg}", status=r.status_code)


# ------------------------------------------------------------------ context
def _compact_table(t: dict, last: int = 10) -> dict:
    cols = t.get("columns", [])[-last:]
    n = len(t.get("columns", []))
    return {"columns": cols, "rows": {k: v[n - len(cols):] for k, v in t.get("rows", {}).items()}}


def build_context(report: dict, tech: Optional[dict] = None) -> str:
    c, a = report["company"], report["analysis"]
    m = a["metrics"]
    keep_m = {k: v for k, v in m.items() if k not in ("fcf_series", "years") and v is not None}
    proj = a.get("projection", {})
    val = a.get("valuation", {})
    fx = a.get("forensics", {})
    ctx = {
        "company": {"name": c.get("name"), "market": report.get("market", "IN"), "us_ticker": c.get("us_ticker"),
                    "nse": c.get("nse_symbol"), "bse": c.get("bse_code"),
                    "sector": c.get("sector_path"), "about": c.get("about"), "key_points": (c.get("key_points_md") or c.get("key_points") or "")[:6000],
                    "numbers_basis": report.get("view"), "data_fetched_unix": int(report.get("fetched_at") or 0)},
        "verdict": a["verdict"], "scores_0_100": a["scores"], "metrics": keep_m,
        "strengths": a["strengths"], "red_flags": a["flags"],
        "source_pros": c.get("pros"), "source_cons": c.get("cons"),
        "forensics": {
            "piotroski": {k: fx.get("piotroski", {}).get(k) for k in ("score_9", "zone", "year")} | {
                "failed_checks": [x["name"] for x in fx.get("piotroski", {}).get("checks", []) if x.get("pass") is False]},
            "altman": {k: fx.get("altman", {}).get(k) for k in ("z", "zone", "reason")},
            "beneish": {k: fx.get("beneish", {}).get(k) for k in ("m", "zone", "reason")},
            "dupont_last_years": (fx.get("dupont") or [])[-5:],
        },
        "valuation": {"fair_value": val.get("fair_value"), "methods": val.get("methods"),
                      "pe_bands": (val.get("pe_bands") or {}).get("bands"), "ev": val.get("ev"),
                      "median_pe_10y": a.get("median_pe")},
        "ten_year_story": [{"year": t["year"], "events": [e["text"] for e in t["events"]]} for t in a.get("timeline", []) if t["events"]],
        "scenarios": {"assumptions": proj.get("assumptions"), "horizons": proj.get("horizons"),
                      "reverse_dcf": proj.get("reverse_dcf"), "views": a.get("horizons")},
        "tables_rs_crore": {
            "profit_loss": _compact_table(c["tables"]["profit_loss"], 12),
            "quarters": _compact_table(c["tables"]["quarters"], 8),
            "balance_sheet": _compact_table(c["tables"]["balance_sheet"], 6),
            "cash_flow": _compact_table(c["tables"]["cash_flow"], 6),
            "ratios": _compact_table(c["tables"]["ratios"], 6),
            "shareholding_pct": _compact_table(c["tables"]["shareholding_quarterly"], 8),
        },
        "peers": {"rows": (report.get("peers") or {}).get("rows", [])[:8], "median": (report.get("peers") or {}).get("median")},
        "documents": [{"category": g["category"], "items": [i.get("title") for i in g["items"][:5]]} for g in c.get("documents", [])],
    }
    if tech:
        ctx["technicals"] = {"summary": tech.get("summary"), "stats": tech.get("stats"), "levels": tech.get("levels"),
                             "recent_crosses": tech.get("markers", [])[-3:]}
    ent = a.get("entry")
    if ent and ent.get("verdict") not in (None, "NA"):
        ctx["entry_decision"] = {k: ent.get(k) for k in ("verdict", "rule", "label", "price", "date", "checks", "reasons", "review_if", "levels", "group")}
        ctx["entry_track_record"] = entry_evidence(ent)
    return json.dumps(ctx, separators=(",", ":"), default=str)


def entry_evidence(ent: dict) -> Optional[dict]:
    """The entry rule's own backtest, cut to what matters for this stock (vs same-month peers, in %)."""
    t = ent.get("track")
    if not t or t.get("rules_version") != ent.get("rules_version"):
        return {"status": "no backtest yet for the current rules"}
    pick = lambda b: None if not b else {
        "calls": b.get("n"), "vs_peers_12m": (b.get("p12") or {}).get("avg"), "median_vs_peers_12m": (b.get("p12") or {}).get("median"),
        "vs_peers_24m": (b.get("p24") or {}).get("avg"), "vs_peers_36m": (b.get("p36") or {}).get("avg"),
        "2016_20": ((b.get("first_half") or {}).get("p12") or {}).get("avg"), "2021_on": ((b.get("second_half") or {}).get("p12") or {}).get("avg"),
        "months_beat_peers_pct": b.get("months_beat_pct")}
    rule = (t.get("by_rule") or {}).get(ent.get("rule"))
    state = ((ent.get("checks") or {}).get("value") or {}).get("state")
    g = ent.get("group")
    out = {"universe": t.get("universe_label"), "tested": t.get("built"), "pass_test": t.get("pass_test"), "note": t.get("note")}
    if ent.get("rule") == "avoid_business":
        out["rule"] = "business check: not backtested (past business scores are not available)"
    elif rule:
        out["rule"] = dict(pick(rule), claim=rule.get("expect"), passed=rule.get("passed"))
        gb = (rule.get("groups") or {}).get(g) if g else None
        if gb:
            out["rule_in_this_stocks_group"] = dict(pick(gb), group=(t.get("groups") or {}).get(g), claim_held=gb.get("claim_held"))
        wt = (gb or {}).get("wait_test") or rule.get("wait_test")
        if wt:
            out["if_you_waited_for_the_turn_pct"] = wt
    if state:
        sb = ((t.get("by_state_groups") or {}).get(g) or {}).get(state) if g else None
        out["value_state"] = dict(pick(sb or (t.get("by_state") or {}).get(state)) or {}, state=state)
        out["value_test"] = t.get("value_test")
    return out


RULES = """You are EquityLens AI, an equity research analyst for companies listed in India and the US.
Ground rules:
- Reference report sections and dates. Omit feed names, vendors, URLs and background tasks.
- Use ONLY the data in the <data> block (and any document text provided). If something isn't there, say "not in the data" instead of guessing. Never invent numbers, events, management names or news.
- Money is in {MONEY} unless stated. Percentages are already in %. Quote the actual figures you rely on.
- Be balanced: give real risks as clearly as strengths.
- This is research support, not investment advice. Don't tell the user to buy or sell; describe what the numbers say and what would change the picture.
- Write in clear, simple English for a retail investor. Use short sections, bullet points and **bold** for key numbers. Markdown only, no HTML."""


def _rules(report: Optional[dict] = None) -> str:
    us_ = (report or {}).get("market") == "US"
    return RULES.replace("{MONEY}", "US$ million (per-share values in dollars); this is a US-listed company reporting to the SEC"
                         if us_ else "₹ crore")


def _system(report: dict, tech: Optional[dict], extra: str = "") -> str:
    return f"{_rules(report)}\n{extra}\n<data>\n{build_context(report, tech)}\n</data>"


# ------------------------------------------------------------------ features
def _cache_get(key: str, ttl: float) -> Optional[dict]:
    hit = store.get_company(key)
    return hit[1] if hit and time.time() - hit[0] < ttl else None


def stream_note(report: dict, tech: Optional[dict], refresh: bool = False):
    s = load_settings()
    key = f"AI::NOTE::{report['symbol']}::{model_label(s)}"
    if not refresh and (hit := _cache_get(key, 24 * 3600)):
        yield {"type": "delta", "text": hit["text"]}
        yield {"type": "done", "result": hit}
        return
    prompt = """Write a research note on this company with these sections:
## In one paragraph
## Business quality
## Growth: what drove it and can it continue
## Balance sheet & cash flow
## Forensic & accounting checks
## Valuation
## 3 / 5 / 10-year view
(base your view on the scenario numbers; explain what has to go right and what could go wrong)
## Key risks
## What to watch next (5 specific, measurable items, e.g. a margin level or a debt number)
Keep it under 700 words."""
    buf = []
    for delta in stream_complete(_system(report, tech), [{"role": "user", "content": prompt}], s=s):
        buf.append(delta)
        yield {"type": "delta", "text": delta}
    out = {"text": "".join(buf).strip(), "model": answered_label(s), "created": time.time()}
    store.put_company(key, out)
    yield {"type": "done", "result": out}


def stream_chat(report: dict, tech: Optional[dict], history: list[dict], focus: str = ""):
    s = load_settings()
    msgs = [{"role": h["role"], "content": str(h["content"])[:4000]} for h in history[-12:] if h.get("role") in ("user", "assistant")]
    if not msgs or msgs[-1]["role"] != "user":
        raise AIError("Ask a question first.")
    extra = "Answer the user's question about this company in under 250 words unless they ask for detail."
    if focus == "entry":
        extra += (" The user is looking at the entry decision card (entry_decision, entry_track_record). Explain it from that data;"
                  " you cannot change its verdict, and its track record is history, not a promise.")
    buf = []
    for delta in stream_complete(_system(report, tech, extra), msgs, max_tokens=1200, s=s, quick=True):
        buf.append(delta)
        yield {"type": "delta", "text": delta}
    yield {"type": "done", "result": {"text": "".join(buf).strip(), "model": answered_label(s)}}


def stream_debate(report: dict, tech: Optional[dict], refresh: bool = False):
    s = load_settings()
    key = f"AI::DEBATE::{report['symbol']}::{model_label(s)}"
    if not refresh and (hit := _cache_get(key, 24 * 3600)):
        yield {"type": "done", "result": hit}
        return
    bull_buf, bear_buf, judge_buf = [], [], []
    for delta in stream_complete(_system(report, tech, "ROLE: You are the BULL analyst. Build the strongest honest case FOR owning this stock for 5+ years, using only the data. Acknowledge the single biggest risk at the end."),
                                 [{"role": "user", "content": "Make the bull case in 5-7 bullet points with numbers, then one line on the biggest risk. Max 300 words."}], max_tokens=1200, s=s):
        bull_buf.append(delta)
        yield {"type": "part", "role": "bull", "text": delta}
    bull = "".join(bull_buf).strip()
    for delta in stream_complete(_system(report, tech, "ROLE: You are the BEAR analyst. Build the strongest honest case AGAINST owning this stock for 5+ years, using only the data. Acknowledge the single best counter-argument at the end."),
                                 [{"role": "user", "content": "Make the bear case in 5-7 bullet points with numbers, then one line on the best counter-argument. Max 300 words."}], max_tokens=1200, s=s):
        bear_buf.append(delta)
        yield {"type": "part", "role": "bear", "text": delta}
    bear = "".join(bear_buf).strip()
    for delta in stream_complete(_system(report, tech, "ROLE: You are the neutral JUDGE. Weigh both cases against the data. Point out any claim that the data doesn't support."),
                                 [{"role": "user", "content": f"BULL CASE:\n{bull}\n\nBEAR CASE:\n{bear}\n\nWhich case is better supported by the data and why? Then list the 3 facts that would settle the debate. Finish with a line 'Leaning: Bull / Bear / Balanced'. Max 300 words."}],
                                 max_tokens=1200, s=s):
        judge_buf.append(delta)
        yield {"type": "part", "role": "judge", "text": delta}
    judge = "".join(judge_buf).strip()
    lean = re.search(r"Leaning:\s*\**\s*(Bull|Bear|Balanced)", judge, re.I)
    out = {"bull": bull, "bear": bear, "judge": judge, "leaning": lean.group(1).title() if lean else None,
           "model": answered_label(s), "created": time.time()}
    store.put_company(key, out)
    yield {"type": "done", "result": out}


def research_note(report: dict, tech: Optional[dict], refresh: bool = False) -> dict:
    s = load_settings()
    key = f"AI::NOTE::{report['symbol']}::{model_label(s)}"
    if not refresh and (hit := _cache_get(key, 24 * 3600)):
        return hit
    prompt = """Write a research note on this company with these sections:
## In one paragraph
## Business quality
## Growth: what drove it and can it continue
## Balance sheet & cash flow
## Forensic & accounting checks
## Valuation
## 3 / 5 / 10-year view
(base your view on the scenario numbers; explain what has to go right and what could go wrong)
## Key risks
## What to watch next (5 specific, measurable items, e.g. a margin level or a debt number)
Keep it under 700 words."""
    text = complete(_system(report, tech), [{"role": "user", "content": prompt}], s=s)
    out = {"text": text, "model": answered_label(s), "created": time.time()}
    store.put_company(key, out)
    return out


ENTRY_PROMPT = """ENTRY_RESEARCH
Research the entry decision for this stock for a 1-3 year holding. The verdict comes from EquityLens's fixed,
backtested rules (entry_decision); you cannot change it. Your job is to test it against everything else in the
data and say plainly where the evidence agrees or disagrees.

Work through, in this order:
1. The engine's call: which rule fired (entry_decision.rule, checks) and how that rule has really done
   (entry_track_record: vs peers, both halves, this stock's group, waiting test). Treat it as history, not a promise.
2. The business now: last 8 quarters (sales, operating profit, margin, net profit) - is the trend improving or
   slipping? Balance sheet and cash flow. Forensic scores and red flags.
3. Price vs value: P/E vs its own history (entry_decision.checks.value), fair-value range, scenarios, peers.
4. Ownership: promoter / FII / DII changes in shareholding_pct.
5. Timing: trend, 200/50-day levels, stretch, results date (entry_decision.checks.events).

Reply with ONE JSON object and nothing else (no code fence), exactly these keys:
{"headline": "one sentence: the call and the single biggest reason",
 "verdict_check": {"stance": "agrees" | "partly" | "disagrees", "why": "2 sentences with numbers"},
 "thesis": [{"point": "...", "evidence": "the exact figures", "source": "quarters|profit_loss|balance_sheet|cash_flow|valuation|forensics|peers|shareholding|technicals|track_record|entry"}],
 "risks": [same shape as thesis],
 "what_changes_it": [{"trigger": "...", "level": "a measurable condition, using levels that are in the data", "effect": "what the call would become"}],
 "watch": [{"item": "...", "now": "its current value from the data", "why": "..."}],
 "confidence": {"level": "low" | "medium" | "high", "why": "...", "data_gaps": ["what is missing or stale"]}}
thesis and risks: 2-4 items each, the strongest evidence first. what_changes_it: 2-3. watch: 3-5.
Rules: every number must be copied from the data (same figure, same units); no new price levels or targets;
no buy/sell advice beyond restating the engine's verdict; if the data cannot answer something, put it in data_gaps."""

_DATES = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|(?:19|20)\d{2}\s*[-–/]\s*\d{2,4}|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*(?:\s+\d{4})?|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4}|[QH][1-4]|FY\s?\d{2,4})\b")
_NUM = re.compile(r"(?<![\w.])[-+−]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?")


def _numbers_in(obj) -> list[float]:
    out = []
    if isinstance(obj, dict):
        for v in obj.values():
            out += _numbers_in(v)
    elif isinstance(obj, list):
        for v in obj:
            out += _numbers_in(v)
    elif isinstance(obj, bool) or obj is None:
        pass
    elif isinstance(obj, (int, float)):
        out.append(float(obj))
    elif isinstance(obj, str):
        out += [float(m.replace(",", "").replace("−", "-")) for m in _NUM.findall(obj)]
    return out


def verify_numbers(text: str, evidence_json: str) -> tuple[int, list[str]]:
    """Check every figure the AI quoted against the numbers in the data it was given.
    -> (figures checked, figures not found). Years and small counts (1-12) are not checked."""
    pool = _numbers_in(json.loads(evidence_json))
    checked, missing = 0, []
    text = _DATES.sub(" ", text)          # dates and periods (17 Nov, 2026-11-17, 2016-20, FY24, Q2) are not figures
    for raw in _NUM.findall(text):
        v = float(raw.replace(",", "").replace("−", "-"))
        a = abs(v)
        if (a <= 12 and v == int(v)) or (1990 <= a <= 2100 and v == int(v)):
            continue
        checked += 1
        dec = len(raw.split(".")[1]) if "." in raw else 0
        tol = max(0.5 * 10 ** -dec, a * 0.005)
        if not any(abs(abs(x) - a) <= tol or abs(abs(x) * 100 - a) <= tol for x in pool):
            missing.append(raw)
    return checked, missing


def _parse_json(text: str) -> Optional[dict]:
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        out = json.loads(t[i:j + 1])
    except json.JSONDecodeError:
        return None
    return out if isinstance(out, dict) and out.get("headline") else None


def entry_research(report: dict, tech: Optional[dict], refresh: bool = False) -> dict:
    """AI research on the entry decision: structured, sourced, and every quoted figure checked against the data."""
    ent = report["analysis"].get("entry")
    if not ent or ent.get("verdict") in (None, "NA"):
        raise AIError("There is no entry decision for this stock yet (it needs about a year of prices).")
    s = load_settings()
    key = f"AI::ENTRY::{report['symbol']}::{model_label(s)}::{ent.get('date')}::{ent.get('rule')}"
    if not refresh and (hit := _cache_get(key, 12 * 3600)):
        return hit
    data = build_context(report, tech)
    system = f"{_rules(report)}\nAnswer in JSON as asked; the Markdown rule does not apply here.\n<data>\n{data}\n</data>"
    text = complete(system, [{"role": "user", "content": ENTRY_PROMPT}], max_tokens=5000, s=s)
    parsed = _parse_json(text)
    if parsed is None:   # one retry, asking only for the JSON
        text = complete(system, [{"role": "user", "content": ENTRY_PROMPT}, {"role": "assistant", "content": text[:4000]},
                                 {"role": "user", "content": "That was not a single valid JSON object. Send only the JSON object, same keys."}],
                        max_tokens=5000, s=s)
        parsed = _parse_json(text)
    out = {"model": answered_label(s), "created": time.time(), "entry_date": ent.get("date"), "verdict": ent.get("verdict"), "rule": ent.get("rule")}
    if parsed is None:
        out.update(text=text, structured=False)
    else:
        def sec(items, keys):
            return [{k: str(x.get(k, "")) for k in keys} for x in (items or []) if isinstance(x, dict)][:5]
        r = {"headline": str(parsed.get("headline", "")),
             "verdict_check": {"stance": str((parsed.get("verdict_check") or {}).get("stance", "partly")).lower(),
                               "why": str((parsed.get("verdict_check") or {}).get("why", ""))},
             "thesis": sec(parsed.get("thesis"), ("point", "evidence", "source")),
             "risks": sec(parsed.get("risks"), ("point", "evidence", "source")),
             "what_changes_it": sec(parsed.get("what_changes_it"), ("trigger", "level", "effect")),
             "watch": sec(parsed.get("watch"), ("item", "now", "why")),
             "confidence": {"level": str((parsed.get("confidence") or {}).get("level", "medium")).lower(),
                            "why": str((parsed.get("confidence") or {}).get("why", "")),
                            "data_gaps": [str(x) for x in ((parsed.get("confidence") or {}).get("data_gaps") or [])][:5]}}
        if r["verdict_check"]["stance"] not in ("agrees", "partly", "disagrees"):
            r["verdict_check"]["stance"] = "partly"
        total, missing = 0, []
        for group in ("thesis", "risks", "what_changes_it", "watch"):
            for item in r[group]:
                n, miss = verify_numbers(" ".join(item.values()), data)
                item["unverified"] = miss
                total, missing = total + n, missing + miss
        n, miss = verify_numbers(r["headline"] + " " + r["verdict_check"]["why"], data)
        r["unverified_top"] = miss
        r["numbers"] = {"checked": total + n, "found": total + n - len(missing) - len(miss), "not_found": (missing + miss)[:12]}
        out.update(r, structured=True)
    store.put_company(key, out)
    return out


PRICEMAP_PROMPT = """PRICEMAP_RESEARCH
Research where this stock stands after its move, from the data only. price_map holds measured facts from the
stock's own daily prices, its sector index and its peers (rules in price_map.rules). The rest is the business data.

Work through, in this order:
1. Where it stands: price_map.where (fall from the 52-week high, stage, days since the high).
2. Market, sector or stock: price_map.market (NIFTY 50 / S&P 500) and price_map.sector (index fall and trend, peers
   above their 50-day, stock vs sector over 3 months, beta, layers). Answer plainly which it is.
3. The zones that matter: price_map.levels (zones with lo-hi, distance in % and in days' move). Name the nearest
   support and resistance and what makes each (its kinds). price_map.level_track is the all-NSE reliability check:
   if it is null or stale, say zones have not been checked yet. If has_chance is false or beats_chance is null, say
   zones have NOT YET been compared with random prices (never say they failed). If beats_chance is false, say real
   zones did not clearly beat random prices, so they are a map only. If true, say they beat random prices by edge_pts. passed says whether a zone's own record predicts its next test: if false, say "held X of Y"
   is history only and do not rank zones by it. A zone with 0-2 tests is thin evidence either way.
   price_map.value gives the P/E-history value ranges and, if present, their backtested record (P/E state only).
4. How much further it could fall: price_map.further. Use the stock's own cases; if own.enough is false, say there
   are too few cases and list them, then use the peer cases (peers) if those are enough. History, not a forecast.
5. Turn signals: price_map.signals. For each that matters, use its name (not its key), its state now and its record
   vs any day in a fall (verdict better / same / worse / too_few, with n and its 90% range). "same" means not clearly
   different. If a signal has not helped on this stock, say so.
6. Why it may have fallen: only what the data shows (last 8 quarters, margins, valuation vs its history, red flags,
   ownership changes, the sector). There is NO news in this data: do not name news, events or reasons not in it;
   if the data cannot explain the fall, say that.

Reply with ONE JSON object and nothing else (no code fence), exactly these keys:
{"headline": "one sentence: where it stands and the single most useful fact",
 "stock_or_sector": {"answer": "stock" | "sector" | "both" | "unclear", "why": "2 sentences with numbers"},
 "levels": [{"kind": "support" | "resistance", "price": "the zone as lo-hi from price_map.levels", "evidence": "what it is and held X of Y tests", "why": "why it matters now"}],
 "fall_risk": {"summary": "2-3 sentences from price_map.further with the case counts", "caveat": "what limits this evidence"},
 "turn_watch": [{"signal": "name from price_map.signals", "now": "its state", "record": "its record with n", "meaning": "what it would and would not tell you"}],
 "why_it_fell": [{"point": "...", "evidence": "the exact figures", "source": "quarters|profit_loss|balance_sheet|cash_flow|valuation|forensics|shareholding|sector|price_map"}],
 "business": {"plus": ["short point with figures"], "minus": ["short point with figures"]},
 "confidence": {"level": "low" | "medium" | "high", "why": "...", "data_gaps": ["what is missing, stale or too thin"]}}
levels: 2-4 (both sides). turn_watch: 2-4. why_it_fell: 1-4. business: 2-4 each.
Rules: every number copied from the data (same figure, same units; money from the tables is in the report's
currency and unit, e.g. Rs crore, so write the unit); no new price levels, no targets, no dates
for a turn; no buy/sell advice; describe the past as the past. Levels are zones (lo-hi): quote them as the data
gives them. Do not call a level strong, major, reliable, key or psychological unless it has 10+ tests in the data,
and never say what clearing or losing a level "would signal" unless a turn signal's record in the data shows it."""


def pricemap_trim(pm: dict) -> dict:
    """What the AI sees of the price map: everything measured, minus long lists it does not need."""
    out = {k: v for k, v in pm.items() if k not in ("price_source", "real_ohlc", "bars_from", "bars_n", "version")}
    lt = out.get("level_track")
    if lt and lt.get("result"):
        keep = ("all", "random", "passed", "beats_chance", "edge_pts", "sources")
        out["level_track"] = {**{k: v for k, v in lt.items() if k != "result"},
                              "result": {side: {k: b.get(k) for k in keep} for side, b in lt["result"].items()}}
        for b in out["level_track"]["result"].values():
            if b.get("random"):
                b["random"] = {k: b["random"].get(k) for k in ("n", "held_pct")}
            b["sources"] = {k: {"n": v.get("n"), "held_pct": v.get("held_pct")} for k, v in (b.get("sources") or {}).items()}
    sec = dict(out.get("sector") or {})
    sec["peers"] = (sec.get("peers") or [])[:12]
    out["sector"] = sec
    return out


def pricemap_research(report: dict, pm: dict, refresh: bool = False) -> dict:
    """AI research on the price map: structured, and every quoted figure checked against the data."""
    s = load_settings()
    lt = pm.get("level_track") or {}
    key = (f"AI::PRICEMAP::{report['symbol']}::{model_label(s)}::{(pm.get('where') or {}).get('date')}"
           f"::{lt.get('built')}:{lt.get('has_chance')}::p2")
    if not refresh and (hit := _cache_get(key, 12 * 3600)):
        return hit
    ctx = json.loads(build_context(report, None))
    ctx["price_map"] = pricemap_trim(pm)
    data = json.dumps(ctx, default=str)
    system = f"{_rules(report)}\nAnswer in JSON as asked; the Markdown rule does not apply here.\n<data>\n{data}\n</data>"
    text = complete(system, [{"role": "user", "content": PRICEMAP_PROMPT}], max_tokens=5000, s=s)
    parsed = _parse_json(text)
    if parsed is None:
        text = complete(system, [{"role": "user", "content": PRICEMAP_PROMPT}, {"role": "assistant", "content": text[:4000]},
                                 {"role": "user", "content": "That was not a single valid JSON object. Send only the JSON object, same keys."}],
                        max_tokens=5000, s=s)
        parsed = _parse_json(text)
    out = {"model": answered_label(s), "created": time.time(), "date": (pm.get("where") or {}).get("date")}
    if parsed is None:
        out.update(text=text, structured=False)
        store.put_company(key, out)
        return out

    def rows(items, keys, k=4):
        return [{x: str(it.get(x, "")) for x in keys} for it in (items or []) if isinstance(it, dict)][:k]

    def strs(items, k=4):
        return [str(x) for x in (items or []) if isinstance(x, (str, int, float))][:k]
    sos = parsed.get("stock_or_sector") or {}
    fr = parsed.get("fall_risk") or {}
    bz = parsed.get("business") or {}
    cf = parsed.get("confidence") or {}
    r = {"headline": str(parsed.get("headline", "")),
         "stock_or_sector": {"answer": str(sos.get("answer", "unclear")).lower(), "why": str(sos.get("why", ""))},
         "levels": rows(parsed.get("levels"), ("kind", "price", "evidence", "why")),
         "fall_risk": {"summary": str(fr.get("summary", "")), "caveat": str(fr.get("caveat", ""))},
         "turn_watch": rows(parsed.get("turn_watch"), ("signal", "now", "record", "meaning")),
         "why_it_fell": rows(parsed.get("why_it_fell"), ("point", "evidence", "source")),
         "business": {"plus": strs(bz.get("plus")), "minus": strs(bz.get("minus"))},
         "confidence": {"level": str(cf.get("level", "medium")).lower(), "why": str(cf.get("why", "")),
                        "data_gaps": strs(cf.get("data_gaps"), 5)}}
    if r["stock_or_sector"]["answer"] not in ("stock", "sector", "both", "unclear"):
        r["stock_or_sector"]["answer"] = "unclear"
    total, missing = 0, []

    def check(txt):
        nonlocal total, missing
        n, miss = verify_numbers(txt, data)
        total, missing = total + n, missing + miss
        return miss
    for group in ("levels", "turn_watch", "why_it_fell"):
        for item in r[group]:
            item["unverified"] = check(" ".join(item.values()))
    r["unverified_top"] = check(" ".join([r["headline"], r["stock_or_sector"]["why"], r["fall_risk"]["summary"], r["fall_risk"]["caveat"]]))
    r["business"]["unverified"] = check(" ".join(r["business"]["plus"] + r["business"]["minus"]))
    r["numbers"] = {"checked": total, "found": total - len(missing), "not_found": missing[:12]}
    out.update(r, structured=True)
    store.put_company(key, out)
    return out


PREMARKET_PROMPT = """PREMARKET_BRIEF
Write this morning's pre-market brief for the Indian market from the data only, in Markdown, 150-220 words:
1. One bold line: the opening call (call.label, score) and the two factors that drive it most (largest |contrib|),
   with their figures. Say how often this call has been right in the backtest (track) and live (live), as history.
2. The overnight moves that matter beyond the score (tiles marked positive/negative): what each means for which
   Indian sectors (crude -> oil marketers, paints, airlines; rupee and NASDAQ -> IT; gold -> jewellers, gold lenders;
   Hang Seng -> metals). Only moves that are in the data.
3. FII / DII flows and today's calendar (today), if present.
4. One line: what in the first 15 minutes would prove the call wrong.
Rules: every figure copied from the data; GIFT Nifty is NOT in the data (say so once, briefly); there is no news in
this data, so do not mention any news, events or reasons that are not in it; no buy/sell advice."""


def premarket_brief(payload: dict, refresh: bool = False) -> dict:
    s = load_settings()
    key = f"AI::PREMARKET::{payload.get('market')}::{model_label(s)}::{payload.get('day')}::{payload.get('built')}"
    if not refresh and (hit := _cache_get(key, 3 * 3600)):
        return hit
    t = payload.get("track") or {}
    data = json.dumps({
        "day": payload.get("day"), "built_ist": payload.get("built"),
        "call": {"label": payload.get("label"), "score": payload.get("score"), "rules": payload.get("rules")},
        "factors": [{k: f.get(k) for k in ("name", "w", "ret", "z", "contrib", "date", "why")} for f in payload.get("factors", [])],
        "tiles": [{"group": g["name"], **{k: i.get(k) for k in ("name", "price", "change_pct", "impact", "why")}}
                  for g in payload.get("groups", []) for i in g["items"] if i.get("price") is not None],
        "flows": payload.get("flows"), "today": payload.get("today"),
        "track": {"backtest_all": t.get("all"), "gap_passed": t.get("gap_passed"), "day_passed": t.get("day_passed"),
                  "from": t.get("from"), "to": t.get("to")} if t else "no backtest yet",
        "live": {k: (payload.get("live") or {}).get(k) for k in ("checked", "right")},
    }, separators=(",", ":"), default=str)
    system = ("You are EquityLens's pre-market analyst for Indian equities. Plain English, short sentences. Use ONLY the "
              "data in the <data> block; if something isn't there, say it isn't. Never invent numbers, news or events.\n"
              f"<data>\n{data}\n</data>")
    text = complete(system, [{"role": "user", "content": PREMARKET_PROMPT}], max_tokens=4000, s=s)   # thinking models (Gemini 3) use part of this
    n, missing = verify_numbers(text, data)
    out = {"text": text, "model": answered_label(s), "created": time.time(), "numbers": {"checked": n, "found": n - len(missing), "not_found": missing[:12]}}
    store.put_company(key, out)
    return out


def chat(report: dict, tech: Optional[dict], history: list[dict], focus: str = "") -> dict:
    s = load_settings()
    msgs = [{"role": h["role"], "content": str(h["content"])[:4000]} for h in history[-12:] if h.get("role") in ("user", "assistant")]
    if not msgs or msgs[-1]["role"] != "user":
        raise AIError("Ask a question first.")
    extra = "Answer the user's question about this company in under 250 words unless they ask for detail."
    if focus == "entry":
        extra += (" The user is looking at the entry decision card (entry_decision, entry_track_record). Explain it from that data;"
                  " you cannot change its verdict, and its track record is history, not a promise.")
    text = complete(_system(report, tech, extra), msgs, max_tokens=1200, s=s)
    return {"text": text, "model": answered_label(s)}


def debate(report: dict, tech: Optional[dict], refresh: bool = False) -> dict:
    s = load_settings()
    key = f"AI::DEBATE::{report['symbol']}::{model_label(s)}"
    if not refresh and (hit := _cache_get(key, 24 * 3600)):
        return hit
    bull = complete(_system(report, tech, "ROLE: You are the BULL analyst. Build the strongest honest case FOR owning this stock for 5+ years, using only the data. Acknowledge the single biggest risk at the end."),
                    [{"role": "user", "content": "Make the bull case in 5-7 bullet points with numbers, then one line on the biggest risk. Max 300 words."}], max_tokens=1200, s=s)
    bear = complete(_system(report, tech, "ROLE: You are the BEAR analyst. Build the strongest honest case AGAINST owning this stock for 5+ years, using only the data. Acknowledge the single best counter-argument at the end."),
                    [{"role": "user", "content": "Make the bear case in 5-7 bullet points with numbers, then one line on the best counter-argument. Max 300 words."}], max_tokens=1200, s=s)
    judge = complete(_system(report, tech, "ROLE: You are the neutral JUDGE. Weigh both cases against the data. Point out any claim that the data doesn't support."),
                     [{"role": "user", "content": f"BULL CASE:\n{bull}\n\nBEAR CASE:\n{bear}\n\nWhich case is better supported by the data and why? Then list the 3 facts that would settle the debate. Finish with a line 'Leaning: Bull / Bear / Balanced'. Max 300 words."}],
                     max_tokens=1200, s=s)
    lean = re.search(r"Leaning:\s*\**\s*(Bull|Bear|Balanced)", judge, re.I)
    out = {"bull": bull, "bear": bear, "judge": judge, "leaning": lean.group(1).title() if lean else None,
           "model": answered_label(s), "created": time.time()}
    store.put_company(key, out)
    return out


def read_document(report: dict, url: str, title: str = "") -> dict:
    s = load_settings()
    key = f"AI::DOC::{url}::{model_label(s)}"
    if hit := _cache_get(key, 30 * 24 * 3600):
        return hit
    text, pages = fetch_document_text(url)
    if len(text.strip()) < 200:
        raise AIError("Couldn't read text from this document (it may be a scanned image or blocked).")
    limit = 90000 if s["provider"] in ("claude", "openai") else 24000
    clipped = text[:limit]
    note = f"\n[Document truncated: used the first {limit:,} of {len(text):,} characters]" if len(text) > limit else ""
    prompt = f"""Below is the text of "{title or 'a company document'}" ({pages} pages).{note}
Summarise it for an investor:
## What kind of document this is (period covered)
## Key numbers mentioned
## Management guidance & targets (growth, margins, capex, debt, timelines)
## New projects, products, capacity or acquisitions
## Risks, problems or one-offs mentioned
## Tone (confident / cautious / defensive) with a short quote-free explanation
## How this fits with the financial data in <data> (agree / contradict)
Quote numbers exactly as in the document. Max 600 words.

<document>
{clipped}
</document>"""
    out = {"text": complete(_system(report, None), [{"role": "user", "content": prompt}], s=s),
           "model": answered_label(s), "pages": pages, "chars": len(text), "created": time.time()}
    store.put_company(key, out)
    return out


def fetch_document_text(url: str) -> tuple[str, int]:
    if config.DEMO:
        return ("Demo document. Revenue grew 12% this year to ₹36,000 crore. Management guides 12-14% volume growth "
                "next year, capex of ₹1,200 crore for a new plant commissioning in Q3 FY27, and net debt to stay near zero. "
                "Raw material prices remain a risk. " * 8), 12
    from .us import user_agent
    hdr = ({"User-Agent": user_agent()} if "sec.gov" in url else
           {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130.0", "Referer": "https://www.bseindia.com/"})
    r = requests.get(url, timeout=60, headers=hdr)
    if r.status_code != 200:
        raise AIError(f"Couldn't download the document (HTTP {r.status_code}).")
    ctype = r.headers.get("content-type", "")
    if "pdf" in ctype or r.content[:4] == b"%PDF":
        try:
            from pypdf import PdfReader
        except ImportError as e:
            raise AIError("PDF reading needs pypdf: run `pip install -r requirements.txt`.") from e
        reader = PdfReader(io.BytesIO(r.content))
        parts = []
        for i, pg in enumerate(reader.pages):
            if i >= 150:
                break
            try:
                parts.append(pg.extract_text() or "")
            except Exception:  # noqa: BLE001 - a bad page shouldn't kill the whole read
                continue
        return re.sub(r"[ \t]+", " ", "\n".join(parts)), len(reader.pages)
    from bs4 import BeautifulSoup
    return BeautifulSoup(r.text, "lxml").get_text(" ", strip=True), 1


def guidance_check(report: dict, refresh: bool = False) -> dict:
    s = load_settings()
    key = f"AI::GUIDE::{report['symbol']}::{model_label(s)}"
    if not refresh and (hit := _cache_get(key, 24 * 3600)):
        return hit
    prompt = """Check management's targets against reality.
1. From key_points (and anything else in <data>), list every forward-looking target or guidance item: growth targets, margin/ROCE targets, capacity, capex, debt, new businesses, timelines.
2. Make a markdown table with columns: Target | What the track record shows (quote the actual numbers from the tables/metrics) | What the base-case scenario assumes | Verdict
   Verdict is one of: ✅ Achievable (track record already supports it), ⚠️ Stretch (needs clear improvement), ❌ Unlikely (contradicts the numbers), ❓ Can't check (data not available).
3. Then ## Overall: is management's ambition supported by its own history? 3-4 sentences.
4. Then ## What to verify next quarter: 3 bullet points with specific numbers to look for.
If no targets are in the data, say so plainly and stop."""
    out = {"text": complete(_system(report, None), [{"role": "user", "content": prompt}], s=s),
           "model": answered_label(s), "created": time.time()}
    store.put_company(key, out)
    return out


def explain_chart(report: dict, tech: dict) -> dict:
    s = load_settings()
    o = tech.get("outlook") or {}
    data = {"company": report["company"].get("name"), "interval": tech.get("interval"), "stats": tech.get("stats"),
            "summary": tech.get("summary"), "levels": tech.get("levels"), "recent_crosses": tech.get("markers", [])[-3:],
            "chart_story": o.get("story"), "if_then": o.get("scenarios"), "volatility_range": o.get("cone"),
            "historical_analogs": o.get("analogs"), "setup_today": o.get("setup"),
            "fundamental_verdict": report["analysis"]["verdict"], "business_score": report["analysis"]["scores"].get("business")}
    system = _rules(report) + "\nYou are explaining a stock's price chart to a beginner.\n<data>\n" + json.dumps(data, default=str) + "\n</data>"
    prompt = """Explain this chart in plain English:
## What the chart is saying now
## What happened to reach here
## Next 1-3 months: the levels that matter (use the if/then levels and the volatility range; no predictions, only conditions)
## What history says (use historical_analogs: how often it rose after the same setup, compared with an average day)
## How this fits the fundamentals (one short paragraph)
## Watch-list (3 bullet points with exact price levels)
Max 400 words."""
    return {"text": complete(system, [{"role": "user", "content": prompt}], max_tokens=1500, s=s), "model": answered_label(s)}


def explain_movers(d: dict) -> dict:
    s = load_settings()
    tf = d["tf"]
    rows = d["rows"]
    pick = lambda key, rev: sorted([r for r in rows if r["ret"].get(tf) is not None], key=lambda r: r[key][tf] if isinstance(r[key], dict) else r[key], reverse=rev)[:8]
    slim = lambda r: {"name": r["name"], "sector": r["sector"], "ret": r["ret"].get(tf), "rvol": r["rvol"],
                      "from_52w_high": r["from_hi"], "pressure": r["pressure"].get(tf), "fundamentals": r.get("fund")}
    data = {"market": d["market"], "timeframe": tf, "mood": d["mood"], "sectors_best": d["sectors"][:4], "sectors_worst": d["sectors"][-4:],
            "top_gainers": [slim(r) for r in pick("ret", True)], "top_losers": [slim(r) for r in pick("ret", False)],
            "volume_shockers": [slim(r) for r in sorted(rows, key=lambda r: -(r["vol_change"].get(tf) or 0))[:6]]}
    system = _rules({"market": d["market"]}) + "\nYou are summarising market movers for a retail investor.\n<data>\n" + json.dumps(data, default=str) + "\n</data>"
    prompt = f"""Explain the {tf} market move in plain English:
## Market mood (one paragraph using the breadth numbers)
## Where money is flowing (sectors up vs down, with numbers)
## Notable movers (6-8 bullets: what moved, by how much, whether volume confirmed it, and whether the fundamentals score supports it when available)
## Watch out (2-3 bullets: moves that look like hype or panic)
No predictions and no buy/sell calls. Max 350 words."""
    return {"text": complete(system, [{"role": "user", "content": prompt}], max_tokens=1300, s=s), "model": answered_label(s)}


def explain_portfolio(x: dict) -> dict:
    s = load_settings()
    keep = ("name", "symbol", "weight", "pnl_pct", "overall", "business", "valuation", "verdict", "sector", "high_flags", "pledged",
            "pe", "surveillance", "fno", "next_results", "ret_1m", "above200")
    data = {"market": x["market"], "summary": {k: v for k, v in (x["summary"] or {}).items() if k not in ("unscored",)},
            "holdings": [{k: r.get(k) for k in keep} for r in x["rows"][:40]]}
    system = _rules({"market": x["market"]}) + "\nYou are reviewing a retail investor's portfolio built from their broker holdings.\n<data>\n" + json.dumps(data, default=str) + "\n</data>"
    prompt = """Review this portfolio in plain English:
## The portfolio in one paragraph (quality, concentration, sector mix)
## Strongest holdings (2–4, with the reason from the data)
## Holdings to look at closely (red flags, surveillance, weak scores, very high weight — say what to check, not what to sell)
## Balance and risk (sector / size concentration, how much is unscored)
## 3 practical next steps for research
No buy/sell calls, no price predictions. Max 380 words."""
    return {"text": complete(system, [{"role": "user", "content": prompt}], max_tokens=1400, s=s), "model": answered_label(s)}


def explain_calendar(earn: dict, econ: dict, watch: set) -> dict:
    s = load_settings()
    slim_e = lambda r: {k: r.get(k) for k in ("name", "symbol", "date", "timing", "type", "eps_estimate", "eps_last_year", "eps_actual",
                                                "surprise_pct", "reaction", "market_cap")} | {"fundamentals": r.get("fund"), "in_watchlist": r["symbol"] in watch}
    rows = [r for r in earn["rows"] if r.get("type") in ("Earnings", "Results")]
    key = [r for r in rows if r["symbol"] in watch or r.get("fund") or r.get("in_index")]
    key.sort(key=lambda r: (r["symbol"] not in watch, -(r.get("market_cap") or 0)))
    ev = [{k: e.get(k) for k in ("date", "at", "event", "actual", "forecast", "previous", "importance", "vs_forecast", "why")}
          for e in econ["events"] if e["importance"] >= 2]
    data = {"market": earn["market"], "window": f"{earn['start']} to {earn['end']}", "economic_events": ev[:25],
            "results": [slim_e(r) for r in key[:25]], "results_count": len(rows), "next_big_events": econ.get("next_big")}
    system = _rules({"market": earn["market"]}) + "\nYou are briefing a retail investor on the week's calendar.\n<data>\n" + json.dumps(data, default=str) + "\n</data>"
    prompt = """Brief me on this calendar in plain English:
## The week in one paragraph
## Economic events that matter (bullets: date, what it is, forecast vs previous, and what a surprise above/below forecast would usually mean)
## Results to watch (bullets: the watchlist ones first, then the biggest/most interesting; for reported ones mention the EPS surprise and the price reaction)
## How to prepare (3 short, practical bullets — no buy/sell calls, no predictions)
Max 380 words."""
    return {"text": complete(system, [{"role": "user", "content": prompt}], max_tokens=1400, s=s), "model": answered_label(s)}


def explain_picks(rows: list[dict], title: str = "Top Picks") -> dict:
    s = load_settings()
    fields = ("symbol", "name", "sector", "market_cap", "pe", "pb", "roce", "profit_cagr_5", "sales_cagr_5", "debt_to_equity",
              "piotroski", "fair_value_upside", "overall", "business", "valuation", "verdict", "base_5y", "base_10y", "high_flags")
    data = [{k: r.get(k) for k in fields} for r in rows[:15]]
    us_ = bool(rows) and all(r.get("market") == "US" for r in rows)
    system = _rules({"market": "US"} if us_ else None) + f"\n<data>\n{json.dumps({'list': title, 'stocks': data}, default=str)}\n</data>"
    prompt = """For each stock in the list, write 2-3 lines: why it ranks here (cite 2-3 numbers) and the main thing to check before trusting the ranking.
Then finish with:
## Patterns
(what these stocks have in common: sectors, valuation, growth, and any concentration risk in the list)
## Before you shortlist
(3 checks the user should do on any of them)"""
    return {"text": complete(system, [{"role": "user", "content": prompt}], s=s), "model": answered_label(s)}


def _stream_one(p: str, system: str, messages: list[dict], mt: int, s: dict, quick: bool):
    """Stream deltas from one provider. Raises AIError; caller decides on fallback (only before any delta)."""
    if p == "demo":
        txt = _demo_answer(system, messages)
        for chunk in re.findall(r"\S+\s*", txt):
            yield chunk
            time.sleep(0.015)
        return
    try:
        if p == "claude":
            with requests.post("https://api.anthropic.com/v1/messages", timeout=STREAM_TIMEOUT, stream=True, headers={
                "x-api-key": s["anthropic_api_key"], "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": s["claude_model"], "max_tokens": mt, "system": system, "messages": messages, "stream": True}) as r:
                _raise(r, "Claude")
                r.encoding = "utf-8"            # no charset in the reply: requests would decode it as Latin-1 and garble dashes and ₹
                for line in r.iter_lines(decode_unicode=True):
                    if line and line.startswith("data:"):
                        try:
                            ev = json.loads(line[5:].strip())
                            if ev.get("type") == "content_block_delta":
                                tx = (ev.get("delta") or {}).get("text")
                                if tx:
                                    yield tx
                        except ValueError:
                            pass
            return
        if p == "openai" or p in OPENAI_COMPAT:
            url = "https://api.openai.com/v1/chat/completions" if p == "openai" else OPENAI_COMPAT[p]
            payload = {"model": s[PROVIDER_MODEL[p]], "stream": True,
                       "messages": [{"role": "system", "content": system}] + messages}
            payload["max_completion_tokens" if p == "openai" else "max_tokens"] = mt
            with requests.post(url, timeout=STREAM_TIMEOUT, stream=True, headers={
                "Authorization": f"Bearer {s[PROVIDER_KEY[p]]}", "Content-Type": "application/json"}, json=payload) as r:
                _raise(r, PROVIDER_LABELS[p])
                r.encoding = "utf-8"
                for line in r.iter_lines(decode_unicode=True):
                    if line and line.startswith("data:"):
                        raw = line[5:].strip()
                        if raw == "[DONE]":
                            break
                        try:
                            ev = json.loads(raw)
                            tx = ((ev.get("choices") or [{}])[0].get("delta") or {}).get("content")
                            if tx:
                                yield tx
                        except ValueError:
                            pass
            return
        if p == "gemini":
            contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in messages]
            body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
                    "generationConfig": {"maxOutputTokens": mt + 8000}}
            if quick:   # chat: little hidden "thinking" before the first word (tried first; dropped if the model refuses it)
                body["generationConfig"] = {"maxOutputTokens": mt + 1024, "thinkingConfig": {"thinkingBudget": 512}}
            url = f"{GEMINI_BASE}/models/{s['gemini_model']}:streamGenerateContent?alt=sse"
            hdr = {"x-goog-api-key": s["gemini_api_key"], "Content-Type": "application/json"}
            r0 = requests.post(url, timeout=STREAM_TIMEOUT, stream=True, headers=hdr, json=body)
            if quick and r0.status_code == 400:
                r0.close()
                body["generationConfig"] = {"maxOutputTokens": mt + 8000}
                r0 = requests.post(url, timeout=STREAM_TIMEOUT, stream=True, headers=hdr, json=body)
            with r0 as r:
                _raise(r, "Gemini")
                r.encoding = "utf-8"
                for line in r.iter_lines(decode_unicode=True):
                    if line and line.startswith("data:"):
                        try:
                            ev = json.loads(line[5:].strip())
                            parts = (((ev.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
                            for pt in parts:
                                if pt.get("text"):
                                    yield pt["text"]
                        except ValueError:
                            pass
            return
        if p == "ollama":
            with requests.post(s["ollama_url"].rstrip("/") + "/api/chat", timeout=600, stream=True,
                               json={"model": s["ollama_model"], "stream": True, "options": {"num_predict": mt},
                                     "messages": [{"role": "system", "content": system}] + messages}) as r:
                _raise(r, "Ollama")
                r.encoding = "utf-8"
                for line in r.iter_lines(decode_unicode=True):
                    if line:
                        try:
                            tx = (json.loads(line).get("message") or {}).get("content")
                            if tx:
                                yield tx
                        except ValueError:
                            pass
            return
    except requests.ConnectionError as e:
        hint = " Is Ollama running? Start it with `ollama serve`." if p == "ollama" else ""
        raise AIError(f"Can't reach {p}.{hint} ({e.__class__.__name__})", retryable=True) from e
    except requests.Timeout as e:
        raise AIError(f"{p} took too long to answer. Try again or use a smaller model.", retryable=True) from e
    raise AIError(f"Unknown provider '{p}'")


def stream_complete(system: str, messages: list[dict], max_tokens: Optional[int] = None, s: Optional[dict] = None,
                    quick: bool = False, meta: Optional[dict] = None):
    """Yield text deltas, with provider fallback BEFORE the first delta. If a provider fails after
    partial text was already streamed, the error is surfaced honestly — never silently restarted
    with another provider (the user would see two half-answers stitched together).
    meta (optional dict) is filled with provider/model/label/warnings of who actually answered."""
    s = _coerce(s or load_settings())
    mt = max_tokens or s["max_tokens"]
    chain = provider_chain(s)
    if not chain:
        raise AIError(f"No API key set for {s['provider']}. Open ⚙️ Settings → AI and add it "
                      "(or add another provider key in Settings → AI for fallback).")
    warnings, errors = [], []
    for i, p in enumerate(chain):
        if p != "demo" and not _budget_take(s, p):
            warnings.append(f"{PROVIDER_LABELS[p]} skipped: daily cap of {s[f'{p}_daily_cap']} calls reached.")
            continue
        yielded = False
        try:
            for delta in _stream_one(p, system, messages, mt, s, quick):
                yielded = True
                yield delta
        except AIError as e:
            errors.append(f"{PROVIDER_LABELS.get(p, p)}: {e}")
            if yielded:
                raise AIError(f"{PROVIDER_LABELS.get(p, p)} stopped mid-answer ({e}). "
                              "The partial answer above is incomplete; ask again to retry.", status=e.status) from e
            if e.retryable and i < len(chain) - 1:
                warnings.append(f"{PROVIDER_LABELS.get(p, p)} failed ({str(e)[:120]}); trying {PROVIDER_LABELS.get(chain[i + 1], chain[i + 1])}.")
                continue
            if len(errors) > 1 or warnings:
                raise AIError("All configured AI providers failed. " + " | ".join(errors), status=e.status) from e
            raise
        if not yielded and p != "demo":
            errors.append(f"{PROVIDER_LABELS[p]}: empty answer")
            if i < len(chain) - 1:
                warnings.append(f"{PROVIDER_LABELS[p]} returned an empty answer; trying {PROVIDER_LABELS.get(chain[i + 1], chain[i + 1])}.")
                continue
            raise AIError(f"{PROVIDER_LABELS[p]} returned an empty answer.", retryable=True)
        done = {"provider": p, "model": s.get(PROVIDER_MODEL.get(p, ""), ""), "label": model_label(s, p),
                "warnings": warnings, "tried": chain[:i + 1]}
        _last_meta.set(done)
        if meta is not None:
            meta.update(done)
        return
    raise AIError("All configured AI providers are at their daily cap. " + " ".join(warnings))


# ------------------------------------------------------------------ demo
def _demo_answer(system: str, messages: list[dict]) -> str:
    m = re.search(r"<data>\n(.*)\n</data>", system, re.S)
    try:
        d = json.loads(m.group(1)) if m else {}
    except json.JSONDecodeError:
        d = {}
    comp = d.get("company")
    name = comp.get("name", "This company") if isinstance(comp, dict) else (comp or "This company")
    met = d.get("metrics", {})
    q = messages[-1]["content"]
    if "PREMARKET_BRIEF" in q:
        c = d.get("call") or {}
        top = sorted(d.get("factors") or [], key=lambda f: -abs(f.get("contrib") or 0))[:2]
        why = " and ".join(f"{f['name']} {f['ret']}%" for f in top if f.get("ret") is not None)
        return (f"**{c.get('label')} (score {c.get('score')}), driven by {why}.** Demo brief: add an AI key in Settings for "
                "a real one. GIFT Nifty is not in EquityLens's data.")
    if "PRICEMAP_RESEARCH" in q or ("single valid JSON" in q and "price_map" in d):
        pm = d.get("price_map") or {}
        w = pm.get("where") or {}
        lv = pm.get("levels") or {}
        sup = (lv.get("support") or [{}])[0]
        res = (lv.get("resistance") or [{}])[0]
        fo = (pm.get("further") or {}).get("own") or {}
        sec = pm.get("sector") or {}
        return json.dumps({
            "headline": f"Down {w.get('fall_pct')}% from its high ({w.get('stage')}) — demo research from EquityLens data.",
            "stock_or_sector": {"answer": "unclear", "why": sec.get("answer", "")},
            "levels": [{"kind": "support", "price": str(sup.get("price")), "evidence": f"{sup.get('what')}; held {sup.get('held')} of {sup.get('tests')} tests", "why": "nearest support"},
                       {"kind": "resistance", "price": str(res.get("price")), "evidence": f"{res.get('what')}; held {res.get('held')} of {res.get('tests')} tests", "why": "nearest resistance"}],
            "fall_risk": {"summary": f"{fo.get('n')} earlier cases on this stock at this depth.", "caveat": "History, not a forecast."},
            "turn_watch": [{"signal": g.get("name"), "now": g.get("state"), "record": str((g.get("record") or {}).get("verdict")), "meaning": "see its record"} for g in (pm.get("signals") or [])[:2]],
            "why_it_fell": [{"point": "Not explained by this data", "evidence": "demo mode", "source": "price_map"}],
            "business": {"plus": (pm.get("business") or {}).get("plus", [])[:2], "minus": (pm.get("business") or {}).get("minus", [])[:2]},
            "confidence": {"level": "low", "why": "Demo mode: no real AI was asked.", "data_gaps": ["add an AI key in Settings"]}})
    if "ENTRY_RESEARCH" in q or "single valid JSON" in q:
        e = d.get("entry_decision") or {}
        lv = e.get("levels") or {}
        val = ((e.get("checks") or {}).get("value") or {})
        return json.dumps({
            "headline": f"{e.get('label', 'No call')} — demo research from EquityLens data.",
            "verdict_check": {"stance": "partly", "why": f"Price {e.get('price')} vs 200-day average {lv.get('sma200')}; P/E {met.get('pe')}."},
            "thesis": [{"point": "Returns on capital", "evidence": f"ROCE {met.get('roce_avg_5')}% over 5 years", "source": "profit_loss"}],
            "risks": [{"point": "Valuation", "evidence": f"P/E {met.get('pe')}, value state {val.get('state')}", "source": "valuation"}],
            "what_changes_it": [{"trigger": "Trend", "level": f"200-day average {lv.get('sma200')}", "effect": "the call is re-checked daily"}],
            "watch": [{"item": "P/E", "now": str(met.get("pe")), "why": "valuation vs its own history"}],
            "confidence": {"level": "low", "why": "Demo mode: no real AI was asked.", "data_gaps": ["add an AI key in Settings"]}})
    if "chart_story" in d:
        story = "\n".join(f"- {x}" for x in (d.get("chart_story") or []))
        return f"## What the chart is saying now\n{story}\n\n_(Demo mode — add an API key in ⚙️ Settings for a real AI explanation.)_"
    if "ROLE: You are the BULL" in system:
        return f"- **{met.get('profit_cagr_5')}%** profit CAGR over 5 years\n- ROCE near **{met.get('roce_avg_5')}%**\n- Almost no debt (D/E **{met.get('debt_to_equity')}**)\n\nBiggest risk: valuation already prices in growth."
    if "ROLE: You are the BEAR" in system:
        return f"- P/E **{met.get('pe')}** needs growth to continue\n- Growth may slow from **{met.get('sales_cagr_5')}%**\n\nBest counter-argument: cash conversion is strong."
    if "ROLE: You are the neutral JUDGE" in system:
        return "The bull case is better supported by the cash-flow and return data; the bear case rests on valuation.\n\nLeaning: Bull"
    if "holdings" in d and "summary" in d:
        sm = d["summary"] or {}
        top = "\n".join(f"- **{h['name']}**: {h.get('weight')}% of the portfolio, score {h.get('overall') or '—'}" for h in d["holdings"][:5])
        return f"## The portfolio in one paragraph\n{sm.get('count')} holdings, weighted EquityLens score {sm.get('score') or '—'}, top 5 = {sm.get('top5')}% of the value.\n\n## Biggest holdings\n{top}\n\n_(demo mode)_"
    if "economic_events" in d:
        ev = "\n".join(f"- **{e['event']}** ({e['date']}): forecast {e.get('forecast') or '—'}, previous {e.get('previous') or '—'}" for e in d["economic_events"][:5])
        rs = "\n".join(f"- **{r['name']}** on {r['date']}" + (" ⭐ watchlist" if r.get("in_watchlist") else "") for r in d["results"][:6])
        return f"## The week in one paragraph\n{d['results_count']} companies report results between {d['window']}.\n\n## Economic events that matter\n{ev or '- none'}\n\n## Results to watch\n{rs or '- none'}\n\n_(demo mode)_"
    if "top_gainers" in d:
        return f"## Market mood\n{(d.get('mood') or {}).get('read', '')}\n\n_(demo mode)_"
    if "stocks" in d:
        return "\n".join(f"**{s['symbol']}** ranks on score {s.get('overall')} with ROCE {s.get('roce')}%." for s in d["stocks"]) + "\n\n## Patterns\nDemo answer."
    if "<document>" in q:
        return "## Key numbers mentioned\n- Revenue **₹36,000 crore**, +12%\n## Management guidance\n- 12–14% volume growth, capex **₹1,200 crore**\n_(demo answer)_"
    if "management's targets" in q:
        return "| Target | Track record | Base case | Verdict |\n|---|---|---|---|\n| 12-14% volume growth | Sales grew **12%**/yr over 5 years | 13% | ✅ Achievable |\n\n## Overall\nDemo answer.\n\n_(demo mode)_"
    if "research note" in q.lower():
        return (f"## In one paragraph\n{name} has grown profit **{met.get('profit_cagr_5')}%** a year over 5 years with ROCE around "
                f"**{met.get('roce_avg_5')}%** and almost no debt.\n\n## Key risks\n- Valuation (P/E **{met.get('pe')}**)\n\n_(Demo mode — add an API key in ⚙️ Settings for real AI answers.)_")
    return f"**Demo answer** about {name}: you asked \"{q[:80]}\". In demo mode I only echo the data — P/E **{met.get('pe')}**, ROCE **{met.get('roce_avg_5')}%**."
