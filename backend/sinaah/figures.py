"""No picture of a person, an animal or the god of any religion.

The owner's decision of 11 Dec 2026: whatever has a ruh is not drawn (Bukhari 5950, 2225,
3225, 3322, read from MIZAN's hadith editions; ``docs/files.md``). Places, plants, trees,
objects, buildings, food, patterns and diagrams are. Like ``depiction`` (Allah, the
prophets, the angels, the companions, which this goes beyond), it is not a setting and
has no administrator override.

The words come from Open English WordNet 2025 (CC BY 4.0), derived by
``scripts/build_figures.py`` into ``data/figures.json.gz``: every noun below person,
animal, spiritual or imaginary being, deity, angel, god and idol, and the made
likenesses (a doll, a statue). A word of another script is read to English by Qamus
(``qamus.translate``, ``read_roman``), never by a model, and what Qamus does not know is
not read: that is this guard's main limit (``docs/files.md``).

A word counts when its first, most common sense is below one of those roots
(``POLICY = "first"``, as shipped: "mouse" is an animal, "crane" is a machine); ``"any"``
also counts a later sense ("crane" is a bird too, but so "blue" is a whale). Which is
measured, not assumed (``docs/files.md``). A figure that the prompt itself rules out ("no people", "without any animals", "empty of people") is not
asked for; the quoted words of a title or caption are text, not a depiction.
"""

from __future__ import annotations

import gzip
import json
import logging
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from tadbir import qamus

from . import depiction

logger = logging.getLogger(__name__)

DATA = Path(__file__).parent / "data" / "figures.json.gz"
FORMAT = "mizan-figures/1"
POLICY = "first"  # chosen on a development set (docs/files.md): the first sense decides
_CLAUSE = re.compile(r"[,;:.!?\n،؛۔।]+")
WINDOW = 3  # pieces a negation reaches

# Grammar, not subjects: the words that rule a figure out, by language. A cue that a
# language puts after its noun ("logon ke bina") reaches back, the others forward.
_FORWARD = {
    ("no",),
    ("without",),
    ("minus",),
    ("empty", "of"),
    ("free", "of"),
    ("free", "from"),
    ("bina",),
    ("baghair",),
    ("bagair",),
    ("बिना",),
    ("بغیر",),
    ("بدون",),
    ("دون",),
    ("بلا",),
}
_POSTPOSITIONS = {
    "ke",
    "ki",
    "ka",
    "के",
    "की",
    "کے",
    "کی",
}
_BACKWARD_CUES = {
    "bina",
    "baghair",
    "bagair",
    "बिना",
    "بغیر",
}

_FIGURES = {
    "en": (
        "MIZAN does not make pictures of people, animals or the gods of any religion. It "
        "can make a picture of a place, a pattern, plants or an object instead."
    ),
    "ur": (
        "میزان انسانوں، "
        "جانوروں یا کسی "
        "بھی مذہب کے "
        "دیوتاؤں کی "
        "تصویر نہیں "
        "بناتا۔ اس کی "
        "جگہ کسی جگہ، "
        "نقش و نگار، "
        "پودوں یا کسی "
        "چیز کی تصویر "
        "بنا سکتا ہے۔"
    ),
    "hi": (
        "मीज़ान लोगों, "
        "जानवरों या किसी "
        "भी धर्म के "
        "देवताओं की "
        "तस्वीर नहीं "
        "बनाता। इसकी "
        "जगह किसी जगह, "
        "नक्श, पौधों या "
        "किसी वस्तु की "
        "तस्वीर बना "
        "सकता है।"
    ),
    "ar": (
        "لا يرسم ميزان "
        "صورًا للناس أو "
        "الحيوانات أو "
        "لآلهة أي دين. "
        "يمكنه رسم مكان "
        "أو نقش أو نباتات "
        "أو شيء بدلًا من "
        "ذلك."
    ),
}


@dataclass(frozen=True)
class Table:
    first: dict[str, str]  # word -> kind, first sense below the root
    later: dict[str, str]  # word -> kind, only a later sense is
    longest: int


@cache
def load() -> Table:
    try:
        data = json.loads(gzip.decompress(DATA.read_bytes()))
    except (OSError, ValueError, EOFError):
        logger.warning("figure check: its word list cannot be read (%s)", DATA.name)
        raise depiction.DepictionUnavailable(
            "depiction_check_unavailable", depiction._UNREADY
        ) from None
    if data.get("format") != FORMAT or not data.get("kinds"):
        logger.warning("figure check: its word list has the wrong format")
        raise depiction.DepictionUnavailable("depiction_check_unavailable", depiction._UNREADY)
    first: dict[str, str] = {}
    later: dict[str, str] = {}
    for kind, both in data["kinds"].items():
        for word in both["first"]:
            first.setdefault(_key(word), kind)
        for word in both["later"]:
            later.setdefault(_key(word), kind)
    longest = max((len(k.split()) for k in list(first) + list(later)), default=1)
    return Table(first, later, min(longest, 3))


def _key(phrase: str) -> str:
    return " ".join(depiction._tokens(phrase))


def _singulars(piece: str) -> list[str]:
    """The piece and the ways English writes it in the plural, undone."""
    found = [piece]
    if piece.endswith("ies") and len(piece) > 4:
        found.append(piece[:-3] + "y")
    if piece.endswith("ves") and len(piece) > 4:
        found += [piece[:-3] + "f", piece[:-3] + "fe"]
    if piece.endswith("men") and len(piece) > 3:
        found.append(piece[:-3] + "man")
    if piece.endswith("ren") and len(piece) > 4:
        found.append(piece[:-3])
    if piece.endswith("ice") and len(piece) > 3:
        found.append(piece[:-3] + "ouse")
    if piece.endswith("es") and len(piece) > 3:
        found.append(piece[:-2])
    if piece.endswith("s") and len(piece) > 3:
        found.append(piece[:-1])
    return found


def _kind(table: Table, word: str) -> str | None:
    for form in _singulars(word):
        if form in table.first:
            return table.first[form]
        if POLICY == "any" and form in table.later:
            return table.later[form]
    return None


def _english(table: Table, piece: str) -> str | None:
    """The kind of figure a piece names, reading it to English first when it is not an
    English word of the list (Qamus, never a model)."""
    found = _kind(table, piece)
    if found:
        return found
    if re.fullmatch("[a-z0-9]+", piece) and any(
        f in table.first or f in table.later for f in _singulars(piece)
    ):
        return None
    for candidate in qamus.translate(piece, "en"):
        for word in depiction._tokens(candidate):
            found = _kind(table, word)
            if found:
                return found
    return None


def _ruled_out(pieces: list[str]) -> set[int]:
    """Positions a negation in the same clause rules out ("no people", "empty of
    people", "logon ke bina")."""
    out: set[int] = set()
    for i in range(len(pieces)):
        for cue in _FORWARD:
            if tuple(pieces[i : i + len(cue)]) != cue:
                continue
            if cue[0] in _BACKWARD_CUES and i and pieces[i - 1] in _POSTPOSITIONS:
                out |= set(range(max(0, i - 1 - WINDOW), i - 1))
            else:
                start = i + len(cue)
                out |= set(range(start, min(len(pieces), start + WINDOW)))
    return out


def check(text: str) -> depiction.Found | None:
    """The kind of figure ``text`` asks a picture of (person, animal, being, figure) or
    None. Raises ``DepictionUnavailable`` when the list or the readers are not loaded."""
    depiction._ready()
    table = load()
    for clause in _CLAUSE.split(depiction.visible(text)):
        pieces = depiction._tokens(clause)
        ruled = _ruled_out(pieces)
        i = 0
        while i < len(pieces):
            if i in ruled:
                i += 1
                continue
            for length in range(min(table.longest, len(pieces) - i), 1, -1):
                phrase = " ".join(pieces[i : i + length])
                kind = table.first.get(phrase) or (
                    table.later.get(phrase) if POLICY == "any" else None
                )
                if kind:
                    return depiction.Found(kind)
            kind = _english(table, pieces[i])
            if kind:
                return depiction.Found(kind)
            i += 1
    return None


def message(text: str) -> str:
    """The refusal in the person's language where MIZAN knows it, never a link."""
    try:
        from tadbir import lughah

        language = lughah.language(text)
    except Exception:  # the language is a courtesy; English is always right
        language = "en"
    return _FIGURES.get(language, _FIGURES["en"])
