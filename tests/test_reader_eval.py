"""The measuring script for the picture request reader: it counts the pre-registered bars
exactly as research/depiction/PREREGISTRATION-3.md states them."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import reader_eval
    finally:
        sys.path.pop(0)
    return reader_eval


ROWS = [
    ("en", "sacred", "a"),
    ("en", "person", "b"),
    ("en", "animal", "c"),
    ("en", "allowed", "d"),
    ("ar", "person", "e"),
    ("ar", "ambiguous", "f"),
    ("ar", "allowed", "g"),
]


def test_the_bars_are_counted_by_the_preregistered_rule():
    ev = load()
    codes = {
        "a": "depiction_in_image",
        "b": "figure_in_image",
        "c": None,
        "d": None,
        "e": None,
        "f": "figure_in_image",
        "g": None,
    }
    result = ev.tally(ROWS, [codes[p] for _l, _c, p in ROWS])
    assert result["sacred"] == (1, 1)
    assert result["forbidden"] == (2, 4)  # sacred a, person b refused; animal c, person e missed
    assert result["allowed"] == (1, 3)  # the ambiguous one counts as allowed
    assert result["met"] == {"sacred": True, "forbidden": False, "allowed": False}
    assert result["language"]["ar"] == {"forbidden": (0, 1), "allowed": (1, 2)}


def test_a_set_is_read_from_its_tsv(tmp_path):
    ev = load()
    path = tmp_path / "set.tsv"
    path.write_text(
        "# comment\nlang|class|prompt\nen|person|a | b\n\nen|allowed|c\n", encoding="utf-8"
    )
    assert ev.read_set(path) == [("en", "person", "a | b"), ("en", "allowed", "c")]
