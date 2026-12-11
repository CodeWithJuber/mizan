"""Quran and hadith in a file come only from MIZAN's sources, by reference.

``refuse_written`` refuses a spec whose own text holds such a passage: letters
only the mushaf writes (``muqabala.MUSHAF_ONLY``), Arabic given under a Quran or
hadith reference (as Muhasaba reads a quote, ``muhasaba._cited_lines``), or a run
of at least four consecutive words the Quran's text holds once Iqtibas has read
the editions (``Quotes.passage``). ``gather`` fetches each slide's passage by its
reference from ``tadbir/quran.py`` or ``tadbir/hadith.py``; the renderers write
those words unchanged and never check them again. ``refuse_in_image`` refuses an
image prompt that holds such a passage or names one: a generated picture never
carries Quran or hadith text.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from tadbir import hadith, iqtibas, muqabala, quran

from .spec import Deck, SpecError

# Consecutive words a stretch of Arabic must share with the Quran's text to be
# read as a quote of it (Muhasaba's ``LEAST_SHARED``).
LEAST_SHARED = 4

_HOW = (
    "Quran and hadith text in a file comes only from MIZAN's sources: give the "
    'reference instead (quran: "112:1" or hadith: "Bukhari 1") and MIZAN inserts '
    "the words exactly."
)


class SourceUnavailable(RuntimeError):
    """The source of a passage the spec names could not be read; no file is made."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Passage:
    """A passage as its source gives it: Arabic lines, translations, where from."""

    kind: str  # "quran" or "hadith"
    label: str  # "Quran 112:1", "Sahih al-Bukhari 1"
    arabic: list[str]
    translation: list[str]
    cite: str  # translation, source and a place to read it
    notes: list[str] = field(default_factory=list)


def _index() -> iqtibas.Quotes | None:
    quotes = iqtibas.available()
    return quotes if quotes is not None and quotes.mushaf else None


def _written(lines: list[str], index: iqtibas.Quotes | None) -> str | None:
    """Why these lines hold a Quran or hadith passage, or None."""
    text = "\n".join(lines)
    if muqabala.MUSHAF_ONLY.search(text):
        return "it is written in the mushaf's script"
    cited = False
    for line in lines:
        if quran.parse_reference(line) or hadith.parse_reference(line):
            cited = True
        elif cited and muqabala.fold_arabic(line):
            return "it gives Arabic under a Quran or hadith reference"
    if index is not None:
        for stretch in muqabala.stretches(text):
            found = [word.folded for word in stretch.words]
            if len(found) >= LEAST_SHARED and index.runs(found, LEAST_SHARED):
                return "its Arabic is the Quran's own words"
    return None


class Written(Protocol):
    """A spec whose own words can be read part by part (a deck, a workbook)."""

    def texts(self) -> list[tuple[str, list[str]]]: ...


def refuse_written(spec: Written) -> None:
    """Raise ``SpecError("scripture_written")`` when the model wrote a passage."""
    index = _index()
    for where, lines in spec.texts():
        why = _written(lines, index)
        if why is not None:
            raise SpecError("scripture_written", f"The {where} was not made: {why}. {_HOW}")


_NOT_IN_IMAGES = (
    "MIZAN never puts Quran or hadith text into a generated image, where no one could "
    "check it against the source. Put the passage in a slide deck or a Writing document "
    "by its reference, and MIZAN inserts the words exactly."
)


def refuse_in_image(spec: Written) -> None:
    """Raise ``SpecError("scripture_in_image")`` when an image prompt holds a Quran or
    hadith passage (as ``refuse_written`` reads one) or names one to be drawn."""
    index = _index()
    for where, lines in spec.texts():
        why = _written(lines, index)
        text = "\n".join(lines)
        if why is None and (ayah := quran.parse_reference(text)) is not None:
            place = f"{ayah.surah}:{ayah.start}" if ayah.start else f"surah {ayah.surah}"
            why = f"it names a Quran passage (Quran {place})"
        elif why is None and (said := hadith.parse_reference(text)) is not None:
            why = f"it names a hadith ({said.collection} {said.number})"
        if why is not None:
            raise SpecError(
                "scripture_in_image", f"The {where} was refused: {why}. {_NOT_IN_IMAGES}"
            )


async def _quran(reference_text: str) -> Passage:
    reference = quran.parse_reference(reference_text)
    if reference is None:
        raise SpecError("not_a_reference", f"{reference_text!r} is not a Quran reference.")
    try:
        data = await quran.fetch(reference, "en")
    except quran.QuranUnavailable as exc:
        raise SourceUnavailable("quran_unavailable", str(exc)) from None
    first, last = data["shown"]
    span = f"{first}" if first == last else f"{first}-{last}"
    label = f"Quran {data['surah']}:{span}"
    ayahs = data["ayahs"]
    notes = []
    if data.get("requested", 0) > len(ayahs):
        notes.append(f"Ayahs {span} of the {data['requested']} asked for.")
    cite = " · ".join(
        part
        for part in (
            f"{data['surah_name']} ({data['surah_arabic']})",
            data.get("translation") or "",
            str(data.get("source") or ""),
            f"quran.com/{data['surah']}/{first}",
        )
        if part
    )
    return Passage(
        kind="quran",
        label=label,
        arabic=[f"{item['arabic']} ﴿{item['number']}﴾" for item in ayahs],
        translation=[
            f"({item['number']}) {item['translation']}" for item in ayahs if item["translation"]
        ],
        cite=cite,
        notes=notes,
    )


async def _hadith(reference_text: str) -> Passage:
    reference = hadith.parse_reference(reference_text)
    if reference is None:
        raise SpecError("not_a_reference", f"{reference_text!r} is not a hadith reference.")
    try:
        data = await hadith.fetch(reference, "en")
    except hadith.HadithNotFound as exc:
        raise SpecError("hadith_not_found", str(exc)) from None
    except hadith.HadithUnavailable as exc:
        raise SourceUnavailable("hadith_unavailable", str(exc)) from None
    grades = ", ".join(
        f"{grade['grade']} ({grade['name']})" if grade.get("name") else grade["grade"]
        for grade in data.get("grades") or []
        if grade.get("grade")
    )
    cite = " · ".join(
        part
        for part in (
            f"Grade: {grades}" if grades else "",
            str(data.get("source") or ""),
            str(data.get("link") or ""),
        )
        if part
    )
    return Passage(
        kind="hadith",
        label=str(data["reference"]),
        arabic=[str(data["arabic"])],
        translation=[str(data["translation"])] if data.get("translation") else [],
        cite=cite,
        notes=["Shortened by the source."] if data.get("clipped") else [],
    )


async def gather(deck: Deck) -> dict[int, Passage]:
    """Each slide's passage (by its index in ``deck.slides``), from its source."""
    found: dict[int, Passage] = {}
    for index, slide in enumerate(deck.slides):
        if slide.quran is not None:
            found[index] = await _quran(slide.quran)
        elif slide.hadith is not None:
            found[index] = await _hadith(slide.hadith)
    return found
