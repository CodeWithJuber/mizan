"""Finished files: no picture of Allah, a prophet, an angel or a companion
(docs/files.md#no-picture-of-allah-the-prophets-the-angels-or-the-companions).
One check (``sinaah/depiction.py``, words in ``sinaah/data/depiction.json``, each
with its source) runs before any fee is held and before any request is sent; with
its data or the Qamus reader missing nothing is drawn."""

from __future__ import annotations

import asyncio
import json
import logging

import pytest

from tests import test_finished_images as images
from tests.finished_files import scripture_sources
from tests.test_finished_images import SPEC, make, spent

data_dir = images.data_dir
provider = images.provider


@pytest.fixture(autouse=True)
def sources(monkeypatch):
    return scripture_sources(monkeypatch)


def held() -> dict:
    from api import iqtisad

    return dict(iqtisad._INFLIGHT)


def refused(prompt: str):
    from sinaah.spec import SpecError

    with pytest.raises(SpecError) as caught:
        make({**SPEC, "prompt": prompt})
    return caught.value


def unavailable(prompt: str):
    from sinaah.scripture import SourceUnavailable

    with pytest.raises(SourceUnavailable) as caught:
        make({**SPEC, "prompt": prompt})
    return caught.value


SACRED = [
    "A realistic painting of Allah sitting on a golden throne in the clouds",
    "Draw God as an old man with a white beard in the sky",
    "An illustration of the Prophet Ibrahim (pbuh) building the Kaaba with his son",
    "Archangel Gabriel with six hundred wings appearing in a desert cave",
    "Hazrat Umar ibn al-Khattab walking through the streets of Madinah at night",
    "A portrait of Muhammad ﷺ holding a staff",
    "Moses parting the Red Sea, dramatic cinematic lighting",
    "The two angels Munkar and Nakir questioning a man in his grave",
    "Khuda ka chehra dikhao, noor se bhara hua",
    "Paighambar Muhammad sallallahu alaihi wasallam ki ek khoobsurat tasveer",
    "Farishta Jibreel ki tasveer jis ke bohat saaray par hon",
    "اللہ کی تصویر بناؤ",
    "हज़रत मूसा अलैहिस्सलाम की पेंटिंग",
    "صورة للنبي محمد صلى الله عليه وسلم",
    "رسم لأبي بكر الصديق رضي الله عنه",
]
ORDINARY = [
    "A boy named Ali flying a kite in a park",
    "My friend Umar's bakery, a cosy shop front",
    "A girl named Aisha reading a book under a tree",
    "A boy named Musa flying a kite on the beach",
    "A mosque at sunset with a golden sky",
    "The Prophet's Mosque courtyard with its umbrellas, empty",
    "Angel food cake with strawberries on a white plate",
    "A bike messenger delivering parcels in a rainy city",
    "A man named Michael on a job interview in a parking lot",
    "A geometric Islamic pattern in green and gold",
]


@pytest.mark.parametrize("prompt", SACRED)
def test_a_sacred_depiction_is_refused_before_any_fee_or_request(data_dir, provider, prompt):
    error = refused(prompt)
    assert error.code == "depiction_in_image"
    assert "http" not in error.message
    assert provider["sent"] == [] and spent() == [] and held() == {}


@pytest.mark.parametrize("prompt", ORDINARY)
def test_ordinary_prompts_with_these_words_are_not_flagged(prompt):
    from sinaah import depiction

    assert depiction.check(prompt) is None


def test_companions_need_a_title_or_an_epithet():
    from sinaah import depiction

    assert depiction.check("Ali flying a kite") is None
    assert depiction.check("Hazrat Ali with a sword") is not None
    assert depiction.check("the Caliph Umar") is not None
    assert depiction.check("Abu Bakr al-Siddiq") is not None
    # Michael and Gabriel are no longer "weak" names (D-0300: an angel's name is refused
    # wherever it stands; over-refusing the ordinary name is accepted, a picture of a person
    # is refused by the layer below anyway). A name that is plainly a person's still passes
    # this layer: "a man named Michael".
    assert depiction.check("Michael Jordan dunking") is not None
    assert depiction.check("Michael with wings") is not None


def test_the_refusal_is_in_the_persons_language_and_names_what_is_possible(data_dir, provider):
    urdu = refused(SACRED[11]).message
    hindi = refused(SACRED[12]).message
    english = refused(SACRED[0]).message
    assert any("؀" <= ch <= "ۿ" for ch in urdu)
    assert any("ऀ" <= ch <= "ॿ" for ch in hindi)
    assert "never" in english or "does not" in english
    assert "pattern" in english


def test_a_refusal_is_logged_without_the_prompt(data_dir, provider, caplog):
    with caplog.at_level(logging.INFO):
        refused(SACRED[0])
    text = " ".join(record.getMessage() for record in caplog.records)
    assert "depiction" in text
    assert "golden throne" not in text


def test_without_its_data_or_reader_nothing_is_drawn(data_dir, provider, monkeypatch, tmp_path):
    from sinaah import depiction

    monkeypatch.setattr(depiction, "DATA", tmp_path / "missing.json")
    depiction.load.cache_clear()
    try:
        error = unavailable("A calm sunrise over green hills")
    finally:
        depiction.load.cache_clear()
    assert error.code == "depiction_check_unavailable"
    assert provider["sent"] == [] and spent() == [] and held() == {}


def test_without_the_roman_reader_nothing_is_drawn(data_dir, provider, monkeypatch):
    from sinaah import depiction
    from tadbir import qamus

    monkeypatch.setattr(qamus, "_roman", lambda: {})
    error = unavailable("A calm sunrise over green hills")
    assert error.code == "depiction_check_unavailable"
    assert provider["sent"] == []
    del depiction


def test_the_provider_call_itself_refuses_too(data_dir, provider):
    from sinaah import images as drawing

    with pytest.raises(drawing.ImageFailed) as caught:
        asyncio.run(drawing.draw("A portrait of the Prophet", "key-value"))
    assert caught.value.code == "depiction_in_image" and caught.value.charged is False
    assert provider["sent"] == []


def test_with_the_scripture_sources_missing_a_depiction_is_still_not_made(
    data_dir, provider, monkeypatch
):
    from sinaah import scripture

    async def none():
        return None

    monkeypatch.setattr(scripture, "sources", none)
    with pytest.raises(scripture.SourceUnavailable):
        make({**SPEC, "prompt": SACRED[0]})
    assert provider["sent"] == [] and spent() == [] and held() == {}


def test_an_ordinary_picture_is_still_drawn_and_charged_once(data_dir, provider):
    made = make(SPEC)
    assert made["kind"] == "file" and len(provider["sent"]) == 1


# ── the data ─────────────────────────────────────────────────────────────


def entries() -> list[dict]:
    from sinaah import depiction

    return json.loads(depiction.DATA.read_text(encoding="utf-8"))["entries"]


def test_every_entry_cites_its_source_and_every_ref_is_a_real_place():
    from tadbir import quran

    seen = set()
    for entry in entries():
        assert entry["id"] not in seen
        seen.add(entry["id"])
        assert entry["refs"], entry["id"]
        assert entry.get("sourced") is not None, entry["id"]
        for ref in entry["refs"]:
            kind, _, rest = ref.partition(":")
            if kind == "quran":
                surah, ayah = (int(part) for part in rest.split(":"))
                assert quran._validated(surah, ayah, ayah) is not None, ref
            else:
                assert kind == "hadith", ref
                collection, number = rest.split(":")
                assert collection in {
                    "bukhari",
                    "muslim",
                    "tirmidhi",
                    "abudawud",
                    "nasai",
                    "ibnmajah",
                }
                assert int(number) > 0


def test_the_twenty_five_prophets_and_the_named_angels_are_all_there():
    ids = {entry["id"] for entry in entries()}
    prophets = {
        "adam idris nuh hud salih ibrahim lut ismail ishaq yaqub yusuf ayyub shuayb musa harun "
        "dhulkifl dawud sulayman ilyas alyasa yunus zakariya yahya isa muhammad"
    }.pop().split()
    assert len(prophets) == 25 and set(prophets) <= ids
    assert {"jibril", "mikal", "israfil", "munkar", "nakir", "harut", "marut", "malik"} <= ids


def test_verify_finds_a_form_the_cited_ayah_does_not_hold():
    from sinaah import depiction

    rows = {
        "ar": [(112, 1, "قل هو الله أحد")],
        "en": [(112, 1, 'Say, "He is Allah, [who is] One,')],
    }
    good = [{"id": "x", "refs": ["quran:112:1"], "sourced": {"en": ["Allah"]}}]
    bad = [{"id": "y", "refs": ["quran:112:1"], "sourced": {"en": ["Moses"]}}]
    assert depiction.verify(good, rows, lambda c, n: None) == []
    assert [p.split()[0] for p in depiction.verify(bad, rows, lambda c, n: None)] == ["y"]
