"""Shared look for EquityLens PDF reports: fonts, colours, page frame, chart style, building blocks."""
import io
from datetime import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Frame, Image, KeepTogether, PageBreak, PageTemplate, Paragraph,
                                Spacer, Table, TableStyle)

import os
D = os.path.join(matplotlib.get_data_path(), "fonts", "ttf") + os.sep   # DejaVu ships inside matplotlib: same fonts on every machine
pdfmetrics.registerFont(TTFont("Body", D + "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("Bold", D + "DejaVuSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Cond", D + "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("CondBold", D + "DejaVuSans-Bold.ttf"))
from reportlab.pdfbase.pdfmetrics import registerFontFamily
registerFontFamily("Body", normal="Body", bold="Bold", italic="Body", boldItalic="Bold")

# palette
INK = colors.HexColor("#0E1B24")
MUTED = colors.HexColor("#5B6B78")
LINE = colors.HexColor("#DCE3E8")
SOFT = colors.HexColor("#F3F7F8")
TEAL = colors.HexColor("#0F9D8A")
TEAL_D = colors.HexColor("#0B4F4A")
GOOD = colors.HexColor("#1E9E5A")
BAD = colors.HexColor("#D64545")
WARN = colors.HexColor("#D99A1E")
HEX = {"teal": "#0F9D8A", "ink": "#0E1B24", "muted": "#8796A2", "good": "#1E9E5A", "bad": "#D64545", "warn": "#D99A1E",
       "blue": "#3B6FD8", "amber": "#E09B2D", "line": "#DCE3E8", "grey": "#B7C2CA"}
SERIES = ["#0F9D8A", "#3B6FD8", "#E09B2D", "#D64545"]

W, H = A4
M = 16 * mm
CW = W - 2 * M  # content width

S = {
    "h1": ParagraphStyle("h1", fontName="Bold", fontSize=17, leading=21, textColor=INK, spaceAfter=2),
    "h2": ParagraphStyle("h2", fontName="Bold", fontSize=12.5, leading=16, textColor=TEAL_D, spaceBefore=4, spaceAfter=4, keepWithNext=1),
    "h3": ParagraphStyle("h3", fontName="Bold", fontSize=10, leading=13, textColor=INK, spaceAfter=2, keepWithNext=1),
    "body": ParagraphStyle("body", fontName="Body", fontSize=9, leading=13, textColor=INK, alignment=TA_LEFT),
    "small": ParagraphStyle("small", fontName="Body", fontSize=7.6, leading=10.5, textColor=MUTED),
    "cell": ParagraphStyle("cell", fontName="Cond", fontSize=7.5, leading=9.6, textColor=INK),
    "cellb": ParagraphStyle("cellb", fontName="CondBold", fontSize=7.5, leading=9.6, textColor=INK),
    "kpi_l": ParagraphStyle("kpi_l", fontName="Body", fontSize=7, leading=9, textColor=MUTED),
    "kpi_v": ParagraphStyle("kpi_v", fontName="Bold", fontSize=13.5, leading=16, textColor=INK),
    "kpi_s": ParagraphStyle("kpi_s", fontName="Body", fontSize=7, leading=9, textColor=MUTED),
    "white": ParagraphStyle("white", fontName="Body", fontSize=9, leading=13, textColor=colors.white),
}


def pct(v, d=1, sign=True):
    if v is None:
        return "—"
    return f"{v:+.{d}f}%" if sign else f"{v:.{d}f}%"


def inr(v, d=0):
    if v is None:
        return "—"
    s = f"{abs(v):,.{d}f}"
    # Indian grouping
    if d == 0:
        n = str(int(round(abs(v))))
        if len(n) > 3:
            head, tail = n[:-3], n[-3:]
            parts = []
            while len(head) > 2:
                parts.insert(0, head[-2:]); head = head[:-2]
            if head:
                parts.insert(0, head)
            s = ",".join(parts) + "," + tail
        else:
            s = n
    return ("−" if v < 0 else "") + "₹" + s


def tone(v, good_high=True):
    if v is None:
        return INK
    return GOOD if (v >= 0) == good_high else BAD


# ------------------------------------------------------------------ charts
def style_ax(ax, grid_y=True):
    ax.spines[["top", "right"]].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(HEX["line"])
    ax.tick_params(colors="#5B6B78", labelsize=7.5, length=0)
    if grid_y:
        ax.yaxis.grid(True, color="#E8EDF0", lw=0.8)
        ax.set_axisbelow(True)


def fig(w_mm=CW / mm, h_mm=62):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8})
    f, ax = plt.subplots(figsize=(w_mm / 25.4, h_mm / 25.4), dpi=220)
    return f, ax


def to_img(f, w=CW):
    buf = io.BytesIO()
    try:
        f.tight_layout(pad=0.4)
    except Exception:  # noqa: BLE001
        pass
    f.savefig(buf, format="png", dpi=220, facecolor="white", bbox_inches="tight", pad_inches=0.04)   # no empty band above a chart
    plt.close(f)
    buf.seek(0)
    img = Image(buf)
    r = img.imageHeight / img.imageWidth
    img.drawWidth, img.drawHeight = w, w * r
    return img


# ------------------------------------------------------------------ blocks
def P(t, st="body"):
    return Paragraph(t, S[st])


def kpis(items, cols=4):
    """items: (label, value, sub, colour) -> boxed tiles in a row."""
    cells = []
    for lab, val, sub, col in items:
        vs = ParagraphStyle("v", parent=S["kpi_v"], textColor=col or INK)
        cells.append([Paragraph(lab.upper(), S["kpi_l"]), Paragraph(val, vs), Paragraph(sub or "", S["kpi_s"])])
    rows = [cells[i:i + cols] for i in range(0, len(cells), cols)]
    out = []
    cw = CW / cols
    for r in rows:
        r = r + [[""]] * (cols - len(r))
        inner = [Table([[c[0]], [c[1]], [c[2]]] if c != [""] else [[""]], colWidths=[cw - 12]) for c in r]
        for it in inner:
            it.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.5)]))
        t = Table([inner], colWidths=[cw] * cols)
        t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0, colors.white),
                               ("BACKGROUND", (0, 0), (-1, -1), SOFT),
                               ("LINEAFTER", (0, 0), (-2, -1), 2.5, colors.white),
                               ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        out += [t, Spacer(1, 3)]
    return out


def read(text, title="How to read it", w=None):
    t = Table([[Paragraph(f"<b>{title}:</b> {text}", S["small"])]], colWidths=[w or CW])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#EEF6F5")), ("LINEBEFORE", (0, 0), (0, -1), 2.5, TEAL),
                           ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                           ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return t


def callout(title, text, col=TEAL, w=None):
    t = Table([[Paragraph(f"<b>{title}</b>", ParagraphStyle("ct", parent=S["h3"], textColor=col))], [Paragraph(text, S["body"])]], colWidths=[w or CW])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, col), ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                           ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("BACKGROUND", (0, 0), (-1, -1), colors.white)]))
    return t


def table(head, rows, widths, align_right_from=1, zebra=True, colour=None):
    """colour: optional list of (col,row)->Color for text."""
    data = [[Paragraph(h, S["cellb"]) for h in head]]
    for r in rows:
        data.append([c if not isinstance(c, str) else Paragraph(c, S["cell"]) for c in r])
    t = Table(data, colWidths=widths, repeatRows=1)
    st = [("LINEBELOW", (0, 0), (-1, 0), 0.8, TEAL), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
          ("TOPPADDING", (0, 0), (-1, -1), 3.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2), ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
          ("LINEBELOW", (0, 1), (-1, -1), 0.3, LINE)]
    if zebra:
        for i in range(1, len(data)):
            if i % 2 == 0:
                st.append(("BACKGROUND", (0, i), (-1, i), SOFT))
    t.setStyle(TableStyle(st))
    return t


def section(title, sub=None):
    out = [Paragraph(title, S["h2"])]
    if sub:
        out.append(Paragraph(sub, S["small"]))
        out.append(Spacer(1, 3))
    return out


class Doc:
    def __init__(self, path, kind, title, asof, sources, rid="EL-0000"):
        self.kind, self.title, self.asof, self.sources, self.rid = kind, title, asof, sources, rid
        self.doc = BaseDocTemplate(path, pagesize=A4, leftMargin=M, rightMargin=M, topMargin=22 * mm, bottomMargin=18 * mm,
                                   title=f"{title} — EquityLens {kind}", author="EquityLens")
        fr = Frame(M, 18 * mm, CW, H - 40 * mm, id="f", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        cover = Frame(M + 4 * mm, 24 * mm, CW - 4 * mm, H - 24 * mm - 30 * mm, id="c", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        self.doc.addPageTemplates([PageTemplate("cover", [cover], onPage=lambda c, d: FullCover(kind, asof, rid)(c, d)), PageTemplate("page", [fr], onPage=self._frame)])

    def _footer(self, c, n):
        c.setFont("Body", 6.8); c.setFillColor(MUTED)
        c.drawString(M, 10 * mm, f"EquityLens · {self.rid} · data {self.asof} · Research and education only, not investment advice · Disclaimer: last page")
        c.setFont("Bold", 7); c.setFillColor(TEAL); c.drawRightString(W - M, 10 * mm, f"{n}")
        c.setStrokeColor(LINE); c.setLineWidth(0.5); c.line(M, 13.5 * mm, W - M, 13.5 * mm)

    def _cover_bg(self, c, d):
        c.saveState()
        c.setFillColor(TEAL_D); c.rect(0, H - 68 * mm, W, 68 * mm, stroke=0, fill=1)
        c.setFillColor(TEAL); c.rect(0, H - 68 * mm, W, 2.2 * mm, stroke=0, fill=1)
        # logo mark
        c.setFillColor(colors.white); c.circle(M + 4.5 * mm, H - 16 * mm, 4.5 * mm, stroke=0, fill=1)
        c.setStrokeColor(TEAL_D); c.setLineWidth(1.6); c.circle(M + 4.2 * mm, H - 15.7 * mm, 2.1 * mm, stroke=1, fill=0)
        c.line(M + 5.6 * mm, H - 17.2 * mm, M + 7 * mm, H - 18.6 * mm)
        c.setFillColor(colors.white); c.setFont("Bold", 13); c.drawString(M + 12 * mm, H - 17.6 * mm, "EquityLens")
        c.setFont("Body", 7.5); c.setFillColor(colors.HexColor("#A9D9D2")); c.drawString(M + 12 * mm, H - 21.4 * mm, "FUNDAMENTAL RESEARCH")
        c.setFont("Body", 8); c.drawRightString(W - M, H - 17.6 * mm, f"{self.kind.upper()} · {self.asof}")
        self._footer(c, d.page)
        c.restoreState()

    def _frame(self, c, d):
        c.saveState()
        c.setFillColor(NAVY); c.rect(0, H - 13 * mm, W, 13 * mm, stroke=0, fill=1)
        c.setFillColor(TEAL); c.rect(0, H - 13.8 * mm, W, 0.8 * mm, stroke=0, fill=1)
        c.setFillColor(colors.white); c.setFont("Bold", 9); c.drawString(M, H - 8.3 * mm, "EquityLens")
        c.setFont("Body", 8); c.drawString(M + 20 * mm, H - 8.3 * mm, f"·  {self.title}")
        c.drawRightString(W - M, H - 8.3 * mm, self.kind)
        self._footer(c, d.page)
        c.restoreState()

    def build(self, story):
        self.doc.build(story)


def cover_title(name, sub, chips):
    """Big white title on the dark cover band."""
    t = [Spacer(1, 18 * mm),
         Paragraph(name, ParagraphStyle("ct", fontName="Bold", fontSize=24, leading=28, textColor=colors.white)),
         Spacer(1, 3),
         Paragraph(sub, ParagraphStyle("cs", fontName="Body", fontSize=10, leading=14, textColor=colors.HexColor("#CFEDE8"))),
         Spacer(1, 7)]
    chip_cells = [Paragraph(x, ParagraphStyle("chip", fontName="Body", fontSize=7.5, leading=9, textColor=colors.white)) for x in chips]
    ct = Table([chip_cells], hAlign="LEFT")
    ct.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#13706A")), ("LINEAFTER", (0, 0), (-2, -1), 3, TEAL_D),
                            ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    t.append(ct)
    return t


def contents(items):
    rows = [[Paragraph(f"<b>{i + 1:02d}</b>", ParagraphStyle("n", parent=S["body"], textColor=TEAL)), Paragraph(f"<b>{a}</b>", S["body"]), Paragraph(b, S["small"])] for i, (a, b) in enumerate(items)]
    t = Table(rows, colWidths=[10 * mm, 52 * mm, CW - 62 * mm])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.3, LINE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return t


def sources_block(lines):
    return [Paragraph("Where every number comes from", S["h2"])] + [Paragraph("• " + x, S["small"]) for x in lines]




# ================================================================== advanced layer
from reportlab.platypus import Flowable, CondPageBreak
import math

NAVY = colors.HexColor("#0A1A24")
NAVY2 = colors.HexColor("#102A36")


class FullCover:
    """Draws a full-page dark cover: geometric light lines, brand, report type, footer line."""
    def __init__(self, kind, asof, report_id):
        self.kind, self.asof, self.rid = kind, asof, report_id

    def __call__(self, c, d):
        c.saveState()
        c.setFillColor(NAVY); c.rect(0, 0, W, H, stroke=0, fill=1)
        # soft diagonal bands
        c.setFillColor(NAVY2)
        p = c.beginPath(); p.moveTo(W * 0.42, H); p.lineTo(W, H); p.lineTo(W, H * 0.38); p.close(); c.drawPath(p, stroke=0, fill=1)
        c.setStrokeColor(colors.HexColor("#14404A")); c.setLineWidth(0.6)
        for i in range(14):
            y = H * 0.30 + i * 9 * mm
            c.line(W * 0.55 + i * 6 * mm, H, W, y)
        c.setFillColor(TEAL); c.rect(0, 0, 4 * mm, H, stroke=0, fill=1)
        # brand
        c.setFillColor(colors.white); c.circle(M + 4.5 * mm, H - 18 * mm, 4.5 * mm, stroke=0, fill=1)
        c.setStrokeColor(NAVY); c.setLineWidth(1.6); c.circle(M + 4.2 * mm, H - 17.7 * mm, 2.1 * mm, stroke=1, fill=0)
        c.line(M + 5.6 * mm, H - 19.2 * mm, M + 7 * mm, H - 20.6 * mm)
        c.setFillColor(colors.white); c.setFont("Bold", 13); c.drawString(M + 12 * mm, H - 19.6 * mm, "EquityLens")
        c.setFont("Body", 7.5); c.setFillColor(colors.HexColor("#7FC8BD")); c.drawString(M + 12 * mm, H - 23.4 * mm, "FUNDAMENTAL RESEARCH")
        c.setFont("Body", 8); c.setFillColor(colors.HexColor("#9FB6C0"))
        c.drawRightString(W - M, H - 19.6 * mm, self.kind.upper())
        c.drawRightString(W - M, H - 23.4 * mm, f"Data as of {self.asof}")
        # bottom strip
        c.setStrokeColor(colors.HexColor("#24515A")); c.setLineWidth(0.5); c.line(M, 20 * mm, W - M, 20 * mm)
        c.setFont("Body", 6.8); c.setFillColor(colors.HexColor("#8FA7B1"))
        c.drawString(M + 4 * mm, 15 * mm, f"Report {self.rid}  ·  Built by EquityLens from public data  ·  Research and education only, not investment advice  ·  Disclaimer at the end")
        c.restoreState()


class SectionHead(Flowable):
    def __init__(self, num, title, sub=""):
        super().__init__(); self.num, self.title, self.sub = num, title, sub
        self.height = 17 * mm if sub else 12 * mm

    def wrap(self, aw, ah):
        self.width = aw; return aw, self.height

    def draw(self):
        c = self.canv
        top = self.height
        c.setFillColor(TEAL); c.roundRect(0, top - 11 * mm, 11 * mm, 11 * mm, 2 * mm, stroke=0, fill=1)
        c.setFillColor(colors.white); c.setFont("Bold", 13); c.drawCentredString(5.5 * mm, top - 7.4 * mm, self.num)
        c.setFillColor(INK); c.setFont("Bold", 15); c.drawString(15 * mm, top - 6.4 * mm, self.title)
        c.setStrokeColor(TEAL); c.setLineWidth(1.2); c.line(15 * mm, top - 9.3 * mm, 15 * mm + 18 * mm, top - 9.3 * mm)
        if self.sub:
            c.setFillColor(MUTED); c.setFont("Body", 7.8)
            # wrap sub to width
            from reportlab.lib.utils import simpleSplit
            lines = simpleSplit(self.sub, "Body", 7.8, self.width - 15 * mm)
            for i, ln in enumerate(lines[:2]):
                c.drawString(15 * mm, top - 13.4 * mm - i * 3.4 * mm, ln)


def head(num, title, sub=""):
    return [CondPageBreak(75 * mm), SectionHead(num, title, sub), Spacer(1, 3 * mm)]


def two_col(main, side, side_w=58 * mm, gap=6 * mm):
    """Main content with a side column. When the side column is taller than the main one, its extra cards go in
    rows of their own, so the block can continue on the next page instead of jumping whole to it."""
    mw, sw = CW - side_w - gap, side_w + gap
    main_l = main if isinstance(main, list) else [main]
    side_l = side if isinstance(side, list) else [side]
    rows = [[main_l, []]]
    try:
        mh = sum(f.wrap(mw, 10000)[1] for f in main_l)
        used = 0
        for f in side_l:
            h = f.wrap(side_w, 10000)[1]
            if len(rows) == 1 and (used + h <= mh + 4 or not rows[0][1]):
                rows[0][1].append(f); used += h
            else:
                if len(rows) == 1 or not isinstance(f, Spacer):
                    rows.append(["", [f]] if not isinstance(f, Spacer) else ["", [f]])
    except Exception:  # noqa: BLE001
        rows = [[main_l, side_l]]
    t = Table(rows, colWidths=[mw, sw])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (0, -1), gap),
                           ("RIGHTPADDING", (1, 0), (1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return t


def insight(title, lines, col=TEAL, w=58 * mm):
    """Side card with icon bullets. lines: list of (icon, text)."""
    rows = [[Paragraph(f"<b>{title}</b>", ParagraphStyle("it", fontName="Bold", fontSize=8.6, leading=11, textColor=colors.white))]]
    for ic, tx in lines:
        rows.append([Paragraph(f"<font color='{col.hexval() if hasattr(col,'hexval') else col}'><b>{ic}</b></font>&nbsp; {tx}", ParagraphStyle("ib", fontName="Body", fontSize=7.6, leading=10.4, textColor=INK))])
    t = Table(rows, colWidths=[w])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), col), ("BACKGROUND", (0, 1), (-1, -1), SOFT),
                           ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("LINEBELOW", (0, 1), (-1, -2), 0.3, LINE)]))
    return t


def gauge(value, lo, hi, bands, label, sub="", w_mm=56, h_mm=34, fmt="{:.0f}"):
    """Semicircle gauge. bands: list of (upto, colour)."""
    f, ax = fig(w_mm=w_mm, h_mm=h_mm)
    import matplotlib.patches as mp
    start = lo
    for upto, colr in bands:
        a1 = 180 - (start - lo) / (hi - lo) * 180
        a2 = 180 - (upto - lo) / (hi - lo) * 180
        ax.add_patch(mp.Wedge((0, 0), 1, a2, a1, width=0.26, color=colr))
        start = upto
    ang = math.radians(180 - (min(max(value, lo), hi) - lo) / (hi - lo) * 180)
    ax.plot([0, 0.78 * math.cos(ang)], [0, 0.78 * math.sin(ang)], color=HEX["ink"], lw=2.4, solid_capstyle="round")
    ax.add_patch(mp.Circle((0, 0), 0.07, color=HEX["ink"]))
    ax.text(0, -0.26, fmt.format(value), ha="center", fontsize=13, fontweight="bold", color=HEX["ink"])
    ax.text(0, -0.5, label, ha="center", fontsize=7, color="#5B6B78")
    ax.text(-1, -0.12, fmt.format(lo), ha="center", fontsize=6, color="#8796A2"); ax.text(1, -0.12, fmt.format(hi), ha="center", fontsize=6, color="#8796A2")
    ax.set_xlim(-1.12, 1.12); ax.set_ylim(-0.6, 1.05); ax.set_aspect("equal"); ax.axis("off")
    return to_img(f, w=w_mm * mm)


def radar(labels, values, w_mm=70, h_mm=62, vmax=100, color="#0F9D8A", ref=None):
    import numpy as np
    plt.rcParams.update({"font.family": "DejaVu Sans"})
    f = plt.figure(figsize=(w_mm / 25.4, h_mm / 25.4), dpi=220)
    ax = f.add_subplot(111, polar=True)
    n = len(labels); ang = np.linspace(0, 2 * np.pi, n, endpoint=False).tolist(); ang += ang[:1]
    v = list(values) + values[:1]
    if ref is not None:
        r = list(ref) + ref[:1]; ax.plot(ang, r, color="#9AA7B1", lw=1, ls="--")
    ax.fill(ang, v, color=color, alpha=0.22); ax.plot(ang, v, color=color, lw=1.8)
    for a, val in zip(ang[:-1], values):
        ax.text(a, val + 9, str(val), ha="center", va="center", fontsize=6.8, fontweight="bold", color=color)
    ax.set_xticks(ang[:-1], labels, fontsize=6.8, color="#334450")
    ax.set_ylim(0, vmax + 12); ax.set_yticks([25, 50, 75, 100], ["", "", "", ""]); ax.spines["polar"].set_color("#DCE3E8")
    ax.grid(color="#E3E9ED", lw=0.7)
    return to_img(f, w=w_mm * mm)


def links_page(links, extra_note=""):
    out = [SectionHead("§", "Sources & references", "Click any link to open the original page or file. Every number in this report comes from these sources."), Spacer(1, 3 * mm)]
    rows = []
    from xml.sax.saxutils import escape
    for i, (t, u) in enumerate(links, 1):
        shown = u if len(u) < 95 else u[:92] + "…"
        rows.append([Paragraph(f"<b>{i:02d}</b>", ParagraphStyle("ln", parent=S["cell"], textColor=TEAL)),
                     Paragraph(f"<b>{escape(t)}</b><br/><a href=\"{escape(u, {'\"': '&quot;'})}\" color='#2563EB'><u>{escape(shown)}</u></a>", ParagraphStyle("lk", parent=S["cell"], leading=11))])
    t = Table(rows, colWidths=[10 * mm, CW - 10 * mm])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.3, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    out.append(t)
    if extra_note:
        out += [Spacer(1, 4), Paragraph(extra_note, S["small"])]
    return out


def disclaimer_page(kind_extra):
    paras = [
        ("Not investment advice", "This report is produced by EquityLens, a research tool, for information and education only. It is not an offer, solicitation or recommendation to buy, sell or hold any security, mutual fund unit or other financial product. Labels such as “Enter”, “Attractive” or “High quality” describe the output of fixed, published rules; they are not personal advice."),
        ("Not SEBI-registered", "EquityLens and the person who generated this report are not registered with the Securities and Exchange Board of India (SEBI) as an Investment Adviser or a Research Analyst. Before acting, consult a SEBI-registered Investment Adviser who can consider your goals, income, tax position and risk tolerance."),
        ("Data", "All figures come from the third-party sources listed in this report (exchanges, AMFI, fund houses, index providers and financial-data websites) as they stood on the date shown. EquityLens computes ratios, returns and scores from that data without changing it, but the sources may contain errors, delays or later revisions. No figure is estimated or filled in; where data was missing, the report says so."),
        ("Models and back-tests", "Valuations, scenarios, likely-range bands and rule track records are models built on past data and stated assumptions. They are not forecasts or promises. Back-tested results do not include every real-world cost and may not repeat."),
        ("Past performance", "Past performance does not guarantee future results. Prices of securities and mutual fund units can go down as well as up, and you may get back less than you invested."),
    ] + kind_extra + [
        ("No liability", "EquityLens accepts no liability for any loss arising from the use of this report. You are solely responsible for your investment decisions."),
        ("Complaints and help", "For complaints against a registered intermediary, use SEBI SCORES (scores.sebi.gov.in). For investor education, see investor.sebi.gov.in and amfiindia.com."),
    ]
    out = [SectionHead("!", "Important disclaimer", "Please read before using anything in this report."), Spacer(1, 3 * mm)]
    for t, x in paras:
        out.append(Paragraph(f"<b>{t}.</b> {x}", ParagraphStyle("dc", parent=S["body"], fontSize=8.4, leading=12.2, spaceAfter=5)))
    return out


MF_RISK = [("Mutual fund risk", "<b>Mutual fund investments are subject to market risks; read all scheme-related documents carefully.</b> The riskometer, expense ratio and portfolio shown are as published by the fund house on the dates given and can change.")]
EQ_RISK = [("Equity risk", "Investments in the securities market are subject to market risks. Read all related documents carefully before investing. Technical indicators describe past price behaviour only.")]


# ------------------------------------------------------------------ dark cover pieces and cards
import io as _io
import threading as _th
from reportlab.platypus import Image as _RImage

LOCK = _th.Lock()            # matplotlib's pyplot is not thread-safe: one report at a time
WH = colors.white
GREEN_L = colors.HexColor("#4ADE80")
RED_L = colors.HexColor("#F87171")
MUTE_D = colors.HexColor("#8FB3BC")
DARK_BG = "#0A1A24"


def dark_png(f, w):
    buf = _io.BytesIO(); f.tight_layout(pad=0.2); f.savefig(buf, format="png", dpi=200, facecolor=DARK_BG); plt.close(f); buf.seek(0)
    im = _RImage(buf); r = im.imageHeight / im.imageWidth; im.drawWidth = w; im.drawHeight = w * r
    return im


def dark_fig(w_mm, h_mm):
    f, ax = fig(w_mm=w_mm, h_mm=h_mm)
    f.patch.set_facecolor(DARK_BG); ax.set_facecolor(DARK_BG)
    return f, ax


def dark_tiles(items, cols=4):
    cells = []
    for lab, val, sub, col in items:
        cells.append([Paragraph(lab.upper(), ParagraphStyle("dl", fontName="Body", fontSize=6.6, leading=8.5, textColor=MUTE_D)),
                      Paragraph(val, ParagraphStyle("dv", fontName="Bold", fontSize=14, leading=17, textColor=col or WH)),
                      Paragraph(sub, ParagraphStyle("ds", fontName="Body", fontSize=6.6, leading=8.5, textColor=MUTE_D))])
    cw = (CW - 4 * mm) / cols
    inner = [Table([[c[0]], [c[1]], [c[2]]], colWidths=[cw - 10]) for c in cells]
    for it in inner:
        it.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.5)]))
    inner += [""] * (cols - len(inner))
    t = Table([inner], colWidths=[cw] * cols)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#123642")), ("LINEAFTER", (0, 0), (-2, -1), 3, NAVY),
                           ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


def gauge_dark(v, lo, hi, bands, big, label):
    import matplotlib.patches as mp
    f, ax = dark_fig(62, 40)
    start = lo
    for upto, c in bands:
        a1 = 180 - (start - lo) / (hi - lo) * 180; a2 = 180 - (upto - lo) / (hi - lo) * 180
        ax.add_patch(mp.Wedge((0, 0), 1, a2, a1, width=0.22, color=c, alpha=0.95)); start = upto
    ang = math.radians(180 - (min(max(v, lo), hi) - lo) / (hi - lo) * 180)
    ax.plot([0, 0.76 * math.cos(ang)], [0, 0.76 * math.sin(ang)], color="white", lw=2.4); ax.add_patch(mp.Circle((0, 0), 0.07, color="white"))
    ax.text(0, -0.32, big, ha="center", fontsize=19, fontweight="bold", color="white")
    ax.text(0, -0.56, label, ha="center", fontsize=6.1, color="#8FB3BC")
    ax.set_xlim(-1.1, 1.1); ax.set_ylim(-0.66, 1.05); ax.set_aspect("equal"); ax.axis("off")
    return dark_png(f, 62 * mm)


def cover_head(kicker, title, sub):
    return [Spacer(1, 4 * mm), Paragraph(kicker, ParagraphStyle("k", fontName="Bold", fontSize=8, leading=10, textColor=colors.HexColor("#2DD4BF"))), Spacer(1, 3),
            Paragraph(title, ParagraphStyle("ct", fontName="Bold", fontSize=24 if len(title) > 32 else 26, leading=29, textColor=WH)), Spacer(1, 2),
            Paragraph(sub, ParagraphStyle("cs", fontName="Body", fontSize=9.5, leading=13, textColor=colors.HexColor("#A9C6CD"))), Spacer(1, 7 * mm)]


def cover_hero(gauge_img, kicker, headline, text, foot, head_col=None):
    vt = Table([[gauge_img, [Paragraph(kicker, ParagraphStyle("vl", fontName="Bold", fontSize=7, leading=9, textColor=MUTE_D)),
                             Paragraph(headline, ParagraphStyle("vv", fontName="Bold", fontSize=17, leading=21, textColor=head_col or GREEN_L)), Spacer(1, 2),
                             Paragraph(text, ParagraphStyle("vs", fontName="Body", fontSize=8.6, leading=12, textColor=colors.HexColor("#D4E4E8"))), Spacer(1, 5),
                             Paragraph(foot, ParagraphStyle("ve", fontName="Body", fontSize=7.6, leading=10, textColor=MUTE_D))]]], colWidths=[66 * mm, CW - 70 * mm])
    vt.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    return vt


def cover_bottom(spark, toc):
    return Table([[spark, Paragraph("<font color='#8FB3BC' size=7>INSIDE THIS REPORT</font><br/>" + "<br/>".join(f"<font color='#2DD4BF'><b>{i:02d}</b></font>&nbsp;&nbsp;{t}" for i, t in enumerate(toc, 1)),
                                    ParagraphStyle("in", fontName="Body", fontSize=8, leading=12.6, textColor=WH))]], colWidths=[96 * mm, CW - 100 * mm],
                 style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)])


def card(title, flow, note=""):
    rows = [[Paragraph(title.upper(), ParagraphStyle("cd", fontName="Bold", fontSize=6.8, leading=9, textColor=MUTED))], [flow]]
    if note:
        rows.append([Paragraph(note, ParagraphStyle("cn", parent=S["small"], fontSize=6.8, leading=9))])
    t = Table(rows, colWidths=[(CW - 8 * mm) / 3])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, LINE), ("ALIGN", (0, 1), (0, 1), "CENTER"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return t


def grid3(cards):
    cards = list(cards) + [""] * (3 - len(cards))
    t = Table([cards], colWidths=[CW / 3] * 3)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    return t


MAIN_W = CW - 64 * mm         # main column width beside a 58 mm side card


def num(v, d=0):
    return "—" if v is None else f"{v:,.{d}f}"


def fmt_cr(v):
    if v is None:
        return "—"
    return f"₹{v/100000:.2f} lakh cr" if v >= 100000 else f"₹{v:,.0f} cr"
