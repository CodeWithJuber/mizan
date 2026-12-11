"""How a citation is written in a page or a document (``quran.parse_citation``): the
forms people write under a quoted ayah. It extends ``quran.parse_reference``, which the
chat uses on whole requests and so stays as strict as it was."""

from __future__ import annotations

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
