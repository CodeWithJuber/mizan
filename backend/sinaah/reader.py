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
averaged. Quoted lettering (a title, a caption) is text, not a picture of what it names
(``depiction.visible``). The sacred guard (``depiction.py``) stays in front of this one.
If the model cannot run, nothing is drawn (``depiction_check_unavailable``).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from . import depiction, figures
from .spec import SpecError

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
FORBIDDEN = frozenset({"person", "animal", "god"})


def _forms(text: str) -> list[str]:
    """The request as the model reads it: its visible words, as written and, when MIZAN
    reads Roman Hindi or Urdu words in it, in Devanagari."""
    from tadbir import qamus

    shown = depiction.visible(text).strip()
    if not shown:
        return []
    written = qamus.devanagari(shown)
    return [shown] if written == shown else [shown, written]


async def subject(text: str, infer: Callable | None = None) -> str | None:
    """The most probable subject of the request (a key of ``CLASSES``), or None when it
    has no visible words. Raises ``DepictionUnavailable`` when the model cannot run."""
    forms = _forms(text)
    if not forms:
        return None
    from tadbir import ahl_dhikr

    pairs = [(form, HYPOTHESIS.format(x=said)) for form in forms for _key, said in CLASSES]
    try:
        read = await asyncio.to_thread(infer or ahl_dhikr._infer, pairs)
    except Exception as unready:  # noqa: BLE001 - no model: nothing is drawn
        logger.warning("image request not read: the NLI model is unavailable", exc_info=True)
        raise depiction.DepictionUnavailable(
            "depiction_check_unavailable",
            "MIZAN cannot read this picture request on this server right now, so it draws nothing.",
        ) from unready
    width = len(CLASSES)
    best, top = None, -1.0
    for index, (key, _said) in enumerate(CLASSES):
        mean = sum(read[f * width + index]["entailment"] for f in range(len(forms))) / len(forms)
        if mean > top:
            best, top = key, mean
    return best


async def verdict(text: str) -> tuple[str, str] | None:
    """(code, message) when the request is mainly of a person, an animal or a god."""
    found = await subject(text)
    if found in FORBIDDEN:
        logger.info("image refused: figure (%s)", found)
        return "figure_in_image", figures.message(text)
    return None


async def refuse(spec) -> None:
    """Raise ``SpecError("figure_in_image")`` when the image spec asks for one. The title
    and the prompt are read together as one request: a title alone ("Picture") is too
    short to have a subject."""
    request = ". ".join(line for _where, lines in spec.texts() for line in lines if line.strip())
    refused = await verdict(request)
    if refused is not None:
        raise SpecError(*refused)
