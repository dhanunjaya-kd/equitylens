"""Stock research report (PDF) built from the same report the stock page shows (service.build_report) and the chart data
(technicals.build). Every section is drawn only when its data exists; nothing is estimated or filled in."""
from __future__ import annotations

import io
import math
from datetime import date

import numpy as np

from .kit import *  # noqa: F401,F403
from .kit import plt
from reportlab.lib.units import mm
from reportlab.platypus.doctemplate import NextPageTemplate
from reportlab.platypus import KeepTogether


def _d(x):
    try:
        return date.fromisoformat(str(x)[:10]).strftime("%d %b %Y")
    except ValueError:
        return str(x)


def _ok(v):
    return isinstance(v, (int, float)) and not (isinstance(v, float) and math.isnan(v))


def weekly(tech, days=260):
    """Daily bars → weekly candles for the last `days` sessions, with EMA50/200, RSI and MACD histogram at the week's close."""
    t = tech.get("t") or []
    n = len(t)
    if n < 30 or not tech.get("ohlc"):
        return []
    k = max(0, n - days)
    out, cur = [], None
    for i in range(k, n):
        wk = date.fromisoformat(t[i][:10]).isocalendar()[:2]
        o, h, l, c = tech["o"][i], tech["h"][i], tech["l"][i], tech["c"][i]
        if None in (o, h, l, c):
            continue
        if cur is None or cur["wk"] != wk:
            if cur:
                out.append(cur)
            cur = {"wk": wk, "t": t[i][:10], "o": o, "h": h, "l": l}
        cur["h"], cur["l"], cur["c"] = max(cur["h"], h), min(cur["l"], l), c
        for key in ("ema50", "ema200", "rsi", "macd_hist"):
            cur[key] = (tech.get(key) or [None] * n)[i]
    if cur:
        out.append(cur)
    return out


# ------------------------------------------------------------------ charts
def chart_spark(w):
    f, ax = dark_fig(92, 36)
    ys = [x["c"] for x in w]; xs = range(len(w))
    ax.plot(xs, ys, color="#2DD4BF", lw=1.8); ax.fill_between(xs, ys, min(ys) * 0.97, color="#2DD4BF", alpha=0.12)
    if all(_ok(x.get("ema200")) for x in w):
        ax.plot(xs, [x["ema200"] for x in w], color="#E09B2D", lw=1, ls="--")
    ax.text(len(w) - 1, ys[-1], f" ₹{ys[-1]:,.0f}", color="white", fontsize=7.5, va="center", fontweight="bold")
    ax.text(0, max(ys) * 1.02, "1 year, weekly close  ·  dashed = 200-day EMA", color="#8FB3BC", fontsize=6.3, va="bottom")
    ax.set_xlim(0, len(w) + 7); ax.set_ylim(min(ys) * 0.96, max(ys) * 1.07); ax.axis("off")
    return dark_png(f, 92 * mm)


def chart_years(tl, w_mm):
    f, ax = fig(w_mm=w_mm, h_mm=62)
    x = np.arange(len(tl))
    ax.bar(x, [(v.get("sales") or 0) / 1000 for v in tl], color="#CFE9E5", width=0.72, label="Sales / revenue")
    ax.bar(x, [(v.get("profit") or 0) / 1000 for v in tl], color=[HEX["teal"] if (v.get("profit") or 0) >= 0 else HEX["bad"] for v in tl], width=0.72, label="Net profit")
    for xi, v in zip(x, tl):
        if v.get("sales"):
            ax.text(xi, v["sales"] / 1000, f"{v['sales']/1000:.0f}" if v["sales"] >= 1000 else f"{v['sales']/1000:.1f}", ha="center", va="bottom", fontsize=5.6, color="#5B6B78")
    hs, ls_ = ax.get_legend_handles_labels()
    if any(_ok(v.get("opm")) for v in tl):
        ax2 = ax.twinx(); ax2.plot(x, [v.get("opm") if _ok(v.get("opm")) else np.nan for v in tl], color=HEX["amber"], lw=1.6, marker="o", ms=2.6, label="Operating margin")
        ax2.set_ylim(0, max(40, max(v.get("opm") or 0 for v in tl) * 1.3)); ax2.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%"); ax2.tick_params(colors="#B07A1E", labelsize=6.3, length=0)
        for s_ in ax2.spines.values():
            s_.set_visible(False)
        h2, l2 = ax2.get_legend_handles_labels(); hs += h2; ls_ += l2
    ax.set_xticks(x, ["FY" + str(v["year"])[-2:] for v in tl], fontsize=6.2)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}k")
    style_ax(ax); ax.legend(hs, ls_, frameon=False, fontsize=6.4, loc="upper left")
    return to_img(f, w=w_mm * mm)


def chart_bars(vals, labels, w_mm, h_mm=40, unit="k", div=1000):
    f, ax = fig(w_mm=w_mm, h_mm=h_mm)
    ax.bar(range(len(vals)), [v / div for v in vals], color=[HEX["teal"] if v >= 0 else HEX["bad"] for v in vals], width=0.7)
    for i, v in enumerate(vals):
        ax.text(i, v / div, f"{v/div:.0f}" if abs(v / div) >= 10 else f"{v/div:.1f}", ha="center", va="bottom" if v >= 0 else "top", fontsize=5.6)
    ax.axhline(0, color="#9AA7B1", lw=0.6)
    ax.set_xticks(range(len(vals)), labels, fontsize=6.2); ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}{unit}")
    style_ax(ax)
    return to_img(f, w=w_mm * mm)


def chart_dupont(dp, w_mm):
    f, ax = fig(w_mm=w_mm, h_mm=52)
    x = np.arange(len(dp))
    ax.bar(x, [r["roe"] for r in dp], color="#CFE9E5", width=0.65, label="ROE %")
    for i, r in enumerate(dp):
        ax.text(i, r["roe"], f"{r['roe']:.0f}", ha="center", va="bottom", fontsize=6, color=HEX["teal"], fontweight="bold")
    ax2 = ax.twinx()
    ax2.plot(x, [r["asset_turnover"] for r in dp], color=HEX["blue"], lw=1.6, marker="o", ms=2.5, label="Asset turnover ×")
    ax2.plot(x, [r["leverage"] for r in dp], color=HEX["amber"], lw=1.6, marker="s", ms=2.5, label="Leverage ×")
    ax2.tick_params(labelsize=6.3, length=0, colors="#5B6B78")
    for s_ in ax2.spines.values():
        s_.set_visible(False)
    ax.set_ylim(min(0, min(r["roe"] for r in dp) * 1.2), max(r["roe"] for r in dp) * 1.3)
    ax.set_xticks(x, ["FY" + r["year"][-2:] for r in dp], fontsize=6.2); ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    style_ax(ax)
    h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, frameon=False, fontsize=6.4, loc="upper left", ncol=3)
    return to_img(f, w=w_mm * mm)


def chart_altman(al):
    f, ax = fig(h_mm=28)
    parts = [(p["name"], p.get("contribution") or 0) for p in al.get("parts") or []]
    left = 0
    cols = ["#9FD7CE", "#5FC0B0", "#2BA896", "#0F9D8A", "#0B6F63"]
    for i, ((n, v), c) in enumerate(zip(parts, cols)):
        if v > 0:
            ax.barh([0], [v], left=left, color=c, height=0.5)
            ax.text(left + v / 2, 0, chr(65 + i), ha="center", va="center", fontsize=6.8, color="white", fontweight="bold")
            left += v
    ax.axvline(1.81, color=HEX["bad"], lw=1, ls=":"); ax.text(1.81, -0.5, "distress < 1.81", fontsize=5.8, color=HEX["bad"], ha="center", va="top")
    ax.axvline(2.99, color=HEX["good"], lw=1, ls=":"); ax.text(2.99, 0.42, "safe > 2.99", fontsize=5.8, color=HEX["good"], ha="center")
    ax.text(max(left, 3) + 0.15, 0, f"Z = {al['z']}", va="center", fontsize=8.5, fontweight="bold")
    ax.set_xlim(0, max(left, 3) + 1.6); ax.set_ylim(-0.8, 0.7); ax.axis("off")
    return to_img(f)


def chart_football(rows, pts, price):
    f, ax = fig(h_mm=14 + 9 * (len(rows) + len(pts)))
    cols = ["#B7C2CA", "#9FD7CE", "#7CC79C", "#1E9E5A"]
    allv = [price] + [v for _, lo, hi in rows for v in (lo, hi)] + [v for _, v in pts]
    lo_x, hi_x = min(allv) * 0.75, max(allv) * 1.15
    span = hi_x - lo_x
    for i, (n, lo, hi) in enumerate(rows):
        ax.barh(i, hi - lo, left=lo, color=cols[i % 4], height=0.5)
        ax.text(lo - span * 0.01, i, f"₹{lo:,.0f}", ha="right", va="center", fontsize=6.5); ax.text(hi + span * 0.01, i, f"₹{hi:,.0f}", ha="left", va="center", fontsize=6.5)
    for j, (n, v) in enumerate(pts):
        y = len(rows) + j
        ax.plot([v], [y], marker="D", color=HEX["blue"], ms=5.5); ax.text(v + span * 0.015, y, f"₹{v:,.0f}", va="center", fontsize=6.5)
    ax.axvline(price, color=HEX["ink"], lw=1.4, ls="--"); ax.text(price, -0.85, f"price ₹{price:,.0f}", ha="center", fontsize=7, fontweight="bold")
    ax.set_yticks(range(len(rows) + len(pts)), [r[0] for r in rows] + [p[0] for p in pts], fontsize=6.8)
    ax.invert_yaxis(); ax.set_xlim(lo_x, hi_x); ax.set_xticks([]); style_ax(ax, grid_y=False)
    return to_img(f)


def chart_pe_band(b, pe):
    f, ax = fig(h_mm=26)
    lo, hi = min(b["p10"] * 0.6, pe * 0.9), max(b["p90"] * 1.25, pe * 1.1)
    edges = [lo, b["p10"], b["p25"], b["p50"], b["p75"], b["p90"], hi]
    cols = ["#1E9E5A", "#7CC79C", "#CFE9D8", "#F3DDB0", "#EDB07A", "#D64545"]
    labs = ["very cheap", "cheap", "below median", "above median", "dear", "very dear"]
    for i in range(6):
        ax.barh([0], [edges[i + 1] - edges[i]], left=edges[i], color=cols[i], height=0.55)
        ax.text((edges[i] + edges[i + 1]) / 2, -0.52, labs[i], ha="center", fontsize=6, color="#5B6B78")
    for k in ("p10", "p25", "p50", "p75", "p90"):
        ax.text(b[k], 0.36, f"{b[k]:.1f}", ha="center", fontsize=6.2, color="#5B6B78")
    ax.plot([pe, pe], [-0.38, 0.38], color=HEX["ink"], lw=2.4)
    ax.annotate(f"today {pe:.1f}", (pe, 0.38), xytext=(-24, 7), textcoords="offset points", ha="center", fontsize=7.5, fontweight="bold")
    ax.set_xlim(lo, hi); ax.set_ylim(-0.8, 0.9); ax.axis("off")
    return to_img(f)


def chart_long(pc, pe):
    """10-year price with 50/200-DMA, and the P/E history with its median underneath."""
    price = pc.get("Price") or []
    if len(price) < 20:
        return None
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    rows = 2 if (pe and len(pe.get("Price to Earning") or []) > 20) else 1
    f = plt.figure(figsize=(CW / mm / 25.4, (82 if rows == 2 else 52) / 25.4), dpi=200)
    gs = f.add_gridspec(rows, 1, height_ratios=[2.2, 1][:rows], hspace=0.12)
    ax = f.add_subplot(gs[0])
    xs = [date.fromisoformat(p[0][:10]) for p in price]
    ax.plot(xs, [p[1] for p in price], color=HEX["teal"], lw=1.4, label="Price")
    for key, c in (("DMA50", HEX["blue"]), ("DMA200", HEX["amber"])):
        s = pc.get(key) or []
        if len(s) > 20:
            ax.plot([date.fromisoformat(p[0][:10]) for p in s], [p[1] for p in s], color=c, lw=1, label=key.replace("DMA", "") + "-day avg")
    ax.yaxis.set_major_formatter(lambda v, _: f"₹{v:,.0f}"); style_ax(ax); ax.legend(frameon=False, fontsize=6.6, loc="upper left", ncol=3)
    if rows == 2:
        a2 = f.add_subplot(gs[1], sharex=ax)
        s = pe["Price to Earning"]
        a2.plot([date.fromisoformat(p[0][:10]) for p in s], [p[1] for p in s], color="#8E6BD8", lw=1.2, label="P/E")
        med = pe.get("Median PE") or []
        if med:
            a2.axhline(med[0][1], color="#5B6B78", lw=0.9, ls="--"); a2.text(xs[0], med[0][1], f" median {med[0][1]}", fontsize=6.2, color="#5B6B78", va="bottom")
        a2.set_ylabel("P/E", fontsize=6.5); style_ax(a2)
        ax.tick_params(labelbottom=False)
    return to_img(f)


def _about(t: str, n: int = 420) -> str:
    """The company description, cut at a sentence end rather than mid-word."""
    t = " ".join(t.split())
    if len(t) <= n:
        return t
    cut = t[:n]
    end = max(cut.rfind(". "), cut.rfind(".”"))
    return cut[:end + 1] if end > 120 else cut[:cut.rfind(" ")] + "…"


def chart_price(w, tech):
    xs = np.arange(len(w))
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    f = plt.figure(figsize=(CW / mm / 25.4, 118 / 25.4), dpi=200)
    gs = f.add_gridspec(3, 1, height_ratios=[3.3, 1, 1], hspace=0.08)
    ax, a2, a3 = f.add_subplot(gs[0]), f.add_subplot(gs[1]), f.add_subplot(gs[2])
    rng = max(x["h"] for x in w) - min(x["l"] for x in w)
    for i, x in enumerate(w):
        col = HEX["good"] if x["c"] >= x["o"] else HEX["bad"]
        ax.plot([i, i], [x["l"], x["h"]], color=col, lw=0.8)
        ax.add_patch(plt.Rectangle((i - 0.32, min(x["o"], x["c"])), 0.64, max(abs(x["c"] - x["o"]), rng * 0.002), color=col))
    for key, c, lab in (("ema50", HEX["blue"], "50-day EMA"), ("ema200", HEX["amber"], "200-day EMA")):
        if all(_ok(x.get(key)) for x in w):
            ax.plot(xs, [x[key] for x in w], color=c, lw=1.3, label=lab)
    lv = tech.get("levels") or {}
    for lst, c, lab in ((lv.get("support") or [], HEX["good"], "support"), (lv.get("resistance") or [], HEX["bad"], "resistance")):
        if lst:
            v = lst[0]
            ax.axhspan(v * 0.995, v * 1.005, color=c, alpha=0.25); ax.text(len(w) + 0.3, v, f"{lab}\n₹{v:,.0f}", fontsize=6.2, color=c, va="center")
    lo = min(range(len(w)), key=lambda i: w[i]["l"]); hi = max(range(len(w)), key=lambda i: w[i]["h"])
    ax.annotate(f"low ₹{w[lo]['l']:,.0f}", (lo, w[lo]["l"]), xytext=(12, -12), textcoords="offset points", fontsize=6.4, arrowprops=dict(arrowstyle="-", color="#9AA7B1", lw=0.7))
    ax.annotate(f"high ₹{w[hi]['h']:,.0f}", (hi, w[hi]["h"]), xytext=(14, 4), textcoords="offset points", fontsize=6.4, arrowprops=dict(arrowstyle="-", color="#9AA7B1", lw=0.7))
    ax.set_xlim(-1, len(w) + 8); ax.yaxis.set_major_formatter(lambda v, _: f"₹{v:,.0f}")
    style_ax(ax); ax.legend(frameon=False, fontsize=6.6, loc="lower left"); ax.set_xticks([])
    a2.plot(xs, [x.get("rsi") if _ok(x.get("rsi")) else np.nan for x in w], color="#8E6BD8", lw=1.3)
    a2.axhspan(70, 100, color=HEX["bad"], alpha=0.07); a2.axhspan(0, 30, color=HEX["good"], alpha=0.07)
    a2.text(len(w) + 0.3, 75, "overbought", fontsize=5.8, color=HEX["bad"]); a2.text(len(w) + 0.3, 18, "oversold", fontsize=5.8, color=HEX["good"])
    a2.set_ylim(10, 90); a2.set_xlim(-1, len(w) + 8); a2.set_ylabel("RSI 14", fontsize=6.4); a2.set_xticks([]); style_ax(a2)
    mh = [x.get("macd_hist") if _ok(x.get("macd_hist")) else 0 for x in w]
    a3.bar(xs, mh, color=[HEX["good"] if v >= 0 else HEX["bad"] for v in mh], width=0.7)
    a3.set_xlim(-1, len(w) + 8); a3.set_ylabel("MACD hist", fontsize=6.4); style_ax(a3)
    ticks = list(range(0, len(w), max(1, len(w) // 6)))
    a3.set_xticks(ticks, [date.fromisoformat(w[i]["t"]).strftime("%b %y") for i in ticks], fontsize=6.6)
    return to_img(f)


def chart_cone(cone, last, lv):
    f, ax = fig(h_mm=44)
    vals = [last] + [c["low80"] for c in cone] + [c["high80"] for c in cone]
    lo_x, hi_x = min(vals) * 0.85, max(vals) * 1.12
    for i, c in enumerate(cone):
        ax.barh(i, c["high80"] - c["low80"], left=c["low80"], color=HEX["teal"], alpha=0.25 + 0.12 * (2 - i), height=0.48)
        ax.text(c["low80"] - (hi_x - lo_x) * 0.01, i, f"₹{c['low80']:,.0f}", ha="right", va="center", fontsize=6.6)
        ax.text(c["high80"] + (hi_x - lo_x) * 0.01, i, f"₹{c['high80']:,.0f}", ha="left", va="center", fontsize=6.6)
    for lst, col in ((lv.get("resistance") or [], HEX["bad"]), (lv.get("support") or [], HEX["good"])):
        if lst:
            ax.axvline(lst[0], color=col, lw=0.9, ls=":")
    ax.axvline(last, color=HEX["ink"], lw=1.4, ls="--"); ax.text(last, -0.7, f"now ₹{last:,.0f}", ha="center", fontsize=7, fontweight="bold")
    ax.set_yticks(range(len(cone)), [c["horizon"] for c in cone], fontsize=7); ax.set_ylim(-1, len(cone) - 0.4); ax.invert_yaxis(); ax.set_xticks([]); ax.set_xlim(lo_x, hi_x)
    style_ax(ax, grid_y=False)
    return to_img(f)


def chart_projection(proj, price):
    f, ax = fig(h_mm=56)
    hz = ["3", "5", "10"]
    x = np.arange(len(hz)); w = 0.26
    for j, (name, col) in enumerate((("bear", HEX["bad"]), ("base", HEX["teal"]), ("bull", HEX["good"]))):
        vals = [proj["horizons"][h][name]["price"] for h in hz]
        bars = ax.bar(x + (j - 1) * w, vals, w * 0.92, color=col, label=f"{name} case", alpha=0.9 if name == "base" else 0.65)
        for b_, v, h in zip(bars, vals, hz):
            ax.text(b_.get_x() + b_.get_width() / 2, v, f"₹{v:,.0f}\n{proj['horizons'][h][name]['cagr']:+.0f}%/yr", ha="center", va="bottom", fontsize=5.4)
    ax.axhline(price, color=HEX["ink"], lw=1.2, ls="--"); ax.text(2.48, price, f" today\n ₹{price:,.0f}", fontsize=6.3, va="center", ha="left", fontweight="bold")
    ax.set_xticks(x, [f"in {h} years" for h in hz]); ax.yaxis.set_major_formatter(lambda v, _: f"₹{v:,.0f}")
    ax.set_ylim(0, max(proj["horizons"][h]["bull"]["price"] for h in hz) * 1.25); ax.set_xlim(-0.5, 2.95)
    style_ax(ax); ax.legend(frameon=False, fontsize=6.6, loc="upper left")
    return to_img(f)


def chart_holders(sh, w_mm):
    f, ax = fig(w_mm=w_mm, h_mm=50)
    cols = sh["columns"][-8:]; xs = np.arange(len(cols)); ends = []
    for k, c in (("FIIs", HEX["blue"]), ("DIIs", HEX["amber"]), ("Public", HEX["muted"]), ("Promoters", HEX["teal"])):
        v = (sh["rows"].get(k) or [])[-8:]
        if len(v) != len(cols) or not all(_ok(x) for x in v):
            continue
        ax.plot(xs, v, color=c, lw=2, marker="o", ms=3, label=k)
        ends.append([v[-1], v[-1], c])
    if ends:                                      # end labels pushed apart so close values stay readable
        ends.sort(key=lambda e: e[0])
        lo, hi = ax.get_ylim(); gap = (hi - lo) * 0.075
        for i in range(1, len(ends)):
            ends[i][1] = max(ends[i][1], ends[i - 1][1] + gap)
        for val, y, c in ends:
            ax.annotate(f"{val:.2f}%", (xs[-1], val), xytext=(xs[-1] + 0.15, y), textcoords="data", fontsize=6.4, color=c, va="center", fontweight="bold")
    ax.set_xticks(xs, [c_.replace(" 20", " '") for c_ in cols], fontsize=6.1); ax.set_xlim(-0.5, len(xs) - 0.1)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    style_ax(ax); ax.legend(frameon=False, fontsize=6.4, ncol=4, loc="upper center", bbox_to_anchor=(0.5, 1.15))
    return to_img(f, w=w_mm * mm)


def meter(bull, bear, neutral, label):
    import matplotlib.patches as mp
    f, ax = fig(w_mm=56, h_mm=34)
    net = bull - bear; tot = max(bull + bear + neutral, 1)
    for a, b, c in ((-tot, -tot / 3, HEX["bad"]), (-tot / 3, tot / 3, "#C9D2D8"), (tot / 3, tot, HEX["good"])):
        ax.add_patch(mp.Wedge((0, 0), 1, 90 - b / tot * 90, 90 - a / tot * 90, width=0.26, color=c))
    ang = math.radians(90 - net / tot * 90)
    ax.plot([0, 0.78 * math.cos(ang)], [0, 0.78 * math.sin(ang)], color=HEX["ink"], lw=2.4); ax.add_patch(mp.Circle((0, 0), 0.07, color=HEX["ink"]))
    ax.text(0, -0.28, label, ha="center", fontsize=8.5, fontweight="bold", color=HEX["good"] if net > 0 else HEX["bad"] if net < 0 else HEX["ink"])
    ax.text(0, -0.5, f"{bull} bullish · {bear} bearish · {neutral} neutral", ha="center", fontsize=6.2, color="#5B6B78")
    ax.text(-1, -0.12, "bearish", ha="center", fontsize=6, color=HEX["bad"]); ax.text(1, -0.12, "bullish", ha="center", fontsize=6, color=HEX["good"])
    ax.set_xlim(-1.12, 1.12); ax.set_ylim(-0.6, 1.05); ax.set_aspect("equal"); ax.axis("off")
    return to_img(f, w=56 * mm)


def fin_table(t, want, n=8, w0=34 * mm):
    """A screener statement table: the wanted rows that exist (in that order), last n columns."""
    if not t or not t.get("columns"):
        return None
    cols = t["columns"][-n:]
    rows = []
    for name in want:
        v = t["rows"].get(name)
        if v:
            rows.append([name] + ["—" if x is None else (f"{x:,.0f}" if isinstance(x, (int, float)) and abs(x) >= 100 else f"{x}") for x in v[-n:]])
    if not rows:
        return None
    return table(["₹ crore" if "%" not in want[0] else ""] + cols, rows, [w0] + [(CW - w0) / len(cols)] * len(cols))


# ------------------------------------------------------------------ build
def build(rep: dict, tech: dict) -> bytes:
    with LOCK:
        return _build(rep, tech)


def _build(rep: dict, tech: dict) -> bytes:
    co = rep.get("company") or {}
    a = rep.get("analysis") or {}
    m = a.get("metrics") or {}
    R = co.get("ratios") or {}
    tbl = co.get("tables") or {}
    stt = tech.get("stats") or {}
    sym = rep.get("symbol") or co.get("nse_symbol") or ""
    name = co.get("name") or sym
    asof = _d(stt.get("date") or (rep.get("price_info") or {}).get("date") or date.today().isoformat())
    price = stt.get("last") or R.get("current_price")
    pe = int(R["pe"] * 10) / 10 if _ok(R.get("pe")) else None
    sc = a.get("scores") or {}
    ver = a.get("verdict") or {}
    ent = a.get("entry") or {}
    fo = a.get("forensics") or {}
    val = a.get("valuation") or {}
    proj = a.get("projection") or {}
    summ = tech.get("summary") or {}
    out = tech.get("outlook") or {}
    w = weekly(tech)
    rid = f"EL-S-{sym}-{(stt.get('date') or '')[:10].replace('-', '')}"
    buf = io.BytesIO()
    doc = Doc(buf, "Stock report", f"{name} (NSE: {sym})", asof, [], rid=rid)
    sector = " · ".join(co.get("sector_path") or [])

    # ---------------- cover
    st = cover_head("EQUITY RESEARCH REPORT", name, f"NSE: {sym}" + (f"  ·  BSE: {co['bse_code']}" if co.get("bse_code") else "") + (f"  ·  {sector}" if sector else ""))
    ov = sc.get("overall")
    tone_col = {"good": GREEN_L, "bad": RED_L}.get(ver.get("tone"), colors.HexColor("#FBBF24"))
    if _ok(ov):
        st.append(cover_hero(gauge_dark(ov, 0, 100, [(50, "#D64545"), (75, "#E09B2D"), (100, "#1E9E5A")], f"{ov}", "OVERALL SCORE / 100"),
                             "EQUITYLENS VERDICT", ver.get("label") or "—", ver.get("summary") or "",
                             f"ENTRY CHECK  ·  <font color='#4ADE80'><b>{ent.get('label') or '—'}</b></font>", tone_col))
        st.append(Spacer(1, 6 * mm))
    st.append(dark_tiles([("Price", f"₹{price:,.2f}" if _ok(price) else "—", f"{asof}" + (f" · {pct(stt.get('change_1d'))} today" if _ok(stt.get("change_1d")) else ""), None),
                          ("Market cap", fmt_cr(R.get("market_cap")), "same day", None),
                          ("P/E", f"{pe:.1f}" if pe else "—", f"10-yr median {a.get('median_pe')}" if a.get("median_pe") else "", None),
                          ("ROCE", f"{R.get('roce')}%" if _ok(R.get("roce")) else "—", f"5-yr average {m.get('roce_avg_5')}%" if _ok(m.get("roce_avg_5")) else "", None)]))
    st.append(Spacer(1, 3))
    st.append(dark_tiles([("1 year", pct(stt.get("ret_1y")), "price change", GREEN_L if (stt.get("ret_1y") or 0) >= 0 else RED_L),
                          ("6 months", pct(stt.get("ret_6m")), "price change", GREEN_L if (stt.get("ret_6m") or 0) >= 0 else RED_L),
                          ("Dividend yield", f"{R.get('dividend_yield')}%" if _ok(R.get("dividend_yield")) else "—", f"payout {m.get('dividend_payout_avg_5')}% (5-yr avg)" if _ok(m.get("dividend_payout_avg_5")) else "", None),
                          ("Debt / equity", f"{m.get('debt_to_equity')}" if _ok(m.get("debt_to_equity")) else "—", f"interest cover {m.get('interest_coverage')}×" if _ok(m.get("interest_coverage")) else "", None)]))
    st.append(Spacer(1, 7 * mm))
    toc = ["Executive dashboard", "Business quality", "Financial track record", "Statements & ratios", "Forensic checks", "Valuation", "Long-term history",
           "Technical analysis", "Range & scenarios", "Ownership & entry check", "Documents · Sources · Disclaimer"]
    if len(w) > 10:
        st.append(cover_bottom(chart_spark(w), toc))
    st += [NextPageTemplate("page"), PageBreak()]

    # ---------------- 01 dashboard
    st += head("01", "Executive dashboard", "The whole report on one page.")
    keys = [("growth", "Growth"), ("quality", "Quality"), ("strength", "Balance\nsheet"), ("cash", "Cash\nflow"), ("ownership", "Ownership"), ("valuation", "Valuation"), ("business", "Business")]
    keys = [(k, l) for k, l in keys if _ok(sc.get(k))]
    take = []
    if _ok(R.get("roce")):
        take.append(("✔" if R["roce"] >= 15 else "✖", f"ROCE {R['roce']}%" + (f" (5-yr average {m['roce_avg_5']}%)" if _ok(m.get("roce_avg_5")) else "") + "."))
    if _ok(m.get("debt_to_equity")):
        take.append(("✔" if m["debt_to_equity"] <= 0.5 else "✖", f"Debt/equity {m['debt_to_equity']}" + (f", interest covered {m['interest_coverage']}×" if _ok(m.get("interest_coverage")) else "") + "."))
    if _ok(m.get("cfo_to_pat_5")):
        take.append(("✔" if m["cfo_to_pat_5"] >= 0.8 else "✖", f"Operating cash ÷ profit {m['cfo_to_pat_5']}× over 5 years."))
    pep = ((ent.get("checks") or {}).get("value") or {}).get("pe_percentile")
    if pe and _ok(pep):
        take.append(("●", f"P/E {pe} is at the {pep:.0f}th percentile of its own 10-year range" + (f" (median {a.get('median_pe')})." if a.get("median_pe") else ".")))
    if _ok(m.get("sales_cagr_5")) and _ok(m.get("profit_cagr_5")):
        g_ok = m["profit_cagr_5"] >= 12
        take.append(("✔" if g_ok else "✖", f"Sales grew {m['sales_cagr_5']}% and profit {m['profit_cagr_5']}% a year over 5 years."))
    if _ok(m.get("debtor_days_latest")) and _ok(m.get("debtor_days_5y_ago")):
        take.append(("✖" if m["debtor_days_latest"] > m["debtor_days_5y_ago"] * 1.2 else "●", f"Debtor days {m['debtor_days_latest']:.0f} vs {m['debtor_days_5y_ago']:.0f} five years ago."))
    if _ok(m.get("promoter_change_8q")) and _ok(m.get("promoter_latest")):
        take.append(("●", f"Promoters hold {m['promoter_latest']}% ({m['promoter_change_8q']:+.2f} pts in 8 quarters)."))
    if summ.get("label"):
        take.append(("●", f"Price {pct(stt.get('ret_1y'))} over a year; technical read: {summ['label'].lower()} ({summ.get('bullish', 0)} of {len(summ.get('checks') or [])} checks bullish)."))
    if keys:
        st.append(two_col([Paragraph("Seven-factor score (0–100)", S["h3"]), radar([l for _, l in keys], [sc[k] for k, _ in keys], w_mm=84, h_mm=74)],
                          insight("Key takeaways", take[:8]), side_w=82 * mm))
    else:
        st.append(insight("Key takeaways", take[:8], w=CW))
    st.append(Spacer(1, 5))
    cards = []
    if _ok(pep):
        cards.append(card("Valuation vs own history", gauge(pep, 0, 100, [(10, HEX["good"]), (25, "#7CC79C"), (75, "#E3E9ED"), (90, "#EDB07A"), (100, HEX["bad"])], "P/E percentile"),
                          f"{pep:.0f}th percentile of its own 10-year P/E"))
    if summ.get("checks"):
        n_ = len(summ["checks"]); b_, s_ = summ.get("bullish", 0), summ.get("bearish", 0)
        cards.append(card("Technical meter", meter(b_, s_, n_ - b_ - s_, summ.get("label", "")), f"{n_} indicator checks on daily prices"))
    al = fo.get("altman") or {}
    if al.get("available"):
        pio = fo.get("piotroski") or {}; ben = fo.get("beneish") or {}
        cards.append(card("Financial health", gauge(al["z"], 0, max(12, al["z"] * 1.1), [(1.81, HEX["bad"]), (2.99, HEX["amber"]), (max(12, al["z"] * 1.1), HEX["good"])], "Altman Z-score", fmt="{:.1f}"),
                          f"{al.get('zone')} zone" + (f" · Piotroski {pio['score']}/9" if pio.get("available") else "") + (f" · Beneish {ben['m']}" if ben.get("available") else "")))
    if cards:
        st.append(grid3(cards))
    st.append(Spacer(1, 7 * mm))

    # ---------------- 02 business
    st += head("02", "Business quality", _about(co.get("about") or ""))
    if keys:
        sc_rows = [[l.replace("\n", " "), Paragraph(f"<b>{sc[k]}</b>", S["cell"]),
                    Paragraph("<font color='#1E9E5A'>Strong</font>" if sc[k] >= 75 else "<font color='#E09B2D'>Fair</font>" if sc[k] >= 50 else "<font color='#D64545'>Weak</font>", S["cell"])] for k, l in keys]
        main = [table(["Factor", "Score", "Reading"], sc_rows, [44 * mm, 22 * mm, MAIN_W - 66 * mm])]
    else:
        main = [Paragraph("Scores need at least five years of reported numbers.", S["small"])]
    side = []
    if a.get("strengths"):
        side += [insight("Strengths", [("✔", x) for x in a["strengths"][:5]], col=GOOD), Spacer(1, 4)]
    watch = [("+", x) for x in (co.get("pros") or [])[:2]] + [("−", x) for x in (co.get("cons") or [])[:2]] + [("!", (f.get("text") if isinstance(f, dict) else str(f))) for f in (a.get("flags") or [])[:3]]
    if watch:
        side.append(insight("Points for, against and red flags", watch, col=WARN))
    st.append(two_col(main, side or [Spacer(1, 1)]))
    if a.get("narrative"):
        st += [Spacer(1, 5), callout("In plain words", " ".join(a["narrative"]))]
    dp = [r for r in (fo.get("dupont") or []) if all(_ok(r.get(k)) for k in ("roe", "asset_turnover", "leverage", "net_margin"))]
    if len(dp) >= 3:
        st += [Spacer(1, 5), Paragraph("Where the return on equity comes from (DuPont)", S["h3"]),
               two_col(chart_dupont(dp, MAIN_W / mm), insight("Reading the split", [("1", "ROE = net margin × asset turnover × leverage."),
                                                                                  ("2", f"Net margin {dp[0]['net_margin']}% → {dp[-1]['net_margin']}%; ROE {dp[0]['roe']:.0f}% → {dp[-1]['roe']:.0f}%."),
                                                                                  ("3", f"Asset turnover {dp[0]['asset_turnover']}× → {dp[-1]['asset_turnover']}×; leverage {dp[0]['leverage']}× → {dp[-1]['leverage']}×. Rising leverage lifts ROE with debt; rising turnover lifts it with efficiency.")]))]
    st.append(Spacer(1, 7 * mm))

    # ---------------- 03 track record
    tl = [x for x in (a.get("timeline") or []) if x.get("sales") is not None]
    st += head("03", "Financial track record", "Consolidated figures where published, ₹ crore. Financial years end in March.")
    if len(tl) >= 3:
        up = sum(1 for p_, q_ in zip(tl, tl[1:]) if (q_.get("sales") or 0) > (p_.get("sales") or 0))
        pu = m.get("profit_up_years"); pc_ = m.get("profit_years_checked")
        opms = [x["opm"] for x in tl if _ok(x.get("opm"))]
        notes = [("▲", f"Sales ₹{tl[0]['sales']:,.0f} cr ({tl[0]['year']}) → ₹{tl[-1]['sales']:,.0f} cr ({tl[-1]['year']}); higher in {up} of {len(tl) - 1} years.")]
        if _ok(pu) and _ok(pc_):
            notes.append(("▲", f"Profit grew in {pu} of the last {pc_} years."))
        if opms:
            notes.append(("●", f"Operating margin between {min(opms):.0f}% and {max(opms):.0f}%" + (f" (5-yr average {m['opm_avg_5']}%)." if _ok(m.get("opm_avg_5")) else ".")))
        st.append(two_col(chart_years(tl, MAIN_W / mm), insight("In brief", notes)))
    g = co.get("growth") or {}
    if g:
        rows = [[k] + [f"{g[k].get(p_, '—')}%" if g[k].get(p_) is not None else "—" for p_ in ("10 Years", "5 Years", "3 Years")] +
                [f"{next((g[k][x] for x in ('TTM', '1 Year', 'Last Year') if g[k].get(x) is not None), '—')}%"] for k in g]
        st.append(table(["Compounded, a year", "10 years", "5 years", "3 years", "Latest*"], rows, [56 * mm] + [(CW - 56 * mm) / 4] * 4))
        st.append(Paragraph("*Latest = trailing twelve months for sales and profit, last 1 year for price, last year for ROE.", S["small"]))
    fcf = [x for x in (m.get("fcf_series") or []) if _ok(x)]
    if len(fcf) >= 3:
        yrs = [str(x["year"])[-2:] for x in (a.get("timeline") or [])][-len(fcf):]
        pos = sum(1 for x in fcf if x > 0)
        st += [Spacer(1, 4), Paragraph("Free cash flow (₹ '000 crore)", S["h3"]),
               two_col(chart_bars(fcf, ["FY" + y for y in yrs] if len(yrs) == len(fcf) else [str(i) for i in range(len(fcf))], MAIN_W / mm),
                       insight("Cash", [("✔" if pos == len(fcf) else "●", f"Free cash flow positive in {pos} of {len(fcf)} years shown.")] +
                               ([("●", f"Share count {m['share_count_change_5']:+.1f}% over 5 years (negative = buybacks).")] if _ok(m.get("share_count_change_5")) else [])))]
    q = tbl.get("quarters")
    qt = fin_table(q, ["Sales", "Revenue", "Expenses", "Operating Profit", "Financing Profit", "OPM %", "Financing Margin %", "Net Profit", "EPS in Rs"], n=8, w0=30 * mm)
    if qt:
        st += [Spacer(1, 4), Paragraph("Last 8 quarters", S["h3"]), qt]
    st.append(Spacer(1, 7 * mm))

    # ---------------- 04 statements & ratios
    stm = []
    for title, key, want in (("Profit & loss", "profit_loss", ["Sales", "Revenue", "Expenses", "Operating Profit", "Financing Profit", "OPM %", "Other Income", "Interest", "Depreciation", "Profit before tax", "Tax %", "Net Profit", "EPS in Rs", "Dividend Payout %"]),
                             ("Balance sheet", "balance_sheet", ["Equity Capital", "Reserves", "Borrowings", "Deposits", "Other Liabilities", "Total Liabilities", "Fixed Assets", "CWIP", "Investments", "Other Assets", "Total Assets"]),
                             ("Cash flow", "cash_flow", ["Cash from Operating Activity", "Cash from Investing Activity", "Cash from Financing Activity", "Net Cash Flow"]),
                             ("Efficiency ratios", "ratios", ["Debtor Days", "Inventory Days", "Days Payable", "Cash Conversion Cycle", "Working Capital Days", "ROCE %", "ROE %"])):
        t_ = fin_table(tbl.get(key), want, n=8, w0=40 * mm)
        if t_:
            stm += [CondPageBreak(40 * mm), Paragraph(title, S["h3"]), t_, Spacer(1, 5)]
    if stm:
        st += head("04", "Statements & ratios", "The annual numbers behind the charts, last 8 years, ₹ crore.") + stm
        st.append(read("Numbers as reported in the company's statements. Days figures: how long customers take to pay (debtor days), stock sits (inventory days) and the company takes to pay suppliers."))
        st.append(Spacer(1, 7 * mm))

    # ---------------- 05 forensic
    pio = fo.get("piotroski") or {}; ben = fo.get("beneish") or {}
    if pio.get("available") or al.get("available") or ben.get("available"):
        st += head("05", "Forensic checks", "Standard tests for financial stress and accounting games, run on the latest annual accounts.")
        if pio.get("available"):
            st.append(Paragraph(f"Piotroski F-score: <b>{pio['score']} of {pio.get('out_of', 9)}</b> — {pio.get('zone', '')}", S["h3"]))
            pr = [[Paragraph(f"<font color='{'#1E9E5A' if c['pass'] else '#D64545'}'><b>{'✔' if c['pass'] else '✖'}</b></font>", S["cell"]), c.get("group", ""), c.get("name", ""), c.get("detail", "")]
                  for c in pio.get("checks") or []]
            st.append(table(["", "Group", "Test", "Detail"], pr, [8 * mm, 24 * mm, 58 * mm, CW - 90 * mm]))
            st.append(Spacer(1, 5))
        if al.get("available"):
            st.append(Paragraph(f"Altman Z-score: <b>{al['z']}</b> — {al.get('zone')} zone ({al.get('year', '')})", S["h3"]))
            st.append(chart_altman(al))
            st.append(table(["", "Part of the score", "Ratio", "Adds"], [[chr(65 + i), p_["name"], f"{p_.get('value')}", f"{p_.get('contribution')}"] for i, p_ in enumerate(al.get("parts") or [])],
                            [10 * mm, 80 * mm, 30 * mm, 30 * mm]))
            st.append(read("The Z-score adds five weighted ratios. Above 2.99 is read as safe, below 1.81 as distress risk." + (f" {al['note']}" if al.get("note") else "")))
            st.append(Spacer(1, 4))
        if ben.get("available"):
            rows = [[p_["name"], f"{p_.get('value')}", p_.get("meaning", "")] for p_ in ben.get("parts") or []]
            st.append(callout(f"Beneish M-score: {ben['m']} — earnings manipulation {str(ben.get('zone', '')).lower()}",
                              "The M-score combines ratios that tend to jump when profits are dressed up. Below −1.78 is read as unlikely to manipulate." +
                              (" " + " ".join(ben.get("notes") or []) if ben.get("notes") else ""), GOOD if ben["m"] < -1.78 else BAD))
            if rows:
                st.append(table(["Input", "Value", "What a high value means"], rows, [50 * mm, 20 * mm, CW - 70 * mm]))
        st.append(Spacer(1, 7 * mm))

    # ---------------- 06 valuation
    st += head("06", "Valuation", f"Is ₹{price:,.0f} a reasonable price? Several independent views on one chart." if _ok(price) else "")
    b = (val.get("pe_bands") or {}).get("bands") or {}
    eps = m.get("eps_ttm")
    frows = []
    if _ok(stt.get("low_52w")) and _ok(stt.get("high_52w")):
        frows.append(("52-week trading range", stt["low_52w"], stt["high_52w"]))
    cone = [c for c in (out.get("cone") or []) if _ok(c.get("low80")) and _ok(c.get("high80"))]
    if cone:
        frows.append((f"Likely range, next {cone[-1]['horizon']} (80%)", cone[-1]["low80"], cone[-1]["high80"]))
    if b and _ok(eps) and eps > 0:
        frows.append(("Own P/E history × EPS, 10th–90th pct", b["p10"] * eps, b["p90"] * eps))
        frows.append(("Own P/E history × EPS, 25th–75th pct", b["p25"] * eps, b["p75"] * eps))
    pts = [(x["name"], x["value"]) for x in val.get("methods") or [] if _ok(x.get("value")) and x["value"] > 0]
    if _ok(price) and (frows or pts):
        st.append(chart_football(frows, pts, price))
        st.append(read("Bars are ranges, diamonds are single estimates, the dashed line is today's price." + (f" The P/E bars multiply the stock's own historical P/E band by trailing EPS (₹{eps})." if b and _ok(eps) else "")))
    if b and pe:
        st += [Spacer(1, 4), Paragraph("P/E today against its own 10-year history", S["h3"]), chart_pe_band(b, pe)]
    if val.get("methods"):
        st.append(table(["Method", "Value", "vs price", "How it is worked out"],
                        [[x["name"], f"₹{x['value']:,}" if _ok(x.get("value")) else "—",
                          Paragraph(f"<font color='{'#1E9E5A' if (x.get('upside') or 0) > 0 else '#D64545'}'>{pct(x.get('upside'))}</font>", S["cell"]), x.get("how", "")] for x in val["methods"]],
                        [40 * mm, 20 * mm, 18 * mm, CW - 78 * mm]))
    ev = val.get("ev") or {}
    yard = [(k, v) for k, v in (("Earnings yield", f"{m.get('earnings_yield')}%" if _ok(m.get("earnings_yield")) else None), ("PEG", m.get("peg")),
                                ("EV/EBITDA", f"{ev.get('ev_ebitda')}×" if _ok(ev.get("ev_ebitda")) else None), ("EV/Sales", f"{ev.get('ev_sales')}×" if _ok(ev.get("ev_sales")) else None),
                                ("Price/book", m.get("pb"))) if v is not None]
    if proj.get("available") and _ok(price):
        st += [Spacer(1, 4), Paragraph("What the price could be — bear, base and bull projections", S["h3"]), chart_projection(proj, price)]
        hz = a.get("horizons") or {}
        rd = proj.get("reverse_dcf") or {}
        side_lines = [("●", f"{k}: {v}") for k, v in yard]
        if rd:
            side_lines.append(("?", f"To earn {rd.get('required_return')}% a year for 10 years (exit P/E {rd.get('exit_pe')}), profits must grow {rd.get('implied_growth')}% a year; they grew {rd.get('delivered_growth_5y')}% over the last 5."))
        st.append(two_col(table(["Holding", "Stance", "Why"], [[f"{k} years", v.get("stance", ""), v.get("why", "")] for k, v in hz.items()], [18 * mm, 22 * mm, MAIN_W - 40 * mm]),
                          insight("Other yardsticks", side_lines)))
        st.append(Paragraph("Projections use the company's own growth record and P/E history (start growth fading over 10 years, exit P/E from its median); they are models, not forecasts.", S["small"]))
    st.append(Spacer(1, 7 * mm))

    # ---------------- 07 long-term history
    lg = chart_long(rep.get("price_chart") or {}, rep.get("pe_chart") or {})
    if lg:
        st.append(KeepTogether(head("07", "Long-term history", "Price with its 50- and 200-day averages, and the P/E the market paid, over up to 10 years.") + [lg]))
        st.append(read("The lower panel shows how the market's valuation moved. A price rising while P/E falls means earnings grew faster than the price."))
        st.append(Spacer(1, 6))

    # ---------------- 08 technicals
    if len(w) > 10:
        st.append(KeepTogether(head("08", "Technical analysis", f"Weekly candles for the last year to {asof}; indicators calculated on daily prices.") + [chart_price(w, tech)]))
        if summ.get("checks"):
            icon = {1: "<font color='#1E9E5A'><b>▲ Bullish</b></font>", -1: "<font color='#D64545'><b>▼ Bearish</b></font>", 0: "<font color='#5B6B78'>● Neutral</font>"}
            st.append(table(["Check", "Signal", "Reading"], [[c["name"], Paragraph(icon.get(c.get("state"), ""), S["cell"]), c.get("detail", "")] for c in summ["checks"]], [52 * mm, 26 * mm, CW - 78 * mm]))
        st.append(read(f"<b>{summ.get('label', '')}</b>: {summ.get('bullish', 0)} checks bullish, {summ.get('bearish', 0)} bearish." +
                       (f" Typical daily range (ATR) ₹{stt['atr']:.0f}, {stt['atr_pct']:.1f}% of the price." if _ok(stt.get("atr")) and _ok(stt.get("atr_pct")) else "")))
        st.append(Spacer(1, 7 * mm))

    # ---------------- 09 range
    if out.get("scenarios") or cone:
        st += head("09", "Range & scenarios")
        sc_ = {"bull": GOOD, "range": WARN, "bear": BAD}; icon = {"bull": "▲", "range": "◆", "bear": "▼"}
        scen = [x for x in out.get("scenarios") or [] if x.get("kind") in sc_]
        if scen:
            cells = [Paragraph(f"<font size=14>{icon[x['kind']]}</font><br/><b>{x['title']}</b><br/><font size=7 color='#5B6B78'>{x.get('text', '')}</font>",
                               ParagraphStyle("s", parent=S["body"], textColor=sc_[x["kind"]], leading=12)) for x in scen]
            t_ = Table([cells], colWidths=[CW / len(cells)] * len(cells))
            t_.setStyle(TableStyle([("BOX", (i, 0), (i, 0), 0.8, sc_[x["kind"]]) for i, x in enumerate(scen)] +
                                   [("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            st += [t_, Spacer(1, 6)]
        if cone and _ok(price):
            st += [Paragraph("Likely range: 80% band from the stock's own volatility", S["h3"]), chart_cone(cone, price, tech.get("levels") or {}),
                   read(f"If the price keeps moving with its usual volatility ({out.get('volatility_annual')}% a year), it should end inside each band about 8 times in 10. A width, not a direction.")]
        an = [x for x in out.get("analogs") or [] if x.get("count")]
        if an:
            st += [Spacer(1, 6), Paragraph("What happened after similar setups in this stock's past", S["h3"]),
                   table(["After", "Similar setups", "Median move", "Bad case (10%)", "Good case (90%)", "Ended higher"],
                         [[x["horizon"], str(x["count"]), pct(x.get("median")), pct(x.get("p10")), pct(x.get("p90")), f"{x.get('pct_up')}%"] for x in an],
                         [24 * mm, 28 * mm, 28 * mm, 30 * mm, 30 * mm, CW - 140 * mm]),
                   read("Past dates in this stock that matched today's conditions" + (f" ({', '.join(out.get('setup_used') or [])})" if out.get("setup_used") else "") + ". Few cases mean a wide margin of error.")]
        st.append(Spacer(1, 7 * mm))

    # ---------------- 10 ownership & entry
    st += head("10", "Ownership & entry check")
    sh = tbl.get("shareholding_quarterly")
    if sh and sh.get("columns"):
        r_ = sh["rows"]
        lines = []
        for k in ("Promoters", "FIIs", "DIIs", "Public"):
            v = (r_.get(k) or [])[-8:]
            if len(v) >= 2 and _ok(v[0]) and _ok(v[-1]):
                lines.append(("▲" if v[-1] > v[0] + 0.3 else "▼" if v[-1] < v[0] - 0.3 else "●", f"{k}: {v[0]:.2f}% → {v[-1]:.2f}% over {len(v)} quarters."))
        ns = (r_.get("No. of Shareholders") or [])[-8:]
        if len(ns) >= 2 and _ok(ns[0]) and _ok(ns[-1]):
            lines.append(("●", f"Shareholders: {ns[0]:,.0f} → {ns[-1]:,.0f}."))
        if m.get("pledged") is not None:
            lines.append(("!", f"Promoter shares pledged: {m['pledged']}%."))
        st.append(two_col(chart_holders(sh, MAIN_W / mm), insight("Who is buying", lines)))
        st.append(Spacer(1, 5))
    if ent.get("label"):
        good = ent.get("verdict") == "ENTER"
        st.append(callout(f"Entry check: {ent['label']}", " ".join(ent.get("reasons") or []) +
                          (f" Review the call if the price closes below ₹{ent['review_if']['below']:,.0f} and keeps falling." if (ent.get("review_if") or {}).get("below") else ""), GOOD if good else WARN))
        chk = ent.get("checks") or {}
        rows = [[k.title(), (v or {}).get("text", "")] for k, v in chk.items() if isinstance(v, dict)]
        if rows:
            st += [Spacer(1, 3), table(["Check", "Result"], rows, [26 * mm, CW - 26 * mm])]
        tr = ent.get("track") or {}
        bv = ((tr.get("by_verdict") or {}).get(ent.get("verdict")) or {})
        r12 = bv.get("r12") or {}
        if r12.get("n"):
            st += [Spacer(1, 5), Paragraph(f"How the {ent.get('verdict')} rule has done — real track record", S["h3"])]
            st += kpis([("Calls tested", f"{tr.get('verdicts', 0):,}", f"{tr.get('stocks', 0):,} NSE stocks · built {tr.get('built', '')}", INK),
                        (f"{ent.get('verdict')} → 12 months", pct(r12.get("median")), f"median · average {pct(r12.get('avg'))}", GOOD if (r12.get("median") or 0) > 0 else BAD),
                        ("Worst 10% of calls", pct(r12.get("worst10")), "or worse, 12 months later", BAD),
                        ("Beat the Nifty", f"{bv.get('beat_nifty', 0):.0f}%" if _ok(bv.get("beat_nifty")) else "—", f"share of {ent.get('verdict')} calls", INK)])
            st.append(read(f"The rule's record across every stock it was run on ({r12['n']:,} calls with 12 months of results), not a promise for this one."))
    st += [Spacer(1, 8 * mm), CondPageBreak(110 * mm)]

    # ---------------- documents + sources + glossary + disclaimer
    links = []
    for grp in co.get("documents") or []:
        for it in (grp.get("items") or [])[:3]:
            if it.get("url"):
                links.append([f"{grp.get('category', '')}: {it.get('title', '')}"[:110], it["url"]])
    base = [[f"Company page and financial statements (screener.in)", rep.get("source") or f"https://www.screener.in/company/{sym}/"],
            [f"Daily prices ({tech.get('source') or 'Yahoo Finance'})", f"https://finance.yahoo.com/quote/{sym}.NS/"],
            ["NSE quote page", f"https://www.nseindia.com/get-quotes/equity?symbol={sym}"]]
    st += links_page(base + links[:14] + [["SEBI investor education", "https://investor.sebi.gov.in/"]],
                     "Prices are delayed exchange data. Financial statements are as filed by the company and summarised by screener.in.")
    st += [Spacer(1, 6), Paragraph("Glossary", S["h2"]),
           table(["Term", "Meaning"], [["P/E", "Price ÷ a year's earnings per share: years of profit you pay for."], ["ROCE / ROE", "Profit as a % of all capital used / of shareholders' money."],
                                       ["OPM", "Operating profit as a % of sales."], ["EMA / DMA", "Average price over 50 or 200 days; EMA gives more weight to recent days."],
                                       ["RSI", "0–100 momentum gauge: above 70 often overbought, below 30 oversold."], ["MACD histogram", "Gap between two price averages: above zero = momentum up."],
                                       ["ATR", "Average True Range: the typical daily price range."], ["Altman Z · Piotroski · Beneish", "Standard tests of distress risk, financial strength and accounting quality."],
                                       ["Free cash flow", "Cash from operations minus money spent on fixed assets."]], [44 * mm, CW - 44 * mm]),
           Spacer(1, 8 * mm), CondPageBreak(130 * mm)]
    st += disclaimer_page(EQ_RISK)
    doc.build(st)
    return buf.getvalue()
