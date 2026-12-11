"""Where share links are kept.

Two places, so the public route can find a link without holding anyone's words:

- ``$MIZAN_DATA_DIR/shares.db`` (``codes``): the SHA-256 of each link's code, the share
  it opens and its owner. The code itself is never kept: it is shown once, when the link
  is made (the pattern of Bab's link codes and the panel invites).
- ``private/<sha256(owner)>/shares.sqlite3`` (``shares``): each share's snapshot, title,
  expiry and view count, with the person's other private stores; ``secure_delete`` is on
  so a revoked snapshot is overwritten, not only unlinked.

A revoked share is deleted from both. An expired one stays in its owner's list (they may
renew it) and opens for no one: the public route answers 404 for a code that is expired,
revoked or never existed alike, so a reader cannot tell which.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import sqlite3
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from security import capability_links
from sharing.snapshot import images_in

CODE_CHARS = 22  # secrets.token_urlsafe(16): 128 random bits
EXPIRY_DAYS = (1, 7, 30)
MAX_SHARES = 200  # links one person keeps; each holds a snapshot of up to ~1 MB
KEEP = object()  # an update that leaves the expiry as it is
PICTURE_WINDOW = 60.0  # seconds
PICTURE_CAP = 500  # pictures one address may fetch through one link in a window
_lock = threading.Lock()


class Full(Exception):
    """This person keeps MAX_SHARES links already."""


def hide_codes(text: str) -> str:
    """A path with its code replaced, for anything written to a log: a share link's,
    and every other capability link's (``security/capability_links.py``)."""
    return str(capability_links.mask(text, capability_links.LOG_MARK)[0])


class CodeFilter(logging.Filter):
    """Access logs keep a capability link's path, never its code: the code is the link."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = hide_codes(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(
                hide_codes(arg) if isinstance(arg, str) else arg for arg in record.args
            )
        return True


def _now() -> datetime:
    return datetime.now(UTC)


def _data_dir() -> Path:
    return Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan"))


def digest(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def well_formed(code: str) -> bool:
    return len(code) == CODE_CHARS and all(ch.isalnum() or ch in "-_" for ch in code)


def expiry(days: int | None) -> str | None:
    """The moment a link made now with ``days`` stops opening (None: never)."""
    return (_now() + timedelta(days=days)).isoformat() if days else None


def _expired(expires: str | None) -> bool:
    if not expires:
        return False
    try:
        return datetime.fromisoformat(expires) <= _now()
    except ValueError:
        return True  # an unreadable expiry opens for no one


@contextmanager
def _index() -> Iterator[sqlite3.Connection]:
    path = _data_dir() / "shares.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    try:
        conn.execute("PRAGMA secure_delete = ON")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS codes (digest TEXT PRIMARY KEY, "
            "share_id TEXT NOT NULL UNIQUE, owner_id TEXT NOT NULL)"
        )
        conn.execute("CREATE INDEX IF NOT EXISTS codes_owner ON codes(owner_id)")
        with conn:
            yield conn
    finally:
        conn.close()


def _private_path(owner: str) -> Path:
    return _data_dir() / "private" / hashlib.sha256(owner.encode()).hexdigest() / "shares.sqlite3"


@contextmanager
def _private(owner: str, *, create: bool = True) -> Iterator[sqlite3.Connection | None]:
    path = _private_path(owner)
    if not create and not path.exists():
        yield None
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA secure_delete = ON")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS shares (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, chat_id TEXT NOT NULL,
                ref TEXT NOT NULL DEFAULT '', title TEXT NOT NULL, created TEXT NOT NULL,
                updated TEXT NOT NULL, expires TEXT, views INTEGER NOT NULL DEFAULT 0,
                snapshot TEXT NOT NULL, pictures TEXT NOT NULL DEFAULT '[]')"""
        )
        with conn:
            yield conn
    finally:
        conn.close()


def _row(row: sqlite3.Row) -> dict:
    """A share as its owner reads it: never the code, never the snapshot's words."""
    snapshot = json.loads(row["snapshot"])
    kind = row["kind"]
    return {
        "id": row["id"],
        "kind": kind,
        "chat_id": row["chat_id"],
        "message_id": row["ref"] if kind == "message" else None,
        "file_id": row["ref"] if kind == "file" else None,
        "title": row["title"],
        "created": row["created"],
        "updated": row["updated"],
        "expires": row["expires"],
        "expired": _expired(row["expires"]),
        "views": int(row["views"]),
        "messages": len(snapshot.get("messages") or []),
    }


def _pictures(snapshot: dict) -> str:
    """The image ids a snapshot shows, kept beside it so a picture request reads a short
    list, never the whole snapshot."""
    return json.dumps(sorted(images_in(snapshot)))


def create(
    owner: str, *, kind: str, chat_id: str, ref: str, snapshot: dict, days: int | None
) -> tuple[dict, str]:
    """Keep a new share; returns it and its code (shown this once)."""
    code = secrets.token_urlsafe(16)
    share_id = uuid.uuid4().hex
    now = _now().isoformat()
    with _lock, _private(owner) as conn, _index() as index:
        assert conn is not None
        if int(conn.execute("SELECT COUNT(*) FROM shares").fetchone()[0]) >= MAX_SHARES:
            raise Full
        conn.execute(
            "INSERT INTO shares (id, kind, chat_id, ref, title, created, updated, expires, "
            "snapshot, pictures) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                share_id,
                kind,
                chat_id,
                ref,
                str(snapshot.get("title") or ""),
                now,
                now,
                expiry(days),
                json.dumps(snapshot, ensure_ascii=False),
                _pictures(snapshot),
            ),
        )
        index.execute("INSERT INTO codes VALUES (?,?,?)", (digest(code), share_id, owner))
        row = conn.execute("SELECT * FROM shares WHERE id = ?", (share_id,)).fetchone()
    return _row(row), code


def listing(owner: str, limit: int, offset: int) -> tuple[list[dict], int]:
    with _private(owner, create=False) as conn:
        if conn is None:
            return [], 0
        total = int(conn.execute("SELECT COUNT(*) FROM shares").fetchone()[0])
        rows = conn.execute(
            "SELECT * FROM shares ORDER BY created DESC, rowid DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    return [_row(row) for row in rows], total


def get(owner: str, share_id: str) -> dict | None:
    """One of this person's shares with its snapshot; another person's is None."""
    with _private(owner, create=False) as conn:
        if conn is None:
            return None
        row = conn.execute("SELECT * FROM shares WHERE id = ?", (share_id,)).fetchone()
    return {**_row(row), "snapshot": json.loads(row["snapshot"])} if row else None


def update(owner: str, share_id: str, *, snapshot: dict | None = None, expires=KEEP) -> dict | None:
    """A new snapshot and/or expiry (the moment, from :func:`expiry`) for the same link."""
    with _lock, _private(owner, create=False) as conn:
        if conn is None:
            return None
        if snapshot is not None:
            conn.execute(
                "UPDATE shares SET snapshot = ?, pictures = ?, title = ?, updated = ? WHERE id = ?",
                (
                    json.dumps(snapshot, ensure_ascii=False),
                    _pictures(snapshot),
                    str(snapshot.get("title") or ""),
                    _now().isoformat(),
                    share_id,
                ),
            )
        if expires is not KEEP:
            conn.execute("UPDATE shares SET expires = ? WHERE id = ?", (expires, share_id))
        row = conn.execute("SELECT * FROM shares WHERE id = ?", (share_id,)).fetchone()
    return _row(row) if row else None


def revoke(owner: str, share_id: str) -> dict | None:
    """Delete a share and its code; returns what it was (for the receipt), or None."""
    with _lock, _private(owner, create=False) as conn, _index() as index:
        if conn is None:
            return None
        row = conn.execute("SELECT * FROM shares WHERE id = ?", (share_id,)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM shares WHERE id = ?", (share_id,))
        index.execute("DELETE FROM codes WHERE share_id = ? AND owner_id = ?", (share_id, owner))
    return _row(row)


def _opens(code: str) -> tuple[str, str] | None:
    """(share id, owner) a well-formed code is kept for, or None."""
    if not well_formed(code):
        return None
    with _index() as index:
        found = index.execute(
            "SELECT share_id, owner_id FROM codes WHERE digest = ?", (digest(code),)
        ).fetchone()
    return (str(found[0]), str(found[1])) if found else None


def opened(code: str, *, count: bool) -> tuple[str, dict] | None:
    """(owner, snapshot) of the live share a code opens, or None; ``count`` adds a view."""
    found = _opens(code)
    if found is None:
        return None
    share_id, owner = found
    with _lock, _private(owner, create=False) as conn:
        if conn is None:
            return None
        row = conn.execute(
            "SELECT expires, updated, snapshot FROM shares WHERE id = ?", (share_id,)
        ).fetchone()
        if row is None or _expired(row["expires"]):
            return None
        if count:
            conn.execute("UPDATE shares SET views = views + 1 WHERE id = ?", (share_id,))
    snapshot = json.loads(row["snapshot"])
    return owner, {**snapshot, "taken": row["updated"], "expires": row["expires"]}


def pictures(code: str) -> tuple[str, frozenset[str]] | None:
    """(owner, image ids) of the live share a code opens, or None: what a picture request
    needs, read without the snapshot."""
    found = _opens(code)
    if found is None:
        return None
    share_id, owner = found
    with _private(owner, create=False) as conn:
        if conn is None:
            return None
        row = conn.execute(
            "SELECT expires, pictures FROM shares WHERE id = ?", (share_id,)
        ).fetchone()
    if row is None or _expired(row["expires"]):
        return None
    return owner, frozenset(json.loads(row["pictures"]))


class PictureBudget:
    """Each link's pictures have a budget of their own per reader address, sized by how
    many the snapshot shows: the page and a reload within a minute, never more than
    PICTURE_CAP. A snapshot's pictures so never compete with the public bucket every
    open route shares, and one link cannot be used to fetch without bound."""

    def __init__(self, keys: int = 10_000) -> None:
        self._keys = keys
        self._used: OrderedDict[str, tuple[float, int]] = OrderedDict()
        self._lock = threading.Lock()

    def take(self, code_digest: str, client: str, shown: int, now: float | None = None) -> int:
        """0 when one more picture may be sent, else the seconds until it may."""
        moment = time.monotonic() if now is None else now
        limit = min(2 * shown + 10, PICTURE_CAP)
        key = f"{code_digest}:{client}"
        with self._lock:
            start, used = self._used.get(key, (moment, 0))
            if moment - start >= PICTURE_WINDOW:
                start, used = moment, 0
            if used >= limit:
                return max(1, int(PICTURE_WINDOW - (moment - start)) + 1)
            self._used[key] = (start, used + 1)
            self._used.move_to_end(key)
            while len(self._used) > self._keys:
                self._used.popitem(last=False)
        return 0


picture_budget = PictureBudget()


def forget_chat(owner: str, chat_id: str) -> int:
    """Mahw: every share of an erased chat, and its code, is deleted."""
    with _lock, _private(owner, create=False) as conn, _index() as index:
        if conn is None:
            return 0
        ids = [
            str(row[0])
            for row in conn.execute("SELECT id FROM shares WHERE chat_id = ?", (chat_id,))
        ]
        for share_id in ids:
            index.execute(
                "DELETE FROM codes WHERE share_id = ? AND owner_id = ?", (share_id, owner)
            )
        conn.execute("DELETE FROM shares WHERE chat_id = ?", (chat_id,))
    return len(ids)


def snapshots(owner: str) -> list[dict]:
    """Every snapshot this person keeps (Mahw reads them for traces of erased words)."""
    with _private(owner, create=False) as conn:
        if conn is None:
            return []
        return [json.loads(row[0]) for row in conn.execute("SELECT snapshot FROM shares")]


def erase_owner(owner: str) -> int:
    """Account deletion: every share this person made, and its code."""
    with _lock, _index() as index:
        removed = index.execute("DELETE FROM codes WHERE owner_id = ?", (owner,)).rowcount
        with _private(owner, create=False) as conn:
            if conn is not None:
                conn.execute("DELETE FROM shares")  # overwritten (secure_delete) first
    path = _private_path(owner)
    if path.exists():
        path.unlink()
    return max(0, int(removed))
