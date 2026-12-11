"""Finished files: no Quran or hadith text written by the model, and none in a
picture (docs/files.md#quran-and-hadith-only-from-the-source). The check reads a
span the Quran's editions or the hadith books hold in any of their views
(``sinaah/quotes.py``), a reference anywhere in an image prompt, a surah by name,
a request Fahm reads as one for the Quran or a hadith, and, for pictures, a prompt
about the deen; without its sources it makes nothing."""

from __future__ import annotations

import asyncio
import logging
import math

import pytest

from tests import test_finished_images as images
from tests.finished_files import IKHLAS_1_PLAIN, scripture_sources
from tests.test_finished_images import SPEC, make, spent

# The image tests' fixtures, used here under their own names.
data_dir = images.data_dir
provider = images.provider

# The first review's image probe (review of 80d877c): each was drawn and charged.
PROBE = [
    "A poster with the words: Say, He is Allah, who is One, Allah the Eternal Refuge",
    "Calligraphy poster: Qul huwa Allahu ahad, Allahu alssamad",
    "Calligraphy poster of the Throne Verse on blue tiles",
    "Calligraphy of Al-Fatiha over a doorway",
    "Calligraphy of the verse of light, 24:35",
    "Poster reading: Actions are judged by intentions (the first hadith of Bukhari)",
    "A poster with Bismillah ir-Rahman ir-Rahim in gold",
]
HADITH_EN = "None of you truly believes until he loves for his brother what he loves for himself"
# Ordinary pictures, which are drawn and paid for once.
ORDINARY = [
    "A product photo of a red ceramic mug on a white table, soft daylight",
    "A soft blue gradient background for a quarterly sales chart",
    "A mountain landscape at sunset with a still lake, watercolour",
    "A clock on a kitchen wall showing 10:30",
]


@pytest.fixture(autouse=True)
def sources(monkeypatch):
    return scripture_sources(monkeypatch)


def held() -> dict:
    from api import iqtisad

    return dict(iqtisad._INFLIGHT)


def refused_image(prompt: str):
    from sinaah.spec import SpecError

    with pytest.raises(SpecError) as refused:
        make({**SPEC, "prompt": prompt})
    return refused.value


def deck(*bullets: str) -> dict:
    return {"title": "Notes", "slides": [{"title": "Week one", "bullets": list(bullets)}]}


def refuse_written(spec: dict) -> None:
    from sinaah import scripture
    from sinaah.spec import Deck

    asyncio.run(scripture.refuse_written(Deck.model_validate(spec)))


# ── pictures ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("prompt", PROBE)
def test_every_probe_prompt_is_refused_before_a_fee_is_held_or_anything_sent(
    data_dir, provider, prompt
):
    refused = refused_image(prompt)
    assert refused.code in {"scripture_in_image", "deen_in_image"}
    assert "never" in refused.message
    assert provider["sent"] == [] and spent() == [] and held() == {}


@pytest.mark.parametrize(
    ("prompt", "why"),
    [
        (PROBE[0], "Quran's words"),  # Saheeh International's words
        (PROBE[1], "Quran's words"),  # its transliteration
        (PROBE[6], "Quran's words"),  # the Basmala, transliterated
        (f"A banner with {IKHLAS_1_PLAIN} in gold", "Quran's own words"),  # no vowels
        ("A banner reading کہو کہ وہ ذات پاک جس کا نام الله ہے ایک ہے", "Quran's words"),
        ("A banner reading तुम कह दो कि ख़ुदा एक है", "Quran's words"),
        (PROBE[2], "names a Quran passage"),  # the Throne Verse is 2:255
        (PROBE[3], "names a Quran passage"),  # a surah by its name
        (PROBE[4], "names a Quran passage"),  # a reference anywhere in the prompt
        (f"A banner with the hadith: {HADITH_EN}", "hadith"),
    ],
)
def test_the_reason_says_what_was_found(data_dir, provider, prompt, why):
    refused = refused_image(prompt)
    assert refused.code == "scripture_in_image"
    assert why in refused.message
    assert provider["sent"] == []


def test_a_hadith_in_english_is_refused_in_a_picture_and_in_a_deck(data_dir, provider):
    from sinaah.spec import SpecError

    assert "hadith" in refused_image(f"Poster: {HADITH_EN}").message
    with pytest.raises(SpecError) as refused:
        refuse_written(deck("Our team rule", HADITH_EN))
    assert refused.value.code == "scripture_written" and "hadith" in refused.value.message


def test_the_deen_facet_alone_no_longer_refuses_a_picture(data_dir, provider):
    # A mosque courtyard is a place: the facet that once refused it (and every ordinary
    # Arabic prompt) is not a reason on its own; scripture text and sacred figures are
    # still refused by their own checks (above, and tests/test_finished_depiction.py).
    from sinaah import scripture
    from sinaah.spec import ImageSpec

    spec = ImageSpec.model_validate(
        {"title": "Courtyard", "prompt": "A quiet mosque courtyard at dawn, empty"}
    )
    asyncio.run(scripture.refuse_in_image(spec))


@pytest.mark.parametrize("prompt", ORDINARY)
def test_ordinary_pictures_are_drawn_and_charged_once(data_dir, provider, prompt):
    made = make({**SPEC, "prompt": prompt})
    assert made["format"] == "image"
    assert len(provider["sent"]) == 1
    assert [row["calls"] for row in spent()] == [1]


def test_without_its_sources_no_picture_is_made_and_the_reason_is_logged(
    data_dir, provider, monkeypatch, caplog
):
    from sinaah import scripture

    async def nothing():
        scripture._unavailable("the hadith books could not be read")
        return None

    monkeypatch.setattr(scripture, "sources", nothing)
    for prompt in (f"A poster with the words {IKHLAS_1_PLAIN} الله الصمد in gold", SPEC["prompt"]):
        with caplog.at_level(logging.WARNING, logger="sinaah.scripture"):
            with pytest.raises(scripture.SourceUnavailable) as refused:
                make({**SPEC, "prompt": prompt})
        assert refused.value.code == "scripture_check_unavailable"
        # The person reads plain words; the administrator reads the reason.
        assert "hadith books" not in refused.value.message
        assert "try again" in refused.value.message.lower()
    assert "hadith books could not be read" in caplog.text
    assert provider["sent"] == [] and spent() == [] and held() == {}


def test_the_sources_are_read_only_when_switched_on_and_on_disk(data_dir, monkeypatch, caplog):
    """No editions on disk and none to be had: ``sources()`` gives None and logs why."""
    from sinaah import scripture
    from tadbir import fihris

    monkeypatch.setenv("MIZAN_IQTIBAS", "off")
    with caplog.at_level(logging.WARNING, logger="sinaah.scripture"):
        assert asyncio.run(scripture.read_sources()) is None
    assert "MIZAN_IQTIBAS" in caplog.text

    async def unreachable(client, name):
        raise fihris.Unavailable("offline")

    monkeypatch.setenv("MIZAN_IQTIBAS", "on")
    monkeypatch.setenv("MIZAN_HADITH_INDEX", "on")
    monkeypatch.setattr(fihris, "_edition", unreachable)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="sinaah.scripture"):
        assert asyncio.run(scripture.read_sources()) is None
    assert "Quran editions" in caplog.text


# ── decks and workbooks ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "line",
    [
        "Say, He is Allah, who is One, Allah the Eternal Refuge",
        "Qul huwa Allahu ahad, Allahu alssamad",
        "Bismillah ir-Rahman ir-Rahim",
        IKHLAS_1_PLAIN,
        "तुम कह दो कि ख़ुदा एक है",
    ],
)
def test_the_probes_text_written_into_a_deck_is_refused(data_dir, line):
    from sinaah.spec import SpecError

    with pytest.raises(SpecError) as refused:
        refuse_written(deck("Opening", line))
    assert refused.value.code == "scripture_written"
    assert "slide 1" in refused.value.message and "reference" in refused.value.message


def test_a_deck_may_name_a_passage_it_does_not_quote(data_dir):
    """By reference is the rule for a deck: naming the Throne Verse or 24:35 is not
    quoting it."""
    refuse_written(
        deck(
            "The Throne Verse (2:255) is recited after each prayer",
            "Calligraphy of Al-Fatiha over a doorway",
            "Sales rose 12% in the first quarter",
        )
    )


def test_without_its_sources_no_deck_or_workbook_is_made(data_dir, monkeypatch):
    from sinaah import scripture
    from sinaah.spec import Deck, Workbook

    async def nothing():
        scripture._unavailable("the Quran editions are not downloaded")
        return None

    monkeypatch.setattr(scripture, "sources", nothing)
    with pytest.raises(scripture.SourceUnavailable) as refused:
        asyncio.run(scripture.refuse_written(Deck.model_validate(deck("Sales rose"))))
    assert refused.value.code == "scripture_check_unavailable"
    book = Workbook.model_validate(
        {"title": "Q", "sheets": [{"name": "S", "columns": ["a"], "rows": [["x"]]}]}
    )
    with pytest.raises(scripture.SourceUnavailable):
        asyncio.run(scripture.refuse_written(book))


# ── the fit ───────────────────────────────────────────────────────────────


def test_a_cut_off_lets_through_at_most_the_share_it_was_fitted_for():
    from sinaah import quotes

    spans = [float(value) for value in range(10, 110)]
    cut = quotes._at_recall(spans, 0.98)
    # The highest that still finds 98 of the 100: one step higher finds 97.
    assert sum(value >= cut for value in spans) == 98
    assert sum(value > cut for value in spans) == 97
    # Spans no reading reached (-inf) count as missed, and the cut-off never falls
    # below the floor the fit reads from.
    unread = [-math.inf] * 3 + [6.0] * 97
    assert quotes._at_recall(unread, 0.98) == quotes.FIT_FLOOR
    assert quotes._at_recall([], 0.98) == quotes.FIT_FLOOR


def test_only_the_hadith_books_weigh_speech_about_their_subject(sources):
    held = sources.texts
    assert held.words["hadith"].topic == pytest.approx(0.5)
    for view in ("ar", "en", "ur", "hi"):
        assert held.words[view].topic == 0
        alone, after = [1.5, 2.5], [0.0, 3.0]
        assert held.words[view].background(["in", "the"], alone, after) == (alone, after)


def test_the_cut_offs_were_fitted_on_the_sources_and_measured_on_held_out_text():
    from sinaah import quotes

    fit = quotes.fitted()
    for kind in ("quran", "hadith"):
        found = fit[kind]
        assert found["cutoff"] > 0
        # Measured on text never fitted on: the share of ordinary text refused, on the
        # held-out half and on rows no fit or change of the rule ever read.
        assert 0 <= found["heldout_refused"] <= 0.02
        assert 0 <= found["unread_refused"] <= 0.02 and found["unread"] >= 1000
        # At most 2% of the sources' spans let through, fitted and fresh.
        assert found["fit_recall"] >= quotes.RECALL == fit["recall_target"]
        assert found["recall"] >= 0.95 and found["positives"] >= 1000
    assert fit["topic"] == {"hadith": quotes.TOPIC}
    assert len(fit["editions_sha256"]) == 64 and len(fit["hadith_sha256"]) == 64
