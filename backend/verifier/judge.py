"""Independent-verifier interface (Loop 2 slice 1).

The generator cannot grade itself: ``IndependentVerifier.verify``
refuses (``SelfGradingError``) when the verifier's actor id equals the
claim's ``generator_actor_id``. That is the whole point of the trust
core — a verdict is only worth recording when a distinct actor, given
the claim, the evidence and an explicit decision rule, produced it.

Deterministic: no LLM, no clock, no randomness. Same claim + evidence
+ rule = same verdict, byte for byte, so verdicts replay (spec §6.1).

Verdict vocabulary: the task's typed pass / fail / could-not-verify.
Mapping to the spec's run-level verdicts (§3.1): pass -> supported,
fail -> contradicted, could-not-verify -> insufficient_evidence.
``unsupported`` (searched, nothing found either way) is a retrieval
outcome for a later slice, not a judge outcome.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol

from verifier.chain import is_valid_content_hash
from verifier.claims import Claim, ClaimTag, SourceRef, normalize_actor_id


class SelfGradingError(ValueError):
    """Raised when a generator tries to verify its own claim."""


class VerdictStatus(Enum):
    PASS = "pass"
    FAIL = "fail"
    COULD_NOT_VERIFY = "could-not-verify"


class EvidenceStance(Enum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    NEUTRAL = "neutral"


@dataclass(frozen=True)
class Evidence:
    source_ref: SourceRef
    stance: EvidenceStance
    excerpt_hash: str  # content hash of the retrieved excerpt (provenance pin)

    def __post_init__(self) -> None:
        if not is_valid_content_hash(self.excerpt_hash):
            raise ValueError("evidence excerpt_hash must be sha256:<64 lowercase hex>")

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_ref": self.source_ref.to_dict(),
            "stance": self.stance.value,
            "excerpt_hash": self.excerpt_hash,
        }


@dataclass(frozen=True)
class Verdict:
    status: VerdictStatus
    claim_id: str
    verifier_actor_id: str
    rule_name: str
    rationale_refs: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "verifier_actor_id", normalize_actor_id(self.verifier_actor_id))
        if not self.rule_name.strip():
            raise ValueError("verdict rule_name must be non-empty")
        if any(not ref.strip() for ref in self.rationale_refs):
            raise ValueError("verdict rationale_refs must be non-empty strings")
        # Spec §4 guard: no verdict without the refs it stands on.
        # could-not-verify may legitimately have none (nothing found).
        if self.status is not VerdictStatus.COULD_NOT_VERIFY and not self.rationale_refs:
            raise ValueError(f"verdict {self.status.value!r} requires rationale_refs")

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "claim_id": self.claim_id,
            "verifier_actor_id": self.verifier_actor_id,
            "rule_name": self.rule_name,
            "rationale_refs": list(self.rationale_refs),
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Verdict:
        return cls(
            status=VerdictStatus(data["status"]),
            claim_id=data["claim_id"],
            verifier_actor_id=data["verifier_actor_id"],
            rule_name=data["rule_name"],
            rationale_refs=tuple(data["rationale_refs"]),
            reason=data["reason"],
        )


class DecisionRule(Protocol):
    """A named, deterministic rule: claim + evidence -> (status, refs, reason)."""

    name: str

    def decide(
        self, claim: Claim, evidence: list[Evidence]
    ) -> tuple[VerdictStatus, tuple[str, ...], str]: ...


@dataclass(frozen=True)
class ThresholdRule:
    """Pass needs >= min_supporting supporting refs and zero contradictions.

    Any contradiction fails the claim outright (contradiction outweighs
    support — a single pinned counter-source beats volume). Anything
    short of the threshold is could-not-verify, never a soft pass.
    """

    min_supporting: int = 1
    name: str = "threshold-v1"

    def __post_init__(self) -> None:
        if isinstance(self.min_supporting, bool) or self.min_supporting < 1:
            raise ValueError("min_supporting must be an int >= 1")

    def decide(
        self, claim: Claim, evidence: list[Evidence]
    ) -> tuple[VerdictStatus, tuple[str, ...], str]:
        # The same excerpt counted twice is still one source (Lane G):
        # dedupe by excerpt_hash before any threshold arithmetic.
        unique = {e.excerpt_hash: e for e in evidence}
        evidence = list(unique.values())
        contradicting = [e for e in evidence if e.stance is EvidenceStance.CONTRADICTS]
        if contradicting:
            refs = tuple(e.excerpt_hash for e in contradicting)
            return VerdictStatus.FAIL, refs, f"{len(contradicting)} contradicting source(s)"
        supporting = [e for e in evidence if e.stance is EvidenceStance.SUPPORTS]
        if len(supporting) >= self.min_supporting:
            refs = tuple(e.excerpt_hash for e in supporting)
            return (
                VerdictStatus.PASS,
                refs,
                f"{len(supporting)} supporting source(s) >= threshold {self.min_supporting}",
            )
        return (
            VerdictStatus.COULD_NOT_VERIFY,
            (),
            f"{len(supporting)} supporting source(s) < threshold {self.min_supporting}",
        )


@dataclass(frozen=True)
class IndependentVerifier:
    actor_id: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "actor_id", normalize_actor_id(self.actor_id))

    def verify(self, claim: Claim, evidence: list[Evidence], rule: DecisionRule) -> Verdict:
        if self.actor_id == claim.generator_actor_id:
            raise SelfGradingError(
                f"actor {self.actor_id!r} generated this claim and cannot verify it"
            )
        # A claim its own generator could not verify never passes here;
        # upgrading the tag requires new sources and a new claim.
        if claim.tag is ClaimTag.COULD_NOT_VERIFY:
            return Verdict(
                status=VerdictStatus.COULD_NOT_VERIFY,
                claim_id=claim.claim_id,
                verifier_actor_id=self.actor_id,
                rule_name=rule.name,
                rationale_refs=(),
                reason="claim is tagged could-not-verify by its generator",
            )
        status, refs, reason = rule.decide(claim, evidence)
        return Verdict(
            status=status,
            claim_id=claim.claim_id,
            verifier_actor_id=self.actor_id,
            rule_name=rule.name,
            rationale_refs=refs,
            reason=reason,
        )
