"""A person's Inbox store: ``$MIZAN_DATA_DIR/private/<sha256(owner)>/inbox.sqlite3``.

What it holds, per account: the server names and ports, the user name, the password
sealed with the connectors key (never returned or logged), and INBOX's UIDVALIDITY and
last UID. Per message: its envelope (sender, recipients, subject cut to 300, date,
Message-ID, References), a 500-character snippet of the writer's own words, its size,
the triage reading, an optional summary and whether the person opened it. Never a
body. Drafts, relabels (hashed feature vectors, no words) and the reminders made from
a message are kept with their account, and go with it: deleting an account deletes
every row it had (``secure_delete`` overwrites what is freed).

Every row is read and written through its owner's own file, so no query can reach
another person's mail. An unwritable data directory is ``store_unavailable``.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from .errors import InboxError

MAX_ACCOUNTS = 3
FOLDER = "INBOX"
FILE = "inbox.sqlite3"

_lock = threading.Lock()
_ready: set[str] = set()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY, address TEXT NOT NULL UNIQUE, username TEXT NOT NULL,
    imap_host TEXT NOT NULL, imap_port INTEGER NOT NULL,
    smtp_host TEXT NOT NULL, smtp_port INTEGER NOT NULL,
    secret TEXT NOT NULL, created REAL NOT NULL,
    last_poll REAL, next_poll REAL, failures INTEGER NOT NULL DEFAULT 0, last_error TEXT);
CREATE TABLE IF NOT EXISTS folders (
    account_id TEXT NOT NULL, folder TEXT NOT NULL, uidvalidity TEXT NOT NULL,
    last_uid INTEGER NOT NULL, PRIMARY KEY (account_id, folder));
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY, account_id TEXT NOT NULL, uidvalidity TEXT NOT NULL,
    uid INTEGER NOT NULL, message_id TEXT NOT NULL, sender TEXT NOT NULL,
    sender_address TEXT NOT NULL, reply_to TEXT NOT NULL, recipients TEXT NOT NULL,
    subject TEXT NOT NULL, date TEXT NOT NULL, snippet TEXT NOT NULL, refs TEXT NOT NULL,
    size INTEGER NOT NULL, automatic INTEGER NOT NULL, listed INTEGER NOT NULL,
    skipped TEXT, triage TEXT NOT NULL, triage_p REAL NOT NULL, labelled_by TEXT NOT NULL,
    summary TEXT, seen INTEGER NOT NULL DEFAULT 0, fetched REAL NOT NULL,
    UNIQUE (account_id, uidvalidity, uid));
CREATE INDEX IF NOT EXISTS messages_order ON messages(date, fetched);
CREATE TABLE IF NOT EXISTS drafts (
    id TEXT PRIMARY KEY, account_id TEXT NOT NULL, message TEXT NOT NULL,
    recipient TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL,
    in_reply_to TEXT NOT NULL, refs TEXT NOT NULL, status TEXT NOT NULL,
    created REAL NOT NULL, updated REAL NOT NULL, sent REAL, error TEXT);
CREATE TABLE IF NOT EXISTS labels (
    message TEXT PRIMARY KEY, account_id TEXT NOT NULL, label TEXT NOT NULL,
    vector TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS reminders (
    watcher_id TEXT PRIMARY KEY, account_id TEXT NOT NULL, message TEXT NOT NULL,
    created REAL NOT NULL);
"""


def root() -> Path:
    return Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "private"


def path_of(owner: str) -> Path:
    return root() / hashlib.sha256(owner.encode()).hexdigest() / FILE


@contextlib.contextmanager
def connect(owner: str) -> Iterator[sqlite3.Connection]:
    """The owner's own file, created on first use; one transaction, then closed."""
    if not owner:
        raise InboxError("not_found")
    path = path_of(owner)
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        existed = path.exists()
        conn = sqlite3.connect(path, timeout=10)
    except (OSError, sqlite3.Error):
        raise InboxError("store_unavailable") from None
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA secure_delete = ON")
        if str(path) not in _ready or not existed:
            conn.executescript(_SCHEMA)
            # Whose file this is, so the poll loop can find its owner (checked against
            # the folder's hash before it is believed: ``owner_of``).
            conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('owner', ?)", (owner,))
            conn.commit()
            _ready.add(str(path))
        with conn:
            yield conn
    except sqlite3.Error:
        raise InboxError("store_unavailable") from None
    finally:
        conn.close()


def _new_id() -> str:
    return uuid.uuid4().hex


def valid_id(value: str) -> bool:
    return len(value) == 32 and all(ch in "0123456789abcdef" for ch in value)


class AccountGone(InboxError):
    """The account was removed while a job for it was running (a refresh, a summary, a
    draft): what the job would have written is not kept. A typed 404 if not caught."""

    def __init__(self) -> None:
        super().__init__("not_found")


def _claim(conn: sqlite3.Connection, account_id: str) -> None:
    """Hold the account for the rest of this transaction, or refuse: every write keyed
    by an account starts here. The no-op UPDATE takes SQLite's write lock, so a removal
    either finished before it (nothing matches: ``AccountGone``) or waits until this
    transaction commits, and then removes what it wrote. It must be the transaction's
    first statement: a read before it could deadlock against a writer."""
    held = conn.execute("UPDATE accounts SET id = id WHERE id = ?", (account_id,)).rowcount
    if not held:
        raise AccountGone


# ── settings ────────────────────────────────────────────────────────────────


def settings(owner: str) -> dict:
    with connect(owner) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = 'poll'").fetchone()
    return {"poll": bool(row and row["value"] == "on")}


def set_poll(owner: str, on: bool) -> dict:
    with connect(owner) as conn:
        conn.execute(
            "INSERT INTO meta (key, value) VALUES ('poll', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            ("on" if on else "off",),
        )
        if on:  # due at once
            conn.execute("UPDATE accounts SET next_poll = NULL")
    return settings(owner)


# ── accounts ────────────────────────────────────────────────────────────────

_ACCOUNT_FIELDS = (
    "id, address, username, imap_host, imap_port, smtp_host, smtp_port, created, "
    "last_poll, failures, last_error"
)


def _account(row: sqlite3.Row) -> dict:
    return {key: row[key] for key in row.keys() if key not in {"secret", "next_poll"}}


def accounts(owner: str) -> list[dict]:
    with connect(owner) as conn:
        rows = conn.execute(f"SELECT {_ACCOUNT_FIELDS} FROM accounts ORDER BY created").fetchall()  # noqa: S608 - fixed names, values bound
    return [_account(row) for row in rows]


def account(owner: str, account_id: str) -> dict:
    """The account without its secret, or ``not_found``."""
    if not valid_id(account_id):
        raise InboxError("not_found")
    with connect(owner) as conn:
        row = conn.execute(
            f"SELECT {_ACCOUNT_FIELDS} FROM accounts WHERE id = ?",  # noqa: S608 - fixed names
            (account_id,),
        ).fetchone()
    if row is None:
        raise InboxError("not_found")
    return _account(row)


def sealed_secret(owner: str, account_id: str) -> str:
    with connect(owner) as conn:
        row = conn.execute("SELECT secret FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if row is None:
        raise AccountGone
    return str(row["secret"])


def room_for(owner: str, address: str) -> None:
    """Refuse a fourth account, or an address already added."""
    with connect(owner) as conn:
        count = conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
        taken = conn.execute("SELECT 1 FROM accounts WHERE address = ?", (address,)).fetchone()
    if taken:
        raise InboxError("account_exists")
    if count >= MAX_ACCOUNTS:
        raise InboxError("too_many_accounts")


def add_account(owner: str, fields: dict, secret: str) -> dict:
    account_id = _new_id()
    with _lock, connect(owner) as conn:
        count = conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
        if count >= MAX_ACCOUNTS:
            raise InboxError("too_many_accounts")
        try:
            conn.execute(
                "INSERT INTO accounts (id, address, username, imap_host, imap_port, smtp_host, "
                "smtp_port, secret, created) VALUES (?,?,?,?,?,?,?,?,?)",
                (account_id, fields["address"], fields["username"], fields["imap_host"],
                 fields["imap_port"], fields["smtp_host"], fields["smtp_port"], secret,
                 time.time()),
            )  # fmt: skip
        except sqlite3.IntegrityError:
            raise InboxError("account_exists") from None
    return account(owner, account_id)


def remove_account(
    owner: str, account_id: str, release: Callable[[list[str]], None]
) -> dict[str, int]:
    """Delete an account and everything it had; how many rows of each kind went.

    ``release`` removes the watchers of the account's reminders first, while this
    transaction holds the account: if it raises, the transaction is rolled back and
    the account stays whole, so nothing is ever half-erased (a retry finds the same
    reminders). A reminder being made meanwhile holds the account too (``add_reminder``),
    so it is either seen here or made after the account is gone, never in between."""
    if not valid_id(account_id):
        raise InboxError("not_found")
    with _lock, connect(owner) as conn:
        try:
            _claim(conn, account_id)
        except AccountGone:
            raise InboxError("not_found") from None
        watchers = [
            row["watcher_id"]
            for row in conn.execute(
                "SELECT watcher_id FROM reminders WHERE account_id = ?", (account_id,)
            )
        ]
        release(watchers)
        removed: dict[str, int] = {}
        for table, key in (
            ("messages", "messages"),
            ("drafts", "drafts"),
            ("labels", "labels"),
            ("reminders", "reminders"),
            ("folders", "folders"),
        ):
            removed[key] = conn.execute(
                f"DELETE FROM {table} WHERE account_id = ?",  # noqa: S608 - fixed names
                (account_id,),
            ).rowcount
        conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
        removed.pop("folders")
    with contextlib.suppress(InboxError), connect(owner) as conn:
        conn.execute("VACUUM")  # nothing of it left in free pages either
    return removed


def folder_state(owner: str, account_id: str) -> tuple[str, int]:
    with connect(owner) as conn:
        row = conn.execute(
            "SELECT uidvalidity, last_uid FROM folders WHERE account_id = ? AND folder = ?",
            (account_id, FOLDER),
        ).fetchone()
    return (str(row["uidvalidity"]), int(row["last_uid"])) if row else ("", 0)


def polled(owner: str, account_id: str, *, error: str | None, next_poll: float) -> dict:
    """Note how a poll went; the account as it now is."""
    with connect(owner) as conn:
        _claim(conn, account_id)
        if error is None:
            conn.execute(
                "UPDATE accounts SET last_poll = ?, next_poll = ?, failures = 0, last_error = NULL "
                "WHERE id = ?",
                (time.time(), next_poll, account_id),
            )
        else:
            conn.execute(
                "UPDATE accounts SET next_poll = ?, failures = failures + 1, last_error = ? "
                "WHERE id = ?",
                (next_poll, error, account_id),
            )
        row = conn.execute(
            f"SELECT {_ACCOUNT_FIELDS} FROM accounts WHERE id = ?",  # noqa: S608 - fixed names
            (account_id,),
        ).fetchone()
    return _account(row)


def due_accounts(owner: str, now: float) -> list[dict]:
    """The owner's accounts due a poll, when the owner turned polling on."""
    if not settings(owner)["poll"]:
        return []
    with connect(owner) as conn:
        rows = conn.execute(
            f"SELECT {_ACCOUNT_FIELDS} FROM accounts WHERE next_poll IS NULL OR next_poll <= ?",  # noqa: S608 - fixed names, values bound
            (now,),
        ).fetchall()
    return [_account(row) for row in rows]


def owners_with_files() -> list[Path]:
    """Every person's Inbox file (the poll loop reads only these)."""
    try:
        return sorted(root().glob(f"*/{FILE}"))
    except OSError:
        return []


def owner_of(path: Path) -> str:
    """The owner a file names, only when its folder is that owner's hash ("" otherwise)."""
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    except sqlite3.Error:
        return ""
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = 'owner'").fetchone()
    except sqlite3.Error:
        return ""
    finally:
        conn.close()
    owner = str(row[0]) if row else ""
    if not owner or hashlib.sha256(owner.encode()).hexdigest() != path.parent.name:
        return ""
    return owner


# ── messages ────────────────────────────────────────────────────────────────


def _message(row: sqlite3.Row) -> dict:
    found = dict(row)
    found["to"] = found.pop("recipients")
    found["references"] = found.pop("refs")
    found["account"] = found.pop("account_id")
    found["automatic"] = bool(found["automatic"])
    found["listed"] = bool(found["listed"])
    found["seen"] = bool(found["seen"])
    found["unsure"] = float(found["triage_p"]) < 0.5
    return found


def store_fetched(
    owner: str, account_id: str, uidvalidity: str, last_uid: int, kept: list[dict]
) -> int:
    """Keep what a poll read (each message once) and where it stopped. New rows only."""
    added = 0
    with _lock, connect(owner) as conn:
        _claim(conn, account_id)
        now = time.time()
        # A new UIDVALIDITY means the old UIDs name nothing now: those rows go.
        conn.execute(
            "DELETE FROM messages WHERE account_id = ? AND uidvalidity != ?",
            (account_id, uidvalidity),
        )
        for item in kept:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO messages (id, account_id, uidvalidity, uid, message_id, "
                "sender, sender_address, reply_to, recipients, subject, date, snippet, refs, size, "
                "automatic, listed, skipped, triage, triage_p, labelled_by, fetched) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (_new_id(), account_id, uidvalidity, int(item["uid"]), item["message_id"],
                 item["sender"], item["sender_address"], item["reply_to"], item["to"],
                 item["subject"], item["date"], item["snippet"], item["references"],
                 int(item["size"]), int(bool(item["automatic"])), int(bool(item["listed"])),
                 item["skipped"], item["triage"], float(item["triage_p"]), "mizan", now),
            )  # fmt: skip
            added += cursor.rowcount
        conn.execute(
            "INSERT INTO folders (account_id, folder, uidvalidity, last_uid) VALUES (?,?,?,?) "
            "ON CONFLICT(account_id, folder) DO UPDATE SET uidvalidity = excluded.uidvalidity, "
            "last_uid = excluded.last_uid",
            (account_id, FOLDER, uidvalidity, last_uid),
        )
    return added


def messages(
    owner: str, *, account_id: str = "", triage: str = "", limit: int = 50, offset: int = 0
) -> tuple[list[dict], int]:
    where, params = [], []
    if account_id:
        where.append("account_id = ?")
        params.append(account_id)
    if triage:
        where.append("triage = ?")
        params.append(triage)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    with connect(owner) as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM messages{clause}", params).fetchone()[0]  # noqa: S608 - fixed names, values bound
        rows = conn.execute(
            f"SELECT * FROM messages{clause} ORDER BY date DESC, fetched DESC, uid DESC "  # noqa: S608 - fixed names, values bound
            "LIMIT ? OFFSET ?",
            (*params, max(1, min(200, limit)), max(0, offset)),
        ).fetchall()
    return [_message(row) for row in rows], int(total)


def message(owner: str, message_id: str) -> dict:
    if not valid_id(message_id):
        raise InboxError("not_found")
    with connect(owner) as conn:
        row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
    if row is None:
        raise InboxError("not_found")
    return _message(row)


def update_message(owner: str, message_id: str, **changes: Any) -> dict:
    allowed = {"seen", "summary", "triage", "triage_p", "labelled_by"}
    fields = {key: value for key, value in changes.items() if key in allowed}
    if fields:
        assignments = ", ".join(f"{key} = ?" for key in fields)
        with connect(owner) as conn:
            changed = conn.execute(
                f"UPDATE messages SET {assignments} WHERE id = ?",  # noqa: S608 - fixed names
                (*fields.values(), message_id),
            ).rowcount
        if not changed:  # a message row goes only with its account (or a new UIDVALIDITY)
            raise AccountGone
    return message(owner, message_id)


# ── relabels ────────────────────────────────────────────────────────────────


def relabel(owner: str, found: dict, label: str, vector: dict[int, float] | None) -> dict:
    """The person's own label; its hashed features kept when they let MIZAN learn."""
    with _lock, connect(owner) as conn:
        _claim(conn, found["account"])
        conn.execute(
            "UPDATE messages SET triage = ?, triage_p = 1.0, labelled_by = 'you' WHERE id = ?",
            (label, found["id"]),
        )
        conn.execute("DELETE FROM labels WHERE message = ?", (found["id"],))
        if vector is not None:
            conn.execute(
                "INSERT INTO labels (message, account_id, label, vector, created) VALUES (?,?,?,?,?)",
                (found["id"], found["account"], label, json.dumps(vector), time.time()),
            )
    return message(owner, found["id"])


def relabels(owner: str) -> list[tuple[str, dict[int, float]]]:
    with connect(owner) as conn:
        rows = conn.execute("SELECT label, vector FROM labels ORDER BY created").fetchall()
    learned = []
    for row in rows:
        try:
            vector = {int(key): float(value) for key, value in json.loads(row["vector"]).items()}
        except (ValueError, TypeError, AttributeError, RecursionError):
            continue
        learned.append((str(row["label"]), vector))
    return learned


# ── drafts ──────────────────────────────────────────────────────────────────


def _draft(row: sqlite3.Row) -> dict:
    found = dict(row)
    found["to"] = found.pop("recipient")
    found["references"] = found.pop("refs")
    found["account"] = found.pop("account_id")
    return found


def add_draft(owner: str, found: dict, recipient: str, subject: str, body: str, refs: str) -> dict:
    draft_id = _new_id()
    now = time.time()
    with connect(owner) as conn:
        _claim(conn, found["account"])
        conn.execute(
            "INSERT INTO drafts (id, account_id, message, recipient, subject, body, in_reply_to, "
            "refs, status, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (draft_id, found["account"], found["id"], recipient, subject, body,
             found["message_id"], refs, "draft", now, now),
        )  # fmt: skip
    return draft(owner, draft_id)


def draft(owner: str, draft_id: str) -> dict:
    if not valid_id(draft_id):
        raise InboxError("not_found")
    with connect(owner) as conn:
        row = conn.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
    if row is None:
        raise InboxError("not_found")
    return _draft(row)


def drafts(owner: str, *, limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
    with connect(owner) as conn:
        total = conn.execute("SELECT COUNT(*) FROM drafts").fetchone()[0]
        rows = conn.execute(
            "SELECT * FROM drafts ORDER BY updated DESC LIMIT ? OFFSET ?",
            (max(1, min(200, limit)), max(0, offset)),
        ).fetchall()
    return [_draft(row) for row in rows], int(total)


def edit_draft(owner: str, draft_id: str, *, subject: str | None, body: str | None) -> dict:
    current = draft(owner, draft_id)
    if current["status"] not in {"draft", "failed"}:
        codes = {"sent": "already_sent", "uncertain": "maybe_sent"}
        raise InboxError(codes.get(current["status"], "send_in_progress"))
    with connect(owner) as conn:
        changed = conn.execute(
            "UPDATE drafts SET subject = COALESCE(?, subject), body = COALESCE(?, body), "
            "updated = ? WHERE id = ? AND status IN ('draft', 'failed')",
            (subject, body, time.time(), draft_id),
        ).rowcount
    if not changed:
        raise InboxError("send_in_progress")
    return draft(owner, draft_id)


def delete_draft(owner: str, draft_id: str) -> None:
    draft(owner, draft_id)
    with connect(owner) as conn:
        conn.execute("DELETE FROM drafts WHERE id = ?", (draft_id,))


def settle_stale(owner: str, draft_id: str, seconds: float) -> None:
    """A send that never finished (the process stopped mid-way) may have gone out:
    after ``seconds`` it reads as uncertain, so it is never sent twice unasked."""
    with _lock, connect(owner) as conn:
        conn.execute(
            "UPDATE drafts SET status = 'uncertain', error = 'send_uncertain' "
            "WHERE id = ? AND status = 'sending' AND updated < ?",
            (draft_id, time.time() - seconds),
        )


def claim_draft(owner: str, draft_id: str, *, again: bool) -> dict:
    """Mark a draft as being sent, once: only from draft or failed (or, when the person
    checked their Sent folder and says so, from uncertain). Atomic."""
    states = ("draft", "failed", "uncertain") if again else ("draft", "failed")
    marks = ",".join("?" for _ in states)
    with _lock, connect(owner) as conn:
        claimed = conn.execute(
            f"UPDATE drafts SET status = 'sending', updated = ? WHERE id = ? AND status IN ({marks})",  # noqa: S608 - fixed names, values bound
            (time.time(), draft_id, *states),
        ).rowcount
    current = draft(owner, draft_id)
    if claimed:
        return current
    status = current["status"]
    if status == "sent":
        raise InboxError("already_sent")
    if status == "uncertain":
        raise InboxError("maybe_sent")
    raise InboxError("send_in_progress")


def finish_draft(owner: str, draft_id: str, status: str, error: str | None = None) -> dict:
    with connect(owner) as conn:
        conn.execute(
            "UPDATE drafts SET status = ?, error = ?, updated = ?, sent = ? WHERE id = ?",
            (status, error, time.time(), time.time() if status == "sent" else None, draft_id),
        )
    return draft(owner, draft_id)


# ── reminders ───────────────────────────────────────────────────────────────


def add_reminder(owner: str, found: dict, make: Callable[[], dict]) -> dict:
    """Make a reminder's watcher (``make``) and keep it with its account, inside one
    transaction that holds the account: a removal of the account waits for it and then
    removes the watcher too, or came first and nothing is made."""
    with connect(owner) as conn:
        _claim(conn, found["account"])
        watcher = make()
        conn.execute(
            "INSERT INTO reminders (watcher_id, account_id, message, created) VALUES (?,?,?,?)",
            (watcher["id"], found["account"], found["id"], time.time()),
        )
    return watcher
