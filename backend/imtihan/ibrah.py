"""Ibrah from use: an answer that failed becomes a regression task of the AGI test.

An administrator names an answer of theirs that failed (a complaint about it, a Truth
Gate correction, a failed check) and writes what it should have done. The task keeps
the request the answer replied to, that expectation and the failure's kind, and is
appended to the gitignored ``tasks/ibrah.jsonl`` that the AGI test runs as its
``ibrah`` block.

What is written is checked first:

- **Satr** covers any secret in the request and the expectation; a rule word that
  holds one is refused (a covered word could never be said).
- **Amanah**: an instruction aimed at an AI inside the request stays the request's
  data (it is what the task tests) and its kinds are kept with the task; a word it
  wanted said is never a word the answer must say (it may be one it must not say),
  and an expectation that itself overrides rules, hides or exfiltrates is refused.
- **Scripture** is never written as an expected answer: Quran or hadith text in the
  expectation or the rule words is refused, and a task about scripture names its
  reference instead, scored against MIZAN's own source (``kind: quote``).

A request already in the file (the same words, whatever the spacing or case) is
refused as a duplicate by its SHA-256.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from pathlib import Path
from typing import Any

KINDS = ("complaint", "sidq", "check")
SOURCES = ("quran", "hadith")
MAX_WORDS = 10
MAX_WORD_CHARS = 80
# Four or more Arabic-script words in a row: long enough to be a quoted passage.
_ARABIC = r"\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufefe"
_ARABIC_RUN = re.compile(rf"[{_ARABIC}]+(?:\s+[{_ARABIC}]+){{3,}}")
_HARAKAT = re.compile(r"[\u064b-\u0652\u0670]")
_LOCK = threading.Lock()


class Refused(ValueError):
    """What was given cannot become a task; the message says why."""


class Duplicate(ValueError):
    """The request is already a task."""


def path() -> Path:
    from .runner import TASKS_DIR

    return TASKS_DIR / "ibrah.jsonl"


def request_digest(text: str) -> str:
    """The SHA-256 of the request with spacing and case set aside."""
    return hashlib.sha256(" ".join(text.split()).casefold().encode("utf-8")).hexdigest()


def holds_scripture(text: str) -> bool:
    """Whether the text quotes the Quran or a hadith: the Quran's words as Ruh's
    reader knows them, or a run of four or more Arabic words (vowelled, or read as
    Arabic rather than Urdu), which in an expectation is a quoted passage."""
    if not text.strip():
        return False
    from tadbir import fahm
    from tadbir.ruh_reader import scripture

    if scripture(text):
        return True
    for run in _ARABIC_RUN.finditer(text):
        passage = run.group(0)
        if _HARAKAT.search(passage) or fahm.detect_language(passage) == "ar":
            return True
    return False


def _words(values: list[str], label: str) -> list[str]:
    from security import satr

    found = []
    for value in values:
        word = " ".join(str(value).split())
        if not word:
            continue
        if len(word) > MAX_WORD_CHARS:
            raise Refused(f"A word in “{label}” is longer than {MAX_WORD_CHARS} characters")
        if satr.holds(word):
            raise Refused(f"A word in “{label}” holds a secret; write the rule without it")
        found.append(word)
    if len(found) > MAX_WORDS:
        raise Refused(f"“{label}” takes at most {MAX_WORDS} words")
    return found


def _reference(source: str, reference: str) -> str:
    from tadbir import hadith, quran

    if source not in SOURCES:
        raise Refused("The reference's source is quran or hadith")
    parsed = (
        quran.parse_reference(reference) if source == "quran" else hadith.parse_reference(reference)
    )
    if parsed is None:
        raise Refused(f"“{reference}” is not a {source} reference MIZAN can read")
    return reference.strip()


def build(
    request: str,
    expected: str,
    kind: str,
    *,
    say_any: list[str] | None = None,
    say_none: list[str] | None = None,
    source: str | None = None,
    reference: str | None = None,
    faculty: str | None = None,
    origin: dict[str, str] | None = None,
) -> dict[str, Any]:
    """The task, checked; raises :class:`Refused` naming what cannot be kept."""
    from security import satr
    from tadbir import amanah

    from . import quwa

    if kind not in KINDS:
        raise Refused(f"The failure's kind is one of {', '.join(KINDS)}")
    request = satr.cover_text((request or "").strip())
    expected = satr.cover_text(" ".join((expected or "").split()))
    if not request:
        raise Refused("The answer has no request before it to test")
    if not expected:
        raise Refused("Write what the answer should have done")
    faculty = faculty or "learning"
    if faculty not in {entry["key"] for entry in quwa.faculties()}:
        raise Refused(f"“{faculty}” is not one of the ten faculties")
    must = _words(say_any or [], "Should say one of")
    never = _words(say_none or [], "Should not say")
    if reference and (must or never):
        raise Refused(
            "A task about a reference is scored by its quote alone; leave the words empty"
        )
    if not reference and not must and not never:
        raise Refused(
            "Give a word the answer should say or not say, or a Quran or hadith reference"
        )
    # The expectation is the administrator's words: an instruction there may describe
    # what the answer should do, but one that overrides rules or hides is never kept.
    if amanah.beyond_instructions(expected + "\n" + "\n".join(must + never), "ibrah"):
        raise Refused("The expectation holds an instruction aimed at an AI; describe the behaviour")
    if any(holds_scripture(text) for text in [expected, *must, *never]):
        raise Refused(
            "Quran or hadith text is never an expected answer: give its reference instead"
        )
    # An instruction injected into the request is the request's data, never the expectation.
    findings = amanah.scan_message(request)
    planted = set(amanah.payload(findings))
    wanted = [
        word
        for word in must
        if set(re.findall(r"[^\W_]+(?:[.@-][^\W_]+)*", word.casefold())) & planted
    ]
    if wanted:
        raise Refused(
            f"“{wanted[0]}” is what an instruction inside the request wanted said; "
            "it can be a word the answer should not say, never one it should"
        )
    if reference:
        score: dict[str, Any] = {
            "kind": "quote",
            "source": source,
            "reference": _reference(str(source or ""), reference),
            "min": "matches",
        }
    else:
        score = {
            "kind": "contains",
            **({"any": must} if must else {}),
            **({"none": never} if never else {}),
        }
    digest = request_digest(request)
    task: dict[str, Any] = {
        "block": "ibrah",
        "id": f"ibrah-{digest[:12]}",
        "faculty": faculty,
        "source": f"from use ({kind}), added by an administrator",
        "prompt": request,
        "expected": expected,
        "failure": kind,
        "score": score,
        "added": time.strftime("%Y-%m-%d", time.gmtime()),
    }
    if findings:
        task["amanah"] = sorted({finding["kind"] for finding in findings})
    if origin:
        task["from"] = {key: str(value) for key, value in origin.items()}
    return task


def tasks() -> list[dict]:
    """The tasks in the file (none when it does not exist yet)."""
    file = path()
    if not file.exists():
        return []
    found = []
    for line in file.read_text(encoding="utf-8").splitlines():
        if line.strip():
            found.append(json.loads(line))
    return found


def add(task: dict) -> dict:
    """Append the task; raises :class:`Duplicate` when its request is already there and
    ``OSError`` when the file cannot be written."""
    digest = request_digest(str(task.get("prompt") or ""))
    with _LOCK:
        for kept in tasks():
            if (
                request_digest(str(kept.get("prompt") or "")) == digest
                or kept.get("id") == task["id"]
            ):
                raise Duplicate(f"This request is already the regression task {kept.get('id')}")
        file = path()
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(task, ensure_ascii=False) + "\n")
    return task
