"""Provenance export bundle (Loop 10 slice 1, spec §6.2).

One portable JSON document per run: claims, evidence, verdicts, the
full checkpoint trail and its chain_head. Anyone can verify it offline
with the standalone ``scripts/verify_bundle.py`` (stdlib only, no repo
imports) — that is the point: provenance a third party can check
without trusting this server.

Honest boundary, stated in the bundle itself: without an external
anchor (the chain_head published somewhere the exporter cannot
rewrite, or a signature) a fully re-forged bundle is only
self-consistent. ``bundle_digest`` binds the convenience sections
(claims/evidence/verdicts) to the chain_head so casual tampering is
detected; it is not a signature and does not change that boundary.
"""

from __future__ import annotations

from typing import Any

from verifier.chain import content_hash
from verifier.store import VerifierStore

EXPORT_BUNDLE_VERSION = 2

ANCHOR_NOTE = (
    "Without an external anchor (this chain_head published where the "
    "exporter cannot rewrite it, or a signature over it), verification "
    "proves only self-consistency: a fully re-forged bundle with a "
    "recomputed chain, head and digest would also pass. Compare "
    "chain_head against an independently obtained anchor to detect that."
)


def bundle_digest(bundle: dict[str, Any]) -> str:
    """Digest binding claims/evidence/verdicts to run_id + chain_head."""
    return str(
        content_hash(
            {
                "run_id": bundle["run_id"],
                "chain_head": bundle["chain_head"],
                "claims": bundle["claims"],
                "evidence": bundle["evidence"],
                "verdicts": bundle["verdicts"],
            }
        )
    )


def _evidence_from_checkpoints(checkpoints: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Evidence lives chain-bound inside checkpoint payloads (demo and
    deep-research flows); surface it as a top-level section, deduped by
    excerpt_hash + claim link, in chain order."""
    seen: set[str] = set()
    evidence: list[dict[str, Any]] = []
    for checkpoint in checkpoints:
        items = checkpoint.get("payload", {}).get("evidence")
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or "excerpt_hash" not in item:
                continue
            key = content_hash(item)
            if key in seen:
                continue
            seen.add(key)
            evidence.append(item)
    return evidence


def build_export_bundle(store: VerifierStore, run_id: str) -> dict[str, Any]:
    """Export one run. Chain is verified on load; a tampered trail
    raises ChainTamperError instead of exporting a broken bundle."""
    log = store.load_log(run_id, verify=True)
    checkpoints = [cp.to_dict() for cp in log.checkpoints]
    bundle: dict[str, Any] = {
        "bundle_version": EXPORT_BUNDLE_VERSION,
        "run_id": run_id,
        "claims": store.list_claims(run_id),
        "evidence": _evidence_from_checkpoints(checkpoints),
        "verdicts": store.list_verdicts(run_id),
        "checkpoints": checkpoints,
        "chain_head": log.head_hash,
        "anchor_note": ANCHOR_NOTE,
    }
    bundle["bundle_digest"] = bundle_digest(bundle)
    return bundle
