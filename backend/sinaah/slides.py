"""A deck spec rendered twice: a ``.pptx`` (python-pptx) and a self-contained HTML
deck (no script, no outside request: inline styles and ``data:`` images only).

Plain theme from MIZAN's brand tokens (DESIGN.md): a near-white page, near-black
text, gold as the one accent, the chart colours in token order. Every word is
written as text (python-pptx escapes it; the page escapes it with ``html.escape``),
numbers go into charts exactly as given, and a passage comes from ``scripture.py``.
"""

from __future__ import annotations

import base64
import html
import io
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from .scripture import Passage
from .spec import Chart, Deck, Slide

# DESIGN.md tokens (OKLCH) as sRGB hex: page, text, muted text, gold, gold as text,
# quiet surface, lines, then the five chart colours.
PAGE, TEXT, MUTED = "FDFDFD", "121212", "636363"
GOLD, BRAND, QUIET, LINE = "D8A93B", "8A5F18", "F3F3F3", "E3E3E3"
CHART = ("D8A93B", "2C965D", "2B7EC9", "D95544", "8059BB")


@dataclass(frozen=True)
class Picture:
    """An image a slide shows: its bytes, media type and size in pixels."""

    data: bytes
    media_type: str
    width: int
    height: int
    alt: str


def rtl(text: str) -> bool:
    """True when the first strongly directional letter is right to left."""
    for char in text:
        kind = unicodedata.bidirectional(char)
        if kind in ("R", "AL"):
            return True
        if kind == "L":
            return False
    return False


# ── .pptx ─────────────────────────────────────────────────────────────────


def pptx(deck: Deck, passages: dict[int, Passage], pictures: dict[int, Picture]) -> bytes:
    from pptx import Presentation
    from pptx.util import Emu, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)  # 16:9
    prs.core_properties.title = deck.title
    prs.core_properties.subject = deck.subtitle
    prs.core_properties.author = "MIZAN"
    prs.core_properties.language = deck.lang

    cover = prs.slides.add_slide(prs.slide_layouts[0])
    _background(cover)
    _place(cover.shapes.title, 0.9, 2.2, 11.5, 1.5)
    _write(cover.shapes.title.text_frame, [deck.title], size=Pt(44), bold=True)
    subtitle = cover.placeholders[1]
    _place(subtitle, 0.9, 3.8, 11.5, 1.0)
    _write(subtitle.text_frame, [deck.subtitle] if deck.subtitle else [""], size=Pt(22), muted=True)
    _rule(cover, 0.9, 3.65, 11.5, right=rtl(deck.title))

    for number, slide in enumerate(deck.slides):
        page = prs.slides.add_slide(prs.slide_layouts[5])
        _background(page)
        _place(page.shapes.title, 0.6, 0.35, 12.1, 1.0)
        _write(page.shapes.title.text_frame, [slide.title], size=Pt(32), bold=True)
        _rule(page, 0.6, 1.35, 12.1, right=rtl(slide.title))
        visual = slide.chart is not None or number in passages or number in pictures
        if slide.bullets:
            width = 5.6 if visual else 12.1
            _bullets(page, slide.bullets, 0.6, 1.6, width, 5.3)
        left, width = (6.6, 6.1) if slide.bullets else (0.6, 12.1)
        if slide.chart is not None:
            _chart(page, slide.chart, left, 1.6, width, 5.3)
        elif number in passages:
            _passage(page, passages[number], left, 1.6, width, 5.3)
        elif number in pictures:
            _picture(page, pictures[number], left, 1.6, width, 5.3)
        if slide.notes:
            page.notes_slide.notes_text_frame.text = slide.notes
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _rgb(hex_colour: str):
    from pptx.dml.color import RGBColor

    return RGBColor.from_string(hex_colour)


def _inches(value: float):
    from pptx.util import Emu

    return Emu(round(value * 914400))


def _place(shape, left: float, top: float, width: float, height: float) -> None:
    shape.left, shape.top = _inches(left), _inches(top)
    shape.width, shape.height = _inches(width), _inches(height)


def _background(page) -> None:
    fill = page.background.fill
    fill.solid()
    fill.fore_color.rgb = _rgb(PAGE)


def _rule(page, left: float, top: float, width: float, *, right: bool = False) -> None:
    """The gold rule under a title, on the side the title starts: the one accent."""
    from pptx.enum.shapes import MSO_SHAPE

    start = left + width - 1.2 if right else left
    bar = page.shapes.add_shape(MSO_SHAPE.RECTANGLE, _inches(start), _inches(top),
                                _inches(1.2), _inches(0.06))  # fmt: skip
    bar.fill.solid()
    bar.fill.fore_color.rgb = _rgb(GOLD)
    bar.line.fill.background()


def _direction(paragraph, text: str) -> None:
    from pptx.enum.text import PP_ALIGN

    if rtl(text):
        paragraph.alignment = PP_ALIGN.RIGHT
        paragraph._p.get_or_add_pPr().set("rtl", "1")
    else:
        paragraph.alignment = PP_ALIGN.LEFT


def _write(frame, lines: Sequence[str], *, size, bold: bool = False, muted: bool = False,
           lang: str = "") -> None:  # fmt: skip
    frame.word_wrap = True
    frame.clear()
    for index, line in enumerate(lines):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        run = paragraph.add_run()
        run.text = line
        run.font.size = size
        run.font.bold = bold
        run.font.color.rgb = _rgb(MUTED if muted else TEXT)
        if lang:
            run._r.get_or_add_rPr().set("lang", lang)
        _direction(paragraph, line)


def _bullets(page, bullets: Sequence[str], left, top, width, height) -> None:
    from lxml import etree
    from pptx.oxml.ns import qn
    from pptx.util import Pt

    box = page.shapes.add_textbox(_inches(left), _inches(top), _inches(width), _inches(height))
    frame = box.text_frame
    frame.word_wrap = True
    for index, line in enumerate(bullets):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.space_after = Pt(10)
        run = paragraph.add_run()
        run.text = line
        run.font.size = Pt(22)
        run.font.color.rgb = _rgb(TEXT)
        properties = paragraph._p.get_or_add_pPr()
        properties.set("marL", str(_inches(0.35)))
        properties.set("indent", str(-_inches(0.3)))
        etree.SubElement(properties, qn("a:buFont")).set("typeface", "Arial")
        etree.SubElement(properties, qn("a:buChar")).set("char", "•")
        _direction(paragraph, line)


_CHART_TYPES = {
    "bar": "BAR_CLUSTERED",
    "column": "COLUMN_CLUSTERED",
    "line": "LINE_MARKERS",
    "pie": "PIE",
}


def _chart(page, chart: Chart, left, top, width, height) -> None:
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.util import Pt

    data = CategoryChartData()
    data.categories = list(chart.categories)
    for one in chart.series:
        data.add_series(one.name, list(one.values))
    kind = getattr(XL_CHART_TYPE, _CHART_TYPES[chart.kind])
    frame = page.shapes.add_chart(kind, _inches(left), _inches(top), _inches(width),
                                  _inches(height), data)  # fmt: skip
    native = frame.chart
    native.font.size = Pt(14)
    native.font.color.rgb = _rgb(TEXT)
    if chart.title:
        native.has_title = True
        native.chart_title.text_frame.text = chart.title
    else:
        native.has_title = False
    native.has_legend = len(chart.series) > 1 or chart.kind == "pie"
    if native.has_legend:
        native.legend.position = XL_LEGEND_POSITION.BOTTOM
        native.legend.include_in_layout = False
    if chart.kind == "pie":
        for index, point in enumerate(native.plots[0].series[0].points):
            point.format.fill.solid()
            point.format.fill.fore_color.rgb = _rgb(CHART[index % len(CHART)])
        return
    for index, series in enumerate(native.series):
        colour = _rgb(CHART[index % len(CHART)])
        if chart.kind == "line":
            series.format.line.color.rgb = colour
        else:
            series.format.fill.solid()
            series.format.fill.fore_color.rgb = colour


def _passage(page, passage: Passage, left, top, width, height) -> None:
    from pptx.util import Pt

    box = page.shapes.add_textbox(_inches(left), _inches(top), _inches(width), _inches(height))
    frame = box.text_frame
    _write(frame, passage.arabic, size=Pt(28), lang="ar-SA")
    for line in passage.translation:
        _line(frame, line, Pt(16), TEXT)
    _line(frame, passage.label, Pt(14), BRAND, bold=True)
    for line in [passage.cite, *passage.notes]:
        _line(frame, line, Pt(12), MUTED)


def _line(frame, text: str, size, colour: str, *, bold: bool = False) -> None:
    from pptx.util import Pt

    paragraph = frame.add_paragraph()
    paragraph.space_before = Pt(6)
    run = paragraph.add_run()
    run.text = text
    run.font.size = size
    run.font.bold = bold
    run.font.color.rgb = _rgb(colour)
    _direction(paragraph, text)


def _picture(page, picture: Picture, left, top, width, height) -> None:
    # Fit inside the area, keeping the image's shape.
    scale = min(width / max(picture.width, 1), height / max(picture.height, 1))
    shown_w, shown_h = picture.width * scale, picture.height * scale
    shape = page.shapes.add_picture(
        io.BytesIO(picture.data),
        _inches(left + (width - shown_w) / 2),
        _inches(top + (height - shown_h) / 2),
        _inches(shown_w),
        _inches(shown_h),
    )
    shape._element.nvPicPr.cNvPr.set("descr", picture.alt)


# ── the HTML deck ────────────────────────────────────────────────────────

_STYLE = """
:root{color-scheme:light dark;--page:#FDFDFD;--text:#121212;--muted:#636363;
--gold:#D8A93B;--brand:#8A5F18;--quiet:#F3F3F3;--line:#E3E3E3}
@media (prefers-color-scheme:dark){:root{--page:#1A1A1A;--text:#EFEFEF;--muted:#A3A3A3;
--brand:#E3BE5C;--quiet:#2A2A2A;--line:#3A3A3A}}
*{box-sizing:border-box}
body{margin:0;background:var(--quiet);color:var(--text);
font:16px/1.5 "DM Sans",system-ui,sans-serif}
main{max-width:64rem;margin:0 auto;padding:1rem}
section{background:var(--page);border:1px solid var(--line);border-radius:12px;
margin:0 0 1rem;padding:clamp(1rem,4vw,3rem)}
@media (min-width:48rem){section{aspect-ratio:16/9}}
section.cover{display:flex;flex-direction:column;justify-content:center}
h1,h2{margin:0 0 .5rem;font-weight:600;line-height:1.2}
h1{font-size:clamp(1.75rem,5vw,3rem)}h2{font-size:clamp(1.25rem,3.5vw,2rem)}
.rule{width:4.5rem;height:4px;background:var(--gold);border-radius:2px;margin:0 0 1rem}
.subtitle,.cite,.count{color:var(--muted)}
.body{display:grid;gap:1.5rem;grid-template-columns:repeat(auto-fit,minmax(16rem,1fr))}
ul{margin:0;padding-inline-start:1.25rem}li{margin:0 0 .5rem;font-size:1.15rem}
table{border-collapse:collapse;width:100%}caption{text-align:start;font-weight:600;
margin-bottom:.5rem}th,td{border-bottom:1px solid var(--line);padding:.35rem .5rem;
text-align:start}td.n{text-align:end;font-variant-numeric:tabular-nums}
.bar{display:block;height:.6rem;background:var(--gold);border-radius:3px;min-width:2px}
blockquote{margin:0}.ayah{font:1.75rem/2 Amiri,"Noto Naskh Arabic",serif}
.label{color:var(--brand);font-weight:600}
img{max-width:100%;height:auto;border-radius:8px}
details{margin-top:1rem;color:var(--muted)}summary{cursor:pointer}
.count{font-size:.8rem;margin:0 0 .5rem}
@media print{body{background:#fff}main{max-width:none;padding:0}
section{break-after:page;border:0;border-radius:0;aspect-ratio:auto;min-height:100vh}
details{display:none}}
"""


def _e(text: str) -> str:
    return html.escape(text, quote=True)


def page(deck: Deck, passages: dict[int, Passage], pictures: dict[int, Picture]) -> bytes:
    total = len(deck.slides) + 1
    parts = [
        "<!doctype html>",
        f'<html lang="{_e(deck.lang)}">',
        '<head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{_e(deck.title)}</title><style>{_STYLE}</style></head>",
        "<body><main>",
        f'<section class="cover" aria-label="Slide 1 of {total}">',
        f'<header dir="auto"><h1>{_e(deck.title)}</h1><div class="rule"></div></header>',
    ]
    if deck.subtitle:
        parts.append(f'<p class="subtitle" dir="auto">{_e(deck.subtitle)}</p>')
    parts.append("</section>")
    for number, slide in enumerate(deck.slides):
        parts.append(_slide(number, slide, total, passages.get(number), pictures.get(number)))
    parts.append("</main></body></html>")
    return "\n".join(parts).encode("utf-8")


def _slide(number: int, slide: Slide, total: int, passage: Passage | None,
           picture: Picture | None) -> str:  # fmt: skip
    shown = number + 2
    out = [
        f'<section aria-label="Slide {shown} of {total}">',
        f'<p class="count">{shown} / {total}</p>',
        f'<header dir="auto"><h2>{_e(slide.title)}</h2><div class="rule"></div></header>',
        '<div class="body">',
    ]
    if slide.bullets:
        items = "".join(f'<li dir="auto">{_e(line)}</li>' for line in slide.bullets)
        out.append(f'<ul dir="auto">{items}</ul>')
    if slide.chart is not None:
        out.append(_table(slide.chart))
    elif passage is not None:
        out.append(_quote(passage))
    elif picture is not None:
        encoded = base64.b64encode(picture.data).decode("ascii")
        out.append(
            f'<img src="data:{picture.media_type};base64,{encoded}" alt="{_e(picture.alt)}">'
        )
    out.append("</div>")
    if slide.notes:
        out.append(
            f'<details><summary>Speaker notes</summary><p dir="auto">{_e(slide.notes)}</p></details>'
        )
    out.append("</section>")
    return "".join(out)


def _number(value: float) -> str:
    """A number exactly as given: whole numbers without ".0", others as Python
    writes them back (the shortest text that reads as the same float)."""
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return repr(value)


def _table(chart: Chart) -> str:
    """The chart as a table anyone, and a screen reader, can read; one series gets
    a bar beside each value."""
    head = "".join(f'<th scope="col" dir="auto">{_e(one.name)}</th>' for one in chart.series)
    single = len(chart.series) == 1 and chart.kind != "line"
    peak = max((abs(v) for one in chart.series for v in one.values), default=0) or 1
    rows = []
    for index, category in enumerate(chart.categories):
        cells = "".join(f'<td class="n">{_number(one.values[index])}</td>' for one in chart.series)
        if single:
            share = round(100 * abs(chart.series[0].values[index]) / peak, 1)
            cells += f'<td aria-hidden="true"><span class="bar" style="width:{share}%"></span></td>'
        rows.append(f'<tr><th scope="row" dir="auto">{_e(category)}</th>{cells}</tr>')
    extra = '<td aria-hidden="true"></td>' if single else ""
    caption = f'<caption dir="auto">{_e(chart.title)}</caption>' if chart.title else ""
    return (
        f'<table>{caption}<thead><tr><th scope="col"></th>{head}{extra}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _quote(passage: Passage) -> str:
    arabic = "".join(f"<p>{_e(line)}</p>" for line in passage.arabic)
    translation = "".join(f'<p dir="auto">{_e(line)}</p>' for line in passage.translation)
    notes = "".join(f'<p class="cite" dir="auto">{_e(line)}</p>' for line in passage.notes)
    return (
        f'<figure><blockquote class="ayah" dir="rtl" lang="ar">{arabic}</blockquote>'
        f'{translation}<figcaption><span class="label">{_e(passage.label)}</span>'
        f'<p class="cite" dir="auto">{_e(passage.cite)}</p>{notes}</figcaption></figure>'
    )
