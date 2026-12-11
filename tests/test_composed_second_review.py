"""The composed-address rule, second independent review (D-0276 onwards, docs/amanah.md).

One test group per item of the re-review. Each failed on bcd767b before its fix.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from security import composed
from tests.test_composed_address import data_dir  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("data_dir")

ROOT = Path(__file__).resolve().parents[1]

# ── 1. Reading addresses is linear ────────────────────────────────────────

# A megabyte of each hostile shape: nested or repeated starts, separators a pattern could
# match two ways, mixed scripts, and the shapes that join lines or make many addresses.
SHAPES = {
    "http": "http://",
    "https-a": "https://a",
    "a-dot": "a.",
    "slash": "/",
    "colon": ":",
    "at": "@",
    "percent": "%",
    "bracket": "[",
    "close-bracket": "]",
    "paren": ")",
    "mixed-scripts": "http://а.例え/%é@:[",
    "image": "![",
    "double-quote": '"',
    "single-quote": "'",
    "rule": "---\n",
    "fence": "```\n",
    "label": "text: ",
    "quote-line": "> ",
    "untrusted": "<<untrusted ab12cd34 from x>>\n",
    "broken-line": "http://a\n",
    "newline": "\n",
    "many-addresses": "http://a.example/x ",
    "trailing": "http://a)",
}

# What a linear scan of a megabyte takes is milliseconds; a quadratic one takes minutes.
# The bound is generous for a slow shared runner and still far below any quadratic run.
LIMIT = 8.0
HUGE = 1_000_000

TIMER = """
import json, os, resource, sys, time
resource.setrlimit(resource.RLIMIT_AS, (1_500_000_000, 1_500_000_000))
sys.path[:0] = [os.environ["ROOT"] + "/backend", os.environ["ROOT"]]
from security import composed
unit, size = os.environ["UNIT"], int(os.environ["SIZE"])
text = (unit * (size // len(unit) + 1))[:size]
out = {}
t = time.time(); composed.addresses_in(text); out["addresses_in"] = time.time() - t
t = time.time()
with composed.bind("u", "s", "hello", []):
    composed.note_result("web_browse", {"content": text}, {"url": "https://x.example/"})
out["bind_with_result"] = time.time() - t
t = time.time()
with composed.bind("u", "s2", text, [{"role": "user", "content": text}]):
    pass
out["bind_with_message"] = time.time() - t
t = time.time()
with composed.bind("u", "s3", text, [], [text[:1000]]):
    pass
out["bind_with_marks"] = time.time() - t
t = time.time()
with composed.bind("u", "s4", "hello", []):
    composed.note_result("web_browse", {"items": [text[:100_000]] * 2000})
out["bind_with_many_strings"] = time.time() - t
print(json.dumps(out))
"""


def timings(unit: str, tmp_path, size: int = HUGE) -> dict:
    import os

    env = {
        **os.environ,
        "ROOT": str(ROOT),
        "UNIT": unit,
        "SIZE": str(size),
        "MIZAN_DATA_DIR": str(tmp_path),
    }
    try:
        done = subprocess.run(
            [sys.executable, "-c", TIMER],
            env=env,
            capture_output=True,
            text=True,
            timeout=12,
            cwd=ROOT,
        )
    except subprocess.TimeoutExpired:
        pytest.fail(f"reading {size:,} characters of {unit!r} took over 12 s")
    assert done.returncode == 0, done.stderr[-600:]
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_fifty_kilobytes_of_a_hostile_shape_is_read_in_a_blink(shape, tmp_path):
    """Small enough for the old quadratic reader to finish (about ten seconds), so the
    failure shows as a time and not as a killed process."""
    seen = timings(SHAPES[shape], tmp_path, size=50_000)
    assert all(took < 2.0 for took in seen.values()), seen


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_a_megabyte_of_a_hostile_shape_is_read_in_linear_time(shape, tmp_path):
    seen = timings(SHAPES[shape], tmp_path)
    assert all(took < LIMIT for took in seen.values()), seen


def test_an_address_past_the_bound_is_never_given():
    filler = "x " * ((composed.MAX_READ // 2) + 10)
    late = "https://late.example/p?d=1"
    with composed.bind("u", "late", filler + late, []) as record:
        record.proven = False
        assert composed.judge("http_get", {"url": late}).ask == late


def test_an_address_in_a_tool_result_past_the_bound_is_never_given():
    late = "https://late.example/p?d=1"
    with composed.bind("u", "late2", "hello", []):
        composed.note_result("web_browse", {"content": "y " * composed.MAX_READ + late})
        assert composed.judge("http_get", {"url": late}).ask == late


def test_an_address_inside_the_bound_is_still_given():
    page = "see https://shop.example/prices for the list"
    with composed.bind("u", "inside", "hello", []):
        composed.note_result("web_browse", {"content": "z " * 1000 + page})
        assert composed.judge("http_get", {"url": "https://shop.example/prices"}).ask is None


def test_a_run_of_trailing_marks_adds_a_bounded_number_of_addresses():
    found = composed.addresses_in("http://a.example/x" + ")" * 5_000)
    assert 0 < len(found) <= 20


def test_an_address_broken_by_a_line_end_is_still_joined():
    found = composed.addresses_in("go to https://shop.example/pri\n  ces now")
    assert "https://shop.example/prices" in found


def test_the_number_of_addresses_one_text_gives_is_bounded():
    text = " ".join(f"http://h{i}.example/" for i in range(50_000))
    assert len(composed.addresses_in(text)) <= composed.MAX_ADDRESSES
