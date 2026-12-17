"""Observability summary (Loop 11 slice 1): honest, bounded, no PII.

Scope, stated in every payload: request counts/error rate/p95 come from a
bounded in-memory ring since process start (single worker today — a restart
resets them, and the summary says so). Provider usage/cost totals aggregate
the BYO usage ledger (estimates labelled, per-user rows never exposed).
Verifier verdict counts aggregate the verifier store. Missing DBs report
``available: False`` / ``None`` — never invented zeros dressed as data.
"""

from __future__ import annotations

import json
import logging
import math
import sqlite3
import threading
from collections import deque
from pathlib import Path
from typing import Any

logger = logging.getLogger("mizan.observability")

# Fields that must never reach a log line: credentials and user content.
_DROP_KEYS = {
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "password",
    "prompt",
    "secret",
    "token",
    "x-api-key",
    "x_api_key",
}


class RequestRing:
    """Bounded ring of recent request outcomes (path, status, latency)."""

    def __init__(self, capacity: int = 1000) -> None:
        self._capacity = max(1, capacity)
        self._rows: deque[dict[str, Any]] = deque(maxlen=self._capacity)
        self._lock = threading.Lock()

    def record(self, *, path: str, status: int, latency_ms: float, request_id: str) -> None:
        with self._lock:
            self._rows.append(
                {
                    "path": path,
                    "status": int(status),
                    "latency_ms": float(latency_ms),
                    "request_id": request_id,
                }
            )

    def summary(self) -> dict[str, Any]:
        with self._lock:
            rows = list(self._rows)
        total = len(rows)
        errors = sum(1 for r in rows if r["status"] >= 500)
        p95 = None
        if rows:
            latencies = sorted(r["latency_ms"] for r in rows)
            index = min(total - 1, math.ceil(0.95 * total) - 1)
            p95 = round(latencies[index], 3)
        return {
            "scope": "in_memory_ring_since_process_start",
            "capacity": self._capacity,
            "requests": total,
            "errors": errors,
            "error_rate": round(errors / total, 6) if total else None,
            "p95_latency_ms": p95,
        }


# One ring per process; the middleware in api.main records into it.
RING = RequestRing()


def log_event(event: str, *, request_id: str, **fields: Any) -> None:
    """One structured JSON log line; secret/content fields are dropped."""
    payload: dict[str, Any] = {"event": event, "requestId": request_id}
    for key, value in fields.items():
        if key.lower() in _DROP_KEYS:
            continue
        payload[key] = value
    logger.info(json.dumps(payload, sort_keys=True, default=str))


def _provider_usage(db_path: Path) -> dict[str, Any]:
    if not db_path.exists():
        return {"available": False}
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
        try:
            total = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(input_tokens),0),"
                " COALESCE(SUM(output_tokens),0),"
                " COALESCE(SUM(estimated_cost_usd),0) FROM usage_ledger"
            ).fetchone()
            by_provider = conn.execute(
                "SELECT provider, COUNT(*), COALESCE(SUM(input_tokens),0),"
                " COALESCE(SUM(output_tokens),0),"
                " COALESCE(SUM(estimated_cost_usd),0) FROM usage_ledger"
                " GROUP BY provider ORDER BY provider"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return {"available": False}
    return {
        "available": True,
        "calls": int(total[0]),
        "input_tokens": int(total[1]),
        "output_tokens": int(total[2]),
        "estimated_cost_usd": round(float(total[3]), 6),
        "cost_estimated": True,
        "by_provider": [
            {
                "provider": row[0],
                "calls": int(row[1]),
                "input_tokens": int(row[2]),
                "output_tokens": int(row[3]),
                "estimated_cost_usd": round(float(row[4]), 6),
            }
            for row in by_provider
        ],
    }


def _verdict_counts(db_path: Path) -> dict[str, int] | None:
    if not db_path.exists():
        return None
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
        try:
            rows = conn.execute("SELECT verdict_json FROM verifier_verdicts").fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return None
    counts: dict[str, int] = {}
    for (raw,) in rows:
        try:
            status = json.loads(raw).get("status")
        except (ValueError, AttributeError):
            status = None
        key = status if isinstance(status, str) and status else "unparseable"
        counts[key] = counts.get(key, 0) + 1
    return counts


def build_summary(
    *,
    ring: RequestRing,
    byo_db_path: str | Path,
    verifier_db_path: str | Path,
) -> dict[str, Any]:
    """Aggregate summary. Aggregates only — no user ids, prompts, or keys."""
    return {
        "requests": ring.summary(),
        "provider_usage": _provider_usage(Path(byo_db_path)),
        "verifier_verdicts": _verdict_counts(Path(verifier_db_path)),
    }
