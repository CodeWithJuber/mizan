"""A person's documents: one SQLite file and one folder of originals per person.

``$MIZAN_DATA_DIR/private/<sha256(owner)>/documents.sqlite3`` holds each document's
row (name, kind, status, the text read from it, the extracted fields and the checks)
and ``…/documents/<sha256 of the file>`` the original bytes. A file is kept once per
person: uploading the same bytes again returns the first document.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

STATUSES = ("received", "extracting", "validated", "needs_review", "failed")
TEXT_CHARS = 200_000  # of the text read from one document
MAX_BYTES = 20 * 1024 * 1024

_lock = threading.Lock()
_ready: set[str] = set()


def _folder(owner: str) -> Path:
    root = Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "private"
    folder = root / hashlib.sha256(owner.encode()).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _connect(owner: str) -> sqlite3.Connection:
    path = _folder(owner) / "documents.sqlite3"
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    if str(path) not in _ready:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY, sha TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
                media_type TEXT NOT NULL, kind TEXT NOT NULL, size INTEGER NOT NULL,
                schema TEXT NOT NULL, status TEXT NOT NULL, error TEXT,
                text TEXT, text_source TEXT, fields TEXT, checks TEXT,
                reviewed_by TEXT, created REAL NOT NULL, updated REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS documents_created ON documents(created);
            """
        )
        _ready.add(str(path))
    return conn


def _original(owner: str, sha: str) -> Path:
    folder = _folder(owner) / "documents"
    folder.mkdir(exist_ok=True)
    return folder / sha


def _public(row: sqlite3.Row, *, text: bool = False) -> dict:
    found = dict(row)
    found["fields"] = json.loads(found["fields"]) if found.get("fields") else None
    found["checks"] = json.loads(found["checks"]) if found.get("checks") else []
    if not text:
        found.pop("text", None)
    return found


def add(
    owner: str, name: str, media_type: str, kind: str, data: bytes, schema: str
) -> tuple[dict, bool]:
    """Keep a file: (its document, created). The same bytes again return the first."""
    sha = hashlib.sha256(data).hexdigest()
    with _lock, _connect(owner) as conn:
        found = conn.execute("SELECT * FROM documents WHERE sha = ?", (sha,)).fetchone()
        if found is not None:
            return _public(found), False
        path = _original(owner, sha)
        if not path.exists():
            temporary = path.with_suffix(".part")
            temporary.write_bytes(data)
            temporary.replace(path)
        now = time.time()
        doc_id = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO documents (id, sha, name, media_type, kind, size, schema, status, "
            "created, updated) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (doc_id, sha, name[:200], media_type, kind, len(data), schema, "received", now, now),
        )
        row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    return _public(row), True


def get(owner: str, doc_id: str, *, text: bool = False) -> dict | None:
    with _connect(owner) as conn:
        row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    return _public(row, text=text) if row else None


def listing(owner: str, limit: int = 50, offset: int = 0) -> list[dict]:
    with _connect(owner) as conn:
        rows = conn.execute(
            "SELECT * FROM documents ORDER BY created DESC LIMIT ? OFFSET ?",
            (max(1, min(200, limit)), max(0, offset)),
        ).fetchall()
    return [_public(row) for row in rows]


def original(owner: str, doc_id: str) -> tuple[dict, bytes] | None:
    found = get(owner, doc_id)
    if found is None:
        return None
    path = _original(owner, found["sha"])
    return (found, path.read_bytes()) if path.exists() else None


def update(owner: str, doc_id: str, **changes: Any) -> dict | None:
    """Change a document's state; ``fields`` and ``checks`` are stored as JSON."""
    allowed = {"status", "error", "text", "text_source", "fields", "checks", "reviewed_by"}
    values = {key: value for key, value in changes.items() if key in allowed}
    if "status" in values and values["status"] not in STATUSES:
        raise ValueError(f"unknown status {values['status']}")
    for key in ("fields", "checks"):
        if key in values and values[key] is not None:
            values[key] = json.dumps(values[key], ensure_ascii=False)
    if "text" in values and values["text"] is not None:
        values["text"] = str(values["text"])[:TEXT_CHARS]
    if not values:
        return get(owner, doc_id)
    assignments = ", ".join(f"{key} = ?" for key in values)
    with _lock, _connect(owner) as conn:
        conn.execute(
            f"UPDATE documents SET {assignments}, updated = ? WHERE id = ?",  # noqa: S608 - keys from the allowed set
            (*values.values(), time.time(), doc_id),
        )
    return get(owner, doc_id)


def remove(owner: str, doc_id: str) -> bool:
    """Forget a document and its original (another document never shares the file:
    a file is kept once per person)."""
    with _lock, _connect(owner) as conn:
        found = conn.execute("SELECT sha FROM documents WHERE id = ?", (doc_id,)).fetchone()
        if found is None:
            return False
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    _original(owner, found["sha"]).unlink(missing_ok=True)
    return True
