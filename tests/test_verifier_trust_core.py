"""Acceptance tests: verifier trust core (Loop 2 slice 1).

BurhanKit style: these tests were written before the implementation and
define the contract. Three pieces:

1. Claim-layer model — every claim carries an honesty tag
   (verified / from-earlier / could-not-verify), source refs and an
   epistemic label (Mizan protocol strands).
2. Append-only hash-chain checkpoint log — tamper-evident; verify()
   detects mutation, reorder and deletion. Deterministic canonical JSON.
3. Independent-verifier interface — claim + evidence + decision rule in,
   typed verdict out; the generator cannot grade itself (distinct
   actor ids enforced).
"""

import dataclasses

import pytest

from verifier.chain import CheckpointLog, canonical_json, content_hash
from verifier.claims import Claim, ClaimTag, EpistemicLabel, SourceRef
from verifier.judge import (
    Evidence,
    EvidenceStance,
    IndependentVerifier,
    SelfGradingError,
    ThresholdRule,
    VerdictStatus,
)


def _claim(**overrides):
    fields = {
        "text": "The ayah 2:255 is Ayat al-Kursi.",
        "tag": ClaimTag.VERIFIED,
        "epistemic_label": EpistemicLabel.VERIFIED_TRANSMISSION,
        "source_refs": (
            SourceRef(
                kind="quran",
                ref="2:255",
                edition="uthmani-v1.1",
                content_hash=content_hash({"ref": "2:255"}),
            ),
        ),
        "generator_actor_id": "generator-1",
    }
    fields.update(overrides)
    return Claim(**fields)


# ---------------------------------------------------------------- claims


class TestClaimLayer:
    def test_verified_claim_requires_source_refs(self):
        with pytest.raises(ValueError):
            _claim(source_refs=())

    def test_from_earlier_claim_requires_source_refs(self):
        with pytest.raises(ValueError):
            _claim(tag=ClaimTag.FROM_EARLIER, source_refs=())

    def test_could_not_verify_claim_may_have_no_sources(self):
        claim = _claim(tag=ClaimTag.COULD_NOT_VERIFY, source_refs=())
        assert claim.tag is ClaimTag.COULD_NOT_VERIFY

    def test_empty_text_rejected(self):
        with pytest.raises(ValueError):
            _claim(text="  ")

    def test_empty_generator_actor_rejected(self):
        with pytest.raises(ValueError):
            _claim(generator_actor_id="")

    def test_claim_is_immutable(self):
        claim = _claim()
        with pytest.raises(dataclasses.FrozenInstanceError):
            claim.text = "tampered"

    def test_claim_id_is_deterministic_content_hash(self):
        assert _claim().claim_id == _claim().claim_id
        assert _claim().claim_id != _claim(text="Different claim.").claim_id
        assert _claim().claim_id.startswith("sha256:")

    def test_claim_round_trips_through_dict(self):
        claim = _claim()
        assert Claim.from_dict(claim.to_dict()) == claim

    def test_tag_values_are_the_honesty_tags(self):
        assert {t.value for t in ClaimTag} == {
            "verified",
            "from-earlier",
            "could-not-verify",
        }

    def test_epistemic_labels_are_mizan_protocol_strands(self):
        assert {e.value for e in EpistemicLabel} == {
            "observation",
            "reason",
            "verified-transmission",
            "intuition",
            "private-inspiration",
        }


# ------------------------------------------------------- canonical JSON


class TestCanonicalJson:
    def test_key_order_does_not_change_output(self):
        assert canonical_json({"b": 1, "a": 2}) == canonical_json({"a": 2, "b": 1})

    def test_unicode_is_preserved_and_stable(self):
        text = canonical_json({"ayah": "ٱلْحَمْدُ"})
        assert "ٱلْحَمْدُ" in text
        assert text == canonical_json({"ayah": "ٱلْحَمْدُ"})

    def test_non_json_types_rejected(self):
        with pytest.raises(TypeError):
            canonical_json({"bad": {1, 2}})

    def test_nan_and_infinity_rejected(self):
        with pytest.raises(ValueError):
            canonical_json({"x": float("nan")})
        with pytest.raises(ValueError):
            canonical_json({"x": float("inf")})

    def test_content_hash_is_prefixed_sha256(self):
        digest = content_hash({"a": 1})
        assert digest.startswith("sha256:")
        assert len(digest) == len("sha256:") + 64
        assert digest == content_hash({"a": 1})


# ------------------------------------------------------------- hash chain


class TestCheckpointLog:
    def _log(self, n=3):
        log = CheckpointLog(run_id="run-1")
        for i in range(n):
            log.append(step_kind="evidence_search", payload={"i": i})
        return log

    def test_append_and_verify_ok(self):
        log = self._log()
        result = log.verify()
        assert result.ok
        assert result.checked == 3
        assert result.first_broken_seq is None

    def test_empty_log_verifies(self):
        assert CheckpointLog(run_id="run-1").verify().ok

    def test_genesis_prev_hash_is_run_bound(self):
        # Slice 1.1: genesis commits to run_id (bundle re-labelling guard),
        # replacing the fixed all-zero genesis.
        from verifier.chain import genesis_hash

        first = self._log(1).checkpoints[0]
        assert first.prev_hash == genesis_hash("run-1")
        assert first.prev_hash != genesis_hash("run-2")
        assert first.seq == 1

    def test_each_checkpoint_links_to_previous(self):
        cps = self._log().checkpoints
        assert cps[1].prev_hash == cps[0].chain_hash
        assert cps[2].prev_hash == cps[1].chain_hash

    def test_mutation_detected(self):
        log = self._log()
        tampered = dataclasses.replace(log.checkpoints[1], payload={"i": 999})
        result = CheckpointLog.from_checkpoints(
            "run-1", [log.checkpoints[0], tampered, log.checkpoints[2]]
        ).verify()
        assert not result.ok
        assert result.first_broken_seq == 2

    def test_reorder_detected(self):
        cps = list(self._log().checkpoints)
        result = CheckpointLog.from_checkpoints("run-1", [cps[1], cps[0], cps[2]]).verify()
        assert not result.ok

    def test_deletion_detected(self):
        cps = list(self._log().checkpoints)
        result = CheckpointLog.from_checkpoints("run-1", [cps[0], cps[2]]).verify()
        assert not result.ok
        assert result.first_broken_seq == 3

    def test_truncation_changes_head(self):
        log = self._log()
        shorter = CheckpointLog.from_checkpoints("run-1", list(log.checkpoints[:2]))
        assert shorter.head_hash != log.head_hash

    def test_export_import_round_trip(self):
        log = self._log()
        restored = CheckpointLog.from_dict(log.to_dict())
        assert restored.verify().ok
        assert restored.head_hash == log.head_hash
        assert restored.checkpoints == log.checkpoints

    def test_supersedes_is_append_only_correction(self):
        log = self._log(1)
        original = log.checkpoints[0]
        correction = log.append(
            step_kind="evidence_search",
            payload={"i": 0, "corrected": True},
            supersedes=original.checkpoint_id,
        )
        assert correction.supersedes == original.checkpoint_id
        assert log.checkpoints[0] == original  # original untouched
        assert log.verify().ok

    def test_unknown_supersedes_rejected(self):
        log = self._log(1)
        with pytest.raises(ValueError):
            log.append(step_kind="x", payload={}, supersedes="sha256:" + "f" * 64)

    def test_same_inputs_same_chain_hashes(self):
        assert self._log().head_hash == self._log().head_hash

    def test_payload_is_defensively_copied(self):
        log = CheckpointLog(run_id="run-1")
        payload = {"i": 1}
        log.append(step_kind="x", payload=payload)
        payload["i"] = 999
        assert log.verify().ok


# --------------------------------------------------- independent verifier


def _evidence(stance, ref="2:255"):
    return Evidence(
        source_ref=SourceRef(
            kind="quran", ref=ref, edition="uthmani-v1.1", content_hash=content_hash({"ref": ref})
        ),
        stance=stance,
        excerpt_hash=content_hash({"ref": ref}),
    )


class TestIndependentVerifier:
    def test_generator_cannot_grade_itself(self):
        verifier = IndependentVerifier(actor_id="generator-1")
        with pytest.raises(SelfGradingError):
            verifier.verify(
                claim=_claim(),
                evidence=[_evidence(EvidenceStance.SUPPORTS)],
                rule=ThresholdRule(min_supporting=1),
            )

    def test_pass_with_sufficient_supporting_evidence(self):
        verdict = IndependentVerifier(actor_id="verifier-1").verify(
            claim=_claim(),
            evidence=[_evidence(EvidenceStance.SUPPORTS)],
            rule=ThresholdRule(min_supporting=1),
        )
        assert verdict.status is VerdictStatus.PASS
        assert verdict.verifier_actor_id == "verifier-1"
        assert verdict.rationale_refs  # non-empty guard (spec §4)

    def test_fail_when_evidence_contradicts(self):
        verdict = IndependentVerifier(actor_id="verifier-1").verify(
            claim=_claim(),
            evidence=[_evidence(EvidenceStance.CONTRADICTS)],
            rule=ThresholdRule(min_supporting=1),
        )
        assert verdict.status is VerdictStatus.FAIL
        assert verdict.rationale_refs

    def test_could_not_verify_when_evidence_insufficient(self):
        verdict = IndependentVerifier(actor_id="verifier-1").verify(
            claim=_claim(),
            evidence=[],
            rule=ThresholdRule(min_supporting=1),
        )
        assert verdict.status is VerdictStatus.COULD_NOT_VERIFY

    def test_could_not_verify_claim_never_passes(self):
        claim = _claim(tag=ClaimTag.COULD_NOT_VERIFY, source_refs=())
        verdict = IndependentVerifier(actor_id="verifier-1").verify(
            claim=claim,
            evidence=[_evidence(EvidenceStance.SUPPORTS)],
            rule=ThresholdRule(min_supporting=1),
        )
        assert verdict.status is VerdictStatus.COULD_NOT_VERIFY

    def test_contradiction_outweighs_support(self):
        verdict = IndependentVerifier(actor_id="verifier-1").verify(
            claim=_claim(),
            evidence=[
                _evidence(EvidenceStance.SUPPORTS),
                _evidence(EvidenceStance.CONTRADICTS, ref="3:18"),
            ],
            rule=ThresholdRule(min_supporting=1),
        )
        assert verdict.status is VerdictStatus.FAIL

    def test_verdict_is_deterministic(self):
        kwargs = {
            "claim": _claim(),
            "evidence": [_evidence(EvidenceStance.SUPPORTS)],
            "rule": ThresholdRule(min_supporting=1),
        }
        first = IndependentVerifier(actor_id="verifier-1").verify(**kwargs)
        second = IndependentVerifier(actor_id="verifier-1").verify(**kwargs)
        assert first == second

    def test_verdict_round_trips_through_dict(self):
        verdict = IndependentVerifier(actor_id="verifier-1").verify(
            claim=_claim(),
            evidence=[_evidence(EvidenceStance.SUPPORTS)],
            rule=ThresholdRule(min_supporting=1),
        )
        from verifier.judge import Verdict

        assert Verdict.from_dict(verdict.to_dict()) == verdict


class TestEndToEndTrail:
    def test_verdict_lands_in_chain_and_tamper_breaks_it(self):
        claim = _claim()
        log = CheckpointLog(run_id="run-1")
        log.append(step_kind="claim_decompose", payload={"claim": claim.to_dict()})
        verdict = IndependentVerifier(actor_id="verifier-1").verify(
            claim=claim,
            evidence=[_evidence(EvidenceStance.SUPPORTS)],
            rule=ThresholdRule(min_supporting=1),
        )
        log.append(step_kind="verdict_issue", payload={"verdict": verdict.to_dict()})
        assert log.verify().ok

        bundle = log.to_dict()
        bundle["checkpoints"][1]["payload"]["verdict"]["status"] = "fail"
        # Slice 1.1: from_dict verifies before trusting, so tamper raises
        # instead of returning a log that merely fails verify().
        with pytest.raises(ValueError, match="chain"):
            CheckpointLog.from_dict(bundle)
