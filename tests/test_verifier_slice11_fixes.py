"""Probe tests: slice 1.1 fixes from independent verifier (Lane G).

Written before the fixes; each test names the bypass it closes:
1. Actor-id spelling (case/whitespace/zero-width) self-grading bypass.
2. Bundle truncation / chain_head / bundle_version / run_id tampering.
3. Evidence validation: excerpt_hash format, duplicate counting,
   empty rationale refs.
4. SourceRef pinning: verified claims need edition + content hash.
"""

import copy

import pytest

from verifier.chain import CheckpointLog, content_hash
from verifier.claims import Claim, ClaimTag, EpistemicLabel, SourceRef
from verifier.judge import (
    Evidence,
    EvidenceStance,
    IndependentVerifier,
    SelfGradingError,
    ThresholdRule,
    Verdict,
    VerdictStatus,
)

PINNED = SourceRef(
    kind="quran",
    ref="2:255",
    edition="uthmani-v1.1",
    content_hash=content_hash({"ref": "2:255"}),
)


def _claim(generator="alice", **overrides):
    fields = {
        "text": "The ayah 2:255 is Ayat al-Kursi.",
        "tag": ClaimTag.VERIFIED,
        "epistemic_label": EpistemicLabel.VERIFIED_TRANSMISSION,
        "source_refs": (PINNED,),
        "generator_actor_id": generator,
    }
    fields.update(overrides)
    return Claim(**fields)


def _evidence(ref="2:255", stance=EvidenceStance.SUPPORTS):
    return Evidence(
        source_ref=SourceRef(
            kind="quran",
            ref=ref,
            edition="uthmani-v1.1",
            content_hash=content_hash({"ref": ref}),
        ),
        stance=stance,
        excerpt_hash=content_hash({"excerpt": ref}),
    )


class TestActorNormalization:
    @pytest.mark.parametrize(
        "spelling", ["Alice", "ALICE", " alice", "alice ", "alice\n", "alice\t"]
    )
    def test_spelling_variants_cannot_self_grade(self, spelling):
        with pytest.raises(SelfGradingError):
            IndependentVerifier(actor_id=spelling).verify(_claim(), [_evidence()], ThresholdRule())

    @pytest.mark.parametrize("bad", ["alice\u200b", "al\u200dice", "alice\x00", "  "])
    def test_zero_width_and_control_actor_ids_rejected(self, bad):
        with pytest.raises(ValueError):
            IndependentVerifier(actor_id=bad)
        with pytest.raises(ValueError):
            _claim(generator=bad)

    def test_actor_ids_stored_normalized(self):
        assert _claim(generator=" Alice ").generator_actor_id == "alice"
        assert IndependentVerifier(actor_id=" VERIFIER-1 ").actor_id == "verifier-1"


class TestBundleBinding:
    def _bundle(self):
        log = CheckpointLog(run_id="run-1")
        log.append(step_kind="normalize", payload={"i": 0})
        log.append(step_kind="verdict_issue", payload={"i": 1})
        return log.to_dict()

    def test_truncated_bundle_rejected(self):
        bundle = self._bundle()
        bundle["checkpoints"] = bundle["checkpoints"][:1]
        with pytest.raises(ValueError, match="chain_head"):
            CheckpointLog.from_dict(bundle)

    def test_empty_truncated_bundle_rejected(self):
        bundle = self._bundle()
        bundle["checkpoints"] = []
        with pytest.raises(ValueError, match="chain_head"):
            CheckpointLog.from_dict(bundle)

    def test_tampered_chain_head_rejected(self):
        bundle = self._bundle()
        bundle["chain_head"] = content_hash({"forged": True})
        with pytest.raises(ValueError, match="chain_head"):
            CheckpointLog.from_dict(bundle)

    def test_wrong_bundle_version_rejected(self):
        bundle = self._bundle()
        bundle["bundle_version"] = 999
        with pytest.raises(ValueError, match="bundle_version"):
            CheckpointLog.from_dict(bundle)

    def test_run_id_tamper_rejected(self):
        bundle = self._bundle()
        bundle["run_id"] = "run-2"
        with pytest.raises(ValueError):
            CheckpointLog.from_dict(bundle)

    def test_same_payload_different_run_different_head(self):
        a = CheckpointLog(run_id="run-1")
        b = CheckpointLog(run_id="run-2")
        a.append(step_kind="normalize", payload={"i": 0})
        b.append(step_kind="normalize", payload={"i": 0})
        assert a.head_hash != b.head_hash

    def test_empty_run_id_rejected(self):
        with pytest.raises(ValueError):
            CheckpointLog(run_id="  ")

    def test_honest_bundle_still_round_trips(self):
        bundle = self._bundle()
        restored = CheckpointLog.from_dict(copy.deepcopy(bundle))
        assert restored.verify().ok
        assert restored.head_hash == bundle["chain_head"]


class TestEvidenceValidation:
    @pytest.mark.parametrize("bad", ["", "garbage", "sha256:xyz", "sha256:abc"])
    def test_excerpt_hash_format_required(self, bad):
        with pytest.raises(ValueError, match="excerpt_hash"):
            Evidence(source_ref=PINNED, stance=EvidenceStance.SUPPORTS, excerpt_hash=bad)

    def test_duplicate_evidence_counts_once(self):
        ev = _evidence()
        verdict = IndependentVerifier(actor_id="verifier-1").verify(
            _claim(), [ev, ev], ThresholdRule(min_supporting=2)
        )
        assert verdict.status is VerdictStatus.COULD_NOT_VERIFY

    def test_distinct_evidence_still_passes(self):
        verdict = IndependentVerifier(actor_id="verifier-1").verify(
            _claim(),
            [_evidence("2:255"), _evidence("3:18")],
            ThresholdRule(min_supporting=2),
        )
        assert verdict.status is VerdictStatus.PASS
        assert len(verdict.rationale_refs) == 2

    def test_empty_rationale_ref_rejected(self):
        with pytest.raises(ValueError, match="rationale_refs"):
            Verdict(
                status=VerdictStatus.PASS,
                claim_id="sha256:x",
                verifier_actor_id="verifier-1",
                rule_name="threshold-v1",
                rationale_refs=("",),
                reason="x",
            )

    def test_empty_rule_name_rejected(self):
        with pytest.raises(ValueError, match="rule_name"):
            Verdict(
                status=VerdictStatus.COULD_NOT_VERIFY,
                claim_id="sha256:x",
                verifier_actor_id="verifier-1",
                rule_name="",
                rationale_refs=(),
                reason="x",
            )

    def test_bool_threshold_rejected(self):
        with pytest.raises(ValueError):
            ThresholdRule(min_supporting=True)


class TestSourceRefPinning:
    def test_verified_claim_requires_edition(self):
        unpinned = SourceRef(
            kind="quran", ref="2:255", edition="", content_hash=content_hash({"ref": "2:255"})
        )
        with pytest.raises(ValueError, match="edition"):
            _claim(source_refs=(unpinned,))

    def test_verified_claim_requires_content_hash(self):
        unpinned = SourceRef(kind="quran", ref="2:255", edition="uthmani-v1.1")
        with pytest.raises(ValueError, match="content_hash"):
            _claim(source_refs=(unpinned,))

    def test_malformed_content_hash_rejected(self):
        with pytest.raises(ValueError, match="content_hash"):
            SourceRef(kind="quran", ref="2:255", edition="v1", content_hash="sha256:nope")

    def test_could_not_verify_may_carry_unpinned_ref(self):
        claim = _claim(
            tag=ClaimTag.COULD_NOT_VERIFY,
            source_refs=(SourceRef(kind="quran", ref="2:255"),),
        )
        assert claim.tag is ClaimTag.COULD_NOT_VERIFY

    def test_source_ref_round_trip_keeps_hash(self):
        assert SourceRef.from_dict(PINNED.to_dict()) == PINNED
        assert PINNED.to_dict()["hash"] == PINNED.content_hash

    def test_private_inspiration_cannot_wear_verified(self):
        with pytest.raises(ValueError, match="epistemic"):
            _claim(epistemic_label=EpistemicLabel.PRIVATE_INSPIRATION)
        with pytest.raises(ValueError, match="epistemic"):
            _claim(epistemic_label=EpistemicLabel.INTUITION)
