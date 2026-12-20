"""
MIZAN Authentication (Amanah - أَمَانَة — Trust)
==================================================

"Indeed, Allah commands you to render trusts (Amanah) to whom they are due" — Quran 4:58

JWT-based authentication with role-based access control.

Users are persisted to a JSON store under the data directory
(``MIZAN_DATA_DIR``, default ``/data/mizan``) so accounts survive
backend restarts. Writes are atomic (temp file + rename) and guarded
by a lock; a missing or unreadable store degrades to in-memory only.
"""

import json
import logging
import os
import tempfile
import threading
import time
import uuid
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import bcrypt
import jwt

logger = logging.getLogger(__name__)

# Default persistent data directory (matches the Wali sandbox allow-list).
DEFAULT_DATA_DIR = "/data/mizan"
USERS_FILENAME = "users.json"
REVOCATIONS_FILENAME = "revocations.json"


def hash_password(password: str) -> str:
    """Hash a password with bcrypt.

    bcrypt hard-errors on inputs longer than 72 bytes (v5+); we truncate
    explicitly and document it instead of relying on silent truncation.
    Output is standard $2b$ format, compatible with hashes made by passlib.
    """
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against a $2b$ hash (same 72-byte rule as hashing)."""
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:72], password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


# Roles hierarchy
ROLES = {
    "admin": 100,
    "user": 50,
    "agent": 30,
    "viewer": 10,
    "guest": 0,
}


# Request-scoped principal roles, bound by require_auth (or the WebSocket
# handshake) for the lifetime of the request task. Default is empty:
# fail closed - code running outside an authenticated request (background
# jobs, tests, imports) holds no privileges.
_request_roles: ContextVar[tuple] = ContextVar("mizan_request_roles", default=())


def set_request_roles(roles) -> None:
    """Bind the current request principal's roles. Call once per request."""
    _request_roles.set(tuple(roles or ()))


def request_has_role(role: str) -> bool:
    """True if the current request principal holds `role` (admin implies all)."""
    roles = _request_roles.get()
    return role in roles or "admin" in roles


_request_user: ContextVar[str | None] = ContextVar("mizan_request_user", default=None)


def bind_principal(user):
    return (_request_user.set(user.user_id), _request_roles.set(tuple(user.roles)))


def reset_principal(tokens):
    _request_user.reset(tokens[0])
    _request_roles.reset(tokens[1])


def current_user_id() -> str | None:
    return _request_user.get()


@dataclass
class TokenPayload:
    """Decoded JWT token data"""

    user_id: str
    username: str
    roles: list[str]
    exp: float
    iat: float
    jti: str  # Token ID for revocation

    @property
    def is_expired(self) -> bool:
        return time.time() > self.exp

    def has_role(self, role: str) -> bool:
        if "admin" in self.roles:
            return True
        return role in self.roles

    def has_min_role(self, min_role: str) -> bool:
        """Check if user has at least the specified role level"""
        min_level = ROLES.get(min_role, 0)
        return any(ROLES.get(r, 0) >= min_level for r in self.roles)


@dataclass
class UserRecord:
    """User stored in memory/database"""

    id: str
    username: str
    password_hash: str
    roles: list[str]
    created_at: str
    api_keys: list[str]
    enabled: bool = True
    # When each API key was made (epoch seconds): a key made before the account's
    # "every token until now" moment is refused like a token (a key without a time
    # predates this record and counts as made at 0).
    api_key_times: dict[str, float] = field(default_factory=dict)


def _api_key_bearer(
    authorization: str | None, api_key: str | None
) -> tuple[str | None, str | None]:
    """An API key sent as ``Authorization: Bearer mzn_…`` (how OpenAI clients send a key)
    is read as the key it is, with the key's own checks; a JWT stays a JWT."""
    if not api_key and authorization and authorization.startswith("Bearer mzn_"):
        return None, authorization[7:]
    return authorization, api_key


class MizanAuth:
    """
    Authentication and authorization system.
    Supports JWT tokens, API keys, and WebSocket auth.

    Users persist to ``<data_dir>/users.json`` (atomic writes). Pass
    ``data_dir=None`` to use ``$MIZAN_DATA_DIR`` or ``/data/mizan``.
    """

    def __init__(self, secret_key: str, expiry_hours: int = 24, data_dir: str | None = None):
        self.secret_key = secret_key or os.urandom(32).hex()
        self.expiry_hours = expiry_hours
        self.algorithm = "HS256"

        self.data_dir = Path(data_dir or (os.getenv("MIZAN_DATA_DIR") or DEFAULT_DATA_DIR))
        self._users_file = self.data_dir / USERS_FILENAME
        self._lock = threading.Lock()

        self._users: dict[str, UserRecord] = {}
        # Revoked token ids with their expiry, and per user the time before
        # which every token is revoked ("log out everywhere"); kept on disk so
        # a restart never brings a revoked token back.
        self._revoked_tokens: dict[str, float] = {}
        self._revoked_before: dict[str, float] = {}
        self._revocations_file = self.data_dir / REVOCATIONS_FILENAME
        self._api_keys: dict[str, str] = {}  # api_key -> user_id
        # Accounts whose deletion has passed its checks: every credential of theirs is
        # refused from that moment, so nothing new is written after its store was erased.
        self._deleting: set[str] = set()

        # Load persisted users before the default-admin check so a
        # restarted server keeps its accounts.
        self._load_users()
        self._load_revocations()

        # Create default admin if no users exist
        self._ensure_default_admin()

    def _load_users(self) -> None:
        """Load users from the JSON store. Best-effort: never crash startup."""
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.warning(
                "Cannot create data dir %s (%s); using in-memory user store",
                self.data_dir,
                exc,
            )
            return

        if not self._users_file.exists():
            return

        try:
            raw = json.loads(self._users_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.warning(
                "Cannot read user store %s (%s); starting with empty user store",
                self._users_file,
                exc,
            )
            return

        if not isinstance(raw, list):
            logger.warning(
                "User store %s is malformed; starting with empty user store",
                self._users_file,
            )
            return

        for item in raw:
            try:
                user = UserRecord(
                    id=str(item["id"]),
                    username=str(item["username"]),
                    password_hash=str(item["password_hash"]),
                    roles=list(item.get("roles") or ["user"]),
                    created_at=str(item.get("created_at") or ""),
                    api_keys=list(item.get("api_keys") or []),
                    enabled=bool(item.get("enabled", True)),
                    api_key_times={
                        str(key): float(moment)
                        for key, moment in dict(item.get("api_key_times") or {}).items()
                        if isinstance(moment, int | float)
                    },
                )
            except (KeyError, TypeError, ValueError) as exc:
                logger.warning("Skipping malformed user record: %s", exc)
                continue
            self._users[user.id] = user
            for key in user.api_keys:
                self._api_keys[key] = user.id

    def _save_users(self) -> None:
        """Persist all users atomically (temp file + rename). Best-effort."""
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            payload = json.dumps([asdict(u) for u in self._users.values()], indent=2)
            fd, tmp_path = tempfile.mkstemp(dir=str(self.data_dir), prefix="users.", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(payload)
                os.replace(tmp_path, self._users_file)
            except BaseException:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise
        except OSError as exc:
            logger.warning("Cannot persist users to %s (%s)", self._users_file, exc)

    def _load_revocations(self) -> None:
        try:
            raw = json.loads(self._revocations_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        now = time.time()
        tokens = raw.get("tokens") if isinstance(raw, dict) else None
        before = raw.get("before") if isinstance(raw, dict) else None
        if isinstance(tokens, dict):
            self._revoked_tokens = {
                str(jti): float(exp)
                for jti, exp in tokens.items()
                if isinstance(exp, int | float) and exp > now
            }
        if isinstance(before, dict):
            self._revoked_before = {
                str(user): float(moment)
                for user, moment in before.items()
                if isinstance(moment, int | float)
            }

    def _save_revocations(self) -> None:
        now = time.time()
        self._revoked_tokens = {jti: exp for jti, exp in self._revoked_tokens.items() if exp > now}
        # A deleted account's line keeps refusing tokens issued before the deletion; once
        # the last of them would have expired it refuses nothing, and is dropped so no
        # file names the account any more (docs/accounts.md). A living account's line
        # stays: it also refuses API keys made before it, which never expire.
        horizon = now - self.expiry_hours * 3600
        self._revoked_before = {
            user: moment
            for user, moment in self._revoked_before.items()
            if user in self._users or moment > horizon
        }
        payload = json.dumps({"tokens": self._revoked_tokens, "before": self._revoked_before})
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(
                dir=str(self.data_dir), prefix="revocations.", suffix=".tmp"
            )
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(tmp_path, self._revocations_file)
        except OSError as exc:
            logger.warning("Cannot persist revocations to %s (%s)", self._revocations_file, exc)

    def _ensure_default_admin(self):
        """Create default admin user from environment"""
        admin_user = os.getenv("MIZAN_ADMIN_USER", "admin")
        admin_pass = os.getenv("MIZAN_ADMIN_PASS", "")

        if admin_pass and admin_user not in {u.username for u in self._users.values()}:
            self.create_user(admin_user, admin_pass, roles=["admin"])

    def create_user(
        self, username: str, password: str, roles: list[str] | None = None
    ) -> UserRecord:
        """Create a new user"""
        user_id = str(uuid.uuid4())
        user = UserRecord(
            id=user_id,
            username=username,
            password_hash=hash_password(password),
            roles=roles or ["user"],
            created_at=datetime.now(UTC).isoformat(),
            api_keys=[],
        )
        with self._lock:
            self._users[user_id] = user
            self._save_users()
        return user

    def set_password(self, user_id: str, new_password: str) -> bool:
        """Replace a person's password (the caller checked the rule and who asked)."""
        with self._lock:
            user = self._users.get(user_id)
            if user is None:
                return False
            user.password_hash = hash_password(new_password)
            self._save_users()
        return True

    def delete_user(self, user_id: str) -> bool:
        """Remove the account and its API keys, and end every token it was given."""
        with self._lock:
            user = self._users.pop(user_id, None)
            if user is None:
                return False
            for key in user.api_keys:
                self._api_keys.pop(key, None)
            for key in [k for k, owner in self._api_keys.items() if owner == user_id]:
                self._api_keys.pop(key, None)
            self._save_users()
        self.revoke_all(user_id)
        return True

    def end_api_keys(self, user_id: str) -> int:
        """End every API key of the account (after a recovery, a reset or a password
        change); how many ended."""
        with self._lock:
            user = self._users.get(user_id)
            keys = set(user.api_keys if user else []) | {
                key for key, owner in self._api_keys.items() if owner == user_id
            }
            for key in keys:
                self._api_keys.pop(key, None)
            if user is not None:
                user.api_keys, user.api_key_times = [], {}
                self._save_users()
        return len(keys)

    # -- an account being deleted
    def begin_deletion(self, user_id: str) -> None:
        self._deleting.add(user_id)

    def end_deletion(self, user_id: str) -> None:
        self._deleting.discard(user_id)

    def being_deleted(self, user_id: str) -> bool:
        return user_id in self._deleting

    def credential_owner(
        self, authorization: str | None = None, api_key: str | None = None
    ) -> str | None:
        """Whose credential this is when it is genuine, without the other checks (to
        say why it was refused)."""
        authorization, api_key = _api_key_bearer(authorization, api_key)
        if authorization and authorization.startswith("Bearer "):
            try:
                payload = jwt.decode(
                    authorization[7:], self.secret_key, algorithms=[self.algorithm]
                )
            except jwt.InvalidTokenError:
                return None
            return str(payload.get("user_id") or "") or None
        if api_key:
            return self._api_keys.get(api_key)
        return None

    def find_by_username(self, username: str) -> UserRecord | None:
        for user in self._users.values():
            if user.username == username and user.enabled:
                return user
        return None

    def authenticate(self, username: str, password: str) -> UserRecord | None:
        """Authenticate user with username and password"""
        for user in self._users.values():
            if user.username == username and user.enabled:
                if verify_password(password, user.password_hash):
                    return user
        return None

    def create_token(self, user: UserRecord) -> str:
        """Create JWT token for authenticated user"""
        now = time.time()
        payload = {
            "user_id": user.id,
            "username": user.username,
            "roles": user.roles,
            "iat": now,
            "exp": now + (self.expiry_hours * 3600),
            "jti": str(uuid.uuid4()),
        }
        return jwt.encode(payload, self.secret_key, algorithm=self.algorithm)

    def verify_token(self, token: str) -> TokenPayload | None:
        """Verify and decode JWT token"""
        try:
            payload = jwt.decode(
                token,
                self.secret_key,
                algorithms=[self.algorithm],
            )

            # Revoked by itself, or issued before the account logged out everywhere
            if payload.get("jti") in self._revoked_tokens:
                return None
            if float(payload.get("iat") or 0) < self._revoked_before.get(
                str(payload.get("user_id")), 0.0
            ):
                return None
            if str(payload.get("user_id")) in self._deleting:
                return None

            return TokenPayload(
                user_id=payload["user_id"],
                username=payload["username"],
                roles=payload["roles"],
                exp=payload["exp"],
                iat=payload["iat"],
                jti=payload["jti"],
            )
        except jwt.ExpiredSignatureError:
            return None
        except jwt.InvalidTokenError:
            return None

    def revoke_token(self, jti: str, expires: float | None = None) -> None:
        """Revoke one token until it would have expired anyway."""
        with self._lock:
            self._revoked_tokens[jti] = expires or time.time() + self.expiry_hours * 3600
            self._save_revocations()

    def revoke_all(self, user_id: str) -> None:
        """Revoke every token this account was given until now."""
        with self._lock:
            self._revoked_before[user_id] = time.time()
            self._save_revocations()

    def create_api_key(self, user_id: str) -> str | None:
        """Create an API key for a user"""
        with self._lock:
            if user_id not in self._users:
                return None

            key = f"mzn_{uuid.uuid4().hex}"
            self._api_keys[key] = user_id
            self._users[user_id].api_keys.append(key)
            self._users[user_id].api_key_times[key] = time.time()
            self._save_users()
            return key

    def verify_api_key(self, key: str) -> TokenPayload | None:
        """Verify an API key and return a token payload"""
        user_id = self._api_keys.get(key)
        if not user_id or user_id not in self._users:
            return None

        user = self._users[user_id]
        if not user.enabled or user_id in self._deleting:
            return None
        # Like a token: a key made before the account ended every session is refused.
        if user.api_key_times.get(key, 0.0) < self._revoked_before.get(user_id, 0.0):
            return None

        return TokenPayload(
            user_id=user.id,
            username=user.username,
            roles=user.roles,
            exp=time.time() + 3600,  # API keys are always valid
            iat=time.time(),
            jti=f"apikey_{key[:8]}",
        )

    def extract_token(
        self, authorization: str | None = None, api_key: str | None = None
    ) -> TokenPayload | None:
        """
        Extract and verify token from various sources.
        Supports: Bearer token, API key, query param.
        """
        authorization, api_key = _api_key_bearer(authorization, api_key)
        # Try Bearer token
        if authorization and authorization.startswith("Bearer "):
            token = authorization[7:]
            return self.verify_token(token)

        # Try API key
        if api_key:
            return self.verify_api_key(api_key)

        return None

    def get_user(self, user_id: str) -> UserRecord | None:
        return self._users.get(user_id)

    def list_users(self) -> list[dict]:
        return [
            {
                "id": u.id,
                "username": u.username,
                "roles": u.roles,
                "created_at": u.created_at,
                "enabled": u.enabled,
            }
            for u in self._users.values()
        ]
