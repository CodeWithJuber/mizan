"""A document as a Word file (.docx), written from its Markdown (docs/writing.md).

python-docx writes the package; this module walks markdown-it's tokens (the same
reading the HTML export uses, raw HTML off) and maps each block to a paragraph with
one of the default template's styles. Nothing is fetched or embedded: an image is its
words, a link is its words and its address, and the package holds no macro or outside
relationship. A paragraph whose first strongly directional letter is Arabic-script
reads right to left (``w:bidi``), and each run of right-to-left letters is marked as
such (``w:rtl``, with the complex-script bold and italic Word reads for them), so an
ayah or an Urdu line is laid out by Word's own shaping, its letters exactly as written.
"""

from __future__ import annotations

import io
import unicodedata
from typing import Any

from markdown_it.token import Token

from sinaah.slides import rtl

from . import export

MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MONO = "Courier New"
_ALIGN = {"left": 0, "center": 1, "right": 2}  # WD_ALIGN_PARAGRAPH values
_SCHEMES = ("http://", "https://", "mailto:")
# Code points XML 1.0 cannot hold (lxml refuses them): dropped, never an error.
_NOT_XML = dict.fromkeys(
    [*range(0x00, 0x09), 0x0B, 0x0C, *range(0x0E, 0x20), 0xFFFE, 0xFFFF, *range(0xD800, 0xE000)]
)


def xml_text(text: str) -> str:
    return text.translate(_NOT_XML)


def docx(title: str, markdown: str) -> bytes:
    """The document as .docx bytes."""
    from docx import Document

    document = Document()
    properties = document.core_properties
    properties.title = xml_text(title or "")
    # The template names its library as author; the person wrote this document.
    properties.author = properties.last_modified_by = properties.comments = ""
    writer = _Writer(document)
    writer.blocks(export.tokens(markdown))
    writer.place()
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def _segments(text: str) -> list[tuple[str, bool]]:
    """The text cut where its direction changes: (piece, right to left). Marks, spaces,
    digits and punctuation go with the letters before them (at the start, after)."""
    pieces: list[list[Any]] = []
    for char in text:
        kind = unicodedata.bidirectional(char)
        backwards = True if kind in ("R", "AL") else False if kind == "L" else None
        if pieces and (backwards is None or pieces[-1][1] in (None, backwards)):
            pieces[-1][0].append(char)
            if pieces[-1][1] is None:
                pieces[-1][1] = backwards
        else:
            pieces.append([[char], backwards])
    return [("".join(chars), bool(backwards)) for chars, backwards in pieces]


# The order of <w:pPr>'s children (ECMA-376 CT_PPr): a child goes before its successors.
_PPR_ORDER = (
    "w:pStyle", "w:keepNext", "w:keepLines", "w:pageBreakBefore", "w:framePr",
    "w:widowControl", "w:numPr", "w:suppressLineNumbers", "w:pBdr", "w:shd", "w:tabs",
    "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap", "w:overflowPunct", "w:topLinePunct",
    "w:autoSpaceDE", "w:autoSpaceDN", "w:bidi", "w:adjustRightInd", "w:snapToGrid",
    "w:spacing", "w:ind", "w:contextualSpacing", "w:mirrorIndents", "w:suppressOverlap",
    "w:jc", "w:textDirection", "w:textAlignment", "w:textboxTightWrap", "w:outlineLvl",
    "w:divId", "w:cnfStyle", "w:rPr", "w:sectPr", "w:pPrChange",
)  # fmt: skip


def _insert(parent: Any, child: Any, tag: str) -> None:
    """Put a paragraph-property child where the schema's order wants it."""
    parent.insert_element_before(child, *_PPR_ORDER[_PPR_ORDER.index(tag) + 1 :])


class _Writer:
    def __init__(self, document: Any) -> None:
        self.document = document
        self.lists: list[list[Any]] = []  # [kind, next number, marker still to write]
        self.quotes = 0
        self.heading: str | None = None
        self.style_ids: dict[str, str | None] = {}
        # Paragraphs and tables are made apart from the body and put into it once at the
        # end: python-docx's add_paragraph and add_table search the whole body for its
        # section on every call, so a long document would cost the square of its length.
        self.made: list[Any] = []
        self.width: Any = None

    def style_id(self, name: str) -> str | None:
        """A style's id, looked up once (python-docx's lookup by name walks every style
        each time); None when the template has no such style."""
        if name not in self.style_ids:
            try:
                self.style_ids[name] = self.document.styles[name].style_id
            except KeyError:
                self.style_ids[name] = None
        return self.style_ids[name]

    def new(self, style: str | None = None) -> Any:
        """A paragraph after the last one made, in the named style."""
        from docx.oxml import OxmlElement
        from docx.text.paragraph import Paragraph

        element = OxmlElement("w:p")
        self.made.append(element)
        if style and self.style_id(style):
            element.style = self.style_id(style)
        return Paragraph(element, self.document._body)

    def place(self) -> None:
        """Put everything made into the body, before its closing section properties."""
        body = self.document._body._element
        section = body.sectPr
        for element in self.made:
            if section is None:
                body.append(element)
            else:
                section.addprevious(element)

    def blocks(self, tokens: list[Token]) -> None:
        index = 0
        while index < len(tokens):
            token = tokens[index]
            kind = token.type
            if kind == "heading_open":
                self.heading = f"Heading {min(int(token.tag[1]), 6)}"
            elif kind == "heading_close":
                self.heading = None
            elif kind in ("bullet_list_open", "ordered_list_open"):
                start = token.attrGet("start") if kind == "ordered_list_open" else None
                self.lists.append([kind[:-10], int(start or 1), False])
            elif kind in ("bullet_list_close", "ordered_list_close"):
                self.lists.pop()
            elif kind == "list_item_open" and self.lists:
                self.lists[-1][2] = True
            elif kind == "blockquote_open":
                self.quotes += 1
            elif kind == "blockquote_close":
                self.quotes -= 1
            elif kind in ("fence", "code_block"):
                self.code(token.content)
            elif kind == "hr":
                self.rule()
            elif kind == "table_open":
                end = next(
                    (at for at in range(index, len(tokens)) if tokens[at].type == "table_close"),
                    len(tokens) - 1,
                )
                self.table(tokens[index:end])
                index = end
            elif kind == "inline":
                self.paragraph(token)
            index += 1

    def _style(self) -> tuple[str | None, str]:
        """(the style of the next paragraph, the number to write before it)."""
        if self.heading:
            return self.heading, ""
        if self.lists:
            kind, number, marker = self.lists[-1]
            depth = "" if len(self.lists) == 1 else f" {min(len(self.lists), 3)}"
            if not marker:
                return f"List Continue{depth}", ""
            self.lists[-1][2] = False
            if kind == "bullet":
                return f"List Bullet{depth}", ""
            self.lists[-1][1] = number + 1
            return f"List{depth}", f"{number}. "
        return ("Quote" if self.quotes else None), ""

    def paragraph(self, token: Token) -> None:
        style, number = self._style()
        paragraph = self.new(style)
        if number:
            self.run(paragraph, number)
        self.inline(paragraph, token.children or [])
        if rtl(paragraph.text):
            from docx.oxml import OxmlElement

            _insert(paragraph._p.get_or_add_pPr(), OxmlElement("w:bidi"), "w:bidi")

    def inline(self, paragraph: Any, children: list[Token], bold: bool = False) -> None:
        state = {"bold": bold, "italic": False, "strike": False}
        links: list[tuple[str, int]] = []  # (address, length of the text before the link)
        for child in children:
            kind = child.type
            if kind == "text":
                self.run(paragraph, child.content, **state)
            elif kind == "code_inline":
                self.run(paragraph, child.content, mono=True, **state)
            elif kind == "softbreak":
                self.run(paragraph, " ", **state)
            elif kind == "hardbreak":
                paragraph.add_run().add_break()
            elif kind in ("strong_open", "strong_close"):
                state["bold"] = kind == "strong_open" or bold
            elif kind in ("em_open", "em_close"):
                state["italic"] = kind == "em_open"
            elif kind in ("s_open", "s_close"):
                state["strike"] = kind == "s_open"
            elif kind == "link_open":
                links.append((str(child.attrGet("href") or ""), len(paragraph.text)))
            elif kind == "link_close" and links:
                address, before = links.pop()
                if address.lower().startswith(_SCHEMES) and paragraph.text[before:] != address:
                    self.run(paragraph, f" ({address})", **state)
            elif kind == "image":
                alt = "".join(part.content for part in child.children or [])
                self.run(paragraph, f"Image: {alt}".rstrip(": "), italic=True)

    def run(
        self,
        paragraph: Any,
        text: str,
        *,
        bold: bool = False,
        italic: bool = False,
        strike: bool = False,
        mono: bool = False,
    ) -> None:
        for piece, backwards in _segments(xml_text(text)):
            run = paragraph.add_run(piece)
            run.bold, run.italic = bold or None, italic or None
            if strike:
                run.font.strike = True
            if mono:
                run.font.name = MONO
            if backwards:
                properties = run._r.get_or_add_rPr()
                properties.get_or_add_rtl()
                if bold:
                    properties.get_or_add_bCs()
                if italic:
                    properties.get_or_add_iCs()

    def code(self, content: str) -> None:
        paragraph = self.new("No Spacing")
        for at, line in enumerate(content.rstrip("\n").split("\n")):
            if at:
                paragraph.runs[-1].add_break()
            run = paragraph.add_run(xml_text(line))
            run.font.name = MONO

    def rule(self) -> None:
        from docx.oxml import parse_xml
        from docx.oxml.ns import nsdecls

        paragraph = self.new()
        border = parse_xml(
            f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="6" w:space="1" '
            'w:color="auto"/></w:pBdr>'
        )
        _insert(paragraph._p.get_or_add_pPr(), border, "w:pBdr")

    def table(self, tokens: list[Token]) -> None:
        rows: list[list[tuple[Token, str, bool]]] = []
        align, header = "", False
        for token in tokens:
            if token.type == "tr_open":
                rows.append([])
            elif token.type in ("th_open", "td_open"):
                style = str(token.attrGet("style") or "")
                align = style.partition("text-align:")[2].strip()
                header = token.type == "th_open"
            elif token.type == "inline" and rows:
                rows[-1].append((token, align, header))
        width = max((len(row) for row in rows), default=0)
        if not width:
            return
        from docx.oxml.table import CT_Tbl
        from docx.table import Table

        if self.width is None:
            self.width = self.document._block_width
        element = CT_Tbl.new_tbl(len(rows), width, self.width)
        self.made.append(element)
        table = Table(element, self.document._body)
        if self.style_id("Table Grid"):
            element.tblStyle_val = self.style_id("Table Grid")  # else a plain table
        for row, cells in zip(table.rows, rows, strict=True):
            for cell, (token, where, bold) in zip(row.cells, cells, strict=False):
                paragraph = cell.paragraphs[0]
                self.inline(paragraph, token.children or [], bold=bold)
                if where in _ALIGN:
                    paragraph.alignment = _ALIGN[where]
                if rtl(paragraph.text):
                    from docx.oxml import OxmlElement

                    _insert(paragraph._p.get_or_add_pPr(), OxmlElement("w:bidi"), "w:bidi")
