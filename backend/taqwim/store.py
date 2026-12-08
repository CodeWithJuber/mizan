"""A person's calendars and to-dos: one SQLite file per person.

``$MIZAN_DATA_DIR/private/<sha256(owner)>/calendar.sqlite3`` holds

- ``sources``: each calendar the person added (at most :data:`MAX_SOURCES`). Its
  address and, for CalDAV, its username and password are sealed with the connectors
  key (``connectors/secrets.py``): a private feed's address opens the feed, so it is
  a secret too. Only the host is kept in the clear, to be shown.
- ``occurrences``: the events last read from a source, for the days around today
  (``ics.window``). Deleting the source erases them.
- ``local_events``: MIZAN's own calendar, for an event added with no CalDAV source.
- ``todos``: the person's to-dos.

Every connection sets ``secure_delete``, so an erased row's bytes are overwritten,
not left in free pages.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MAX_SOURCES = 5
MAX_LOCAL_EVENTS = 5000
MAX_TODOS = 1000

_lock = threading.Lock()
_ready: set[str] = set()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, host TEXT NOT NULL,
    url TEXT NOT NULL, secret TEXT NOT NULL DEFAULT '', etag TEXT NOT NULL DEFAULT '',
    last_modified TEXT NOT NULL DEFAULT '', anchor TEXT NOT NULL DEFAULT '',
    checked REAL NOT NULL DEFAULT 0, refreshed TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '', skipped INTEGER NOT NULL DEFAULT 0,
    created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS occurrences (
    source_id TEXT NOT NULL, uid TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL,
    all_day INTEGER NOT NULL, title TEXT NOT NULL, location TEXT NOT NULL,
    notes TEXT NOT NULL, start_key TEXT NOT NULL, end_key TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS occurrences_source ON occurrences(source_id);
CREATE INDEX IF NOT EXISTS occurrences_start ON occurrences(start_key);
CREATE TABLE IF NOT EXISTS local_events (
    id TEXT PRIMARY KEY, uid TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL,
    all_day INTEGER NOT NULL, title TEXT NOT NULL, start_key TEXT NOT NULL,
    end_key TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS todos (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
    due TEXT, due_kind TEXT, due_sort TEXT, tz TEXT NOT NULL, done INTEGER NOT NULL,
    remind INTEGER NOT NULL, reminder_at TEXT, watcher_id TEXT,
    created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS todos_order ON todos(done, due_sort, created);
"""


class SourceLimit(Exception):
    """The person already has :data:`MAX_SOURCES` calendars."""


def reset() -> None:
    """Forget which files were set up (tests that change ``MIZAN_DATA_DIR``)."""
    _ready.clear()


def now_text() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _folder(owner: str) -> Path:
    root = Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "private"
    folder = root / hashlib.sha256(owner.encode()).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    return folder


@contextmanager
def _connect(owner: str) -> Iterator[sqlite3.Connection]:
    """One connection, committed and closed; an OSError means storage is unavailable."""
    path = _folder(owner) / "calendar.sqlite3"
    conn = sqlite3.connect(path, timeout=10)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA secure_delete = ON")
        if str(path) not in _ready:
            conn.executescript(_SCHEMA)
            _ready.add(str(path))
        with conn:
            yield conn
    finally:
        conn.close()


# ── Sources ─────────────────────────────────────────────────────────────


def _source(row: sqlite3.Row, events: int) -> dict:
    """What is shown of a source: never its address or credentials."""
    return {
        "id": row["id"],
        "kind": row["kind"],
        "name": row["name"],
        "host": row["host"],
        "writable": row["kind"] == "caldav",
        "events": events,
        "refreshed": row["refreshed"] or None,
        "error": row["error"] or None,
        "skipped": row["skipped"],
        "created": row["created"],
    }


def sources(owner: str) -> list[dict]:
    with _connect(owner) as conn:
        rows = conn.execute("SELECT * FROM sources ORDER BY created, id").fetchall()
        counts = dict(
            conn.execute(
                "SELECT source_id, COUNT(*) FROM occurrences GROUP BY source_id"
            ).fetchall()
        )
    return [_source(row, counts.get(row["id"], 0)) for row in rows]


def source_count(owner: str) -> int:
    with _connect(owner) as conn:
        return int(conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0])


def source_row(owner: str, source_id: str) -> dict | None:
    """The stored row, sealed fields included (for the service, never shown)."""
    with _connect(owner) as conn:
        row = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
    return dict(row) if row else None


def source_rows(owner: str) -> list[dict]:
    with _connect(owner) as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM sources ORDER BY created, id")]


def public_source(owner: str, source_id: str) -> dict | None:
    with _connect(owner) as conn:
        row = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
        if row is None:
            return None
        count = conn.execute(
            "SELECT COUNT(*) FROM occurrences WHERE source_id = ?", (source_id,)
        ).fetchone()[0]
    return _source(row, int(count))


def _occurrence_rows(source_id: str, occurrences: list[dict]) -> list[tuple]:
    return [
        (source_id, item["uid"], item["start"], item["end"], 1 if item["all_day"] else 0,
         item["title"], item["location"], item["notes"], item["start_key"], item["end_key"])
        for item in occurrences
    ]  # fmt: skip


_INSERT_OCCURRENCE = (
    "INSERT INTO occurrences (source_id, uid, start, end, all_day, title, location, notes, "
    "start_key, end_key) VALUES (?,?,?,?,?,?,?,?,?,?)"
)


def add_source(owner: str, row: dict, occurrences: list[dict]) -> dict:
    """Keep a source and what was read from it; SourceLimit past MAX_SOURCES."""
    source_id = uuid.uuid4().hex[:12]
    with _lock, _connect(owner) as conn:
        if conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0] >= MAX_SOURCES:
            raise SourceLimit()
        conn.execute(
            "INSERT INTO sources (id, kind, name, host, url, secret, etag, last_modified, "
            "anchor, checked, refreshed, error, skipped, created) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (source_id, row["kind"], row["name"], row["host"], row["url"], row.get("secret", ""),
             row.get("etag", ""), row.get("last_modified", ""), row.get("anchor", ""),
             row.get("checked", 0.0), row.get("refreshed", ""), "", row.get("skipped", 0),
             now_text()),
        )  # fmt: skip
        conn.executemany(_INSERT_OCCURRENCE, _occurrence_rows(source_id, occurrences))
    found = public_source(owner, source_id)
    assert found is not None
    return found


_STATUS = {"etag", "last_modified", "anchor", "checked", "refreshed", "error", "skipped"}


def mark(owner: str, source_id: str, occurrences: list[dict] | None = None, **status: Any) -> None:
    """Record a refresh: its status and, when it read anything, the new occurrences."""
    values = {key: value for key, value in status.items() if key in _STATUS}
    with _lock, _connect(owner) as conn:
        if values:
            assignments = ", ".join(f"{key} = ?" for key in values)
            conn.execute(
                f"UPDATE sources SET {assignments} WHERE id = ?",  # noqa: S608 - keys from _STATUS
                (*values.values(), source_id),
            )
        if occurrences is not None:
            conn.execute("DELETE FROM occurrences WHERE source_id = ?", (source_id,))
            conn.executemany(_INSERT_OCCURRENCE, _occurrence_rows(source_id, occurrences))


def add_occurrence(owner: str, source_id: str, occurrence: dict) -> None:
    """One event just written to a CalDAV calendar, shown before its next read."""
    with _lock, _connect(owner) as conn:
        conn.executemany(_INSERT_OCCURRENCE, _occurrence_rows(source_id, [occurrence]))


def remove_source(owner: str, source_id: str) -> int | None:
    """Delete a source and erase its events: how many were erased, or None."""
    with _lock, _connect(owner) as conn:
        if conn.execute("SELECT 1 FROM sources WHERE id = ?", (source_id,)).fetchone() is None:
            return None
        erased = conn.execute("DELETE FROM occurrences WHERE source_id = ?", (source_id,)).rowcount
        conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))
    return int(erased)


def occurrences(owner: str, start_key: str, end_key: str) -> list[dict]:
    """Every cached occurrence that may overlap [start_key, end_key), with its source."""
    with _connect(owner) as conn:
        rows = conn.execute(
            "SELECT o.*, s.name AS source, s.kind AS kind FROM occurrences o "
            "JOIN sources s ON s.id = o.source_id WHERE o.start_key < ? AND o.end_key > ? "
            "ORDER BY o.start_key",
            (end_key, start_key),
        ).fetchall()
    return [dict(row) for row in rows]


# ── MIZAN's own calendar ───────────────────────────────────────────────


def add_local(owner: str, event: dict) -> dict:
    event_id = uuid.uuid4().hex[:12]
    with _lock, _connect(owner) as conn:
        if conn.execute("SELECT COUNT(*) FROM local_events").fetchone()[0] >= MAX_LOCAL_EVENTS:
            raise SourceLimit()
        conn.execute(
            "INSERT INTO local_events (id, uid, start, end, all_day, title, start_key, end_key, "
            "created) VALUES (?,?,?,?,?,?,?,?,?)",
            (event_id, event["uid"], event["start"], event["end"], 1 if event["all_day"] else 0,
             event["title"], event["start_key"], event["end_key"], now_text()),
        )  # fmt: skip
        row = conn.execute("SELECT * FROM local_events WHERE id = ?", (event_id,)).fetchone()
    return dict(row)


def local_events(owner: str, start_key: str = "", end_key: str = "~") -> list[dict]:
    with _connect(owner) as conn:
        rows = conn.execute(
            "SELECT * FROM local_events WHERE start_key < ? AND end_key > ? ORDER BY start_key",
            (end_key, start_key),
        ).fetchall()
    return [dict(row) for row in rows]


def remove_local(owner: str, event_id: str) -> bool:
    with _lock, _connect(owner) as conn:
        return conn.execute("DELETE FROM local_events WHERE id = ?", (event_id,)).rowcount > 0


# ── To-dos ──────────────────────────────────────────────────────────────

_TODO_FIELDS = {
    "title", "notes", "due", "due_kind", "due_sort", "tz", "done", "remind", "reminder_at",
    "watcher_id",
}  # fmt: skip


def _todo(row: sqlite3.Row) -> dict:
    found = dict(row)
    found["done"] = bool(found["done"])
    found["remind"] = bool(found["remind"])
    return found


def todo_count(owner: str) -> int:
    with _connect(owner) as conn:
        return int(conn.execute("SELECT COUNT(*) FROM todos").fetchone()[0])


def add_todo(owner: str, values: dict) -> dict:
    todo_id = uuid.uuid4().hex[:12]
    fields = {key: value for key, value in values.items() if key in _TODO_FIELDS}
    stamp = now_text()
    fields.update(id=todo_id, created=stamp, updated=stamp)
    fields.setdefault("done", 0)
    fields.setdefault("remind", 0)
    columns = ", ".join(fields)
    with _lock, _connect(owner) as conn:
        if conn.execute("SELECT COUNT(*) FROM todos").fetchone()[0] >= MAX_TODOS:
            raise SourceLimit()
        conn.execute(
            f"INSERT INTO todos ({columns}) VALUES ({', '.join('?' for _ in fields)})",  # noqa: S608 - keys from _TODO_FIELDS
            tuple(fields.values()),
        )
        row = conn.execute("SELECT * FROM todos WHERE id = ?", (todo_id,)).fetchone()
    return _todo(row)


def todo(owner: str, todo_id: str) -> dict | None:
    with _connect(owner) as conn:
        row = conn.execute("SELECT * FROM todos WHERE id = ?", (todo_id,)).fetchone()
    return _todo(row) if row else None


def todos(owner: str, *, done: bool | None, limit: int, offset: int) -> tuple[list[dict], int]:
    """A page of to-dos: open ones first, then by due (none last), then oldest first."""
    where, params = ("", ()) if done is None else ("WHERE done = ?", (1 if done else 0,))
    with _connect(owner) as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM todos {where}", params).fetchone()[0]  # noqa: S608 - fixed text
        rows = conn.execute(
            f"SELECT * FROM todos {where} ORDER BY done, due_sort IS NULL, due_sort, created, id "  # noqa: S608 - fixed text
            "LIMIT ? OFFSET ?",
            (*params, limit, offset),
        ).fetchall()
    return [_todo(row) for row in rows], int(total)


def update_todo(owner: str, todo_id: str, values: dict) -> dict | None:
    fields = {key: value for key, value in values.items() if key in _TODO_FIELDS}
    with _lock, _connect(owner) as conn:
        if fields:
            assignments = ", ".join(f"{key} = ?" for key in fields)
            conn.execute(
                f"UPDATE todos SET {assignments}, updated = ? WHERE id = ?",  # noqa: S608 - keys from _TODO_FIELDS
                (*fields.values(), now_text(), todo_id),
            )
        row = conn.execute("SELECT * FROM todos WHERE id = ?", (todo_id,)).fetchone()
    return _todo(row) if row else None


def remove_todo(owner: str, todo_id: str) -> dict | None:
    with _lock, _connect(owner) as conn:
        row = conn.execute("SELECT * FROM todos WHERE id = ?", (todo_id,)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM todos WHERE id = ?", (todo_id,))
    return _todo(row)
