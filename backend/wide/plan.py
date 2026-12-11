"""Wide research's plan, in code: the items, the columns, a row's checks and the estimate.

Nothing here calls a model or the network. Items come from the person's own words (a
list, a pasted Markdown or tab table) or an attached CSV, and each keeps where it came
from (``origin``): only an item the person's own words name is theirs, every other one
(a search found it, the lead added it) is outside text; columns are checked to a
small fixed shape; a helper's row is the last fenced JSON block with a ``row`` key,
checked against a JSON schema built from the columns, and a cell counts only with a
value, a link the helper itself fetched and a quoted sentence that page's text holds.
"""

from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from decimal import Decimal
from typing import Any, NamedTuple

from jsonschema import Draft202012Validator

TYPES = ("text", "number", "date", "url", "yes-no")
MAX_COLUMNS = 12
NAME_CAP = 60
DESCRIPTION_CAP = 200
ITEM_CAP = 200  # characters of one item's name
CONTEXT_CAP = 500  # characters of what a table or CSV row says about an item
VALUE_CAP = 500
SOURCE_CAP = 2000
QUOTE_CAP = 1000
# A cell's evidence: the page's sentences around the helper's quote, at most this many
# of them (a quote that crosses sentence ends), at most this many characters kept.
SPAN_SENTENCES = 3
SPAN_CAP = 1000
DEFAULT_MAX_ITEMS = 100
CSV_BYTES = 1024 * 1024
BLOCK_CAP = 32_000

_BLOCK = re.compile(r"```json[ \t]*\r?\n(.*?)```", re.IGNORECASE | re.DOTALL)
_BULLET = re.compile(r"^\s*(?:[-*•]|\d{1,3}[.)])\s+(.+?)\s*$")
_SEPARATOR = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_AND = re.compile(r"\s*(?:,|;|\band\b|\bor\b|&)\s*", re.IGNORECASE)
# Where an item came from: the person's own words, the person's file, or outside text
# (a page a search found, a name the lead added). Unknown is outside text.
ORIGINS = ("person", "file", "found")


class Invalid(ValueError):
    """What the person (or the lead) gave does not fit; ``field`` names what."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


class BadRow(ValueError):
    """A helper's row that does not match the columns: the item failed."""


def max_items() -> int:
    """``MIZAN_WIDE_MAX_ITEMS``, 1-100 (100 when unreadable)."""
    try:
        value = int(os.getenv("MIZAN_WIDE_MAX_ITEMS", str(DEFAULT_MAX_ITEMS)))
    except ValueError:
        value = DEFAULT_MAX_ITEMS
    return max(1, min(DEFAULT_MAX_ITEMS, value))


# ── items ────────────────────────────────────────────────────────────────


def _item(name: str, context: str = "", origin: str = "person") -> dict:
    return {
        "name": name.strip()[:ITEM_CAP],
        "context": context.strip()[:CONTEXT_CAP],
        "origin": origin if origin in ORIGINS else "found",
    }


def _folded(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(text or "")).casefold().split())


def named_in(name: str, words: str) -> bool:
    """Whether ``words`` (the person's own) name the item: the whole name, never a part
    of a longer word, case and spacing ignored."""
    folded = _folded(name)
    if not folded:
        return False
    return re.search(rf"(?<!\w){re.escape(folded)}(?!\w)", _folded(words)) is not None


def _with_context(header: list[str], cells: list[str]) -> dict:
    """A table row: its first cell is the item, the others say what is known of it."""
    said = [
        f"{(header[n] if n < len(header) else f'column {n + 1}').strip()}: {value.strip()}"
        for n, value in enumerate(cells)
        if n > 0 and value.strip()
    ]
    return _item(cells[0] if cells else "", "; ".join(said))


def _markdown_table(lines: list[str]) -> list[dict]:
    rows = [line for line in lines if line.strip().startswith("|")]
    if len(rows) < 3 or not _SEPARATOR.match(rows[1]):
        return []

    def cells(line: str) -> list[str]:
        return [cell.strip() for cell in line.strip().strip("|").split("|")]

    header = cells(rows[0])
    return [_with_context(header, cells(line)) for line in rows[2:] if not _SEPARATOR.match(line)]


def _tab_table(lines: list[str]) -> list[dict]:
    rows = [line for line in lines if "\t" in line]
    if len(rows) < 2:
        return []
    header = rows[0].split("\t")
    return [_with_context(header, line.split("\t")) for line in rows[1:]]


def _after_colon(text: str) -> list[str]:
    """``…of these companies: Stripe, Plaid and Ramp.`` → the names after the colon."""
    head, colon, tail = text.rpartition(":")
    if not colon or not head.strip() or "\n" in tail.strip():
        return []
    parts = [part.strip(" .?!\"'") for part in _AND.split(tail.strip())]
    parts = [part for part in parts if part]
    return parts if len(parts) >= 2 else []


def items_from_text(text: str) -> list[dict]:
    """The items a message names: a pasted table (Markdown or tab-separated; the first
    row names the columns), a bulleted or numbered list, the lines after a line that
    ends with a colon, or a list after a colon."""
    if not isinstance(text, str) or not text.strip():
        return []
    lines = text.splitlines()
    for table in (_markdown_table(lines), _tab_table(lines)):
        if table:
            return [item for item in table if item["name"]]
    listed = [m.group(1) for line in lines if (m := _BULLET.match(line))]
    if listed:
        return [_item(name) for name in listed]
    for n, line in enumerate(lines):
        if line.rstrip().endswith(":"):
            below = [rest.strip() for rest in lines[n + 1 :] if rest.strip()]
            if below:
                return [_item(name) for name in below]
    return [_item(name) for name in _after_colon(text.strip())]


def items_from_csv(data: bytes | str) -> list[dict]:
    """An attached CSV's items: the first column of each row after the header, the
    other cells as what is known of it. Read with the standard library."""
    if isinstance(data, bytes):
        if len(data) > CSV_BYTES:
            raise Invalid("csv", "A CSV may be 1 MB at most")
        try:
            data = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise Invalid("csv", "The CSV is not UTF-8 text: save it as CSV UTF-8") from None
    text = data.lstrip("﻿")
    if len(text.encode()) > CSV_BYTES:
        raise Invalid("csv", "A CSV may be 1 MB at most")
    if not text.strip():
        return []
    try:
        dialect: Any = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    try:
        rows = [
            row for row in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in row)
        ]
    except csv.Error as exc:
        raise Invalid("csv", f"The CSV could not be read: {exc}") from None
    if len(rows) < 2:
        return []
    header = rows[0]
    return [
        {**item, "origin": "file"}
        for row in rows[1:]
        if (item := _with_context(header, row))["name"]
    ]


def clean_items(raw: list[dict]) -> tuple[list[dict], int]:
    """Each item once (case and spaces ignored), at most ``max_items()``: (kept, dropped)."""
    seen: set[str] = set()
    kept: list[dict] = []
    for entry in raw:
        name = " ".join(str(entry.get("name") or "").split())[:ITEM_CAP]
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        kept.append(_item(name, str(entry.get("context") or ""), str(entry.get("origin") or "")))
    limit = max_items()
    return kept[:limit], max(0, len(kept) - limit)


# ── columns ──────────────────────────────────────────────────────────────


def _key(name: str, position: int = 1) -> str:
    """A column's key: its name's letters and digits in any script (marks kept, so a
    Devanagari or Arabic word stays whole), anything else one underscore, 40 characters
    at most; ``column_<n>`` by its place when the name has none. Keys already stored with
    a run are never recomputed."""
    folded = unicodedata.normalize("NFKC", name).casefold()
    kept = "".join(
        char if char.isalnum() or unicodedata.category(char).startswith("M") else "_"
        for char in folded
    )
    return re.sub(r"_+", "_", kept).strip("_")[:40] or f"column_{position}"


def check_columns(raw: Any) -> list[dict]:
    """1-12 columns, each a name (1-60 characters), a type and a one-line description;
    keyed by its name in any script (``Founders`` → ``founders``). Raises ``Invalid``."""
    if not isinstance(raw, list) or not raw:
        raise Invalid("columns", "Give at least one column")
    if len(raw) > MAX_COLUMNS:
        raise Invalid("columns", f"A table may have at most {MAX_COLUMNS} columns")
    columns: list[dict] = []
    keys: set[str] = set()
    for n, column in enumerate(raw, 1):
        if not isinstance(column, dict):
            raise Invalid("columns", f"Column {n} is not a name, a type and a description")
        name = " ".join(str(column.get("name") or "").split())
        kind = str(column.get("type") or "text").strip().lower()
        description = " ".join(str(column.get("description") or "").split())
        if not name or len(name) > NAME_CAP:
            raise Invalid("columns", f"Column {n} needs a name of 1 to {NAME_CAP} characters")
        if kind not in TYPES:
            raise Invalid("columns", f"Column {name!r}: the type is one of {', '.join(TYPES)}")
        if len(description) > DESCRIPTION_CAP:
            raise Invalid(
                "columns",
                f"Column {name!r}: the description is at most {DESCRIPTION_CAP} characters",
            )
        key = _key(name, n)
        if key in keys:
            raise Invalid("columns", f"Two columns are both called {name!r}")
        keys.add(key)
        columns.append({"key": key, "name": name, "type": kind, "description": description})
    return columns


def _value_schema(kind: str) -> dict:
    if kind == "number":
        return {"type": ["number", "null"]}
    if kind == "yes-no":
        return {"type": ["boolean", "null"]}
    if kind == "date":
        return {"type": ["string", "null"], "pattern": r"^\d{4}(-\d{2}(-\d{2})?)?$"}
    if kind == "url":
        return {"type": ["string", "null"], "pattern": "^https?://", "maxLength": SOURCE_CAP}
    return {"type": ["string", "null"], "maxLength": VALUE_CAP}


def row_schema(columns: list[dict]) -> dict:
    """The JSON schema a helper's row must meet: every column, nothing else."""
    cell: dict[str, Any] = {
        "type": "object",
        "required": ["value"],
        "additionalProperties": False,
        "properties": {
            "source": {"type": ["string", "null"], "maxLength": SOURCE_CAP},
            "quote": {"type": ["string", "null"], "maxLength": QUOTE_CAP},
        },
    }
    properties = {
        column["key"]: {
            "anyOf": [
                {
                    **cell,
                    "properties": {**cell["properties"], "value": _value_schema(column["type"])},
                },
                {"type": "null"},
            ]
        }
        for column in columns
    }
    return {
        "type": "object",
        "required": [column["key"] for column in columns],
        "additionalProperties": False,
        "properties": properties,
    }


def _row_block(report: str) -> Any:
    for block in reversed(_BLOCK.findall(str(report or ""))):
        if len(block) > BLOCK_CAP:
            continue
        try:
            value = json.loads(block)
        except (ValueError, RecursionError):  # a helper's words are never trusted raw
            continue
        if isinstance(value, dict) and "row" in value:
            return value["row"]
    raise BadRow("The helper's report has no row block")


def folded(text: str) -> str:
    """Text as a quote is compared with its page: NFKC, case folded, whitespace as one
    space (a page's line breaks and a model's spacing are not a different sentence)."""
    return " ".join(unicodedata.normalize("NFKC", str(text or "")).casefold().split())


def page_sentences(page: str) -> list[str]:
    """A fetched page's text as its sentences, split as Ahl al-Dhikr splits a source:
    after a sentence's end mark (Latin, Arabic, Urdu or Devanagari) and at a line break."""
    from tadbir.ahl_dhikr import _SENTENCE

    return [part.strip() for part in _SENTENCE.split(page or "") if part.strip()]


def _spans(quote: str, sentences: list[str]) -> Iterator[tuple[int, int]]:
    """Where the quote stands on the page: each run of one to ``SPAN_SENTENCES`` adjacent
    sentences that holds it and could not be shorter (it starts in the first sentence
    and ends in the last), one sentence first, in the page's order. A fragment is placed
    in every sentence that holds it; a quote no such run holds is placed nowhere."""
    said = folded(quote)
    if not said:
        return
    plain = [folded(sentence) for sentence in sentences]
    for width in range(1, SPAN_SENTENCES + 1):
        for start in range(len(plain) - width + 1):
            window = plain[start : start + width]
            if said not in " ".join(window):
                continue
            if width > 1 and (said in " ".join(window[1:]) or said in " ".join(window[:-1])):
                continue  # a shorter run holds it
            yield start, start + width


def _ascii_digits(text: str) -> str:
    """Every decimal digit as its ASCII digit (Arabic-Indic, Devanagari, …), and the
    Arabic decimal and thousands marks as "." and ","."""
    return "".join(
        str(unicodedata.decimal(char)) if char.isdecimal() else char for char in text
    ).translate({0x066B: ".", 0x066C: ","})


# A number as a page writes it: a sign only right before its digits, digits with
# thousands and decimal marks, then a percent sign, a scale word or letter written on
# it ("9.4B", "9.4bn") or a scale word after a space ("9.4 billion").
_NUMBER = re.compile(r"(?<![\d.,])([-−]?)(\d[\d.,]*\d|\d)(?:\s?(%)|([^\W\d_]+)|\s+([^\W\d_]+))?")
# Powers of ten a scale says. A lone letter counts only written on the number: "5 m" is
# five metres, "5m" five million.
_SCALES = {
    "thousand": 3, "thousands": 3, "million": 6, "millions": 6, "mn": 6, "mio": 6,
    "billion": 9, "billions": 9, "bn": 9, "trillion": 12, "trillions": 12, "tn": 12,
    "lakh": 5, "lakhs": 5, "lac": 5, "lacs": 5, "crore": 7, "crores": 7, "cr": 7,
}  # fmt: skip
_LETTERS = {"k": 3, "m": 6, "b": 9, "t": 12}


def _numbers_at(text: str) -> list[tuple[int, int, Decimal]]:
    """Each number of the text (digits already ASCII) with where it starts and ends."""
    from documents.invoice import number

    found: list[tuple[int, int, Decimal]] = []
    for match in _NUMBER.finditer(text):
        sign, digits, percent, attached, spaced = match.groups()
        read = number(digits)
        if read is None:
            continue
        power = (_SCALES | _LETTERS).get(attached.casefold()) if attached else None
        if power is None and spaced:
            power = _SCALES.get(spaced.casefold())
        if power:
            read = read.scaleb(power)
        # The number ends where its digits, percent sign or scale word do: a word after
        # it that is no scale ("8,000 employees") is the sentence's, not the number's.
        end = match.end() if power else match.end(3) if percent else match.end(2)
        found.append((match.start(), end, -read if sign else read))
    return found


def numbers_written(sentence: str) -> list[Decimal]:
    """Every number a sentence writes, each read once: thousands and decimal marks as
    the Documents reader reads them (1,234.5 · 1.234,5 · Arabic-Indic digits), a scale
    word or letter applied (9.4 billion = 9.4bn = $9.4B = 9,400,000,000), a percent as
    written (12.5% is 12.5), a currency sign ignored, a minus only right before the
    digits (the dash of 2010-2015 is none)."""
    return [value for _start, _end, value in _numbers_at(_ascii_digits(sentence))]


def _years_months(sentence: str) -> set[tuple[int, int]]:
    """Each (year, month) the sentence writes: a date, a month named before its year
    ("June 2011"), or a year-month written with digits."""
    from documents.invoice import _MONTHS, dates_in

    text = _ascii_digits(sentence).casefold()
    found = {(day.year, day.month) for day in dates_in(text)}
    for name, year in re.findall(r"\b([a-z]{3,9})\.?,?\s+(\d{4})\b", text):
        if name in _MONTHS:
            found.add((int(year), _MONTHS[name]))
    for year, month in re.findall(r"(?<!\d)(\d{4})[-/.](\d{1,2})(?![\d])", text):
        found.add((int(year), int(month)))
    return found


def _date_in(value: str, sentence: str) -> bool:
    """A date cell (YYYY, YYYY-MM or YYYY-MM-DD) as its sentence writes it."""
    from datetime import date

    from documents.invoice import dates_in

    parts = [int(part) for part in value.split("-")]
    text = _ascii_digits(sentence)
    if len(parts) == 1:
        return re.search(rf"(?<![\d.,]){parts[0]:04d}(?![\d])", text) is not None
    if len(parts) == 2:
        return (parts[0], parts[1]) in _years_months(text)
    try:
        wanted = date(parts[0], parts[1], parts[2])
    except ValueError:
        return False
    return wanted in dates_in(text.casefold())


def _informative(words: Iterable[str]) -> list[str]:
    """The words that carry more information than an average running word of their own
    language (Gharib, from word frequencies: ``gharib.informative``), and every number:
    never "by", "in", "the", "hai"."""
    from tadbir import gharib

    return [word for word in words if any(c.isdigit() for c in word) or gharib.informative(word)]


def _words_in(value: str, sentence: str) -> bool:
    """A text cell in its sentence's own words: the whole value, or every one of its
    distinctive words (names, numbers, terms: Ahl al-Dhikr's measure). A value with no
    informative word at all ("by", "the and of") is no evidence of anything: a function
    word is in every sentence."""
    from core.adaptive import tokenize
    from tadbir import ahl_dhikr

    if not _informative(dict.fromkeys(tokenize(value))):
        return False
    if named_in(value, sentence):
        return True
    wanted = ahl_dhikr.distinctive(value)
    present = set(tokenize(sentence))
    return bool(wanted) and all(word in present for word in wanted)


def _same_word(a: str, b: str) -> bool:
    """One word in two inflections ("raised", "raises", "raise"): equal, or sharing all
    but two letters of the shorter (at least four)."""
    if a == b:
        return True
    short = min(len(a), len(b))
    shared = len(os.path.commonprefix([a, b]))
    return short >= 4 and shared >= max(4, short - 2)


def _stands_for(value: Any, column: dict | None, sentence: str) -> bool:
    """Whether a number in the sentence is the one the column counts: the number nearest
    (in words and numbers between) to a word of the column's name or description, as
    written or as Qamus translates it, is the value. "Founded in 2010, has raised $9.4B"
    gives 9.4B to a column that says raised, and 2010 to none; a sentence with no word of
    the column gives its number to no column (``evidence`` grades that a reading)."""
    from tadbir import qamus

    if column is None:
        return True
    text = _ascii_digits(sentence)
    spans = _numbers_at(text)
    mine = {index for index, (_s, _e, read) in enumerate(spans) if read == Decimal(str(value))}
    if not mine:
        return False
    # The sentence as a run of tokens: a number is one token, a word is one.
    tokens: list[tuple[str, int | str]] = []
    cursor = 0
    for index, (start, end, _read) in enumerate(spans):
        tokens += [("w", word) for word in re.findall(r"[^\W\d_]+", text[cursor:start])]
        tokens.append(("n", index))
        cursor = end
    tokens += [("w", word) for word in re.findall(r"[^\W\d_]+", text[cursor:])]
    languages = qamus.reads(sentence) if qamus.enabled() else []
    wanted = _informative(dict.fromkeys(re.findall(r"[^\W\d_]+", column_words(column).casefold())))
    translated = {
        word_: _informative(
            translation.casefold()
            for lang in languages
            for translation in qamus.translate(word_, lang)
        )
        for word_ in wanted
    }
    where = [
        place
        for place, (kind, word) in enumerate(tokens)
        if kind == "w"
        and any(
            _same_word(str(word).casefold(), cand)
            for cand in (*wanted, *(t for ts in translated.values() for t in ts))
        )
    ]
    candidates = (*wanted, *(t for ts in translated.values() for t in ts))

    def elsewhere(index: int) -> bool:
        """A bare number (no currency sign, scale or percent) directly followed by an
        informative word that is none of the column's ("8,000 employees" for a Funding
        column) is counted in that word's unit, not this column's. Only when the
        sentence holds another number: a lone figure has no rival, and its unit word
        may be a currency's ("9,400,000,000 dollars"), which no table here lists."""
        if len(spans) < 2:
            return False
        start, end, _read = spans[index]
        if any(c.isalpha() or c == "%" for c in text[start:end]) or (
            start and text[start - 1] in "$€£¥₹"
        ):
            return False
        following = re.match(r"\s+([^\W\d_]+)", text[end:])
        if not following or not _informative([following[1].casefold()]):
            return False
        return not any(_same_word(following[1].casefold(), cand) for cand in candidates)

    numbered = [place for place, (kind, _w) in enumerate(tokens) if kind == "n"]
    for place in where:
        nearest = min(abs(place - other) for other in numbered)
        if any(
            tokens[other][1] in mine and not elsewhere(int(tokens[other][1]))
            for other in numbered
            if abs(place - other) == nearest
        ):
            return True
    return False


def _link_in(value: str, sentence: str) -> bool:
    """A link cell its sentence writes, with or without its scheme, "www." and the last
    "/"."""
    plain = re.sub(r"^https?://(www\.)?", "", value.strip(), flags=re.IGNORECASE).rstrip("/")
    return bool(plain) and named_in(plain, sentence)


def in_sentence(value: Any, kind: str, sentence: str) -> bool:
    """Whether the sentence holds the value, as a value of its column's type (a number
    written in any of its usual forms)."""
    if kind == "number":
        return any(read == Decimal(str(value)) for read in numbers_written(sentence))
    if kind == "date":
        return _date_in(str(value), sentence)
    if kind == "url":
        return _link_in(str(value), sentence)
    return _words_in(str(value), sentence)


def _speaks_of(name: str, text: str) -> bool:
    from tadbir import ahl_dhikr

    return bool(name.strip()) and ahl_dhikr.about(name, text)


def placed(quote: str, page: str | None) -> bool:
    """Whether the quote stands anywhere on the page the helper fetched (``_spans``)."""
    return bool(page) and next(_spans(quote, page_sentences(page or "")), None) is not None


class Evidence(NamedTuple):
    """Where MIZAN found a value: the page's own sentences, and whether they hold the
    value in words (``"words"``) or only the helper's reading of them (``"reading"``)."""

    quote: str
    how: str


def evidence(
    value: Any,
    kind: str,
    quote: str,
    page: str | None,
    item: str,
    others: Sequence[str] = (),
    column: dict | None = None,
) -> Evidence | None:
    """MIZAN's own check of one cell: the page's whole sentence around the helper's
    quote (or the shortest run of adjacent sentences across which it was quoted), never
    the fragment it quoted; the value in that sentence; the sentence about the row's
    item. None when there is no such sentence.

    The sentence is about the item when it names it (Ahl al-Dhikr's ``about``: most of
    the name's distinctive information), or when it follows a sentence that names it
    and neither names another item of the table: "It is based in Dublin" after "Stripe
    was founded…" is Stripe's, and that sentence is kept with it. A yes or no cannot be
    read in words: it is the helper's reading of a sentence about the item."""
    if not page or not item.strip():
        return None
    sentences = page_sentences(page)
    rest = [name for name in others if name.strip() and folded(name) != folded(item)]
    for start, end in _spans(quote, sentences):
        span = " ".join(sentences[start:end])
        if len(span) > SPAN_CAP:
            continue
        if kind != "yes-no" and not in_sentence(value, kind, span):
            continue
        if not _speaks_of(item, span):
            before = sentences[start - 1] if start else ""
            if (
                not before
                or len(before) + 1 + len(span) > SPAN_CAP
                or not _speaks_of(item, before)
                or any(_speaks_of(name, before) or _speaks_of(name, span) for name in rest)
            ):
                continue
            span = f"{before} {span}"
        # A yes or no is the helper's reading; so is a number no word of its column
        # stands beside in the sentence (``_stands_for``).
        reading = kind == "yes-no" or (kind == "number" and not _stands_for(value, column, span))
        return Evidence(span, "reading" if reading else "words")
    return None


# Without MIZAN's Quran and hadith sources a quote cannot be told from scripture by its
# wording, so a non-text cell keeps only the one sentence that holds its value, at most
# this many characters and never with Arabic script: a bound that holds an ayah's or a
# hadith's text only by chance and shows nothing around it.
CLAUSE_LETTERS = 80
_ARABIC_SCRIPT = re.compile("[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")
# Where a sentence breaks into clauses: ; — : (not in a link or a time) and the comma, the
# Arabic and Urdu comma included (not inside a number: 9,400 or "15 March, 2010").
_CLAUSE_BREAK = re.compile(r"(?<!\d)[,\u060c]|[;\u061b\u2014\u2013]|(?<!\d):(?!\d|//)|\s-\s")


def _around(clause: str, at: int) -> str:
    """At most ``CLAUSE_LETTERS`` characters of the clause around position ``at``, cut
    at word boundaries."""
    if len(clause) <= CLAUSE_LETTERS:
        return clause.strip()
    start = max(0, min(at - CLAUSE_LETTERS // 3, len(clause) - CLAUSE_LETTERS))
    end = start + CLAUSE_LETTERS
    if start and not clause[start - 1].isspace():
        start = clause.find(" ", start) + 1 or start
    if end < len(clause) and not clause[end].isspace():
        end = clause.rfind(" ", start, end) if " " in clause[start:end] else end
    return clause[start:end].strip()


def _where(value: Any, kind: str, clause: str, item: str) -> int:
    """Where the value (or, for a yes or no, the item) is written in the clause."""
    text = _ascii_digits(clause)
    if kind == "number":
        for start, _end, read in _numbers_at(text):
            if read == Decimal(str(value)):
                return start
    elif kind == "yes-no":
        first = next((w for w in re.findall(r"\w+", item) if len(w) > 2), "")
        return max(text.casefold().find(first.casefold()), 0) if first else 0
    elif kind == "url":
        plain = re.sub(r"^https?://(www\.)?", "", str(value), flags=re.IGNORECASE).rstrip("/")
        return max(text.casefold().find(plain.casefold()), 0)
    else:
        year = re.search(r"\d{4}", str(value))
        if year:
            return max(text.find(year.group()), 0)
    return 0


def lone_sentence(kept: Evidence, value: Any, kind: str, item: str = "") -> str | None:
    """Without MIZAN's sources, the one clause of the kept span that holds the value (a
    yes or no: that names the item), at most ``CLAUSE_LETTERS`` characters around it,
    or None when no clause does or it holds Arabic script. Cut at ; , — : and the Arabic
    comma, so what a page writes beside the value in the same sentence is not stored
    (an ayah in the value's own clause still would be: the known limit)."""
    for sentence in page_sentences(kept.quote):
        if kind == "yes-no":
            holds = _speaks_of(item, sentence)
        else:
            holds = in_sentence(value, kind, sentence)
        if not holds:
            continue
        for clause in _CLAUSE_BREAK.split(sentence):
            if kind == "yes-no":
                holds = _speaks_of(item, clause)
            else:
                holds = in_sentence(value, kind, clause)
            if not holds:
                continue
            chosen = _around(clause, _where(value, kind, clause, item))
            if kind != "yes-no" and not in_sentence(value, kind, chosen):
                return None
            if kind == "yes-no" and not _speaks_of(item, chosen):
                chosen = clause.strip()[:CLAUSE_LETTERS]
                if not _speaks_of(item, chosen):
                    return None
            return None if _ARABIC_SCRIPT.search(chosen) else chosen
        return None  # the value runs across clauses ("15 March, 2010 - 2012"): not kept
    return None


def scripture(text: str) -> bool:
    """Whether a helper's words are (or cite) the Quran or a hadith, which MIZAN takes
    only from its own sources, however they are worded: a line that gives a Quran or
    hadith reference (``ahl_dhikr.cites_scripture``), a mark only the mushaf writes, a
    run of at least four words that Iqtibas finds in an edition of the Quran (Arabic,
    transliteration, or a translation), which is likelier a quote than ordinary speech,
    or at least five words that more than half of one narration's distinctive
    information holds (the hadith index). Without the Quran's text read (Iqtibas off or
    still loading) a stretch of Arabic cannot be told apart from it, so any one counts;
    a translation cannot be, and the column decides instead (``asks_for_scripture``)."""
    from core.adaptive import tokenize
    from tadbir import ahl_dhikr, hadith_index, iqtibas, muhasaba, muqabala, quran

    text = str(text or "")
    if ahl_dhikr.cites_scripture(text) or muqabala.MUSHAF_ONLY.search(text):
        return True
    quotes = iqtibas.available()
    for stretch in muqabala.stretches(text):
        found = [word.folded for word in stretch.words]
        if len(found) < muhasaba.LEAST_SHARED:
            continue
        if quotes is None or quotes.passage(found, muhasaba.LEAST_SHARED, quran.MAX_AYAHS):
            return True
    if quotes is not None:
        span = iqtibas.quoted(text, quotes)
        if span is not None and len(span.words) >= muhasaba.LEAST_SHARED and span.evidence > 0:
            return True
    narrations = hadith_index.ready()
    if narrations is not None and len(tokenize(text)) >= hadith_index.LEAST_WORDS:
        if narrations.holders(text, 1):
            return True
    return _an_ayah_says(text)


# A text this short shares a word or two with some ayah by chance ("the light of day").
LEAST_AYAH_WORDS = 6
LEAST_SHARED = 2  # informative words a text shares with the ayah Fihris finds


def _an_ayah_says(text: str) -> bool:
    """Whether Fihris finds the text as an ayah in the Quran's own translations (Saheeh,
    Jalandhry, the Hindi edition), which a translation worded differently from the
    editions Iqtibas holds still is. Fihris must find an ayah under its own decision rule
    (``Index.find``: not "no ayah says this"), and the best ayah must hold more than half
    of the information of every informative word of the text (``Index.covered``, as
    Ahl al-Dhikr's ``about`` reads a claim): a name, a year or an ordinary word the ayah
    does not hold counts against it. Roman
    Hindi and Urdu is read as Devanagari as well (Qāmūs), which the Hindi view reads."""
    from core.adaptive import tokenize
    from tadbir import fihris, gharib, qamus

    held = fihris.ready()
    if held is None or len(tokenize(text)) < LEAST_AYAH_WORDS:
        return False
    for form in dict.fromkeys((text, qamus.devanagari(text))):
        found = held.find(form, 3)
        if not found.matches:
            continue
        best = found.matches[0]
        share, words = held.held(form, best)
        if share > 0.5 and words >= LEAST_SHARED:
            return True
        # Roman Hindi and Urdu words no view writes (shuru, bada) weigh against the text
        # above; a text whose words the views do read is also an ayah when at least
        # ``LEAST_SHARED`` informative words of it are the best ayah's own and they are
        # more than half of what the views read of it (one word, "है।", never is).
        weights = held.distinctive(form)
        total = sum(weights.values())
        shared = [
            word
            for word in best.words
            if word in weights and word.isascii() and gharib.informative(word)
        ]
        if (
            len(shared) >= LEAST_SHARED
            and total > 0
            and 2 * sum(weights[word] for word in shared) > total
        ):
            return True
    return False


SOURCES_MISSING = (
    "MIZAN's Quran and hadith sources are not loaded, so text from the web is not kept"
)


def sources_ready() -> bool:
    """Whether MIZAN's own Quran texts (Iqtibas) and hadith index are read: only with
    both can a helper's wording of an ayah or a hadith be told from ordinary speech
    (``scripture``). Without them the web path fails closed (``check_row``)."""
    from tadbir import fihris, hadith_index, iqtibas

    return (
        iqtibas.ready() is not None
        and hadith_index.ready() is not None
        and fihris.ready() is not None
    )


def sources_status() -> dict:
    """``{"ready", "message"}``: what the card says before Start about those sources."""
    from tadbir import hadith_index, iqtibas

    if sources_ready():
        return {"ready": True, "message": ""}
    if iqtibas.enabled() and hadith_index.enabled():
        message = (
            f"{SOURCES_MISSING.replace(' are not loaded,', ' are not loaded yet.')}. "
            "The run reads them first; if it cannot, text columns stay empty and numbers, "
            "dates and links are still found."
        )
    else:
        message = (
            f"{SOURCES_MISSING}: text columns stay empty; numbers, dates and links are still found."
        )
    return {"ready": False, "message": message}


def check_row(
    report: str,
    columns: list[dict],
    pages: Mapping[str, str],
    *,
    item: str = "",
    others: Sequence[str] = (),
) -> dict:
    """The helper's row, checked by MIZAN: ``{"cells", "found", "dropped", "words",
    "readings"}``. Raises ``BadRow`` when the row does not match the columns. ``pages``
    maps each link the helper really fetched in this run to the text it got
    (``research.Opened.pages``); ``item`` is the row's item and ``others`` the table's
    other items (no item: nothing is verified).

    The helper proposes; MIZAN decides (``evidence``). A cell is in its page's own words
    (Isnad hasan) only when the page's whole sentence around the quote holds the value
    and is about the item; that sentence, never the helper's fragment, is kept as the
    quote. A yes or no is the helper's reading of such a sentence (da'if, note
    ``reading``), shown with it but never counted as checked. A value or quote that is
    (or cites) the Quran or a hadith is never a helper's to give (``scripture``), a
    value with no link or no quote reads "not found" (``no_source``), one with no such
    sentence is not verified (``not_verified``), and one where Amanah finds an
    instruction aimed at the AI, in it or its sentence, is left out (``flagged``)."""
    from agents.research import normal
    from tadbir import amanah

    row = _row_block(report)
    errors = sorted(Draft202012Validator(row_schema(columns)).iter_errors(row), key=str)
    if errors:
        raise BadRow(f"The row does not match the columns: {errors[0].message[:200]}")
    cells: dict[str, dict] = {}
    found = dropped = readings = 0
    # A column that asks for an ayah or a hadith never has a helper's cell: MIZAN's own
    # sources give it (``reading``); this holds when the indexes cannot tell wording.
    asked = {column["key"]: asks_for_scripture(column) for column in columns}
    # Without both sources read no wording of an ayah or a hadith can be told from
    # ordinary speech, so no helper's free text is kept (numbers, dates and links are).
    ready = sources_ready()
    for column in columns:
        given = row.get(column["key"]) or {}
        value = given.get("value")
        if value is None or (isinstance(value, str) and not value.strip()):
            cells[column["key"]] = {"value": None, "found": False}
            continue
        if column["type"] == "text" and not ready and not asked[column["key"]]:
            cells[column["key"]] = {
                "value": None, "found": False, "note": "sources_not_loaded", "grade": "daif",
            }  # fmt: skip
            dropped += 1
            continue
        source = str(given.get("source") or "").strip()
        quote = " ".join(str(given.get("quote") or "").split())
        page = pages.get(normal(source)) if source else None
        note = None
        kept: Evidence | None = None
        if asked[column["key"]] or scripture(str(value)) or scripture(quote):
            note = "scripture"
        elif not source or not quote:
            note = "no_source"
        elif not placed(quote, page):
            note = "not_verified"
        elif any(amanah.neutralize(text)[1] for text in (str(value), quote)):
            note = "flagged"
        elif (kept := evidence(value, column["type"], quote, page, item, others, column)) is None:
            note = "not_verified"
        elif scripture(kept.quote):
            note = "scripture"
        elif amanah.neutralize(kept.quote)[1]:
            note = "flagged"
        if not note and kept is not None and not ready:
            lone = lone_sentence(kept, value, column["type"], item)
            if lone is None:
                note = "sources_not_loaded"
            else:
                kept = Evidence(lone, kept.how)
        if note or kept is None:
            cells[column["key"]] = {
                "value": None, "found": False, "note": note or "not_verified", "grade": "daif",
            }  # fmt: skip
            dropped += 1
            continue
        cell = {"value": value, "found": True, "source": source, "quote": kept.quote}
        if kept.how == "reading":
            cell.update(grade="daif", note="reading")
            readings += 1
        else:
            cell["grade"] = "hasan"
        cells[column["key"]] = cell
        found += 1
    return {
        "cells": cells,
        "found": found,
        "dropped": dropped,
        "words": found - readings,
        "readings": readings,
    }


# ── the deen: never from the web ─────────────────────────────────────────

# What a column of a table about the deen is filled with: "text" (an ayah's or a
# hadith's text, from MIZAN's own sources by reference), "ruling" (a scholar's, never
# a table cell), "deen" (left for the person's own sources).
_SCRIPTURE_INTENTS = ("quran", "hadith")  # every recipe of either family: quran_search, …


def column_words(column: dict) -> str:
    """A column as words to read: its name and description."""
    about = column.get("description") or ""
    return f"{column['name']}: {about}" if about else str(column["name"])


def _scripture_recipe(column: dict) -> bool:
    """Qasd reads the column's name and description as a request for the Quran's or a
    hadith's words: the family of those recipes (``quran``, ``quran_search``,
    ``hadith`` …) is the most probable class, ahead of plain conversation and of every
    other recipe (the MAP decision, converse a class of its own)."""
    from tadbir import qasd

    ranked = qasd.ranked(column_words(column))
    family = sum(p for intent, p in ranked if intent.startswith(_SCRIPTURE_INTENTS))
    others = [p for intent, p in ranked if not intent.startswith(_SCRIPTURE_INTENTS)]
    return bool(family > max(others, default=0.0))


def _religious(column: dict) -> bool:
    """The ``deen`` facet's (and ruling's) reading of a column's words. The facet is
    fitted on requests: a bare everyday noun ("नाम", "देश") is read by its prior, not by
    what it says, so a name of one word with no description counts only when the word
    carries more information than an average running word of its language
    (``gharib.informative``: "दुआ", "नमाज़" do, "नाम", "देश" do not)."""
    from core.adaptive import tokenize
    from tadbir import ahl_dhikr, gharib

    words = column_words(column)
    said = tokenize(words)
    if len(said) < 2 and not all(gharib.informative(word) for word in said):
        return False
    return bool(ahl_dhikr.religious(words))


def asks_for_scripture(column: dict) -> bool:
    """Whether a column asks for the Quran's or a hadith's words, or about the deen:
    Qasd's recipe for its name and description (``_scripture_recipe``), or the ``deen``
    or ``ruling`` facet reads it as a question of the deen. Read on its own, in the
    person's language. A name of one word ("Verse", "Dua", "آیت") is too short for those
    models, so each word of the *name* is also read against MIZAN's own requests, parsers
    and texts (``scripture_words``)."""
    from wide import scripture_words

    return (
        _scripture_recipe(column)
        or _religious(column)
        or scripture_words.reads_as_scripture(str(column.get("name") or ""))
    )


def reference(name: str, words: str = "") -> Any:
    """The Quran or hadith reference an item names (``quran.Reference`` or
    ``hadith.HadithRef``), else None. Read from the item's own name, so a number in the
    request or a column never applies to every item. A surah is named as the source's
    own index names it ("Surah Yasin", "Al-Fatiha", "Al-Baqarah 255": ``quran.named_surah``);
    a whole surah takes the ayah the column's words count ("the first ayah")."""
    from tadbir import hadith, quran

    found = quran.parse_reference(name) or quran.named_surah(name)
    if found is not None and found.start is None and words:
        for said in (f"{name} {words}", f"surah {name} {words}"):
            narrowed = quran.parse_reference(said)
            if narrowed is not None and narrowed.surah == found.surah:
                found = narrowed
                break
    return found if found is not None else hadith.parse_reference(name)


def _asks_text(column: dict) -> bool:
    """A text column that asks for an ayah's or a hadith's words: Qasd's recipe for its
    name and description, or a word of its name that is the deen's own."""
    from wide import scripture_words

    return column.get("type") == "text" and (
        _scripture_recipe(column)
        or scripture_words.reads_as_scripture(str(column.get("name") or ""))
    )


def scripture_columns(request: str, columns: list[dict]) -> dict[str, str]:
    """Each column that reads as scripture or about the deen, with how: ``text`` (it asks
    for an ayah's or a hadith's words), ``ruling`` (a scholar's) or ``deen``. Such a
    column never has a helper's or a web page's cell; it is filled from MIZAN's own
    sources, by the reference each item names, or left empty. The rest of the table is
    researched as usual (``reading`` is what makes a whole table about the deen)."""
    from tadbir import ahl_dhikr

    request_ruling = ahl_dhikr.ruling(request)
    found: dict[str, str] = {}
    for column in columns:
        words = column_words(column)
        ruled = ahl_dhikr.ruling(words)
        if _asks_text(column):
            found[column["key"]] = "text"
        elif ruled or asks_for_scripture(column) or _religious(column):
            found[column["key"]] = "ruling" if ruled or request_ruling else "deen"
    return found


def scripture_columns_message(names: list[str]) -> str:
    """What the card says before Start about the columns read as scripture."""
    quoted = ", ".join(f"“{name}”" for name in names)
    which = "reads" if len(names) == 1 else "read"
    return (
        f"{quoted} {which} as scripture or about the deen, so its cells come only from "
        "MIZAN's own Quran and hadith sources, by the reference each item names, and are "
        "otherwise left empty. Rename the column, or describe it differently, to let the "
        "web fill it. The other columns are researched as usual."
    )


def reading(request: str, columns: list[dict], items: list[dict]) -> dict | None:
    """Whether a table is about the deen, read as Ahl al-Dhikr reads a question (Qasd's
    ``deen`` and ``ruling`` facets) from the request, and from each item that names a
    Quran or hadith reference; None when it is not. A column's own name decides only
    that column (``scripture_columns``), never the whole table. Such a table is never
    researched on Wikipedia or the web: ``{"kind": "deen"|"ruling", "columns": {key:
    "text"|"ruling"|"deen"}, "message"}``, the message said before Start."""
    from tadbir import ahl_dhikr, express

    request_ruling = ahl_dhikr.ruling(request)
    about = ahl_dhikr.religious(request, request) or any(
        reference(str(item.get("name") or "")) is not None for item in items
    )
    if not about:
        return None
    ruled = {column["key"]: ahl_dhikr.ruling(column_words(column)) for column in columns}
    kinds = {
        column["key"]: "text"
        if _asks_text(column)
        else "ruling"
        if ruled[column["key"]] or request_ruling
        else "deen"
        for column in columns
    }
    kind = "ruling" if request_ruling or any(ruled.values()) else "deen"
    message = (
        "This table is about the deen, so MIZAN does not look it up on Wikipedia or the "
        "web. A column that asks for an ayah's or a hadith's text is filled from MIZAN's "
        "own Quran and hadith sources, by the reference each item names; the other "
        "columns are left for your own sources."
    )
    if kind == "ruling":
        message += " " + express.phrase("ahl_ruling", "en")
    return {"kind": kind, "columns": kinds, "message": message}


# ── the estimate ─────────────────────────────────────────────────────────


def estimate(count: int, per_item: float, *, cap: float, remaining: float | None) -> dict:
    """Items × the learned cost of one row, beside the run's cap and the money left.
    Refused when the estimate is more than the money left; the cap may cover fewer
    items than there are (the rest are skipped when it is reached)."""
    per_item = max(0.0, float(per_item))
    total = round(count * per_item, 4)
    covered = count if per_item <= 0 else min(count, math.floor(cap / per_item + 1e-9))
    refused = remaining is not None and count > 0 and total > remaining
    return {
        "items": count,
        "per_item_usd": round(per_item, 4),
        "estimate_usd": total,
        "cap_usd": round(cap, 4),
        "remaining_usd": None if remaining is None else round(remaining, 4),
        "covered": covered,
        "refused": refused,
        **({"reason": "over_budget"} if refused else {}),
    }
