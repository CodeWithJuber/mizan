"""A person's documents: one SQLite file per person (D-0047).

``$MIZAN_DATA_DIR/private/<sha256(owner)>/writing.sqlite3`` holds ``docs`` (title, the
Markdown, when it was made and last changed, and the chat answer it came from, if any)
and ``versions`` (earlier texts of a document, the last ``KEEP_VERSIONS`` of each).
Markdown is the only form a document is kept in (D-0048).

A save names the ``updated`` it read (``expected``): when the document changed since,
the save is refused (``Stale``) instead of silently overwriting the other change.
Nothing here logs a document's text (D-0051).
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar

FILE = "writing.sqlite3"
MAX_TITLE = 200
MAX_BYTES = 1_000_000  # of one document's Markdown, as UTF-8
MAX_DOCS = 500  # per person
KEEP_VERSIONS = 50  # per document
VERSION_EVERY = 300.0  # seconds: autosaves within five minutes keep one earlier text
PREVIEW = 160

_SCHEMA = """
CREATE TABLE IF NOT EXISTS docs (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    markdown TEXT NOT NULL,
    created TEXT NOT NULL,
    updated TEXT NOT NULL,
    source TEXT
);
CREATE INDEX IF NOT EXISTS docs_updated ON docs(updated);
CREATE TABLE IF NOT EXISTS versions (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    doc_id TEXT NOT NULL,
    markdown TEXT NOT NULL,
    created TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS versions_doc ON versions(doc_id, seq);
"""

_lock = threading.Lock()
T = TypeVar("T")


class Unavailable(RuntimeError):
    """The person's store cannot be opened or written (data directory or file)."""


class TooLarge(ValueError):
    """A document's Markdown is over ``MAX_BYTES``."""


class Full(RuntimeError):
    """The person already keeps ``MAX_DOCS`` documents."""


class Stale(RuntimeError):
    """The document changed after the text the save was made from was read."""

    def __init__(self, current: dict):
        super().__init__("edited elsewhere")
        self.current = current


def path_of(owner: str) -> Path:
    from memory.mahw import private_dir

    return Path(private_dir(owner)) / FILE


def _connect(owner: str, *, create: bool) -> sqlite3.Connection | None:
    """The person's store; None when there is none and ``create`` is false."""
    try:
        path = path_of(owner)
        if not path.exists():
            if not create:
                return None
            path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=10)
    except (OSError, sqlite3.Error) as exc:
        raise Unavailable(type(exc).__name__) from None
    try:
        conn.row_factory = sqlite3.Row
        conn.executescript(_SCHEMA)
    except sqlite3.Error as exc:
        conn.close()
        raise Unavailable(type(exc).__name__) from None
    return conn


def _now(after: str = "") -> str:
    """Now as UTC ISO time, always later than ``after`` (two saves in one
    microsecond must still differ, or If-Match could not tell them apart)."""
    moment = datetime.now(UTC)
    if after:
        try:
            previous = datetime.fromisoformat(after)
        except ValueError:
            previous = moment
        if moment <= previous:
            moment = previous + timedelta(microseconds=1)
    return moment.isoformat(timespec="microseconds")


def _title(title: Any) -> str:
    return " ".join(str(title or "").split())[:MAX_TITLE] or "Untitled"


def _sized(markdown: Any) -> str:
    text = str(markdown or "")
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise TooLarge(f"A document may hold {MAX_BYTES:,} bytes of text")
    return text


def _public(row: sqlite3.Row) -> dict:
    found = dict(row)
    found["source"] = json.loads(found["source"]) if found.get("source") else None
    return found


def _run(owner: str, work: Callable[[sqlite3.Connection], T], empty: T) -> T:
    """``work(conn)`` in one transaction on the person's store; ``empty`` when the
    person keeps none (nothing is created to read or change it)."""
    conn = _connect(owner, create=False)
    return empty if conn is None else _within(conn, work)


def _within(conn: sqlite3.Connection, work: Callable[[sqlite3.Connection], T]) -> T:
    try:
        with conn:
            return work(conn)
    except sqlite3.Error as exc:
        raise Unavailable(type(exc).__name__) from None
    finally:
        conn.close()


def create(owner: str, *, title: str, markdown: str = "", source: dict | None = None) -> dict:
    text = _sized(markdown)

    def work(conn: sqlite3.Connection) -> dict:
        (count,) = conn.execute("SELECT COUNT(*) FROM docs").fetchone()
        if count >= MAX_DOCS:
            raise Full(f"You keep {count} documents; delete one to make another")
        now = _now()
        doc_id = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO docs (id, title, markdown, created, updated, source) VALUES (?,?,?,?,?,?)",
            (doc_id, _title(title), text, now, now, json.dumps(source) if source else None),
        )
        return _public(conn.execute("SELECT * FROM docs WHERE id = ?", (doc_id,)).fetchone())

    with _lock:
        conn = _connect(owner, create=True)
        if conn is None:  # created when missing: never None here
            raise Unavailable("no store")
        return _within(conn, work)


def get(owner: str, doc_id: str) -> dict | None:
    def work(conn: sqlite3.Connection) -> dict | None:
        row = conn.execute("SELECT * FROM docs WHERE id = ?", (doc_id,)).fetchone()
        return _public(row) if row else None

    return _run(owner, work, None)


def listing(owner: str, *, limit: int = 50, offset: int = 0, sources: bool = False) -> dict:
    """The person's documents, last changed first: id, title and when only, and with
    ``sources`` the chat answer each was saved from (Files links back to it)."""
    limit, offset = max(1, min(200, limit)), max(0, offset)
    columns = "id, title, updated, source" if sources else "id, title, updated"

    def work(conn: sqlite3.Connection) -> dict:
        rows = conn.execute(
            f"SELECT {columns} FROM docs ORDER BY updated DESC LIMIT ? OFFSET ?",  # noqa: S608 - fixed columns
            (limit, offset),
        ).fetchall()
        (total,) = conn.execute("SELECT COUNT(*) FROM docs").fetchone()
        found = [_public(row) if sources else dict(row) for row in rows]
        return {"documents": found, "total": total}

    found = _run(owner, work, {"documents": [], "total": 0})
    return {**found, "limit": limit, "offset": offset}


def _keep_version(conn: sqlite3.Connection, doc_id: str, markdown: str, *, always: bool) -> None:
    """Keep ``markdown`` as an earlier text of the document: always before a restore,
    otherwise at most once per ``VERSION_EVERY`` of saving."""
    if not markdown:
        return
    last = conn.execute(
        "SELECT markdown, created FROM versions WHERE doc_id = ? ORDER BY seq DESC LIMIT 1",
        (doc_id,),
    ).fetchone()
    if last is not None and last["markdown"] == markdown:
        return
    if not always and last is not None:
        age = datetime.now(UTC) - datetime.fromisoformat(last["created"])
        if age.total_seconds() < VERSION_EVERY:
            return
    conn.execute(
        "INSERT INTO versions (id, doc_id, markdown, created) VALUES (?,?,?,?)",
        (uuid.uuid4().hex, doc_id, markdown, _now()),
    )
    conn.execute(
        "DELETE FROM versions WHERE doc_id = ? AND seq NOT IN "
        "(SELECT seq FROM versions WHERE doc_id = ? ORDER BY seq DESC LIMIT ?)",
        (doc_id, doc_id, KEEP_VERSIONS),
    )


def update(
    owner: str,
    doc_id: str,
    *,
    expected: str,
    title: str | None = None,
    markdown: str | None = None,
) -> dict | None:
    """Save a new title or text. None when there is no such document of the person's;
    ``Stale`` when it changed after ``expected`` (its ``updated``) was read."""
    text = _sized(markdown) if markdown is not None else None

    def work(conn: sqlite3.Connection) -> dict | None:
        row = conn.execute("SELECT * FROM docs WHERE id = ?", (doc_id,)).fetchone()
        if row is None:
            return None
        if row["updated"] != expected:
            raise Stale(_public(row))
        now = _now(row["updated"])
        new_title = _title(title) if title is not None else row["title"]
        new_text = text if text is not None else row["markdown"]
        if new_text != row["markdown"]:
            _keep_version(conn, doc_id, row["markdown"], always=False)
        conn.execute(
            "UPDATE docs SET title = ?, markdown = ?, updated = ? WHERE id = ? AND updated = ?",
            (new_title, new_text, now, doc_id, expected),
        )
        return _public(conn.execute("SELECT * FROM docs WHERE id = ?", (doc_id,)).fetchone())

    with _lock:
        return _run(owner, work, None)


def delete(owner: str, doc_id: str) -> bool:
    def work(conn: sqlite3.Connection) -> bool:
        removed = conn.execute("DELETE FROM docs WHERE id = ?", (doc_id,)).rowcount
        conn.execute("DELETE FROM versions WHERE doc_id = ?", (doc_id,))
        return bool(removed)

    with _lock:
        return _run(owner, work, False)


def versions(owner: str, doc_id: str) -> list[dict] | None:
    """A document's earlier texts, newest first (id, when, length, a preview)."""

    def work(conn: sqlite3.Connection) -> list[dict] | None:
        if conn.execute("SELECT 1 FROM docs WHERE id = ?", (doc_id,)).fetchone() is None:
            return None
        rows = conn.execute(
            "SELECT id, created, markdown FROM versions WHERE doc_id = ? ORDER BY seq DESC",
            (doc_id,),
        ).fetchall()
        return [
            {
                "id": row["id"],
                "created": row["created"],
                "chars": len(row["markdown"]),
                "preview": " ".join(row["markdown"].split())[:PREVIEW],
            }
            for row in rows
        ]

    return _run(owner, work, None)


def restore(owner: str, doc_id: str, version_id: str) -> dict | None:
    """Make an earlier text the document's text again; the text it replaces is
    kept as a version first. None when the document or version is not found."""

    def work(conn: sqlite3.Connection) -> dict | None:
        row = conn.execute("SELECT * FROM docs WHERE id = ?", (doc_id,)).fetchone()
        version = conn.execute(
            "SELECT markdown FROM versions WHERE id = ? AND doc_id = ?", (version_id, doc_id)
        ).fetchone()
        if row is None or version is None:
            return None
        _keep_version(conn, doc_id, row["markdown"], always=True)
        conn.execute(
            "UPDATE docs SET markdown = ?, updated = ? WHERE id = ?",
            (version["markdown"], _now(row["updated"]), doc_id),
        )
        return _public(conn.execute("SELECT * FROM docs WHERE id = ?", (doc_id,)).fetchone())

    with _lock:
        return _run(owner, work, None)
