"""Mutual fund research report (PDF) from the same numbers Fund Lens shows: fund_page, the monthly portfolio, managers,
a SIP replayed on real NAVs and, when already worked out, the category ranking. Sections without data are left out."""
from __future__ import annotations

import io
import math
from datetime import date, timedelta

import numpy as np

from .kit import *  # noqa: F401,F403
from .kit import plt
from reportlab.lib.units import mm
from reportlab.platypus.doctemplate import NextPageTemplate


def _d(x):
    try:
        return date.fromisoformat(str(x)[:10]).strftime("%d %b %Y")
    except ValueError:
        return str(x)


def _ok(v):
    return isinstance(v, (int, float)) and not (isinstance(v, float) and math.isnan(v))


def quarterly(points, key):
    out, last = [], ""
    for p in points:
        d_ = key(p)
        k = d_[:4] + str((int(d_[5:7]) - 1) // 3)
        if k != last:
            out.append(p); last = k
    if points and out[-1] is not points[-1]:
        out.append(points[-1])
    return out


def cal_years(growth):
    """Jan-to-Jan returns from the weekly growth series (first point of each January)."""
    jan = {}
    for p in growth:
        if p["date"][5:7] == "01" and p["date"][:4] not in jan and p.get("bench") is not None:
            jan[p["date"][:4]] = p
    ys = sorted(jan)
    out = [(a, (jan[b]["fund"] / jan[a]["fund"] - 1) * 100, (jan[b]["bench"] / jan[a]["bench"] - 1) * 100) for a, b in zip(ys, ys[1:])]
    if ys and growth[-1]["date"][:4] == ys[-1] and growth[-1].get("bench"):
        out.append((ys[-1] + "*", (growth[-1]["fund"] / jan[ys[-1]]["fund"] - 1) * 100, (growth[-1]["bench"] / jan[ys[-1]]["bench"] - 1) * 100))
    return out


# ------------------------------------------------------------------ charts
def chart_spark(g, bname):
    f, ax = dark_fig(92, 36)
    xs = range(len(g)); fu = [p["fund"] for p in g]
    ax.plot(xs, fu, color="#2DD4BF", lw=1.8); ax.fill_between(xs, fu, min(fu) * 0.8, color="#2DD4BF", alpha=0.12)
    be = [p.get("bench") for p in g]
    if all(b is not None for b in be):
        ax.plot(xs, be, color="#8796A2", lw=1, ls="--"); ax.text(len(be) - 1, be[-1], f" ₹{be[-1]:,.0f}", color="#8796A2", fontsize=6.5, va="center")
    ax.text(len(fu) - 1, fu[-1], f" ₹{fu[-1]:,.0f}", color="white", fontsize=7.5, va="center", fontweight="bold")
    ax.text(0, max(fu) * 1.02, f"₹10,000 since {_d(g[0]['date'])}" + (f"  ·  dashed = {bname}" if bname else ""), color="#8FB3BC", fontsize=6.3, va="bottom")
    ax.set_xlim(0, len(fu) + 9); ax.set_ylim(min(fu) * 0.75, max(fu) * 1.12); ax.axis("off")
    return dark_png(f, 92 * mm)


def chart_trailing(per, bname):
    ks = [k for k, v in per.items() if _ok(v.get("fund"))]
    f, ax = fig(h_mm=56)
    x = np.arange(len(ks)); w = 0.38
    fu = [per[k]["fund"] for k in ks]; be = [per[k]["bench"] if _ok(per[k].get("bench")) else 0 for k in ks]
    ax.bar(x - w / 2, fu, w, color=[HEX["teal"] if v >= 0 else HEX["bad"] for v in fu], label="Fund")
    if any(be):
        ax.bar(x + w / 2, be, w, color=HEX["grey"], label=bname)
    for xi, v in zip(x - w / 2, fu):
        ax.text(xi, v, f"{v:.1f}", ha="center", va="bottom" if v >= 0 else "top", fontsize=6.6, color=HEX["teal"], fontweight="bold")
    ax.set_xticks(x, [k.replace("M", " mo").replace("Y", " yr") for k in ks]); ax.axhline(0, color="#9AA7B1", lw=0.6)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%"); style_ax(ax); ax.legend(frameon=False, fontsize=7.2)
    return to_img(f)


def chart_calendar(cy, bname):
    f, ax = fig(h_mm=56)
    x = np.arange(len(cy)); w = 0.4
    ax.bar(x - w / 2, [c[1] for c in cy], w, color=[HEX["teal"] if c[1] >= 0 else HEX["bad"] for c in cy], label="Fund")
    ax.bar(x + w / 2, [c[2] for c in cy], w, color="#C7D0D6", label=bname)
    for i, c in enumerate(cy):
        ax.text(i - w / 2, c[1], f"{c[1]:.0f}", ha="center", va="bottom" if c[1] >= 0 else "top", fontsize=5.8, color=HEX["teal"] if c[1] >= 0 else HEX["bad"], fontweight="bold")
    ax.axhline(0, color="#9AA7B1", lw=0.7); ax.set_xticks(x, [c[0] for c in cy], fontsize=6.3)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%"); style_ax(ax); ax.legend(frameon=False, fontsize=7, loc="upper right")
    return to_img(f)


def chart_growth(g, sname, bname):
    f, ax = fig(h_mm=68)
    xs = [date.fromisoformat(p["date"]) for p in g]; fu = [p["fund"] for p in g]
    be = [p.get("bench") for p in g]
    has_b = all(b is not None for b in be)
    if has_b:
        ax.plot(xs, be, color=HEX["grey"], lw=1.5, label=bname)
        ax.fill_between(xs, be, fu, where=[a >= b for a, b in zip(fu, be)], color=HEX["teal"], alpha=0.08)
        ax.annotate(f"₹{be[-1]:,.0f}", (xs[-1], be[-1]), xytext=(4, 0), textcoords="offset points", color="#6F7E8A", fontsize=7.5, va="center")
    ax.plot(xs, fu, color=HEX["teal"], lw=2.1, label=sname)
    ax.annotate(f"₹{fu[-1]:,.0f}", (xs[-1], fu[-1]), xytext=(4, 0), textcoords="offset points", color=HEX["teal"], fontsize=8, fontweight="bold", va="center")
    ax.yaxis.set_major_formatter(lambda v, _: f"₹{v/1000:.0f}k")
    ax.set_xlim(xs[0], xs[-1] + timedelta(days=max(200, (xs[-1] - xs[0]).days // 9)))
    style_ax(ax); ax.legend(frameon=False, fontsize=7.2, loc="upper left")
    return to_img(f)


def chart_rolling(pts, bname):
    f, ax = fig(h_mm=58)
    xs = [date.fromisoformat(p["date"]) for p in pts]; fu = [p["fund"] for p in pts]
    be = [p.get("bench") for p in pts]
    if all(b is not None for b in be):
        ax.fill_between(xs, be, fu, where=[a >= b for a, b in zip(fu, be)], color=HEX["good"], alpha=0.18, interpolate=True, label="Fund ahead")
        ax.fill_between(xs, be, fu, where=[a < b for a, b in zip(fu, be)], color=HEX["bad"], alpha=0.18, interpolate=True, label="Index ahead")
        ax.plot(xs, be, color=HEX["grey"], lw=1.3, label=bname)
    ax.plot(xs, fu, color=HEX["teal"], lw=1.9, label="Fund")
    ax.axhline(0, color="#9AA7B1", lw=0.7); ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    style_ax(ax); ax.legend(frameon=False, fontsize=6.8, ncol=4, loc="upper left")
    return to_img(f)


def chart_underwater(uw, top):
    f, ax = fig(h_mm=52)
    xs = [date.fromisoformat(p[0]) for p in uw]; v = [p[1] for p in uw]
    ax.fill_between(xs, v, 0, color=HEX["bad"], alpha=0.25); ax.plot(xs, v, color=HEX["bad"], lw=1)
    for x in top[:3]:
        bd = date.fromisoformat(x["bottom"])
        ax.annotate(f"{x['depth']:.1f}%\n{bd.strftime('%b %Y')}", (bd, x["depth"]), xytext=(0, -4), textcoords="offset points", fontsize=6.4, color=HEX["bad"], ha="center", va="top")
    ax.set_ylim(min(v) * 1.4 if v and min(v) < 0 else -5, 2)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%"); style_ax(ax)
    return to_img(f)


def chart_capture(up, down):
    f, ax = fig(w_mm=85, h_mm=44)
    ax.barh(["Up months", "Down months"], [100, 100], color="#EEF2F4", height=0.55)
    bars = ax.barh(["Up months", "Down months"], [up, down], color=[HEX["good"], HEX["bad"]], height=0.55)
    for b, v in zip(bars, [up, down]):
        ax.text(v + 2, b.get_y() + b.get_height() / 2, f"{v:.0f}%", va="center", fontsize=8, fontweight="bold")
    ax.axvline(100, color="#5B6B78", lw=0.8, ls="--"); ax.text(100, 1.42, "index = 100", fontsize=6.5, color="#5B6B78", ha="center")
    ax.set_xlim(0, max(125, up * 1.15, down * 1.15)); ax.invert_yaxis(); style_ax(ax, grid_y=False); ax.set_xticks([])
    return to_img(f, w=85 * mm)


def chart_top10(top):
    f, ax = fig(w_mm=100, h_mm=70)
    t = top[::-1]
    lead = top[0].get("industry")
    ax.barh([str(x["name"]).replace(" Ltd.", "").replace(" Limited", "").replace(" Ltd", "")[:28] for x in t], [x["pct"] for x in t],
            color=[HEX["teal"] if x.get("industry") == lead else HEX["blue"] for x in t], height=0.62)
    for i, x in enumerate(t):
        ax.text(x["pct"], i, f" {x['pct']:.2f}%", va="center", fontsize=6.6)
    ax.set_xlim(0, max(x["pct"] for x in t) * 1.3); style_ax(ax, grid_y=False); ax.set_xticks([])
    if lead:
        ax.text(0.98, 0.02, f"■ {lead.lower()}  ■ others", transform=ax.transAxes, ha="right", fontsize=6.3, color="#5B6B78")
    return to_img(f, w=100 * mm)


def chart_sectors(sec):
    f, ax = fig(w_mm=78, h_mm=68)
    cols = ["#0F9D8A", "#3B6FD8", "#E09B2D", "#8E6BD8", "#D64545", "#2BB3C0", "#7FA650", "#C97BB0", "#9AA7B1", "#DCE3E8", "#B5A27A", "#6B8BA4"]
    ax.pie([x["pct"] for x in sec], colors=cols[:len(sec)], startangle=90, counterclock=False, wedgeprops=dict(width=0.36, edgecolor="white", linewidth=1))
    ax.text(0, 0.08, f"{sec[0]['pct']:.0f}%", ha="center", fontsize=13, fontweight="bold", color=HEX["teal"])
    ax.text(0, -0.2, sec[0]["name"][:18].lower(), ha="center", fontsize=6.6, color="#5B6B78"); ax.set_aspect("equal")
    return to_img(f, w=70 * mm), cols


def chart_mix(mix):
    parts = [(n, mix.get(k) or 0, c) for n, k, c in (("Large", "large", HEX["teal"]), ("Mid", "mid", HEX["blue"]), ("Small", "small", HEX["amber"]),
                                                    ("Foreign", "foreign", "#8E6BD8"), ("Unranked", "unranked", HEX["grey"])) if (mix.get(k) or 0) > 0]
    if not parts:
        return None
    f, ax = fig(h_mm=15)
    left = 0
    for n, v, c in parts:
        ax.barh([0], [v], left=left, color=c, height=0.7)
        if v > 5:
            ax.text(left + v / 2, 0, f"{n} {v:.1f}%", ha="center", va="center", fontsize=7.3, color="white", fontweight="bold")
        left += v
    ax.set_xlim(0, left); ax.axis("off")
    return to_img(f)


def chart_sip(rows, nav, bench_rows=None):
    """Money put in vs what it was worth, month by month, from the SIP's own instalments."""
    f, ax = fig(h_mm=58)
    import bisect
    units, inv, xs, vals, invs = 0.0, 0.0, [], [], []
    for r in rows:
        units += r["units"]; inv += r["amount"]
        xs.append(date.fromisoformat(r["date"])); vals.append(units * r["nav"]); invs.append(inv)
    if nav:
        last = nav[-1]
        xs.append(date.fromisoformat(last[0])); vals.append(units * last[1]); invs.append(inv)
    ax.fill_between(xs, invs, color="#E3E9ED", step="post", label="Money put in")
    ax.plot(xs, vals, color=HEX["teal"], lw=2, label="What it was worth")
    ax.annotate(f"₹{vals[-1]:,.0f}", (xs[-1], vals[-1]), xytext=(4, 0), textcoords="offset points", fontsize=7.5, color=HEX["teal"], fontweight="bold", va="center")
    ax.annotate(f"₹{invs[-1]:,.0f}", (xs[-1], invs[-1]), xytext=(4, -8), textcoords="offset points", fontsize=7, color="#5B6B78", va="center")
    ax.yaxis.set_major_formatter(lambda v, _: f"₹{v/100000:.1f}L" if v >= 100000 else f"₹{v/1000:.0f}k")
    ax.set_xlim(xs[0], xs[-1] + timedelta(days=max(120, (xs[-1] - xs[0]).days // 8)))
    style_ax(ax); ax.legend(frameon=False, fontsize=7, loc="upper left")
    return to_img(f)


# ------------------------------------------------------------------ build
def build(page: dict, hold: dict, mgr: dict, sips: list, nav: list, rank: dict | None) -> bytes:
    with LOCK:
        return _build(page, hold, mgr, sips, nav, rank)


def _build(page, hold, mgr, sips, nav, rank):
    s = page["scheme"]; per = page.get("periods") or {}; risk = page.get("risk") or {}; dd = page.get("drawdowns") or {}
    roll = page.get("rolling") or {}; ter = page.get("ter") or {}; g = page.get("growth") or []
    B = (page.get("benchmark") or {}).get("name") or ""
    asof = _d(s.get("date")); sname = s["name"]
    hold = hold if (hold or {}).get("status") == "ready" else {}
    mgr = mgr if (mgr or {}).get("status") == "ready" else {}
    buf = io.BytesIO()
    doc = Doc(buf, "Fund report", sname, asof, [], rid=f"EL-F-{s['code']}-{str(s.get('date', ''))[:10].replace('-', '')}")
    r3 = {k: v for k, v in (roll.get(3) or roll.get("3") or {}).items() if k != "points"}
    p3 = (roll.get(3) or roll.get("3") or {}).get("points") or []
    top_dd = dd.get("top") or []
    cat = (s.get("category") or "").split(" - ")[-1]
    plan = " · ".join(x for x in (s.get("plan"), s.get("option")) if x)

    # ---------------- cover
    st = cover_head("MUTUAL FUND RESEARCH REPORT", sname, " · ".join(x for x in (plan, cat, s.get("amc"), f"AMFI {s['code']}") if x))
    if g:
        gl = g[-1]
        text = f"since {_d(g[0]['date'])}" + (f", against ₹{gl['bench']:,.0f} in the {B}." if gl.get("bench") else ".")
        if _ok(r3.get("beat_pct")):
            text += f" Ahead of its index in {r3['beat_pct']:.0f}% of {r3.get('count')} three-year windows."
        if _ok(risk.get("downside_capture")):
            text += f" In falling months it lost about {risk['downside_capture']:.0f}% as much as the index."
        gimg = gauge_dark(r3["beat_pct"], 0, 100, [(40, "#D64545"), (60, "#E09B2D"), (100, "#1E9E5A")], f"{r3['beat_pct']:.0f}%", "OF 3-YR WINDOWS AHEAD OF INDEX") if _ok(r3.get("beat_pct")) else Spacer(1, 1)
        st += [cover_hero(gimg, "THE SHORT VERSION", f"₹10,000 → ₹{gl['fund']:,.0f}", text,
                          f"RISKOMETER  ·  <font color='#F87171'><b>{mgr.get('risk') or '—'}</b></font>"), Spacer(1, 6 * mm)]
    pv = lambda k: per.get(k) or {}
    st.append(dark_tiles([("NAV", f"₹{s['nav']:,.2f}" if _ok(s.get("nav")) else "—", asof, None)] +
                         [(lab, pct(pv(k).get("fund")), f"index {pct(pv(k).get('bench'))}" if _ok(pv(k).get("bench")) else "",
                           GREEN_L if (pv(k).get("fund") or 0) >= (pv(k).get("bench") or -999) else RED_L) for k, lab in (("1Y", "1 year"), ("5Y", "5 years, a year"), ("10Y", "10 years, a year"))]))
    st.append(Spacer(1, 3))
    st.append(dark_tiles([("Worst fall", pct(top_dd[0]["depth"]) if top_dd else "—", f"bottom {_d(top_dd[0]['bottom'])}" if top_dd else "", RED_L),
                          ("Volatility", pct(risk.get("volatility"), sign=False), "a year, last 5 years", None),
                          ("Expense ratio", f"{ter['direct'] if s.get('plan', '').lower().startswith('direct') else ter.get('regular')}%" if ter else "—",
                           f"Direct {ter.get('direct')}% · Regular {ter.get('regular')}%" if ter else "", None),
                          ("Stocks held", f"{hold['counts']['stocks']}" if hold else "—", f"top 10 = {hold['top10_pct']:.0f}%" if hold else "portfolio not read yet", None)]))
    st.append(Spacer(1, 7 * mm))
    toc = ["Executive dashboard", "Returns", "Consistency", "SIP replay", "Risk & falls", "Portfolio", "Changes this month", "Managers & costs", "Sources · Glossary · Disclaimer"]
    if len(g) > 10:
        st.append(cover_bottom(chart_spark(quarterly(g, lambda p: p["date"]), B), toc))
    st += [NextPageTemplate("page"), PageBreak()]

    # ---------------- 01 dashboard
    st += head("01", "Executive dashboard", "The whole report on one page.")
    take = []
    if _ok(pv("5Y").get("fund")) and _ok(pv("5Y").get("bench")):
        dlt = pv("5Y")["fund"] - pv("5Y")["bench"]
        take.append(("✔" if dlt > 0 else "✖", f"5-yr return {pv('5Y')['fund']:.1f}% a year vs {pv('5Y')['bench']:.1f}% for the index ({dlt:+.1f} pts a year)."))
    if _ok(r3.get("beat_pct")):
        take.append(("✔" if r3["beat_pct"] >= 60 else "●" if r3["beat_pct"] >= 40 else "✖", f"Ahead of the index in {r3['beat_pct']:.0f}% of all 3-year holding periods since {_d(r3.get('from'))}."))
    if _ok(risk.get("downside_capture")):
        take.append(("✔" if risk["downside_capture"] < 90 else "✖", f"Down months: lost {risk['downside_capture']:.0f}% of the index's fall; beta {risk.get('beta')}."))
    if hold and hold.get("sectors"):
        take.append(("●", f"Biggest sector {hold['sectors'][0]['name']} at {hold['sectors'][0]['pct']:.0f}%; top 10 stocks = {hold['top10_pct']:.0f}%."))
    if top_dd:
        x = top_dd[0]
        take.append(("●", f"Deepest fall {x['depth']:.1f}% ({_d(x['peak'])} → {_d(x['bottom'])})" + (f"; recovered in {x['days_to_recover']} days." if x.get("days_to_recover") else "; not yet recovered.")))
    if rank and rank.get("pos"):
        take.append(("●", f"Category rank: #{rank['pos']} of {rank['of']} funds on the weekly 3-year ranking."))
    if ter:
        take.append(("●", f"Costs {ter.get('direct')}% a year (Direct), {ter.get('regular')}% (Regular)."))
    dna_l, dna_v = [], []
    for lab, v in (("5-yr return\n(0–25%/yr)", pv("5Y").get("fund") and pv("5Y")["fund"] / 25 * 100), ("Beat index\n(% of 3-yr windows)", r3.get("beat_pct")),
                   ("Up capture\n(0–150%)", risk.get("upside_capture") and risk["upside_capture"] / 150 * 100), ("Downside shield\n(100 − down capture)", risk.get("downside_capture") and 100 - risk["downside_capture"]),
                   ("Months up\n(%)", risk.get("positive_months")), ("Low cost\n(2% − TER, scaled)", ter.get("direct") and (2 - ter["direct"]) / 2 * 100)):
        if _ok(v):
            dna_l.append(lab); dna_v.append(int(round(max(0, min(100, v)))))
    if len(dna_v) >= 3:
        st.append(two_col([Paragraph("Fund DNA (each axis is a real figure on the scale shown)", S["h3"]), radar(dna_l, dna_v, w_mm=84, h_mm=74)], insight("Key takeaways", take), side_w=82 * mm))
    else:
        st.append(insight("Key takeaways", take, w=CW))
    cards = []
    if _ok(r3.get("beat_pct")):
        cards.append(card("3-yr windows ahead", gauge(r3["beat_pct"], 0, 100, [(40, HEX["bad"]), (60, HEX["amber"]), (100, HEX["good"])], "% of windows"), f"{r3.get('count')} windows"))
    if _ok(risk.get("downside_capture")):
        cards.append(card("Downside capture", gauge(risk["downside_capture"], 0, 150, [(80, HEX["good"]), (100, HEX["amber"]), (150, HEX["bad"])], "% of index loss"), "below 100 = falls less than the market"))
    if rank and rank.get("pos"):
        pctile = (1 - (rank["pos"] - 1) / max(rank["of"], 1)) * 100
        cards.append(card("Category rank", gauge(pctile, 0, 100, [(25, HEX["bad"]), (75, HEX["amber"]), (100, HEX["good"])], f"#{rank['pos']} of {rank['of']}", fmt="{:.0f}"), "weekly 3-year ranking, higher is better"))
    elif ter.get("direct"):
        cards.append(card("Expense ratio", gauge(ter["direct"], 0, 2.25, [(0.75, HEX["good"]), (1.25, HEX["amber"]), (2.25, HEX["bad"])], "% a year, Direct", fmt="{:.2f}"), f"Regular {ter.get('regular')}%"))
    if cards:
        st += [Spacer(1, 5), grid3(cards)]
    st.append(Spacer(1, 7 * mm))

    # ---------------- 02 returns
    st += head("02", "Returns", f"Trailing returns to {asof}. Periods over a year are a yearly rate (CAGR)." + (f" Index = {B}, with dividends reinvested." if B else ""))
    if per:
        st.append(chart_trailing(per, B))
        rows = [[k.replace("M", " months").replace("Y", " years"), pct(v.get("fund")), pct(v.get("bench")),
                 Paragraph(f"<font color='{'#1E9E5A' if (v['fund'] - v['bench']) >= 0 else '#D64545'}'><b>{v['fund'] - v['bench']:+.2f} pts</b></font>", S["cell"]) if _ok(v.get("fund")) and _ok(v.get("bench")) else "—"]
                for k, v in per.items() if _ok(v.get("fund"))]
        st.append(table(["Period", "Fund", "Index", "Fund minus index"], rows, [40 * mm, 40 * mm, 40 * mm, CW - 120 * mm]))
    cy = cal_years(g) if g and g[0].get("bench") is not None else []
    if len(cy) >= 3:
        st += [Spacer(1, 5), Paragraph("Year by year", S["h3"]), chart_calendar(cy, B),
               read(f"Each pair is one year, first week of January to first week of the next January (*the current year runs to {asof}). The fund beat the index in {sum(1 for c in cy if c[1] > c[2])} of {len(cy)} years.")]
    st.append(Spacer(1, 7 * mm))
    if len(g) > 10:
        st += [Paragraph(f"₹10,000 invested on {_d(g[0]['date'])}", S["h3"]), chart_growth(g, sname, B),
               read("The green band is where the fund was ahead of the index. Values are after all costs (NAV is net of the expense ratio)."), Spacer(1, 6)]

    # ---------------- 03 consistency
    if p3:
        st += head("03", "Consistency", f"Every 3-year holding period from {_d(r3.get('from'))} — {r3.get('count')} of them — not one lucky date.")
        st += kpis([("Ahead of index", f"{r3['beat_pct']:.1f}%" if _ok(r3.get("beat_pct")) else "—", f"of {r3.get('compared')} windows", GOOD),
                    ("Typical 3-yr return", pct(r3.get("median")), "median, a year", INK), ("Best 3 years", pct(r3.get("max")), "a year", GOOD), ("Worst 3 years", pct(r3.get("min")), "a year", BAD)])
        st.append(chart_rolling(quarterly(p3, lambda p: p["date"]), B))
        rows = []
        for y in (1, 3, 5):
            rr = roll.get(y) or roll.get(str(y)) or {}
            if rr.get("count"):
                rows.append([f"{y} year{'s' if y > 1 else ''}", str(rr["count"]), pct(rr.get("median")), pct(rr.get("min")), pct(rr.get("max")), f"{rr['beat_pct']:.0f}%" if _ok(rr.get("beat_pct")) else "—"])
        if rows:
            st.append(table(["Holding period", "Windows", "Median", "Worst", "Best", "Ahead of index"], rows, [30 * mm, 24 * mm, 28 * mm, 28 * mm, 28 * mm, CW - 138 * mm]))
        st.append(read("Each point is the yearly return of an investor who held exactly 3 years up to that date. Green: fund ahead; red: index ahead."))
        st.append(Spacer(1, 7 * mm))

    # ---------------- 04 SIP
    sips = [x for x in sips if x.get("fund")]
    if sips:
        st += head("04", "SIP replay", "A monthly SIP replayed on the fund's real NAVs: every instalment bought units at that day's NAV.")
        rows = []
        for x in sips:
            fz, bz = x["fund"], x.get("bench")
            rows.append([x["label"], f"{fz['instalments']}", inr(fz["invested"]), inr(fz["value"]), pct(fz.get("xirr")), inr(bz["value"]) if bz else "—", pct(bz.get("xirr")) if bz else "—"])
        st.append(table(["SIP of ₹5,000 a month", "Instalments", "Put in", "Worth today", "XIRR", "Same in index", "Index XIRR"], rows, [36 * mm, 20 * mm, 24 * mm, 26 * mm, 18 * mm, 30 * mm, CW - 154 * mm]))
        big = max(sips, key=lambda x: x["fund"]["instalments"])
        st += [Spacer(1, 4), Paragraph(f"{big['label']}: money put in vs what it was worth", S["h3"]), chart_sip(big["fund"]["rows"], nav),
               read("XIRR is the yearly return on money that went in a bit at a time; it is the fair way to measure a SIP. Index column: the same instalments on the same days into the index's total-return series.")]
        st.append(Spacer(1, 7 * mm))

    # ---------------- 05 risk
    st += head("05", "Risk & falls", "How far it has fallen from a high, and how long each fall lasted. Daily NAVs.")
    uw = dd.get("underwater") or []
    if len(uw) > 10:
        st.append(chart_underwater(quarterly(uw, lambda p: p[0]) if len(uw) > 400 else uw, top_dd))
    if top_dd:
        st.append(table(["Fall", "High before", "Bottom", "Back to the high", "Falling for", "Recovery took"],
                        [[pct(x["depth"]), _d(x["peak"]), _d(x["bottom"]), _d(x["recovered"]) if x.get("recovered") else "not yet", f"{x['days_down']} days",
                          f"{x['days_to_recover']} days" if x.get("days_to_recover") else "—"] for x in top_dd], [22 * mm, 30 * mm, 30 * mm, 32 * mm, 26 * mm, CW - 140 * mm]))
        st.append(read("Zero = a new high. The red area is the distance below the last high." + (f" Ulcer index {dd['ulcer']}: lower is calmer." if dd.get("ulcer") else "")))
    if risk:
        left = [Paragraph("Up and down capture", S["h3"]), chart_capture(risk["upside_capture"], risk["downside_capture"])] if _ok(risk.get("upside_capture")) and _ok(risk.get("downside_capture")) else [Spacer(1, 1)]
        right = [Paragraph(f"Risk numbers ({_d(risk.get('from'))} – {_d(risk.get('to'))})", S["h3"]),
                 table(["Measure", "Value"], [[a_, b_] for a_, b_ in (("Volatility (a year)", pct(risk.get("volatility"), sign=False)), ("Beta vs index", risk.get("beta")),
                                                                     ("Sortino ratio", risk.get("sortino")), ("Best month", pct(risk.get("best_month"))), ("Worst month", pct(risk.get("worst_month"))),
                                                                     ("Months with a gain", f"{risk.get('positive_months')}%"), ("Months ahead of index", f"{risk.get('beat_months_pct')}%")) if b_ is not None],
                       [45 * mm, 33 * mm])]
        t_ = Table([[left, right]], colWidths=[92 * mm, CW - 92 * mm])
        t_.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (0, 0), 8)]))
        st += [Spacer(1, 4), t_]
        if _ok(risk.get("upside_capture")) and _ok(risk.get("beta")):
            st.append(read(f"In months the index rose, the fund rose {risk['upside_capture']:.0f}% as much; in months it fell, the fund fell {risk['downside_capture']:.0f}% as much. "
                           f"Beta {risk['beta']}: a 10% index move has meant about {risk['beta'] * 10:.1f}% for the fund."))
    st.append(Spacer(1, 7 * mm))

    # ---------------- 06 portfolio
    if hold:
        st += head("06", "Portfolio", f"From {s.get('amc')}'s monthly portfolio file, {_d(hold.get('as_of') or hold.get('month'))}: {hold['counts']['stocks']} stocks, "
                                      f"{hold['totals']['equity']:.1f}% in shares, {hold['totals']['other']:.1f}% cash and others.")
        left = [Paragraph(f"Top 10 holdings — {hold['top10_pct']:.1f}% of the fund", S["h3"]), chart_top10(hold["top10"])] if hold.get("top10") else [Spacer(1, 1)]
        right = [Spacer(1, 1)]
        if hold.get("sectors"):
            pie, cols = chart_sectors(hold["sectors"][:12])
            lt = Table([[Paragraph(f"<font color='{c}'>■</font> {x['name']}", S["cell"]), Paragraph(f"{x['pct']:.1f}%", S["cell"])] for x, c in zip(hold["sectors"][:12], cols)], colWidths=[60 * mm, 14 * mm])
            lt.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
            right = [Paragraph("Sectors", S["h3"]), pie, lt]
        t_ = Table([[left, right]], colWidths=[102 * mm, CW - 102 * mm]); t_.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        st.append(t_)
        mx = chart_mix(hold.get("mix") or {})
        if mx:
            st += [Spacer(1, 4), Paragraph("Company size (SEBI large / mid / small cap list)", S["h3"]), mx,
                   read("Large caps are the 100 biggest listed companies, mid caps the next 150, small caps the rest." +
                        (f" {hold['label']['note']}" if (hold.get("label") or {}).get("note") else ""))]
        lab = hold.get("label") or {}
        if lab.get("checks"):
            st += [Spacer(1, 4), Paragraph("Does the portfolio match its SEBI category?", S["h3"]),
                   table(["Rule", "Portfolio", "OK"], [[c.get("what", ""), f"{c.get('actual')}{'%' if '%' in c.get('what', '') else ''}", Paragraph({True: "<font color='#1E9E5A'>✔</font>", False: "<font color='#D64545'>✖</font>"}.get(c.get("ok"), "—"), S["cell"])]
                                                     for c in lab["checks"]], [80 * mm, 60 * mm, CW - 140 * mm])]
        allr = hold.get("all") or []
        if len(allr) > 10:
            st += [Spacer(1, 6 * mm), CondPageBreak(60 * mm), Paragraph(f"All holdings, largest first ({min(len(allr), 40)} of {len(allr)})", S["h3"])]
            half = (min(len(allr), 40) + 1) // 2
            rows = []
            for i in range(half):
                a_ = allr[i]; b_ = allr[i + half] if i + half < min(len(allr), 40) else None
                rows.append([f"{i + 1}. {a_['n'][:34]}", f"{a_['p']:.2f}%", f"{i + half + 1}. {b_['n'][:34]}" if b_ else "", f"{b_['p']:.2f}%" if b_ else ""])
            st.append(table(["Company", "Weight", "Company", "Weight"], rows, [CW / 2 - 18 * mm, 18 * mm, CW / 2 - 18 * mm, 18 * mm]))
        st.append(Spacer(1, 7 * mm))

        # ---------------- 07 changes
        ch = hold.get("changes") or {}
        if ch:
            cnt = ch.get("counts") or {}
            st += head("07", "Changes this month", f"{_d(hold.get('prev_as_of') or hold.get('prev_month'))} → {_d(hold.get('as_of') or hold.get('month'))}: what the manager bought and sold.")
            st += kpis([("New stocks", str(cnt.get("new", 0)), "bought for the first time", GOOD), ("Exited", str(cnt.get("exited", 0)), "sold completely", BAD),
                        ("Added to", str(cnt.get("added", 0)), "more shares than last month", GOOD), ("Trimmed", str(cnt.get("trimmed", 0)), "fewer shares than last month", BAD)])
            for title, k, f_ in (("New buys", "new", lambda r: [r["name"][:44], f"{r['pct_now']:.2f}%", "new"]),
                                 ("Sold out", "exited", lambda r: [r["name"][:44], f"{r['pct_before']:.2f}% before", "exited"]),
                                 ("Biggest additions", "added", lambda r: [r["name"][:44], f"{r['pct_before']:.2f}% → {r['pct_now']:.2f}%", f"{r['change_pct']:+.0f}% shares" if _ok(r.get("change_pct")) else ""]),
                                 ("Biggest cuts", "trimmed", lambda r: [r["name"][:44], f"{r['pct_before']:.2f}% → {r['pct_now']:.2f}%", f"{r['change_pct']:+.0f}% shares" if _ok(r.get("change_pct")) else ""])):
                rows_ = [f_(r) for r in (ch.get(k) or [])[:8]]
                if rows_:
                    st += [CondPageBreak(35 * mm), Paragraph(title, S["h3"]), table(["Company", "Weight", "Change"], rows_, [90 * mm, 50 * mm, CW - 140 * mm]), Spacer(1, 4)]
            deals = hold.get("deals") or page.get("deals") or []
            if deals:
                st += [CondPageBreak(35 * mm), Paragraph("Bulk and block deals by this fund house (last 120 days)", S["h3"]),
                       table(["Date", "Company", "Side", "Quantity"], [[_d(x.get("date")), x.get("name") or x.get("symbol", ""), x.get("side", ""), f"{x.get('qty', 0):,}"] for x in deals[:10]],
                             [26 * mm, 90 * mm, 20 * mm, CW - 136 * mm])]
            st.append(Spacer(1, 7 * mm))

    # ---------------- 08 managers & costs
    st += head("08", "Managers & costs")
    ppl = mgr.get("people") or []
    if ppl:
        rows = []
        for p_ in ppl:
            for f_ in (p_.get("funds") or [])[:6]:
                y3 = f_.get("3Y") or {}
                rows.append([p_["name"] if f_ is p_["funds"][0] else "", f_["name"][:40] + (" (this fund)" if f_.get("this") else ""), (f_.get("category") or "").split(" - ")[-1][:22],
                             pct(y3.get("fund")), pct(y3.get("bench"))])
        st.append(Paragraph("The managers and the other funds they run", S["h3"]))
        st.append(table(["Manager", "Fund", "Category", "3 yrs, a yr", "Its index"], rows, [30 * mm, 62 * mm, 34 * mm, 24 * mm, CW - 150 * mm]))
        st.append(read("A manager who beats the index across several funds is less likely to be lucky in one. " +
                       "; ".join(f"{p_['name']}: beat the index over 3 years in {p_['beat3']} of {p_['with3']} funds" for p_ in ppl if p_.get("with3"))))
        st.append(Spacer(1, 5))
    if ter:
        r10 = pv("10Y").get("fund") or pv("5Y").get("fund")
        gap = (ter.get("regular") or 0) - (ter.get("direct") or 0)
        if _ok(r10) and gap > 0:
            yrs = "10" if pv("10Y").get("fund") else "5"
            v_dir = 100000 * (1 + r10 / 100) ** 10; v_reg = 100000 * (1 + (r10 - gap) / 100) ** 10
            st.append(callout("What the plan you pick costs over 10 years",
                              f"Direct takes {ter['direct']}% a year; Regular takes {ter['regular']}% — {gap:.2f} points more, every year. <b>Illustration:</b> ₹1,00,000 growing at this fund's own {yrs}-year return of {r10:.2f}% a year "
                              f"becomes <b>{inr(v_dir)}</b> in Direct; {gap:.2f} points slower in Regular it becomes {inr(v_reg)} — about <b>{inr(v_dir - v_reg)}</b> less. Future returns will differ; the cost gap will not."))
            st.append(Spacer(1, 5))
    facts = [["Objective", mgr.get("objective") or "—"], ["Category", s.get("category") or "—"], ["Riskometer", mgr.get("risk") or "—"], ["Benchmark used here", B or "—"],
             ["ISIN", s.get("isin") or "—"], ["NAV history used", f"{_d((page.get('history') or {}).get('from'))} to {_d((page.get('history') or {}).get('to'))} ({(page.get('history') or {}).get('days', 0):,} days)"]]
    if ter:
        facts.append(["Expense ratio", f"Direct {ter.get('direct')}% · Regular {ter.get('regular')}% (AMFI, {_d(ter.get('date'))})"])
    if page.get("tracking"):
        tk = page["tracking"]
        facts.append(["Index tracking (1-yr windows)", f"median {tk['median']:+.2f} pts, worst {tk['worst']:+.2f}, best {tk['best']:+.2f}"])
    st.append(table(["", ""], facts, [44 * mm, CW - 44 * mm]))
    st += [Spacer(1, 8 * mm), CondPageBreak(110 * mm)]

    links = [["NAV history of every scheme (AMFI)", "https://www.amfiindia.com/net-asset-value/nav-history"],
             ["Expense ratio (TER) of every scheme (AMFI)", "https://www.amfiindia.com/ter-of-mf-schemes"]]
    if B:
        links.append([f"{B} history (niftyindices.com)", "https://www.niftyindices.com/reports/historical-data"])
    if hold.get("source_url"):
        links.append([f"Portfolio file, {_d(hold.get('as_of') or hold.get('month'))} ({s.get('amc')})", hold["source_url"]])
    if (hold.get("cap_source") or {}).get("url"):
        links.append([f"AMFI large/mid/small cap list ({hold['cap_source'].get('period')})", hold["cap_source"]["url"]])
    links += [["Fund managers and riskometer (Kuvera)", "https://kuvera.in/"],
              ["SEBI categories of mutual fund schemes (AMFI explainer)", "https://amfiindia.com/investor-corner/knowledge-center/SEBI-categorization-of-mutual-fund-schemes.html"],
              ["AMFI investor centre: NAVs, factsheets, CAS, complaints", "https://www.amfiindia.com/investor-corner/online-center/NAV-info.html"],
              ["SEBI investor education", "https://investor.sebi.gov.in/"]]
    st += links_page(links, "NAVs are as published by AMFI each evening. Portfolio weights are as disclosed by the fund house for the month shown.")
    st += [Spacer(1, 6), Paragraph("Glossary", S["h2"]),
           table(["Term", "Meaning"], [["NAV", "Value of one unit, worked out after market close each day."], ["CAGR", "The steady yearly return that turns the start value into the end value."],
                                       ["XIRR", "Yearly return on money invested at different times (used for SIPs)."], ["TRI", "Total Return Index: the index with dividends put back in."],
                                       ["Rolling return", "Return over a fixed length from every possible start date."], ["Drawdown", "Fall from the last high; recovery is the day the NAV gets back to it."],
                                       ["Capture ratio", "How much of the index's up or down move the fund caught."], ["Expense ratio", "Yearly fee taken from the fund's assets, already in the NAV."]],
                 [32 * mm, CW - 32 * mm]), Spacer(1, 8 * mm), CondPageBreak(130 * mm)]
    st += disclaimer_page(MF_RISK)
    doc.build(st)
    return buf.getvalue()
