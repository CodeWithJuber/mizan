"""A document as a file: its Markdown as stored, or HTML that is safe to open (D-0049).

HTML is made in two walls. markdown-it-py renders CommonMark with raw HTML off, so a
``<script>`` in a document is shown as text, and it refuses ``javascript:``, ``data:``
(other than images), ``vbscript:`` and ``file:`` links. nh3 then keeps only the tags
and attributes listed here, links and images only to http, https or mailto addresses
(never a host given with no scheme, "//host"), and no event attribute, style or script
whatever reached it.
"""

from __future__ import annotations

import html as html_text
import re
from urllib.parse import quote

import nh3
from markdown_it import MarkdownIt
from markdown_it.token import Token

TAGS = {
    "a", "b", "blockquote", "br", "code", "del", "em", "h1", "h2", "h3", "h4", "h5", "h6",
    "hr", "i", "img", "li", "ol", "p", "pre", "s", "strong", "sub", "sup", "table", "tbody",
    "td", "th", "thead", "tr", "ul",
}  # fmt: skip
ATTRIBUTES = {
    "a": {"href", "title"},
    "img": {"src", "alt", "title"},
    "ol": {"start"},
    "td": {"style"},
    "th": {"style"},
}
# Removed with everything inside them, not only the tag.
DROPPED = {"script", "style", "svg", "math", "template", "noscript", "iframe", "object"}
SCHEMES = {"http", "https", "mailto"}
# Each block reads in its own direction: an Arabic quote right to left, English left
# to right, in one exported page.
_DIRECTION = {tag: {"dir": "auto"} for tag in ("p", "li", "blockquote", "h1", "h2", "h3",
                                                "h4", "h5", "h6", "td", "th")}  # fmt: skip

_markdown = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])

# "//host" names a host with no scheme, so the scheme allowlist lets it through: on a
# served page it is the page's own scheme, but a saved file opened from disk reads it
# as file://host. Browsers read a backslash there as a slash ("\\host", "/\host").
_HOST_RELATIVE = re.compile(r"^[\s\x00-\x1f]*[/\\]{2}")


def _address(tag: str, attribute: str, value: str) -> str | None:
    """An address attribute's value, or None (the attribute is dropped) for a host
    given with no scheme; the element and its words stay."""
    if attribute in ("href", "src") and _HOST_RELATIVE.match(value):
        return None
    return value


def clean(markup: str) -> str:
    """HTML with only the allowed tags, attributes and link schemes."""
    return nh3.clean(
        markup,
        tags=TAGS,
        clean_content_tags=DROPPED,
        attributes=ATTRIBUTES,
        attribute_filter=_address,
        url_schemes=SCHEMES,
        filter_style_properties={"text-align"},
        set_tag_attribute_values=_DIRECTION,
        link_rel="noopener noreferrer",
        strip_comments=True,
    )


def render(markdown: str) -> str:
    """A document's body as sanitised HTML."""
    return clean(_markdown.render(markdown or ""))


def tokens(markdown: str) -> list[Token]:
    """A document's Markdown as markdown-it reads it (the .docx writer walks these)."""
    return _markdown.parse(markdown or "")


def html(title: str, markdown: str) -> str:
    """A whole page: the title escaped, the body rendered and sanitised."""
    return (
        "<!doctype html>\n"
        '<html dir="auto">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html_text.escape(title or 'Untitled', quote=True)}</title>\n"
        f"</head>\n<body>\n{render(markdown)}</body>\n</html>\n"
    )


def plain_name(title: str) -> str:
    """The title as an ASCII file name (without its extension)."""
    return re.sub(r"[^A-Za-z0-9._-]+", "-", title or "").strip("-.")[:80] or "document"


def filename(title: str, extension: str) -> str:
    """A Content-Disposition value: an ASCII name for every client, and the title
    itself (percent-encoded, RFC 6266) for those that read ``filename*``."""
    plain = plain_name(title)
    full = quote(f"{(title or 'document')[:120]}.{extension}", safe="")
    return f"attachment; filename=\"{plain}.{extension}\"; filename*=UTF-8''{full}"
