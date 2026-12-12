"""Escalation: a person hands a case up to an administrator, with its full context.

The person starts it, never MIZAN: "Ask an admin" on an action MIZAN held for them, on
one of their runs (Katib), or on a chat, with their own note. Starting it is their
consent for administrators to see that one case: the held action's exact parameters, or
the run's steps (secrets covered). Administrators see open cases, answer with advice,
and for a held action may deny it; they can never allow anything on the person's behalf
(a tool two people must allow goes through dual control instead). The person is told
when it is answered, and closes it.

Kept in ``$MIZAN_DATA_DIR/escalations.db``.
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path

KINDS = ("held", "run", "chat")
# A person's open cases at once: each one tells every administrator.
MAX_OPEN = 20
# Answered and closed cases are kept this long, then pruned (daily).
KEEP_DAYS = 90
_lock = threading.Lock()


def _path() -> Path:
    root = Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan"))
    root.mkdir(parents=True, exist_ok=True)
    return root / "escalations.db"


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    # A freed row is overwritten with zeros, so deleted words leave no copy in the file.
    conn.execute("PRAGMA secure_delete = ON")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS escalations (id TEXT PRIMARY KEY, owner TEXT NOT NULL, "
        "kind TEXT NOT NULL, ref TEXT NOT NULL, note TEXT NOT NULL, created REAL NOT NULL, "
        "status TEXT NOT NULL, answer TEXT, answered_by TEXT, answered_at REAL, action TEXT, "
        "session TEXT NOT NULL DEFAULT '')"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS esc_owner ON escalations(owner, status)")
    return conn


def open_case(owner: str, kind: str, ref: str, note: str, session: str = "") -> dict:
    """A case the person opens; ``session`` is the chat it is about (erased with it)."""
    if kind not in KINDS:
        raise ValueError(f"kind is one of {', '.join(KINDS)}")
    ref = str(ref or "").strip()[:200]
    if not ref:
        raise ValueError("ref names the held action, run or chat")
    item = {
        "id": uuid.uuid4().hex,
        "owner": owner,
        "kind": kind,
        "ref": ref,
        "note": " ".join(str(note or "").split())[:1000],
        "created": time.time(),
        "status": "open",
        "session": str(session or "")[:200],
    }
    with _lock, _connect() as conn:
        if conn.execute(
            "SELECT 1 FROM escalations WHERE owner = ? AND kind = ? AND ref = ? AND status = 'open'",
            (owner, kind, ref),
        ).fetchone():
            raise ValueError("this case is already with an administrator")
        waiting = conn.execute(
            "SELECT COUNT(*) FROM escalations WHERE owner = ? AND status = 'open'", (owner,)
        ).fetchone()[0]
        if waiting >= MAX_OPEN:
            raise ValueError(f"{MAX_OPEN} questions already wait; close one first")
        conn.execute(
            "INSERT INTO escalations (id, owner, kind, ref, note, created, status, session) "
            "VALUES (:id, :owner, :kind, :ref, :note, :created, :status, :session)",
            item,
        )
    return item


def mine(owner: str, limit: int = 50) -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM escalations WHERE owner = ? ORDER BY created DESC LIMIT ?",
            (owner, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def waiting(limit: int = 100) -> list[dict]:
    """Open cases, oldest first (administrators)."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM escalations WHERE status = 'open' ORDER BY created LIMIT ?", (limit,)
        ).fetchall()
    return [dict(row) for row in rows]


def get(case: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM escalations WHERE id = ?", (case,)).fetchone()
    return dict(row) if row else None


def answer(case: str, by: str, words: str, action: str = "") -> dict | None:
    """An administrator's answer (advice, and ``deny`` for a held action); once."""
    if action not in {"", "deny"}:
        raise ValueError("an administrator may only deny, never allow")
    with _lock, _connect() as conn:
        updated = conn.execute(
            "UPDATE escalations SET status = 'answered', answer = ?, answered_by = ?, "
            "answered_at = ?, action = ? WHERE id = ? AND status = 'open'",
            (" ".join(str(words or "").split())[:2000], by, time.time(), action or None, case),
        ).rowcount
    return get(case) if updated else None


def clear_action(case: str) -> None:
    """The deny an answer named did not happen (the action was no longer waiting)."""
    with _lock, _connect() as conn:
        conn.execute("UPDATE escalations SET action = NULL WHERE id = ?", (case,))


def prune(days: int = KEEP_DAYS) -> int:
    """Answered and closed cases older than ``days`` (open ones wait for their person)."""
    if not _path().exists():
        return 0
    with _lock, _connect() as conn:
        return conn.execute(
            "DELETE FROM escalations WHERE status != 'open' AND created < ?",
            (time.time() - days * 86400,),
        ).rowcount


def close(case: str, owner: str) -> bool:
    with _lock, _connect() as conn:
        return (
            conn.execute(
                "UPDATE escalations SET status = 'closed' WHERE id = ? AND owner = ? "
                "AND status != 'closed'",
                (case, owner),
            ).rowcount
            > 0
        )


def forget_chat(owner: str, session: str) -> int:
    """Mahw: every case about the chat (the chat itself, or a held action or run of it)."""
    if not session or not _path().exists():
        return 0
    with _lock, _connect() as conn:
        return conn.execute(
            "DELETE FROM escalations WHERE owner = ? AND session = ?", (owner, session)
        ).rowcount
