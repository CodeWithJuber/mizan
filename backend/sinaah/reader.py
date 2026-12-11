"""Reading a picture request by evidence: is its subject a person, an animal or a god?

The owner's rule (11 Dec 2026; Bukhari 5950, 2225, 3225, 3322): MIZAN makes no picture of
anything with a ruh. Word lists did not read requests well enough (``figures.py``, measured
in docs/files.md), so the request is now read by the multilingual NLI model Ahl al-Dhikr
already pins and runs on CPU (``ahl_dhikr._infer``; no new model or dependency). The
request is the premise; one hypothesis per possible subject ("The picture is mainly of a
person or people.", ... "an object", "only written words") is read against it, and the
subject with the highest probability of entailment is the reading (a MAP over subjects:
no hand-set cut-off, no word list). A person, an animal or a god is refused.

A Roman Hindi or Urdu request is read in both writings (as written and in Devanagari,
``qamus.devanagari``: the model learned Hindi in Devanagari) and the two readings are
averaged. The full text is read, quoted words too: a name in quotation marks is still in the
picture. The sacred guard (``depiction.py``) stays in front of this one.
If the model cannot run, nothing is drawn (``depiction_check_unavailable``).
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable

from . import depiction, figures
from .spec import SpecError, plain

logger = logging.getLogger("mizan.sinaah")

CLASSES: tuple[tuple[str, str], ...] = (
    ("person", "a person or people"),
    ("animal", "an animal"),
    ("god", "a god, an angel or a spirit"),
    ("place", "a place or a building"),
    ("plant", "a plant or a tree"),
    ("object", "an object"),
    ("food", "food or drink"),
    ("pattern", "a pattern, a chart or a diagram"),
    ("text", "only written words"),
)
HYPOTHESIS = "The picture is mainly of {x}."
# The model reads at most 512 tokens (premise and hypothesis); a longer request is read in
# overlapping windows of at most WINDOW tokens, so a figure named late is not cut off, and
# in units (sentences, windows of UNIT tokens) so padding cannot dilute a short subject.
WINDOW = 400
OVERLAP = 100
UNIT = 64
_SENTENCE = re.compile(r"(?<=[.!?؟।。])\s+|\n+")
_FRAGMENT = re.compile(r"[\n,;:—–/·،.!?؟।。]+")
FORBIDDEN = frozenset({"person", "animal", "god"})


def _grouped(text: str, lead: str = "") -> list[list[str]]:
    """The request as the model reads it, unit by unit (see ``_units``): each unit as
    written and, when MIZAN reads Roman Hindi or Urdu words in it, in Devanagari."""
    from tadbir import qamus

    shown = plain(text).strip()
    if not shown:
        return []
    groups = []
    for unit in _units(shown, plain(lead).strip()):
        written = qamus.devanagari(unit)
        groups.append([unit] if written == unit else [unit, written])
    return groups


def _forms(text: str, lead: str = "") -> list[str]:
    return [form for group in _grouped(text, lead) for form in group]


def _count(text: str) -> int:
    """How many tokens the NLI model's tokenizer makes of ``text``."""
    from tadbir import ahl_dhikr

    tokenizer, _session = ahl_dhikr._load_model()
    return len(tokenizer.encode(text, add_special_tokens=False).ids)


def _windows(text: str, size: int = WINDOW, overlap: int = OVERLAP) -> list[str]:
    """``text`` as overlapping windows of at most ``size`` tokens, cut between words."""
    words = text.split()
    if _count(text) <= size:
        return [text]
    windows: list[str] = []
    start = 0
    while start < len(words):
        end = start + 1
        while end < len(words) and _count(" ".join(words[start : end + 1])) <= size:
            end += 1
        windows.append(" ".join(words[start:end]))
        if end >= len(words):
            break
        back = end
        while back > start + 1 and _count(" ".join(words[back - 1 : end])) <= overlap:
            back -= 1
        start = max(back, start + 1)
    return windows


def _units(text: str, lead: str = "") -> list[str]:
    """What the model reads: the whole request (in windows when it is long), each fragment
    alone (a fragment ends at a full stop or any clause punctuation: ``, ; : — – / ·``, a
    newline or the Arabic comma), every pair of neighbouring fragments, and short
    overlapping windows of about UNIT tokens. Padding that dilutes a figure in a long
    premise cannot dilute it in a fragment of its own. Cost, measured (docs/files.md): the
    model reads "Soft light." or "No people, no animals." as a person, so such prompts are
    refused; pictures stay off by default."""
    units = _windows(f"{lead}. {text}" if lead else text)
    sentences = [part.strip() for part in _SENTENCE.split(text) if part.strip()]
    fragments = [part.strip() for part in _FRAGMENT.split(text) if part.strip()]
    if lead:
        # The request's title ("Picture") is read only joined to the words it titles: a
        # title alone has no subject and the model reads it as a person.
        sentences[:1] = [f"{lead}. {sentences[0]}"] if sentences else []
        fragments[:1] = [f"{lead}, {fragments[0]}"] if fragments else []
    if (
        len(sentences) > 1
    ):  # with its full stop: the model reads "A tiger walks by." and not the bare words
        units += sentences
    if len(fragments) > 1:
        units += fragments
        units += [", ".join(fragments[i : i + 2]) for i in range(len(fragments) - 1)]
    if _count(text) > UNIT:
        units += _windows(text, UNIT, UNIT // 2)
    return list(dict.fromkeys(units))


async def subject(text: str, infer: Callable | None = None, lead: str = "") -> str | None:
    """The most probable subject of the request (a key of ``CLASSES``), or None when it
    has no visible words. Raises ``DepictionUnavailable`` when the model cannot run."""
    groups = _grouped(text, lead)
    if not groups:
        return None
    from tadbir import ahl_dhikr

    flat = [form for group in groups for form in group]
    pairs = [(form, HYPOTHESIS.format(x=said)) for form in flat for _key, said in CLASSES]
    try:
        read = await asyncio.to_thread(infer or ahl_dhikr._infer, pairs)
    except Exception as unready:  # noqa: BLE001 - no model: nothing is drawn
        logger.warning("image request not read: the NLI model is unavailable", exc_info=True)
        raise depiction.DepictionUnavailable(
            "depiction_check_unavailable",
            "MIZAN cannot read this picture request on this server right now, so it draws nothing.",
        ) from unready
    width = len(CLASSES)
    # A window is read in its writings (averaged); a living being in any window refuses.
    first = None
    offset = 0
    for group in groups:
        rows = [read[(offset + i) * width : (offset + i + 1) * width] for i in range(len(group))]
        offset += len(group)
        mean = [sum(r[c]["entailment"] for r in rows) / len(rows) for c in range(width)]
        key = CLASSES[max(range(width), key=lambda c: mean[c])][0]
        first = first or key
        if key in FORBIDDEN:
            return key
    return first


async def verdict(text: str, lead: str = "") -> tuple[str, str] | None:
    """(code, message) when the request is mainly of a person, an animal or a god."""
    found = await subject(text, lead=lead)
    if found in FORBIDDEN:
        logger.info("image refused: figure (%s)", found)
        return "figure_in_image", figures.message(text)
    return None


async def refuse(spec) -> None:
    """Raise ``SpecError("figure_in_image")`` when the image spec asks for one. The title is
    the lead of the request, read joined to the prompt and never alone: a title ("Picture")
    is too short to have a subject."""
    body = ". ".join(line for line in spec.prompt.splitlines() if line.strip())
    refused = await verdict(body, lead=spec.title.strip())
    if refused is not None:
        raise SpecError(*refused)
