"""The typed specs the model fills (docs/files.md). Fields only, never code:
every model forbids other keys, every list and string is bounded, every number
is finite, and text holds no control characters."""

from __future__ import annotations

import re
import unicodedata
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    field_validator,
    model_validator,
)

# C0 controls other than tab and newline, DEL, C1 controls and lone surrogates
# cannot be written into an Office file or a page as text.
_UNWRITABLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]")


# Characters a reader does not see (format characters, joiners, variation selectors, tags)
# that can split a name so no word list reads it: "Al\u200blah" is Allah.
_IGNORABLE = frozenset(
    [0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x3164, 0xFFA0]
    + list(range(0x180B, 0x1810))
    + list(range(0xFE00, 0xFE10))
    + list(range(0xE0000, 0xE1000))
)


def plain(text: str) -> str:
    """``text`` in NFKC without any invisible character (every format character and the
    default-ignorable code points): what a picture check reads, so a name cannot be cut
    in two by a character nobody sees."""
    folded = unicodedata.normalize("NFKC", text)
    return "".join(
        c for c in folded if ord(c) not in _IGNORABLE and unicodedata.category(c) != "Cf"
    )


class SpecError(ValueError):
    """A spec MIZAN will not render, with a typed code for the API and the tool."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _writable(value: str) -> str:
    if _UNWRITABLE.search(value):
        raise ValueError("text holds a control character")
    return value


Short = Annotated[str, Field(max_length=120), AfterValidator(_writable)]
Line = Annotated[str, Field(max_length=300), AfterValidator(_writable)]
Notes = Annotated[str, Field(max_length=3000), AfterValidator(_writable)]
Title = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_writable)]
Number = Annotated[float, Field(allow_inf_nan=False)]


class _Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Series(_Spec):
    name: Annotated[str, Field(min_length=1, max_length=80), AfterValidator(_writable)]
    values: list[Number] = Field(min_length=1, max_length=50)


class Chart(_Spec):
    """A native chart: one value per category in every series, as given."""

    kind: Literal["bar", "column", "line", "pie"]
    title: Short = ""
    categories: list[Annotated[str, Field(min_length=1, max_length=60)]] = Field(
        min_length=1, max_length=50
    )
    series: list[Series] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def _matched(self) -> Chart:
        for one in self.series:
            if len(one.values) != len(self.categories):
                raise ValueError(f"series {one.name!r} needs one value per category")
        for name in self.categories:
            _writable(name)
        if self.kind == "pie" and len(self.series) != 1:
            raise ValueError("a pie chart has one series")
        return self


class ImageSlot(_Spec):
    """One of the person's own kept images (a chat image or one MIZAN made), by id."""

    sha: str = Field(pattern=r"^[0-9a-f]{64}$")
    alt: Line = ""


class Slide(_Spec):
    title: Title
    bullets: list[Line] = Field(default_factory=list, max_length=12)
    notes: Notes = ""
    chart: Chart | None = None
    image: ImageSlot | None = None
    # A passage by reference only: MIZAN inserts its words from the source.
    quran: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    hadith: Annotated[str, Field(min_length=1, max_length=60)] | None = None

    @model_validator(mode="after")
    def _one_visual(self) -> Slide:
        shown = [self.chart, self.image, self.quran, self.hadith]
        if sum(item is not None for item in shown) > 1:
            raise ValueError("a slide shows at most one chart, image or passage")
        return self


class Deck(_Spec):
    title: Title
    subtitle: Line = ""
    lang: str = Field(default="en", pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
    slides: list[Slide] = Field(min_length=1, max_length=40)

    def texts(self) -> list[tuple[str, list[str]]]:
        """Each part of the deck the model wrote, as lines in reading order."""
        parts: list[tuple[str, list[str]]] = [("title", [self.title, self.subtitle])]
        for number, slide in enumerate(self.slides, start=1):
            lines = [slide.title, *slide.bullets, *slide.notes.splitlines()]
            if slide.chart is not None:
                chart = slide.chart
                lines += [chart.title, *chart.categories, *(one.name for one in chart.series)]
            if slide.image is not None:
                lines.append(slide.image.alt)
            parts.append((f"slide {number}", [line for line in lines if line]))
        return parts


# ── spreadsheets ──────────────────────────────────────────────────────────

# Excel's own rule for a sheet's name: at most 31 characters, none of these.
_SHEET_FORBIDDEN = frozenset("[]:*?/\\")
CellText = Annotated[str, Field(max_length=1000), AfterValidator(_writable)]
Header = Annotated[str, Field(min_length=1, max_length=120), AfterValidator(_writable)]
MAX_CELLS = 100_000
MAX_PROMPT = 1_000


def _sheet_name(value: str) -> str:
    _writable(value)
    if (
        not 1 <= len(value) <= 31
        or _SHEET_FORBIDDEN & set(value)
        or value.startswith("'")
        or value.endswith("'")
        or value.casefold() == "history"
    ):
        raise ValueError(
            "a sheet name has 1-31 characters, none of [ ] : * ? / \\, and does not start "
            "or end with an apostrophe"
        )
    return value


class Formula(_Spec):
    """A formula from the allow-list (``formulas.py``); written into the file as
    MIZAN re-spells its parsed tree, never as the model's text."""

    formula: Annotated[str, Field(min_length=1, max_length=301), AfterValidator(_writable)]
    _tree: tuple = PrivateAttr(default=())

    @model_validator(mode="after")
    def _allowed(self) -> Formula:
        from .formulas import FormulaError, parse

        try:
            self._tree = parse(self.formula)
        except FormulaError as exc:
            raise ValueError(f"formula {self.formula[:60]!r}: {exc.message}") from None
        return self

    @property
    def tree(self) -> tuple:
        return self._tree


# A cell: a number exactly as computed, a logical, text (written as text whatever
# its first character), an allowed formula, or empty.
Cell = Annotated[bool | Number | CellText | Formula | None, Field(union_mode="smart")]


class SheetChart(_Spec):
    """A native chart of the sheet's own cells, named by their column headers."""

    kind: Literal["bar", "column", "line", "pie"]
    title: Short = ""
    categories: Header
    series: list[Header] = Field(min_length=1, max_length=6)
    rows: int | None = Field(default=None, ge=1, le=2000)  # the first n rows; all if unset


class Sheet(_Spec):
    name: Annotated[str, AfterValidator(_sheet_name)]
    columns: list[Header] = Field(min_length=1, max_length=50)
    rows: list[list[Cell]] = Field(default_factory=list, max_length=2000)
    chart: SheetChart | None = None

    @model_validator(mode="after")
    def _fits(self) -> Sheet:
        for number, row in enumerate(self.rows, start=2):
            if len(row) > len(self.columns):
                raise ValueError(f"row {number} has more cells than the sheet has columns")
        if len({name.casefold() for name in self.columns}) != len(self.columns):
            raise ValueError("two columns share a header")
        if self.chart is not None:
            for name in [self.chart.categories, *self.chart.series]:
                if name not in self.columns:
                    raise ValueError(f"the chart names {name!r}, which is not a column header")
            if self.chart.kind == "pie" and len(self.chart.series) != 1:
                raise ValueError("a pie chart has one series")
        return self


class Workbook(_Spec):
    title: Title
    lang: str = Field(default="en", pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
    sheets: list[Sheet] = Field(min_length=1, max_length=10)

    @model_validator(mode="before")
    @classmethod
    def _not_too_many_cells(cls, data: object) -> object:
        # Counted before any cell is validated, so a huge body costs one pass.
        if isinstance(data, dict) and isinstance(data.get("sheets"), list):
            total = 0
            for sheet in data["sheets"]:
                rows = sheet.get("rows") if isinstance(sheet, dict) else None
                if isinstance(rows, list):
                    total += sum(len(row) if isinstance(row, list) else 1 for row in rows)
            if total > MAX_CELLS:
                raise ValueError(f"a workbook holds at most {MAX_CELLS:,} cells, not {total:,}")
        return data

    @model_validator(mode="after")
    def _named_once(self) -> Workbook:
        names = [sheet.name.casefold() for sheet in self.sheets]
        if len(set(names)) != len(names):
            raise ValueError("two sheets share a name")
        return self

    def texts(self) -> list[tuple[str, list[str]]]:
        """Each part of the workbook the model wrote, as lines in reading order."""
        parts: list[tuple[str, list[str]]] = [("title", [self.title])]
        for sheet in self.sheets:
            lines = [sheet.name, *sheet.columns]
            for row in sheet.rows:
                lines += [value for value in row if isinstance(value, str) and value]
                lines += [value.formula for value in row if isinstance(value, Formula)]
            if sheet.chart is not None:
                lines.append(sheet.chart.title)
            parts.append((f"sheet {sheet.name}", [line for line in lines if line]))
        return parts


# ── images ────────────────────────────────────────────────────────────────


class ImageSpec(_Spec):
    """A picture an image provider draws (``images.py``): what to draw, in words."""

    title: Title
    prompt: Annotated[str, Field(min_length=3), AfterValidator(_writable)]

    @field_validator("title", "prompt", mode="before")
    @classmethod
    def _seen(cls, value):
        """Invisible characters are dropped before anything reads the text."""
        return plain(value) if isinstance(value, str) else value

    @field_validator("prompt")
    @classmethod
    def _short(cls, value: str) -> str:
        if len(value) > MAX_PROMPT:
            raise ValueError(
                f"a picture prompt is at most {MAX_PROMPT:,} characters (this one has "
                f"{len(value):,}): an image model does not need more, so say it shorter"
            )
        return value

    def texts(self) -> list[tuple[str, list[str]]]:
        return [("image title", [self.title]), ("image prompt", self.prompt.splitlines())]
