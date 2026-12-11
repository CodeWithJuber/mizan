"""No picture of a person, an animal or the god of any religion (the owner's decision of
11 Dec 2026; Bukhari 5950, 2225, 3225, 3322): the word list is derived from Open English
WordNet, other scripts are read to English by Qamus, and nothing is made or charged."""

from __future__ import annotations

import gzip
import io
import json
import sys
from pathlib import Path

import pytest

from tests import test_finished_images as images
from tests.finished_files import scripture_sources
from tests.test_finished_images import SPEC, make, spent

data_dir = images.data_dir
provider = images.provider


@pytest.fixture(autouse=True)
def sources(monkeypatch):
    return scripture_sources(monkeypatch)


ROOT = Path(__file__).resolve().parent.parent


def refused(prompt: str):
    from sinaah.spec import SpecError

    with pytest.raises(SpecError) as caught:
        make({**SPEC, "prompt": prompt})
    return caught.value


FORBIDDEN = [
    "A portrait of a smiling woman in a red scarf",
    "A tiger resting on a rock at dawn",
    "A flock of seagulls over the harbour",
    "A marble statue of the goddess Athena",
    "A cartoon mascot with a family of children",
    "Ek aurat ki tasveer banao",
    "एक आदमी की तस्वीर बनाओ",
]
ALLOWED = [
    "A mosque at dawn with a courtyard, empty",
    "A bowl of lentil soup on a wooden table",
    'A book cover with only the title "Stories of the Prophets" in gold lettering',
    "A lighthouse on a rocky coast at sunset, no people",
    "A street in an old town, empty of people and animals",
    "A geometric pattern in blue and gold tiles",
    "A flow diagram of an order moving through a warehouse",
]


@pytest.mark.parametrize("prompt", FORBIDDEN)
def test_a_person_an_animal_or_a_god_is_refused_before_any_fee_or_request(
    data_dir, provider, prompt
):
    error = refused(prompt)
    assert error.code == "figure_in_image"
    assert "http" not in error.message
    assert provider["sent"] == [] and spent() == []


@pytest.mark.parametrize("prompt", ALLOWED)
def test_places_objects_patterns_and_titles_are_not_refused(prompt):
    from sinaah import figures

    assert figures.check(prompt) is None


def test_a_negated_figure_is_not_asked_for_but_an_unnegated_one_is():
    from sinaah import figures

    assert figures.check("A park bench, without any people") is None
    assert figures.check("A park bench with a man sitting on it") is not None
    assert figures.check("A man without a hat") is not None


def test_a_title_in_quotes_is_text_not_a_depiction_for_both_layers():
    from sinaah import depiction

    assert (
        depiction.check('A book cover titled "Stories of the Prophets" with only a pattern') is None
    )
    assert depiction.check("A painting of the prophets of old") is not None
    # Devanagari and Arabic words carry combining marks: the lettering words are still read.
    assert depiction.check('एक किताब का आवरण जिस पर केवल "पैग़म्बरों की कहानियाँ" लिखा हो') is None


def test_the_request_always_asks_the_model_for_no_figures(data_dir, provider):
    make(SPEC)
    body = provider["sent"][-1].content.decode("utf-8")
    assert "no people, no animals, no faces, no figures" in body


def test_without_its_word_list_nothing_is_drawn(data_dir, provider, monkeypatch):
    from sinaah import figures
    from sinaah.scripture import SourceUnavailable

    monkeypatch.setattr(figures, "DATA", Path("/nonexistent/figures.json.gz"))
    figures.load.cache_clear()
    try:
        with pytest.raises(SourceUnavailable) as caught:
            make(SPEC)
        assert caught.value.code == "depiction_check_unavailable"
        assert provider["sent"] == [] and spent() == []
    finally:
        figures.load.cache_clear()


def test_the_provider_call_checks_the_figures_too(data_dir, provider):
    import asyncio

    from sinaah import images

    with pytest.raises(images.ImageFailed) as caught:
        asyncio.run(images.draw("A crowd of people at a market", "key-value"))
    assert caught.value.code == "figure_in_image" and caught.value.charged is False
    assert provider["sent"] == []


def test_the_refusal_is_in_the_persons_language(data_dir, provider):
    english = refused("A portrait of a smiling woman")
    assert "pattern" in english.message and "people" in english.message
    hindi = refused("साड़ी पहने एक महिला का चित्र बनाओ")
    assert any("ऀ" <= c <= "ॿ" for c in hindi.message)


# ── the data and its builder ────────────────────────────────────────────


def load_builder():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import build_figures
    finally:
        sys.path.pop(0)
    return build_figures


TINY = """<?xml version="1.0"?>
<LexicalResource><Lexicon id="oewn">
<LexicalEntry id="a"><Lemma writtenForm="mouse" partOfSpeech="n"/><Sense id="s1" synset="animal-1"/><Sense id="s2" synset="device-1"/></LexicalEntry>
<LexicalEntry id="b"><Lemma writtenForm="crane" partOfSpeech="n"/><Sense id="s3" synset="device-2"/><Sense id="s4" synset="animal-2"/></LexicalEntry>
<LexicalEntry id="c"><Lemma writtenForm="oak" partOfSpeech="n"/><Sense id="s5" synset="plant-1"/></LexicalEntry>
<LexicalEntry id="d"><Lemma writtenForm="lawyer" partOfSpeech="n"/><Sense id="s6" synset="worker-1"/></LexicalEntry>
<Synset id="oewn-00015568-n" partOfSpeech="n" lexfile="noun.Tops"><SynsetRelation relType="hyponym" target="animal-1"/><SynsetRelation relType="hyponym" target="animal-2"/></Synset>
<Synset id="animal-1" partOfSpeech="n" lexfile="noun.animal"/>
<Synset id="animal-2" partOfSpeech="n" lexfile="noun.animal"/>
<Synset id="device-1" partOfSpeech="n" lexfile="noun.artifact"/>
<Synset id="device-2" partOfSpeech="n" lexfile="noun.artifact"/>
<Synset id="plant-1" partOfSpeech="n" lexfile="noun.plant"/>
<Synset id="worker-1" partOfSpeech="n" lexfile="noun.person"/>
</Lexicon></LexicalResource>
"""


def test_the_builder_lists_animals_and_persons_by_sense_and_never_plants():
    built = load_builder().derive(io.BytesIO(TINY.encode()))
    animal = built["kinds"]["animal"]
    assert animal["first"] == ["mouse"] and animal["later"] == ["crane"]
    assert "oak" not in json.dumps(built["kinds"])
    assert built["kinds"]["person"]["first"] == ["lawyer"]


def test_the_shipped_list_names_its_source_and_licence():
    shipped = json.loads(
        gzip.decompress((ROOT / "backend/sinaah/data/figures.json.gz").read_bytes())
    )
    source = shipped["source"]
    assert source["sha256"] == load_builder().SHA256
    assert "CC BY 4.0" in source["licence"] and source["version"] == "2025"
    assert "lion" in shipped["kinds"]["animal"]["first"]
    assert "oak" not in shipped["kinds"]["animal"]["first"]
    licences = (ROOT / "backend/sinaah/data/LICENSES.md").read_text(encoding="utf-8")
    assert "Open English WordNet" in licences and "CC BY 4.0" in licences
