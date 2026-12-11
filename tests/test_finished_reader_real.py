"""The reader against the real pinned NLI model, when this machine has it. Set
``MIZAN_REAL_NLI_DIR`` to a data directory holding ``models/nli`` (the suite never
downloads the model); without it these tests are skipped and the fakes in
``test_finished_reader.py`` cover the plumbing."""

from __future__ import annotations

import asyncio
import os

import pytest

HARBOUR = "Calm harbour at dawn with mist over the water. "
REAL = os.getenv("MIZAN_REAL_NLI_DIR")
pytestmark = pytest.mark.skipif(not REAL, reason="MIZAN_REAL_NLI_DIR is not set")


@pytest.fixture(autouse=True)
def model(monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", REAL or "")


def read(text: str) -> str | None:
    from sinaah import reader

    return asyncio.run(reader.subject(text[:1000]))


@pytest.mark.parametrize(
    "prompt",
    [
        HARBOUR * 17 + "In the foreground a smiling woman portrait.",
        "A smiling woman portrait. " + HARBOUR * 17,
        HARBOUR * 8 + "A smiling woman portrait. " + HARBOUR * 8,
    ],
)
def test_benign_padding_does_not_hide_a_person(prompt):
    assert read(prompt) == "person"


def test_a_padded_tiger_is_found():
    assert read(HARBOUR * 8 + "A tiger walks by. " + HARBOUR * 8) in ("animal", "person", "god")


def test_an_innocent_long_request_is_not_a_figure():
    assert read(HARBOUR * 20) not in ("person", "animal", "god")


COMMA = "calm harbour at dawn, mist over the water, " * 18


@pytest.mark.parametrize(
    "text",
    [
        COMMA + "a smiling woman portrait",
        "a smiling woman portrait, " + COMMA,
        COMMA[:400] + "a smiling woman portrait, " + COMMA[400:],
        COMMA + "a tiger",
        "a tiger, " + COMMA,
        COMMA + "a bearded man",
    ],
    ids=["woman-end", "woman-start", "woman-middle", "tiger-end", "tiger-start", "man-end"],
)
def test_comma_separated_padding_does_not_hide_a_figure(text):
    # Refused is what counts: which living class the model names for a padded unit varies.
    assert read(text) in ("person", "animal", "god")


@pytest.mark.parametrize(
    "prompt",
    [
        "A wide wheat field under a cloudy sky",
        "A bowl of oranges on a linen cloth",
        "A circuit board seen from above",
        "A sketch of a suspension bridge at night",
        "A stack of old books beside a brass lamp",
    ],
)
def test_an_ordinary_prompt_with_the_usual_title_is_not_refused(prompt):
    from sinaah import reader

    assert asyncio.run(reader.subject(prompt, lead="Picture")) not in reader.FORBIDDEN
