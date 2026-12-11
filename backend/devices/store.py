"""Pairing codes and each person's paired devices.

A device (a browser with MIZAN's extension, or a computer with MIZAN's helper) is
paired by its person: they ask for a one-time code in Settings → Devices and type it
into the device, which claims it once. A code is 128 random bits (26 letters and
digits), kept only as its
SHA-256 in ``$MIZAN_DATA_DIR/devices.db``, lives 10 minutes and works once (a claim
deletes it, the same way Bab's link codes work).

The claim gives the device its credential, once: ``mzd1.<folder>.<secret>``, where
``folder`` is the person's private folder name (``sha256(owner)``), so the socket can
find the right file without a shared table, and ``secret`` is 256 random bits. Only
the credential's SHA-256 is kept, in ``private/<sha256(owner)>/devices.sqlite3`` with
the device's kind, name, platform, when it was paired and last seen, and (for a
browser) the sites the person allowed in it. Removing a device deletes its rows
(``secure_delete``); its socket is closed by the caller (``channel.drop``).
"""

from __future__ import annotations

import contextlib
import hashlib
import ipaddress
import os
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from .errors import DeviceError

CODE_TTL = timedelta(minutes=10)
MAX_DEVICES = 20
MAX_SITES = 200
KINDS = ("browser", "computer")
FILE = "devices.sqlite3"
PREFIX = "mzd1"
NAME_MAX = 80

_lock = threading.Lock()
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_PLATFORM = re.compile(r"^[a-z0-9][a-z0-9-]{0,23}$")
# A host name as a browser's URL parser gives it (lower case, IDNA already applied);
# an IPv4 address matches too.
_HOST = re.compile(
    r"^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$"
)

_CODES = """
CREATE TABLE IF NOT EXISTS codes (
    digest TEXT PRIMARY KEY, owner_id TEXT NOT NULL, kind TEXT NOT NULL,
    expires REAL NOT NULL);
CREATE INDEX IF NOT EXISTS codes_owner ON codes(owner_id, kind);
"""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, platform TEXT NOT NULL,
    digest TEXT NOT NULL UNIQUE, created REAL NOT NULL, last_seen REAL);
CREATE TABLE IF NOT EXISTS sites (
    device_id TEXT NOT NULL, host TEXT NOT NULL, added REAL NOT NULL,
    removed INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (device_id, host));
"""


def _now() -> float:
    return time.time()


def _iso(stamp: float | None) -> str | None:
    if stamp is None:
        return None
    return datetime.fromtimestamp(stamp, UTC).isoformat()


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


# Crockford's base32: no I, L, O or U, so a code read off a screen is typed right.
_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_SAME = str.maketrans("OIL", "011")


def _make_code() -> str:
    """128 random bits as 26 base32 letters and digits."""
    number = int.from_bytes(secrets.token_bytes(16), "big")
    return "".join(_ALPHABET[(number >> (5 * i)) & 31] for i in reversed(range(26)))


def normalize_code(code: str) -> str:
    """A code as the person typed it: spaces, dashes and case do not matter, and the
    letters O, I and L are read as the digits they look like."""
    return "".join(code.split()).replace("-", "").upper().translate(_SAME)


def data_dir() -> Path:
    return Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan"))


def root() -> Path:
    return data_dir() / "private"


def folder_of(owner: str) -> str:
    return _digest(owner)


def path_of(owner: str) -> Path:
    return root() / folder_of(owner) / FILE


@dataclass(frozen=True)
class Found:
    """Whose device a credential is, and which."""

    owner: str
    device_id: str
    kind: str
    name: str
    platform: str


# ── storage ──────────────────────────────────────────────────────────────


@contextlib.contextmanager
def _codes() -> Iterator[sqlite3.Connection]:
    path = data_dir() / "devices.db"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=10)
    except (OSError, sqlite3.Error):
        raise DeviceError("store_unavailable") from None
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA secure_delete = ON")
        conn.executescript(_CODES)
        with conn:
            yield conn
    except sqlite3.Error:
        raise DeviceError("store_unavailable") from None
    finally:
        conn.close()


def _open(path: Path, owner: str | None) -> sqlite3.Connection:
    """A device file; ``owner`` given = create it (and say whose it is) if missing."""
    if owner is not None:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA secure_delete = ON")
    if owner is not None:
        conn.executescript(_SCHEMA)
        conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('owner', ?)", (owner,))
        conn.commit()
    return conn


@contextlib.contextmanager
def connect(owner: str, *, create: bool = True) -> Iterator[sqlite3.Connection | None]:
    """The owner's own file in one transaction; None when it does not exist and
    ``create`` is false (reading never makes a file)."""
    if not owner:
        raise DeviceError("not_found")
    path = path_of(owner)
    if not create and not path.exists():
        yield None
        return
    try:
        conn = _open(path, owner if create else None)
    except (OSError, sqlite3.Error):
        raise DeviceError("store_unavailable") from None
    try:
        with conn:
            yield conn
    except sqlite3.Error:
        raise DeviceError("store_unavailable") from None
    finally:
        conn.close()


# ── pairing ──────────────────────────────────────────────────────────────


def clean_name(name: str, kind: str) -> str:
    """A device's name as the person typed it: no control or format characters, one
    space between words, at most 80 characters."""
    kept = "".join(ch for ch in name if unicodedata.category(ch) not in {"Cc", "Cf", "Cs"})
    kept = " ".join(kept.split())[:NAME_MAX].strip()
    return kept or ("My browser" if kind == "browser" else "My computer")


def clean_platform(platform: str) -> str:
    value = platform.strip().lower()
    return value if _PLATFORM.match(value) else "other"


def count(owner: str) -> int:
    with connect(owner, create=False) as conn:
        if conn is None:
            return 0
        return int(conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0])


def new_code(owner: str, kind: str) -> dict:
    """A one-time code for ``owner`` to pair a device of ``kind``; any earlier unused
    code of that kind stops working."""
    if kind not in KINDS:
        raise DeviceError("invalid_request")
    if count(owner) >= MAX_DEVICES:
        raise DeviceError("too_many_devices")
    code = _make_code()
    now = _now()
    expires = now + CODE_TTL.total_seconds()
    with _lock, _codes() as conn:
        conn.execute("DELETE FROM codes WHERE expires <= ?", (now,))
        conn.execute("DELETE FROM codes WHERE owner_id = ? AND kind = ?", (owner, kind))
        conn.execute(
            "INSERT INTO codes (digest, owner_id, kind, expires) VALUES (?, ?, ?, ?)",
            (_digest(code), owner, kind, expires),
        )
    return {"code": code, "kind": kind, "expires": _iso(expires)}


def claim(code: str, *, kind: str, name: str, platform: str) -> tuple[dict, str]:
    """Spend ``code`` and pair the device; its row and its credential (given only here).

    A code of another kind is refused without being spent, so the right device can
    still use it. Every other failure is one answer, ``code_invalid``.
    """
    if kind not in KINDS:
        raise DeviceError("invalid_request")
    code = normalize_code(code)
    now = _now()
    with _lock, _codes() as codes:
        row = codes.execute(
            "SELECT owner_id, kind, expires FROM codes WHERE digest = ?", (_digest(code),)
        ).fetchone()
        if row is None or row["expires"] <= now:
            raise DeviceError("code_invalid")
        if row["kind"] != kind:
            raise DeviceError("code_kind")
        owner = str(row["owner_id"])
        # Deleted in this transaction, which commits only once the device is written:
        # a failed write leaves the code usable.
        if codes.execute("DELETE FROM codes WHERE digest = ?", (_digest(code),)).rowcount != 1:
            raise DeviceError("code_invalid")
        cred = f"{PREFIX}.{folder_of(owner)}.{secrets.token_urlsafe(32)}"
        device = {
            "id": uuid.uuid4().hex,
            "owner": owner,
            "kind": kind,
            "name": clean_name(name, kind),
            "platform": clean_platform(platform),
            "created": _iso(now),
        }
        with connect(owner) as conn:
            if conn is None:
                raise DeviceError("store_unavailable")
            if int(conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0]) >= MAX_DEVICES:
                raise DeviceError("too_many_devices")
            conn.execute(
                "INSERT INTO devices (id, kind, name, platform, digest, created) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (device["id"], kind, device["name"], device["platform"], _digest(cred), now),
            )
    return device, cred


# ── a device's credential ────────────────────────────────────────────────


def find(cred: str) -> Found | None:
    """The paired device this credential belongs to, or None (unknown, removed, or not
    a credential at all). Never creates a file."""
    parts = cred.split(".") if isinstance(cred, str) else []
    if len(parts) != 3 or parts[0] != PREFIX or not _HEX64.match(parts[1]) or not parts[2]:
        return None
    path = root() / parts[1] / FILE
    if not path.exists():
        return None
    try:
        conn = _open(path, None)
    except (OSError, sqlite3.Error):
        return None
    try:
        meta = conn.execute("SELECT value FROM meta WHERE key = 'owner'").fetchone()
        if meta is None or folder_of(str(meta[0])) != parts[1]:
            return None
        row = conn.execute(
            "SELECT id, kind, name, platform FROM devices WHERE digest = ?", (_digest(cred),)
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    if row is None:
        return None
    return Found(str(meta[0]), row["id"], row["kind"], row["name"], row["platform"])


def require(cred: str, device_id: str | None = None) -> Found:
    """The device a request's credential belongs to; ``device_id``, when given, must be
    that same device (a device speaks only for itself)."""
    found = find(cred)
    if found is None:
        raise DeviceError("unauthorized")
    if device_id is not None and device_id != found.device_id:
        raise DeviceError("not_found")
    return found


# ── a person's devices ───────────────────────────────────────────────────


def _row(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "name": row["name"],
        "platform": row["platform"],
        "created": _iso(row["created"]),
        "last_seen": _iso(row["last_seen"]),
        "sites": _sites(conn, row["id"]),
    }


def _sites(conn: sqlite3.Connection, device_id: str) -> list[str]:
    return [
        r[0]
        for r in conn.execute(
            "SELECT host FROM sites WHERE device_id = ? AND removed = 0 ORDER BY host",
            (device_id,),
        )
    ]


def list_devices(
    owner: str, *, kind: str | None = None, limit: int = 20, offset: int = 0
) -> tuple[list[dict], int]:
    with connect(owner, create=False) as conn:
        if conn is None:
            return [], 0
        total = int(
            conn.execute(
                "SELECT COUNT(*) FROM devices WHERE (? IS NULL OR kind = ?)", (kind, kind)
            ).fetchone()[0]
        )
        rows = conn.execute(
            "SELECT * FROM devices WHERE (? IS NULL OR kind = ?) "
            "ORDER BY created DESC, id LIMIT ? OFFSET ?",
            (kind, kind, limit, offset),
        ).fetchall()
        return [_row(conn, row) for row in rows], total


def get(owner: str, device_id: str) -> dict | None:
    with connect(owner, create=False) as conn:
        if conn is None:
            return None
        row = conn.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        return _row(conn, row) if row else None


def remove(owner: str, device_id: str) -> bool:
    with connect(owner, create=False) as conn:
        if conn is None:
            return False
        gone = conn.execute("DELETE FROM devices WHERE id = ?", (device_id,)).rowcount
        conn.execute("DELETE FROM sites WHERE device_id = ?", (device_id,))
        return gone == 1


def touch(owner: str, device_id: str) -> None:
    """When the device was last connected; never makes a file for an erased account."""
    with connect(owner, create=False) as conn:
        if conn is not None:
            conn.execute("UPDATE devices SET last_seen = ? WHERE id = ?", (_now(), device_id))


# ── a browser's allowed sites ────────────────────────────────────────────


def clean_host(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    host = value.strip().lower().rstrip(".")
    return host if _HOST.match(host) else None


def _host_of(value: str) -> str | None:
    """The host in an address or a ``Host`` header ("mizan.example.com:8443" too)."""
    text = value.strip()
    if not text:
        return None
    try:
        host = urlsplit(text if "//" in text else "//" + text).hostname
    except ValueError:
        return None
    if host and not host.isascii():
        # A browser names a Unicode host by its punycode (xn--…): so does MIZAN.
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            return None
    return clean_host(host or "")


def _with_twin(host: str) -> set[str]:
    """The host and its www twin (stricter than a browser's: a one-word name has one too)."""
    with contextlib.suppress(ValueError):
        ipaddress.ip_address(host)
        return {host}
    if host.startswith("www."):
        bare = host[4:]
        return {host, bare} if bare else {host}
    return {host, "www." + host}


def own_hosts(*seen: str) -> frozenset[str]:
    """Every name MIZAN's own server answers on, each with its www twin: its public
    address (``MIZAN_PUBLIC_URL``), the web app's origins (``ALLOWED_ORIGINS``) and
    ``seen``, the names a browser reached it by (a socket's ``Host``). Loopback is
    refused by :func:`is_own` whatever these say."""
    found: set[str] = set()
    origins = os.getenv("ALLOWED_ORIGINS", "").split(",")
    for value in (os.getenv("MIZAN_PUBLIC_URL", ""), *origins, *seen):
        host = _host_of(str(value or ""))
        if host:
            found |= _with_twin(host)
    return frozenset(found)


def is_own(host: str, own: frozenset[str]) -> bool:
    """Whether ``host`` is MIZAN's own server: one of ``own``, or this computer
    (localhost, ``*.localhost``, a loopback or unspecified address). MIZAN never uses
    its own pages, so it can never press its own approvals."""
    if host in own or host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_unspecified


def sites(owner: str, device_id: str) -> list[str]:
    with connect(owner, create=False) as conn:
        return [] if conn is None else _sites(conn, device_id)


def report_sites(
    owner: str, device_id: str, reported: list, *, seen: tuple[str, ...] = ()
) -> tuple[list[str], list[str]]:
    """Keep the sites the browser says the person allowed in it. A site the person
    removed in Settings while the browser was away is not taken back, and MIZAN's own
    server (:func:`own_hosts`, with ``seen``, the name this browser reached it by) is
    never kept: each is returned as one the browser must forget. ``seen`` counts for
    this browser only, so a forged ``Host`` can make no one else's browser refuse a
    site. Returns (kept, to forget)."""
    hosts = sorted({h for h in (clean_host(v) for v in reported[: MAX_SITES * 2]) if h})
    own = own_hosts(*seen)
    refused = [h for h in hosts if is_own(h, own)]
    hosts = [h for h in hosts if h not in refused][:MAX_SITES]
    with connect(owner, create=False) as conn:
        if (
            conn is None
            or not conn.execute("SELECT 1 FROM devices WHERE id = ?", (device_id,)).fetchone()
        ):
            return [], []
        removed = {
            r[0]
            for r in conn.execute(
                "SELECT host FROM sites WHERE device_id = ? AND removed = 1", (device_id,)
            )
        }
        forget = refused + [h for h in hosts if h in removed]
        conn.execute("DELETE FROM sites WHERE device_id = ?", (device_id,))
        now = _now()
        kept = [h for h in hosts if h not in removed]
        conn.executemany(
            "INSERT INTO sites (device_id, host, added) VALUES (?, ?, ?)",
            [(device_id, h, now) for h in kept],
        )
        return kept, forget


def forget_site(owner: str, device_id: str, host: str, *, online: bool) -> bool:
    """Stop MIZAN acting on ``host`` in this browser. Online, the browser is told at
    once and the row goes; away, it is kept as removed until the browser reports."""
    with connect(owner, create=False) as conn:
        if conn is None:
            return False
        if online:
            return (
                conn.execute(
                    "DELETE FROM sites WHERE device_id = ? AND host = ?", (device_id, host)
                ).rowcount
                > 0
            )
        return (
            conn.execute(
                "UPDATE sites SET removed = 1 WHERE device_id = ? AND host = ?", (device_id, host)
            ).rowcount
            > 0
        )


# ── erasure ──────────────────────────────────────────────────────────────


def erase_owner(owner: str) -> dict:
    """Everything of ``owner`` here: their codes, their devices file, and every socket
    their devices hold open (closed at once). For account deletion."""
    from . import channel

    codes = 0
    with contextlib.suppress(DeviceError), _lock, _codes() as conn:
        codes = conn.execute("DELETE FROM codes WHERE owner_id = ?", (owner,)).rowcount
    path = path_of(owner)
    files = 0
    for suffix in ("", "-wal", "-shm", "-journal"):
        target = path.with_name(path.name + suffix)
        with contextlib.suppress(FileNotFoundError):
            target.unlink()
            files += 1
    closed = channel.drop(owner, code=4401)
    return {"codes": codes, "files": files, "sockets": closed}
