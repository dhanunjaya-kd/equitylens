"""EquityLens API + web app (one process)."""
from __future__ import annotations

import asyncio
import hmac
import json
import secrets
import re
import logging
import os
import threading
import time
from typing import Optional

import requests

from urllib.parse import quote

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import desktop_updates, sessions, visibility
from . import universe as universe_mod
from . import access, accounts, ai, brokers, calendars, config, enrich, flows, portfolio, premarket, indices, logos, movers, scraper, service, store, technicals, universe, us

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
store.init()
accounts.init()
log = logging.getLogger("equitylens")

_CORS_ORIGINS = [x.strip() for x in os.getenv(
    "EQL_CORS_ORIGINS",
    f"http://localhost:{config.PORT},http://127.0.0.1:{config.PORT},http://localhost:5174,http://127.0.0.1:5174",
).split(",") if x.strip()]

app = FastAPI(title="EquityLens", version="1.0.0", default_response_class=visibility.ResearchJSON,
              openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=2000)
app.add_middleware(CORSMiddleware, allow_origins=_CORS_ORIGINS, allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["*"])


@app.on_event("startup")
async def _more_request_threads():
    """Each page call runs on a worker thread; the default 40 can all be busy waiting on NSE or SEC
    while the next tap waits behind them. Waiting threads cost almost nothing, so allow more."""
    try:
        import anyio.to_thread
        anyio.to_thread.current_default_thread_limiter().total_tokens = 120
    except Exception:  # noqa: BLE001
        pass


@app.on_event("startup")
def _background_jobs():
    premarket.start_background()      # builds the pre-market page before the open; refreshes its backtest weekly
    from . import fiidii
    fiidii.start_background()         # saves FII/DII cash figures every evening; fills positions history once
    from . import news
    news.start_background()           # filings, central banks and publishers' feeds every 10 minutes
    from . import jobs
    jobs.start_background()           # data checks run by themselves after each month end, outside market hours
    from . import automation
    automation.start_background()     # scans: once after each market close (sessions.py)
    from .funds import watch
    watch.start_background()          # watched funds: big deals by their house and new monthly portfolios, every 30 min


@app.exception_handler(HTTPException)
async def public_error(request: Request, exc: HTTPException):
    detail = exc.detail
    if isinstance(detail, str) and not request.url.path.startswith(visibility.PRIVATE + visibility.PERSONAL):
        detail = visibility.error_message(detail)
    return JSONResponse({"detail": detail}, exc.status_code, headers=exc.headers)


@app.middleware("http")
async def password_gate(request: Request, call_next):
    token = visibility.request_path.set(request.url.path)
    try:
        response = await _authorize(request, call_next)
        if request.url.path.startswith(visibility.PRIVATE):
            response.headers["Cache-Control"] = "private, no-store"
        return response
    finally:
        visibility.request_path.reset(token)


async def _authorize(request, call_next):
    """Accounts on (any account exists): every /api call needs a signed-in person, and members can't open the
    owner's private pages. Before that: EQL_PASSWORD, when set, guards every /api call (cloud)."""
    path = request.url.path
    if accounts.enabled():
        u = accounts.user_from_token(request.cookies.get(accounts.COOKIE))
        tok = accounts.set_current(u)
        try:
            if not u and (not access.is_open(path) or path.startswith(visibility.PRIVATE)):
                return JSONResponse({"detail": "Please sign in", "login": True, "accounts": True}, status_code=401)
            if u and not accounts.is_owner(u) and path.startswith(accounts.OWNER_ONLY + visibility.PRIVATE):
                return JSONResponse({"detail": "Only the owner of this EquityLens can open this."}, status_code=403)
            return await call_next(request)
        finally:
            accounts._current.reset(tok)
    if access.password() and not access.is_open(path) and not access.check(request.cookies.get(access.COOKIE)):
        return JSONResponse({"detail": "Please sign in", "login": True}, status_code=401)
    if path.startswith(visibility.PRIVATE):
        return JSONResponse({"detail": "Owner sign-in required."}, status_code=403)
    return await call_next(request)


def _https(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


def _signed_in(u: dict, request: Request, body: Optional[dict] = None, redirect: Optional[str] = None):
    token = accounts.new_session(u["id"], request.headers.get("user-agent", ""))
    r = RedirectResponse(redirect, status_code=303) if redirect else JSONResponse(body or {"ok": True, "user": accounts.public_user(u)})
    r.set_cookie(accounts.COOKIE, token, max_age=accounts.SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=_https(request))
    return r


def _acc(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except accounts.AccountError as e:
        raise HTTPException(e.status, str(e)) from e


def _owner() -> dict:
    u = accounts.current()
    if not u:
        raise HTTPException(401, "Please sign in")
    if not accounts.is_owner(u):
        raise HTTPException(403, "Only the owner of this EquityLens can do this.")
    return u


def _me() -> dict:
    u = accounts.current()
    if not u:
        raise HTTPException(400, "Sign-in isn't turned on in this EquityLens.")
    return u


@app.get("/api/auth")
def auth_status(request: Request):
    if accounts.enabled():
        u = accounts.current()
        return {"required": True, "ok": bool(u), "accounts": True, "user": accounts.public_user(u),
                "github": accounts.public_github()["enabled"]}
    local = access.is_local(request.client.host if request.client else None, request.headers)
    pw_ok = access.check(request.cookies.get(access.COOKIE))
    return {"required": bool(access.password()), "ok": pw_ok, "accounts": False, "user": None, "github": False,
            "can_setup": local or (bool(access.password()) and pw_ok)}


@app.post("/api/auth/setup")
def auth_setup(request: Request, body: dict = Body(...)):
    """Create the owner account (turns sign-in on). Only from this computer, or after the EQL_PASSWORD sign-in."""
    local = access.is_local(request.client.host if request.client else None, request.headers)
    if not (local or (access.password() and access.check(request.cookies.get(access.COOKIE)))):
        raise HTTPException(403, "Turn on sign-in from the computer running EquityLens.")
    u = _acc(accounts.setup_owner, body.get("email"), body.get("name"), body.get("password"))
    log.info("sign-in turned on; owner %s", u["email"])
    return _signed_in(u, request)


@app.post("/api/auth/login")
def auth_login(request: Request, body: dict = Body(...)):
    if not accounts.enabled():
        raise HTTPException(400, "Sign-in isn't turned on yet.")
    ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "")
    return _signed_in(_acc(accounts.login, body.get("email"), body.get("password"), ip), request)


@app.post("/api/auth/register")
def auth_register(request: Request, body: dict = Body(...)):
    if not accounts.enabled():
        raise HTTPException(400, "Sign-in isn't turned on yet.")
    return _signed_in(_acc(accounts.register, body.get("email"), body.get("name"), body.get("password")), request)


@app.post("/api/auth/logout")
def auth_logout(request: Request):
    accounts.end_session(request.cookies.get(accounts.COOKIE))
    access.revoke(request.cookies.get(access.COOKIE))
    r = JSONResponse({"ok": True})
    r.delete_cookie(accounts.COOKIE)
    r.delete_cookie(access.COOKIE)
    return r


@app.post("/api/auth/password")
def auth_password(body: dict = Body(...)):
    _acc(accounts.change_password, _me(), body.get("old", ""), body.get("new", ""))
    return {"ok": True}


def _callback_url(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}/api/auth/github/callback"


@app.get("/api/auth/github/start")
def auth_github_start(request: Request):
    gh = accounts.github_settings()
    if not accounts.public_github()["enabled"]:
        raise HTTPException(400, "GitHub sign-in isn't set up. The owner adds it in Settings → Accounts.")
    state = secrets.token_urlsafe(24)
    from urllib.parse import urlencode
    url = "https://github.com/login/oauth/authorize?" + urlencode({"client_id": gh["client_id"], "redirect_uri": _callback_url(request),
                                                                  "scope": "read:user user:email", "state": state, "allow_signup": "false"})
    r = RedirectResponse(url, status_code=303)
    r.set_cookie("eql_gh_state", state, max_age=600, httponly=True, samesite="lax", secure=_https(request))
    return r


@app.get("/api/auth/github/callback")
def auth_github_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    from urllib.parse import quote as _q
    expected = request.cookies.get("eql_gh_state") or ""
    if error or not code or not state or not hmac.compare_digest(state, expected):
        return RedirectResponse("/#/signin?error=" + _q(error or "GitHub sign-in was cancelled or expired. Try again."), status_code=303)
    try:
        gh = accounts.github_user(code, _callback_url(request))
        u = accounts.github_login(gh, signed_in=accounts.current())
    except accounts.AccountError as e:
        return RedirectResponse("/#/signin?error=" + _q(str(e)), status_code=303)
    except Exception as e:  # noqa: BLE001 - GitHub unreachable
        log.warning("GitHub sign-in failed: %s", e)
        return RedirectResponse("/#/signin?error=" + _q("Couldn't reach GitHub. Try again."), status_code=303)
    r = _signed_in(u, request, redirect="/#/account" if accounts.current() else "/")
    r.delete_cookie("eql_gh_state")
    return r


@app.get("/api/auth/github/config")
def auth_github_config_get(request: Request):
    _owner()
    return accounts.public_github() | {"callback_url": _callback_url(request)}


@app.post("/api/auth/github/config")
def auth_github_config_save(request: Request, body: dict = Body(...)):
    _owner()
    return accounts.save_github_settings(body.get("client_id", ""), body.get("client_secret")) | {"callback_url": _callback_url(request)}


@app.get("/api/auth/people")
def auth_people():
    _owner()
    return accounts.people()


@app.post("/api/auth/invites")
def auth_invite(body: dict = Body(...)):
    u = _owner()
    return _acc(accounts.invite, body.get("who", ""), u["id"])


@app.delete("/api/auth/invites/{who}")
def auth_uninvite(who: str):
    _owner()
    accounts.remove_invite(who)
    return {"ok": True}


@app.delete("/api/auth/users/{uid}")
def auth_remove_user(uid: int):
    _acc(accounts.remove_user, uid, _owner())
    return {"ok": True}


@app.get("/api/me/data")
def me_data():
    return accounts.get_data(_me()["id"])


@app.put("/api/me/data/{key}")
def me_data_put(key: str, body=Body(...)):
    _acc(accounts.put_data, _me()["id"], key, body)
    return {"ok": True}


@app.get("/api/me/export")
def me_export():
    return accounts.export(_me())


@app.post("/api/login")
def login(request: Request, body: dict = Body(...)):
    if not access.password():
        return {"ok": True}
    ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "")
    if access.limited(ip):
        raise HTTPException(429, "Too many wrong tries. Wait 10 minutes and try again.")
    if not hmac.compare_digest(str(body.get("password", "")), access.password()):
        access.record_fail(ip)
        time.sleep(0 if config.DEMO else 1.5)
        raise HTTPException(401, "Wrong password")
    r = JSONResponse({"ok": True})
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    r.set_cookie(access.COOKIE, access.token(), max_age=90 * 86400, httponly=True, samesite="lax", secure=https)
    return r


@app.post("/api/logout")
def logout(request: Request):
    return auth_logout(request)


@app.post("/api/shutdown")
def shutdown(request: Request):
    """Used by "Stop EquityLens.vbs". Only from this computer."""
    if not access.is_local(request.client.host if request.client else None, request.headers):
        raise HTTPException(403, "Only from this computer")
    log.info("shutdown requested")
    threading.Timer(0.4, lambda: os._exit(0)).start()
    return {"ok": True}


@app.get("/api/network")
def network(request: Request):
    return access.network_info(request.headers.get("host", ""))


@app.get("/api/logs")
def logs(lines: int = 300):
    return access.tail_logs(lines)


def ui_build() -> str | None:
    """Name of the JavaScript bundle the current index.html points to (changes with every build)."""
    try:
        m = re.search(r"assets/(index-[\w-]+\.js)", (config.STATIC_DIR / "index.html").read_text(encoding="utf-8"))
        return m.group(1) if m else None
    except OSError:
        return None


@app.middleware("http")
async def desktop_drain(request: Request, call_next):
    # Some GETs start lazy refreshes. Admit work before the drain or retry after restart.
    path = request.url.path
    if not desktop_updates.current() or not path.startswith("/api/") or path in {
        "/api/health", "/api/desktop-update", "/api/fno-scanner/status", "/api/scan/status",
        "/api/automation/running", "/api/desktop-update/apply",
    }:
        return await call_next(request)
    with desktop_updates.admit() as allowed:
        if allowed:
            return await call_next(request)
    return JSONResponse({"detail": "Preparing the EquityLens update."}, 503,
                        headers={"Retry-After": "5"})


def _desktop_owner(request: Request):
    host = request.headers.get("host", "")
    if host not in {f"localhost:{config.PORT}", f"127.0.0.1:{config.PORT}", f"[::1]:{config.PORT}"} or not access.is_local(
            request.client.host if request.client else None, request.headers):
        raise HTTPException(403, "Open EquityLens on this laptop to update.")
    if accounts.enabled():
        _owner()
    if request.method == "POST" and (request.headers.get("origin") != f"http://{host}"
                                     or request.headers.get("x-equitylens-update") != "1"):
        raise HTTPException(403, "Use the update button in EquityLens.")


@app.get("/api/desktop-update")
def desktop_update(request: Request):
    _desktop_owner(request)
    return desktop_updates.status()


@app.post("/api/desktop-update/check")
def desktop_update_check(request: Request):
    _desktop_owner(request)
    return desktop_updates.check_now()


@app.post("/api/desktop-update/apply")
def desktop_update_apply(request: Request):
    _desktop_owner(request)
    try:
        return desktop_updates.apply()
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/health")
def health():
    return {"ok": True, "desktop_version": desktop_updates.current(), "ui": ui_build()}


@app.get("/api/search")
def search(q: str = Query(..., min_length=1), market: str = "IN"):
    if market.upper() == "US":
        try:
            return {"results": us.search(q), "source": "sec"}
        except us.USFetchError as e:
            raise HTTPException(502, str(e))
    try:
        res = scraper.search(q)
        if res:
            return {"results": res[:12], "source": "live"}
    except Exception as e:  # noqa: BLE001
        logging.warning("search failed, using local list: %s", e)
    return {"results": universe.local_search(q), "source": "local"}


@app.get("/api/stock/{symbol}")
def stock(symbol: str, refresh: bool = False):
    try:
        rep = service.build_report(symbol, refresh=refresh)
        rep["fno"] = enrich.fno_info(rep.get("symbol") or symbol)
        return rep
    except scraper.NotFound:
        raise HTTPException(404, f"'{symbol}' not found. Search by company name and pick from the list.")
    except us.USNoFinancials as e:            # fresh IPO, SPAC, fund...: a profile page instead of an error
        return {"symbol": e.profile["symbol"], "profile": e.profile, "market": "US"}
    except us.USFetchError as e:
        raise HTTPException(404 if ("isn't a US-listed" in str(e) or "Not found" in str(e)) else 502, str(e))
    except scraper.FetchError as e:
        raise HTTPException(502, str(e))


@app.get("/api/chart/{symbol}")
def chart(symbol: str, interval: str = "1d", refresh: bool = False):
    if interval not in ("1d", "1wk"):
        raise HTTPException(400, "interval must be 1d or 1wk")
    try:
        return technicals.build(symbol, interval, refresh)
    except scraper.FetchError as e:
        raise HTTPException(502, str(e))


# ------------------------------------------------------------ AI
def _report_and_tech(symbol: str):
    try:
        rep = service.build_report(symbol)
    except (scraper.FetchError, us.USFetchError) as e:
        raise HTTPException(502, str(e))
    try:
        tech = technicals.build(rep["symbol"])
    except Exception:  # noqa: BLE001 - technicals are optional context
        tech = None
    return rep, tech


def _ai(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except ai.AIError as e:
        raise HTTPException(400, str(e))


@app.get("/api/settings/sec")
def sec_identity_get():
    from . import us
    return us.identity()


@app.post("/api/settings/sec")
def sec_identity_save(body: dict = Body(...)):
    from . import us
    try:
        return us.set_identity(body.get("name", ""), body.get("email", ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/ai/settings")
def ai_settings():
    return ai.public_settings()


@app.post("/api/ai/settings")
def ai_settings_save(body: dict = Body(...)):
    return ai.save_settings(body)


@app.get("/api/ai/gemini-models")
def ai_gemini_models():
    return {"models": _ai(ai.list_gemini_models)}


@app.post("/api/ai/test")
def ai_test():
    t = time.time()
    txt = _ai(ai.complete, "You are a connection test.", [{"role": "user", "content": "Reply with just: OK"}], 20)
    return {"ok": True, "reply": txt[:60], "model": ai.answered_label(), "seconds": round(time.time() - t, 1)}


@app.post("/api/ai/note/{symbol}")
def ai_note(symbol: str, refresh: bool = False):
    rep, tech = _report_and_tech(symbol)
    return _ai(ai.research_note, rep, tech, refresh)


@app.post("/api/ai/chat/{symbol}")
def ai_chat(symbol: str, body: dict = Body(...)):
    rep, tech = _report_and_tech(symbol)
    return _ai(ai.chat, rep, tech, body.get("messages") or [], str(body.get("focus") or ""))


def _sse(gen):
    def wrap():
        try:
            for ev in gen:
                yield f"data: {json.dumps(visibility.public_data(ev), default=str)}\n\n"
        except ai.AIError as e:
            yield f"data: {json.dumps({'type': 'error', 'error': visibility.error_message(e)})}\n\n"
        except Exception as e:  # noqa: BLE001
            yield f"data: {json.dumps({'type': 'error', 'error': visibility.error_message(e)[:200]})}\n\n"
    return StreamingResponse(wrap(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/ai/stream/note/{symbol}")
def ai_stream_note(symbol: str, refresh: bool = False):
    rep, tech = _report_and_tech(symbol)
    return _sse(ai.stream_note(rep, tech, refresh))


_AI_CTX: dict = {}       # symbol -> (time, report, technicals): a chat's follow-up questions reuse the report read for the first


def _ai_context(symbol: str):
    k = symbol.upper()
    hit = _AI_CTX.get(k)
    if hit and time.time() - hit[0] < 600:
        return hit[1], hit[2]
    rep, tech = _report_and_tech(symbol)
    if len(_AI_CTX) > 50:
        _AI_CTX.clear()
    _AI_CTX[k] = (time.time(), rep, tech)
    return rep, tech


@app.post("/api/ai/stream/chat/{symbol}")
def ai_stream_chat(symbol: str, body: dict = Body(...)):
    def gen():
        # say what is happening at once, so the page never sits on a silent "Thinking…"
        k = symbol.upper()
        if not (_AI_CTX.get(k) and time.time() - _AI_CTX[k][0] < 600):
            yield {"type": "status", "text": "Reading the stock report…"}
        try:
            rep, tech = _ai_context(symbol)
        except HTTPException as e:
            raise ai.AIError(str(e.detail)) from e
        yield {"type": "status", "text": f"Asking {ai.model_label(ai.load_settings()).split(' · ')[0]}…"}
        yield from ai.stream_chat(rep, tech, body.get("messages") or [], str(body.get("focus") or ""))
    return _sse(gen())


@app.post("/api/ai/stream/debate/{symbol}")
def ai_stream_debate(symbol: str, refresh: bool = False):
    rep, tech = _report_and_tech(symbol)
    return _sse(ai.stream_debate(rep, tech, refresh))


@app.get("/api/premarket")
def premarket_get(market: str = "IN", refresh: bool = False):
    try:
        return premarket.build(market, refresh)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Pre-market data not available: {e}") from e


@app.get("/api/premarket/desk")
def research_desk(sid: str = ""):
    from . import session_research as desk
    replay = bool(sid)
    if sid:
        snapshot = desk.read(sid)
        if not snapshot:
            raise HTTPException(404, "Snapshot unavailable.")
    else:
        try:
            sid, snapshot = desk.current()
        except Exception as e:
            raise HTTPException(502, "Market snapshot unavailable. Retry in a minute.") from e
    from . import intraday
    day = None if replay else intraday.latest_day()
    return {"id": sid, "snapshot": snapshot, "history": desk.recent(),
            "reconstructed_checks": intraday.replay(snapshot),
            "ledger_day": day, "ledger": intraday.ledger(day) if day else []}


@app.post("/api/portfolio/session-exposure")
def session_exposure(response: Response):
    # Owner-only portfolio namespace. No holding data in the snapshot, model or offline GET cache.
    from .funds import mycas
    response.headers["Cache-Control"] = "no-store"
    unavailable = []
    try:
        x = portfolio.xray("IN")
    except Exception:
        x = {"rows": []}
        unavailable.append("Broker holdings")
    try:
        funds = mycas.xray()
    except Exception:
        funds = {}
        unavailable.append("Mutual funds")
    look = funds.get("look") or {}
    return {"rows": [{k: r.get(k) for k in ("symbol", "isin", "value", "fund", "synced")} for r in x["rows"]],
            "unavailable": unavailable, "fund_status": funds.get("status"),
            "loading": len(look.get("loading") or []), "skipped": len(look.get("skipped") or []),
            "total": funds.get("total", 0), "stocks": [{k: r.get(k) for k in ("isin", "name", "pct")}
                                                       for r in look.get("stocks", [])],
            "period": (funds.get("period") or {}).get("to"), "coverage": look.get("covered_pct"),
            "months": sorted(set(d["month"] for d in look.get("done", []) if d.get("month"))),
            "missing": len(funds.get("missing") or [])}


@app.post("/api/ai/session-evidence")
def research_evidence(body: dict = Body(...)):
    from . import session_research as desk
    snapshot = desk.read(body.get("id"))
    if not snapshot:
        raise HTTPException(404, "Snapshot unavailable.")
    focus = body.get("focus")
    if not isinstance(focus, str):
        raise HTTPException(400, "Select a question.")
    try:
        return desk.choose(snapshot, focus, ai.complete)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/premarket/backtest")
def premarket_backtest():
    from . import nextday

    def run():
        premarket.backtest()
        nextday.backtest2()
    threading.Thread(target=run, daemon=True).start()
    return {"started": True}


@app.post("/api/ai/premarket")
def ai_premarket(market: str = "IN", refresh: bool = False):
    return _ai(ai.premarket_brief, premarket.build(market), refresh)


@app.get("/api/automation")
def automation_get():
    from . import automation
    return automation.status()


@app.post("/api/automation/mode")
def automation_mode(value: str = "auto"):
    from . import automation
    try:
        return automation.set_mode(value)
    except KeyError:
        raise HTTPException(400, "mode is auto or manual")


@app.post("/api/automation/run-all")
def automation_run_all():
    from . import automation
    return automation.run_all()


@app.post("/api/automation/run/{task}")
def automation_run(task: str):
    from . import automation
    try:
        return automation.run_now(task)
    except KeyError:
        raise HTTPException(404, "No such scan")


@app.get("/api/automation/running")
def automation_running():
    """Compact progress for authenticated owner diagnostics."""
    from . import automation
    st = automation.status_cached()
    return {"overall": st["overall"], "mode": st["mode"],
            "running": [{"id": r["id"], "name": r["name"], "progress": r["progress"], "eta_s": r["eta_s"]} for r in st["tasks"] if r["running"]],
            "queued": [r["name"] for r in st["tasks"] if r["queued"]]}


@app.post("/api/automation/{task}")
def automation_set(task: str, on: bool = True):
    from . import automation
    try:
        return automation.set_enabled(task, on)
    except KeyError:
        raise HTTPException(404, "No such task")


@app.get("/api/term/stock/{symbol}")
def term_stock(symbol: str):
    from . import terminal
    return terminal.stock(symbol)


@app.get("/api/term/fno/{symbol}")
def term_fno(symbol: str, expiry: Optional[str] = None):
    from . import terminal
    return terminal.fno(symbol, expiry)


@app.get("/api/term/candles/{symbol}")
def term_candles(symbol: str, frame: str = "5m"):
    from . import terminal
    try:
        return terminal.candles(symbol, frame)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Prices not available: {e}")


@app.get("/api/term/studies/{symbol}")
def term_studies_get(symbol: str):
    from . import term_studies
    try:
        return term_studies.studies(symbol)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Daily candles not available: {e}")


@app.get("/api/term/levels/{symbol}")
def term_levels_get(symbol: str, frame: str = "5m", day: str = ""):
    from . import term_studies
    try:
        return term_studies.levels(symbol, frame, day or None)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Candles for the levels not available: {e}")


@app.get("/api/term/events/{symbol}")
def term_events_get(symbol: str):
    from . import term_studies
    return term_studies.events(symbol)


# ---------------------------------------------------------------- order flow (the user's own Fyers / Upstox feed)
@app.get("/api/orderflow/status")
def orderflow_status():
    from . import orderflow
    return orderflow.status()


@app.post("/api/orderflow/settings")
def orderflow_settings(body: dict = Body(...)):
    from . import orderflow
    try:
        return orderflow.save_settings(body.get("broker"), body.get("big_lots"))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/orderflow/watch/{symbol}")
def orderflow_watch(symbol: str):
    from . import orderflow
    try:
        return orderflow.watch(symbol)
    except (ValueError, requests.RequestException) as e:
        raise HTTPException(409, str(e)) from e


@app.get("/api/orderflow/data/{symbol}")
def orderflow_data(symbol: str, tf: int = 1, row: float = 0, day: str = "", lots: bool = False):
    from . import orderflow
    return orderflow.data(symbol, max(1, min(60, tf)), row, day or None, lots)


@app.get("/api/term/watch")
def term_watch(symbols: str = ""):
    from . import terminal
    return terminal.watch(symbols.split(","))


@app.get("/api/stream/terminal/{symbol}")
async def term_stream(symbol: str, request: Request, frame: str = "5m", nse: bool = True):
    from . import terminal

    async def gen():
        for _ in range(120):
            if await request.is_disconnected():
                break
            payload = {"ts": time.time()}
            try:
                if nse:
                    payload["stock"] = await asyncio.to_thread(terminal.stock, symbol)
                payload["candles"] = await asyncio.to_thread(terminal.candles, symbol, frame)
            except Exception as e:  # noqa: BLE001
                payload["error"] = str(e)[:160]
            yield f"data: {json.dumps(visibility.public_data(payload), default=str)}\n\n"
            await asyncio.sleep(3)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/stream/scan")
async def scan_stream(request: Request):
    async def gen():
        for _ in range(600):
            if await request.is_disconnected():
                break
            st = service.scan_status()
            yield f"data: {json.dumps(st, default=str)}\n\n"
            if not st.get("running"):
                break
            await asyncio.sleep(2)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/today")
def today_get(market: str = "IN", symbols: str = ""):
    from . import today
    return today.get(market.upper(), symbols)


@app.get("/api/jobs/auto")
def jobs_auto():
    from . import jobs
    return jobs.auto_status()


@app.post("/api/jobs/auto/{name}")
def jobs_auto_set(name: str, on: bool = True):
    from . import jobs
    try:
        return jobs.set_auto(name, on)
    except KeyError:
        raise HTTPException(404, "No such job")


@app.get("/api/jobs/{name}")
def job_status(name: str):
    from . import jobs
    try:
        return jobs.status(name)
    except KeyError:
        raise HTTPException(404, "No such job")


@app.post("/api/jobs/{name}/start")
def job_start(name: str):
    from . import jobs
    try:
        return jobs.start(name)
    except KeyError:
        raise HTTPException(404, "No such job")


@app.get("/api/funds/search")
def funds_search(q: str = ""):
    from .funds import data
    try:
        return {"rows": data.search(q)}
    except data.FundError as e:
        raise HTTPException(503, str(e))


@app.get("/api/funds/scheme/{code}")
def funds_scheme(code: str):
    from .funds import data
    try:
        return data.fund_page(code)
    except data.FundError as e:
        raise HTTPException(503, str(e))


@app.get("/api/funds/scheme/{code}/sip")
def funds_sip(code: str, amount: float = 5000, day: int = 8, start: str = "", step_up: float = 0):
    from .funds import data
    if not 100 <= amount <= 10_000_000 or not 1 <= day <= 28 or not 0 <= step_up <= 100:
        raise HTTPException(400, "Amount ₹100 to ₹1 crore, day 1 to 28, step-up 0 to 100%.")
    try:
        start = start or (data._today() - __import__("datetime").timedelta(days=5 * 365)).isoformat()
        return data.sip_for(code, amount, day, start[:10], step_up)
    except data.FundError as e:
        raise HTTPException(503, str(e))


@app.get("/api/funds/scheme/{code}/holdings")
def funds_holdings(code: str):
    from .funds import data, portfolios
    s = data.scheme(code)
    if not s:
        raise HTTPException(404, "No scheme with this code in AMFI's list.")
    try:
        deals = data.house_deals(s.get("amc"))
    except Exception:  # noqa: BLE001
        deals = []
    return portfolios.holdings_for(s, deals)


@app.get("/api/funds/scheme/{code}/managers")
def funds_managers(code: str):
    from .funds import data, managers
    s = data.scheme(code)
    if not s:
        raise HTTPException(404, "No scheme with this code in AMFI's list.")
    return managers.managers_for(s)


@app.post("/api/funds/mycas")
def funds_mycas_upload(body: dict = Body(...)):
    import base64 as b64
    from .funds import mycas
    try:
        raw = b64.b64decode(body.get("data", ""))
    except ValueError:
        raise HTTPException(400, "Could not read the file")
    if not raw.startswith(b"%PDF"):
        raise HTTPException(400, "This is not a PDF. Upload the CAS PDF from CAMS or KFintech.")
    if len(raw) > 15_000_000:
        raise HTTPException(400, "File too large (max 15 MB)")
    try:
        mycas.read_pdf(raw, body.get("password") or "")
    except mycas.CasError as e:
        raise HTTPException(400, str(e))
    return mycas.xray()


@app.get("/api/funds/mycas")
def funds_mycas():
    from .funds import mycas
    return mycas.xray()


@app.delete("/api/funds/mycas")
def funds_mycas_forget():
    from .funds import mycas
    mycas.forget()
    return {"status": "empty"}


@app.get("/api/bonds")
def bonds_desk(force: bool = False):
    from .funds import bonds
    return bonds.desk(force)


@app.get("/api/etfs")
def etf_desk(force: bool = False):
    from .funds import etfs
    return etfs.desk(force)


@app.get("/api/etfs/tracking")
def etf_tracking(asset: str):
    from .funds import etfs
    return etfs.tracking(asset)


@app.get("/api/etfs/history")
def etf_history(symbol: str):
    from .funds import etfs
    return etfs.history(symbol)


@app.get("/api/etfs/metal")
def etf_metal(kind: str = "gold"):
    from .funds import etfs
    return etfs.metal(kind)


def _pdf(maker, *args):
    from .pdfreport import make
    try:
        pdf, name = getattr(make, maker)(*args)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        logging.exception("PDF report failed")
        raise HTTPException(502, f"The PDF report could not be built: {type(e).__name__}: {str(e)[:200]}")
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@app.get("/api/report/stock/{symbol}")
def report_stock(symbol: str):
    return _pdf("stock_pdf", symbol.upper())


@app.get("/api/report/fund/{code}")
def report_fund(code: str):
    return _pdf("fund_pdf", code)


@app.get("/api/report/compare")
def report_compare(codes: str):
    cs = [c for c in codes.split(",") if c][:4]
    if len(cs) < 2:
        raise HTTPException(400, "Pick at least two funds.")
    return _pdf("compare_pdf", cs)


@app.get("/api/funds/commodities")
def funds_commodities():
    from .funds import commodities
    return {**commodities.cards(), "demo": config.DEMO}


@app.get("/api/funds/categories")
def funds_categories():
    from .funds import leaders
    return {"categories": leaders.categories()}


@app.get("/api/funds/leaders")
def funds_leaders(category: str, match: str = ""):
    from .funds import leaders
    if len(match) > 60:
        raise HTTPException(400, "match too long")
    return leaders.leaders(category, match)


@app.get("/api/funds/compare")
def funds_compare(codes: str):
    from .funds import compare, data
    try:
        return compare.compare(codes.split(","))
    except data.FundError as e:
        raise HTTPException(400, str(e))


@app.get("/api/funds/overlap")
def funds_overlap(a: str, b: str):
    from .funds import data, portfolios
    sa, sb = data.scheme(a), data.scheme(b)
    if not sa or not sb:
        raise HTTPException(404, "Both funds must be AMFI scheme codes.")
    ha, hb = portfolios.holdings_for(sa, []), portfolios.holdings_for(sb, [])
    if "loading" in (ha.get("status"), hb.get("status")):
        return {"status": "loading"}
    ov = portfolios.overlap(ha, hb)
    if not ov:
        return {"status": "unavailable", "reason": ha.get("reason") if ha.get("status") != "ready" else hb.get("reason"),
                "a": sa["name"], "b": sb["name"]}
    return {"status": "ready", "a": sa["name"], "b": sb["name"], **ov}


@app.get("/api/funds/alerts")
def funds_alerts():
    from .funds import watch
    return watch.alerts_list()


@app.post("/api/funds/watch")
def funds_watch(body: dict):
    from .funds import watch
    code, on = str(body.get("code") or ""), bool(body.get("on"))
    try:
        funds = watch.set_watch(code, on)
    except ValueError as e:
        raise HTTPException(404, str(e))
    if on:
        watch.first_check_later(code)
    return {"watched": funds}


@app.get("/api/funds/sourcecheck")
def funds_sourcecheck():
    from .funds import sourcecheck
    return sourcecheck.status()


@app.post("/api/funds/sourcecheck/start")
def funds_sourcecheck_start():
    from .funds import sourcecheck
    return sourcecheck.start()


@app.get("/api/pricemap/{symbol}")
def pricemap_get(symbol: str, refresh: bool = False):
    from . import pricemap
    try:
        rep = service.build_report(symbol)
        bars, src, ohlc = technicals.get_bars(rep["symbol"])
    except scraper.NotFound:
        raise HTTPException(404, f"'{symbol}' not found.")
    except (scraper.FetchError, us.USFetchError) as e:
        raise HTTPException(502, str(e))
    try:
        out = pricemap.build(rep, bars, refresh)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {**out, "price_source": src, "real_ohlc": ohlc}


@app.post("/api/ai/pricemap/{symbol}")
def ai_pricemap(symbol: str, refresh: bool = False):
    pm = pricemap_get(symbol)
    rep, _ = _report_and_tech(symbol)
    return _ai(ai.pricemap_research, rep, pm, refresh)


@app.post("/api/ai/entry/{symbol}")
def ai_entry(symbol: str, refresh: bool = False):
    rep, tech = _report_and_tech(symbol)
    return _ai(ai.entry_research, rep, tech, refresh)


@app.post("/api/ai/guidance/{symbol}")
def ai_guidance(symbol: str, refresh: bool = False):
    rep, _ = _report_and_tech(symbol)
    return _ai(ai.guidance_check, rep, refresh)


@app.post("/api/ai/debate/{symbol}")
def ai_debate(symbol: str, refresh: bool = False):
    rep, tech = _report_and_tech(symbol)
    return _ai(ai.debate, rep, tech, refresh)


@app.post("/api/ai/doc/{symbol}")
def ai_doc(symbol: str, body: dict = Body(...)):
    url = body.get("url") or ""
    if not body.get("document_id") and not url.startswith("http"):
        raise HTTPException(400, "Missing document link.")
    rep, _ = _report_and_tech(symbol)
    allowed = {it.get("url") for g in rep["company"].get("documents", []) for it in g["items"]} | {
        l["url"] for g in rep["company"].get("documents", []) for it in g["items"] for l in it.get("links", [])}
    if body.get("document_id"):
        url = next((u for u in allowed if u and visibility.document_id(u) == body["document_id"]), "")
    if not url or url not in allowed:
        raise HTTPException(400, "Only this stock's own report links can be read.")
    try:
        return _ai(ai.read_document, rep, url, body.get("title", ""))
    except requests.RequestException as e:
        raise HTTPException(502, f"Couldn't download the document: {e.__class__.__name__}")


@app.post("/api/ai/chart/{symbol}")
def ai_chart(symbol: str, interval: str = "1d"):
    rep, _ = _report_and_tech(symbol)
    try:
        tech = technicals.build(rep["symbol"], interval)
    except scraper.FetchError as e:
        raise HTTPException(502, str(e))
    return _ai(ai.explain_chart, rep, tech)


@app.post("/api/ai/picks")
def ai_picks(body: dict = Body(...)):
    syms = [s.upper() for s in body.get("symbols") or []][:15]
    rows = {r["symbol"]: r for r in store.all_rankings()}
    picked = [rows[s] for s in syms if s in rows]
    if not picked:
        raise HTTPException(400, "Company scores are not available yet.")
    return _ai(ai.explain_picks, picked, body.get("title") or "Top Picks")


@app.get("/api/movers")
def movers_get(market: str = "IN", tf: str = "1D", universe: str = ""):
    d = movers.get(market, tf, universe.upper())
    for r in d.get("rows", []):
        r.pop("spark_t", None)        # the page draws the sparkline from prices only; dates were ~1/3 of the download
    return d


@app.get("/api/dashboard")
def dashboard_get(market: str = "IN"):
    """Market pulse, breadth and index pulse. Each part fails on its own with its reason."""
    from . import dashboard
    mk = market.upper()
    out: dict = {"market": mk, "demo": config.DEMO}
    for k, fn in (("pulse", dashboard.pulse), ("breadth", dashboard.breadth), ("indices", dashboard.index_pulse)):
        try:
            out[k] = fn(mk)
        except Exception as e:  # noqa: BLE001
            out[k] = {"error": str(e)[:200]}
    return out


@app.get("/api/dashboard/rotation")
def dashboard_rotation(market: str = "IN", frame: str = "daily"):
    from . import dashboard
    return dashboard.rotation(market, "weekly" if frame == "weekly" else "daily")


@app.get("/api/patterns")
def patterns_get(market: str = "IN", universe: str = ""):
    """Chart patterns, gaps and candlesticks found on each stock's real candles, with the written rules and the tested record."""
    from . import patterns
    mk = market.upper()
    hit = store.get_company(f"PATTERNS::{mk}")
    st = movers.STATE.get(mk, {})
    if not hit:
        movers.get(mk)        # starts the price refresh when it is allowed and due; patterns are built with it
        st = movers.STATE.get(mk, {})
        return {"market": mk, "rows": [], "record": None, "updated": None,
                "names": patterns.NAMES, "rules": patterns.RULES,
                "candles": {k: {"name": v[0], "dir": v[1], "rule": v[2]} for k, v in patterns.CANDLES.items()}, "cfg": patterns.CFG,
                "status": {"running": st.get("running", False), "done": st.get("done"), "total": st.get("total")}}
    d = hit[1]
    rows = d.get("rows", [])
    u = universe.upper()
    if mk == "IN":
        member = universe_mod.membership()
        lots = enrich.fno()
        for r in rows:
            r["idx"] = member.get(r["symbol"], [])
            r["fno"] = r["symbol"] in lots
        if u in ("N50", "N100", "N500"):
            rows = [r for r in rows if u in r["idx"]]
    elif u in ("SP500", "NDX"):
        rows = [r for r in rows if u in (r.get("idx") or [])]
    return {"market": mk, "rows": rows, "record": d.get("record"), "updated": d.get("updated"), "stocks": d.get("stocks"),
            "universe": d.get("universe"), "us_min_cap": config.US_MIN_CAP, "names": patterns.NAMES, "rules": patterns.RULES,
            "candles": {k: {"name": v[0], "dir": v[1], "rule": v[2]} for k, v in patterns.CANDLES.items()}, "cfg": patterns.CFG,
            "status": {"running": st.get("running", False), "done": st.get("done"), "total": st.get("total")}}


def _score_parts():
    from . import patterns
    return [{"key": k, "label": l, "max": m} for k, l, m in patterns.SCORE_PARTS]


@app.get("/api/scanners")
def scanners_get(market: str = "IN", universe: str = ""):
    """Every stock with its indicators and the scanners it meets today, the written rules and each scanner's tested record."""
    from . import scanners
    mk = market.upper()
    d = movers.get(mk, "1D", universe.upper())
    rows = []
    for r in d.get("rows", []):
        sc = r.get("scan")
        if not sc:
            continue
        f = r.get("fund") or {}
        rows.append({"symbol": r["symbol"], "name": r["name"], "sector": r["sector"], "price": r["price"],
                     "chg": r["ret"].get("1D"), "from_hi": r.get("from_hi"), "from_lo": r.get("from_lo"),
                     "mcap": f.get("market_cap") or r.get("mcap_nasdaq"), "fno": r.get("fno"),
                     "score": f.get("overall"), "results": sc.get("results", False), "date": sc.get("date"),
                     "tags": sc["tags"] + (["nh_5y"] if (r.get("brk") or {}).get("kind") == "5y" and r["brk"].get("held") else []),
                     "brk": r.get("brk"),
                     **{k: sc["ind"].get(k) for k in ("adr", "rs", "ti65", "lin", "turn20", "vol_x50")}})
    which = d.get("universe")
    rec = store.get_company(f"SCANTEST::{mk}::{which if mk == 'IN' else 'US'}")
    return {"market": mk, "universe": which, "session": d.get("session"), "updated": d.get("updated"), "status": d.get("status"),
            "us_min_cap": config.US_MIN_CAP,
            "rows": rows, "groups": [{"key": k, "label": l, "items": items} for k, l, items in scanners.GROUPS],
            "rules": {k: {"name": a, "short": b, "rule": c} for k, (a, b, c) in scanners.RULES.items()},
            "indicators": scanners.INDICATORS, "record": rec[1] if rec else None,
            "brk_record": ((store.get_company(f"PATTERNS::{mk}") or (0, {}))[1].get("record") or {}).get("breakouts"),
            "score_parts": _score_parts(),
            "horizons": list(scanners.HORIZONS)}


@app.get("/api/moneyflow")
def moneyflow_get(market: str = "IN", universe: str = ""):
    from . import moneyflow
    return moneyflow.get(market, universe)


@app.get("/api/moneyflow/history")
def moneyflow_history(universe: str = Query("N500", pattern="^(N50|N100|N500|ALL)$")):
    from . import flow_history
    return visibility.ResearchJSON(flow_history.get(universe))


@app.post("/api/moneyflow/history/refresh")
def moneyflow_refresh(universe: str = Query("N500", pattern="^(N50|N100|N500|ALL)$")):
    from . import flow_history
    _owner()
    return visibility.ResearchJSON(flow_history.get(universe, requested=True))


@app.get("/api/fiidii")
def fiidii_get(market: str = "IN"):
    from . import fiidii
    fiidii.ensure_demo_history()
    return dict(fiidii.us() if market.upper() == "US" else fiidii.india(), demo=config.DEMO)


@app.get("/api/ipo")
def ipo_get(market: str = "IN", refresh: bool = False):
    from . import ipo
    return ipo.us(refresh) if market.upper() == "US" else ipo.india(refresh)


@app.get("/api/ipo/history")
def ipo_history(market: str = "IN", refresh: bool = False):
    """Listings of the last 2 years: listing-day and since-listing moves, IPO-base status and (India) lock-in dates."""
    from . import ipo
    return ipo.history(market, refresh)


@app.get("/api/ipo/profiles")
def ipo_profiles(listed: str = "", issues: str = ""):
    """What each company does, its revenue split, classification and latest filing, for the IPO table.
    listed = SYM,SYM (listed companies); issues = SYM:SERIES,... (open or upcoming issues)."""
    from . import ipo_profile
    ls = [s for s in listed.split(",") if s.strip()][:400]
    iss = [tuple((x.split(":", 1) + ["EQ"])[:2]) for x in issues.split(",") if x.strip()][:60]
    return ipo_profile.get(ls, iss)


@app.get("/api/ipo/detail/{symbol}")
def ipo_detail(symbol: str, series: str = "EQ", refresh: bool = False):
    from . import ipo
    try:
        return ipo.detail(symbol, series, refresh)
    except ipo.IpoError as e:
        raise HTTPException(400, str(e))


@app.get("/api/news")
def news_get(market: str = "IN"):
    from . import news, news_links, news_pictures
    return news_links.with_links(news_pictures.with_previews(news.get(market)))


@app.get("/api/news/open/{article_id}")
def news_open(article_id: str):
    from . import news_links
    target = news_links.resolve(article_id)
    headers = {"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer"}
    if not target:
        return Response("This story is no longer available. Return to EquityLens and refresh News.",
                        status_code=410, media_type="text/plain", headers=headers)
    return RedirectResponse(target, status_code=302, headers=headers)


@app.get("/api/news/picture/{picture_id}")
def news_picture(picture_id: str):
    from . import news_pictures
    picture = news_pictures.lookup(picture_id)
    if not picture:
        return Response(status_code=404, headers={"Cache-Control": "no-store"})
    return Response(picture, media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})


@app.get("/api/news/view")
def news_view(market: str = "IN", view: str = "fno"):
    """Measured extras for one News view: F&O stocks (move since the news vs NIFTY) or commodities (today's moves)."""
    from . import news
    return news.fno_view(market) if view == "fno" else news.commodity_view(market)


@app.get("/api/news/breaking")
def news_breaking(market: str = "IN"):
    from . import news, news_links
    return news_links.with_links({"items": news.breaking_now(market)[:5]})


@app.get("/api/alerts")
def alerts_get():
    from . import alerts
    return alerts.public()


@app.post("/api/alerts")
def alerts_save(body: dict = Body(...)):
    from . import alerts
    return alerts.save(body or {})


@app.post("/api/alerts/find-chat")
def alerts_find(body: dict = Body(default={})):
    from . import alerts
    try:
        return alerts.find_chat((body or {}).get("token"))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))


@app.post("/api/alerts/test")
def alerts_test():
    from . import alerts
    try:
        return alerts.test()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))


@app.get("/api/alerts/price")
def alerts_price_list():
    from . import alerts
    return {"items": alerts.price_alerts_list()}


@app.post("/api/alerts/price")
def alerts_price_add(body: dict = Body(...)):
    from . import alerts
    try:
        return {"items": alerts.price_alert_add(body.get("sym", ""), body.get("dir", ""), float(body.get("price") or 0), bool(body.get("telegram", True)))}
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))


@app.delete("/api/alerts/price/{aid}")
def alerts_price_delete(aid: str):
    from . import alerts
    return {"items": alerts.price_alert_remove(aid)}


@app.get("/api/security/status")
def security_status():
    return {
        "vault_encrypted": True,
        "auth_mode": "accounts" if accounts.enabled() else ("password" if access.password() else "local_open"),
        "strict_cors": "*" not in _CORS_ORIGINS,
        "cors_origins": _CORS_ORIGINS,
        "sync_keys": sorted(accounts.DATA_KEYS),
    }


@app.get("/api/fiidii/stocks")
def fiidii_stocks(quarter: Optional[str] = None):
    from . import instholdings
    return instholdings.get(quarter)


@app.get("/api/watch/quotes")
def watch_quotes(symbols: str = ""):
    """Last close, 1D/1W/1M change and distance from the 52-week high for each stock in a watchlist (daily bars,
    the same cached prices as the stock pages)."""
    from concurrent.futures import ThreadPoolExecutor
    syms = [s.strip().upper() for s in symbols.split(",") if s.strip()][:150]

    def one(sym):
        try:
            bars, src, _ = technicals.get_bars(sym)
        except Exception as e:  # noqa: BLE001 - one stock failing must not hide the rest
            return {"symbol": sym, "error": str(e)[:120]}
        if not bars:
            return {"symbol": sym, "error": "no prices"}
        c = [b["c"] for b in bars]
        ret = lambda k: round((c[-1] / c[-1 - k] - 1) * 100, 2) if len(c) > k else None
        hi = max(b["h"] for b in bars[-252:])
        return {"symbol": sym, "price": round(c[-1], 2), "date": bars[-1]["t"], "ret": {"1D": ret(1), "1W": ret(5), "1M": ret(21)},
                "from_hi": round((c[-1] / hi - 1) * 100, 1) if hi else None, "source": src}
    with ThreadPoolExecutor(max_workers=6) as ex:
        return {"rows": list(ex.map(one, syms))}


@app.get("/api/heatmap")
def heatmap_get(market: str = "IN", tf: str = "1D", universe: str = ""):
    from . import heatmap
    return heatmap.get(market.upper(), tf, universe.upper())


@app.get("/api/heatmap/sector")
def heatmap_sector(sector: str, market: str = "IN"):
    from . import heatmap
    return heatmap.sector_index(market.upper(), sector)


@app.post("/api/movers/refresh")
def movers_refresh(market: str = "IN", universe: str = ""):
    return movers.refresh(market.upper(), which=universe.upper() if universe.upper() in ("N500", "ALL") else "")


@app.post("/api/ai/movers")
def ai_movers(market: str = "IN", tf: str = "1D"):
    data = movers.get(market, tf)
    if not data["rows"]:
        raise HTTPException(400, "Movers are still loading. Try again in a minute.")
    return _ai(ai.explain_movers, data)


def _start(start: Optional[str]):
    from datetime import date, datetime
    if not start:
        return datetime.now(calendars.IST).date()
    try:
        return date.fromisoformat(start)
    except ValueError:
        raise HTTPException(400, "start must be YYYY-MM-DD")


@app.get("/api/calendar/earnings")
def cal_earnings(market: str = "US", start: Optional[str] = None, days: int = 7):
    return calendars.earnings(market, _start(start), days)


@app.get("/api/calendar/economy")
def cal_economy(market: str = "US", start: Optional[str] = None, days: int = 7):
    return calendars.economy(market, _start(start), days)


@app.get("/api/calendar/next/{symbol}")
def cal_next(symbol: str):
    return {"next": calendars.next_results(scraper.clean_symbol(symbol))}


@app.post("/api/ai/calendar")
def ai_calendar(market: str = "US", start: Optional[str] = None, days: int = 7, symbols: str = ""):
    s = _start(start)
    e, c = calendars.earnings(market, s, days), calendars.economy(market, s, days)
    watch = {x.strip().upper() for x in symbols.split(",") if x.strip()}
    return _ai(ai.explain_calendar, e, c, watch)


def _flow(fn, *a):
    try:
        return fn(*a)
    except flows.FlowError as e:
        raise HTTPException(503, str(e))


@app.get("/api/flows/stock/{symbol}")
def flows_stock(symbol: str):
    return flows.for_stock(scraper.clean_symbol(symbol))


@app.get("/api/flows/delivery")
def flows_delivery(only_index: bool = True, min_turnover: float = 5.0, fno: bool = False, universe: str = ""):
    d = _flow(flows.delivery)
    names = {u["symbol"]: u.get("name") for u in universe_mod.index_list("ALL")}
    names.update({u["symbol"]: u.get("name") for u in movers._universe("IN") if u.get("name")})
    lots = enrich.fno()
    member = universe_mod.membership()
    u = universe.upper() or ("N500" if only_index else "ALL")
    rows = [r for r in d["rows"] if (not fno or r["symbol"] in lots) and (u == "ALL" or u in member.get(r["symbol"], []))]
    lists = flows.delivery_lists({**d, "rows": rows}, False, min_turnover)
    for rows in lists.values():
        for r in rows:
            r["name"] = names.get(r["symbol"]) or r["symbol"]
            r["fno"] = r["symbol"] in lots
            r["idx"] = member.get(r["symbol"], [])
    return {"demo": config.DEMO, "actions_incomplete": d.get("actions_incomplete"), "target": sessions.latest("IN"),
            "date": d["date"], "days": d["days"], "lists": {k: v[:80] for k, v in lists.items()}, "source": d["source"]}


@app.get("/api/flows/deals")
def flows_deals(day: str = Query("", pattern=r"^$|^\d{4}-\d{2}-\d{2}$")):
    d = _flow(flows.deals, day or None)
    lots = enrich.fno()
    member = universe_mod.membership()
    return {**d, "rows": [{**r, "fno": r["symbol"] in lots, "idx": member.get(r["symbol"], [])} for r in d["rows"]]}


@app.get("/api/flows/insiders")
def flows_insiders(market: str = "IN", days: int = 30, symbols: str = ""):
    if market.upper() == "US":
        syms = [scraper.clean_symbol(s) for s in symbols.split(",") if s.strip()]
        top = [r["symbol"] for r in sorted((r for r in store.all_rankings() if r.get("market") == "US"), key=lambda r: -(r.get("overall") or 0))[:15]]
        syms = list(dict.fromkeys([s for s in syms if s.startswith("US:")] + top))
        return flows.insiders_us_many(syms)
    d = _flow(flows.insiders_in, max(7, min(days, 90)))
    lots = enrich.fno()
    member = universe_mod.membership()
    return {**d, "rows": [{**r, "fno": r["symbol"] in lots, "idx": member.get(r["symbol"], [])} for r in d["rows"]]}


@app.get("/api/flows/surveillance")
def flows_surveillance():
    d = _flow(flows.surveillance)
    names = {u["symbol"]: u.get("name") for u in movers._universe("IN")}
    lots = enrich.fno()
    member = universe_mod.membership()
    rows = [{"symbol": s, "name": names.get(s) or s, "in_index": s in names, "fno": s in lots, "idx": member.get(s, []), "flags": f}
            for s, f in d["flags"].items()]
    rows.sort(key=lambda r: (not r["in_index"], -sum(x["severity"] == "high" for x in r["flags"])))
    return {"date": d["date"], "rows": rows, "source": d["source"], "demo": config.DEMO,
            "target": sessions.latest("IN"), "saved": d.get("saved", False)}


@app.get("/api/fno")
def fno_list():
    lots = enrich.fno()
    return {"count": len(lots), "lots": lots, "source": "NSE F&O market lots file"}


# ---------------------------------------------------------------- brokers (read-only) + portfolio
def _base(request: Request) -> str:
    return str(request.base_url).rstrip("/")


def _brk(fn, *a):
    try:
        return fn(*a)
    except brokers.BrokerError as e:
        raise HTTPException(400, str(e))


@app.get("/api/brokers")
def brokers_list(request: Request):
    return {"brokers": brokers.status(_base(request)), "address": _base(request),
            "keys": {"file": "backend/data/brokers.json", "encrypted": True, "in_git": False}}


@app.post("/api/brokers/{bid}/check")
def brokers_check(bid: str, request: Request):
    return _brk(brokers.check, bid, _base(request))


@app.post("/api/brokers/{bid}/config")
def brokers_config(bid: str, body: dict = Body(...)):
    _brk(brokers.configure, bid, body)
    return {"ok": True}


@app.post("/api/brokers/{bid}/connect")
def brokers_connect(bid: str, request: Request, back: str = ""):
    b = brokers.BROKERS.get(bid)
    if not b:
        raise HTTPException(404, "Unknown broker")
    brokers._set(bid, back="settings" if back == "settings" else "portfolio")     # where the broker's login returns to
    if b["auth"] in ("oauth", "paste"):
        if config.DEMO:                                   # no real login in demo mode
            _brk(brokers.callback, bid, {}, _base(request))
            return {**_brk(brokers.sync, bid), "connected": True}
        return {"url": _brk(brokers.login_url, bid, _base(request))}
    _brk(brokers.direct_login, bid)
    return {**_brk(brokers.sync, bid), "connected": True}


@app.get("/api/broker/{bid}/callback")
def brokers_callback(bid: str, request: Request):
    try:
        page = "settings/broker" if brokers._cfg(bid).get("back") == "settings" else "portfolio"
        brokers.callback(bid, dict(request.query_params), _base(request))
        try:
            brokers.sync(bid)
        except Exception:  # noqa: BLE001 - connected for live data even if holdings can't be read now
            if page != "settings/broker":
                raise
        return RedirectResponse(f"/#/{page}?connected={bid}")
    except (brokers.BrokerError, KeyError, ValueError) as e:
        return RedirectResponse("/#/settings/broker?error=" + quote(str(e)[:300]))     # connections live in Settings → Broker


@app.post("/api/brokers/schwab/paste")
def brokers_schwab_paste(request: Request, body: dict = Body(...)):
    _brk(brokers.schwab_paste, body.get("url", ""), _base(request))
    return _brk(brokers.sync, "schwab")


@app.post("/api/brokers/{bid}/sync")
def brokers_sync(bid: str):
    return _brk(brokers.sync, bid)


@app.delete("/api/brokers/{bid}")
def brokers_forget(bid: str):
    brokers.forget(bid)
    return {"ok": True}


@app.post("/api/portfolio/upload")
def portfolio_upload(body: dict = Body(...), preview: bool = False):
    import base64 as b64
    try:
        data = b64.b64decode(body.get("data", ""))
    except ValueError:
        raise HTTPException(400, "Could not read the file")
    if len(data) > 5_000_000:
        raise HTTPException(400, "File too large (max 5 MB)")
    fn = brokers.preview_file if preview else brokers.import_file
    return _brk(fn, data, body.get("filename", "holdings.csv"), (body.get("market") or "IN").upper())


@app.get("/api/portfolio")
def portfolio_get(market: str = "IN"):
    return portfolio.xray(market)


@app.post("/api/portfolio/score")
def portfolio_score(market: str = "IN"):
    x = portfolio.xray(market)
    syms = (x["summary"] or {}).get("unscored") or []
    if not syms:
        return {"started": False, "message": "Every holding is already scored"}
    from . import automation
    return {"started": automation.score_holdings(market.upper(), syms)}


@app.post("/api/ai/portfolio")
def ai_portfolio(market: str = "IN"):
    x = portfolio.xray(market)
    if not x["rows"]:
        raise HTTPException(400, "No holdings yet")
    return _ai(ai.explain_portfolio, x)


@app.get("/api/indices")
def indices_get(market: str = "IN"):
    return indices.get(market)


@app.get("/api/market-chart")
def market_chart(instrument: str):
    try:
        return indices.chart(instrument)
    except KeyError:
        raise HTTPException(404, "Unknown market card")
    except Exception:
        raise HTTPException(503, "Price history is temporarily unavailable. Please retry.")


@app.get("/api/logo/{symbol}")
def logo(symbol: str, name: str = ""):
    data, media, final = logos.lookup(scraper.clean_symbol(symbol), name)
    # initials while the real logo downloads in the background: let the browser ask again in a few minutes
    return Response(content=data, media_type=media, headers={"Cache-Control": f"public, max-age={604800 if final else 300}"})


@app.get("/api/compare")
def compare(symbols: str):
    out = []
    for s in [x.strip() for x in symbols.split(",") if x.strip()][:4]:
        try:
            r = service.build_report(s)
            out.append({"symbol": r["symbol"], "name": r["company"]["name"], "analysis": r["analysis"]})
        except Exception as e:  # noqa: BLE001
            out.append({"symbol": s, "error": str(e)})
    return {"items": out}


from . import fno_scanner


@app.get("/api/fno-scanner/status")
def fno_scan_status():
    return {"result": fno_scanner.status()["result"]}


@app.post("/api/fno-scanner/scan")
def fno_scan_start():
    return fno_scanner.status(start=True)


@app.post("/api/fno-scanner/confirm")
def fno_scan_confirm():
    try:
        return fno_scanner.confirm()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/rankings")
def rankings(sort: str = "overall", verdict: Optional[str] = None, min_mcap: float = 0, q: Optional[str] = None,
             market: Optional[str] = None):
    rows = store.all_rankings()
    if market:
        rows = enrich.join_all([r for r in rows if r.get("market", "IN") == market.upper()], market.upper())
    if verdict:
        rows = [r for r in rows if r.get("verdict") == verdict]
    if min_mcap:
        rows = [r for r in rows if (r.get("market_cap") or 0) >= min_mcap]
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in (r.get("symbol") or "").lower() or ql in (r.get("name") or "").lower()
                or ql in (r.get("sector") or "").lower()]
    rows.sort(key=lambda r: (r.get(sort) is None, -(r.get(sort) or 0)))
    return {"rows": rows, "count": len(rows), "updated": max((r.get("updated_at") or 0 for r in rows), default=None)}


@app.post("/api/scan/start")
def scan_start(limit: Optional[int] = None, market: str = "IN", universe: str = "N500", min_cap: float = 0):
    if market.upper() == "US":
        which = universe.upper() if universe.upper() in ("SP500", "NDX", "ALL") else "ALL"
        cap = max(0.0, min_cap) if which != "ALL" or min_cap else config.US_MIN_CAP
        full = which == "ALL" and cap <= config.US_MIN_CAP and not limit     # covers the scheduled scan's list
        return service.start_scan(limit, market="US", which=which, min_cap=cap, record_done=full)
    which = universe.upper() if universe.upper() in universe_mod.LABELS else "N500"
    return service.start_scan(limit, market=market.upper(), which=which, record_done=which == "N500" and not limit)


@app.get("/api/us/universe")
def us_universe(refresh: bool = False):
    """Every listed US stock (Nasdaq screener): how many there are, how many above each market-cap floor."""
    from . import usuniverse
    got = usuniverse.listed(refresh)
    rows = got["rows"]
    floors = [50, 300, 2000, 10000, 200000]
    return {"count": len(rows), "updated": got.get("updated"), "sources": got.get("sources", []),
            "with_cap": sum(1 for r in rows if r.get("market_cap")),
            "above": {str(f): sum(1 for r in rows if (r.get("market_cap") or 0) >= f) for f in floors},
            "ndx": len(usuniverse.nasdaq100()),
            "by_exchange": {e: sum(1 for r in rows if r["exchange"] == e) for e in ("Nasdaq", "NYSE", "NYSE American")}}


@app.get("/api/universe")
def universe_info():
    """Sizes of NIFTY 50 / 100 / 500 / All NSE and which index each stock belongs to."""
    lists = {k: universe_mod.index_list(k) for k in ("N50", "N100", "N500")}
    return {"counts": {**{k: len(v) for k, v in lists.items()}, "ALL": len(universe_mod.index_list("ALL"))},
            "labels": universe_mod.LABELS, "member": universe_mod.membership()}


@app.post("/api/scan/stop")
def scan_stop():
    return service.stop_scan()


@app.get("/api/scan/status")
def scan_status(market: str = ""):
    return service.scan_status(market or None)


# ------------------------------------------------------------ Ask AI (the ✦ assistant on every page)
from . import askai  # noqa: E402
app.include_router(askai.router)


# ------------------------------------------------------------ web app
if (config.STATIC_DIR / "index.html").exists():
    class _Assets(StaticFiles):
        """Built files have a content hash in their name, so a name never changes meaning:
        let the browser keep them for a year instead of asking the laptop again on every open."""
        async def get_response(self, path, scope):
            if path.lower().startswith("ownerdiagnostics-") and not accounts.is_owner(accounts.current()):
                return Response(status_code=403, headers={"Cache-Control": "private, no-store"})
            res = await super().get_response(path, scope)
            if res.status_code == 200:
                res.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return res

    app.mount("/assets", _Assets(directory=config.STATIC_DIR / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = (config.STATIC_DIR / path).resolve()
        if path and f.is_relative_to(config.STATIC_DIR.resolve()) and f.is_file() and not f.name.startswith("OwnerDiagnostics-"):
            if f.name.lower() in ("guide.mp4", "guide_poster.jpg"):
                _owner()
                return FileResponse(f, headers={"Cache-Control": "private, no-store"})
            return FileResponse(f)
        # never let the app window keep an old index.html: it would keep loading an old build
        return FileResponse(config.STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
else:
    @app.get("/")
    def no_ui():
        return JSONResponse({"message": "API running. Frontend not built: run `npm run build` in frontend/."})
