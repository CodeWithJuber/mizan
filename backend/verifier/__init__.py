"""Verifier trust core: claim layer, hash-chain checkpoints, independent
judge, SQLite trail store.

Deterministic, stdlib-only, no LLM calls. See
docs/verifier-trust-core.md and the checkpoint/SSE spec for the full
design; slice 2 adds persistence + the read-only inspect API
(backend/api/verifier_inspect.py).
"""

from verifier.chain import (
    Checkpoint,
    CheckpointLog,
    canonical_json,
    content_hash,
    genesis_hash,
    is_valid_content_hash,
)
from verifier.claims import (
    Claim,
    ClaimTag,
    EpistemicLabel,
    SourceRef,
    normalize_actor_id,
)
from verifier.export import EXPORT_BUNDLE_VERSION, build_export_bundle, bundle_digest
from verifier.judge import (
    Evidence,
    EvidenceStance,
    IndependentVerifier,
    SelfGradingError,
    ThresholdRule,
    Verdict,
    VerdictStatus,
)
from verifier.store import ChainTamperError, VerifierStore, default_db_path

__all__ = [
    "ChainTamperError",
    "Checkpoint",
    "CheckpointLog",
    "EXPORT_BUNDLE_VERSION",
    "Claim",
    "ClaimTag",
    "EpistemicLabel",
    "Evidence",
    "EvidenceStance",
    "IndependentVerifier",
    "SelfGradingError",
    "SourceRef",
    "ThresholdRule",
    "Verdict",
    "VerdictStatus",
    "VerifierStore",
    "build_export_bundle",
    "bundle_digest",
    "canonical_json",
    "content_hash",
    "default_db_path",
    "genesis_hash",
    "is_valid_content_hash",
    "normalize_actor_id",
]
