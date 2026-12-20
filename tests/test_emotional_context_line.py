"""The run timeline's line about the message's tone reads in words (#128)."""

from agents.base import emotional_context_line
from core.qalb import QalbEngine


def test_a_reading_reads_as_a_word_never_as_an_enum():
    reading = QalbEngine().analyze("What time is it in Dubai?")
    line = emotional_context_line(reading)
    assert "EmotionalState" not in line
    assert line == f"Tone of the message: {reading.state.value}"


def test_no_reading_is_neutral():
    assert emotional_context_line(None) == "Tone of the message: neutral"
