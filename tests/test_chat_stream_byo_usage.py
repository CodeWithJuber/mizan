"""Acceptance tests: Loop 5 slice 1 main-chat BYO + usage + reliability.

Written before code. Contract:
1. Main chat stream provider resolution: user BYO > server env > honest
   NoProviderKey; key never logged.
2. Stream completion records a usage-ledger entry (estimate labelled);
   partial/cancelled/error streams also record, with status.
3. Hard cap blocks before provider construction/call; alert-only cap
   does not block.
4. Provider timeout/error surfaces as a typed error, bounded by a
   configured timeout (no silent hang between chunks).
No network, no real keys: mock providers, throwaway keys.
"""

import logging
import time
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

from byo.store import ByoStore, NoProviderKey
from byo.wiring import (
    CapBlocked,
    ProviderStreamError,
    ProviderTimeoutError,
    chat_metered_provider,
    create_provider_for_user,
)

USER_KEY = "<redacted>"
ENV_KEY = "<redacted>"


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_BYO_MASTER_KEY", Fernet.generate_key().decode())
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    return ByoStore(db_path=tmp_path / "byo.db")


class MockStream:
    """Context-manager stream like providers' stream_ctx."""

    def __init__(self, chunks, usage=None, fail_after=None, delay=0.0):
        self._chunks = chunks
        self._usage = usage or {"input": 1000, "output": 500}
        self._fail_after = fail_after
        self._delay = delay

    def __enter__(self):
        return self

    @property
    def text_stream(self):
        for i, chunk in enumerate(self._chunks):
            if self._delay:
                time.sleep(self._delay)
            if self._fail_after is not None and i == self._fail_after:
                raise RuntimeError("upstream boom")
            yield chunk

    def get_final_response(self):
        return SimpleNamespace(model="claude-sonnet-5", usage=dict(self._usage))

    def __exit__(self, *exc):
        return False


class MockProvider:
    provider_name = "anthropic"
    supports_tools = True

    def __init__(self, stream=None):
        self._stream = stream or MockStream(["hel", "lo"])
        self.stream_calls = 0

    def stream(self, model, max_tokens, system, messages, tools=None, temperature=None):
        self.stream_calls += 1
        return self._stream


def _factory(mock, seen):
    def factory(**kwargs):
        seen.update(kwargs)
        return mock

    return factory


def _agent(provider_name="anthropic", model="claude-sonnet-5"):
    return SimpleNamespace(ai_client=SimpleNamespace(provider_name=provider_name), ai_model=model)


def _drain(wired):
    with wired.stream(
        model="claude-sonnet-5",
        max_tokens=10,
        system="sys",
        messages=[{"role": "user", "content": "hi there friend"}],
    ) as s:
        return "".join(s.text_stream), s.get_final_response()


# 1 — resolution order on the chat path -------------------------------------


def test_chat_byo_beats_env_and_key_never_logged(store, monkeypatch, caplog):
    store.put_key("user-1", "anthropic", USER_KEY)
    monkeypatch.setenv("ANTHROPIC_API_KEY", ENV_KEY)
    seen = {}
    with caplog.at_level(logging.DEBUG):
        wired = chat_metered_provider(
            _agent(), "user-1", store=store, factory=_factory(MockProvider(), seen)
        )
        text, _ = _drain(wired)
    assert text == "hello"
    assert seen["api_key"] == USER_KEY
    assert wired.key_source == "user"
    assert USER_KEY not in caplog.text and ENV_KEY not in caplog.text


def test_chat_env_fallback_and_honest_error(store, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", ENV_KEY)
    seen = {}
    wired = chat_metered_provider(
        _agent(), "user-1", store=store, factory=_factory(MockProvider(), seen)
    )
    assert seen["api_key"] == ENV_KEY and wired.key_source == "server"
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(NoProviderKey):
        chat_metered_provider(_agent(), "user-1", store=store, factory=_factory(MockProvider(), {}))


def test_chat_non_byo_provider_left_alone(store):
    # ollama/ruh need no key: helper returns None, caller keeps existing client.
    assert chat_metered_provider(_agent("ollama"), "user-1", store=store) is None


# 2 — usage recorded: completed / partial / cancelled ------------------------


def test_stream_completion_records_usage_estimate_labelled(store):
    store.put_key("user-1", "anthropic", USER_KEY)
    wired = create_provider_for_user(
        store, "user-1", "anthropic", factory=_factory(MockProvider(), {})
    )
    _drain(wired)
    entries = store.list_usage("user-1")
    assert len(entries) == 1
    entry = entries[0]
    assert entry["status"] == "completed"
    assert entry["input_tokens"] == 1000 and entry["output_tokens"] == 500
    assert entry["cost_estimated"] is True and entry["price_source"]
    assert wired.last_metadata["usage_entry_id"] == entry["id"]
    assert wired.last_metadata["stream_status"] == "completed"


def test_partial_stream_error_still_records_usage(store):
    store.put_key("user-1", "anthropic", USER_KEY)
    mock = MockProvider(MockStream(["partial ", "text", "more"], fail_after=2))
    wired = create_provider_for_user(store, "user-1", "anthropic", factory=_factory(mock, {}))
    with pytest.raises(ProviderStreamError):
        _drain(wired)
    entries = store.list_usage("user-1")
    assert len(entries) == 1
    assert entries[0]["status"] == "error"
    assert entries[0]["tokens_estimated"] in (1, True)
    assert entries[0]["output_tokens"] > 0  # estimated from streamed chars


def test_cancelled_stream_records_usage(store):
    store.put_key("user-1", "anthropic", USER_KEY)
    wired = create_provider_for_user(
        store, "user-1", "anthropic", factory=_factory(MockProvider(), {})
    )
    with wired.stream(
        model="claude-sonnet-5",
        max_tokens=10,
        system="sys",
        messages=[{"role": "user", "content": "hi"}],
    ) as s:
        it = iter(s.text_stream)
        assert next(it) == "hel"
        it.close()  # consumer cancels mid-stream
    entries = store.list_usage("user-1")
    assert len(entries) == 1
    assert entries[0]["status"] == "cancelled"


# 3 — caps -------------------------------------------------------------------


def test_hard_cap_blocks_before_provider_construction(store):
    store.put_key("user-1", "anthropic", USER_KEY)
    store.record_usage("user-1", "anthropic", "claude-sonnet-5", 10_000_000, 0)
    store.set_caps("user-1", daily_usd=0.01, monthly_usd=None, hard_cap=True)
    built = []
    with pytest.raises(CapBlocked):
        chat_metered_provider(
            _agent(),
            "user-1",
            store=store,
            factory=_factory(MockProvider(), built.append),
        )
    assert built == []  # factory never called


def test_alert_only_cap_does_not_block_stream(store):
    store.put_key("user-1", "anthropic", USER_KEY)
    store.record_usage("user-1", "anthropic", "claude-sonnet-5", 10_000_000, 0)
    store.set_caps("user-1", daily_usd=0.01, monthly_usd=None, hard_cap=False)
    wired = chat_metered_provider(
        _agent(), "user-1", store=store, factory=_factory(MockProvider(), {})
    )
    text, _ = _drain(wired)
    assert text == "hello"
    assert wired.last_metadata["cap_alert"] == "exceeded_100"


# 4 — typed timeout / error, bounded ----------------------------------------


def test_stream_timeout_is_typed_and_bounded(store):
    store.put_key("user-1", "anthropic", USER_KEY)
    slow = MockProvider(MockStream(["a", "b", "c"], delay=0.2))
    wired = create_provider_for_user(
        store,
        "user-1",
        "anthropic",
        factory=_factory(slow, {}),
        stream_timeout_seconds=0.25,
    )
    started = time.monotonic()
    with pytest.raises(ProviderTimeoutError):
        _drain(wired)
    assert time.monotonic() - started < 2.0
    entries = store.list_usage("user-1")
    assert len(entries) == 1 and entries[0]["status"] == "timeout"


def test_stream_error_is_typed_not_raw(store):
    store.put_key("user-1", "anthropic", USER_KEY)
    mock = MockProvider(MockStream(["x"], fail_after=0))
    wired = create_provider_for_user(store, "user-1", "anthropic", factory=_factory(mock, {}))
    with pytest.raises(ProviderStreamError) as caught:
        _drain(wired)
    assert "upstream boom" in str(caught.value)
