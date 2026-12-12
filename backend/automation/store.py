"""
Qadr's store: scheduled jobs and webhook triggers that outlive a restart
=========================================================================

One SQLite file, ``$MIZAN_DATA_DIR/automation.db``, with a row per job and per
trigger. Every row names its ``owner_id``, the person it runs for; a row
without one (written before rows had owners) is loaded switched off by its
manager, never run as somebody else.

A trigger's signing secret is sealed with the data key every other stored
secret uses (``connectors.secrets``), so the file alone never gives it away.
A trigger whose secret cannot be sealed is not written at all: a signed
trigger must never come back from disk unsigned.

When the data directory cannot be written the store is ``available = False``:
jobs and triggers then live in memory only until the next restart, a warning
says so once, and nothing else fails because of it.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger("mizan.automation.store")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, owner_id TEXT, name TEXT NOT NULL, cron TEXT NOT NULL,
    task TEXT NOT NULL, agent_id TEXT, enabled INTEGER NOT NULL, note TEXT,
    last_run TEXT, run_count INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
    workspace_id TEXT, fresh_copy INTEGER NOT NULL DEFAULT 0, tz TEXT, due TEXT);
CREATE TABLE IF NOT EXISTS triggers (
    id TEXT PRIMARY KEY, owner_id TEXT, name TEXT NOT NULL, task_template TEXT NOT NULL,
    agent_id TEXT, enabled INTEGER NOT NULL, note TEXT, signed INTEGER NOT NULL,
    secret TEXT NOT NULL DEFAULT '', last_triggered TEXT,
    trigger_count INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS job_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL, owner_id TEXT, at TEXT NOT NULL,
    outcome TEXT NOT NULL, detail TEXT, chat_id TEXT, run_record TEXT, agent TEXT, note TEXT,
    chat_erased INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_job_runs_job ON job_runs(job_id, id);
"""

# Columns added after the first schema: a database written before them gains them
# when it is opened (each statement written out in full).
_MIGRATIONS = {
    "jobs": (
        ("workspace_id", "ALTER TABLE jobs ADD COLUMN workspace_id TEXT"),
        ("fresh_copy", "ALTER TABLE jobs ADD COLUMN fresh_copy INTEGER NOT NULL DEFAULT 0"),
        ("tz", "ALTER TABLE jobs ADD COLUMN tz TEXT"),
        ("due", "ALTER TABLE jobs ADD COLUMN due TEXT"),
    ),
    "job_runs": (
        (
            "chat_erased",
            "ALTER TABLE job_runs ADD COLUMN chat_erased INTEGER NOT NULL DEFAULT 0",
        ),
    ),
}
_TABLE_INFO = {"jobs": "PRAGMA table_info(jobs)", "job_runs": "PRAGMA table_info(job_runs)"}

# Written out in full: no part of any statement is built from a value.
_SQL = {
    "jobs": {
        "select": "SELECT * FROM jobs ORDER BY created_at",
        "delete": "DELETE FROM jobs WHERE id = ?",
        "upsert": (
            "INSERT INTO jobs (id, owner_id, name, cron, task, agent_id, enabled, note, "
            "last_run, run_count, created_at, workspace_id, fresh_copy, tz, due) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET owner_id = excluded.owner_id, "
            "name = excluded.name, cron = excluded.cron, task = excluded.task, "
            "agent_id = excluded.agent_id, enabled = excluded.enabled, note = excluded.note, "
            "last_run = excluded.last_run, run_count = excluded.run_count, "
            "workspace_id = excluded.workspace_id, fresh_copy = excluded.fresh_copy, "
            "tz = excluded.tz, due = excluded.due"
        ),
    },
    "triggers": {
        "select": "SELECT * FROM triggers ORDER BY created_at",
        "delete": "DELETE FROM triggers WHERE id = ?",
        "upsert": (
            "INSERT INTO triggers (id, owner_id, name, task_template, agent_id, enabled, note, "
            "signed, secret, last_triggered, trigger_count, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET owner_id = excluded.owner_id, "
            "name = excluded.name, task_template = excluded.task_template, "
            "agent_id = excluded.agent_id, enabled = excluded.enabled, note = excluded.note, "
            "signed = excluded.signed, secret = excluded.secret, "
            "last_triggered = excluded.last_triggered, trigger_count = excluded.trigger_count"
        ),
    },
}
# A job's run history: the last few runs only (written out in full, as above).
_RUNS_SQL = {
    "insert": (
        "INSERT INTO job_runs (job_id, owner_id, at, outcome, detail, chat_id, run_record, "
        "agent, note, chat_erased) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    ),
    # Newest first by when each run was due (a long run ends after the skips it caused).
    "trim": (
        "DELETE FROM job_runs WHERE job_id = ? AND id NOT IN "
        "(SELECT id FROM job_runs WHERE job_id = ? ORDER BY at DESC, id DESC LIMIT ?)"
    ),
    "select": (
        "SELECT job_id, owner_id, at, outcome, detail, chat_id, run_record, agent, note, "
        "chat_erased FROM job_runs WHERE job_id = ? ORDER BY at DESC, id DESC LIMIT ?"
    ),
    "delete": "DELETE FROM job_runs WHERE job_id = ?",
    "erase_chat": (
        "UPDATE job_runs SET chat_id = NULL, chat_erased = 1 WHERE owner_id = ? AND chat_id = ?"
    ),
}
_RUN_COLUMNS = (
    "job_id", "owner_id", "at", "outcome", "detail", "chat_id", "run_record", "agent", "note",
    "chat_erased",
)  # fmt: skip
_COLUMNS = {
    "jobs": (
        "id", "owner_id", "name", "cron", "task", "agent_id", "enabled", "note", "last_run",
        "run_count", "created_at", "workspace_id", "fresh_copy", "tz", "due",
    ),
    "triggers": (
        "id", "owner_id", "name", "task_template", "agent_id", "enabled", "note", "signed",
        "secret", "last_triggered", "trigger_count", "created_at",
    ),
}  # fmt: skip


class AutomationStore:
    """Jobs and triggers by id; every write is an upsert of the whole row."""

    def __init__(self, path: str | None = None):
        directory = Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan"))
        self.path = path or str(directory / "automation.db")
        self._lock = threading.Lock()
        self.available = True
        try:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as conn:
                conn.executescript(_SCHEMA)
                self._migrate(conn)
        except (OSError, sqlite3.Error) as error:
            self.available = False
            logger.warning(
                "Automation store %s cannot be written (%s): scheduled jobs and webhook "
                "triggers are kept in memory only and are lost on restart",
                self.path,
                error,
            )

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        for table, columns in _MIGRATIONS.items():
            have = {row[1] for row in conn.execute(_TABLE_INFO[table])}
            for name, statement in columns:
                if name not in have:
                    conn.execute(statement)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        # A freed row is overwritten with zeros, so deleted words leave no copy in the file.
        conn.execute("PRAGMA secure_delete = ON")
        return conn

    def _rows(self, table: str) -> list[dict]:
        if not self.available:
            return []
        try:
            with self._lock, self._connect() as conn:
                rows = conn.execute(_SQL[table]["select"]).fetchall()
        except (OSError, sqlite3.Error) as error:
            logger.warning("Automation store could not be read (%s): starting empty", error)
            return []
        return [dict(row) for row in rows]

    def _upsert(self, table: str, row: dict) -> bool:
        if not self.available:
            return False
        try:
            with self._lock, self._connect() as conn:
                conn.execute(
                    _SQL[table]["upsert"], tuple(row.get(name) for name in _COLUMNS[table])
                )
        except (OSError, sqlite3.Error) as error:
            logger.warning("Automation store could not save %s (%s)", table, error)
            return False
        return True

    def _delete(self, table: str, row_id: str) -> bool:
        if not self.available:
            return False
        try:
            with self._lock, self._connect() as conn:
                conn.execute(_SQL[table]["delete"], (row_id,))
        except (OSError, sqlite3.Error) as error:
            logger.warning("Automation store could not delete from %s (%s)", table, error)
            return False
        return True

    # ── jobs ──────────────────────────────────────────────────────────────

    def jobs(self) -> list[dict]:
        return [
            {
                **row,
                "enabled": bool(row["enabled"]),
                "fresh_copy": bool(row.get("fresh_copy")),
            }
            for row in self._rows("jobs")
        ]

    def save_job(self, row: dict) -> bool:
        return self._upsert(
            "jobs",
            {
                **row,
                "enabled": int(bool(row["enabled"])),
                "fresh_copy": int(bool(row.get("fresh_copy"))),
            },
        )

    def delete_job(self, job_id: str) -> bool:
        removed = self._delete("jobs", job_id)
        if removed:
            self._write(_RUNS_SQL["delete"], (job_id,))
        return removed

    # ── run history ───────────────────────────────────────────────────────

    def _write(self, sql: str, params: tuple) -> bool:
        if not self.available:
            return False
        try:
            with self._lock, self._connect() as conn:
                conn.execute(sql, params)
        except (OSError, sqlite3.Error) as error:
            logger.warning("Automation store could not record a run (%s)", error)
            return False
        return True

    def add_run(self, run: dict, keep: int) -> bool:
        """Record one run of a job and keep only its last ``keep``."""
        if not self.available:
            return False
        try:
            with self._lock, self._connect() as conn:
                row = {**run, "chat_erased": int(bool(run.get("chat_erased")))}
                conn.execute(_RUNS_SQL["insert"], tuple(row.get(name) for name in _RUN_COLUMNS))
                conn.execute(_RUNS_SQL["trim"], (run["job_id"], run["job_id"], keep))
        except (OSError, sqlite3.Error) as error:
            logger.warning("Automation store could not record a run (%s)", error)
            return False
        return True

    def runs(self, job_id: str, limit: int) -> list[dict]:
        """A job's last runs, newest first."""
        if not self.available:
            return []
        try:
            with self._lock, self._connect() as conn:
                rows = conn.execute(_RUNS_SQL["select"], (job_id, limit)).fetchall()
        except (OSError, sqlite3.Error) as error:
            logger.warning("Automation store could not read a job's runs (%s)", error)
            return []
        return [{**dict(row), "chat_erased": bool(row["chat_erased"])} for row in rows]

    def erase_chat(self, owner_id: str, chat_id: str) -> bool:
        """The owner's runs kept in ``chat_id``, which they erased: they point nowhere
        now and say the chat was erased."""
        return self._write(_RUNS_SQL["erase_chat"], (owner_id, chat_id))

    # ── triggers ──────────────────────────────────────────────────────────

    def triggers(self) -> list[dict]:
        """Each trigger with its secret opened (``None`` when no key opens it)."""
        from connectors.secrets import unseal

        found = []
        for row in self._rows("triggers"):
            sealed = row.pop("secret") or ""
            secret: Any = None
            if sealed:
                try:
                    secret = unseal(sealed)
                except (OSError, RuntimeError) as error:
                    logger.warning("A webhook secret could not be opened (%s)", error)
            found.append(
                {
                    **row,
                    "enabled": bool(row["enabled"]),
                    "signed": bool(row["signed"]),
                    "secret": secret if isinstance(secret, str) and secret else None,
                    # Kept as it is, so a key restored later still opens it.
                    "sealed": sealed,
                }
            )
        return found

    def save_trigger(self, row: dict) -> bool:
        if not self.available:
            return False
        from connectors.secrets import seal

        secret = row.get("secret")
        try:
            # A secret no key opens now is written back exactly as it was read.
            sealed = seal(secret) if secret else str(row.get("sealed") or "")
        except (OSError, RuntimeError) as error:
            # Never write a signed trigger without its secret: it would load unsigned.
            logger.warning("A webhook secret could not be sealed (%s): kept in memory only", error)
            return False
        stored = {
            **row,
            "enabled": int(bool(row["enabled"])),
            "signed": int(bool(row["signed"])),
            "secret": sealed,
        }
        return self._upsert("triggers", stored)

    def delete_trigger(self, trigger_id: str) -> bool:
        return self._delete("triggers", trigger_id)


_STORES: dict[str, AutomationStore] = {}


def default_store() -> AutomationStore:
    """The store under ``$MIZAN_DATA_DIR`` (one per path, so tests can move it)."""
    path = str(Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "automation.db")
    if path not in _STORES:
        _STORES[path] = AutomationStore(path)
    return _STORES[path]
