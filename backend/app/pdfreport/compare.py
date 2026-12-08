"""Fund comparison report (PDF) from compare.compare(): every number on the same dates for 2–4 funds."""
from __future__ import annotations

import io
from datetime import date, timedelta

import numpy as np

from .kit import *  # noqa: F401,F403
from reportlab.lib.units import mm
from reportlab.platypus.doctemplate import NextPageTemplate

SER = ["#0F9D8A", "#3B6FD8", "#E09B2D", "#D64545"]
SER_D = ["#2DD4BF", "#60A5FA", "#FBBF24", "#F87171"]


def _d(x):
    try:
        return date.fromisoformat(str(x)[:10]).strftime("%d %b %Y")
    except ValueError:
        return str(x)


def short(n):
    return n.split(" - ")[0].replace(" Fund", "").replace(" FUND", "").title() if n.isupper() else n.split(" - ")[0].replace(" Fund", "")


def _quarterly(g):
    out, last = [], ""
    for p in g:
        k = p["date"][:4] + str((int(p["date"][5:7]) - 1) // 3)
        if k != last:
            out.append(p); last = k
    if g and out[-1] is not g[-1]:
        out.append(g[-1])
    return out


def build(c: dict) -> bytes:
    with LOCK:
        return _build(c)


def _build(c):
    FS, win, h = c["funds"], c["window"], c.get("h2h") or {}
    g = c.get("growth") or []
    asof = _d(win["to"])
    names = [short(f["name"]) for f in FS]
    buf = io.BytesIO()
    doc = Doc(buf, "Fund comparison", " vs ".join(names)[:70], asof, [], rid=f"EL-C-{'-'.join(f['code'] for f in FS)}")
    st = cover_head("FUND COMPARISON REPORT", f"{len(FS)} funds, same dates", " vs ".join(names) + f" · {_d(win['from'])} – {asof} ({win['years']} years)")
    st += [Paragraph("₹10,000 PUT INTO EACH, SAME DAY", ParagraphStyle("vl", fontName="Bold", fontSize=7, leading=9, textColor=MUTE_D)), Spacer(1, 3)]
    tc = [colors.HexColor(x) for x in SER_D]
    st.append(dark_tiles([(names[i], f"₹{f['end_value']:,.0f}", f"{pct(f.get('whole'))} a year · cost {f['ter']}%" if f.get("ter") is not None else f"{pct(f.get('whole'))} a year", tc[i]) for i, f in enumerate(FS)], cols=len(FS)))

    tests = [("1-year return", [f["periods"].get("1Y") for f in FS], True, pct), ("3-year return, a year", [f["periods"].get("3Y") for f in FS], True, pct),
             ("5-year return, a year", [f["periods"].get("5Y") for f in FS], True, pct), ("Whole window, a year", [f.get("whole") for f in FS], True, pct),
             ("Came first (3-yr windows)", [(h.get("best_pct") or {}).get(f["code"]) for f in FS], True, lambda v: f"{v:.0f}%"),
             ("Typical 3-yr return", [(h.get("median") or {}).get(f["code"]) for f in FS], True, pct),
             ("Worst 3-yr return", [(h.get("worst") or {}).get(f["code"]) for f in FS], True, pct),
             ("Worst fall", [(f.get("worst_fall") or {}).get("depth") for f in FS], True, pct),
             ("Volatility, a year", [(f.get("risk") or {}).get("vol") for f in FS], False, lambda v: f"{v:.2f}%"),
             ("Worst month", [(f.get("risk") or {}).get("worst_month") for f in FS], True, pct),
             ("Months with a gain", [(f.get("risk") or {}).get("up_months") for f in FS], True, lambda v: f"{v:.1f}%"),
             ("Expense ratio", [f.get("ter") for f in FS], False, lambda v: f"{v:.2f}%")]
    tests = [t for t in tests if all(v is not None for v in t[1])]
    wins = [0] * len(FS)
    for _, vals, high, _f in tests:
        wins[max(range(len(vals)), key=lambda k: vals[k] if high else -vals[k])] += 1
    st += [Spacer(1, 3), dark_tiles([(names[i], f"{w} of {len(tests)}", "scorecard tests won", tc[i]) for i, w in enumerate(wins)], cols=len(FS)), Spacer(1, 7 * mm)]
    # spark
    q = _quarterly(g)
    if len(q) > 3:
        f_, ax = dark_fig(92, 36)
        ends = []
        for i, fd in enumerate(FS):
            ys = [p.get(fd["code"]) for p in q]
            ax.plot(range(len(ys)), ys, color=SER_D[i], lw=1.6); ends.append((ys[-1], i))
        ends.sort()
        for k, (v, i) in enumerate(ends):
            ax.text(len(q) - 1, v + (k - (len(ends) - 1) / 2) * (max(e[0] for e in ends) * 0.04), f" ₹{v:,.0f}", color=SER_D[i], fontsize=6.6, va="center", fontweight="bold")
        ax.text(0, max(e[0] for e in ends) * 1.05, f"₹10,000 in each from {_d(win['from'])}", color="#8FB3BC", fontsize=6.3)
        ax.set_xlim(0, len(q) + 7); ax.set_ylim(min(min(p.get(fd['code']) for fd in FS) for p in q) * 0.8, max(e[0] for e in ends) * 1.15); ax.axis("off")
        st.append(cover_bottom(dark_png(f_, 92 * mm), ["Scorecard", "Growth & returns", "Who came first, how often", "Risk, cost & overlap", "Sources · Disclaimer"]))
    st += [NextPageTemplate("page"), PageBreak()]

    # 01 scorecard
    st += head("01", "Scorecard", f"Every test on the same {win['years']} years. Green = best, red = worst of the {len(FS)}.")
    data = [[Paragraph(x, S["cellb"]) for x in ["Test"] + names]]
    style = [("LINEBELOW", (0, 0), (-1, 0), 0.8, TEAL), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("LINEBELOW", (0, 1), (-1, -1), 0.6, colors.white)]
    for r, (name, vals, high, fm) in enumerate(tests, 1):
        order = sorted(range(len(vals)), key=lambda k: -vals[k] if high else vals[k])
        rk = {k: i for i, k in enumerate(order)}
        data.append([Paragraph(name, S["cell"])] + [Paragraph(f"<b>{fm(v)}</b>" if rk[k] == 0 else fm(v), S["cell"]) for k, v in enumerate(vals)])
        for k in range(len(vals)):
            colr = "#D5F0E2" if rk[k] == 0 else "#FBE0E0" if rk[k] == len(vals) - 1 else "#FFF3D6"
            style.append(("BACKGROUND", (k + 1, r), (k + 1, r), colors.HexColor(colr)))
    data.append([Paragraph("<b>Tests won</b>", S["cell"])] + [Paragraph(f"<b>{w} of {len(tests)}</b>", S["cellb"]) for w in wins])
    style.append(("LINEABOVE", (0, len(data) - 1), (-1, len(data) - 1), 0.8, TEAL))
    t = Table(data, colWidths=[52 * mm] + [(CW - 52 * mm) / len(FS)] * len(FS)); t.setStyle(TableStyle(style))
    st.append(t)
    old = [names[i] for i, f in enumerate(FS) if f.get("first_nav", "") < win["from"]]
    st.append(Spacer(1, 4))
    st.append(read(f"Every number uses the same {win['years']} years, {_d(win['from'])} to {asof}: the stretch all {len(FS)} funds have NAVs for." +
                   (f" Older history of {', '.join(old)} is left out so the race is fair." if old else "") + " Weigh the tests that matter to you; the count alone does not pick a winner.", "Fair start"))
    if len({f.get("direct_growth") for f in FS}) > 1:
        st.append(callout("Plans differ", "You are comparing a Direct plan with a Regular one; the Regular plan's extra cost is part of the gap.", WARN))
    st.append(Spacer(1, 7 * mm))

    # 02 growth
    st += head("02", "Growth & returns")
    if g:
        f_, ax = fig(h_mm=70)
        xs = [date.fromisoformat(p["date"]) for p in g]
        ends = sorted(((g[-1].get(fd["code"]), i) for i, fd in enumerate(FS)))
        for i, fd in enumerate(FS):
            ax.plot(xs, [p.get(fd["code"]) for p in g], color=SER[i], lw=1.9, label=names[i])
        for k, (v, i) in enumerate(ends):
            ax.annotate(f"₹{v:,.0f}", (xs[-1], v), xytext=(4, (k - (len(ends) - 1) / 2) * 8), textcoords="offset points", fontsize=7.2, color=SER[i], fontweight="bold", va="center")
        ax.yaxis.set_major_formatter(lambda v, _: f"₹{v/1000:.0f}k"); ax.set_xlim(xs[0], xs[-1] + timedelta(days=max(150, (xs[-1] - xs[0]).days // 8)))
        style_ax(ax); ax.legend(frameon=False, fontsize=7.2, loc="upper left")
        st.append(to_img(f_))
    ks = [("1Y", "1 year"), ("3Y", "3 years, a year"), ("5Y", "5 years, a year"), ("whole", f"Whole {win['years']} yrs, a year")]
    ks = [(k, l) for k, l in ks if all((f.get("whole") if k == "whole" else f["periods"].get(k)) is not None for f in FS)]
    if ks:
        f_, ax = fig(h_mm=56)
        x = np.arange(len(ks)); w = 0.8 / len(FS)
        for i, fd in enumerate(FS):
            vals = [fd["whole"] if k == "whole" else fd["periods"][k] for k, _ in ks]
            bars = ax.bar(x + (i - (len(FS) - 1) / 2) * w, vals, w * 0.92, color=SER[i], label=names[i])
            for b_, v in zip(bars, vals):
                ax.text(b_.get_x() + b_.get_width() / 2, v, f"{v:.1f}%", ha="center", va="bottom" if v >= 0 else "top", fontsize=6)
        ax.set_xticks(x, [l for _, l in ks]); ax.axhline(0, color="#9AA7B1", lw=0.7); ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
        style_ax(ax); ax.legend(frameon=False, fontsize=6.8, ncol=len(FS), loc="upper left")
        st += [Spacer(1, 4), to_img(f_), read("Returns are after each fund's own costs (NAV is net of the expense ratio).")]
    st.append(Spacer(1, 7 * mm))

    # 03 head to head
    if h.get("best_pct"):
        st += head("03", "Who came first, how often", f"Every 3-year holding period inside the window — {h.get('windows')} of them — with the funds ranked by return.")
        f_, ax = fig(h_mm=26)
        left = 0
        for i, fd in enumerate(FS):
            v = h["best_pct"].get(fd["code"]) or 0
            ax.barh([0], [v], left=left, color=SER[i], height=0.7)
            if v > 8:
                ax.text(left + v / 2, 0, f"{names[i].split(' ')[0]} {v:.0f}%", ha="center", va="center", color="white", fontsize=7.3, fontweight="bold")
            left += v
        ax.set_xlim(0, max(left, 1)); ax.axis("off")
        st.append(to_img(f_))
        st.append(table(["Fund", "Came first", "Typical 3-yr return (median, a yr)", "Worst 3-yr return (a yr)"],
                        [[names[i], f"{h['best_pct'].get(fd['code'], 0):.1f}%", pct((h.get('median') or {}).get(fd['code'])), pct((h.get('worst') or {}).get(fd['code']))] for i, fd in enumerate(FS)],
                        [55 * mm, 30 * mm, 50 * mm, CW - 135 * mm]))
        st.append(read("A fund that comes first in many different windows did well whatever the start date. The worst 3-year return is what the unluckiest investor in each fund got."))
        st.append(Spacer(1, 6))

    # 04 risk cost overlap
    st += head("04", "Risk, cost & overlap")
    rows = [["Worst fall started"] + [_d((f.get("worst_fall") or {}).get("peak")) for f in FS], ["Bottom"] + [_d((f.get("worst_fall") or {}).get("bottom")) for f in FS],
            ["Back to the high"] + [_d((f.get("worst_fall") or {}).get("recovered")) if (f.get("worst_fall") or {}).get("recovered") else "not yet" for f in FS],
            ["Recovery took"] + [f"{(f.get('worst_fall') or {}).get('days_to_recover')} days" if (f.get("worst_fall") or {}).get("days_to_recover") else "—" for f in FS],
            ["Best month"] + [pct((f.get("risk") or {}).get("best_month")) for f in FS],
            ["Yearly cost on ₹1 lakh"] + [f"₹{f['ter'] * 1000:,.0f}" if f.get("ter") is not None else "—" for f in FS]]
    st.append(table(["Detail"] + names, rows, [48 * mm] + [(CW - 48 * mm) / len(FS)] * len(FS)))
    st.append(Spacer(1, 5))
    nm = {f["code"]: names[i] for i, f in enumerate(FS)}
    ov = c.get("overlap") or []
    if ov:
        st.append(table(["Pair", "Stocks in common", "Weight overlap"], [[f"{nm.get(o['a'])} + {nm.get(o['b'])}", str(o.get("common")), f"{o.get('pct')}%"] for o in ov], [100 * mm, 35 * mm, CW - 135 * mm]))
        st.append(read("Weight overlap adds up, for each shared stock, the smaller of the two weights. Under 20% means the funds own mostly different companies; over 50% means owning both adds little."))
    if c.get("holdings_pending"):
        st.append(Paragraph(f"Portfolio not read yet for {', '.join(nm.get(x, x) for x in c['holdings_pending'])}, so overlap with it is not shown.", S["small"]))
    st += [Spacer(1, 8 * mm), CondPageBreak(110 * mm)]
    st += links_page([["NAV history of every scheme (AMFI)", "https://www.amfiindia.com/net-asset-value/nav-history"],
                      ["Expense ratio (TER) of every scheme (AMFI)", "https://www.amfiindia.com/ter-of-mf-schemes"],
                      ["SEBI categories of mutual fund schemes (AMFI explainer)", "https://amfiindia.com/investor-corner/knowledge-center/SEBI-categorization-of-mutual-fund-schemes.html"],
                      ["AMFI investor centre: NAVs, factsheets, CAS, complaints", "https://www.amfiindia.com/investor-corner/online-center/NAV-info.html"],
                      ["SEBI investor education", "https://investor.sebi.gov.in/"]],
                     "NAVs are as published by AMFI each evening; expense ratios from AMFI's TER file.")
    st += [Spacer(1, 8 * mm), CondPageBreak(110 * mm)]
    st += disclaimer_page(MF_RISK)
    doc.build(st)
    return buf.getvalue()
