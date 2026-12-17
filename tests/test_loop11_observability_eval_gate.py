"""Acceptance tests: Loop 11 slice 1 — eval gate + observability.

Written before the implementation. Contract:
1. Eval gate runs sealed mini-eval/verifier suites, fails below threshold,
   and a negative control (deliberately broken fixture) proves it can go red.
2. Observability summary: request counts, error rate, p95 latency from a
   bounded in-memory ring; provider usage/cost totals from the usage ledger;
   verifier verdict counts. Auth-gated (admin), no PII/secrets in output.
3. Structured JSON log line for chat/verifier events carrying requestId,
   with secret-shaped fields dropped.
"""

import json
import logging
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).parent.parent


# --- 1. eval gate -----------------------------------------------------------


def test_gate_evaluate_threshold():
    sys.path.insert(0, str(ROOT / "scripts"))
    from eval_gate import evaluate

    assert evaluate({"a": True, "b": True}, threshold=1.0)["passed"] is True
    red = evaluate({"a": True, "b": False}, threshold=1.0)
    assert red["passed"] is False
    assert red["score"] == 0.5
    assert evaluate({}, threshold=1.0)["passed"] is False  # no suites != green


def test_gate_negative_control_broken_fixture_goes_red(tmp_path):
    broken = tmp_path / "test_broken_fixture.py"
    broken.write_text("def test_deliberately_broken():\n    assert False, 'negative control'\n")
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "eval_gate.py"), "--suite", str(broken)],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert "FAIL" in proc.stdout


def test_gate_negative_control_mode_proves_red():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "eval_gate.py"), "--negative-control"],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "negative control" in proc.stdout.lower()


def test_gate_good_suite_goes_green(tmp_path):
    good = tmp_path / "test_good_fixture.py"
    good.write_text("def test_ok():\n    assert 1 + 1 == 2\n")
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "eval_gate.py"), "--suite", str(good)],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


# --- 2. observability ring + summary ---------------------------------------


def test_ring_summary_counts_error_rate_p95_bounded():
    from observability import RequestRing

    ring = RequestRing(capacity=5)
    for i in range(10):
        ring.record(
            path="/api/chat/stream",
            status=500 if i == 9 else 200,
            latency_ms=float(i * 10),
            request_id=f"r{i}",
        )
    summary = ring.summary()
    assert summary["requests"] == 5  # bounded ring, oldest evicted
    assert summary["errors"] == 1
    assert summary["error_rate"] == pytest.approx(0.2)
    assert summary["p95_latency_ms"] >= 80
    assert summary["scope"] == "in_memory_ring_since_process_start"


def test_ring_empty_summary_is_honest_zero():
    from observability import RequestRing

    summary = RequestRing().summary()
    assert summary["requests"] == 0
    assert summary["error_rate"] is None
    assert summary["p95_latency_ms"] is None


def _seed_dbs(tmp_path):
    byo = tmp_path / "byo.db"
    conn = sqlite3.connect(byo)
    conn.execute(
        "CREATE TABLE usage_ledger (id INTEGER PRIMARY KEY, user_id TEXT, provider TEXT,"
        " model TEXT, input_tokens INT, output_tokens INT, estimated_cost_usd REAL,"
        " price_source TEXT, created_at TEXT, status TEXT, tokens_estimated INT)"
    )
    conn.executemany(
        "INSERT INTO usage_ledger VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [
            (
                1,
                "secret-user-id",
                "openai",
                "gpt-x",
                100,
                50,
                0.01,
                "est",
                "2026-12-17",
                "completed",
                0,
            ),
            (2, "other-user", "openai", "gpt-x", 200, 50, 0.02, "est", "2026-12-17", "failed", 0),
            (
                3,
                "secret-user-id",
                "anthropic",
                "claude-y",
                10,
                5,
                None,
                "est",
                "2026-12-17",
                "completed",
                1,
            ),
        ],
    )
    conn.commit()
    conn.close()
    ver = tmp_path / "verifier.db"
    conn = sqlite3.connect(ver)
    conn.execute(
        "CREATE TABLE verifier_verdicts (verdict_id TEXT PRIMARY KEY, claim_id TEXT,"
        " run_id TEXT, verdict_json TEXT)"
    )
    conn.executemany(
        "INSERT INTO verifier_verdicts VALUES (?,?,?,?)",
        [
            ("v1", "c1", "run1", json.dumps({"status": "pass"})),
            ("v2", "c2", "run1", json.dumps({"status": "fail"})),
            ("v3", "c3", "run1", json.dumps({"status": "pass"})),
            ("v4", "c4", "run1", "not-json"),
        ],
    )
    conn.commit()
    conn.close()
    return byo, ver


def test_build_summary_totals_no_pii(tmp_path):
    from observability import RequestRing, build_summary

    byo, ver = _seed_dbs(tmp_path)
    ring = RequestRing()
    ring.record(path="/api/verifier/demo", status=200, latency_ms=12.0, request_id="r1")
    summary = build_summary(ring=ring, byo_db_path=byo, verifier_db_path=ver)
    assert summary["provider_usage"]["calls"] == 3
    assert summary["provider_usage"]["input_tokens"] == 310
    assert summary["provider_usage"]["estimated_cost_usd"] == pytest.approx(0.03)
    assert summary["provider_usage"]["cost_estimated"] is True
    by_provider = {p["provider"]: p for p in summary["provider_usage"]["by_provider"]}
    assert by_provider["openai"]["calls"] == 2
    assert summary["verifier_verdicts"] == {"pass": 2, "fail": 1, "unparseable": 1}
    blob = json.dumps(summary)
    assert "secret-user-id" not in blob and "other-user" not in blob


def test_build_summary_missing_dbs_honest(tmp_path):
    from observability import RequestRing, build_summary

    summary = build_summary(
        ring=RequestRing(),
        byo_db_path=tmp_path / "nope.db",
        verifier_db_path=tmp_path / "nope2.db",
    )
    assert summary["provider_usage"]["available"] is False
    assert summary["verifier_verdicts"] is None


def test_summary_endpoint_auth_gated(tmp_path):
    from api.observability import get_summary, require_admin, router
    from security.auth import TokenPayload

    byo, ver = _seed_dbs(tmp_path)
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/api/observability/summary").status_code == 401

    def user(roles):
        return TokenPayload(user_id="u1", username="u", roles=roles, exp=9e18, iat=0, jti="j")

    from observability import RequestRing, build_summary

    app.dependency_overrides[get_summary] = lambda: build_summary(
        ring=RequestRing(), byo_db_path=byo, verifier_db_path=ver
    )
    app.dependency_overrides[require_admin] = lambda: user(["user"])
    assert client.get("/api/observability/summary").status_code == 403
    app.dependency_overrides[require_admin] = lambda: user(["admin"])
    resp = client.get("/api/observability/summary")
    assert resp.status_code == 200
    assert "secret-user-id" not in resp.text


# --- 3. structured log line --------------------------------------------------


def test_structured_log_line_request_id_and_secret_drop(caplog):
    from observability import log_event

    with caplog.at_level(logging.INFO, logger="mizan.observability"):
        log_event(
            "chat_stream_completed",
            request_id="req-123",
            status=200,
            latency_ms=42.0,
            api_key="sk-should-never-appear",
            authorization="Bearer nope",
            prompt="private user words",
        )
    line = caplog.records[-1].getMessage()
    payload = json.loads(line)
    assert payload["event"] == "chat_stream_completed"
    assert payload["requestId"] == "req-123"
    assert payload["status"] == 200
    assert "sk-should-never-appear" not in line
    assert "private user words" not in line
    assert "api_key" not in payload and "prompt" not in payload
