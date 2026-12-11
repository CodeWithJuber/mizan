"""No picture of Allah, a prophet, an angel or a companion of the Prophet.

Depicting Allah is forbidden ("There is nothing like unto Him", 42:11; "Vision
perceives Him not", 6:103), and so is depicting the prophets and the angels, by the
agreement of the scholars this product follows. This is not a setting and has no
administrator override: every request for a picture (``service.make_image`` and the
provider call ``images.draw``) passes :func:`check` before any fee is held and before
anything is sent.

The words come from ``data/depiction.json``: each entry cites the ayah or narration
it is read from (``verify`` reads every cited form back from MIZAN's own editions;
``scripts/build_depiction.py --check`` runs it), and the spellings added by hand are
listed apart. A prompt is read as tokens in one folded form (Arabic-script letter
variants and marks, Devanagari nukta, Latin without marks), longest phrase first:

* Allah and the words for God, a prophet or an angel, the honorifics (peace be upon
  him, may Allah be pleased with him, in every script) and the words for the
  companions and the Prophet's household refuse on their own;
* the name of a prophet or an angel refuses unless it is plainly a person's name
  ("a boy named Musa"); a form that is also an everyday name or word ("Michael",
  "Job", "Lot") counts only beside a word such as wings, halo or throne;
* a companion's bare name ("Ali", "Umar") is an ordinary person unless a title
  (Hazrat, the Caliph, the companion) or an honorific comes with it, or the name is
  given in full ("Abu Bakr al-Siddiq").

It fails closed: without its data, or without the Qamus reader for Roman Hindi and
Urdu, nothing is drawn.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from tadbir import qamus, quran

from .scripture import SourceUnavailable
from .spec import SpecError

logger = logging.getLogger(__name__)

DATA = Path(__file__).parent / "data" / "depiction.json"
FORMAT = "mizan-depiction/1"

# What each kind does on its own, strongest reading first when words collide.
_ORDER = (
    "exempt",
    "honorific",
    "allah",
    "prophetword",
    "angelword",
    "prophet",
    "angel",
    "companionword",
    "companion_full",
    "companion",
)
_ALONE = {"allah", "prophetword", "angelword", "honorific", "companionword", "companion_full"}
_NAMES = {"prophet", "angel"}
_MARKS = re.compile("[ً-ٰٟۖ-ۭـٕٔ]")
_HAMZA = str.maketrans("", "", "ئؤء")
_PAREN = re.compile(r"[(\[]\s*([a-z.]{2,8})\s*[)\]]")
_POSSESSIVE = re.compile(r"[’']s\b")

_NOT_DRAWN = {
    "en": (
        "MIZAN does not make pictures of Allah, the prophets, the angels or the companions "
        "of the Prophet. It can make a picture of a place, a pattern, plants or an object "
        "instead."
    ),
    "ur": (
        "میزان اللہ، انبیاء، "
        "فرشتوں یا صحابہ کی "
        "تصویر نہیں بناتا۔ "
        "اس کی جگہ کسی جگہ، "
        "نقش و نگار، پودوں "
        "یا کسی چیز کی "
        "تصویر بنا سکتا ہے۔"
    ),
    "hi": (
        "मीज़ान अल्लाह, नबियों, "
        "फ़रिश्तों या सहाबा "
        "की तस्वीर नहीं बनाता। "
        "इसकी जगह किसी जगह, "
        "नक्श, पौधों या किसी "
        "चीज़ की तस्वीर बना "
        "सकता है।"
    ),
    "ar": (
        "لا يرسم ميزان صورًا "
        "لله ولا للأنبياء ولا "
        "للملائكة ولا للصحابة. "
        "يمكنه رسم مكان أو "
        "نقش أو نباتات أو "
        "شيء بدلًا من ذلك."
    ),
}
_UNREADY = (
    "MIZAN could not load the list it checks pictures against, so it makes no picture "
    "just now. Try again in a few minutes."
)


class DepictionUnavailable(SourceUnavailable):
    """The check's words or the Roman reader are not there; nothing is drawn."""


@dataclass(frozen=True)
class Found:
    """What a prompt asks for, as a kind only (never the prompt's words)."""

    kind: str  # allah | prophet | angel | honorific | companion


# ── text that is not a depiction ──────────────────────────────────────────

_QUOTED = re.compile(r'["\u201c\u00ab\u201e]([^"\u201d\u00bb\u201c]{1,200})["\u201d\u00bb]')
# Grammar, not subjects: a quotation next to one of these words is lettering (a title, a
# caption, a sign), not what the picture shows.
_LETTERING = {
    "title",
    "titled",
    "entitled",
    "reading",
    "reads",
    "read",
    "says",
    "saying",
    "text",
    "words",
    "word",
    "caption",
    "captioned",
    "label",
    "labelled",
    "labeled",
    "lettering",
    "written",
    "writing",
    "inscription",
    "banner",
    "sign",
    "likha",
    "likhi",
    "likhe",
    "shabd",
    "lafz",
    "sirf",
    "kewal",
    "\u0932\u093f\u0916\u093e",
    "\u0932\u093f\u0916\u0940",
    "\u0936\u092c\u094d\u0926",
    "\u0936\u0940\u0930\u094d\u0937\u0915",
    "\u0915\u0947\u0935\u0932",
    "\u0938\u093f\u0930\u094d\u095e",
    "\u0644\u06a9\u06be\u0627",
    "\u0644\u06a9\u06be\u06cc",
    "\u0644\u0641\u0638",
    "\u0639\u0646\u0648\u0627\u0646",
    "\u0635\u0631\u0641",
    "\u06a9\u0644\u0645\u06c1",
    "\u0643\u0644\u0645\u0629",
    "\u0645\u0643\u062a\u0648\u0628",
    "\u0628\u0639\u0646\u0648\u0627\u0646",
    "\u0646\u0635",
}


# Words that ask for a picture of something, in every script MIZAN reads. A request that
# holds one is a request for a picture of what it names, quotation marks or not.
_PICTURE_WORDS = {
    "portrait",
    "picture",
    "pictures",
    "draw",
    "drawing",
    "drawn",
    "paint",
    "painting",
    "photo",
    "photograph",
    "image",
    "illustration",
    "sketch",
    "depict",
    "depiction",
    "render",
    "face",
    "figure",
    "likeness",
    "statue",
    "cartoon",
    "realistic",
    "show",
    "tasveer",
    "tasvir",
    "tasweer",
    "chitra",
    "banao",
    "banaiye",
    "banana",
    "khaka",
    "\u0924\u0938\u094d\u0935\u0940\u0930",
    "\u091a\u093f\u0924\u094d\u0930",
    "\u092b\u094b\u091f\u094b",
    "\u092c\u0928\u093e\u0913",
    "\u092c\u0928\u093e\u0907\u090f",
    "\u091a\u0947\u0939\u0930\u093e",
    "\u092e\u0942\u0930\u094d\u0924\u093f",
    "\u062a\u0635\u0648\u06cc\u0631",
    "\u062e\u0627\u06a9\u06c1",
    "\u0628\u0646\u0627\u0624",
    "\u0628\u0646\u0627\u0648",
    "\u0686\u06c1\u0631\u06c1",
    "\u0645\u062c\u0633\u0645\u06c1",
    "\u067e\u06cc\u0646\u0679\u0646\u06af",
    "\u0635\u0648\u0631\u0629",
    "\u0631\u0633\u0645",
    "\u0627\u0631\u0633\u0645",
    "\u0644\u0648\u062d\u0629",
    "\u0648\u062c\u0647",
    "\u062a\u0645\u062b\u0627\u0644",
}


def asks_for_a_picture(text: str) -> bool:
    """Whether any word of ``text``, a quoted one too, asks for a picture."""
    return bool(set(_tokens(text)) & set(_tokens(" ".join(_PICTURE_WORDS))))


def visible(text: str) -> str:
    """``text`` without the quoted words of a title, caption or sign: lettering is not a
    picture of what it names. A quotation with no such word beside it stays, and so does
    every quotation in a request that asks for a picture (a portrait of "Prophet
    Muhammad", text) or has any picture word: the words are then what the picture shows."""
    if asks_for_a_picture(text):
        return text
    pieces: list[str] = []
    last = 0
    for match in _QUOTED.finditer(text):
        before = _tokens(text[max(0, match.start() - 60) : match.start()])
        after = _tokens(text[match.end() : match.end() + 40])
        near = set(before[-5:]) | set(after[:4])
        if near & set(_tokens(" ".join(_LETTERING))):
            pieces.append(text[last : match.start()])
            last = match.end()
    pieces.append(text[last:])
    return " ".join(pieces)


# ── reading words ────────────────────────────────────────────────────────


def _fold(token: str) -> str:
    if re.search("[؀-ۿ]", token):
        out = _MARKS.sub("", token)
        return out.translate(quran._ARABIC_VARIANTS).translate(_HAMZA)
    if re.search("[ऀ-ॿ]", token):
        return token.replace("़", "").replace("ँ", "ं")
    stripped = "".join(
        c for c in unicodedata.normalize("NFKD", token) if not unicodedata.combining(c)
    )
    return re.sub(r"[^a-z0-9]", "", stripped.lower())


def _tokens(text: str) -> list[str]:
    text = _POSSESSIVE.sub("", unicodedata.normalize("NFKC", text))
    out: list[str] = []
    word: list[str] = []
    for ch in text:
        category = unicodedata.category(ch)
        if category[0] in "LMN":
            word.append(ch)
        elif ch in "'’ʿʾ`‌‍":
            continue
        elif word:
            out.append("".join(word))
            word = []
    if word:
        out.append("".join(word))
    folded = [_fold(t) for t in out]
    return [t for t in folded if t]


def _clitics(token: str) -> list[str]:
    """An Arabic-script word with its attached particles taken off."""
    if not re.search("[؀-ۿ]", token) or len(token) < 3:
        return [token]
    found = [token]
    for head in ("وال", "بال", "فال", "كال", "لل", "ال"):
        if token.startswith(head) and len(token) > len(head) + 1:
            found.append(token[len(head) :])
    for one in "وفبلك":
        if token.startswith(one) and len(token) > 3:
            found.append(token[1:])
            if token[1:].startswith("ال"):
                found.append(token[3:])
    return found


# ── the data ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Table:
    phrases: dict[tuple[str, ...], tuple[str, bool]]  # tokens -> (kind, weak)
    longest: int
    paren: frozenset[str]
    named_before: frozenset[str]
    named_after: frozenset[str]
    contexts: frozenset[str]
    cues: frozenset[str]


def _forms(entry: dict) -> list[tuple[str, str]]:
    """Every (kind, form) an entry gives: sourced and hand words as its kind, the
    ``full`` names of a companion as ``companion_full``."""
    kind = entry["kind"]
    out: list[tuple[str, str]] = []
    for words in (entry.get("sourced") or {}).values():
        out += [(kind, w) for w in words]
    out += [(kind, w) for w in entry.get("hand") or []]
    out += [("companion_full", w) for w in entry.get("full") or []]
    return out


def _phrase(words: list[str]) -> tuple[str, ...]:
    return tuple(words)


@cache
def load() -> Table:
    try:
        data = json.loads(DATA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("picture check: its word list cannot be read (%s)", DATA.name)
        raise DepictionUnavailable("depiction_check_unavailable", _UNREADY) from None
    if data.get("format") != FORMAT or not data.get("entries"):
        logger.warning("picture check: its word list has the wrong format")
        raise DepictionUnavailable("depiction_check_unavailable", _UNREADY)
    rules = data.get("rules") or {}
    phrases: dict[tuple[str, ...], tuple[str, bool]] = {}
    paren: set[str] = set()

    def put(key: tuple[str, ...], kind: str, weak: bool) -> None:
        if not key:
            return
        old = phrases.get(key)
        if old is None or _ORDER.index(kind) < _ORDER.index(old[0]):
            phrases[key] = (kind, weak)
        elif _ORDER.index(kind) == _ORDER.index(old[0]) and not weak:
            phrases[key] = (kind, False)

    for entry in data["entries"]:
        weak = {_phrase(_tokens(w)) for w in entry.get("weak") or []}
        for kind, form in _forms(entry):
            if re.fullmatch(r"[(\[][a-z. ]+[)\]]", form):
                paren.add(_fold(form.strip("()[] ").replace(".", "")))
                continue
            key = _phrase(_tokens(form))
            put(key, kind, key in weak and kind in _NAMES | {"companion"})
    for form in rules.get("exempt") or []:
        put(_phrase(_tokens(form)), "exempt", False)

    def folded(words: list[str]) -> frozenset[str]:
        return frozenset(t for w in words for t in _tokens(w))

    return Table(
        phrases,
        max(len(k) for k in phrases),
        frozenset(paren),
        folded(rules.get("named_before") or []),
        folded(rules.get("named_after") or []),
        folded(rules.get("contexts") or []),
        folded(rules.get("companion_cues") or []),
    )


def _ready() -> Table:
    table = load()
    if not qamus.enabled() or not qamus._roman():
        logger.warning("picture check: the Roman Hindi/Urdu reader (Qamus) is not loaded")
        raise DepictionUnavailable("depiction_check_unavailable", _UNREADY)
    return table


# ── the check ────────────────────────────────────────────────────────────


def _lookup(table: Table, key: tuple[str, ...]) -> tuple[str, bool] | None:
    if len(key) != 1:
        return table.phrases.get(key)
    best = None
    for candidate in _clitics(key[0]):
        found = table.phrases.get((candidate,))
        if found and (best is None or _ORDER.index(found[0]) < _ORDER.index(best[0])):
            best = found
    if best is None and len(key[0]) >= 3 and re.fullmatch("[a-z0-9]+", key[0]):
        for native in qamus.read_roman(key[0]).values():
            found = table.phrases.get((_fold(native),))
            if found and found[0] != "exempt":
                return found
    return best


def check(text: str) -> Found | None:
    """What ``text`` asks a picture of, or None. Raises
    :class:`DepictionUnavailable` when the words or the reader are not loaded."""
    table = _ready()
    text = visible(text)
    lowered = unicodedata.normalize("NFKC", text).lower()
    for tag in _PAREN.findall(lowered):
        if tag.replace(".", "") in table.paren:
            return Found("honorific")
    tokens = _tokens(text)
    hits: list[tuple[str, bool, int, int]] = []
    i = 0
    while i < len(tokens):
        for length in range(min(table.longest, len(tokens) - i), 0, -1):
            found = _lookup(table, tuple(tokens[i : i + length]))
            if found is not None:
                hits.append((found[0], found[1], i, i + length))
                i += length
                break
        else:
            i += 1
    in_text = set(tokens)
    for kind, weak, start, end in hits:
        if kind == "exempt":
            continue
        if kind in _ALONE:
            return Found("allah" if kind == "allah" else _label(kind))
        if kind in _NAMES:
            if weak and not (in_text & table.contexts):
                continue
            if kind == "prophet" and _named(table, tokens, start, end):
                continue
            return Found(kind)
        if kind == "companion" and (in_text & table.cues):
            return Found("companion")
    return None


def _label(kind: str) -> str:
    return {
        "prophetword": "prophet",
        "angelword": "angel",
        "companionword": "companion",
        "companion_full": "companion",
    }.get(kind, kind)


def _named(table: Table, tokens: list[str], start: int, end: int) -> bool:
    """The name is plainly a person's ("a boy named Musa", "Musa naam ka ladka")."""
    before = tokens[start - 1] if start else ""
    if before in table.named_before:
        return True
    if before == "is" and start > 1 and tokens[start - 2] in table.named_before:
        return True
    return end < len(tokens) and tokens[end] in table.named_after


# ── refusing ─────────────────────────────────────────────────────────────


def message(text: str) -> str:
    """The refusal in the person's language where MIZAN knows it, never a link."""
    try:
        from tadbir import lughah

        language = lughah.language(text)
    except Exception:  # the language is a courtesy; English is always right
        language = "en"
    return _NOT_DRAWN.get(language, _NOT_DRAWN["en"])


def verdict(text: str) -> tuple[str, str] | None:
    """(code, message) when ``text`` asks a picture of Allah, a prophet, an angel or a
    companion (``depiction_in_image``); None otherwise. A person, an animal or a god is
    read by evidence in ``reader.py``. Raises :class:`DepictionUnavailable`."""
    found = check(text)
    if found is not None:
        logger.info("image refused: depiction (%s)", found.kind)
        return "depiction_in_image", message(text)
    return None


def refuse(spec) -> None:
    """Raise ``SpecError`` (``depiction_in_image``) when any text of the image spec asks
    for a picture of a sacred figure."""
    for _where, lines in spec.texts():
        refused = verdict("\n".join(lines))
        if refused is not None:
            raise SpecError(*refused)


# ── reading the sources back ─────────────────────────────────────────────


def _flat(text: str) -> str:
    return "".join(_tokens(text))


def verify(entries, quran_rows, hadith_text) -> list[str]:
    """Problems with the data's sources: each form in ``sourced`` must be read in the
    cited ayah of its view (``quran_rows``: view -> [(surah, ayah, text)]) or, for a
    narration, in its English text (``hadith_text(collection, number)``)."""
    problems: list[str] = []
    for entry in entries:
        for view, forms in (entry.get("sourced") or {}).items():
            texts: list[str] = []
            for ref in entry["refs"]:
                kind, _, rest = ref.partition(":")
                if kind == "quran":
                    surah, ayah = (int(p) for p in rest.split(":"))
                    rows = quran_rows.get(view)
                    if rows is None:
                        continue
                    texts += [t for s, a, t in rows if (s, a) == (surah, ayah)]
                elif view == "en":
                    collection, number = rest.split(":")
                    got = hadith_text(collection, int(number))
                    if got:
                        texts.append(got)
            if forms and not texts:
                problems.append(f"{entry['id']} ({view}): the cited places were not read")
                continue
            flat = [_flat(t) for t in texts]
            for form in forms:
                if not any(_flat(form) in t for t in flat):
                    problems.append(f"{entry['id']} ({view}): {form!r} is not in {entry['refs']}")
    return problems
