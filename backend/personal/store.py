"""One SQLite file per person: ``$MIZAN_DATA_DIR/private/<sha256(owner)>/personal.sqlite3``.

It holds the person's knowledge files and their passages (``files``, ``chunks``),
their custom instructions (``instructions``) and saved prompts (``prompts``); the
original bytes of each file are kept in ``…/knowledge/<sha256 of the file>`` so it can
be read again. ``secure_delete`` is on: a forgotten passage leaves no words in the
file's free pages.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

lock = threading.Lock()
_ready: set[str] = set()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    id TEXT PRIMARY KEY, scope TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL,
    sha TEXT NOT NULL, size INTEGER NOT NULL, chars INTEGER NOT NULL DEFAULT 0,
    chunks INTEGER NOT NULL DEFAULT 0, truncated INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL, error TEXT, created REAL NOT NULL, updated REAL NOT NULL,
    UNIQUE (scope, sha));
CREATE INDEX IF NOT EXISTS files_scope ON files(scope, created);
CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY, file_id TEXT NOT NULL, seq INTEGER NOT NULL, page INTEGER,
    start INTEGER NOT NULL, text TEXT NOT NULL, terms TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS chunks_file ON chunks(file_id, seq);
CREATE TABLE IF NOT EXISTS instructions (
    id INTEGER PRIMARY KEY CHECK (id = 1), about TEXT NOT NULL, style TEXT NOT NULL,
    enabled INTEGER NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS prompts (
    id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, text TEXT NOT NULL,
    created REAL NOT NULL, updated REAL NOT NULL);
"""


def folder_path(owner: str) -> Path:
    """The person's private folder (not created)."""
    root = Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "private"
    return root / hashlib.sha256(owner.encode()).hexdigest()


def folder(owner: str) -> Path:
    path = folder_path(owner)
    path.mkdir(parents=True, exist_ok=True)
    return path


def database(owner: str) -> Path:
    return folder_path(owner) / "personal.sqlite3"


def exists(owner: str) -> bool:
    return database(owner).exists()


@contextmanager
def connect(owner: str) -> Iterator[sqlite3.Connection]:
    """The person's database: committed when the block ends, rolled back on an
    error, closed either way."""
    path = folder(owner) / "personal.sqlite3"
    fresh = not path.exists()
    conn = sqlite3.connect(path, timeout=10)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA secure_delete = ON")
        if fresh or str(path) not in _ready:
            conn.executescript(_SCHEMA)
            _ready.add(str(path))
        with conn:
            yield conn
    finally:
        conn.close()


def originals(owner: str) -> Path:
    path = folder(owner) / "knowledge"
    path.mkdir(exist_ok=True)
    return path


def erase_all(owner: str) -> dict[str, int]:
    """Everything this store keeps for the person, gone (account deletion, Daftar):
    the database with its passages, instructions and prompts, and every original."""
    counted = {"files": 0, "prompts": 0, "instructions": 0}
    path = database(owner)
    with lock:
        if path.exists():
            try:
                conn = sqlite3.connect(path, timeout=10)
                try:
                    for table, key in (
                        ("files", "files"),
                        ("prompts", "prompts"),
                        ("instructions", "instructions"),
                    ):
                        try:
                            row = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()  # noqa: S608 - fixed names
                            counted[key] = int(row[0])
                        except sqlite3.Error:
                            continue
                finally:
                    conn.close()
            except sqlite3.Error:
                pass
            for suffix in ("", "-wal", "-shm", "-journal"):
                Path(f"{path}{suffix}").unlink(missing_ok=True)
            _ready.discard(str(path))
        shutil.rmtree(folder_path(owner) / "knowledge", ignore_errors=True)
    return counted
