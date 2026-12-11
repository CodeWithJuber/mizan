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
from collections.abc import Mapping
from typing import Any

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
QUOTE_KEPT = 300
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


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")[:40] or "column"


def check_columns(raw: Any) -> list[dict]:
    """1-12 columns, each a name (1-60 characters), a type and a one-line description;
    keyed by its name (``Founders`` → ``founders``). Raises ``Invalid``."""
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
        key = _key(name)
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


def on_page(quote: str, page: str | None) -> bool:
    """Whether the quoted sentence is in the text of the page the helper fetched."""
    return bool(page) and folded(quote) in folded(page or "")


def scripture(text: str) -> bool:
    """Whether a helper's words are (or cite) the Quran or a hadith, which MIZAN takes
    only from its own sources: a line that gives a Quran or hadith reference
    (``ahl_dhikr.cites_scripture``), a mark only the mushaf writes, or a stretch of at
    least four Arabic words in which Iqtibas finds a run of the Quran's words, altered
    or not. Without the Quran's text read (Iqtibas off or still loading) such a stretch
    cannot be told apart from it, so any one counts."""
    from tadbir import ahl_dhikr, iqtibas, muhasaba, muqabala, quran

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
    return False


def check_row(report: str, columns: list[dict], pages: Mapping[str, str]) -> dict:
    """The helper's row, checked: ``{"cells", "found", "dropped"}``. Raises ``BadRow``
    when the row does not match the columns. ``pages`` maps each link the helper really
    fetched in this run to the text it got (``research.Opened.pages``). A cell is found
    only when its quoted sentence is in that page's text; a value or quote that is (or
    cites) the Quran or a hadith is never a helper's to give (``scripture``), a value
    with no link or no quote reads "not found" (``no_source``), one whose quote is on no
    page the helper fetched is not verified (``not_verified``), and one where Amanah
    finds an instruction aimed at the AI is left out (``flagged``). Each cell that held
    a value carries its Isnad grade: hasan when its page says it, da'if otherwise."""
    from agents.research import normal
    from tadbir import amanah

    row = _row_block(report)
    errors = sorted(Draft202012Validator(row_schema(columns)).iter_errors(row), key=str)
    if errors:
        raise BadRow(f"The row does not match the columns: {errors[0].message[:200]}")
    cells: dict[str, dict] = {}
    found = dropped = 0
    for column in columns:
        given = row.get(column["key"]) or {}
        value = given.get("value")
        if value is None or (isinstance(value, str) and not value.strip()):
            cells[column["key"]] = {"value": None, "found": False}
            continue
        source = str(given.get("source") or "").strip()
        quote = " ".join(str(given.get("quote") or "").split())
        note = None
        if scripture(str(value)) or scripture(quote):
            note = "scripture"
        elif not source or not quote:
            note = "no_source"
        elif not on_page(quote, pages.get(normal(source))):
            note = "not_verified"
        elif any(amanah.neutralize(text)[1] for text in (str(value), quote)):
            note = "flagged"
        if note:
            cells[column["key"]] = {"value": None, "found": False, "note": note, "grade": "daif"}
            dropped += 1
            continue
        cells[column["key"]] = {
            "value": value,
            "found": True,
            "source": source,
            "quote": quote[:QUOTE_KEPT],
            "grade": "hasan",
        }
        found += 1
    return {"cells": cells, "found": found, "dropped": dropped}


# ── the deen: never from the web ─────────────────────────────────────────

# What a column of a table about the deen is filled with: "text" (an ayah's or a
# hadith's text, from MIZAN's own sources by reference), "ruling" (a scholar's, never
# a table cell), "deen" (left for the person's own sources).
_SCRIPTURE_INTENTS = ("quran", "hadith")


def column_words(column: dict) -> str:
    """A column as words to read: its name and description."""
    about = column.get("description") or ""
    return f"{column['name']}: {about}" if about else str(column["name"])


def _asks_for_text(column: dict) -> bool:
    """A text column asks for an ayah's or a hadith's text when, of the requests Qasd
    knows other than plain conversation, the Quran or hadith recipe is the most
    probable reading of its name and description."""
    from tadbir import qasd

    if column.get("type") != "text":
        return False
    for intent, _probability in qasd.ranked(column_words(column)):
        if intent != "converse":
            return intent in _SCRIPTURE_INTENTS
    return False


def reference(name: str, words: str = "") -> Any:
    """The Quran or hadith reference an item names (``quran.Reference`` or
    ``hadith.HadithRef``), else None. Read from the item's own name, so a number in the
    request or a column never applies to every item; a whole surah takes the ayah the
    column's words count ("the first ayah")."""
    from tadbir import hadith, quran

    found = quran.parse_reference(name)
    if found is not None and found.start is None and words:
        narrowed = quran.parse_reference(f"{name} {words}")
        if narrowed is not None and narrowed.surah == found.surah:
            found = narrowed
    return found if found is not None else hadith.parse_reference(name)


def reading(request: str, columns: list[dict], items: list[dict]) -> dict | None:
    """Whether a table is about the deen, read as Ahl al-Dhikr reads a question (Qasd's
    ``deen`` and ``ruling`` facets), from the request, each column and each item (one
    that names a Quran or hadith reference); None when it is not. Such a table is never
    researched on Wikipedia or the web: ``{"kind": "deen"|"ruling", "columns": {key:
    "text"|"ruling"|"deen"}, "message"}``, the message said before Start."""
    from tadbir import ahl_dhikr, express

    asked = {column["key"]: _asks_for_text(column) for column in columns}
    ruled = {column["key"]: ahl_dhikr.ruling(column_words(column)) for column in columns}
    religious = {column["key"]: ahl_dhikr.religious(column_words(column)) for column in columns}
    request_ruling = ahl_dhikr.ruling(request)
    about = (
        ahl_dhikr.religious(request, request)
        or any(asked.values())
        or any(religious.values())
        or any(reference(str(item.get("name") or "")) is not None for item in items)
    )
    if not about:
        return None
    kinds = {
        key: "text" if asked[key] else "ruling" if ruled[key] or request_ruling else "deen"
        for key in asked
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
