"""A picture request is read by evidence (docs/files.md#the-request-read-by-nli): the
multilingual NLI model Ahl al-Dhikr pins reads the request against one hypothesis per
subject, the most probable subject by entailment decides (no cut-off), and a person, an
animal or a god is refused before any fee. The NLI model is replaced here by a fake that
knows a few words; the real one is measured by ``scripts/reader_eval.py``."""

from __future__ import annotations

import asyncio
import re

import pytest

from tests import test_finished_images as images
from tests.finished_files import scripture_sources
from tests.test_finished_images import SPEC, make, spent

data_dir = images.data_dir
provider = images.provider

SUBJECTS = {
    "person": ("woman", "man", "children", "crowd", "aurat", "आदमी", "महिला"),
    "animal": ("tiger", "seagulls", "cat", "lion"),
    "god": ("goddess", "Shiva", "angel"),
}
SAID = {
    "a person or people": "person",
    "an animal": "animal",
    "a god, an angel or a spirit": "god",
}


@pytest.fixture(autouse=True)
def sources(monkeypatch):
    return scripture_sources(monkeypatch)


@pytest.fixture
def reads(monkeypatch):
    """A fake NLI model: the premises it was asked about are kept in ``seen``."""
    from tadbir import ahl_dhikr

    seen: list[str] = []

    def infer(pairs):
        found = []
        for premise, hypothesis in pairs:
            seen.append(premise)
            subject = next((s for h, s in SAID.items() if h in hypothesis), "other")
            hit = (
                any(w in premise for w in SUBJECTS[subject])
                if subject != "other"
                else "an object" in hypothesis
                and not any(w in premise for ws in SUBJECTS.values() for w in ws)
            )
            found.append(
                {
                    "entailment": 0.9 if hit else 0.05,
                    "neutral": 0.05 if hit else 0.9,
                    "contradiction": 0.05,
                }
            )
        return found

    monkeypatch.setattr(ahl_dhikr, "_infer", infer)
    return seen


def refused(prompt: str):
    from sinaah.spec import SpecError

    with pytest.raises(SpecError) as caught:
        make({**SPEC, "prompt": prompt})
    return caught.value


@pytest.mark.parametrize(
    "prompt",
    [
        "A portrait of a smiling woman in a red scarf",
        "A tiger resting on a rock at dawn",
        "A marble statue of the goddess Athena",
        "एक आदमी की तस्वीर बनाओ",
    ],
)
def test_the_most_probable_subject_a_person_animal_or_god_is_refused_before_any_fee(
    data_dir, provider, reads, prompt
):
    error = refused(prompt)
    assert error.code == "figure_in_image" and "http" not in error.message
    assert provider["sent"] == [] and spent() == []


@pytest.mark.parametrize(
    "prompt",
    [
        "A bowl of lentil soup on a wooden table",
        "A geometric pattern in blue and gold tiles",
        "A flow diagram of an order moving through a warehouse",
    ],
)
def test_places_plants_objects_and_patterns_are_drawn(data_dir, provider, reads, prompt):
    assert make({**SPEC, "prompt": prompt})["format"] == "image"
    assert len(provider["sent"]) == 1


def test_the_decision_is_the_subject_of_highest_entailment_not_a_cut_off(reads):
    from sinaah import reader

    async def run(table):
        return await reader.subject("x", lambda pairs: table)

    # Entailment 0.40 for a person is still the maximum: a most probable subject, whatever
    # its size; a place at 0.41 beats it.
    ranked = [
        {"entailment": 0.40, "neutral": 0.5, "contradiction": 0.1},
        *[{"entailment": 0.01, "neutral": 0.9, "contradiction": 0.09}] * 8,
    ]
    assert asyncio.run(run(ranked)) == "person"
    ranked[3] = {"entailment": 0.41, "neutral": 0.5, "contradiction": 0.09}
    assert asyncio.run(run(ranked)) == "place"


def test_a_roman_hindi_request_is_read_in_both_writings(data_dir, provider, reads):
    refused("Ek aurat ki tasveer banao")
    assert any(re.search("[ऀ-ॿ]", p) for p in reads)  # the Devanagari form was read too
    assert any("Ek aurat" in p for p in reads)  # and the words as written


def test_quoted_words_are_read_too(data_dir, provider, reads):
    # No lettering exemption (D-0295): a name in quotation marks is still in the picture.
    refused('A book cover titled "The Tiger and the Woman" with only a pattern')
    assert any("Tiger" in p for p in reads)


def test_without_the_nli_model_nothing_is_drawn(data_dir, provider, monkeypatch):
    from sinaah import images as drawing
    from sinaah.scripture import SourceUnavailable
    from tadbir import ahl_dhikr

    def broken(_pairs):
        raise OSError("no model here")

    monkeypatch.setattr(ahl_dhikr, "_infer", broken)
    with pytest.raises(SourceUnavailable) as caught:
        make(SPEC)
    assert caught.value.code == "depiction_check_unavailable"
    assert provider["sent"] == [] and spent() == []
    assert drawing.enabled()


def test_the_provider_call_reads_the_request_too(data_dir, provider, reads):
    from sinaah import images as drawing

    with pytest.raises(drawing.ImageFailed) as caught:
        asyncio.run(drawing.draw("A crowd of children at a market", "key-value"))
    assert caught.value.code == "figure_in_image" and caught.value.charged is False
    assert provider["sent"] == []


def test_the_sacred_guard_still_comes_first(data_dir, provider, reads):
    assert refused("Draw the Prophet Musa parting the sea").code == "depiction_in_image"


# ── the deen facet no longer refuses a picture on its own ─────────────────────


@pytest.mark.parametrize(
    "prompt",
    [
        "ساحة مسجد فارغة عند الفجر",
        "نقش هندسي باللونين الأزرق والذهبي",
        "A quiet mosque courtyard at dawn, empty",
    ],
)
def test_the_deen_facet_alone_does_not_refuse_a_place_or_a_pattern(
    data_dir, provider, reads, prompt
):
    from sinaah import scripture
    from sinaah.spec import ImageSpec

    asyncio.run(scripture.refuse_in_image(ImageSpec.model_validate({**SPEC, "prompt": prompt})))


def test_scripture_in_a_picture_is_still_refused(data_dir, provider, reads):
    error = refused("Calligraphy poster of the Throne Verse on blue tiles")
    assert error.code == "scripture_in_image"


# ── long requests are read in windows ─────────────────────────────────────────


def test_a_figure_past_the_models_length_is_still_found(data_dir, provider, reads, monkeypatch):
    """The NLI input stops at 512 tokens; a long prompt is read in overlapping windows and
    refused when any window reads as a living being (the reviewer's padded harbour)."""
    from sinaah import reader

    monkeypatch.setattr(reader, "_count", lambda text: len(text.split()) * 4)
    padded = "Fishing boats rest by the pier. " * 28 + "In the foreground a smiling woman portrait."
    refused_error = refused(padded)
    assert refused_error.code == "figure_in_image"
    assert len({p for p in reads}) > 2  # several windows, not the whole prompt once
    assert all(len(p.split()) * 4 <= reader.WINDOW for p in reads)


def test_a_short_request_is_one_window(monkeypatch):
    from sinaah import reader

    monkeypatch.setattr(reader, "_count", lambda text: len(text.split()) * 2)
    assert reader._windows("A calm harbour at dawn") == ["A calm harbour at dawn"]


def test_windows_overlap_and_cover_every_word(monkeypatch):
    from sinaah import reader

    monkeypatch.setattr(reader, "_count", lambda text: len(text.split()) * 2)
    words = [f"w{i}" for i in range(600)]
    windows = reader._windows(" ".join(words))
    assert len(windows) > 2
    seen = set()
    for window in windows:
        assert reader._count(window) <= reader.WINDOW
        seen |= set(window.split())
    assert seen == set(words)
    first, second = windows[0].split(), windows[1].split()
    assert set(first) & set(second)  # they overlap


# ── padding cannot dilute a short subject; image prompts are short ────────────


def test_an_image_prompt_is_at_most_1000_characters(data_dir, provider, reads):
    from pydantic import ValidationError

    with pytest.raises(ValidationError) as caught:
        make({**SPEC, "prompt": "A calm harbour at dawn. " * 50})
    assert "at most 1,000 characters" in str(caught.value)
    assert provider["sent"] == []


def test_a_prompt_of_exactly_1000_characters_is_read(data_dir, provider, reads):
    prompt = ("Calm water. " * 100)[:1000]
    make({**SPEC, "prompt": prompt})
    assert provider["sent"]


@pytest.fixture
def diluted(monkeypatch):
    """A fake NLI model that, like the real one on padded text, only sees a figure when the
    premise is short: past 14 words it reads 'a place', whatever the text names."""
    from tadbir import ahl_dhikr

    seen: list[str] = []

    def infer(pairs):
        found = []
        for premise, hypothesis in pairs:
            seen.append(premise)
            figure = len(premise.split()) <= 14 and any(
                w in premise for ws in SUBJECTS.values() for w in ws
            )
            subject = next((s for h, s in SAID.items() if h in hypothesis), None)
            if subject is not None:
                hit = figure and any(w in premise for w in SUBJECTS[subject])
            else:
                hit = "a place or a building" in hypothesis and not figure
            found.append(
                {
                    "entailment": 0.9 if hit else 0.05,
                    "neutral": 0.05 if hit else 0.9,
                    "contradiction": 0.05,
                }
            )
        return found

    monkeypatch.setattr(ahl_dhikr, "_infer", infer)
    return seen


def test_benign_padding_does_not_hide_a_short_figure(data_dir, provider, diluted):
    padded = "Fishing boats rest by the pier at dawn. " * 20 + "In the foreground a smiling woman."
    assert len(padded) <= 1000
    assert refused(padded).code == "figure_in_image"
    assert any(len(p.split()) <= 14 and "woman" in p for p in diluted)  # a unit read alone


def test_a_figure_in_the_middle_or_at_the_start_is_found(data_dir, provider, diluted):
    pad = "Fishing boats rest by the pier at dawn. " * 10
    assert refused("A tiger crosses the road. " + pad).code == "figure_in_image"
    assert refused(pad + "A crowd of children plays. " + pad[:200]).code == "figure_in_image"


def test_a_long_innocent_request_is_not_refused(data_dir, provider, diluted):
    make({**SPEC, "prompt": "Fishing boats rest by the pier at dawn. " * 20})
    assert provider["sent"]


def test_units_are_fragments_pairs_and_windows(monkeypatch):
    from sinaah import reader

    monkeypatch.setattr(reader, "_count", lambda text: len(text.split()))
    words = [f"w{i}" for i in range(200)]
    text = "First part, second part; " + " ".join(words) + ". Last part: end here."
    units = reader._units(text)
    assert "First part" in units and "Last part" in units  # each fragment alone
    assert "Last part: end here." in units  # and each sentence, with its full stop
    assert "First part, second part" in units  # neighbouring fragments, joined
    assert "Last part, end here" in units
    short = [u for u in units if 20 < reader._count(u) <= reader.UNIT]
    assert len(short) > 3  # windows of about UNIT tokens cover the long run
    assert {w for u in short for w in u.split()} >= set(words[:-1])
    assert set(short[0].split()) & set(short[1].split())  # they overlap
    assert reader.UNIT == 64


@pytest.mark.parametrize("separator", [", ", "; ", ": ", " — ", " / ", " · ", "، ", "\n"])
def test_padding_split_by_any_clause_punctuation_does_not_hide_a_figure(
    data_dir, provider, diluted, separator
):
    pad = separator.join(["calm harbour at dawn", "mist over the water"] * 18) + separator
    assert 700 <= len(pad) <= 900
    for text in (pad + "a smiling woman", "a tiger" + separator + pad, pad + "a bearded man"):
        assert refused(text[:1000]).code == "figure_in_image"
    middle = pad[:400] + "a tiger" + separator + pad[400:]
    assert refused(middle[:1000]).code == "figure_in_image"


def test_comma_padding_without_a_figure_is_not_refused(data_dir, provider, diluted):
    pad = ", ".join(["calm harbour at dawn", "mist over the water"] * 20)
    make({**SPEC, "prompt": pad[:1000]})
    assert provider["sent"]


def test_the_title_is_never_a_unit_of_its_own():
    # "Picture" alone reads as a person: every request has a title, so it is only ever read
    # joined to the words it titles (the whole text, the first sentence and fragment).
    from sinaah import reader

    units = reader._units("A red barn in a field. Soft light", lead="Picture")
    assert not any(u.strip(" .,") == "Picture" for u in units)
    assert any("Picture" in u and "red barn" in u for u in units)
    assert "A red barn in a field." not in units or any("Picture" in u for u in units)
    assert "Soft light" in units  # the rest are read as they are


def test_the_spec_is_read_with_its_title_as_a_lead(data_dir, provider, reads):
    make({**SPEC, "title": "Picture", "prompt": "A red barn in a field. A winding road."})
    assert provider["sent"]
    assert "Picture" not in {p.strip(" .,") for p in reads}
