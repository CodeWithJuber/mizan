"""Where phone data lives.

``$MIZAN_DATA_DIR/phone.db`` (shared): which person's phone is linked (keyed by
an HMAC of the number, so a sender is found without storing numbers in the
clear), link codes waiting (their HMAC only, with attempts), when codes went to each
number (its HMAC and the time), numbers that replied STOP, which person a call's
webhook belongs to, and Twilio message ids already answered.
``private/<sha256(owner)>/phone.sqlite3`` (the person's own): contacts, texts sent and
calls placed, each call's answers (its transcript), and the daily count (a time and a
kind per text, code, reply or call: no words, no number, kept when Mahw erases the
texts, so erasing a chat never resets the daily limit). Each call not yet settled is
also in ``phone.db`` (``owed``: its reference, owner, fee row, most it may cost,
Twilio's id and when its longest length ends; no number, no words), so it is settled
from Twilio's report or by asking Twilio once it is over, even after Mahw erased it.
Every number is sealed with the connectors key; every connection uses
``secure_delete``, so an erased row's bytes are overwritten."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

CODE_TTL = timedelta(minutes=10)
CODE_ATTEMPTS = 5
MAX_CONTACTS = 500

_lock = threading.RLock()
_ready: set[str] = set()
_keys: dict[str, bytes] = {}


class Unavailable(RuntimeError):
    """The phone store cannot be read or written (disk, or a sealing key lost)."""


def reset() -> None:
    """Forget set-up files and keys (tests that change ``MIZAN_DATA_DIR``)."""
    _ready.clear()
    _keys.clear()


def now_text(at: datetime | None = None) -> str:
    return (at or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _root() -> Path:
    return Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan"))


@contextmanager
def _open(path: Path, schema: str) -> Iterator[sqlite3.Connection]:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=10)
    except (OSError, sqlite3.Error) as exc:
        raise Unavailable("phone store unavailable") from exc
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA secure_delete = ON")
        if str(path) not in _ready:
            conn.executescript(schema)
            _ready.add(str(path))
        with conn:
            yield conn
    except sqlite3.Error as exc:
        raise Unavailable("phone store unavailable") from exc
    finally:
        conn.close()


def _seal(value: str) -> str:
    from connectors.secrets import seal

    return str(seal(value))


def _unseal(token: str) -> str:
    from connectors.secrets import SecretsUnreadable, unseal

    try:
        return str(unseal(token, "", strict=True) or "")
    except SecretsUnreadable as exc:
        raise Unavailable("a sealed number cannot be read") from exc


# ── the shared file ──────────────────────────────────────────────────────

_SHARED = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS links (
    owner_id TEXT PRIMARY KEY, digest TEXT NOT NULL UNIQUE, number TEXT NOT NULL,
    linked TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pending (
    owner_id TEXT PRIMARY KEY, digest TEXT NOT NULL, number TEXT NOT NULL,
    code TEXT NOT NULL, expires TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
    sent TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS optouts (digest TEXT PRIMARY KEY, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS calls (
    ref TEXT PRIMARY KEY, owner_id TEXT NOT NULL, call_id TEXT NOT NULL, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS calls_owner ON calls(owner_id);
CREATE TABLE IF NOT EXISTS seen (sid TEXT PRIMARY KEY, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS codes_sent (digest TEXT NOT NULL, at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS codes_sent_digest ON codes_sent(digest, at);
CREATE TABLE IF NOT EXISTS owed (
    ref TEXT PRIMARY KEY, owner_id TEXT NOT NULL, fee TEXT NOT NULL,
    reserved_usd REAL NOT NULL, sid TEXT NOT NULL DEFAULT '', due TEXT NOT NULL);
"""


@contextmanager
def _shared() -> Iterator[sqlite3.Connection]:
    with _open(_root() / "phone.db", _SHARED) as conn:
        yield conn


def _key() -> bytes:
    """The HMAC key numbers are looked up by: random, sealed in the shared file."""
    where = str(_root())
    if where in _keys:
        return _keys[where]
    with _lock, _shared() as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = 'digest_key'").fetchone()
        if row is None:
            key = secrets.token_hex(32)
            conn.execute("INSERT INTO meta VALUES ('digest_key', ?)", (_seal(key),))
        else:
            key = _unseal(str(row["value"]))
            if not key:
                raise Unavailable("the phone store's key cannot be read")
    _keys[where] = bytes.fromhex(key)
    return _keys[where]


def digest(e164: str) -> str:
    """A number's lookup key: an HMAC, so the shared file never holds numbers in clear."""
    return hmac.new(_key(), e164.encode(), hashlib.sha256).hexdigest()


def _code_hash(owner: str, code: str) -> str:
    return hmac.new(_key(), f"code:{owner}:{code}".encode(), hashlib.sha256).hexdigest()


def pending_put(owner: str, e164: str, code: str) -> None:
    """A new link code for this person (an earlier one stops working)."""
    now = datetime.now(UTC)
    with _lock, _shared() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO pending VALUES (?,?,?,?,?,0,?)",
            (
                owner,
                digest(e164),
                _seal(e164),
                _code_hash(owner, code),
                now_text(now + CODE_TTL),
                now_text(now),
            ),
        )


def pending_sent(owner: str) -> datetime | None:
    with _shared() as conn:
        row = conn.execute("SELECT sent FROM pending WHERE owner_id = ?", (owner,)).fetchone()
    if row is None:
        return None
    return datetime.strptime(str(row["sent"]), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def drop_pending(owner: str) -> None:
    with _lock, _shared() as conn:
        conn.execute("DELETE FROM pending WHERE owner_id = ?", (owner,))


def pending_check(owner: str, code: str) -> tuple[str, str]:
    """(``linked`` and the number) | (``wrong``/``expired``/``none``/``locked``, "").
    Five wrong codes end it; a right code is used once."""
    now = now_text()
    with _lock, _shared() as conn:
        row = conn.execute("SELECT * FROM pending WHERE owner_id = ?", (owner,)).fetchone()
        if row is None:
            return "none", ""
        if str(row["expires"]) < now:
            conn.execute("DELETE FROM pending WHERE owner_id = ?", (owner,))
            return "expired", ""
        if not hmac.compare_digest(str(row["code"]), _code_hash(owner, str(code).strip())):
            attempts = int(row["attempts"]) + 1
            if attempts >= CODE_ATTEMPTS:
                conn.execute("DELETE FROM pending WHERE owner_id = ?", (owner,))
                return "locked", ""
            conn.execute("UPDATE pending SET attempts = ? WHERE owner_id = ?", (attempts, owner))
            return "wrong", ""
        conn.execute("DELETE FROM pending WHERE owner_id = ?", (owner,))
        number = _unseal(str(row["number"]))
        # The code proves the person holds this phone: a number another account had
        # linked (a recycled number) moves to them.
        conn.execute("DELETE FROM links WHERE owner_id = ? OR digest = ?", (owner, row["digest"]))
        conn.execute(
            "INSERT INTO links VALUES (?,?,?,?)",
            (owner, str(row["digest"]), str(row["number"]), now),
        )
    return "linked", number


def linked(owner: str) -> dict | None:
    """The person's own phone: {number, linked}."""
    with _shared() as conn:
        row = conn.execute("SELECT * FROM links WHERE owner_id = ?", (owner,)).fetchone()
    if row is None:
        return None
    return {"number": _unseal(str(row["number"])), "linked": str(row["linked"])}


def owner_of(e164: str) -> str | None:
    """Whose phone this number is (an inbound text), or None."""
    with _shared() as conn:
        row = conn.execute(
            "SELECT owner_id FROM links WHERE digest = ?", (digest(e164),)
        ).fetchone()
    return str(row["owner_id"]) if row else None


def unlink(owner: str) -> bool:
    with _lock, _shared() as conn:
        conn.execute("DELETE FROM pending WHERE owner_id = ?", (owner,))
        return conn.execute("DELETE FROM links WHERE owner_id = ?", (owner,)).rowcount > 0


def erase_owner(owner: str) -> int:
    """Deleting the account: the person's link, waiting code, call index and owed
    settlements in the shared file. Their own file (contacts, texts, calls) sits in
    their private folder, which account deletion removes whole. Opt-outs are the
    other side's choice and stay."""
    with _lock, _shared() as conn:
        return sum(
            conn.execute(f"DELETE FROM {table} WHERE owner_id = ?", (owner,)).rowcount  # noqa: S608
            for table in ("links", "pending", "calls", "owed")
        )


def opted_out(e164: str) -> bool:
    with _shared() as conn:
        return (
            conn.execute("SELECT 1 FROM optouts WHERE digest = ?", (digest(e164),)).fetchone()
            is not None
        )


def opt_out(e164: str) -> None:
    with _lock, _shared() as conn:
        conn.execute("INSERT OR REPLACE INTO optouts VALUES (?,?)", (digest(e164), now_text()))


def opt_in(e164: str) -> None:
    with _lock, _shared() as conn:
        conn.execute("DELETE FROM optouts WHERE digest = ?", (digest(e164),))


def first_time(sid: str) -> bool:
    """Whether this Twilio message id is new (Twilio retries a webhook it timed out)."""
    if not sid:
        return True
    cutoff = now_text(datetime.now(UTC) - timedelta(days=2))
    with _lock, _shared() as conn:
        conn.execute("DELETE FROM seen WHERE at < ?", (cutoff,))
        try:
            conn.execute("INSERT INTO seen VALUES (?,?)", (sid[:64], now_text()))
        except sqlite3.IntegrityError:
            return False
    return True


def codes_since(e164: str, since: datetime) -> int:
    """How many link codes went to this number since ``since``, from every account."""
    with _shared() as conn:
        return int(
            conn.execute(
                "SELECT COUNT(*) FROM codes_sent WHERE digest = ? AND at >= ?",
                (digest(e164), now_text(since)),
            ).fetchone()[0]
        )


def code_sent(e164: str) -> None:
    """One link code went to this number (its HMAC and the time; older than 2 days go)."""
    now = datetime.now(UTC)
    with _lock, _shared() as conn:
        conn.execute("DELETE FROM codes_sent WHERE at < ?", (now_text(now - timedelta(days=2)),))
        conn.execute("INSERT INTO codes_sent VALUES (?,?)", (digest(e164), now_text(now)))


def call_index(ref: str, owner: str, call_id: str) -> None:
    with _lock, _shared() as conn:
        conn.execute("INSERT INTO calls VALUES (?,?,?,?)", (ref, owner, call_id, now_text()))


def owe(ref: str, owner: str, fee: str, reserved_usd: float, due: datetime) -> None:
    with _lock, _shared() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO owed VALUES (?,?,?,?,?,?)",
            (ref, owner, fee, float(reserved_usd), "", now_text(due)),
        )


def owed(ref: str) -> dict[str, Any] | None:
    """A call not settled yet: {ref, owner_id, fee, reserved_usd, sid, due}."""
    with _shared() as conn:
        row = conn.execute("SELECT * FROM owed WHERE ref = ?", (ref,)).fetchone()
    return dict(row) if row is not None else None


def owed_due(at: datetime | None = None, limit: int = 50) -> list[dict[str, Any]]:
    """Calls whose longest length has ended with no report of how long they took."""
    with _shared() as conn:
        rows = conn.execute(
            "SELECT * FROM owed WHERE due <= ? ORDER BY due LIMIT ?", (now_text(at), limit)
        ).fetchall()
    return [dict(row) for row in rows]


def owed_later(ref: str, due: datetime) -> None:
    with _lock, _shared() as conn:
        conn.execute("UPDATE owed SET due = ? WHERE ref = ?", (now_text(due), ref))


def paid(ref: str) -> bool:
    """The call is settled: True for the one caller that removed it first."""
    with _lock, _shared() as conn:
        return conn.execute("DELETE FROM owed WHERE ref = ?", (ref,)).rowcount > 0


def call_of(ref: str) -> tuple[str, str] | None:
    """(owner, call id) for a call's webhook reference."""
    with _shared() as conn:
        row = conn.execute("SELECT owner_id, call_id FROM calls WHERE ref = ?", (ref,)).fetchone()
    return (str(row["owner_id"]), str(row["call_id"])) if row else None


# ── the person's own file ────────────────────────────────────────────────

_PRIVATE = """
CREATE TABLE IF NOT EXISTS profile (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS contacts (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL UNIQUE,
    number TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS texts (
    id TEXT PRIMARY KEY, chat_id TEXT NOT NULL, kind TEXT NOT NULL, number TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '', body TEXT NOT NULL, segments INTEGER NOT NULL,
    cost_usd REAL NOT NULL, fee TEXT NOT NULL DEFAULT '', sid TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS texts_created ON texts(created);
CREATE INDEX IF NOT EXISTS texts_chat ON texts(chat_id);
CREATE TABLE IF NOT EXISTS calls (
    id TEXT PRIMARY KEY, chat_id TEXT NOT NULL, ref TEXT NOT NULL, number TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '', on_behalf TEXT NOT NULL, script TEXT NOT NULL,
    questions TEXT NOT NULL, language TEXT NOT NULL, status TEXT NOT NULL,
    sid TEXT NOT NULL DEFAULT '', fee TEXT NOT NULL DEFAULT '',
    reserved_usd REAL NOT NULL DEFAULT 0, duration_s INTEGER, cost_usd REAL,
    charged INTEGER NOT NULL DEFAULT 0, step INTEGER NOT NULL DEFAULT 0,
    created TEXT NOT NULL, ended TEXT);
CREATE INDEX IF NOT EXISTS calls_created ON calls(created);
CREATE INDEX IF NOT EXISTS calls_chat ON calls(chat_id);
CREATE TABLE IF NOT EXISTS answers (
    call_id TEXT NOT NULL, step INTEGER NOT NULL, question TEXT NOT NULL,
    answer TEXT NOT NULL, confidence REAL, at TEXT NOT NULL,
    PRIMARY KEY (call_id, step));
CREATE TABLE IF NOT EXISTS sends (at TEXT NOT NULL, kind TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS sends_at ON sends(at);
"""


def _folder(owner: str) -> Path:
    return _root() / "private" / hashlib.sha256(owner.encode()).hexdigest()


@contextmanager
def _private(owner: str) -> Iterator[sqlite3.Connection]:
    with _open(_folder(owner) / "phone.sqlite3", _PRIVATE) as conn:
        yield conn


def _number(row: sqlite3.Row) -> dict[str, str]:
    from phone.numbers import display

    number = _unseal(str(row["number"]))
    return {"number": number, "display": display(number)}


# the name the person's texts and calls carry

NAME_MAX = 60


def name_get(owner: str) -> str:
    with _private(owner) as conn:
        row = conn.execute("SELECT value FROM profile WHERE key = 'name'").fetchone()
    return str(row[0]) if row else ""


def name_set(owner: str, name: str) -> str:
    clean = " ".join(str(name).split())[:NAME_MAX]
    with _private(owner) as conn:
        conn.execute(
            "INSERT INTO profile VALUES ('name', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (clean,),
        )
    return clean


# contacts


def _contact(row: sqlite3.Row) -> dict[str, Any]:
    return {"id": row["id"], "name": row["name"], **_number(row), "created": row["created"]}


def contacts(owner: str, limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
    with _private(owner) as conn:
        total = int(conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0])
        rows = conn.execute(
            "SELECT * FROM contacts ORDER BY name_key LIMIT ? OFFSET ?", (limit, offset)
        ).fetchall()
    return [_contact(row) for row in rows], total


def contact_add(owner: str, name: str, e164: str) -> dict[str, Any]:
    """Raises ValueError when the name is taken or the list is full."""
    key = " ".join(name.split()).casefold()
    with _private(owner) as conn:
        if int(conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]) >= MAX_CONTACTS:
            raise ValueError(f"At most {MAX_CONTACTS} contacts")
        row_id = uuid.uuid4().hex
        try:
            conn.execute(
                "INSERT INTO contacts VALUES (?,?,?,?,?)",
                (row_id, " ".join(name.split()), key, _seal(e164), now_text()),
            )
        except sqlite3.IntegrityError:
            raise ValueError("You already have a contact with this name") from None
        row = conn.execute("SELECT * FROM contacts WHERE id = ?", (row_id,)).fetchone()
    return _contact(row)


def contact_remove(owner: str, contact_id: str) -> bool:
    with _private(owner) as conn:
        return conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,)).rowcount > 0


def contact_named(owner: str, name: str) -> dict[str, Any] | None:
    key = " ".join(str(name).split()).casefold()
    with _private(owner) as conn:
        row = conn.execute("SELECT * FROM contacts WHERE name_key = ?", (key,)).fetchone()
    return _contact(row) if row else None


def contact_names(owner: str) -> list[str]:
    with _private(owner) as conn:
        return [str(row[0]) for row in conn.execute("SELECT name FROM contacts").fetchall()]


# texts and calls


# What counts toward the daily limit: texts to others, link codes, replies to texts
# from the person's phone, calls.
COUNTED = frozenset({"out", "code", "reply", "call"})


def count(owner: str, kind: str) -> None:
    """One more toward the daily limit: a time and a kind, no words, no number."""
    now = datetime.now(UTC)
    with _private(owner) as conn:
        conn.execute("DELETE FROM sends WHERE at < ?", (now_text(now - timedelta(days=2)),))
        conn.execute("INSERT INTO sends VALUES (?,?)", (now_text(now), kind))


def used_today(owner: str) -> int:
    """Texts to others, link codes, replies and calls in the last 24 hours. Counted
    apart from the texts themselves, so Mahw erasing a chat does not lower it."""
    since = now_text(datetime.now(UTC) - timedelta(hours=24))
    with _private(owner) as conn:
        return int(conn.execute("SELECT COUNT(*) FROM sends WHERE at >= ?", (since,)).fetchone()[0])


def sent_since(owner: str, kind: str, since: datetime) -> int:
    with _private(owner) as conn:
        return int(
            conn.execute(
                "SELECT COUNT(*) FROM sends WHERE kind = ? AND at >= ?", (kind, now_text(since))
            ).fetchone()[0]
        )


def notice_due(owner: str, every: timedelta = timedelta(hours=24)) -> bool:
    """True once per ``every``: the one notice that texts went unanswered today."""
    now = datetime.now(UTC)
    with _private(owner) as conn:
        row = conn.execute("SELECT value FROM profile WHERE key = 'limit_notice'").fetchone()
        if row is not None and str(row[0]) >= now_text(now - every):
            return False
        conn.execute("INSERT OR REPLACE INTO profile VALUES ('limit_notice', ?)", (now_text(now),))
    return True


def text_add(
    owner: str,
    *,
    chat_id: str,
    kind: str,
    e164: str,
    body: str,
    segments: int,
    cost_usd: float,
    fee: str,
    name: str = "",
    status: str = "sending",
) -> str:
    row_id = uuid.uuid4().hex
    if kind in COUNTED and kind != "reply":  # a reply was counted when its turn was admitted
        count(owner, kind)
    with _private(owner) as conn:
        conn.execute(
            "INSERT INTO texts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                row_id,
                chat_id,
                kind,
                _seal(e164),
                name,
                body,
                segments,
                float(cost_usd),
                fee,
                "",
                status,
                now_text(),
            ),
        )
    return row_id


def text_update(owner: str, text_id: str, **fields: Any) -> None:
    allowed = {"sid", "status", "cost_usd", "segments"}
    sets = {key: value for key, value in fields.items() if key in allowed}
    if not sets:
        return
    clause = ", ".join(f"{key} = ?" for key in sets)
    with _private(owner) as conn:
        conn.execute(
            f"UPDATE texts SET {clause} WHERE id = ?",  # noqa: S608 - keys from the allowlist
            (*sets.values(), text_id),
        )


def _text(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "chat_id": row["chat_id"],
        **_number(row),
        "name": row["name"],
        "body": row["body"] if row["kind"] != "code" else "",
        "segments": row["segments"],
        "cost_usd": row["cost_usd"],
        "status": row["status"],
        "created": row["created"],
    }


def texts(owner: str, limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
    with _private(owner) as conn:
        total = int(conn.execute("SELECT COUNT(*) FROM texts").fetchone()[0])
        rows = conn.execute(
            "SELECT * FROM texts ORDER BY created DESC, rowid DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    return [_text(row) for row in rows], total


def call_add(
    owner: str,
    *,
    chat_id: str,
    ref: str,
    e164: str,
    name: str,
    on_behalf: str,
    script: str,
    questions: list[str],
    language: str,
    reserved_usd: float,
    fee: str,
    due: datetime | None = None,
) -> str:
    """A call about to be placed. ``due``: when its longest length has surely ended."""
    row_id = uuid.uuid4().hex
    count(owner, "call")
    with _private(owner) as conn:
        conn.execute(
            "INSERT INTO calls (id, chat_id, ref, number, name, on_behalf, script, questions, "
            "language, status, fee, reserved_usd, created) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                row_id,
                chat_id,
                ref,
                _seal(e164),
                name,
                on_behalf,
                script,
                json.dumps(questions),
                language,
                "dialing",
                fee,
                float(reserved_usd),
                now_text(),
            ),
        )
    call_index(ref, owner, row_id)
    owe(ref, owner, fee, reserved_usd, due or datetime.now(UTC) + timedelta(hours=1))
    return row_id


def call_update(owner: str, call_id: str, **fields: Any) -> None:
    allowed = {"sid", "status", "duration_s", "cost_usd", "charged", "step", "ended"}
    sets = {key: value for key, value in fields.items() if key in allowed}
    if not sets:
        return
    clause = ", ".join(f"{key} = ?" for key in sets)
    with _private(owner) as conn:
        conn.execute(
            f"UPDATE calls SET {clause} WHERE id = ?",  # noqa: S608 - keys from the allowlist
            (*sets.values(), call_id),
        )
        row = conn.execute("SELECT ref FROM calls WHERE id = ?", (call_id,)).fetchone()
    if row is None or not ("sid" in sets or sets.get("charged")):
        return
    with _lock, _shared() as conn:
        if sets.get("charged"):
            conn.execute("DELETE FROM owed WHERE ref = ?", (row["ref"],))
        else:
            conn.execute("UPDATE owed SET sid = ? WHERE ref = ?", (str(sets["sid"]), row["ref"]))


def claim_charge(owner: str, call_id: str) -> bool:
    """Mark the call charged; True only for the one caller that did it first."""
    with _private(owner) as conn:
        claimed = (
            conn.execute(
                "UPDATE calls SET charged = 1 WHERE id = ? AND charged = 0", (call_id,)
            ).rowcount
            > 0
        )
        row = conn.execute("SELECT ref FROM calls WHERE id = ?", (call_id,)).fetchone()
    if claimed and row is not None:
        paid(str(row["ref"]))
    return claimed


def _call(row: sqlite3.Row, answers: list[dict] | None = None) -> dict[str, Any]:
    found = {
        "id": row["id"],
        "chat_id": row["chat_id"],
        **_number(row),
        "name": row["name"],
        "on_behalf": row["on_behalf"],
        "script": row["script"],
        "questions": json.loads(row["questions"]),
        "language": row["language"],
        "status": row["status"],
        "duration_s": row["duration_s"],
        "reserved_usd": row["reserved_usd"],
        "cost_usd": row["cost_usd"],
        "created": row["created"],
        "ended": row["ended"],
    }
    if answers is not None:
        found["answers"] = answers
    return found


def call_row(owner: str, call_id: str) -> dict[str, Any] | None:
    """The stored call with its fee row and step (for the service, never shown)."""
    with _private(owner) as conn:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (call_id,)).fetchone()
    if row is None:
        return None
    return {
        **_call(row),
        "fee": row["fee"],
        "step": row["step"],
        "charged": row["charged"],
        "ref": row["ref"],
        "sid": row["sid"],
    }


def call(owner: str, call_id: str) -> dict[str, Any] | None:
    """One call with its transcript, for its owner only."""
    with _private(owner) as conn:
        row = conn.execute("SELECT * FROM calls WHERE id = ?", (call_id,)).fetchone()
        if row is None:
            return None
        answers = [
            {
                "step": item["step"],
                "question": item["question"],
                "answer": item["answer"],
                "confidence": item["confidence"],
                "at": item["at"],
            }
            for item in conn.execute(
                "SELECT * FROM answers WHERE call_id = ? ORDER BY step", (call_id,)
            ).fetchall()
        ]
    return _call(row, answers)


def calls(owner: str, limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
    with _private(owner) as conn:
        total = int(conn.execute("SELECT COUNT(*) FROM calls").fetchone()[0])
        rows = conn.execute(
            "SELECT * FROM calls ORDER BY created DESC, rowid DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    return [_call(row) for row in rows], total


def answer_add(
    owner: str, call_id: str, step: int, question: str, answer: str, confidence: float | None
) -> None:
    with _private(owner) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO answers VALUES (?,?,?,?,?,?)",
            (call_id, step, question, answer, confidence, now_text()),
        )


# ── erasing ──────────────────────────────────────────────────────────────


def forget_chat(owner: str, chat_id: str) -> dict[str, int]:
    """Mahw: the texts and calls (with their transcripts) a chat asked for. A call not
    yet settled stays only in ``owed`` (no number, no words), so the money is still
    settled; every other webhook of it now hangs up. The daily count stays."""
    if not chat_id:
        return {"texts": 0, "calls": 0}
    with _private(owner) as conn:
        refs = [
            str(row[0])
            for row in conn.execute("SELECT ref FROM calls WHERE chat_id = ?", (chat_id,))
        ]
        conn.execute(
            "DELETE FROM answers WHERE call_id IN (SELECT id FROM calls WHERE chat_id = ?)",
            (chat_id,),
        )
        gone_calls = conn.execute("DELETE FROM calls WHERE chat_id = ?", (chat_id,)).rowcount
        gone_texts = conn.execute("DELETE FROM texts WHERE chat_id = ?", (chat_id,)).rowcount
    if refs:
        with _lock, _shared() as conn:
            conn.executemany("DELETE FROM calls WHERE ref = ?", [(ref,) for ref in refs])
    return {"texts": int(gone_texts), "calls": int(gone_calls)}


def erase(owner: str) -> None:
    """Account deletion: the person's file, their link (here and Bab's), codes and
    call index."""
    from gateway.store import store as bab

    path = _folder(owner) / "phone.sqlite3"
    with _lock, _shared() as conn:
        conn.execute("DELETE FROM links WHERE owner_id = ?", (owner,))
        conn.execute("DELETE FROM pending WHERE owner_id = ?", (owner,))
        conn.execute("DELETE FROM calls WHERE owner_id = ?", (owner,))
        conn.execute("DELETE FROM owed WHERE owner_id = ?", (owner,))
    try:
        # Bab's own row, so a text from that phone maps to no one any more.
        bab().unlink("sms", owner)
    except Exception as exc:  # noqa: BLE001 - Bab's store: erasing must say it failed
        raise Unavailable("phone link in Bab could not be erased") from exc
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            Path(f"{path}{suffix}").unlink(missing_ok=True)
        except OSError as exc:
            raise Unavailable("phone store unavailable") from exc
    _ready.discard(str(path))
