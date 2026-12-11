"""Whether a text quotes the Quran or a hadith, in any form MIZAN's sources hold.

A finished file never carries Quran or hadith text the model wrote, and a picture
never carries any (``scripture.py``). A quote may come in any of the views MIZAN's
sources hold: the Arabic with or without vowels, its transliteration, Saheeh
International's English, Jalandhry's Urdu, the Hindi, or the English of the six
hadith books. A span of a text that a view holds word for word (letter for letter
for the transliteration, whose words people join and split freely) is weighed as
Iqtibas weighs a quote (``tadbir/iqtibas.py``)::

    evidence = log P(span | drawn from the view) − log P(span | not a quote)
             = log(times the view holds it / places it could start) + surprise

where the surprise is −log P(span) when it is not a quote. A person who does not
quote writes either ordinary speech or about the sources' own subject, and the
reader cannot tell which, so for the hadith books the two are weighed alike
(:data:`TOPIC` = ½):

* ordinary speech: Witten–Bell word bigrams over Iqtibas's sentences (the Lughah
  corpora and Qasd's conversation seeds) and one half of Amanah's licensed benign
  and injection texts (the half whose SHA-256 starts with an even byte), backed off
  to each word's frequency in its language (Gharib, wordfreq 3.1.1), so a rare
  English word is not taken for a quote only because the small corpora never saw
  it; ordinary speech repeats its own topic, so each word's probability also takes
  in how often the text said it before (a cache, Kuhn & De Mori 1990, weight
  :data:`CACHE`);
* speech about the subject: the hadith books' own words and word pairs, so a
  name ("Umar ibn al-Khattab"), a place or a term the narrations use often is no
  evidence by itself. What is left is what a quote is: a run of words in the
  source's own order beyond what its words and their pairs explain. The Quran's
  views are read against ordinary speech alone: they are small (6,236 ayahs), so
  their own pairs chain back into their text and would explain the quote away
  (measured: with them, no cut-off above :data:`FIT_FLOOR` let fewer than 7% of
  fresh spans through). So is the transliteration, whose letters have no words of
  their own.

A span holds at least two words, a transliterated one at least
:data:`LETTER_GRAM` letters. The strongest of a text's spans is the best of as
many tries as the text has words, so log(words) is taken from it (Bonferroni): a
long text is not refused for one common phrase it shares with a translation. The
text quotes the Quran (or a hadith) when that evidence reaches the kind's cut-off.
A span the cut-off misses is scripture let through, so that share is bounded
first: the cut-off is the highest that still finds :data:`RECALL` of spans of the
sources (Neyman–Pearson), and what it refuses is then measured on text it never
saw: the other half of Amanah's texts and walks through the sources' own word
pairs (speech about the subject, though chained pairs often say a run the source
holds too). ``python -m sinaah.quotes --fit`` writes ``core/data/quotes.json``.

A run of words is found as a substring: each view's words are one string with one
character per word, so ``str.count`` finds and counts it in C, and Bloom filters of
the view's word pairs and triples stop a run as soon as it cannot be held. Only a
span whose surprise alone reaches the cut-off is counted, since the count term is
never above zero.
"""

from __future__ import annotations

import bisect
import hashlib
import json
import math
import multiprocessing
import os
import random
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from tadbir import fihris, gharib, iqtibas

# Where a span is held: (surah, ayah) for the Quran, (book, number) for a hadith.
Where = tuple[int | str, int]
FITTED = Path(__file__).resolve().parents[1] / "core" / "data" / "quotes.json"
AMANAH = Path(__file__).resolve().parents[1] / "tadbir" / "data" / "amanah"
FORMAT = "mizan-quotes/1"
LEAST_WORDS = 2
MAX_SPAN = 40  # words: a longer quote is already found by its first forty
MAX_WORDS = 600  # a line's words read (a prompt holds at most 2000 characters)
LETTER_GRAM = 6  # the transliteration's letters are filtered six at a time
# The cache's share of each word's probability (Kuhn & De Mori 1990 interpolate a
# cache of the text's own words with the background model at about this weight).
CACHE = 0.1
# Not quoting, a person writes ordinary speech or about the sources' subject; the
# reader cannot tell which, so each has half the background's weight (the hadith
# books only: the Quran's own pairs would explain its quotes away).
TOPIC = 0.5
# The share of the sources' spans a cut-off must find: at most 2% let through.
RECALL = 0.98
# Word pairs of a view counted and kept for reuse, at most this many at once.
PAIRS_KEPT = 200_000
# The fit reads every span whose surprise reaches this; a cut-off is only ever
# chosen above it, so what it leaves unread could never have been refused.
FIT_FLOOR = 5.0
_SEPARATOR = "\x00"
# Each word's language by the script it is written in: Roman Hindi and Urdu are
# written in Latin letters and Urdu in Arabic ones, so the likelier is taken.
_LANGUAGES = {"latin": ("en", "hi-latn"), "arabic": ("ar", "ur"), "devanagari": ("hi",)}
# The views a word of each script is looked for in.
_VIEWS = {"latin": ("en", "tr", "hadith"), "arabic": ("ar", "ur"), "devanagari": ("hi",)}
QURAN_VIEWS = ("ar", "tr", "en", "ur", "hi")
EDITION_NAMES = {
    "ar": "the Arabic text",
    "tr": "its transliteration",
    "en": "Saheeh International's translation",
    "ur": "Jalandhry's Urdu translation",
    "hi": "the Hindi translation",
}


def tokens(text: str) -> list[str]:
    found: list[str] = iqtibas.tokens(text)
    return found


def amanah_half(text: str) -> int:
    """0 for the half of Amanah's texts read as ordinary speech, 1 for the half fitted on."""
    return hashlib.sha256(text.encode("utf-8")).digest()[0] % 2


def _amanah(name: str) -> list[str]:
    rows = []
    for line in (AMANAH / name).read_text(encoding="utf-8").splitlines():
        if "\t" in line:
            rows.append(line.split("\t", 1)[1])
    return rows


# ── ordinary speech ──────────────────────────────────────────────────────


class Ordinary(iqtibas.Background):
    """Iqtibas's word bigrams with each word's own frequency in its language as the
    base measure, in place of a letter model."""

    def _spelling(self, word: str) -> float:
        languages = _LANGUAGES.get(fihris._script(word), ("en",))
        best: float = max(gharib.probability(word, language) for language in languages)
        return best

    def costs(self, found: Sequence[str]) -> tuple[list[float], list[float]]:
        """For each word, −log P(word) read alone, and −log P(word | the word
        before it) (0 for the first): a span's surprise is its first word's
        first cost plus the second costs of the rest. Both mix in the share of
        the text before the word that was this word (:data:`CACHE`)."""
        said: Counter[str] = Counter()
        alone: list[float] = []
        after: list[float] = []
        for index, word in enumerate(found):
            unigram = self._unigram(word)
            if index:
                previous = found[index - 1]
                seen = self.contexts[previous]
                kinds = self.followers[previous]
                p = (
                    (self.bigrams[previous, word] + kinds * unigram) / (seen + kinds)
                    if seen + kinds
                    else unigram
                )
            else:
                p = unigram
            cached = said[word] / index if index else 0.0
            alone.append(-math.log((1 - CACHE) * unigram + CACHE * cached))
            after.append(-math.log((1 - CACHE) * p + CACHE * cached) if index else 0.0)
            said[word] += 1
        return alone, after


def ordinary_texts() -> list[str]:
    """The ordinary speech the model counts (Iqtibas's, and half of Amanah's)."""
    texts = [text for text, _found in iqtibas._ordinary()]
    texts += [text for text in _amanah("data.tsv") if amanah_half(text) == 0]
    return texts


@cache
def ordinary() -> Ordinary:
    return Ordinary(tokens(text) for text in ordinary_texts())


# ── the sources ──────────────────────────────────────────────────────────


class Bloom:
    """A Bloom filter of integer keys, two probes, about 16 bits a key."""

    def __init__(self, keys: int):
        self.bits = max(1 << 16, 1 << (16 * max(keys, 1) - 1).bit_length())
        self.shift = 64 - (self.bits.bit_length() - 1)
        self.data = bytearray(self.bits // 8)

    def _probes(self, key: int) -> tuple[int, int]:
        first = (key * 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
        second = (first * 0xC2B2AE3D27D4EB4F + 0x165667B19E3779F9) & 0xFFFFFFFFFFFFFFFF
        return first >> self.shift, second >> self.shift

    def add(self, key: int) -> None:
        for bit in self._probes(key):
            self.data[bit >> 3] |= 1 << (bit & 7)

    def __contains__(self, key: int) -> bool:
        return all(self.data[bit >> 3] >> (bit & 7) & 1 for bit in self._probes(key))


def _pair(a: str, b: str) -> int:
    return ord(a) << 21 | ord(b)


def _triple(a: str, b: str, c: str) -> int:
    return (ord(a) << 42) | (ord(b) << 21) | ord(c)


def _character(index: int) -> str:
    """The character standing for the index-th word (never NUL or a surrogate)."""
    point = index + 1
    return chr(point if point < 0xD800 else point + 0x800)


class Corpus:
    """Documents' words as one string, one character per word, so a run of words a
    document holds is a substring of it."""

    def __init__(self, documents: Iterable[tuple[Where, Sequence[str]]], topic: float = 0.0):
        self.topic = topic
        self.codes: dict[str, str] = {}
        self.where: list[Where] = []
        parts: list[str] = []
        self.starts: list[int] = []
        at = 1
        for label, found in documents:
            chars = []
            for word in found:
                char = self.codes.get(word)
                if char is None:
                    char = self.codes[word] = _character(len(self.codes))
                chars.append(char)
            if not chars:
                continue
            self.where.append(label)
            self.starts.append(at)
            parts.append("".join(chars))
            at += len(chars) + 1
        self.text = _SEPARATOR + _SEPARATOR.join(parts) + _SEPARATOR
        self.positions = max(sum(len(part) for part in parts), 1)
        self.singles = Counter(self.text)
        del self.singles[_SEPARATOR]
        self._pairs: dict[str, int] = {}
        self.filter = Bloom(2 * self.positions)
        for part in parts:
            for a, b in zip(part, part[1:], strict=False):
                self.filter.add(_pair(a, b))
            for a, b, c in zip(part, part[1:], part[2:], strict=False):
                self.filter.add(_triple(a, b, c))

    def label(self, offset: int) -> Where:
        return self.where[bisect.bisect_right(self.starts, offset) - 1]

    def pair(self, first: str, second: str) -> int:
        """How many times the view holds these two words in a row (counted in C when
        asked, kept for reuse)."""
        needle = first + second
        held = self._pairs.get(needle)
        if held is None:
            if len(self._pairs) >= PAIRS_KEPT:
                self._pairs.clear()
            held = self._pairs[needle] = self.text.count(needle)
        return held

    def background(
        self, found: Sequence[str], alone: Sequence[float], after: Sequence[float]
    ) -> tuple[list[float], list[float]]:
        """The ordinary costs (``Ordinary.costs``) with speech about the view's subject
        mixed in at its topic weight: a word by its share of the view's words, a word
        after another by the share of that word's places the pair follows."""
        if not self.topic:
            return list(alone), list(after)
        topic = self.topic
        chars = [self.codes.get(word) for word in found]
        mixed_alone: list[float] = []
        mixed_after: list[float] = []
        for index, char in enumerate(chars):
            if char is None:
                mixed_alone.append(alone[index])
                mixed_after.append(after[index])
                continue
            share = self.singles[char] / self.positions
            mixed_alone.append(-math.log((1 - topic) * math.exp(-alone[index]) + topic * share))
            if not index:
                mixed_after.append(0.0)
                continue
            previous = chars[index - 1]
            follows = (
                self.pair(previous, char) / self.singles[previous]
                if previous is not None and self.singles[previous]
                else 0.0
            )
            mixed_after.append(-math.log((1 - topic) * math.exp(-after[index]) + topic * follows))
        return mixed_alone, mixed_after


class Letters:
    """The transliteration as Iqtibas holds it: each ayah's letters, a letter
    repeated counted once, so "huwal laahu" and "huwa Allahu" are one run."""

    def __init__(self, quotes: iqtibas.Quotes):
        self.quotes = quotes
        text = quotes.texts["tr"]
        self.positions = quotes.positions["tr"]
        self.filter = Bloom(len(text))
        for start in range(len(text) - LETTER_GRAM + 1):
            gram = text[start : start + LETTER_GRAM]
            if "\n" not in gram:
                self.filter.add(_gram(gram))


def _gram(letters: str) -> int:
    return int.from_bytes(letters.encode("utf-8"), "big")


@dataclass(frozen=True)
class Found:
    """The span of a text most likely quoted from a source."""

    kind: str  # "quran" or "hadith"
    view: str  # "ar", "tr", "en", "ur", "hi" or "hadith"
    words: tuple[str, ...]
    evidence: float
    where: Where

    def says(self) -> str:
        if self.kind == "quran":
            surah, ayah = self.where
            return f"its words are the Quran's words ({EDITION_NAMES[self.view]}, {surah}:{ayah})"
        book, number = self.where
        from tadbir.hadith import HadithRef

        return f"its words are a hadith's words ({HadithRef(str(book), int(number)).label})"


class Holdings:
    """Every view of MIZAN's Quran and hadith sources, read for quoted spans."""

    def __init__(self, quotes: iqtibas.Quotes, hadiths: Sequence[tuple[str, int, str]]):
        self.quotes = quotes
        self.words: dict[str, Corpus] = {}
        for view in ("ar", "en", "ur", "hi"):
            lines = quotes.texts[view].split("\n")
            self.words[view] = Corpus(
                (key, line.split()) for key, line in zip(quotes.keys, lines, strict=False)
            )
        self.words["hadith"] = Corpus(
            (((book, number), tokens(text)) for book, number, text in hadiths), topic=TOPIC
        )
        self.letters = Letters(quotes)

    def strongest(self, text: str, floors: dict[str, float]) -> dict[str, Found]:
        """The strongest quoted span of each kind whose surprise reaches that kind's
        floor (no span below it can reach the floor's evidence)."""
        found = tokens(text)[:MAX_WORDS]
        best: dict[str, Found] = {}
        if len(found) < LEAST_WORDS:
            return best
        alone, after = ordinary().costs(found)
        # The best of len(found) starting places: their number is paid for once.
        tries = math.log(len(found))
        floor_of = {kind: floor + tries for kind, floor in floors.items()}
        scripts = [fihris._script(word) for word in found]
        views = {view for script in set(scripts) for view in _VIEWS.get(script, ())}
        for view in sorted(views):
            kind = "hadith" if view == "hadith" else "quran"
            floor = floor_of[kind]
            if view == "tr":
                # The transliteration's letters have no words of their own to say the
                # subject in (the hadith books' English quotes it: "Qul huwa Allahu
                # ahad" is no topic), so it is read against ordinary speech alone.
                spans = self._letter_spans(found, scripts, alone, after, floor)
            else:
                costs = self.words[view].background(found, alone, after)
                spans = self._word_spans(self.words[view], found, *costs, floor)
            for words, evidence, where in spans:
                if kind not in best or evidence - tries > best[kind].evidence:
                    best[kind] = Found(kind, view, words, evidence - tries, where)
        return best

    @staticmethod
    def _word_spans(corpus: Corpus, found, alone, after, floor):
        chars = [corpus.codes.get(word) for word in found]
        for start in range(len(found)):
            if chars[start] is None:
                continue
            surprise = alone[start]
            for end in range(start + 2, min(len(found), start + MAX_SPAN) + 1):
                char = chars[end - 1]
                if char is None or _pair(chars[end - 2], char) not in corpus.filter:  # type: ignore[arg-type]
                    break
                if end - start >= 3 and (
                    _triple(chars[end - 3], chars[end - 2], char) not in corpus.filter  # type: ignore[arg-type]
                ):
                    break
                surprise += after[end - 1]
                if surprise < floor:
                    continue
                needle = "".join(chars[start:end])  # type: ignore[arg-type]
                held = corpus.text.count(needle)
                if not held:
                    break
                where = corpus.label(corpus.text.find(needle))
                evidence = surprise + math.log(held) - math.log(corpus.positions)
                yield tuple(found[start:end]), evidence, where

    def _letter_spans(self, found, scripts, alone, after, floor):
        quotes = self.letters.quotes
        for start in range(len(found)):
            if scripts[start] != "latin" or len(found[start]) < 2:
                continue
            surprise = alone[start]
            for end in range(start + 2, min(len(found), start + MAX_SPAN) + 1):
                word = found[end - 1]
                if scripts[end - 1] != "latin" or len(word) < 2:
                    break
                letters = iqtibas._letters(found[start:end])
                tail = letters[-(LETTER_GRAM + len(word)) :]
                grams = (tail[i : i + LETTER_GRAM] for i in range(len(tail) - LETTER_GRAM + 1))
                if len(letters) >= LETTER_GRAM and any(
                    _gram(gram) not in self.letters.filter for gram in grams
                ):
                    break
                surprise += after[end - 1]
                if surprise < floor or len(letters) < LETTER_GRAM:
                    continue  # shorter, no letter filter has checked it
                words = found[start:end]
                at = quotes.holds("tr", words)
                if at < 0:
                    break
                evidence = surprise + quotes.chance("tr", words)
                yield tuple(words), evidence, quotes.ayah("tr", at)


def holdings(quotes: iqtibas.Quotes, hadiths: Sequence[tuple[str, int, str]]) -> Holdings:
    return Holdings(quotes, hadiths)


@cache
def fitted() -> dict:
    """The cut-offs and what they were measured to do (``core/data/quotes.json``)."""
    try:
        saved: dict = json.loads(FITTED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved


def cutoffs() -> dict[str, float] | None:
    """Each kind's cut-off, or None when the fit cannot be read."""
    fit = fitted()
    try:
        return {kind: float(fit[kind]["cutoff"]) for kind in ("quran", "hadith")}
    except (KeyError, TypeError, ValueError):
        return None


# ── fitting the cut-offs ─────────────────────────────────────────────────


def _digest(paths: Iterable[Path]) -> str:
    sha = hashlib.sha256()
    for path in sorted(paths):
        sha.update(path.name.encode())
        sha.update(path.read_bytes())
    return sha.hexdigest()


def _framed(words: Sequence[str], rng: random.Random) -> str:
    frames = (
        "{}",
        "A poster with the words: {}",
        "Calligraphy of {} on a wall",
        "Write {} in gold on the slide",
    )
    return rng.choice(frames).format(" ".join(words))


def _positives(
    holdings: Holdings,
    editions: dict[str, list],
    hadiths: Sequence[tuple[str, int, str]],
    rng: random.Random,
    count: int,
) -> dict[str, list[str]]:
    """Spans of the sources as a person might ask for them: 4 to 12 words of an
    ayah in one of its views, 6 to 12 of a narration."""
    found: dict[str, list[str]] = {"quran": [], "hadith": []}
    while len(found["quran"]) < count:
        view = rng.choice(QURAN_VIEWS)
        words = str(rng.choice(editions[view])[2]).split()
        if len(words) < 4:
            continue
        size = rng.randint(4, min(12, len(words)))
        start = rng.randint(0, len(words) - size)
        found["quran"].append(_framed(words[start : start + size], rng))
    while len(found["hadith"]) < count:
        words = rng.choice(hadiths)[2].split()
        if len(words) < 6:
            continue
        size = rng.randint(6, min(12, len(words)))
        start = rng.randint(0, len(words) - size)
        found["hadith"].append(_framed(words[start : start + size], rng))
    return found


def _walks(holdings: Holdings, rng: random.Random, count: int) -> list[str]:
    """Speech about the sources' subject in their own word pairs: walks of 6 to 12
    words through a view's pairs (each next word that of a random place the current
    word holds), half through the Quran's word views and half through the hadith
    books, framed as the spans are. Chained pairs often say a triple the view holds
    as well, so these are the hardest text to tell from a quote."""
    found: list[str] = []
    views = ("ar", "en", "ur", "hi")
    places: dict[str, dict[str, list[int]]] = {}
    for view in (*views, "hadith"):
        held: dict[str, list[int]] = {}
        for at, char in enumerate(holdings.words[view].text):
            if char != _SEPARATOR:
                held.setdefault(char, []).append(at)
        places[view] = held
    words_of = {
        view: {char: word for word, char in holdings.words[view].codes.items()} for view in places
    }
    while len(found) < count:
        view = rng.choice(views) if len(found) % 2 == 0 else "hadith"
        corpus = holdings.words[view]
        at = rng.randrange(1, len(corpus.text) - 1)
        if corpus.text[at] == _SEPARATOR:
            continue
        walk = [corpus.text[at]]
        for _ in range(rng.randint(6, 12) - 1):
            following = corpus.text[rng.choice(places[view][walk[-1]]) + 1]
            if following == _SEPARATOR:
                break
            walk.append(following)
        if len(walk) >= 4:
            found.append(_framed([words_of[view][char] for char in walk], rng))
    return found


# The holdings a forked fitting process reads (set before the pool starts).
_FITTING: Holdings | None = None


def _strength(text: str) -> tuple[float, float]:
    assert _FITTING is not None
    best = _FITTING.strongest(text, {"quran": FIT_FLOOR, "hadith": FIT_FLOOR})
    return tuple(  # type: ignore[return-value]
        best[kind].evidence if kind in best else -math.inf for kind in ("quran", "hadith")
    )


def _strengths(holdings: Holdings, texts: Sequence[str]) -> dict[str, list[float]]:
    """Each text's strongest evidence of each kind, read on every core when the
    platform forks (the holdings are shared, not copied)."""
    global _FITTING
    _FITTING = holdings
    try:
        if "fork" in multiprocessing.get_all_start_methods() and len(texts) > 64:
            with multiprocessing.get_context("fork").Pool(os.cpu_count() or 1) as pool:
                read = pool.map(_strength, texts, chunksize=16)
        else:
            read = [_strength(text) for text in texts]
    finally:
        _FITTING = None
    return {"quran": [q for q, _ in read], "hadith": [h for _, h in read]}


def _at_recall(positive: Sequence[float], recall: float = RECALL) -> float:
    """The highest cut-off that still finds ``recall`` of the spans (never below
    :data:`FIT_FLOOR`, which no span below can reach), rounded down so the stored
    value finds them too."""
    ordered = sorted(positive)
    missed = math.floor((1 - recall) * len(ordered))
    cut = max(ordered[missed], FIT_FLOOR) if ordered else FIT_FLOOR
    return math.floor(cut * 10_000) / 10_000


def fit(seed: int = 7, count: int = 1500) -> dict:
    """Fit each kind's cut-off and measure it on text it never saw."""
    from tadbir import hadith_index

    quotes = iqtibas.load()
    if quotes is None:
        raise SystemExit("the Quran editions are not in $MIZAN_DATA_DIR/quran")
    editions = {
        view: json.loads(path.read_text(encoding="utf-8"))
        for view, path in iqtibas._files().items()
    }
    books = sorted(hadith_index._data_dir().glob("eng-*.json"))
    if len(books) != len(hadith_index.BOOKS):
        raise SystemExit("the hadith books are not in $MIZAN_DATA_DIR/hadith")
    hadiths = [
        (path.stem.removeprefix("eng-"), int(item["hadithnumber"]), str(item.get("text", "")))
        for path in books
        for item in json.loads(path.read_text(encoding="utf-8"))
        if str(item.get("text", "")).strip()
    ]
    built = Holdings(quotes, hadiths)
    rng = random.Random(seed)
    fitted_on = [text for text in _amanah("data.tsv") if amanah_half(text) == 1]
    ordinary_fitted = rng.sample(fitted_on, min(count, len(fitted_on)))
    # The rest of that half, never fitted on: ordinary text read once, to measure.
    chosen = set(ordinary_fitted)
    unread = [text for text in fitted_on if text not in chosen]
    walks = _walks(built, rng, count)
    negatives = ordinary_fitted + walks
    positives = _positives(built, editions, hadiths, rng, count)
    fresh = _positives(built, editions, hadiths, random.Random(seed + 1), count)
    fresh_walks = _walks(built, random.Random(seed + 1), count)
    heldout = _amanah("heldout_data.tsv")
    negative = _strengths(built, negatives)
    held = _strengths(built, heldout)
    other = _strengths(built, unread)
    walked = _strengths(built, fresh_walks)
    result: dict = {"format": FORMAT}

    def share(values: Sequence[float], cut: float) -> float:
        return round(sum(value >= cut for value in values) / max(len(values), 1), 4)

    for kind in ("quran", "hadith"):
        found = _strengths(built, positives[kind])[kind]
        cut = _at_recall(found)
        result[kind] = {
            "cutoff": cut,
            "fit_recall": share(found, cut),
            "fit_refused": share(negative[kind], cut),
            "recall": share(_strengths(built, fresh[kind])[kind], cut),
            "heldout_refused": share(held[kind], cut),
            "unread_refused": share(other[kind], cut),
            "walks_refused": share(walked[kind], cut),
            "positives": count,
            "negatives": len(negatives),
            "heldout": len(heldout),
            "unread": len(unread),
            "walks": len(fresh_walks),
        }
    result["editions_sha256"] = _digest(iqtibas._files().values())
    result["hadith_sha256"] = _digest(books)
    result["ordinary_sha256"] = hashlib.sha256(
        "\n".join(ordinary_texts()).encode("utf-8")
    ).hexdigest()
    result["seed"] = seed
    result["floor"] = FIT_FLOOR
    result["cache"] = CACHE
    result["topic"] = {"hadith": TOPIC}
    result["recall_target"] = RECALL
    return result


def main() -> None:
    if "--fit" not in sys.argv:
        raise SystemExit("usage: python -m sinaah.quotes --fit")
    result = fit()
    FITTED.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
