"""Verifier demo flow (Loop 2 slice 3): one offline, deterministic run.

A judge (or the Championship rehearsal) submits a question, an answer,
pinned evidence excerpts and tagged claims. The flow writes the whole
trail through the existing store/chain/judge — no parallel system:

    question -> [root_extract] -> evidence -> claim -> verdict_issue

Rules enforced before anything is recorded (rejection leaves no run):
- generator and verifier must be different actors (normalized ids);
- evidence must be pinned (edition present); ``excerpt_hash`` is always
  computed server-side from the excerpt, never trusted from the caller;
- a verified/from-earlier claim's every source ref must match a pinned
  evidence excerpt, whose hash becomes the ref's content hash;
- duplicate evidence (same claim, same excerpt hash) is deduped and
  reported, so it can never inflate a support threshold.

No LLM, no network, no clock in hashed content: the run id is a content
hash of owner + payload, so a retried submission returns the same run
instead of duplicating the trail (idempotent mutation).
"""

from __future__ import annotations

from typing import Any

from verifier.chain import content_hash
from verifier.claims import Claim, ClaimTag, EpistemicLabel, SourceRef, normalize_actor_id
from verifier.judge import (
    Evidence,
    EvidenceStance,
    IndependentVerifier,
    SelfGradingError,
    ThresholdRule,
    VerdictStatus,
)
from verifier.store import VerifierStore

MAX_CLAIMS = 20
MAX_EVIDENCE = 50


class DemoRejected(ValueError):
    """The demo payload breaks a trust rule; nothing was recorded."""


def _require_text(payload: dict[str, Any], field: str) -> str:
    value = payload.get(field)
    if not isinstance(value, str) or not value.strip():
        raise DemoRejected(f"{field} must be a non-empty string")
    return value


def _morphology(word: str) -> dict[str, Any]:
    """Deterministic offline annotation via the existing qca analyzer.

    Provenance is carried verbatim: root may be ``verified`` (root DB),
    pattern/wazn stay ``heuristic``. If the analyzer cannot load, the
    annotation is labelled could-not-verify with the exact blocker —
    morphology is never faked.
    """
    try:
        from qca.morphology_api import analyze_word

        result = analyze_word(word)
    except Exception as exc:  # analyzer unavailable: honest null, not a guess
        return {
            "word": word,
            "tag": "could-not-verify",
            "root": None,
            "pattern": None,
            "blocker": f"{type(exc).__name__}: {exc}",
        }
    return {
        "word": result["word"],
        "root": result["root"] or None,
        "root_provenance": result["root_provenance"],
        "pattern": result["pattern"],
        "pattern_provenance": result["pattern_provenance"],
        "wazn": result["wazn"],
        "wazn_provenance": result["wazn_provenance"],
        "provenance": result["provenance"],
        "source": result["source"],
        "note": result["note"],
    }


def _prepare(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate everything and build claims/evidence before any write."""
    if not isinstance(payload, dict):
        raise DemoRejected("payload must be an object")
    question = _require_text(payload, "question")
    answer_text = _require_text(payload, "answer_text")
    try:
        generator = normalize_actor_id(_require_text(payload, "generator_actor_id"))
        verifier = normalize_actor_id(_require_text(payload, "verifier_actor_id"))
    except ValueError as exc:
        raise DemoRejected(str(exc)) from exc
    if generator == verifier:
        raise DemoRejected(
            f"actor {generator!r} generated this answer and cannot verify it; "
            "verifier_actor_id must differ from generator_actor_id"
        )
    min_supporting = payload.get("min_supporting", 1)
    if isinstance(min_supporting, bool) or not isinstance(min_supporting, int):
        raise DemoRejected("min_supporting must be an int >= 1")
    try:
        rule = ThresholdRule(min_supporting=min_supporting)
    except ValueError as exc:
        raise DemoRejected(str(exc)) from exc

    raw_claims = payload.get("claims")
    raw_evidence = payload.get("evidence", [])
    if not isinstance(raw_claims, list) or not raw_claims:
        raise DemoRejected("claims must be a non-empty list")
    if len(raw_claims) > MAX_CLAIMS:
        raise DemoRejected(f"claims limited to {MAX_CLAIMS} per demo run")
    if not isinstance(raw_evidence, list) or len(raw_evidence) > MAX_EVIDENCE:
        raise DemoRejected(f"evidence must be a list of at most {MAX_EVIDENCE} items")

    # Evidence first: pin it and hash excerpts server-side.
    evidence_items: list[dict[str, Any]] = []
    seen: set[tuple[int, str]] = set()
    deduped = 0
    for item in raw_evidence:
        if not isinstance(item, dict):
            raise DemoRejected("each evidence item must be an object")
        claim_index = item.get("claim_index", 0)
        if (
            isinstance(claim_index, bool)
            or not isinstance(claim_index, int)
            or not 0 <= claim_index < len(raw_claims)
        ):
            raise DemoRejected("evidence claim_index must point at a claim")
        kind = _require_text(item, "source_kind")
        ref = _require_text(item, "source_ref")
        edition = item.get("edition")
        if not isinstance(edition, str) or not edition.strip():
            raise DemoRejected(f"evidence {kind}:{ref} is unpinned: edition is required")
        excerpt = _require_text(item, "excerpt")
        try:
            stance = EvidenceStance(_require_text(item, "stance"))
        except ValueError as exc:
            raise DemoRejected("evidence stance must be supports, contradicts or neutral") from exc
        excerpt_hash = content_hash({"excerpt": excerpt})
        key = (claim_index, excerpt_hash)
        if key in seen:
            deduped += 1
            continue
        seen.add(key)
        evidence_items.append(
            {
                "claim_index": claim_index,
                "source_kind": kind,
                "source_ref": ref,
                "edition": edition,
                "excerpt": excerpt,
                "excerpt_hash": excerpt_hash,
                "stance": stance.value,
            }
        )

    # Claims: a verified/from-earlier ref is pinned only by a matching
    # evidence excerpt; the excerpt hash becomes its content hash.
    claims: list[Claim] = []
    for index, raw in enumerate(raw_claims):
        if not isinstance(raw, dict):
            raise DemoRejected("each claim must be an object")
        try:
            tag = ClaimTag(_require_text(raw, "tag"))
            label = EpistemicLabel(_require_text(raw, "epistemic_label"))
        except ValueError as exc:
            raise DemoRejected(
                "claim tag must be verified, from-earlier or could-not-verify "
                "and epistemic_label a known strand"
            ) from exc
        refs: list[SourceRef] = []
        for raw_ref in raw.get("source_refs", []):
            if not isinstance(raw_ref, dict):
                raise DemoRejected("claim source_refs must be objects")
            kind = _require_text(raw_ref, "kind")
            ref = _require_text(raw_ref, "ref")
            edition = raw_ref.get("edition", "")
            match = next(
                (
                    e
                    for e in evidence_items
                    if e["claim_index"] == index
                    and e["source_kind"] == kind
                    and e["source_ref"] == ref
                    and e["edition"] == edition
                ),
                None,
            )
            if tag is not ClaimTag.COULD_NOT_VERIFY and match is None:
                raise DemoRejected(
                    f"claim {index} tagged {tag.value!r} has unpinned source "
                    f"{kind}:{ref} (edition {edition!r}): no matching pinned "
                    "evidence excerpt"
                )
            refs.append(
                SourceRef(
                    kind=kind,
                    ref=ref,
                    edition=edition if isinstance(edition, str) else "",
                    content_hash=match["excerpt_hash"] if match else "",
                )
            )
        try:
            claims.append(
                Claim(
                    text=_require_text(raw, "text"),
                    tag=tag,
                    epistemic_label=label,
                    source_refs=tuple(refs),
                    generator_actor_id=generator,
                )
            )
        except ValueError as exc:
            raise DemoRejected(str(exc)) from exc

    morphology_word = payload.get("morphology_word")
    if morphology_word is not None and (
        not isinstance(morphology_word, str) or not morphology_word.strip()
    ):
        raise DemoRejected("morphology_word must be a non-empty string when given")

    return {
        "question": question,
        "answer_text": answer_text,
        "generator": generator,
        "verifier": verifier,
        "rule": rule,
        "claims": claims,
        "evidence_items": evidence_items,
        "deduped": deduped,
        "morphology_word": morphology_word.strip() if morphology_word else None,
    }


def _overall(statuses: list[VerdictStatus]) -> str:
    if any(s is VerdictStatus.FAIL for s in statuses):
        return "contradicted"
    if all(s is VerdictStatus.PASS for s in statuses):
        return "supported"
    return "insufficient_evidence"


def _claims_with_verdicts(by_kind: dict[str, Any]) -> list[dict[str, Any]]:
    verdicts = {v["claim_id"]: v for v in by_kind.get("verdict_issue", {}).get("verdicts", [])}
    return [
        {**claim, "verdict": verdicts.get(claim["claim_id"])}
        for claim in by_kind.get("claim", {}).get("claims", [])
    ]


def _bundle_from_trail(store: VerifierStore, run_id: str) -> dict[str, Any]:
    """Rebuild the response bundle from stored checkpoints (idempotent)."""
    checkpoints = store.list_checkpoints(run_id)
    log = store.load_log(run_id, verify=False)
    result = log.verify()
    by_kind = {cp.step_kind: cp.payload for cp in checkpoints}
    verdict_payload = by_kind.get("verdict_issue", {})
    return {
        "run_id": run_id,
        "question": by_kind.get("question", {}).get("question"),
        "answer_text": by_kind.get("question", {}).get("answer_text"),
        "generator_actor_id": by_kind.get("question", {}).get("generator_actor_id"),
        "verifier_actor_id": by_kind.get("question", {}).get("verifier_actor_id"),
        "overall_verdict": verdict_payload.get("overall_verdict"),
        "claims": _claims_with_verdicts(by_kind),
        "evidence": by_kind.get("evidence", {}).get("evidence", []),
        "deduped_evidence": by_kind.get("evidence", {}).get("deduped_evidence", 0),
        "morphology": by_kind.get("root_extract", {}).get("morphology"),
        "checkpoints": [{"checkpoint_id": cp.checkpoint_id, **cp.to_dict()} for cp in checkpoints],
        "chain_head": log.head_hash,
        "verify": {
            "ok": result.ok,
            "checked": result.checked,
            "first_broken_seq": result.first_broken_seq,
            "reason": result.reason,
        },
        "audit_bundle": log.to_dict(),
    }


def run_demo(store: VerifierStore, *, owner_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Run one deterministic demo verification and return its bundle."""
    prepared = _prepare(payload)
    run_id = (
        "demo-"
        + content_hash({"owner_id": owner_id, "payload": payload}).removeprefix("sha256:")[:32]
    )
    existing_owner = store.run_owner(run_id)
    if existing_owner is not None:
        if existing_owner != owner_id:
            raise DemoRejected("run belongs to a different owner")
        if store.list_checkpoints(run_id):
            return _bundle_from_trail(store, run_id)

    claims: list[Claim] = prepared["claims"]
    evidence_items: list[dict[str, Any]] = prepared["evidence_items"]
    judge = IndependentVerifier(actor_id=prepared["verifier"])
    verdicts = []
    for index, claim in enumerate(claims):
        evidence = [
            Evidence(
                source_ref=SourceRef(
                    kind=e["source_kind"],
                    ref=e["source_ref"],
                    edition=e["edition"],
                    content_hash=e["excerpt_hash"],
                ),
                stance=EvidenceStance(e["stance"]),
                excerpt_hash=e["excerpt_hash"],
            )
            for e in evidence_items
            if e["claim_index"] == index
        ]
        try:
            verdicts.append(judge.verify(claim, evidence, prepared["rule"]))
        except SelfGradingError as exc:  # belt and braces; _prepare checks too
            raise DemoRejected(str(exc)) from exc

    morphology = _morphology(prepared["morphology_word"]) if prepared["morphology_word"] else None
    claim_rows = [{"claim_id": claim.claim_id, **claim.to_dict()} for claim in claims]

    store.append_checkpoint(
        run_id,
        "question",
        {
            "question": prepared["question"],
            "answer_text": prepared["answer_text"],
            "generator_actor_id": prepared["generator"],
            "verifier_actor_id": prepared["verifier"],
            "rule": prepared["rule"].name,
            "min_supporting": prepared["rule"].min_supporting,
        },
        owner_id=owner_id,
    )
    if morphology is not None:
        store.append_checkpoint(
            run_id,
            "root_extract",
            {"morphology": morphology},
            owner_id=owner_id,
            namespace="root/morphology",
        )
    store.append_checkpoint(
        run_id,
        "evidence",
        {
            "evidence": evidence_items,
            "deduped_evidence": prepared["deduped"],
        },
        owner_id=owner_id,
        namespace="root/retrieval",
    )
    for claim in claims:
        store.record_claim(run_id, claim, owner_id=owner_id)
    store.append_checkpoint(run_id, "claim", {"claims": claim_rows}, owner_id=owner_id)
    for verdict in verdicts:
        store.record_verdict(run_id, verdict, owner_id=owner_id)
    store.append_checkpoint(
        run_id,
        "verdict_issue",
        {
            "overall_verdict": _overall([v.status for v in verdicts]),
            "verdicts": [v.to_dict() for v in verdicts],
            "rationale_refs": [ref for v in verdicts for ref in v.rationale_refs],
        },
        owner_id=owner_id,
    )
    return _bundle_from_trail(store, run_id)
