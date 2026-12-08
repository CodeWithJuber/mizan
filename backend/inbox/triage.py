"""Inbox triage: MIZAN's own classifier (Tamyiz) for act / reply / read later / ignore.

A message is read as what the parser found in it (``e:auto`` for mail a machine sent,
RFC 3834, or a bulk list; ``e:list``; ``e:noreply``; ``e:re``; ``e:question``) plus the
letters and words of its subject and snippet, and the class is the most probable one
(weighted naive Bayes, fitted by leave-one-out on hand-written seeds in English, Hindi
and Urdu, ``data/triage.tsv``). Below P = 0.5 the reading is shown as unsure.

A person's relabels are kept as hashed feature vectors (numbers, never words) and
added to the shared counts for that person only (``Overlay``), so their later mail is
read the way they read it. No language model is asked.
"""

from __future__ import annotations

import math
import re
import threading
from functools import cache
from pathlib import Path

from core.tamyiz import Overlay, Tamyiz, char_ngrams, letters

LABELS = ("act", "reply", "read_later", "ignore")
SEEDS = Path(__file__).parent / "data" / "triage.tsv"
UNSURE_BELOW = 0.5
# How much one relabel counts against the seeds: chosen so one relabel moves mail of
# the same form (tests/test_inbox_triage.py) while unrelated mail keeps its reading.
RELABEL_WEIGHT = 2.0

_SEPARATOR = "\x1e"
_NOREPLY = re.compile(
    r"^(?:no-?reply|do-?not-?reply|donotreply|mailer-daemon|postmaster|notifications?|bounces?)\b"
)
_REPLY = re.compile(r"^\s*(?:(?:re|aw|sv)\s*:\s*)+", re.I)
_LOCK = threading.Lock()


def seed_rows() -> list[tuple[str, str, str, str]]:
    """(label, evidence, subject, body) for each seed."""
    rows = []
    for line in SEEDS.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        label, evidence, subject, body = (line.split("\t") + ["", "", ""])[:4]
        if label in LABELS:
            rows.append((label, evidence, subject, body))
    return rows


def compose(evidence: list[str], subject: str, snippet: str) -> str:
    return _SEPARATOR.join((" ".join(evidence), subject, snippet))


def evidence_of(message: dict) -> list[str]:
    """What the parser found in a stored message."""
    found = []
    if message.get("automatic"):
        found.append("auto")
    if message.get("listed"):
        found.append("list")
    local = str(message.get("sender_address") or "").partition("@")[0].lower()
    if _NOREPLY.match(local):
        found.append("noreply")
    subject = str(message.get("subject") or "")
    if _REPLY.match(subject):
        found.append("re")
    if any(mark in f"{subject} {message.get('snippet') or ''}" for mark in ("?", "؟")):
        found.append("question")
    return found


def text_of(message: dict) -> str:
    """The text Tamyiz reads for a stored message (its evidence, subject and snippet)."""
    return compose(
        evidence_of(message), str(message.get("subject") or ""), str(message.get("snippet") or "")
    )


def features(text: str) -> dict[str, float]:
    evidence, _, rest = text.partition(_SEPARATOR)
    found: dict[str, float] = {}
    for token in evidence.split():
        found["e:" + token] = 1.0
    words = letters(rest.replace(_SEPARATOR, " ")).lower()
    grams = char_ngrams(words, (2, 3, 4))
    grams.update("w:" + word for word in words.split())
    # A pattern said again is bursty, not fresh evidence each time (as Qasd counts it).
    for feature, count in grams.items():
        found[feature] = math.log1p(count)
    return found


def examples() -> list[tuple[str, str]]:
    return [
        (compose(evidence.split(), subject, body), label)
        for label, evidence, subject, body in seed_rows()
    ]


@cache
def model() -> Tamyiz:
    with _LOCK:
        from core.tamyiz_cache import fitted

        return fitted("inbox", features, examples)


def vector(text: str) -> dict[int, float]:
    """A message as hashed features: what a relabel keeps (numbers, no words)."""
    found: dict[int, float] = model().vector(text)
    return found


def overlay(relabels: list[tuple[str, dict[int, float]]]) -> Overlay:
    """A person's relabels, for their own mail only."""
    learned = Overlay()
    for label, found in relabels:
        if label in LABELS:
            learned.add(label, found, RELABEL_WEIGHT)
    return learned


def posterior(text: str, learned: Overlay | None = None) -> dict[str, float]:
    found: dict[str, float] = model().posterior(text, learned)
    return found


def decide(found: dict[str, float]) -> tuple[str, float, bool]:
    """(label, its probability, unsure): the most probable class; unsure below 0.5."""
    label = max(found, key=found.__getitem__)
    p = float(found[label])
    return label, p, p < UNSURE_BELOW


def classify(text: str, learned: Overlay | None = None) -> tuple[str, float, bool]:
    return decide(posterior(text, learned))
