"""Accounts for open sign-up: the password rule, one-time recovery codes, invite
codes, and the optional email address with its confirmation and reset links.

Recovery codes are 80 random bits written as 16 base32 letters in four groups, kept as
an HMAC-SHA256 of the account and the code under a server key sealed with the
connectors key: a stolen accounts.db alone cannot be searched for codes, and with the
key it is searched one account at a time. The key lives in the data volume (in
accounts.db, sealed by connectors.key): losing connectors.key ends every recovery code,
so back both up together. Links and invites are kept as a SHA-256, the address sealed
with the connectors key plus a SHA-256 of it for lookup. A link names the address it was made for and works only while the
account still holds that address (and, for a reset, has confirmed it). Nothing here
logs a password, a code, an address or a token.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets
import sqlite3
import threading
import time
from email.message import EmailMessage
from pathlib import Path

logger = logging.getLogger("mizan.security.accounts")

MIN_PASSWORD_LENGTH = 10
RECOVERY_CODES = 8
CODE_BYTES = 10  # 80 bits: 16 base32 letters
CODE_GROUP = 4
INVITE_TTL = 7 * 24 * 3600
RESET_TTL = 30 * 60
CONFIRM_TTL = 24 * 3600

_COMMON_FILE = Path(__file__).parent / "data" / "common-passwords.txt"
_common: frozenset[str] | None = None


def _common_passwords() -> frozenset[str]:
    global _common
    if _common is None:
        try:
            _common = frozenset(_COMMON_FILE.read_text(encoding="utf-8").split())
        except OSError:
            _common = frozenset()
    return _common


MIN_NAME_LENGTH = 4  # a shorter name is too common a piece of text to forbid


def check_password(password: str, username: str = "") -> str | None:
    """A plain sentence naming the problem, or None when the password is acceptable.
    Used at sign-up and on change, never at login (older short passwords still sign in)."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Your password needs at least {MIN_PASSWORD_LENGTH} characters."
    if password.isdigit() or len(set(password)) == 1:
        return "That password is too simple. Mix letters, digits or words."
    if password.casefold() in _common_passwords():
        return "That password is one of the most common ones. Choose one that is harder to guess."
    name = username.strip().casefold()
    if len(name) >= MIN_NAME_LENGTH and name in password.casefold():
        return "Your password should not contain your own name. Choose a different one."
    return None


def digest(value: str) -> str:
    return hashlib.sha256(value.strip().encode()).hexdigest()


def normal_code(code: str) -> str:
    """A code however it was typed: capitals, spaces and dashes do not matter."""
    return "".join(code.split()).lower().replace("-", "")


def _new_code() -> str:
    letters = base64.b32encode(secrets.token_bytes(CODE_BYTES)).decode().lower()
    return "-".join(
        letters[start : start + CODE_GROUP] for start in range(0, len(letters), CODE_GROUP)
    )


def mail_config():
    from gateway.mail import MailConfig

    return MailConfig.from_env()


def _deliver(config, message: EmailMessage) -> None:
    from gateway.mail import Mailbox

    Mailbox(config).send(message)


def send_mail(to: str, subject: str, body: str) -> bool:
    """Send one plain message from MIZAN's own mailbox; False when it cannot."""
    config = mail_config()
    if config is None:
        return False
    try:
        # Built here too: an address a header cannot hold is "not sent", never an error.
        message = EmailMessage()
        message["From"] = config.address
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        _deliver(config, message)
    except Exception:  # noqa: BLE001 - a mail failure is reported as "not sent", never raised
        return False
    return True


class AddressTaken(Exception):
    """The address is already confirmed for another account."""


class AccountStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._code_key: bytes | None = None
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS recovery (
                    user_id TEXT NOT NULL, hash TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (user_id, hash));
                CREATE TABLE IF NOT EXISTS invites (
                    hash TEXT PRIMARY KEY, expires REAL NOT NULL, used_by TEXT);
                CREATE TABLE IF NOT EXISTS emails (
                    user_id TEXT PRIMARY KEY, sealed TEXT NOT NULL, sha TEXT NOT NULL,
                    confirmed INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS emails_sha ON emails (sha);
                CREATE TABLE IF NOT EXISTS links (
                    hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, kind TEXT NOT NULL,
                    expires REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0,
                    sha TEXT NOT NULL DEFAULT '');
                CREATE TABLE IF NOT EXISTS server_keys (
                    name TEXT PRIMARY KEY, sealed TEXT NOT NULL);
                """
            )
            # Links made before a link named its address: they name none, so they
            # match no address and are never used.
            if "sha" not in {row[1] for row in db.execute("PRAGMA table_info(links)")}:
                db.execute("ALTER TABLE links ADD COLUMN sha TEXT NOT NULL DEFAULT ''")
            # One confirmed account per address: an older duplicate keeps only the
            # first confirmation, so the unique index can be made.
            db.execute(
                "UPDATE emails SET confirmed=0 WHERE confirmed=1 AND rowid NOT IN "
                "(SELECT MIN(rowid) FROM emails WHERE confirmed=1 GROUP BY sha)"
            )
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS emails_confirmed_sha "
                "ON emails (sha) WHERE confirmed=1"
            )

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA secure_delete=ON")
        return db

    # -- recovery codes
    def _key(self) -> bytes:
        """The server's key for recovery codes, sealed with the connectors key; made once.
        A sealed key that no longer opens raises rather than being replaced (every
        code would silently stop working)."""
        if self._code_key is not None:
            return self._code_key
        from connectors.secrets import seal, unseal

        with self._lock, self._connect() as db:
            row = db.execute("SELECT sealed FROM server_keys WHERE name='codes'").fetchone()
            if row is not None:
                key = bytes.fromhex(str(unseal(row[0], strict=True)))
            else:
                key = secrets.token_bytes(32)
                db.execute("INSERT INTO server_keys VALUES ('codes', ?)", (seal(key.hex()),))
        self._code_key = key
        return key

    def codes_ready(self) -> bool:
        """Whether recovery codes can be made and checked (the key opens)."""
        try:
            self._key()
        except Exception as exc:  # noqa: BLE001 - reported as not ready, the caller answers 503
            logger.warning("Recovery code key unreadable: %s", type(exc).__name__)
            return False
        return True

    def _code_hash(self, user_id: str, code: str) -> str:
        # The account is in the hash, so one guessed code is checked against one account.
        message = b"code\x00" + user_id.encode() + b"\x00" + normal_code(code).encode()
        return hmac.new(self._key(), message, hashlib.sha256).hexdigest()

    def name_tag(self, name: str) -> str | None:
        """A keyed tag of a typed name for an audit entry: the same name gives the same
        tag on this server, and a copied log cannot be searched by guessing names.
        None when the key cannot be read."""
        try:
            key = self._key()
        except Exception:  # noqa: BLE001 - an audit entry never fails the request it records
            return None
        message = b"name\x00" + name.strip().casefold().encode()
        return hmac.new(key, message, hashlib.sha256).hexdigest()[:16]

    def new_recovery_codes(self, user_id: str) -> list[str]:
        codes = [_new_code() for _ in range(RECOVERY_CODES)]
        hashes = [(user_id, self._code_hash(user_id, code)) for code in codes]
        with self._lock, self._connect() as db:
            db.execute("DELETE FROM recovery WHERE user_id=?", (user_id,))
            db.executemany("INSERT INTO recovery (user_id, hash) VALUES (?, ?)", hashes)
        return codes

    def use_recovery_code(self, user_id: str, code: str) -> bool:
        hashed = self._code_hash(user_id, code)
        with self._lock, self._connect() as db:
            cursor = db.execute(
                "UPDATE recovery SET used=1 WHERE user_id=? AND hash=? AND used=0",
                (user_id, hashed),
            )
            return cursor.rowcount == 1

    def recovery_left(self, user_id: str) -> int:
        with self._connect() as db:
            row = db.execute(
                "SELECT COUNT(*) FROM recovery WHERE user_id=? AND used=0", (user_id,)
            ).fetchone()
        return int(row[0])

    # -- invites
    def new_invite(self) -> str:
        code = secrets.token_hex(16)  # 128 bits
        with self._lock, self._connect() as db:
            db.execute(
                "INSERT INTO invites (hash, expires) VALUES (?, ?)",
                (digest(code), time.time() + INVITE_TTL),
            )
        return code

    def invite_valid(self, code: str) -> bool:
        """Whether the code could be used now; nothing is spent."""
        with self._connect() as db:
            row = db.execute(
                "SELECT 1 FROM invites WHERE hash=? AND used_by IS NULL AND expires>?",
                (digest(code), time.time()),
            ).fetchone()
        return row is not None

    def use_invite(self, code: str, user_id: str = "pending") -> bool:
        with self._lock, self._connect() as db:
            cursor = db.execute(
                "UPDATE invites SET used_by=? WHERE hash=? AND used_by IS NULL AND expires>?",
                (user_id, digest(code), time.time()),
            )
            return cursor.rowcount == 1

    def invites_raw_contains(self, code: str) -> bool:
        return code.encode() in self.path.read_bytes()

    # -- email
    def set_email(self, user_id: str, address: str) -> str:
        """Keep a new, unconfirmed address and return its confirm link; every earlier
        confirm or reset link of the person ends."""
        from connectors.secrets import seal

        address = address.strip().lower()
        sealed, token = seal(address), secrets.token_hex(16)
        with self._lock, self._connect() as db:
            db.execute("DELETE FROM links WHERE user_id=?", (user_id,))
            db.execute(
                "INSERT OR REPLACE INTO emails (user_id, sealed, sha, confirmed) VALUES (?,?,?,0)",
                (user_id, sealed, digest(address)),
            )
            db.execute(
                "INSERT INTO links (hash, user_id, kind, expires, sha) VALUES (?,?,?,?,?)",
                (digest(token), user_id, "confirm", time.time() + CONFIRM_TTL, digest(address)),
            )
        return token

    def user_for_confirmed_address(self, address: str) -> str | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT user_id FROM emails WHERE sha=? AND confirmed=1",
                (digest(address.strip().lower()),),
            ).fetchone()
        return row[0] if row else None

    def address_of(self, user_id: str) -> tuple[str, bool] | None:
        from connectors.secrets import unseal

        with self._connect() as db:
            row = db.execute(
                "SELECT sealed, confirmed FROM emails WHERE user_id=?", (user_id,)
            ).fetchone()
        if not row:
            return None
        return str(unseal(row[0], default="")), bool(row[1])

    def confirm(self, token: str) -> str | None:
        """Confirm the address a confirm link was made for, once: the person it was made
        for, or None when the link is unknown, used, expired or the account holds
        another address now. Raises ``AddressTaken`` when another account confirmed
        that address first (the link is spent either way)."""
        taken = False
        with self._lock, self._connect() as db:
            row = db.execute(
                self._VALID["confirm"], (digest(token), "confirm", time.time())
            ).fetchone()
            if not row:
                return None
            db.execute("UPDATE links SET used=1 WHERE hash=?", (digest(token),))
            try:
                db.execute(
                    "UPDATE emails SET confirmed=1 WHERE user_id=? AND sha=?", (row[0], row[1])
                )
            except sqlite3.IntegrityError:
                taken = True
        if taken:
            raise AddressTaken
        return str(row[0])

    def remove_email(self, user_id: str) -> None:
        with self._lock, self._connect() as db:
            db.execute("DELETE FROM emails WHERE user_id=?", (user_id,))
            db.execute("DELETE FROM links WHERE user_id=?", (user_id,))

    # -- one-time links (128 bits, kept as SHA-256, each naming its address)
    _LINK = (
        "SELECT links.user_id, links.sha FROM links JOIN emails "
        "ON emails.user_id = links.user_id AND emails.sha = links.sha "
        "WHERE links.hash=? AND links.kind=? AND links.used=0 AND links.expires>?"
    )
    # A confirm link needs the account to hold its address still; a reset link also
    # needs that address confirmed.
    _VALID = {"confirm": _LINK, "reset": _LINK + " AND emails.confirmed=1"}

    def new_link(self, user_id: str, kind: str, ttl: float, address: str) -> str:
        token = secrets.token_hex(16)
        with self._lock, self._connect() as db:
            db.execute(
                "INSERT INTO links (hash, user_id, kind, expires, sha) VALUES (?,?,?,?,?)",
                (digest(token), user_id, kind, time.time() + ttl, digest(address.strip().lower())),
            )
        return token

    def peek_link(self, token: str, kind: str) -> str | None:
        """The user a link was made for, without spending it."""
        with self._connect() as db:
            row = db.execute(self._VALID[kind], (digest(token), kind, time.time())).fetchone()
        return str(row[0]) if row else None

    def use_link(self, token: str, kind: str) -> str | None:
        """The user the link was made for, once; None when unknown, used, expired or no
        longer for the account's address."""
        with self._lock, self._connect() as db:
            row = db.execute(self._VALID[kind], (digest(token), kind, time.time())).fetchone()
            if not row:
                return None
            db.execute("UPDATE links SET used=1 WHERE hash=?", (digest(token),))
            return str(row[0])

    def erase_user(self, user_id: str) -> None:
        with self._lock, self._connect() as db:
            for table in ("recovery", "emails", "links"):
                db.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,))  # noqa: S608 - fixed names
            db.execute("UPDATE invites SET used_by='erased' WHERE used_by=?", (user_id,))


_STORE: AccountStore | None = None


def store() -> AccountStore:
    global _STORE
    if _STORE is None:
        root = Path(os.getenv("MIZAN_DATA_DIR") or "/data/mizan")
        _STORE = AccountStore(root / "accounts.db")
    return _STORE


def codes_ready() -> bool:
    """Whether recovery codes can be made and checked: the store opens and its key
    reads. False (logged) otherwise, so the caller answers 503 instead of failing."""
    try:
        return store().codes_ready()
    except Exception as exc:  # noqa: BLE001 - reported as not ready
        logger.warning("Accounts store unavailable: %s", type(exc).__name__)
        return False


def name_tag(name: str) -> str | None:
    """The keyed audit tag of a typed name (``AccountStore.name_tag``), or None when
    the store cannot open: an audit entry never fails the request it records."""
    try:
        return store().name_tag(name)
    except Exception as exc:  # noqa: BLE001 - see the docstring
        logger.warning("Accounts store unavailable for an audit tag: %s", type(exc).__name__)
        return None
