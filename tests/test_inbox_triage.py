"""Inbox triage: MIZAN's own classifier (Tamyiz), seeded and learned per person."""

import json

import pytest

from core import tamyiz_cache
from inbox import triage


def message(subject, snippet, **extra):
    return {"subject": subject, "snippet": snippet, "automatic": False, "listed": False,
            "sender_address": "someone@example.org", **extra}  # fmt: skip


def test_the_classes_are_the_four_named_ones():
    assert set(triage.model().labels) == set(triage.LABELS)
    assert triage.LABELS == ("act", "reply", "read_later", "ignore")


def test_the_seeds_are_written_for_this_purpose_in_three_languages():
    head = triage.SEEDS.read_text(encoding="utf-8").splitlines()[:6]
    assert any("written for MIZAN" in line for line in head)
    rows = triage.seed_rows()
    assert {label for label, *_ in rows} == set(triage.LABELS)
    text = " ".join(" ".join(row[2:]) for row in rows)
    assert any("ऀ" <= ch <= "ॿ" for ch in text)  # Hindi (Devanagari)
    assert any("؀" <= ch <= "ۿ" for ch in text)  # Urdu (Arabic script)


@pytest.mark.parametrize(
    "subject,snippet,expected",
    [
        (
            "Can we meet on Thursday?",
            "Are you free Thursday afternoon to talk about the plan?",
            "reply",
        ),
        (
            "Invoice due Friday",
            "Please pay the attached invoice by Friday to avoid a late fee.",
            "act",
        ),
        (
            "Weekly newsletter",
            "This week's stories and our favourite reads from around the web.",
            "read_later",
        ),
    ],
)
def test_plain_mail_is_read_sensibly(subject, snippet, expected):
    label, p, _unsure = triage.classify(triage.text_of(message(subject, snippet)))
    assert label == expected and 0 < p <= 1


def test_automatic_mail_has_an_ignore_prior():
    plain = message("Your account", "Your settings were updated.")
    robot = {**plain, "automatic": True, "sender_address": "no-reply@example.org"}
    before = triage.posterior(triage.text_of(plain))
    after = triage.posterior(triage.text_of(robot))
    assert after["ignore"] > before["ignore"]
    assert max(after, key=after.__getitem__) == "ignore"


def test_unsure_below_one_half():
    label, p, unsure = triage.decide({"act": 0.4, "reply": 0.35, "read_later": 0.15, "ignore": 0.1})
    assert (label, p, unsure) == ("act", 0.4, True)
    assert triage.decide({"act": 0.6, "reply": 0.2, "read_later": 0.1, "ignore": 0.1})[2] is False


def test_a_relabel_moves_later_predictions_for_similar_mail():
    first = triage.text_of(message("Garden club news", "The garden club meets on Sunday morning."))
    later = triage.text_of(
        message("Garden club news", "The garden club meets on Saturday morning.")
    )
    before = triage.posterior(later)
    learned = triage.overlay([("ignore", triage.vector(first))])
    after = triage.posterior(later, learned)
    assert after["ignore"] > before["ignore"] + 0.1
    assert max(after, key=after.__getitem__) == "ignore"
    unrelated = triage.text_of(message("Contract to sign", "Please sign the lease by Monday."))
    assert triage.posterior(unrelated, learned)["act"] > 0.5  # other mail keeps its reading


def test_a_relabel_keeps_no_words():
    vector = triage.vector(
        triage.text_of(message("Private matter", "My bank PIN is in the drawer"))
    )
    saved = json.dumps(vector)
    assert "Private" not in saved and "PIN" not in saved and "drawer" not in saved
    assert all(isinstance(key, int) for key in vector)


def test_the_shipped_fit_matches_the_shipped_seeds():
    packaged = json.loads(tamyiz_cache.PACKAGED.read_text(encoding="utf-8"))
    assert packaged["inbox"]["sha256"] == tamyiz_cache.digest(triage.examples())
