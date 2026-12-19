"""Acceptance tests: Loop 5 slice 2 cap_alert/usage in chat_complete.

Written before code. Contract:
1. ``chat_billing_metadata(metered)`` returns a whitelisted billing dict
   for the chat_complete frame / saved assistant metadata: cap_alert,
   key_source, provider and, after a metered call, that call's usage.
2. Scope is honest: usage is the LAST provider call of the turn, never
   presented as a turn total (a turn may make several calls).
3. No metered provider (admin/shared, keyless) -> {} so the frame omits
   billing entirely; nothing is fabricated.
4. Before any provider call, only the cap-check state rides along
   (scope ``cap_check_only``); no usage numbers are invented.
5. Unknown/secret fields in ``last_metadata`` never leak into the frame.
6. ``api/main.py`` wires the same billing dict into both the saved
   assistant metadata and the ``chat_complete`` emit.
No network, no real keys.
"""

from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

from byo.store import ByoStore
from byo.wiring import chat_billing_metadata, chat_metered_provider

USER_KEY = "sk-ant-test-billing-key-000000000000"


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_BYO_MASTER_KEY", Fernet.generate_key().decode())
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    return ByoStore(db_path=tmp_path / "byo.db")


class MockStream:
    def __enter__(self):
        return self

    @property
    def text_stream(self):
        yield "hello"

    def get_final_response(self):
        return SimpleNamespace(model="claude-sonnet-5", usage={"input": 1000, "output": 500})

    def __exit__(self, *exc):
        return False


class MockProvider:
    provider_name = "anthropic"

    def stream(self, model, max_tokens, system, messages, tools=None, temperature=None):
        return MockStream()


def _wired(store):
    store.put_key("user-1", "anthropic", USER_KEY)
    agent = SimpleNamespace(
        ai_client=SimpleNamespace(provider_name="anthropic"),
        ai_model="claude-sonnet-5",
    )
    return chat_metered_provider(
        agent, "user-1", store=store, factory=lambda **kwargs: MockProvider()
    )


def _drain(wired):
    with wired.stream(
        model="claude-sonnet-5",
        max_tokens=10,
        system="sys",
        messages=[{"role": "user", "content": "hi"}],
    ) as stream:
        return "".join(stream.text_stream)


def test_no_metered_provider_omits_billing():
    assert chat_billing_metadata(None) == {}


def test_before_any_call_only_cap_check_state(store):
    store.set_caps("user-1", daily_usd=0.01, monthly_usd=None)
    store.record_usage("user-1", "anthropic", "claude-sonnet-5", 100000, 100000)
    billing = chat_billing_metadata(_wired(store))
    assert billing["scope"] == "cap_check_only"
    assert billing["cap_alert"] == "exceeded_100"
    assert billing["provider"] == "anthropic"
    assert billing["key_source"] == "user"
    assert "usage_entry_id" not in billing
    assert "input_tokens" not in billing
    assert "estimated_cost_usd" not in billing


def test_after_stream_billing_carries_last_call_usage_and_alert(store):
    store.set_caps("user-1", daily_usd=0.0001, monthly_usd=None)
    wired = _wired(store)
    assert _drain(wired) == "hello"
    billing = chat_billing_metadata(wired)
    assert billing["scope"] == "last_provider_call"
    assert billing["cap_alert"] == "exceeded_100"
    assert billing["cap_allowed"] is True
    assert billing["input_tokens"] == 1000
    assert billing["output_tokens"] == 500
    assert billing["cost_estimated"] is True
    assert billing["estimated_cost_usd"] is not None
    assert billing["stream_status"] == "completed"
    assert USER_KEY not in repr(billing)


def test_unknown_metadata_fields_never_leak(store):
    wired = _wired(store)
    _drain(wired)
    wired.last_metadata["api_key"] = USER_KEY
    wired.last_metadata["internal_note"] = "do not ship"
    billing = chat_billing_metadata(wired)
    assert "api_key" not in billing
    assert "internal_note" not in billing
    assert USER_KEY not in repr(billing)


def test_main_wires_billing_into_saved_metadata_and_chat_complete():
    source = (Path(__file__).resolve().parents[1] / "backend" / "api" / "main.py").read_text(
        encoding="utf-8"
    )
    assert "chat_billing_metadata(chat_provider_metered)" in source
    # Same dict persisted (reload keeps it) and emitted (live frame).
    assert '"billing": billing' in source
    assert "billing=billing" in source


def test_scope_requires_real_entry_id_and_strips_stale_usage(store):
    wired = _wired(store)
    wired.last_metadata = {
        "key_source": "user",
        "cap_alert": "warning_80",
        "cap_allowed": True,
        "usage_entry_id": None,
        "input_tokens": 999,
    }
    billing = chat_billing_metadata(wired)
    assert billing["scope"] == "cap_check_only"
    assert "input_tokens" not in billing
    assert "usage_entry_id" not in billing


def test_error_path_also_carries_billing():
    source = (Path(__file__).resolve().parents[1] / "backend" / "api" / "main.py").read_text(
        encoding="utf-8"
    )
    # Saved partial (error/cancelled) keeps billing for reload, and the
    # live error frame carries it too: a failed turn can still spend.
    assert source.count('"billing": billing_now()') >= 1
    assert "billing=billing_now()" in source
