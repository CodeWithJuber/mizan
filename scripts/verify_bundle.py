#!/usr/bin/env python3
"""Verify a Mizan verifier provenance bundle offline. Stdlib only.

No repo imports, no network, no server trust: this script re-derives
the hash chain, chain_head, bundle digest and claim rules from the
bundle file alone, so a third party can check an exported run
(GET /api/verifier/runs/{run_id}/export) anywhere Python runs.

Usage:
    python3 verify_bundle.py bundle.json [--anchor sha256:<64 hex>]

Exit codes: 0 = bundle consistent (see anchor status in the report),
1 = verification failure, 2 = usage / IO / JSON parse error.

Honest boundary: without --anchor, a fully re-forged bundle with a
recomputed chain, head and digest also passes. That result is
reported as SELF-CONSISTENT ONLY, never as externally verified.
--anchor compares chain_head against a value obtained independently
(published head, signed receipt, another channel); a mismatch fails.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import unicodedata
from typing import Any

CLAIM_TAGS = {"verified", "from-earlier", "could-not-verify"}
EPISTEMIC_LABELS = {
    "observation",
    "reason",
    "verified-transmission",
    "intuition",
    "private-inspiration",
}
VERDICT_STATUSES = {"pass", "fail", "could-not-verify"}
EVIDENCE_STANCES = {"supports", "contradicts", "neutral"}


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def content_hash(value: Any) -> str:
    digest = hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def is_valid_hash(value: object) -> bool:
    if not isinstance(value, str) or not value.startswith("sha256:"):
        return False
    digest = value[len("sha256:") :]
    return len(digest) == 64 and all(c in "0123456789abcdef" for c in digest)


def normalize_actor(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    for char in value:
        if unicodedata.category(char) in ("Cf", "Cc") and char not in "\t\n\r":
            return None
    normalized = value.strip().casefold()
    if not normalized or any(c.isspace() for c in normalized):
        return None
    return normalized


class Report:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.notes: list[str] = []

    def fail(self, message: str) -> None:
        self.failures.append(message)

    def note(self, message: str) -> None:
        self.notes.append(message)


def check_chain(bundle: dict[str, Any], report: Report) -> str | None:
    """Re-derive the chain; return recomputed head or None on failure."""
    run_id = bundle.get("run_id")
    if not isinstance(run_id, str) or not run_id.strip():
        report.fail("run_id missing or empty")
        return None
    checkpoints = bundle.get("checkpoints")
    if not isinstance(checkpoints, list):
        report.fail("checkpoints missing or not a list")
        return None
    prev_hash = content_hash({"genesis": "mizan-verifier", "run_id": run_id})
    for index, cp in enumerate(checkpoints):
        seq = index + 1
        if not isinstance(cp, dict):
            report.fail(f"checkpoint {seq}: not an object")
            return None
        if cp.get("seq") != seq:
            report.fail(f"checkpoint seq gap/reorder: expected {seq}, found {cp.get('seq')!r}")
            return None
        if cp.get("prev_hash") != prev_hash:
            report.fail(f"checkpoint {seq}: prev_hash does not link to previous")
            return None
        hashed = {
            "seq": cp.get("seq"),
            "step_kind": cp.get("step_kind"),
            "payload": cp.get("payload"),
            "prev_hash": cp.get("prev_hash"),
            "supersedes": cp.get("supersedes"),
            "parent_checkpoint_id": cp.get("parent_checkpoint_id"),
            "execution_id": cp.get("execution_id", "root"),
            "namespace": cp.get("namespace", "root"),
        }
        try:
            recomputed = content_hash(hashed)
        except (TypeError, ValueError) as exc:
            report.fail(f"checkpoint {seq}: payload not canonical JSON ({exc})")
            return None
        if recomputed != cp.get("chain_hash"):
            report.fail(f"checkpoint {seq}: chain_hash mismatch (payload tampered)")
            return None
        prev_hash = cp["chain_hash"]
    report.note(f"checkpoints checked: {len(checkpoints)}")
    if bundle.get("chain_head") != prev_hash:
        report.fail("chain_head does not match recomputed head (truncated or tampered bundle)")
        return None
    report.note(f"chain_head: {prev_hash}")
    return prev_hash


def check_claims(bundle: dict[str, Any], report: Report) -> dict[str, dict[str, Any]]:
    claims = bundle.get("claims", [])
    if not isinstance(claims, list):
        report.fail("claims is not a list")
        return {}
    by_id: dict[str, dict[str, Any]] = {}
    for claim in claims:
        if not isinstance(claim, dict):
            report.fail("claim entry is not an object")
            continue
        claim_id = claim.get("claim_id")
        label = f"claim {str(claim_id)[:19]}..."
        tag = claim.get("tag")
        if tag not in CLAIM_TAGS:
            report.fail(f"{label}: unknown tag {tag!r}")
            continue
        if claim.get("epistemic_label") not in EPISTEMIC_LABELS:
            report.fail(f"{label}: unknown epistemic_label {claim.get('epistemic_label')!r}")
        if tag == "verified" and claim.get("epistemic_label") in (
            "intuition",
            "private-inspiration",
        ):
            report.fail(f"{label}: {claim.get('epistemic_label')} cannot wear a verified tag")
        refs = claim.get("source_refs")
        if not isinstance(refs, list):
            report.fail(f"{label}: source_refs is not a list")
            refs = []
        if tag != "could-not-verify":
            if not refs:
                report.fail(f"{label}: tag {tag!r} requires source_refs")
            for ref in refs:
                if not isinstance(ref, dict) or not str(ref.get("edition", "")).strip():
                    report.fail(f"{label}: tag {tag!r} requires pinned refs with edition")
                elif not is_valid_hash(ref.get("hash", ref.get("content_hash"))):
                    report.fail(f"{label}: tag {tag!r} requires pinned refs with content hash")
        if normalize_actor(claim.get("generator_actor_id")) is None:
            report.fail(f"{label}: invalid generator_actor_id")
        # claim_id is content-addressed over the claim dict without the id.
        body = {k: v for k, v in claim.items() if k != "claim_id"}
        try:
            expected_id = content_hash(body)
        except (TypeError, ValueError):
            expected_id = None
        if claim_id != expected_id:
            report.fail(f"{label}: claim_id does not match claim content (tampered)")
            continue
        by_id[claim_id] = claim
    report.note(f"claims checked: {len(claims)}")
    return by_id


def check_evidence(bundle: dict[str, Any], report: Report) -> set[str]:
    evidence = bundle.get("evidence", [])
    if not isinstance(evidence, list):
        report.fail("evidence is not a list")
        return set()
    excerpt_hashes: set[str] = set()
    for item in evidence:
        if not isinstance(item, dict):
            report.fail("evidence entry is not an object")
            continue
        if not is_valid_hash(item.get("excerpt_hash")):
            report.fail("evidence excerpt_hash is not sha256:<64 lowercase hex>")
            continue
        excerpt_hashes.add(item["excerpt_hash"])
        if item.get("stance") not in EVIDENCE_STANCES:
            report.fail(f"evidence stance unknown: {item.get('stance')!r}")
        ref = item.get("source_ref")
        if not isinstance(ref, dict) or not str(ref.get("ref", "")).strip():
            report.fail("evidence source_ref missing ref")
    report.note(f"evidence checked: {len(evidence)}")
    return excerpt_hashes


def check_verdicts(
    bundle: dict[str, Any],
    report: Report,
    claims_by_id: dict[str, dict[str, Any]],
    excerpt_hashes: set[str],
) -> None:
    verdicts = bundle.get("verdicts", [])
    if not isinstance(verdicts, list):
        report.fail("verdicts is not a list")
        return
    checkpoint_ids = {
        cp.get("chain_hash") for cp in bundle.get("checkpoints", []) if isinstance(cp, dict)
    }
    for verdict in verdicts:
        if not isinstance(verdict, dict):
            report.fail("verdict entry is not an object")
            continue
        status = verdict.get("status")
        if status not in VERDICT_STATUSES:
            report.fail(f"verdict status unknown: {status!r}")
            continue
        claim = claims_by_id.get(verdict.get("claim_id"))
        if claim is None:
            report.fail("verdict references a claim not in the bundle")
            continue
        verifier = normalize_actor(verdict.get("verifier_actor_id"))
        generator = normalize_actor(claim.get("generator_actor_id"))
        if verifier is None:
            report.fail("verdict verifier_actor_id invalid")
        elif verifier == generator:
            report.fail("verdict is self-graded: verifier equals generator")
        refs = verdict.get("rationale_refs")
        if not isinstance(refs, list) or any(
            not isinstance(r, str) or not r.strip() for r in refs or []
        ):
            report.fail("verdict rationale_refs must be non-empty strings")
            refs = []
        if status != "could-not-verify" and not refs:
            report.fail(f"verdict {status!r} requires rationale_refs")
        for ref in refs:
            if excerpt_hashes and ref not in excerpt_hashes and ref not in checkpoint_ids:
                report.fail("verdict rationale_ref not found in evidence/checkpoints")
    report.note(f"verdicts checked: {len(verdicts)}")


def check_digest(bundle: dict[str, Any], report: Report) -> None:
    if bundle.get("bundle_version") != 2:
        return  # v1 chain-only bundles carry no digest/sections
    expected = content_hash(
        {
            "run_id": bundle.get("run_id"),
            "chain_head": bundle.get("chain_head"),
            "claims": bundle.get("claims"),
            "evidence": bundle.get("evidence"),
            "verdicts": bundle.get("verdicts"),
        }
    )
    if bundle.get("bundle_digest") != expected:
        report.fail("bundle_digest mismatch (claims/evidence/verdicts tampered)")
    else:
        report.note("bundle_digest: ok")


def verify(bundle: Any, anchor: str | None) -> tuple[Report, str | None]:
    report = Report()
    if not isinstance(bundle, dict):
        report.fail("bundle is not a JSON object")
        return report, None
    if bundle.get("bundle_version") not in (1, 2):
        report.fail(f"unsupported bundle_version: {bundle.get('bundle_version')!r}")
        return report, None
    report.note(f"run_id: {bundle.get('run_id')}")
    report.note(f"bundle_version: {bundle.get('bundle_version')}")
    head = check_chain(bundle, report)
    claims_by_id = check_claims(bundle, report)
    excerpt_hashes = check_evidence(bundle, report)
    check_verdicts(bundle, report, claims_by_id, excerpt_hashes)
    check_digest(bundle, report)
    if anchor is not None:
        if not is_valid_hash(anchor):
            report.fail(f"anchor is not sha256:<64 lowercase hex>: {anchor!r}")
        elif head is not None and anchor != head:
            report.fail(f"anchor mismatch: bundle chain_head {head} != anchor {anchor}")
        elif head is not None:
            report.note("anchor: match")
    return report, head


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify a Mizan verifier provenance bundle offline (stdlib only)."
    )
    parser.add_argument("bundle", help="path to the exported bundle JSON")
    parser.add_argument(
        "--anchor",
        default=None,
        help="independently obtained chain_head (sha256:<64 hex>) to compare against",
    )
    args = parser.parse_args(argv)
    try:
        with open(args.bundle, encoding="utf-8") as handle:
            bundle = json.load(handle)
    except OSError as exc:
        print(f"error: cannot read bundle: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: bundle is not valid JSON: {exc}", file=sys.stderr)
        return 2
    report, head = verify(bundle, args.anchor)
    for note in report.notes:
        print(note)
    if report.failures:
        for failure in report.failures:
            print(f"FAIL: {failure}")
        print("RESULT: FAIL")
        return 1
    if args.anchor is not None:
        print("RESULT: PASS (ANCHORED — chain_head matches the external anchor)")
    else:
        print(
            "RESULT: PASS (SELF-CONSISTENT ONLY — no external anchor given; "
            "a fully re-forged bundle would also pass. Re-run with "
            f"--anchor {head} obtained independently to anchor it.)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
