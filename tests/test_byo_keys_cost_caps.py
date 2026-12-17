"""Acceptance tests: BYO-key storage + cost caps (Loop 4 slice 1).

Written before the implementation. Contract:
1. Per-user provider keys encrypted at rest (Fernet, master key from env,
   missing master key = fail-closed), API returns masked last-4 only,
   key never logged, owner-scoped CRUD, delete works.
2. Cost caps alert-only by default: daily/monthly caps, usage ledger
   (provider/model/tokens/estimated cost, estimate labelled with source),
   pre-run forecast, alert at 80%/100% without auto-blocking unless the
   user explicitly set a hard cap.
3. Provider resolution order: user BYO key > server env > none (honest
   degraded error, never a fabricated key).
"""

import logging
import sqlite3

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.byo import get_store, require_byo_auth, router
from byo.store import (
    ByoStore,
    MasterKeyMissing,
    NoProviderKey,
    forecast_cost,
    resolve_provider_key,
)
from security.auth import TokenPayload

THROWAWAY_KEY = "sk-test-throwaway-0000111122223333abcd"


@pytest.fixture()
def master_key(monkeypatch):
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("MIZAN_BYO_MASTER_KEY", key)
    return key


@pytest.fixture()
def store(tmp_path, master_key):
    return ByoStore(db_path=tmp_path / "byo.db")


def _client(store, user_id="user-1"):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[require_byo_auth] = lambda: TokenPayload(
        user_id=user_id,
        username=user_id,
        roles=["user"],
        exp=9999999999,
        iat=0,
        jti="test",
    )
    return TestClient(app)


# --- 1. encrypted storage, masked API, owner scope, delete -------------------


def test_key_encrypted_at_rest_and_masked_in_api(store, tmp_path, caplog):
    with caplog.at_level(logging.DEBUG):
        client = _client(store)
        put = client.put("/api/byo/keys/anthropic", json={"api_key": THROWAWAY_KEY})
        assert put.status_code == 200
        assert THROWAWAY_KEY not in put.text
        assert put.json()["masked"] == "…abcd"
        listing = client.get("/api/byo/keys")
        assert listing.status_code == 200
        assert THROWAWAY_KEY not in listing.text
        assert listing.json()["keys"][0]["masked"] == "…abcd"
    assert THROWAWAY_KEY not in caplog.text
    raw = sqlite3.connect(tmp_path / "byo.db").execute("SELECT sealed FROM byo_keys").fetchone()[0]
    assert THROWAWAY_KEY not in raw
    # Internal resolution is the only path that returns the plaintext.
    assert store.get_key("user-1", "anthropic") == THROWAWAY_KEY


def test_owner_scoped_and_delete_works(store):
    store.put_key("user-1", "openai", THROWAWAY_KEY)
    assert store.list_keys("user-2") == []
    assert store.get_key("user-2", "openai") is None
    assert store.delete_key("user-2", "openai") is False
    assert store.delete_key("user-1", "openai") is True
    assert store.get_key("user-1", "openai") is None
    client = _client(store, "user-1")
    assert client.delete("/api/byo/keys/openai").status_code == 404


def test_missing_master_key_fails_closed(tmp_path, monkeypatch):
    monkeypatch.delenv("MIZAN_BYO_MASTER_KEY", raising=False)
    store = ByoStore(db_path=tmp_path / "byo.db")
    with pytest.raises(MasterKeyMissing):
        store.put_key("user-1", "anthropic", THROWAWAY_KEY)
    client = _client(store)
    resp = client.put("/api/byo/keys/anthropic", json={"api_key": THROWAWAY_KEY})
    assert resp.status_code == 503
    assert THROWAWAY_KEY not in resp.text


def test_unknown_provider_rejected(store):
    with pytest.raises(ValueError):
        store.put_key("user-1", "not-a-provider", THROWAWAY_KEY)


# --- 2. caps alert-only, ledger, forecast -----------------------------------


def test_ledger_records_estimated_cost_with_source(store):
    entry = store.record_usage(
        "user-1",
        "anthropic",
        "claude-sonnet-5",
        1_000_000,
        100_000,
        now="2026-12-17T10:00:00+00:00",
    )
    assert entry["estimated_cost_usd"] == pytest.approx(3.0)
    assert entry["cost_estimated"] is True
    assert "estimate" in entry["price_source"]
    unknown = store.record_usage(
        "user-1",
        "openai",
        "no-such-model",
        1000,
        1000,
        now="2026-12-17T11:00:00+00:00",
    )
    assert unknown["estimated_cost_usd"] is None  # never invented


def test_forecast_labels_estimate_and_unknown():
    fc = forecast_cost("claude-sonnet-5", 500_000, 50_000)
    assert fc["estimated_cost_usd"] == pytest.approx(1.5)
    assert fc["cost_estimated"] is True
    assert forecast_cost("no-such-model", 1, 1)["estimated_cost_usd"] is None


def test_alert_only_caps_do_not_block(store):
    store.set_caps("user-1", daily_usd=1.0, monthly_usd=10.0, hard_cap=False)
    store.record_usage(
        "user-1",
        "anthropic",
        "claude-sonnet-5",
        400_000,
        0,
        now="2026-12-17T10:00:00+00:00",
    )  # $0.80 = 80% of daily
    status = store.cap_status("user-1", now="2026-12-17T12:00:00+00:00")
    assert status["daily"]["alert"] == "warning_80"
    store.record_usage(
        "user-1",
        "anthropic",
        "claude-sonnet-5",
        200_000,
        0,
        now="2026-12-17T13:00:00+00:00",
    )  # $1.20 total > cap
    status = store.cap_status("user-1", now="2026-12-17T14:00:00+00:00")
    assert status["daily"]["alert"] == "exceeded_100"
    check = store.check_before_run("user-1", 5.0, now="2026-12-17T14:00:00+00:00")
    assert check["allowed"] is True  # alert-only: never auto-block
    assert check["alert"] == "exceeded_100"


def test_hard_cap_blocks_only_when_explicit(store):
    store.set_caps("user-1", daily_usd=1.0, monthly_usd=None, hard_cap=True)
    store.record_usage(
        "user-1",
        "anthropic",
        "claude-sonnet-5",
        600_000,
        0,
        now="2026-12-17T10:00:00+00:00",
    )
    check = store.check_before_run("user-1", 0.1, now="2026-12-17T12:00:00+00:00")
    assert check["allowed"] is False
    assert "hard cap" in check["reason"]


def test_caps_api_roundtrip(store):
    client = _client(store)
    resp = client.put(
        "/api/byo/caps",
        json={"daily_usd": 2.0, "monthly_usd": 20.0, "hard_cap": False},
    )
    assert resp.status_code == 200
    got = client.get("/api/byo/caps")
    assert got.json()["caps"]["daily_usd"] == 2.0
    assert got.json()["status"]["hard_cap"] is False


# --- 3. resolution order ------------------------------------------------------


def test_resolution_user_key_beats_env(store, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-server-env-key")
    store.put_key("user-1", "anthropic", THROWAWAY_KEY)
    resolved = resolve_provider_key(store, "user-1", "anthropic")
    assert (resolved.source, resolved.key) == ("user", THROWAWAY_KEY)
    resolved = resolve_provider_key(store, "user-2", "anthropic")
    assert (resolved.source, resolved.key) == ("server", "sk-server-env-key")


def test_resolution_none_is_honest_error(store, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(NoProviderKey) as exc:
        resolve_provider_key(store, "user-1", "openai")
    assert "no provider key" in str(exc.value).lower()


def test_anonymous_denied(store):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)
    assert client.get("/api/byo/keys").status_code == 401
    assert client.put("/api/byo/keys/anthropic", json={"api_key": THROWAWAY_KEY}).status_code == 401
