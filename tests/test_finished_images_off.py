"""Image generation is off until an administrator turns it on (docs/files.md#images-off).

No guard of the picture's content has met its bars (docs/files.md), so a picture is
drawn only where the person who runs the server chose to allow it. Off: a typed
refusal before the scripture check, the key, the model list and any fee; decks,
spreadsheets and documents are untouched."""

from __future__ import annotations

import asyncio

import pytest

from tests import test_finished_images as base
from tests.finished_files import scripture_sources

SPEC, as_person, make, spent = base.SPEC, base.as_person, base.make, base.spent
provider = base.provider  # the offline image provider fixture
_images_on = base.data_dir  # the files fixture (which turns pictures on)

SENTENCE = "Making pictures is not turned on on this server."


@pytest.fixture(autouse=True)
def _sources(monkeypatch):
    scripture_sources(monkeypatch)


@pytest.fixture
def data_dir(_images_on, monkeypatch):
    """The finished-files fixtures (which turn pictures on) with the setting unset."""
    monkeypatch.delenv("MIZAN_IMAGE_GENERATION", raising=False)
    return _images_on


def test_it_is_off_by_default_and_a_setting_of_the_administrator(monkeypatch):
    monkeypatch.delenv("MIZAN_IMAGE_GENERATION", raising=False)
    from runtime_settings import SETTINGS
    from sinaah import images

    assert images.enabled() is False
    setting = next(s for s in SETTINGS if s.key == "MIZAN_IMAGE_GENERATION")
    assert setting.default == "off" and set(setting.choices) == {"off", "on"}


@pytest.mark.parametrize("value", ["", "off", "OFF", "yes", "1", "garbage"])
def test_only_on_turns_it_on(monkeypatch, value):
    from sinaah import images

    monkeypatch.setenv("MIZAN_IMAGE_GENERATION", value)
    assert images.enabled() is False
    monkeypatch.setenv("MIZAN_IMAGE_GENERATION", "on")
    assert images.enabled() is True


def test_off_refuses_with_a_code_before_anything_is_asked_or_charged(data_dir, provider):
    from sinaah.spec import SpecError

    with pytest.raises(SpecError) as refused:
        make(SPEC)
    assert refused.value.code == "images_off"
    assert refused.value.message == SENTENCE
    assert provider["sent"] == [] and provider["listed"] == []
    assert spent() == []


def test_off_the_tool_answers_plainly(data_dir, provider):
    from security.auth import reset_principal
    from skills.builtin.sinaah_files import SinaahFilesSkill

    binding = as_person("alice")
    try:
        answer = asyncio.run(SinaahFilesSkill().make_image(dict(SPEC)))
    finally:
        reset_principal(binding)
    assert answer == {"error": SENTENCE, "code": "images_off"}
    assert provider["sent"] == [] and spent() == []


def test_off_even_a_forbidden_prompt_gets_the_same_plain_answer(data_dir, provider):
    from sinaah.spec import SpecError

    with pytest.raises(SpecError) as refused:
        make({"title": "A cat", "prompt": "a cat on a sofa"})
    assert refused.value.code == "images_off"


def test_a_deck_still_builds_while_images_are_off(data_dir):
    from sinaah import service
    from sinaah.spec import Deck

    deck = Deck.model_validate(
        {"title": "Plan", "slides": [{"title": "One", "bullets": ["a", "b"]}]}
    )
    made = asyncio.run(service.make_slides("alice", deck))
    assert made["format"] == "slides"


def test_on_brings_back_the_picture(data_dir, provider, monkeypatch):
    monkeypatch.setenv("MIZAN_IMAGE_GENERATION", "on")
    made = make(SPEC)
    assert made["format"] == "image" and len(provider["sent"]) == 1
    assert spent() != []


def test_draw_itself_refuses_when_off(data_dir, provider):
    from sinaah import images

    with pytest.raises(images.ImageFailed) as refused:
        asyncio.run(images.draw(SPEC["prompt"], "k", "m"))
    assert refused.value.code == "images_off" and refused.value.charged is False
    assert provider["sent"] == []


def test_the_setting_states_the_measured_numbers_plainly():
    """What an administrator reads before turning pictures on (same numbers as
    docs/files.md#the-request-read-by-nli)."""
    from pathlib import Path

    from runtime_settings import SETTINGS

    text = next(s for s in SETTINGS if s.key == "MIZAN_IMAGE_GENERATION").description
    for needed in ("62.2%", "95%", "12.1%", "5%", "2 of 18", "not checked", "short phrase"):
        assert needed in text, needed
    assert "MIZAN refuses a picture of a person" not in text  # it does not claim more
    docs = (Path(__file__).resolve().parent.parent / "docs" / "files.md").read_text("utf-8")
    for number in ("62.2%", "12.1%", "14/116", "2/18"):
        assert number in docs
