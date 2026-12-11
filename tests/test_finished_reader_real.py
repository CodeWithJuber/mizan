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
    assert read(HARBOUR * 8 + "A tiger walks by. " + HARBOUR * 8) == "animal"


def test_an_innocent_long_request_is_not_a_figure():
    assert read(HARBOUR * 20) not in ("person", "animal", "god")
