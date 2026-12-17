"""Acceptance tests: Loop 4 slice 2 provider wiring (written before code).

Contract:
1. Chat/provider resolution uses resolve_provider_key: user BYO key beats
   server env, env is the fallback, neither = honest NoProviderKey.
2. The key is never logged.
3. A mocked provider call records a usage-ledger entry (tokens + labelled
   cost estimate; unknown model = cost None, never invented).
4. Cap alert state is surfaced in response metadata and does not block
   unless the user set a hard cap (then the provider is never called).
No network, no real keys: providers are mocks, keys are throwaway.
"""

import logging
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

from byo.store import ByoStore, NoProviderKey
from byo.wiring import CapBlocked, create_provider_for_user

USER_KEY = "sk-ant-throwaway-user-key-zz99"
ENV_KEY = "sk-ant-throwaway-env-key-aa11"


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_BYO_MASTER_KEY", Fernet.generate_key().decode())
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    return ByoStore(db_path=tmp_path / "byo.db")


class MockProvider:
    provider_name = "anthropic"

    def __init__(self, usage=None, model="claude-sonnet-5"):
        self.usage = usage or {"input": 1000, "output": 500}
        self.model = model
        self.calls = []

    def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
        self.calls.append(model)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text="ok")],
            stop_reason="end_turn",
            model=self.model,
            usage=dict(self.usage),
        )


def _factory(mock, seen):
    def factory(provider=None, model=None, api_key=None):
        seen.update(provider=provider, model=model, api_key=api_key)
        return mock

    return factory


def test_user_byo_key_beats_env_and_is_never_logged(store, monkeypatch, caplog):
    store.put_key("user-1", "anthropic", USER_KEY)
    monkeypatch.setenv("ANTHROPIC_API_KEY", ENV_KEY)
    seen = {}
    with caplog.at_level(logging.DEBUG):
        wired = create_provider_for_user(
            store, "user-1", "anthropic", factory=_factory(MockProvider(), seen)
        )
        resp = wired.create(model="claude-sonnet-5", max_tokens=10, system="s", messages=[])
    assert seen["api_key"] == USER_KEY
    assert wired.key_source == "user"
    assert USER_KEY not in caplog.text
    assert ENV_KEY not in caplog.text
    assert resp.content[0].text == "ok"


def test_env_fallback_when_no_byo_key(store, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", ENV_KEY)
    seen = {}
    wired = create_provider_for_user(
        store, "user-1", "anthropic", factory=_factory(MockProvider(), seen)
    )
    assert seen["api_key"] == ENV_KEY
    assert wired.key_source == "server"


def test_no_key_anywhere_is_honest_error(store):
    with pytest.raises(NoProviderKey):
        create_provider_for_user(store, "user-1", "anthropic", factory=_factory(MockProvider(), {}))


def test_usage_ledger_recorded_after_mocked_call(store, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", ENV_KEY)
    wired = create_provider_for_user(
        store, "user-1", "anthropic", factory=_factory(MockProvider(), {})
    )
    wired.create(model="claude-sonnet-5", max_tokens=10, system="s", messages=[])
    usage = store.list_usage("user-1")
    assert len(usage) == 1
    entry = usage[0]
    assert entry["provider"] == "anthropic"
    assert entry["model"] == "claude-sonnet-5"
    assert entry["input_tokens"] == 1000
    assert entry["output_tokens"] == 500
    assert entry["estimated_cost_usd"] is not None and entry["estimated_cost_usd"] > 0
    assert entry["cost_estimated"] is True
    assert "estimate" in entry["price_source"]
    meta = wired.last_metadata
    assert meta["usage_entry_id"] == entry["id"]
    assert meta["estimated_cost_usd"] == entry["estimated_cost_usd"]
    assert meta["cost_estimated"] is True


def test_unknown_model_cost_is_none_not_invented(store, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", ENV_KEY)
    mock = MockProvider(model="totally-unknown-model-xyz")
    wired = create_provider_for_user(store, "user-1", "anthropic", factory=_factory(mock, {}))
    wired.create(model="totally-unknown-model-xyz", max_tokens=10, system="s", messages=[])
    entry = store.list_usage("user-1")[0]
    assert entry["estimated_cost_usd"] is None
    assert wired.last_metadata["estimated_cost_usd"] is None


def test_cap_alert_in_metadata_without_blocking(store, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", ENV_KEY)
    store.set_caps("user-1", daily_usd=0.0001, monthly_usd=None, hard_cap=False)
    store.record_usage("user-1", "anthropic", "claude-sonnet-5", 100000, 100000)
    mock = MockProvider()
    wired = create_provider_for_user(store, "user-1", "anthropic", factory=_factory(mock, {}))
    resp = wired.create(model="claude-sonnet-5", max_tokens=10, system="s", messages=[])
    assert mock.calls, "alert-only cap must not block the call"
    assert resp.content[0].text == "ok"
    assert wired.last_metadata["cap_alert"] == "exceeded_100"
    assert wired.last_metadata["cap_allowed"] is True


def test_hard_cap_blocks_before_provider_call(store, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", ENV_KEY)
    store.set_caps("user-1", daily_usd=0.0001, monthly_usd=None, hard_cap=True)
    store.record_usage("user-1", "anthropic", "claude-sonnet-5", 100000, 100000)
    mock = MockProvider()
    with pytest.raises(CapBlocked):
        create_provider_for_user(store, "user-1", "anthropic", factory=_factory(mock, {}))
    assert mock.calls == []


def test_create_provider_accepts_api_key_override(monkeypatch):
    """providers.create_provider(api_key=...) uses the override, not env."""
    import providers

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    made = {}

    class FakeAnthropic:
        provider_name = "anthropic"

        def __init__(self, api_key=None):
            made["api_key"] = api_key

    monkeypatch.setattr(providers, "AnthropicProvider", FakeAnthropic)
    provider = providers.create_provider(provider="anthropic", api_key=USER_KEY)
    assert isinstance(provider, FakeAnthropic)
    assert made["api_key"] == USER_KEY
    # Without override and without env: unchanged honest None.
    assert providers.create_provider(provider="anthropic") is None
