"""Layout helpers for the executive deck (python-pptx).  Slide content lives in build_deck.py.

Design system: 16:9 (13.333 x 7.5 in), Calibri, white content slides with a navy title/closing slide.
Data colours follow the chart palette used in every matplotlib/Power BI visual (blue = primary series,
orange = late / at-risk), so slides and dashboards read as one system.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

NAVY = RGBColor(0x14, 0x21, 0x3D)
BLUE = RGBColor(0x25, 0x7D, 0xE0)
ORANGE = RGBColor(0xF4, 0x72, 0x30)
GREEN = RGBColor(0x00, 0x8A, 0x17)
INK = RGBColor(0x19, 0x19, 0x19)
MUTED = RGBColor(0x5E, 0x5E, 0x5E)
CARD = RGBColor(0xF2, 0xF5, 0xF9)
LINE = RGBColor(0xD9, 0xDE, 0xE5)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
ICE = RGBColor(0xCA, 0xDC, 0xFC)
FONT = "Calibri"
W, H = Inches(13.333), Inches(7.5)
MARGIN = Inches(0.6)


def new_deck() -> Presentation:
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    return prs


def blank(prs, dark: bool = False):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    if dark:
        bg = s.background.fill
        bg.solid()
        bg.fore_color.rgb = NAVY
    return s


def text(slide, x, y, w, h, runs, size=16, color=INK, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
         name=None, spacing_after=6, line_spacing=None):
    """runs: str | list[str | (str, dict)] - each list item is a paragraph; dict may set size/color/bold/italic."""
    tb = slide.shapes.add_textbox(x, y, w, h)
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    paras = runs if isinstance(runs, list) else [runs]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(spacing_after)
        if line_spacing:
            p.line_spacing = line_spacing
        segs = para if isinstance(para, list) else [para]
        for seg in segs:
            t, o = (seg, {}) if isinstance(seg, str) else seg
            r = p.add_run()
            r.text = t
            f = r.font
            f.name = FONT
            f.size = Pt(o.get("size", size))
            f.bold = o.get("bold", bold)
            f.italic = o.get("italic", False)
            f.color.rgb = o.get("color", color)
    return tb


def bullets(slide, x, y, w, h, items, size=16, color=INK, gap=8):
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, it in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(gap)
        segs = it if isinstance(it, list) else [it]
        r0 = p.add_run()
        r0.text = "▪  "
        r0.font.size, r0.font.color.rgb, r0.font.name = Pt(size), BLUE, FONT
        for seg in segs:
            t, o = (seg, {}) if isinstance(seg, str) else seg
            r = p.add_run()
            r.text = t
            r.font.name, r.font.size = FONT, Pt(o.get("size", size))
            r.font.bold, r.font.color.rgb = o.get("bold", False), o.get("color", color)
    return tb


def title(slide, t, sub=None, dark=False):
    size = 30 if len(t) <= 64 else 27 if len(t) <= 74 else 24      # keep every title on one line
    text(slide, MARGIN, Inches(0.42), W - 2 * MARGIN, Inches(0.7), t, size=size, bold=True,
         color=WHITE if dark else NAVY, name="Title")
    if sub:
        text(slide, MARGIN, Inches(1.08), W - 2 * MARGIN, Inches(0.45), sub, size=16,
             color=ICE if dark else MUTED, name="Subtitle")


def footer(slide, n, source=None, dark=False):
    c = ICE if dark else MUTED
    text(slide, MARGIN, H - Inches(0.42), Inches(9.5), Inches(0.3), source or "", size=10, color=c, name="Source")
    text(slide, W - MARGIN - Inches(2.5), H - Inches(0.42), Inches(2.5), Inches(0.3), f"Olist analytics  |  {n}",
         size=10, color=c, align=PP_ALIGN.RIGHT, name="Footer")


def card(slide, x, y, w, h, fill=CARD, line=None, radius=0.06, name=None):
    shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)
    shp.adjustments[0] = radius
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    if line:
        shp.line.color.rgb = line
        shp.line.width = Pt(1)
    else:
        shp.line.fill.background()
    shp.shadow.inherit = False
    if name:
        shp.name = name
    return shp


def stat(slide, x, y, w, h, value, label, value_color=NAVY, fill=CARD, size=36, label_size=13, note=None):
    card(slide, x, y, w, h, fill=fill)
    pad = Inches(0.22)
    text(slide, x + pad, y + Inches(0.18), w - 2 * pad, Inches(0.75), value, size=size, bold=True, color=value_color)
    text(slide, x + pad, y + Inches(0.18) + Pt(size * 1.25), w - 2 * pad, h - Inches(0.9), label, size=label_size,
         color=MUTED if fill == CARD else ICE)
    if note:
        text(slide, x + pad, y + h - Inches(0.42), w - 2 * pad, Inches(0.3), note, size=10, color=MUTED)


def picture(slide, path: Path, x, y, max_w, max_h, name=None, center=True):
    """Insert an image scaled to fit (max_w, max_h) without distortion."""
    with Image.open(path) as im:
        iw, ih = im.size
    scale = min(max_w / iw, max_h / ih)
    w, h = int(iw * scale), int(ih * scale)
    if center:
        x, y = x + (max_w - w) // 2, y + (max_h - h) // 2
    pic = slide.shapes.add_picture(str(path), x, y, Emu(w), Emu(h))
    if name:
        pic.name = name
    return pic


def bar_chart(slide, x, y, w, h, categories, series: dict, colors=None, number_format='0.0', horizontal=False,
              legend=False, font_size=12, gap=60, title_text=None, max_value=None, label=True, hide_value_axis=False):
    cd = CategoryChartData()
    cd.categories = categories
    for name, vals in series.items():
        cd.add_series(name, vals)
    kind = XL_CHART_TYPE.BAR_CLUSTERED if horizontal else XL_CHART_TYPE.COLUMN_CLUSTERED
    gf = slide.shapes.add_chart(kind, x, y, w, h, cd)
    ch = gf.chart
    ch.font.size, ch.font.name = Pt(font_size), FONT
    ch.font.color.rgb = MUTED
    ch.has_legend = legend
    if legend:
        ch.legend.position = XL_LEGEND_POSITION.TOP
        ch.legend.include_in_layout = False
    if title_text:
        ch.has_title = True
        ch.chart_title.text_frame.text = title_text
        tp = ch.chart_title.text_frame.paragraphs[0]
        tp.runs[0].font.size, tp.runs[0].font.bold, tp.runs[0].font.color.rgb = Pt(13), True, INK
    else:
        ch.has_title = False
    va = ch.value_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = LINE
    va.format.line.fill.background()
    va.tick_labels.font.size = Pt(font_size - 1)
    va.tick_labels.number_format = number_format
    va.tick_labels.number_format_is_linked = False
    if max_value is not None:
        va.maximum_scale = max_value
    va.minimum_scale = 0
    if hide_value_axis:
        va.visible = False
        va.has_major_gridlines = False
    ca = ch.category_axis
    ca.format.line.color.rgb = LINE
    ca.tick_labels.font.size = Pt(font_size)
    ca.tick_labels.font.color.rgb = INK
    if horizontal:
        ca.reverse_order = True
    plot = ch.plots[0]
    plot.gap_width = gap
    plot.overlap = -10 if len(series) > 1 else 0
    cols = colors or [BLUE, ORANGE, GREEN, NAVY]
    for i, s in enumerate(plot.series):
        s.format.fill.solid()
        s.format.fill.fore_color.rgb = cols[i % len(cols)]
        s.invert_if_negative = False
    if label:
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format, dl.number_format_is_linked = number_format, False
        dl.font.size, dl.font.color.rgb = Pt(font_size - 1), INK
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
    return ch


def color_points(chart, colors: list):
    """Per-category colours for a single-series bar chart (e.g. highlight one bar)."""
    s = chart.plots[0].series[0]
    for i, c in enumerate(colors):
        pt = s.points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = c


def table(slide, x, y, w, rows: list[list[str]], col_w: list[float] | None = None, font=12, header_fill=NAVY,
          row_h=0.36, bold_first_col=False, highlight_rows=(), left_cols=(0,)):
    n_r, n_c = len(rows), len(rows[0])
    gt = slide.shapes.add_table(n_r, n_c, x, y, w, Inches(row_h * n_r))
    tbl = gt.table
    if col_w:
        for i, cw in enumerate(col_w):
            tbl.columns[i].width = Inches(cw)
    for r in range(n_r):
        tbl.rows[r].height = Inches(row_h)
        for c in range(n_c):
            cell = tbl.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.08)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if c in left_cols else PP_ALIGN.RIGHT
            run = p.add_run()
            run.text = str(rows[r][c])
            run.font.name, run.font.size = FONT, Pt(font)
            cell.fill.solid()
            if r == 0:
                run.font.bold, run.font.color.rgb = True, WHITE
                cell.fill.fore_color.rgb = header_fill
            else:
                run.font.color.rgb = INK
                run.font.bold = (bold_first_col and c == 0) or r in highlight_rows
                cell.fill.fore_color.rgb = ICE if r in highlight_rows else (WHITE if r % 2 else CARD)
    return tbl


def notes(slide, t: str):
    slide.notes_slide.notes_text_frame.text = t.strip()


def line_chart(slide, x, y, w, h, categories, series: dict, colors=None, number_format='0%', font_size=11,
               label_points=(), max_value=None, title_text=None, tick_skip=None):
    """Line chart; only the points in label_points (indices) get a data label (selective labelling)."""
    from pptx.oxml.ns import qn
    cd = CategoryChartData()
    cd.categories = categories
    for name, vals in series.items():
        cd.add_series(name, vals)
    gf = slide.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, x, y, w, h, cd)
    ch = gf.chart
    ch.font.size, ch.font.name = Pt(font_size), FONT
    ch.font.color.rgb = MUTED
    ch.has_legend = len(series) > 1
    if title_text:
        ch.has_title = True
        ch.chart_title.text_frame.text = title_text
        r = ch.chart_title.text_frame.paragraphs[0].runs[0]
        r.font.size, r.font.bold, r.font.color.rgb = Pt(13), True, INK
    else:
        ch.has_title = False
    va = ch.value_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = LINE
    va.format.line.fill.background()
    va.tick_labels.number_format, va.tick_labels.number_format_is_linked = number_format, False
    va.minimum_scale = 0
    if max_value is not None:
        va.maximum_scale = max_value
    ca = ch.category_axis
    ca.format.line.color.rgb = LINE
    ca.tick_labels.font.color.rgb = INK
    if tick_skip:
        cat = ca._element
        skip = cat.makeelement(qn("c:tickLblSkip"), {"val": str(tick_skip)})
        anchor = cat.find(qn("c:noMultiLvlLbl"))
        if anchor is not None:
            anchor.addprevious(skip)
        else:
            cat.append(skip)
    cols = colors or [BLUE, ORANGE]
    for i, s in enumerate(ch.plots[0].series):
        s.smooth = False
        s.format.line.color.rgb = cols[i % len(cols)]
        s.format.line.width = Pt(2.25)
        s.marker.size = 7
        s.marker.format.fill.solid()
        s.marker.format.fill.fore_color.rgb = cols[i % len(cols)]
        s.marker.format.line.color.rgb = WHITE
        for j in label_points:
            dl = s.points[j].data_label
            dl.has_text_frame = True
            v = series[list(series)[i]][j]
            dl.text_frame.text = format(v, ".1%") if "%" in number_format else f"{v:,.0f}"
            run = dl.text_frame.paragraphs[0].runs[0]
            run.font.size, run.font.bold, run.font.color.rgb = Pt(font_size), True, INK
            dl.position = XL_LABEL_POSITION.ABOVE
    return ch
