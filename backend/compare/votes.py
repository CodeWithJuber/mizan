"""Compare votes: which model a person picked in a blind round (docs/compare.md).

Kept in ``$MIZAN_DATA_DIR/compare_votes.db``, one row per vote: its id, the SHA-256 of the
voter's id (never the id itself), the models in label order, the winner's model id (null
for a tie), the tie flag and the UTC time. The prompt and the answers are never stored.

Reads and deletes of a store that was never written find nothing and create nothing; a
write that cannot open the store raises ``OSError`` or ``sqlite3.Error`` for the caller to
report (the reveal still answers: api/modes.py).
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

_lock = threading.Lock()
# Every column after the key, as held_actions.db adds its later ones: a store written
# before a column existed gains it with this default when it is opened.
_COLUMNS = (
    ("owner", "TEXT NOT NULL DEFAULT ''"),
    ("models", "TEXT NOT NULL DEFAULT '[]'"),
    ("winner", "TEXT"),
    ("tie", "INTEGER NOT NULL DEFAULT 0"),
    ("created_at", "TEXT NOT NULL DEFAULT ''"),
)


def owner_hash(owner_id: str) -> str:
    return hashlib.sha256(owner_id.encode()).hexdigest()


def _path() -> Path:
    return Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "compare_votes.db"


def _connect(path: Path) -> sqlite3.Connection:
    """The store, brought up to date."""
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    # A freed row is overwritten with zeros, so deleted words leave no copy in the file.
    conn.execute("PRAGMA secure_delete = ON")
    with conn:
        conn.execute("CREATE TABLE IF NOT EXISTS votes (id TEXT PRIMARY KEY)")
        present = {row[1] for row in conn.execute("PRAGMA table_info(votes)")}
        for column, kind in _COLUMNS:
            if column not in present:
                conn.execute(f"ALTER TABLE votes ADD COLUMN {column} {kind}")
        conn.execute("CREATE INDEX IF NOT EXISTS votes_owner ON votes(owner, created_at)")
    return conn


def record(owner_id: str, models: list[str], winner: str | None) -> str:
    """Keep one vote; ``winner`` None is a tie. Returns the vote's id."""
    if winner is not None and winner not in models:
        raise ValueError("the winner is one of the round's models")
    vote_id = uuid.uuid4().hex
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock, closing(_connect(path)) as conn, conn:
        conn.execute(
            "INSERT INTO votes (id, owner, models, winner, tie, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                vote_id,
                owner_hash(owner_id),
                json.dumps(models),
                winner,
                int(winner is None),
                datetime.now(UTC).isoformat(timespec="seconds"),
            ),
        )
    return vote_id


def _vote(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "models": json.loads(row["models"]),
        "winner": row["winner"],
        "tie": bool(row["tie"]),
        "created_at": row["created_at"],
    }


def mine(owner_id: str, limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
    """A page of the person's votes, newest first, and how many they have."""
    path = _path()
    if not path.exists():
        return [], 0
    with closing(_connect(path)) as conn:
        owner = owner_hash(owner_id)
        total = conn.execute("SELECT COUNT(*) FROM votes WHERE owner = ?", (owner,)).fetchone()[0]
        rows = conn.execute(
            "SELECT * FROM votes WHERE owner = ? ORDER BY created_at DESC, rowid DESC "
            "LIMIT ? OFFSET ?",
            (owner, limit, offset),
        ).fetchall()
    return [_vote(row) for row in rows], int(total)


def rounds(owner_id: str | None) -> list[dict]:
    """The rounds to rank, oldest first: the person's, or everyone's for ``None``."""
    path = _path()
    if not path.exists():
        return []
    with closing(_connect(path)) as conn:
        if owner_id is None:
            rows = conn.execute("SELECT * FROM votes ORDER BY created_at, rowid").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM votes WHERE owner = ? ORDER BY created_at, rowid",
                (owner_hash(owner_id),),
            ).fetchall()
    return [_vote(row) for row in rows]


def erase(owner_id: str) -> int:
    """Delete every vote of the person; how many there were."""
    path = _path()
    if not path.exists():
        return 0
    with _lock, closing(_connect(path)) as conn, conn:
        return conn.execute("DELETE FROM votes WHERE owner = ?", (owner_hash(owner_id),)).rowcount
