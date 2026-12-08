"""Accounts for open sign-up: the password rule, one-time recovery codes, invite
codes, and the optional email address with its confirmation and reset links.

Everything secret is kept as a SHA-256 (codes, links) or sealed with the
connectors key (the address, plus a SHA-256 of it for lookup). Nothing here logs
a password, a code, an address or a token.
"""

from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import threading
import time
from email.message import EmailMessage
from pathlib import Path

MIN_PASSWORD_LENGTH = 10
RECOVERY_CODES = 8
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
    return code.strip().lower().replace(" ", "")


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
    message = EmailMessage()
    message["From"] = config.address
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    try:
        _deliver(config, message)
    except Exception:  # noqa: BLE001 - a mail failure is reported as "not sent", never raised
        return False
    return True


class AccountStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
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
                    expires REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0);
                """
            )

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA secure_delete=ON")
        return db

    # -- recovery codes
    def new_recovery_codes(self, user_id: str) -> list[str]:
        codes = [f"{secrets.token_hex(3)}-{secrets.token_hex(3)}" for _ in range(RECOVERY_CODES)]
        with self._lock, self._connect() as db:
            db.execute("DELETE FROM recovery WHERE user_id=?", (user_id,))
            db.executemany(
                "INSERT INTO recovery (user_id, hash) VALUES (?, ?)",
                [(user_id, digest(normal_code(code))) for code in codes],
            )
        return codes

    def use_recovery_code(self, user_id: str, code: str) -> bool:
        with self._lock, self._connect() as db:
            cursor = db.execute(
                "UPDATE recovery SET used=1 WHERE user_id=? AND hash=? AND used=0",
                (user_id, digest(normal_code(code))),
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
        from connectors.secrets import seal

        address = address.strip().lower()
        with self._lock, self._connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO emails (user_id, sealed, sha, confirmed) VALUES (?,?,?,0)",
                (user_id, seal(address), digest(address)),
            )
        return self.new_link(user_id, "confirm", CONFIRM_TTL)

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

    def confirm_email(self, user_id: str) -> None:
        with self._lock, self._connect() as db:
            db.execute("UPDATE emails SET confirmed=1 WHERE user_id=?", (user_id,))

    def remove_email(self, user_id: str) -> None:
        with self._lock, self._connect() as db:
            db.execute("DELETE FROM emails WHERE user_id=?", (user_id,))
            db.execute("DELETE FROM links WHERE user_id=?", (user_id,))

    # -- one-time links (128 bits, kept as SHA-256)
    def new_link(self, user_id: str, kind: str, ttl: float) -> str:
        token = secrets.token_hex(16)
        with self._lock, self._connect() as db:
            db.execute(
                "INSERT INTO links (hash, user_id, kind, expires) VALUES (?,?,?,?)",
                (digest(token), user_id, kind, time.time() + ttl),
            )
        return token

    def peek_link(self, token: str, kind: str) -> str | None:
        """The user a link was made for, without spending it."""
        with self._connect() as db:
            row = db.execute(
                "SELECT user_id FROM links WHERE hash=? AND kind=? AND used=0 AND expires>?",
                (digest(token), kind, time.time()),
            ).fetchone()
        return str(row[0]) if row else None

    def use_link(self, token: str, kind: str) -> str | None:
        """The user the link was made for, once; None when unknown, used or expired."""
        with self._lock, self._connect() as db:
            row = db.execute(
                "SELECT user_id FROM links WHERE hash=? AND kind=? AND used=0 AND expires>?",
                (digest(token), kind, time.time()),
            ).fetchone()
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
