"""The strict scripture check (a page about to be published, a Writing export):

* it never stalls the event loop, whatever one hostile file holds, and its time grows about
  linearly with the text (round 5);
* an explicit reference ("Quran 9:30", a named surah, "Q 9:30") is always a citation of the
  ayah it names, so altered text under it is found; only a bare number in brackets needs
  Quranic words beside it to count (D-0304, D-0305).

The index holds a double for 9:30 (``finished_files.with_ayah_930``): the words of Al-Ikhlas
1-3 under that number."""

from __future__ import annotations

import asyncio
import time

import pytest

from tadbir import muhasaba
from tests import finished_files as ff

EXACT = ff.DOUBLE_930_WRITTEN
# every second word of the double replaced: half the ayah's words are changed
HALF = "قل ربي الله كتاب الله نبي لم رسول ولم عبد"
URDU = "یہ ایک عام اردو جملہ ہے جو قرآن کا حصہ نہیں"
URDU_LINE = "ہماری دکان صبح نو بجے کھلتی ہے"
ARABIC_PROSE = "مرحبا بكم في مخبزنا الجديد نعمل كل يوم"
OTHER_AYAH = "بسم الله الرحمن الرحيم"  # Al-Fatiha 1:1 in the index: another ayah


@pytest.fixture
def held(monkeypatch):
    ff.with_ayah_930(monkeypatch)
    from sinaah import scripture

    return asyncio.run(scripture.sources())


def read(held, text: str) -> list[dict]:
    async def main():
        with muhasaba.sources():
            return await muhasaba.scripture(text, strict=True, index=held.quran)

    return asyncio.run(main())


# ── an explicit reference is always a citation ───────────────────────────────

EXPLICIT = ["Quran 9:30", "Surah At-Tawbah 9:30", "Q 9:30", "Q. 9:30", "At-Tawbah 9:30"]


@pytest.mark.parametrize("reference", EXPLICIT)
def test_altered_text_under_an_explicit_reference_is_found(held, reference):
    assert read(held, f"{reference}\n\n{HALF}\n"), reference


@pytest.mark.parametrize("reference", EXPLICIT)
def test_the_exact_text_under_an_explicit_reference_is_clean(held, reference):
    assert read(held, f"{reference}\n\n{EXACT}\n") == []


@pytest.mark.parametrize("reference", EXPLICIT)
def test_ordinary_words_under_an_explicit_reference_are_still_a_difference(held, reference):
    """Whatever follows an explicit reference is read as its quotation (as before)."""
    assert read(held, f"{reference}\n\n{ARABIC_PROSE}\n")


# ── a bare number in brackets needs a real part of the ayah's words ──────────


def test_a_bare_number_then_the_half_altered_ayah_is_found(held):
    assert read(held, f"(9:30)\n\n{HALF}\n")


def test_a_bare_number_then_the_exact_ayah_is_clean(held):
    assert read(held, f"(9:30)\n\n{EXACT}\n") == []


@pytest.mark.parametrize("prose", [URDU, ARABIC_PROSE])
def test_a_bare_number_then_unrelated_prose_is_clean(held, prose):
    assert read(held, f"(9:30)\n\n{prose}\n") == []
    assert read(held, f"{URDU_LINE} (9:30)\n") == []


def test_a_bare_number_then_a_different_ayah_is_the_same_as_before(held):
    """Another ayah's words (Al-Fatiha 1:1) are Quranic, so they are read against the number
    given; whatever d25e921 said of that, it still does (stated in docs/files.md)."""
    assert read(held, f"(9:30)\n\n{OTHER_AYAH}\n") == read(held, f"Quran 9:30\n\n{OTHER_AYAH}\n")


# ── the event loop is never stalled; the time grows about linearly ───────────

ARABIC = "بسم الله الرحمن الرحيم قل هو الله أحد "
SHAPES = {
    "bracket_arabic": "(9:30) " + ARABIC,
    "times": "12:30 ",
    "named_arabic": "Quran 2:255 " + ARABIC,
}


def hostile(shape: str, size: int) -> str:
    unit = SHAPES[shape]
    return (unit * (size // len(unit) + 1))[:size]


async def timed(held, text: str) -> tuple[float, float]:
    """(seconds the check took, longest pause of a probe that wants the loop every 10 ms)."""
    gaps: list[float] = []

    async def probe():
        last = time.perf_counter()
        while True:
            await asyncio.sleep(0.01)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now

    task = asyncio.create_task(probe())
    await asyncio.sleep(0.03)
    started = time.perf_counter()
    try:
        with muhasaba.sources():
            await muhasaba.scripture(text, strict=True, index=held.quran)
    except (muhasaba.TooManyQuotations, muhasaba.SourceDown):
        pass
    took = time.perf_counter() - started
    task.cancel()
    return took, max(gaps or [0.0])


@pytest.mark.parametrize("shape", list(SHAPES))
def test_a_large_hostile_file_never_stalls_the_loop(held, shape):
    took, pause = asyncio.run(timed(held, hostile(shape, 80_000)))
    assert pause < 0.25, f"{shape}: the loop waited {pause:.2f} s of {took:.2f} s"


@pytest.mark.parametrize("shape", list(SHAPES))
def test_the_time_of_the_whole_check_grows_about_linearly(held, shape):
    small, _ = asyncio.run(timed(held, hostile(shape, 80_000)))
    big, pause = asyncio.run(timed(held, hostile(shape, 320_000)))
    assert big < max(small, 0.05) * 6, f"{shape}: {small:.2f} s -> {big:.2f} s for 4x the text"
    assert pause < 0.25
