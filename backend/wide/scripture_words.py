"""Which words of a column's name are the deen's own (third review, B2).

A column called "Verse", "Hadith", "Dua", "آیت" or "حدیث" asks for scripture, and no
helper may fill it from the web. Qasd reads requests, not bare nouns: it gives "Dua" and
"Scripture" less scripture than "Price" (measured, ``docs/wide-research.md``), so a name
is read word by word against what MIZAN itself holds, three ways, each a measure and
none a list written for this check:

* **Its own requests** (``_asked``): a word is the deen's when it is used far more in
  MIZAN's Quran, hadith and worship requests (Qasd's ``quran*``/``hadith*`` seeds and the
  ``deen`` facet's yes seeds, in every script they are written in) than in all its other
  requests: the log rate ratio, with a half added to each count, is at least 1.645
  standard errors above zero (95%, one-sided), and the word is not a function word
  (``ahl_dhikr.average_information``). A word is also read through its stem (without
  Arabic "al-", a final hamza, "-ic" or "-s": "Quranic" is read as "Quran").
* **Its own parsers** (``_parsers``): the words ``quran`` and ``hadith`` themselves
  recognise as naming a surah, an ayah or a narration ("hadis", "الحديث", "ayaat").
* **Its own texts** (``_texts``), for English words the requests never used ("Scripture",
  "Sunnah"): the word is used at least ten times as often in the Quran's English text and
  the six books as in English at large (Gharib's word frequencies), with at least twenty
  uses, and is at least four letters long. Only when both sources are loaded.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from functools import cache

Z = 1.645  # one-sided 95%
SOURCE_RATIO = math.log(10)
SOURCE_LEAST = 20  # uses in the Quran's text and the six books
SOURCE_LETTERS = 4
_STEM_ENDINGS = ("ic", "s")
_ARTICLE = "ال"
_HAMZA = "ء"


def spelled(word: str) -> str:
    """A Latin word as one spelling of its sound, the way people write the deen's words
    ("Koran", "Qoran", "Quran", "Qur'an"): letters only, q as k, doubled letters once, e
    as i and o as u (``quran._loose`` folds the same two vowels for surah names), no
    final h. Devanagari is read as the Latin letters it spells (``quran.translit``); other
    scripts are left as they are."""
    if re.search("[\u0900-\u097f]", word):
        from tadbir import quran

        word = quran.translit(word)  # "कुरान" is "kuraan", read as "kuran"
    if not word.isascii():
        return word
    plain = re.sub(r"[^a-z]", "", word.lower())
    plain = re.sub(r"(.)\1+", r"\1", plain.replace("q", "k").translate(str.maketrans("eo", "iu")))
    return plain[:-1] if plain.endswith("h") and len(plain) > 3 else plain


@cache
def _requests() -> tuple[Counter, Counter, Counter, Counter, int, int]:
    """How many of MIZAN's request seeds use each word: (in scripture requests, in the
    others, scripture seeds, other seeds). Shipped seeds only, so the answer for a word
    does not change with what an administrator taught."""
    from tadbir import fihris, qasd

    rows = [
        (text, label.startswith(("quran", "hadith"))) for label, text in qasd._rows("intents.tsv")
    ]
    rows += [
        (text, label == "yes") for name, label, text in qasd._rows("facets.tsv") if name == "deen"
    ]
    deen: Counter = Counter()
    other: Counter = Counter()
    deen_spelled: Counter = Counter()
    other_spelled: Counter = Counter()
    for text, scripture in rows:
        said = set(fihris.words(text))
        (deen if scripture else other).update(said)
        (deen_spelled if scripture else other_spelled).update({spelled(word) for word in said})
    asked = sum(1 for _text, scripture in rows if scripture)
    return deen, other, deen_spelled, other_spelled, asked, len(rows) - asked


def _stems(word: str) -> list[str]:
    found = [word]
    if word.startswith(_ARTICLE) and len(word) > len(_ARTICLE) + 1:
        found.append(word[len(_ARTICLE) :])
    if word.endswith(_HAMZA) and len(word) > 2:
        found.append(word[:-1])
    for ending in _STEM_ENDINGS:
        if word.endswith(ending) and len(word) >= len(ending) + SOURCE_LETTERS:
            found.append(word[: -len(ending)])
    return found


def _rate(a: int, b: int, asked: int, rest: int) -> bool:
    ratio = math.log((a + 0.5) / (asked + 1)) - math.log((b + 0.5) / (rest + 1))
    return ratio / math.sqrt(1 / (a + 0.5) + 1 / (b + 0.5)) >= Z


def _asked(word: str) -> str | None:
    from tadbir import ahl_dhikr

    deen, other, deen_spelled, other_spelled, asked, rest = _requests()
    for stem in _stems(word):
        a, b = deen[stem], other[stem]
        if not a or ahl_dhikr.information(stem) <= ahl_dhikr.average_information():
            continue
        if _rate(a, b, asked, rest):
            return stem
    # A word no request used as written is read by its sound: "Koran" as "Quran".
    for stem in _stems(word):
        if deen[stem] or other[stem]:
            continue
        sound = spelled(stem)
        a, b = deen_spelled[sound], other_spelled[sound]
        if a and _rate(a, b, asked, rest):
            return sound
    return None


def _parsers(word: str) -> bool:
    from tadbir import hadith, quran

    return bool(
        re.search(f"{quran._SURAH_WORD}|{quran._AYAH_WORD}", word, re.IGNORECASE)
        or hadith._CUE.search(word)
    )


_SOURCES: tuple[int, int, Counter, int] | None = None


def _counts() -> tuple[Counter, int] | None:
    """Every word of the Quran's English text and the six books, counted once per pair of
    loaded sources; None while either is not loaded."""
    global _SOURCES
    from core.adaptive import tokenize
    from tadbir import hadith_index, iqtibas

    quotes, narrations = iqtibas.ready(), hadith_index.ready()
    if quotes is None or narrations is None or "en" not in quotes.texts:
        return None
    held = (id(quotes), id(narrations))
    if _SOURCES is None or _SOURCES[:2] != held:
        counts: Counter = Counter(tokenize(quotes.texts["en"]))
        for terms in narrations.terms:
            counts.update(terms)
        _SOURCES = (*held, counts, sum(counts.values()))
    return _SOURCES[2], _SOURCES[3]


def _texts(word: str) -> bool:
    from tadbir import gharib

    if len(word) < SOURCE_LETTERS or not word.isascii():
        return False
    held = _counts()
    if held is None:
        return False
    counts, total = held
    uses = counts[word]
    if uses < SOURCE_LEAST:
        return False
    return bool(math.log((uses + 0.5) / total) + gharib.information(word, "en") >= SOURCE_RATIO)


def reading(word: str) -> str | None:
    """Which measure reads the word as the deen's ("requests", "parsers", "texts"), else None."""
    from tadbir import fihris

    for folded in fihris.words(word):
        if _asked(folded):
            return "requests"
        if _texts(folded):
            return "texts"
    return "parsers" if _parsers(word) else None


def reads_as_scripture(text: str) -> bool:
    """Whether any word of a column's name is the deen's own."""
    plain = re.sub(r"['\u2019`\u02bc]", "", text)  # "Qur'an" is one word
    # Words split at spaces and punctuation, never inside a word: a Devanagari vowel sign
    # is a combining mark, which ``\w`` does not match.
    words = "".join(c if c.isalnum() or unicodedata.category(c)[0] == "M" else " " for c in plain)
    return any(reading(word) for word in dict.fromkeys(words.split()))
