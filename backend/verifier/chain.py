"""Append-only hash-chain checkpoint log (verifier spec §3, slice 1).

In-memory core: each checkpoint hashes the previous checkpoint's
``chain_hash`` together with its own canonical-JSON payload, so any
mutation, reorder or deletion breaks ``verify()``. Persistence (SQLite,
spec §3.1) and the inspect/SSE API are later slices; the chain math and
the export bundle shape land here first so they can be proven alone.

Deterministic by construction: no wall-clock timestamps inside the
hashed content, canonical JSON (sorted keys, UTF-8, no NaN/Infinity),
so the same inputs always produce the same chain head — that is what
makes replay (spec §6.1) checkable.
"""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

GENESIS_HASH = "sha256:" + "0" * 64

BUNDLE_VERSION = 1


def is_valid_content_hash(value: object) -> bool:
    """True only for ``sha256:<64 lowercase hex>`` (the content_hash shape)."""
    if not isinstance(value, str) or not value.startswith("sha256:"):
        return False
    digest = value[len("sha256:") :]
    return len(digest) == 64 and all(c in "0123456789abcdef" for c in digest)


def genesis_hash(run_id: str) -> str:
    """Run-bound genesis: the first checkpoint's prev_hash commits to the
    run_id, so a bundle cannot be re-labelled as another run (Lane G)."""
    return content_hash({"genesis": "mizan-verifier", "run_id": run_id})


def canonical_json(value: Any) -> str:
    """Deterministic JSON: sorted keys, unicode preserved, strict numbers.

    Raises TypeError for non-JSON types and ValueError for NaN/Infinity,
    which have no portable JSON spelling and would break hash stability
    across implementations (e.g. the standalone verify_bundle.py).
    """
    _require_string_keys(value)
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def _require_string_keys(value: Any) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(f"canonical JSON requires string keys, got {key!r}")
            _require_string_keys(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _require_string_keys(item)


def content_hash(value: Any) -> str:
    digest = hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


@dataclass(frozen=True)
class Checkpoint:
    seq: int
    step_kind: str
    payload: dict[str, Any]
    prev_hash: str
    chain_hash: str
    supersedes: str | None = None
    # Execution-tree fields (spec §3.1/§3.2, slice 2): which checkpoint
    # spawned this step's execution, which execution ran it, and its
    # namespace ("root", "root/retrieval/quran", ...). Inside the hashed
    # content, so the tree shape itself is tamper-evident.
    parent_checkpoint_id: str | None = None
    execution_id: str = "root"
    namespace: str = "root"

    @property
    def checkpoint_id(self) -> str:
        # Content-addressed: the chain hash already binds seq, payload
        # and history, so it doubles as the id (spec: rationale_refs and
        # supersedes point at checkpoint ids).
        return self.chain_hash

    def hashed_content(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "step_kind": self.step_kind,
            "payload": self.payload,
            "prev_hash": self.prev_hash,
            "supersedes": self.supersedes,
            "parent_checkpoint_id": self.parent_checkpoint_id,
            "execution_id": self.execution_id,
            "namespace": self.namespace,
        }

    def recompute_hash(self) -> str:
        return content_hash(self.hashed_content())

    def to_dict(self) -> dict[str, Any]:
        return {**self.hashed_content(), "chain_hash": self.chain_hash}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Checkpoint:
        return cls(
            seq=data["seq"],
            step_kind=data["step_kind"],
            payload=data["payload"],
            prev_hash=data["prev_hash"],
            chain_hash=data["chain_hash"],
            supersedes=data.get("supersedes"),
            parent_checkpoint_id=data.get("parent_checkpoint_id"),
            execution_id=data.get("execution_id", "root"),
            namespace=data.get("namespace", "root"),
        )


@dataclass(frozen=True)
class ChainVerification:
    ok: bool
    checked: int
    first_broken_seq: int | None = None
    reason: str | None = None


@dataclass
class CheckpointLog:
    """Append-only log for one verifier run. No update/delete API exists;
    a correction is a new checkpoint that ``supersedes`` the old one
    (spec §2 principle 2)."""

    run_id: str
    _checkpoints: list[Checkpoint] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.run_id.strip():
            raise ValueError("run_id must be non-empty")

    @property
    def checkpoints(self) -> tuple[Checkpoint, ...]:
        return tuple(self._checkpoints)

    @property
    def head_hash(self) -> str:
        if not self._checkpoints:
            return genesis_hash(self.run_id)
        return self._checkpoints[-1].chain_hash

    def append(
        self,
        step_kind: str,
        payload: dict[str, Any],
        supersedes: str | None = None,
        parent_checkpoint_id: str | None = None,
        execution_id: str = "root",
        namespace: str = "root",
    ) -> Checkpoint:
        if not step_kind.strip():
            raise ValueError("step_kind must be non-empty")
        if not execution_id.strip() or not namespace.strip():
            raise ValueError("execution_id and namespace must be non-empty")
        known = {cp.checkpoint_id for cp in self._checkpoints}
        if supersedes is not None and supersedes not in known:
            raise ValueError(f"supersedes references unknown checkpoint: {supersedes}")
        # No orphans (spec §3.2): a child step names the parent checkpoint
        # that spawned its execution, and that parent must be in the trail.
        if parent_checkpoint_id is not None and parent_checkpoint_id not in known:
            raise ValueError(
                f"parent_checkpoint_id references unknown checkpoint: {parent_checkpoint_id}"
            )
        # Deep-copy so later caller mutation cannot rewrite history.
        frozen_payload = copy.deepcopy(payload)
        # Fail fast on unhashable payloads instead of at verify time.
        canonical_json(frozen_payload)
        draft = Checkpoint(
            seq=len(self._checkpoints) + 1,
            step_kind=step_kind,
            payload=frozen_payload,
            prev_hash=self.head_hash,
            chain_hash="",
            supersedes=supersedes,
            parent_checkpoint_id=parent_checkpoint_id,
            execution_id=execution_id,
            namespace=namespace,
        )
        checkpoint = Checkpoint(
            seq=draft.seq,
            step_kind=draft.step_kind,
            payload=draft.payload,
            prev_hash=draft.prev_hash,
            chain_hash=draft.recompute_hash(),
            supersedes=draft.supersedes,
            parent_checkpoint_id=draft.parent_checkpoint_id,
            execution_id=draft.execution_id,
            namespace=draft.namespace,
        )
        self._checkpoints.append(checkpoint)
        return checkpoint

    def verify(self) -> ChainVerification:
        prev_hash = genesis_hash(self.run_id)
        for index, checkpoint in enumerate(self._checkpoints):
            expected_seq = index + 1
            if checkpoint.seq != expected_seq:
                return ChainVerification(
                    ok=False,
                    checked=index,
                    first_broken_seq=checkpoint.seq,
                    reason=f"seq gap/reorder: expected {expected_seq}, found {checkpoint.seq}",
                )
            if checkpoint.prev_hash != prev_hash:
                return ChainVerification(
                    ok=False,
                    checked=index,
                    first_broken_seq=checkpoint.seq,
                    reason="prev_hash does not link to previous checkpoint",
                )
            if checkpoint.recompute_hash() != checkpoint.chain_hash:
                return ChainVerification(
                    ok=False,
                    checked=index,
                    first_broken_seq=checkpoint.seq,
                    reason="chain_hash mismatch: payload mutated after append",
                )
            prev_hash = checkpoint.chain_hash
        return ChainVerification(ok=True, checked=len(self._checkpoints))

    def to_dict(self) -> dict[str, Any]:
        """Audit-bundle shape (spec §6.2), checkpoints in chain order."""
        return {
            "bundle_version": BUNDLE_VERSION,
            "run_id": self.run_id,
            "checkpoints": [cp.to_dict() for cp in self._checkpoints],
            "chain_head": self.head_hash,
        }

    @classmethod
    def from_checkpoints(cls, run_id: str, checkpoints: list[Checkpoint]) -> CheckpointLog:
        log = cls(run_id=run_id)
        log._checkpoints = list(checkpoints)
        return log

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CheckpointLog:
        """Import an audit bundle, verifying it before trusting it.

        Truncation-evident only against the bundle's own ``chain_head``:
        a truncated or re-labelled bundle is rejected here. A fully
        re-forged bundle with a recomputed head still passes without an
        external anchor (published head / signature) — that boundary is
        documented, not hidden (Lane G).
        """
        if data.get("bundle_version") != BUNDLE_VERSION:
            raise ValueError(f"unsupported bundle_version: {data.get('bundle_version')!r}")
        log = cls.from_checkpoints(
            run_id=data["run_id"],
            checkpoints=[Checkpoint.from_dict(cp) for cp in data["checkpoints"]],
        )
        result = log.verify()
        if not result.ok:
            raise ValueError(
                f"bundle chain broken at seq {result.first_broken_seq}: {result.reason}"
            )
        if data.get("chain_head") != log.head_hash:
            raise ValueError(
                "bundle chain_head does not match recomputed head (truncated or tampered bundle)"
            )
        return log
