"""Per-user BYO provider keys (encrypted at rest) + cost caps + usage ledger.

Loop 4 slice 1. Security contract:
- Keys are sealed with Fernet (MultiFernet for rotation, same pattern as
  connectors/secrets.py) under a master key that MUST come from the
  ``MIZAN_BYO_MASTER_KEY`` env var (comma-separated, first encrypts).
  Unlike connector secrets there is no auto-created key file: a missing
  or invalid master key fails closed with :class:`MasterKeyMissing`, so
  user keys are never stored under a key nobody chose.
- Plaintext leaves this module only through ``get_key`` /
  ``resolve_provider_key`` (internal provider construction). API layers
  get masked last-4 metadata only. Keys are never logged.
- Cost caps are alert-only by default (Juber's standing rule: warn at
  80%/100%, never auto-terminate). Blocking happens only when the user
  explicitly set ``hard_cap=True``.
- Costs are estimates from ``api.prices`` and are labelled as such with
  their source; an unlisted model records ``estimated_cost_usd=None``
  rather than an invented number.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from api.prices import estimate_cost

MASTER_KEY_ENV = "MIZAN_BYO_MASTER_KEY"
PRICE_SOURCE = "estimate: api.prices table (list prices checked 2026-10-26)"

# Providers a user may bring a key for, with their server-env fallback names
# (mirrors backend/providers.py env reading).
PROVIDER_ENV_KEYS: dict[str, tuple[str, ...]] = {
    "anthropic": ("ANTHROPIC_API_KEY",),
    "openai": ("OPENAI_API_KEY",),
    "openrouter": ("OPENROUTER_API_KEY",),
    "xai": ("XAI_API_KEY",),
    "meta": ("META_API_KEY", "MODEL_API_KEY"),
    "gemini": ("GEMINI_API_KEY",),
    # Paid TTS (Loop 12): a normal user spends their own key, server key admin-only.
    "elevenlabs": ("ELEVENLABS_API_KEY",),
}


class MasterKeyMissing(RuntimeError):
    """BYO master key env var missing/invalid: storage fails closed."""


class NoProviderKey(RuntimeError):
    """Neither a user BYO key nor a server env key exists for a provider."""


@dataclass(frozen=True)
class ResolvedKey:
    provider: str
    source: str  # "user" | "server"
    key: str


def default_db_path() -> Path:
    explicit = os.getenv("MIZAN_BYO_DB")
    if explicit:
        return Path(explicit)
    return Path(os.getenv("MIZAN_DATA_DIR", "data")) / "byo.db"


def _now_iso(now: str | None) -> str:
    return now or datetime.now(UTC).isoformat()


def forecast_cost(model: str, input_tokens: int, output_tokens: int) -> dict:
    """Pre-run cost forecast. Estimate-labelled; unknown model = None."""
    est = estimate_cost(model, int(input_tokens), int(output_tokens))
    return {
        "model": model,
        "input_tokens": int(input_tokens),
        "output_tokens": int(output_tokens),
        "estimated_cost_usd": est,
        "cost_estimated": True,
        "price_source": PRICE_SOURCE,
    }


_SCHEMA = """
CREATE TABLE IF NOT EXISTS byo_keys (
    user_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    sealed TEXT NOT NULL,
    last4 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, provider)
);
CREATE TABLE IF NOT EXISTS cost_caps (
    user_id TEXT PRIMARY KEY,
    daily_usd REAL,
    monthly_usd REAL,
    hard_cap INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS usage_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    estimated_cost_usd REAL,
    price_source TEXT NOT NULL,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed',
    tokens_estimated INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_usage_user_time ON usage_ledger(user_id, created_at);
"""


class ByoStore:
    def __init__(self, db_path: str | Path | None = None):
        self.db_path = Path(db_path) if db_path else default_db_path()
        self._lock = threading.Lock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            # Loop 5: stream outcomes on pre-existing ledgers.
            cols = {r[1] for r in conn.execute("PRAGMA table_info(usage_ledger)")}
            if "status" not in cols:
                conn.execute(
                    "ALTER TABLE usage_ledger ADD COLUMN status TEXT NOT NULL DEFAULT 'completed'"
                )
            if "tokens_estimated" not in cols:
                conn.execute(
                    "ALTER TABLE usage_ledger ADD COLUMN tokens_estimated "
                    "INTEGER NOT NULL DEFAULT 0"
                )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        return conn

    # -- encryption ------------------------------------------------------
    def _fernet(self) -> MultiFernet:
        configured = os.getenv(MASTER_KEY_ENV, "").strip()
        if not configured:
            raise MasterKeyMissing(
                f"{MASTER_KEY_ENV} is not set: BYO key storage is disabled "
                "(fail-closed). Set it to a Fernet key to enable BYO keys."
            )
        try:
            keys = [Fernet(k.strip().encode()) for k in configured.split(",") if k.strip()]
        except (ValueError, TypeError) as exc:
            raise MasterKeyMissing(f"{MASTER_KEY_ENV} holds an invalid Fernet key") from exc
        if not keys:
            raise MasterKeyMissing(f"{MASTER_KEY_ENV} is set but holds no key")
        return MultiFernet(keys)

    @staticmethod
    def _check_provider(provider: str) -> str:
        provider = (provider or "").strip().lower()
        if provider not in PROVIDER_ENV_KEYS:
            raise ValueError(
                f"unknown provider {provider!r}; expected one of {sorted(PROVIDER_ENV_KEYS)}"
            )
        return provider

    # -- keys ------------------------------------------------------------
    def put_key(self, user_id: str, provider: str, api_key: str) -> dict:
        provider = self._check_provider(provider)
        api_key = (api_key or "").strip()
        if len(api_key) < 8:
            raise ValueError("api_key looks too short")
        sealed = self._fernet().encrypt(api_key.encode()).decode()
        now = _now_iso(None)
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO byo_keys VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(user_id, provider) DO UPDATE SET "
                "sealed=excluded.sealed, last4=excluded.last4, updated_at=excluded.updated_at",
                (user_id, provider, sealed, api_key[-4:], now, now),
            )
        return {"provider": provider, "masked": f"…{api_key[-4:]}", "updated_at": now}

    def list_keys(self, user_id: str) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT provider, last4, created_at, updated_at FROM byo_keys "
                "WHERE user_id=? ORDER BY provider",
                (user_id,),
            ).fetchall()
        return [
            {
                "provider": r["provider"],
                "masked": f"…{r['last4']}",
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    def get_key(self, user_id: str, provider: str) -> str | None:
        """Internal only: plaintext for provider construction. Never log/return via API."""
        provider = self._check_provider(provider)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT sealed FROM byo_keys WHERE user_id=? AND provider=?",
                (user_id, provider),
            ).fetchone()
        if row is None:
            return None
        try:
            return self._fernet().decrypt(row["sealed"].encode()).decode()
        except InvalidToken as exc:
            raise MasterKeyMissing(
                "stored BYO key cannot be decrypted: master key changed or was lost"
            ) from exc

    def delete_key(self, user_id: str, provider: str) -> bool:
        provider = self._check_provider(provider)
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM byo_keys WHERE user_id=? AND provider=?", (user_id, provider)
            )
        return cur.rowcount > 0

    # -- caps + ledger -----------------------------------------------------
    def set_caps(
        self,
        user_id: str,
        *,
        daily_usd: float | None,
        monthly_usd: float | None,
        hard_cap: bool = False,
    ) -> dict:
        for name, value in (("daily_usd", daily_usd), ("monthly_usd", monthly_usd)):
            if value is not None and value < 0:
                raise ValueError(f"{name} must be >= 0 or null")
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO cost_caps VALUES (?,?,?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET daily_usd=excluded.daily_usd, "
                "monthly_usd=excluded.monthly_usd, hard_cap=excluded.hard_cap",
                (user_id, daily_usd, monthly_usd, int(bool(hard_cap))),
            )
        return self.get_caps(user_id)

    def get_caps(self, user_id: str) -> dict:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT daily_usd, monthly_usd, hard_cap FROM cost_caps WHERE user_id=?",
                (user_id,),
            ).fetchone()
        if row is None:
            return {"daily_usd": None, "monthly_usd": None, "hard_cap": False}
        return {
            "daily_usd": row["daily_usd"],
            "monthly_usd": row["monthly_usd"],
            "hard_cap": bool(row["hard_cap"]),
        }

    def record_usage(
        self,
        user_id: str,
        provider: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        *,
        now: str | None = None,
        status: str = "completed",
        tokens_estimated: bool = False,
    ) -> dict:
        provider = self._check_provider(provider)
        if status not in ("completed", "cancelled", "error", "timeout", "partial"):
            raise ValueError(f"unknown usage status {status!r}")
        est = estimate_cost(model, int(input_tokens), int(output_tokens))
        created = _now_iso(now)
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO usage_ledger (user_id, provider, model, input_tokens, "
                "output_tokens, estimated_cost_usd, price_source, created_at, "
                "status, tokens_estimated) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    user_id,
                    provider,
                    model,
                    int(input_tokens),
                    int(output_tokens),
                    est,
                    PRICE_SOURCE,
                    created,
                    status,
                    int(bool(tokens_estimated)),
                ),
            )
            entry_id = cur.lastrowid
        return {
            "id": entry_id,
            "provider": provider,
            "model": model,
            "input_tokens": int(input_tokens),
            "output_tokens": int(output_tokens),
            "estimated_cost_usd": est,
            "cost_estimated": True,
            "price_source": PRICE_SOURCE,
            "created_at": created,
            "status": status,
            "tokens_estimated": bool(tokens_estimated),
        }

    def list_usage(self, user_id: str, *, limit: int = 100) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM usage_ledger WHERE user_id=? ORDER BY id DESC LIMIT ?",
                (user_id, max(1, min(limit, 1000))),
            ).fetchall()
        return [
            {
                **dict(r),
                "cost_estimated": True,
                "tokens_estimated": bool(dict(r).get("tokens_estimated")),
            }
            for r in rows
        ]

    def _spent(self, user_id: str, prefix: str) -> float:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(estimated_cost_usd),0) AS total FROM usage_ledger "
                "WHERE user_id=? AND created_at LIKE ?",
                (user_id, f"{prefix}%"),
            ).fetchone()
        return round(float(row["total"]), 6)

    @staticmethod
    def _window(cap: float | None, spent: float) -> dict:
        if cap is None:
            return {"cap_usd": None, "spent_usd": spent, "alert": "none"}
        ratio = (spent / cap) if cap > 0 else (float("inf") if spent > 0 else 0.0)
        alert = "exceeded_100" if ratio >= 1.0 else "warning_80" if ratio >= 0.8 else "ok"
        return {"cap_usd": cap, "spent_usd": spent, "alert": alert}

    def cap_status(self, user_id: str, *, now: str | None = None) -> dict:
        caps = self.get_caps(user_id)
        stamp = _now_iso(now)
        return {
            "hard_cap": caps["hard_cap"],
            "daily": self._window(caps["daily_usd"], self._spent(user_id, stamp[:10])),
            "monthly": self._window(caps["monthly_usd"], self._spent(user_id, stamp[:7])),
            "cost_estimated": True,
            "price_source": PRICE_SOURCE,
        }

    def check_before_run(
        self, user_id: str, forecast_usd: float | None, *, now: str | None = None
    ) -> dict:
        """Alert-only unless hard_cap: allowed stays True, alert reports state."""
        status = self.cap_status(user_id, now=now)
        alerts = [status[w]["alert"] for w in ("daily", "monthly")]
        alert = (
            "exceeded_100"
            if "exceeded_100" in alerts
            else "warning_80"
            if "warning_80" in alerts
            else "ok"
            if "ok" in alerts
            else "none"
        )
        forecast = float(forecast_usd or 0.0)
        projected_exceeded = any(
            status[w]["cap_usd"] is not None
            and status[w]["spent_usd"] + forecast > status[w]["cap_usd"]
            for w in ("daily", "monthly")
        )
        if status["hard_cap"] and (alert == "exceeded_100" or projected_exceeded):
            return {
                "allowed": False,
                "alert": "exceeded_100",
                "reason": "hard cap reached (user-set); run blocked before spending",
                "status": status,
            }
        return {
            "allowed": True,
            "alert": alert,
            "reason": "alert-only cap: warning shown, run not blocked"
            if alert in ("warning_80", "exceeded_100")
            else "within caps",
            "status": status,
        }


def resolve_provider_key(store: ByoStore, user_id: str, provider: str) -> ResolvedKey:
    """User BYO key > server env > honest NoProviderKey. Never fabricates."""
    provider = ByoStore._check_provider(provider)
    user_key = store.get_key(user_id, provider)
    if user_key:
        return ResolvedKey(provider=provider, source="user", key=user_key)
    for env_name in PROVIDER_ENV_KEYS[provider]:
        value = os.getenv(env_name, "").strip()
        if value:
            return ResolvedKey(provider=provider, source="server", key=value)
    raise NoProviderKey(
        f"no provider key for {provider}: add your own key (BYO) or set "
        f"{' / '.join(PROVIDER_ENV_KEYS[provider])} on the server"
    )
