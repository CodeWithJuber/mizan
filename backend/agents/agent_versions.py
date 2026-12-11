"""Every saved change of an agent kept as a version: who changed it, when, and which
fields changed from what to what (docs/personal-agents.md, Edit history).

Versions are kept per agent owner in ``private/<sha256(owner)>/agent_versions.sqlite3``
(an administrator's shared agents in theirs, MIZAN's own agents under ``system``), so
erasing the person erases their agents' history too. A version holds the agent's
definition (name, provider, model, persona, settings, shared), never its record or
memory. Restoring an old version applies its fields and is itself a new version.
The first change of an agent made before history existed first keeps the definition
it had then, as version 1.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from agents import agent_settings

KEEP = 100
FIELDS = ("name", "provider", "model", "system_prompt", "settings", "shared")
_lock = threading.Lock()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS versions (
    agent_id TEXT NOT NULL, version INTEGER NOT NULL, at REAL NOT NULL, by TEXT,
    action TEXT NOT NULL, fields TEXT NOT NULL, diff TEXT NOT NULL, restored_from INTEGER,
    PRIMARY KEY (agent_id, version));
"""


def _path(owner: str | None) -> Path:
    root = Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "private"
    return (
        root / hashlib.sha256((owner or "system").encode()).hexdigest() / ("agent_versions.sqlite3")
    )


@contextmanager
def _connect(owner: str | None, *, create: bool = True) -> Iterator[sqlite3.Connection | None]:
    path = _path(owner)
    if not create and not path.exists():
        yield None
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA secure_delete = ON")
        conn.executescript(_SCHEMA)
        with conn:
            yield conn
    finally:
        conn.close()


def snapshot(agent: Any) -> dict:
    """The agent's definition as a version keeps it."""
    config = getattr(agent, "config", None) or {}
    override = config.get("provider_override") or {}
    client = getattr(agent, "ai_client", None)
    return {
        "name": str(getattr(agent, "name", "") or ""),
        "provider": override.get("provider") or getattr(client, "provider_name", None),
        "model": override.get("model") or getattr(agent, "ai_model", None),
        "system_prompt": str(config.get("system_prompt") or ""),
        "settings": agent_settings.of(config),
        "shared": bool(getattr(agent, "shared", True)),
    }


def diff(before: dict | None, after: dict) -> list[dict]:
    """Each changed field, settings key by key, as {field, before, after}."""
    before = before or {}
    changes: list[dict] = []
    for field in FIELDS:
        old, new = before.get(field), after.get(field)
        if field == "settings":
            old, new = old or {}, new or {}
            for key in sorted(set(old) | set(new)):
                if old.get(key) != new.get(key):
                    changes.append(
                        {"field": f"settings.{key}", "before": old.get(key), "after": new.get(key)}
                    )
        elif old != new:
            changes.append({"field": field, "before": old, "after": new})
    return changes


def _row(row: sqlite3.Row, *, raw: bool = False) -> dict:
    """A version as shown. A secret that crept into a persona is covered by Satr in what
    is listed; ``raw`` (a restore) gives the definition as it was kept."""
    from security import satr

    fields, changes = json.loads(row["fields"]), json.loads(row["diff"])
    return {
        "version": row["version"],
        "at": row["at"],
        "by": row["by"],
        "action": row["action"],
        "fields": fields if raw else satr.cover(fields),
        "diff": changes if raw else satr.cover(changes),
        "restored_from": row["restored_from"],
    }


def record(
    owner: str | None,
    agent_id: str,
    before: dict | None,
    after: dict,
    *,
    by: str | None,
    action: str,
    restored_from: int | None = None,
) -> dict | None:
    """Keep ``after`` as the agent's next version; None when nothing changed."""
    with _lock, _connect(owner) as conn:
        assert conn is not None
        last = conn.execute(
            "SELECT * FROM versions WHERE agent_id = ? ORDER BY version DESC LIMIT 1",
            (agent_id,),
        ).fetchone()
        now = time.time()
        if last is None and before is not None and action != "created":
            # History begins here: keep what the agent was before this change.
            conn.execute(
                "INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)",
                (agent_id, 1, now, None, "before history", json.dumps(before), "[]", None),
            )
            previous: dict | None = before
            number = 2
        else:
            previous = json.loads(last["fields"]) if last is not None else None
            number = (last["version"] + 1) if last is not None else 1
        changes = diff(previous, after)
        if previous is not None and not changes and action != "restored":
            return None
        conn.execute(
            "INSERT INTO versions VALUES (?,?,?,?,?,?,?,?)",
            (agent_id, number, now, by, action, json.dumps(after), json.dumps(changes),
             restored_from),
        )  # fmt: skip
        conn.execute(
            "DELETE FROM versions WHERE agent_id = ? AND version <= ?", (agent_id, number - KEEP)
        )
        return _row(
            conn.execute(
                "SELECT * FROM versions WHERE agent_id = ? AND version = ?", (agent_id, number)
            ).fetchone()
        )


def listing(
    owner: str | None, agent_id: str, limit: int = 20, offset: int = 0
) -> tuple[list[dict], int]:
    limit, offset = max(1, min(int(limit), 100)), max(0, int(offset))
    with _connect(owner, create=False) as conn:
        if conn is None:
            return [], 0
        total = conn.execute(
            "SELECT COUNT(*) FROM versions WHERE agent_id = ?", (agent_id,)
        ).fetchone()[0]
        rows = conn.execute(
            "SELECT * FROM versions WHERE agent_id = ? ORDER BY version DESC LIMIT ? OFFSET ?",
            (agent_id, limit, offset),
        ).fetchall()
    return [_row(row) for row in rows], int(total)


def get(owner: str | None, agent_id: str, version: int) -> dict | None:
    with _connect(owner, create=False) as conn:
        if conn is None:
            return None
        row = conn.execute(
            "SELECT * FROM versions WHERE agent_id = ? AND version = ?", (agent_id, version)
        ).fetchone()
    return _row(row, raw=True) if row else None


def erase_all(owner: str | None) -> int:
    """The person's account is deleted: every agent's history of theirs goes, with the
    database file itself (``secure_delete`` leaves no words in its free pages)."""
    path = _path(owner)
    with _lock:
        if not path.exists():
            return 0
        count = 0
        try:
            conn = sqlite3.connect(path, timeout=10)
            try:
                count = int(
                    conn.execute("SELECT COUNT(DISTINCT agent_id) FROM versions").fetchone()[0]
                )
            finally:
                conn.close()
        except sqlite3.Error:
            pass
        for suffix in ("", "-wal", "-shm", "-journal"):
            Path(f"{path}{suffix}").unlink(missing_ok=True)
    return count


def forget(owner: str | None, agent_id: str) -> int:
    """The agent is gone: its history goes with it."""
    with _lock, _connect(owner, create=False) as conn:
        if conn is None:
            return 0
        return conn.execute("DELETE FROM versions WHERE agent_id = ?", (agent_id,)).rowcount
