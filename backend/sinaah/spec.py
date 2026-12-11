"""The typed specs the model fills (docs/files.md). Fields only, never code:
every model forbids other keys, every list and string is bounded, every number
is finite, and text holds no control characters."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

# C0 controls other than tab and newline, DEL, C1 controls and lone surrogates
# cannot be written into an Office file or a page as text.
_UNWRITABLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]")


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
