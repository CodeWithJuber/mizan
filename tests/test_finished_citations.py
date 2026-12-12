"""How a citation is written in a page or a document (``quran.parse_citation``): the
forms people write under a quoted ayah. It extends ``quran.parse_reference``, which the
chat uses on whole requests and so stays as strict as it was."""

from __future__ import annotations

import asyncio
import time

import pytest

from tadbir import quran

FORMS = [
    "Q 112:1",
    "Q. 112:1",
    "Q112:1",
    "Q 112: 1",
    "Al-Ikhlas 112:1",
    "Ikhlas 112:1",
    "Al-Ikhlas (112:1)",
    "— Al-Ikhlas, 112:1",
    "(112:1)",
    "[112:1]",
    "﴿112:1﴾",
    "Quran 112:1",
    "Quran ١١٢:١",
    "(١١٢:١)",
    "Surah 112:1",
    "Surah Al-Ikhlas verse 1",
    "Sura 112, verse 1",
    "الإخلاص ١١٢:١",
]


@pytest.mark.parametrize("form", FORMS)
def test_a_citation_form_is_read(form):
    found = quran.parse_citation(form)
    assert found is not None and found.surah == 112 and found.start in (1, None)


def test_surah_name_and_verse_is_read_as_that_surah():
    found = quran.parse_citation("Surah Al-Ikhlas, 1")
    assert (found.surah, found.start) == (112, 1)


def test_a_range_is_kept():
    found = quran.parse_citation("Q 2:255-256")
    assert (found.surah, found.start, found.end) == (2, 255, 256)


@pytest.mark.parametrize(
    "text",
    [
        "We meet at 3:15 on Friday",
        "The score was 2:1",
        "Ratio 112:1 of the mix",
        "Al-Fatiha 112:1",  # a name and a number that disagree are not a citation
        "A Q&A with 5 people",
        "(200:1)",  # no such surah
        "(112:9)",  # no such ayah
    ],
)
def test_ordinary_numbers_are_not_citations(text):
    assert quran.parse_citation(text) is None


def test_the_chat_parser_is_unchanged():
    # parse_reference reads whole requests; "(3:15)" in a sentence is not a Quran request.
    assert quran.parse_reference("(112:1)") is None
    assert quran.parse_reference("Q 112:1") is None
    assert quran.parse_reference("Quran 112:1").surah == 112


# ── linear time: any signed-in person can send a megabyte ─────────────────────


def seconds(call) -> float:
    start = time.perf_counter()
    call()
    return time.perf_counter() - start


SHAPES = {
    "times": "12:30 ",
    "pairs": "5:1 ",
    "brackets": "(9:30) ",
    "mixed": "Q 3:1, al-Fatiha 1:2 [2:3] ",
    "digits_only": "1:2:3:4:5 ",
    "names": "Surah Al-Ikhlas 112:1 and ",
}


@pytest.mark.parametrize("shape", list(SHAPES))
def test_a_megabyte_of_numbers_is_read_in_well_under_a_second(shape):
    line = SHAPES[shape] * (1_000_000 // len(SHAPES[shape]))
    assert seconds(lambda: quran.parse_citation(line)) < 1.0


@pytest.mark.parametrize("shape", ["times", "pairs", "mixed"])
def test_reading_time_grows_about_linearly(shape):
    small = SHAPES[shape] * (250_000 // len(SHAPES[shape]))
    big = SHAPES[shape] * (1_000_000 // len(SHAPES[shape]))
    quran.parse_citation(small)  # warm up
    low = max(seconds(lambda: quran.parse_citation(small)), 0.005)
    high = seconds(lambda: quran.parse_citation(big))
    assert high < low * 12  # 4x the text: about 4x the time, never 16x


def test_the_cited_lines_of_a_megabyte_line_do_not_stall_the_loop():
    from tadbir import muhasaba

    text = "12:30 " * 170_000 + "\nقل هو الله أحد الله الصمد"
    assert seconds(lambda: muhasaba._cited_lines(text)) < 2.0


def test_a_strict_check_runs_off_the_event_loop(monkeypatch):
    """The reading of a text is CPU work: a strict check does it in a thread, so a slow page
    never stalls other people (the backend has one event loop)."""
    from tadbir import muhasaba

    def slow(_text):
        time.sleep(0.4)  # blocking, as a heavy parse would be
        return []

    monkeypatch.setattr(muhasaba, "_cited_lines", slow)
    ticks: list[float] = []

    async def main():
        async def tick():
            while True:
                ticks.append(time.perf_counter())
                await asyncio.sleep(0.01)

        task = asyncio.create_task(tick())
        await asyncio.sleep(0.05)
        with pytest.raises(muhasaba.SourceDown):  # no Quran index here; the read still ran
            await muhasaba.scripture("قل هو الله أحد الله الصمد", strict=True)
        task.cancel()

    asyncio.run(main())
    gaps = [b - a for a, b in zip(ticks, ticks[1:], strict=False)]
    assert len(ticks) > 10 and max(gaps) < 0.2


@pytest.mark.parametrize(
    "form",
    [
        "Quran 9:30.",
        "Surah At-Tawbah 9:30.",
        "(Quran 9:30).",
        "Qur’an 9:30",
        "Qurʾan 9:30",
        "Qur'ān 9:30",
        "Qur’ān 9:30.",
        "QUR’AN 9:30",
    ],
)
def test_a_reference_ended_with_a_stop_or_spelled_with_an_apostrophe_is_read(form):
    """Round 6: "Quran 9:30." ended a sentence and read as nothing (then, as 9:9 for a surah
    name); "Qur’an" with a curly apostrophe, a modifier letter or a long vowel read as nothing."""
    assert quran.parse_citation(form) == quran.Reference(9, 30, 30)


def test_a_dotted_number_is_still_not_a_verse():
    assert quran.parse_citation("Quran 9:30.5 is a version") is None
