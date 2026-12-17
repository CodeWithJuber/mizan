"""SQLite persistence for the verifier trail (Loop 2 slice 2, spec §3).

Append-only by API shape: there is no update/delete method. A correction
is a new checkpoint that ``supersedes`` the old one. The hash chain is
verified on load; a tampered row raises :class:`ChainTamperError`
instead of silently returning a broken trail.

Concurrency: every append runs under a process lock plus
``BEGIN IMMEDIATE`` with a busy timeout, so threads and separate store
instances on the same file serialize into one valid chain (run-wide
``seq`` order = insert order, spec §3.1 chain order).

Ownership: a run is created by its first writer and its owner never
changes; reads are owner-scoped by the inspect API (other users get
404, existence is not leaked).
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from pathlib import Path
from typing import Any

from verifier.chain import (
    ChainVerification,
    Checkpoint,
    CheckpointLog,
    canonical_json,
    content_hash,
    genesis_hash,
)
from verifier.claims import Claim
from verifier.judge import Verdict


class ChainTamperError(ValueError):
    """Stored trail failed chain verification on load."""


def default_db_path() -> Path:
    """Env override, else under the data dir, else a relative ``data/``.

    Never defaults to ``/data/...``: CI runners are not root and have no
    /data (AGENTS.md data-dir-in-ci lesson).
    """
    explicit = os.getenv("MIZAN_VERIFIER_DB")
    if explicit:
        return Path(explicit)
    return Path(os.getenv("MIZAN_DATA_DIR", "data")) / "verifier.db"


_SCHEMA = """
CREATE TABLE IF NOT EXISTS verifier_runs (
    run_id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS verifier_checkpoints (
    chain_seq INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES verifier_runs(run_id),
    seq INTEGER NOT NULL,
    checkpoint_id TEXT NOT NULL UNIQUE,
    step_kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    chain_hash TEXT NOT NULL,
    supersedes TEXT,
    parent_checkpoint_id TEXT,
    execution_id TEXT NOT NULL,
    namespace TEXT NOT NULL,
    UNIQUE(run_id, seq)
);
CREATE TABLE IF NOT EXISTS verifier_claims (
    claim_id TEXT NOT NULL,
    run_id TEXT NOT NULL REFERENCES verifier_runs(run_id),
    owner_id TEXT NOT NULL,
    claim_json TEXT NOT NULL,
    PRIMARY KEY (claim_id, run_id)
);
CREATE TABLE IF NOT EXISTS verifier_verdicts (
    verdict_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES verifier_runs(run_id),
    claim_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    verdict_json TEXT NOT NULL
);
"""


class VerifierStore:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else default_db_path()
        self._lock = threading.Lock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            self._migrate_claims_pk(conn)

    @staticmethod
    def _migrate_claims_pk(conn: sqlite3.Connection) -> None:
        # Slice 3: claims are content-addressed, so the same claim can
        # appear in many runs; the slice-2 PK (claim_id alone) made the
        # second run's verdict unrecordable. Rebuild preserving rows.
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='verifier_claims'"
        ).fetchone()
        if row is None or "PRIMARY KEY (claim_id, run_id)" in row["sql"]:
            return
        conn.executescript(
            """
            CREATE TABLE verifier_claims_new (
                claim_id TEXT NOT NULL,
                run_id TEXT NOT NULL REFERENCES verifier_runs(run_id),
                owner_id TEXT NOT NULL,
                claim_json TEXT NOT NULL,
                PRIMARY KEY (claim_id, run_id)
            );
            INSERT OR IGNORE INTO verifier_claims_new
                SELECT claim_id, run_id, owner_id, claim_json
                FROM verifier_claims;
            DROP TABLE verifier_claims;
            ALTER TABLE verifier_claims_new RENAME TO verifier_claims;
            """
        )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    # -- runs / ownership -------------------------------------------------
    def _ensure_run(self, conn: sqlite3.Connection, run_id: str, owner_id: str) -> None:
        if not run_id.strip() or not owner_id.strip():
            raise ValueError("run_id and owner_id must be non-empty")
        row = conn.execute(
            "SELECT owner_id FROM verifier_runs WHERE run_id=?", (run_id,)
        ).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO verifier_runs(run_id, owner_id) VALUES (?, ?)",
                (run_id, owner_id),
            )
        elif row["owner_id"] != owner_id:
            raise ValueError(f"run {run_id!r} belongs to a different owner")

    def run_owner(self, run_id: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT owner_id FROM verifier_runs WHERE run_id=?", (run_id,)
            ).fetchone()
        return row["owner_id"] if row else None

    # -- checkpoints ------------------------------------------------------
    def append_checkpoint(
        self,
        run_id: str,
        step_kind: str,
        payload: dict[str, Any],
        *,
        owner_id: str,
        supersedes: str | None = None,
        parent_checkpoint_id: str | None = None,
        execution_id: str = "root",
        namespace: str = "root",
    ) -> Checkpoint:
        if not step_kind.strip():
            raise ValueError("step_kind must be non-empty")
        if not execution_id.strip() or not namespace.strip():
            raise ValueError("execution_id and namespace must be non-empty")
        canonical_json(payload)  # fail fast on unhashable payloads
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                self._ensure_run(conn, run_id, owner_id)
                known = {
                    r["checkpoint_id"]
                    for r in conn.execute(
                        "SELECT checkpoint_id FROM verifier_checkpoints WHERE run_id=?",
                        (run_id,),
                    )
                }
                if supersedes is not None and supersedes not in known:
                    raise ValueError(f"supersedes references unknown checkpoint: {supersedes}")
                if parent_checkpoint_id is not None and parent_checkpoint_id not in known:
                    raise ValueError(
                        "parent_checkpoint_id references unknown checkpoint: "
                        f"{parent_checkpoint_id}"
                    )
                head = conn.execute(
                    "SELECT seq, chain_hash FROM verifier_checkpoints "
                    "WHERE run_id=? ORDER BY seq DESC LIMIT 1",
                    (run_id,),
                ).fetchone()
                seq = (head["seq"] + 1) if head else 1
                prev_hash = head["chain_hash"] if head else genesis_hash(run_id)
                draft = Checkpoint(
                    seq=seq,
                    step_kind=step_kind,
                    payload=json.loads(canonical_json(payload)),
                    prev_hash=prev_hash,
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
                conn.execute(
                    "INSERT INTO verifier_checkpoints(run_id, seq, checkpoint_id,"
                    " step_kind, payload_json, prev_hash, chain_hash, supersedes,"
                    " parent_checkpoint_id, execution_id, namespace)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        run_id,
                        checkpoint.seq,
                        checkpoint.checkpoint_id,
                        checkpoint.step_kind,
                        canonical_json(checkpoint.payload),
                        checkpoint.prev_hash,
                        checkpoint.chain_hash,
                        checkpoint.supersedes,
                        checkpoint.parent_checkpoint_id,
                        checkpoint.execution_id,
                        checkpoint.namespace,
                    ),
                )
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
        return checkpoint

    def list_checkpoints(
        self, run_id: str, *, limit: int = 500, offset: int = 0
    ) -> list[Checkpoint]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM verifier_checkpoints WHERE run_id=? ORDER BY seq LIMIT ? OFFSET ?",
                (run_id, limit, offset),
            ).fetchall()
        return [self._row_to_checkpoint(r) for r in rows]

    @staticmethod
    def _row_to_checkpoint(row: sqlite3.Row) -> Checkpoint:
        return Checkpoint(
            seq=row["seq"],
            step_kind=row["step_kind"],
            payload=json.loads(row["payload_json"]),
            prev_hash=row["prev_hash"],
            chain_hash=row["chain_hash"],
            supersedes=row["supersedes"],
            parent_checkpoint_id=row["parent_checkpoint_id"],
            execution_id=row["execution_id"],
            namespace=row["namespace"],
        )

    def load_log(self, run_id: str, *, verify: bool = True) -> CheckpointLog:
        """Load a run's trail; chain verified on load by default.

        Pages through every checkpoint: list_checkpoints defaults to a
        500-row page, and a truncated load would verify a prefix as if
        it were the whole trail (export must never do that).
        """
        checkpoints: list[Checkpoint] = []
        while True:
            page = self.list_checkpoints(run_id, limit=500, offset=len(checkpoints))
            checkpoints.extend(page)
            if len(page) < 500:
                break
        log = CheckpointLog.from_checkpoints(run_id, checkpoints)
        if verify:
            result = log.verify()
            if not result.ok:
                raise ChainTamperError(
                    f"run {run_id!r} chain broken at seq {result.first_broken_seq}: {result.reason}"
                )
        return log

    def verify_chain(self, run_id: str) -> ChainVerification:
        return self.load_log(run_id, verify=False).verify()

    # -- claims / verdicts --------------------------------------------------
    def record_claim(self, run_id: str, claim: Claim, *, owner_id: str) -> str:
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                self._ensure_run(conn, run_id, owner_id)
                # Content-addressed: re-recording the identical claim is a
                # no-op; a different claim cannot reuse the id (hash).
                conn.execute(
                    "INSERT OR IGNORE INTO verifier_claims"
                    "(claim_id, run_id, owner_id, claim_json) VALUES (?,?,?,?)",
                    (claim.claim_id, run_id, owner_id, canonical_json(claim.to_dict())),
                )
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
        return str(claim.claim_id)

    def record_verdict(self, run_id: str, verdict: Verdict, *, owner_id: str) -> str:
        verdict_id = str(content_hash({"run_id": run_id, "verdict": verdict.to_dict()}))
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                self._ensure_run(conn, run_id, owner_id)
                known = conn.execute(
                    "SELECT 1 FROM verifier_claims WHERE claim_id=? AND run_id=?",
                    (verdict.claim_id, run_id),
                ).fetchone()
                if known is None:
                    raise ValueError(
                        f"verdict references unknown claim {verdict.claim_id!r} in run {run_id!r}"
                    )
                conn.execute(
                    "INSERT OR IGNORE INTO verifier_verdicts"
                    "(verdict_id, run_id, claim_id, owner_id, verdict_json)"
                    " VALUES (?,?,?,?,?)",
                    (
                        verdict_id,
                        run_id,
                        verdict.claim_id,
                        owner_id,
                        canonical_json(verdict.to_dict()),
                    ),
                )
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
        return verdict_id

    def get_claim(
        self, claim_id: str, *, owner_id: str, is_admin: bool = False
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM verifier_claims WHERE claim_id=?", (claim_id,)
            ).fetchone()
            if row is None or (row["owner_id"] != owner_id and not is_admin):
                return None
            verdict_rows = conn.execute(
                "SELECT verdict_id, verdict_json FROM verifier_verdicts"
                " WHERE claim_id=? ORDER BY verdict_id",
                (claim_id,),
            ).fetchall()
        claim = json.loads(row["claim_json"])
        claim["claim_id"] = row["claim_id"]
        return {
            "run_id": row["run_id"],
            "claim": claim,
            "verdicts": [
                {"verdict_id": r["verdict_id"], **json.loads(r["verdict_json"])}
                for r in verdict_rows
            ],
        }

    # -- export listings (Loop 10 slice 1) --------------------------------
    def list_claims(self, run_id: str) -> list[dict[str, Any]]:
        """All claims recorded for a run, claim_id attached, id order."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT claim_id, claim_json FROM verifier_claims WHERE run_id=? ORDER BY claim_id",
                (run_id,),
            ).fetchall()
        return [{**json.loads(r["claim_json"]), "claim_id": r["claim_id"]} for r in rows]

    def list_verdicts(self, run_id: str) -> list[dict[str, Any]]:
        """All verdicts recorded for a run, verdict_id attached, id order."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT verdict_id, verdict_json FROM verifier_verdicts"
                " WHERE run_id=? ORDER BY verdict_id",
                (run_id,),
            ).fetchall()
        return [{**json.loads(r["verdict_json"]), "verdict_id": r["verdict_id"]} for r in rows]

    # -- needs-you overview (Loop 14 slice 1) ------------------------------
    def owner_trail(self, owner_id: str, *, limit: int = 500) -> dict[str, Any]:
        """One owner's checkpoints/claims/verdicted-claim-ids, newest runs first.

        Owner-scoped in SQL: another user's trail is never returned.
        Bounded by ``limit`` checkpoints so the home view stays cheap;
        claims are bounded by the same limit.
        """
        limit = max(1, min(limit, 5000))
        with self._connect() as conn:
            checkpoint_rows = conn.execute(
                "SELECT c.run_id, c.seq, c.step_kind, c.payload_json"
                " FROM verifier_checkpoints c"
                " JOIN verifier_runs r ON r.run_id = c.run_id"
                " WHERE r.owner_id=? ORDER BY c.chain_seq DESC LIMIT ?",
                (owner_id, limit),
            ).fetchall()
            claim_rows = conn.execute(
                "SELECT claim_id, run_id, claim_json FROM verifier_claims"
                " WHERE owner_id=? ORDER BY claim_id LIMIT ?",
                (owner_id, limit),
            ).fetchall()
            verdict_rows = conn.execute(
                "SELECT DISTINCT claim_id FROM verifier_verdicts WHERE owner_id=?",
                (owner_id,),
            ).fetchall()
        checkpoints = [
            {
                "run_id": r["run_id"],
                "seq": r["seq"],
                "step_kind": r["step_kind"],
                "payload": json.loads(r["payload_json"]),
            }
            for r in reversed(checkpoint_rows)
        ]
        claims = [
            {**json.loads(r["claim_json"]), "claim_id": r["claim_id"], "run_id": r["run_id"]}
            for r in claim_rows
        ]
        return {
            "checkpoints": checkpoints,
            "claims": claims,
            "verdicted_claim_ids": {r["claim_id"] for r in verdict_rows},
        }
