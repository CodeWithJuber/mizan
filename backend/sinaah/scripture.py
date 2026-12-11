"""Quran and hadith in a file come only from MIZAN's sources, by reference.

``refuse_written`` refuses a deck or workbook whose own words hold a passage: letters
only the mushaf writes (``muqabala.MUSHAF_ONLY``), Arabic given under a Quran or
hadith reference (as Muhasaba reads a quote, ``muhasaba._cited_lines``), a run of at
least four consecutive words of the Quran's Arabic text, or a span that the Quran's
editions or the hadith books hold in any of their views, weighed as Iqtibas weighs a
quote (``quotes.py``: the Arabic with or without vowels, its transliteration, Saheeh
International's English, the Urdu and Hindi translations, the English of the six
books). Naming a passage is allowed there: by reference is the rule. ``gather``
fetches each slide's passage by its reference from ``tadbir/quran.py`` or
``tadbir/hadith.py``; the renderers write those words unchanged.

``refuse_in_image`` refuses an image prompt that holds a passage as above, names one
(a Quran reference anywhere in it, a surah by its name, a named ayah, a hadith
reference), is read by Fahm as a request for the Quran or a hadith (its family
decisive, with Iqtibas's weight, as ``fahm.understand`` reads a chat message), or is
read by Qasd's ``deen`` facet as about the deen: a generated picture never carries
scripture and never depicts the deen.

Both fail closed: without the sources (``sources``), or without the fitted cut-offs,
nothing is made; the person reads plain words and the reason goes to the log.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import re
import time
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from tadbir import hadith, iqtibas, muqabala, quran

from . import quotes as quoted
from .spec import Deck, SpecError

logger = logging.getLogger(__name__)

# Consecutive words a stretch of Arabic must share with the Quran's text to be
# read as a quote of it (Muhasaba's ``LEAST_SHARED``).
LEAST_SHARED = 4
# How long a request waits for the sources while they are first read; a read in
# progress goes on in the background.
WAIT_SECONDS = 20.0
# After the sources could not be read, how long before they are tried again.
RETRY_SECONDS = 120.0
HADITH_SECONDS = 600.0  # the six books are downloaded once (about 15 MB)

_HOW = (
    "Quran and hadith text in a file comes only from MIZAN's sources: give the "
    'reference instead (quran: "112:1" or hadith: "Bukhari 1") and MIZAN inserts '
    "the words exactly."
)
_UNCHECKED = (
    "MIZAN could not read its Quran and hadith sources just now, so it cannot check "
    "this for scripture and makes nothing. Try again in a few minutes."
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


# ── the sources ──────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Sources:
    """What the check reads: the Quran's editions (Iqtibas) and every view of them
    and of the six hadith books (``quotes.Holdings``)."""

    quran: iqtibas.Quotes
    texts: quoted.Holdings


def switched_on() -> tuple[bool, str]:
    if not iqtibas.enabled():
        return False, "MIZAN_IQTIBAS is off, so the Quran editions are not read"
    if os.getenv("MIZAN_HADITH_INDEX", "on").strip().lower() == "off":
        return False, "MIZAN_HADITH_INDEX is off, so the hadith books are not read"
    return True, ""


def _unavailable(reason: str) -> None:
    """The administrator's reason, in the log; the person reads ``_UNCHECKED``."""
    logger.warning("finished files: the scripture check cannot run: %s", reason)


async def read_sources() -> Sources | None:
    """Read the editions and the hadith books (downloading them once, as Iqtibas
    and the hadith index do) and build their views; None, logged, when one cannot
    be had."""
    from tadbir import hadith_index

    on, why = switched_on()
    if not on:
        _unavailable(why)
        return None
    if quoted.cutoffs() is None:
        _unavailable(f"the fitted cut-offs cannot be read ({quoted.FITTED.name})")
        return None
    editions = iqtibas.ready() or await asyncio.to_thread(iqtibas.load)
    if editions is None:
        await iqtibas.warm()
        editions = iqtibas.ready()
    if editions is None:
        _unavailable("the Quran editions are not downloaded and could not be fetched")
        return None
    try:
        books = await asyncio.wait_for(hadith_index.index(), HADITH_SECONDS)
    except (OSError, ValueError, TimeoutError, httpx.HTTPError) as exc:
        _unavailable(f"the hadith books could not be read ({type(exc).__name__})")
        return None
    texts = await asyncio.to_thread(quoted.holdings, editions, books.docs)
    return Sources(editions, texts)


_built: Sources | None = None
_reading: asyncio.Task[Sources | None] | None = None
_failed_at = -math.inf


async def sources() -> Sources | None:
    """The sources once read; a request waits at most ``WAIT_SECONDS`` for a read
    in progress (which goes on), and a failed read is tried again only after
    ``RETRY_SECONDS``."""
    global _built, _reading, _failed_at
    if _built is not None:
        return _built
    loop = asyncio.get_running_loop()
    if _reading is None or _reading.done() or _reading.get_loop() is not loop:
        if time.monotonic() - _failed_at < RETRY_SECONDS:
            _unavailable("the last read failed; it is tried again shortly")
            return None
        _reading = loop.create_task(read_sources())
    try:
        found = await asyncio.wait_for(asyncio.shield(_reading), WAIT_SECONDS)
    except TimeoutError:
        _unavailable("the sources are still being read")
        return None
    if found is None:
        _failed_at = time.monotonic()
    else:
        _built = found
    return found


async def warm() -> None:
    """Read the sources in the background at startup, so the first file does not
    wait; best effort."""
    global _built
    if _built is not None or not switched_on()[0]:
        return
    try:
        _built = await read_sources()
    except Exception as exc:  # a warm-up never stops the server; a request reads again
        _unavailable(f"reading them at startup failed ({type(exc).__name__})")


async def _checked() -> Sources:
    found = await sources()
    if found is None:
        raise SourceUnavailable("scripture_check_unavailable", _UNCHECKED)
    return found


# ── what a file's words hold ─────────────────────────────────────────────


def _written(lines: list[str], found: Sources, cutoffs: dict[str, float]) -> str | None:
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
    if found.quran.mushaf:
        for stretch in muqabala.stretches(text):
            folded = [word.folded for word in stretch.words]
            if len(folded) >= LEAST_SHARED and found.quran.runs(folded, LEAST_SHARED):
                return "its Arabic is the Quran's own words"
    return _quoted(lines, found, cutoffs)


def _quoted(lines: list[str], found: Sources, cutoffs: dict[str, float]) -> str | None:
    for line in dict.fromkeys(lines):  # a line written twice is read once
        best = found.texts.strongest(line, cutoffs)
        for kind in ("quran", "hadith"):
            span = best.get(kind)
            if span is not None and span.evidence >= cutoffs[kind]:
                return span.says()
    return None


class Written(Protocol):
    """A spec whose own words can be read part by part (a deck, a workbook)."""

    def texts(self) -> list[tuple[str, list[str]]]: ...


def _cutoffs() -> dict[str, float]:
    found = quoted.cutoffs()
    if found is None:
        _unavailable(f"the fitted cut-offs cannot be read ({quoted.FITTED.name})")
        raise SourceUnavailable("scripture_check_unavailable", _UNCHECKED)
    return found


def _refuse_written(spec: Written, found: Sources) -> None:
    cutoffs = _cutoffs()
    for where, lines in spec.texts():
        why = _written(lines, found, cutoffs)
        if why is not None:
            raise SpecError("scripture_written", f"The {where} was not made: {why}. {_HOW}")


async def refuse_written(spec: Written) -> None:
    """Raise ``SpecError("scripture_written")`` when the model wrote a passage, and
    ``SourceUnavailable("scripture_check_unavailable")`` when that cannot be read."""
    found = await _checked()
    await asyncio.to_thread(_refuse_written, spec, found)


# ── what an image prompt asks for ────────────────────────────────────────

_NOT_IN_IMAGES = (
    "MIZAN never puts Quran or hadith text into a generated image, where no one could "
    "check it against the source. Put the passage in a slide deck or a Writing document "
    "by its reference, and MIZAN inserts the words exactly."
)
_NOT_THE_DEEN = (
    "MIZAN does not draw pictures about the deen: no scripture, and no picture of Allah, "
    "the prophets (peace be upon them), the angels or the companions. This is broad on "
    "purpose, so some harmless requests are refused too. Ask for the picture without "
    "that subject (a geometric pattern, a building, a landscape, an object), and put a "
    "passage in a slide deck or a Writing document by its reference, where MIZAN "
    "inserts the words exactly."
)
# A Quran reference is read anywhere in a prompt when a word says it is one.
_CUE = re.compile(
    quran._SURAH_WORD + "|" + quran._AYAH_WORD + r"|\bqur'?an\b|قرآن|क़ुरआन|कुरान",
    re.IGNORECASE,
)
# A surah as the surah index writes its name: the Arabic article joined to it
# ("Al-Fatihah", "An-Nas", "Ya-Sin"), the prefixes read from the index itself.
_ARTICLES = sorted(
    {name.split("-")[0] for name, _arabic, _count in quran.SURAHS if "-" in name},
    key=lambda article: -len(article),
)
_NAMED = re.compile(
    r"\b(?:" + "|".join(_ARTICLES) + r")-[A-Za-z'’]+(?:-[A-Za-z'’]+)?", re.IGNORECASE
)


def _place(reference: quran.Reference) -> str:
    if reference.start is None:
        return f"surah {reference.surah}"
    span = (
        f"{reference.start}"
        if reference.end in (None, reference.start)
        else f"{reference.start}-{reference.end}"
    )
    return f"{reference.surah}:{span}"


def _named(text: str) -> str | None:
    """The passage the prompt names, or None."""
    if (ayah := quran.parse_reference(text)) is not None:
        return f"it names a Quran passage (Quran {_place(ayah)})"
    if _CUE.search(text):
        for match in quran._NUMERIC.finditer(text):
            reference = quran._validated(int(match[1]), int(match[2]), int(match[3] or match[2]))
            if reference is not None:
                return f"it names a Quran passage (Quran {_place(reference)})"
    for match in _NAMED.finditer(text):
        number = quran.surah_number(match.group())
        if number is not None:
            return f"it names a Quran passage (Quran surah {number}, {quran.SURAHS[number - 1][0]})"
    if (said := hadith.parse_reference(text)) is not None:
        return f"it names a hadith ({said.collection} {said.number})"
    return None


def _asked(text: str, found: Sources) -> str | None:
    """The kind of scripture Fahm reads the prompt as a request for, when that
    family is decisive (more probable than every other reading together, and more
    than before the words were read), with Iqtibas's weight on the Quran family."""
    from tadbir import fahm, qasd

    ranked = qasd.ranked(text)
    span = iqtibas.quoted(text, found.quran)
    rate = float(iqtibas.fitted().get("b") or 0.0)
    factor = math.exp(max(min(rate * span.weight, 700.0), -700.0)) if span and rate > 0 else 1.0
    family = set(fahm.FAMILIES["quran"])
    weighed = [(intent, p * factor if intent in family else p) for intent, p in ranked]
    total = sum(p for _intent, p in weighed) or 1.0
    prior = qasd.prior()
    for kind in ("quran", "hadith"):
        members = set(fahm.FAMILIES[kind])
        mass = sum(p for intent, p in weighed if intent in members) / total
        before = sum(p for intent, p in prior.items() if intent in members)
        if mass > 0.5 and mass > before:
            return "it asks for a Quran passage" if kind == "quran" else "it asks for a hadith"
    return None


def _image_reason(text: str, found: Sources, cutoffs: dict[str, float]) -> tuple[str, str] | None:
    """(code, why) when the prompt part may not be drawn, else None. A passage the
    words hold or name is said first; a prompt about the deen is said in those words
    even when Fahm also reads it as asking for a passage (a mosque at prayer time is
    not a request for an ayah), and either way it is not drawn."""
    why = (
        _written(text.splitlines(), found, cutoffs)
        or _quoted([text], found, cutoffs)
        or _named(text)
    )
    if why is not None:
        return "scripture_in_image", why
    from tadbir import qasd

    asked = _asked(text, found)
    if qasd.facet("deen", text):
        return "deen_in_image", "MIZAN reads it as about the deen"
    if asked is not None:
        return "scripture_in_image", asked
    return None


def _refuse_in_image(spec: Written, found: Sources) -> None:
    cutoffs = _cutoffs()
    for where, lines in spec.texts():
        text = "\n".join(lines)
        reason = _image_reason(text, found, cutoffs)
        if reason is None:
            continue
        code, why = reason
        tail = _NOT_IN_IMAGES if code == "scripture_in_image" else _NOT_THE_DEEN
        raise SpecError(code, f"The {where} was refused: {why}. {tail}")


async def refuse_in_image(spec: Written) -> None:
    """Raise ``SpecError("scripture_in_image")`` when an image prompt holds or names
    a Quran or hadith passage or asks for one, ``SpecError("deen_in_image")`` when it
    is about the deen, and ``SourceUnavailable("scripture_check_unavailable")`` when
    the sources cannot be read."""
    found = await _checked()
    await asyncio.to_thread(_refuse_in_image, spec, found)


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
