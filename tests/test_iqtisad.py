"""Iqtisad: hard per-user spending limits on paid model calls."""

import json
import math
import sqlite3
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from api import iqtisad
from api.iqtisad import BudgetExhausted
from security.auth import TokenPayload, bind_principal, reset_principal
from tadbir import waqt

PRICE = "test-model:10/40"  # $10 per 1M input tokens, $40 per 1M output tokens


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MIZAN_PRICE_OVERRIDES", PRICE)
    for name in ("MIZAN_BUDGET_DAILY_USD", "MIZAN_BUDGET_MONTHLY_USD", "MIZAN_BUDGET_UNPRICED"):
        monkeypatch.delenv(name, raising=False)
    iqtisad._LEDGERS.clear()
    iqtisad._INFLIGHT.clear()
    iqtisad._INFLIGHT_ALL.clear()
    return iqtisad.ledger()


@pytest.fixture
def as_user():
    bindings = []

    def bind(user_id="alice", roles=("user",)):
        bindings.append(bind_principal(TokenPayload(user_id, user_id, list(roles), 0, 0, "t")))

    yield bind
    for binding in reversed(bindings):
        reset_principal(binding)


def spend_all(ticket, input_bytes):
    """The worst case a provider can bill: one token per input byte and every
    output token it was allowed."""
    ticket.settle({"input": input_bytes, "output": ticket.max_tokens})


def test_with_no_limit_calls_pass_and_are_recorded(ledger, as_user):
    as_user()
    ticket = iqtisad.admit("test-model", 4000, ("system", [{"role": "user", "content": "hi"}]))
    assert ticket.max_tokens == 4000 and ticket.reserved == 0
    ticket.settle({"input": 10, "output": 100})
    summary = iqtisad.summary("alice", admin=False)
    assert summary["spent_usd"]["day"] == pytest.approx((10 * 10 + 100 * 40) / 1e6)
    assert summary["limits_usd"] == {"day": None, "month": None}


def test_spend_names_its_chat_request_and_lisan_task(ledger, as_user):
    as_user()
    with iqtisad.bind_request("req-1"), iqtisad.bind_task("write_code"):
        iqtisad.admit("test-model", 4000, "s").settle({"input": 10, "output": 100})
    iqtisad.admit("test-model", 4000, "s").settle({"input": 10, "output": 100})
    with sqlite3.connect(ledger.path) as conn:
        rows = conn.execute("SELECT request_id, task FROM spend ORDER BY created").fetchall()
    assert rows == [("req-1", "write_code"), ("", "")]


def test_an_older_ledger_gains_the_request_and_task_columns(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE spend (id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, day TEXT NOT NULL, "
            "month TEXT NOT NULL, model TEXT NOT NULL, input_tokens INTEGER, output_tokens "
            "INTEGER, cost_usd REAL NOT NULL, source TEXT NOT NULL, created TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO spend VALUES ('a','alice','2026-10-30','2026-10','m',1,1,0.5,'provider','x')"
        )
    old = iqtisad.Ledger(str(path))
    old.record("alice", "2026-10-30", "2026-10", "m", (1, 1), 0.25, "provider")
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT COUNT(*), SUM(cost_usd) FROM spend").fetchone() == (2, 0.75)
        assert conn.execute("SELECT request_id FROM spend WHERE id = 'a'").fetchone() == ("",)


def test_no_sequence_of_calls_can_overspend_the_limit(ledger, as_user, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.05")
    as_user()
    request = ("You are helpful.", [{"role": "user", "content": "x" * 400}])
    size = iqtisad._size(request)[0]
    refused = 0
    for _ in range(40):
        try:
            ticket = iqtisad.admit("test-model", 2000, request)
        except BudgetExhausted as exc:
            refused += 1
            assert exc.period == "day" and exc.limit == 0.05
            continue
        spend_all(ticket, size)
    spent = iqtisad.summary("alice", admin=False)["spent_usd"]["day"]
    assert refused > 0
    assert spent <= 0.05 + 1e-9  # never above the limit, even billed at the worst case


def test_the_answer_length_is_capped_to_what_is_left(ledger, as_user, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.01")
    as_user()
    ticket = iqtisad.admit("test-model", 100_000, ("s", [{"role": "user", "content": "hi"}]))
    # $0.01 at $40/1M output buys at most 250 output tokens (less the input).
    assert 0 < ticket.max_tokens < 250
    assert ticket.reserved <= 0.01


def test_parallel_calls_cannot_spend_the_same_money(ledger, as_user, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.01")
    as_user()
    request = ("s", [{"role": "user", "content": "hi"}])
    first = iqtisad.admit("test-model", 100_000, request)
    with pytest.raises(BudgetExhausted):
        iqtisad.admit("test-model", 100_000, request)  # the first holds the rest
    first.release()  # rejected upstream: nothing charged, money free again
    assert iqtisad.admit("test-model", 100_000, request).max_tokens > 0


def test_a_call_that_cannot_give_a_useful_answer_is_refused(ledger, as_user, monkeypatch):
    as_user()
    for _ in range(5):  # this model's answers are about 500 tokens
        iqtisad.admit("test-model", 4000, "s").settle({"input": 5, "output": 500})
    spent = iqtisad.summary("alice", admin=False)["spent_usd"]["day"]
    # Leave room for about 100 output tokens: far below the usual answer.
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", str(spent + 100 * 40 / 1e6))
    with pytest.raises(BudgetExhausted):
        iqtisad.admit("test-model", 4000, "s")


def test_an_unpriced_model_is_refused_while_a_limit_applies(ledger, as_user, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "1")
    as_user()
    with pytest.raises(BudgetExhausted) as caught:
        iqtisad.admit("mystery/model-x", 1000, "s")
    assert caught.value.reason == "unpriced"
    monkeypatch.setenv("MIZAN_BUDGET_UNPRICED", "allow")
    assert iqtisad.admit("mystery/model-x", 1000, "s").max_tokens == 1000


def test_own_limits_only_lower_the_budget(ledger, as_user, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "5")
    ledger.set_limits("alice", "self", 10, None)
    assert iqtisad.effective_limits("alice", admin=False)["day"] == 5
    ledger.set_limits("alice", "self", 1, None)
    assert iqtisad.effective_limits("alice", admin=False)["day"] == 1


def test_administrators_are_limited_only_when_someone_sets_a_limit(ledger, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "5")
    assert iqtisad.effective_limits("root", admin=True)["day"] is None
    ledger.set_limits("root", "admin", 2, None)
    assert iqtisad.effective_limits("root", admin=True)["day"] == 2
    ledger.set_limits("bob", "admin", 50, None)  # an admin may raise a user's limit
    assert iqtisad.effective_limits("bob", admin=False)["day"] == 50


def test_the_day_is_the_users_own(ledger, as_user):
    as_user()
    with waqt.bind_timezone("Pacific/Kiritimati"):  # UTC+14: already tomorrow for most
        day, _, renews = iqtisad.periods("alice")
        iqtisad.admit("test-model", 10, "s").settle({"input": 1, "output": 1})
    row = ledger.history("alice", 3)[-1]
    assert row["day"] == day and renews["day"].endswith("+14:00")
    assert ledger.zone("alice") == "Pacific/Kiritimati"  # remembered for unattended runs


def test_a_cut_off_call_is_charged_at_its_bound(ledger, as_user):
    as_user()
    ticket = iqtisad.admit("test-model", 1000, "x" * 100)
    ticket.settle(None, streamed_bytes=40)  # no usage record ever arrived
    spent = iqtisad.summary("alice", admin=False)["spent_usd"]["day"]
    assert spent == pytest.approx((ticket.input_bytes * 10 + 40 * 40) / 1e6)


# ── the providers admit and settle every paid call ─────────────────────


def anthropic_with(handler):
    from providers import AnthropicProvider

    provider = AnthropicProvider(api_key="test-placeholder")
    original = provider._client
    provider._client = original.with_options(
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler), trust_env=False)
    )
    original.close()
    return provider


def test_anthropic_calls_are_capped_and_charged(ledger, as_user, monkeypatch):
    monkeypatch.setenv("MIZAN_PRICE_OVERRIDES", "claude-haiku-5-5:10/40")
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.02")
    as_user()
    sent = []

    def respond(request):
        sent.append(json.loads(request.content))
        return httpx2.Response(
            200,
            json={
                "id": "msg-1",
                "type": "message",
                "role": "assistant",
                "model": "claude-haiku-5-5",
                "content": [{"type": "text", "text": "ok"}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 20, "output_tokens": 30},
            },
        )

    provider = anthropic_with(respond)
    provider.create("claude-haiku-5-5", 64_000, "s", [{"role": "user", "content": "hi"}])
    assert sent[0]["max_tokens"] < 500  # $0.02 at $40/1M cannot buy 64,000 tokens
    spent = iqtisad.summary("alice", admin=False)["spent_usd"]["day"]
    assert spent == pytest.approx((20 * 10 + 30 * 40) / 1e6)


def test_an_exhausted_budget_never_reaches_the_provider(ledger, as_user, monkeypatch):
    monkeypatch.setenv("MIZAN_PRICE_OVERRIDES", "claude-haiku-5-5:10/40")
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0")
    as_user()
    sent = []
    provider = anthropic_with(lambda request: sent.append(request) or httpx2.Response(500))
    with pytest.raises(BudgetExhausted):
        provider.create("claude-haiku-5-5", 1000, "s", [{"role": "user", "content": "hi"}])
    assert sent == []


def test_a_rejected_request_is_not_charged(ledger, as_user, monkeypatch):
    monkeypatch.setenv("MIZAN_PRICE_OVERRIDES", "claude-haiku-5-5:10/40")
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "1")
    as_user()
    provider = anthropic_with(
        lambda request: httpx2.Response(
            529, json={"type": "error", "error": {"type": "overloaded_error", "message": "busy"}}
        )
    )
    with pytest.raises(anthropic.APIStatusError):
        provider.create("claude-haiku-5-5", 1000, "s", [{"role": "user", "content": "hi"}])
    assert iqtisad.summary("alice", admin=False)["spent_usd"]["day"] == 0
    assert iqtisad._INFLIGHT.get("alice", 0) == 0


def test_openai_compatible_calls_use_the_reported_cost(ledger, as_user, monkeypatch):
    from providers import OpenAICompatibleProvider

    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "1")
    as_user()
    provider = OpenAICompatibleProvider(api_key="test", provider_name="openai")
    seen = {}

    def create(**kwargs):
        seen.update(kwargs)
        return SimpleNamespace(
            model="test-model",
            choices=[
                SimpleNamespace(
                    finish_reason="stop", message=SimpleNamespace(content="hi", tool_calls=None)
                )
            ],
            usage=SimpleNamespace(prompt_tokens=7, completion_tokens=3, cost=0.0123),
        )

    provider._client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    provider.create("test-model", 900_000, "s", [{"role": "user", "content": "hi"}])
    assert seen["max_completion_tokens"] < 900_000
    assert iqtisad.summary("alice", admin=False)["spent_usd"]["day"] == pytest.approx(0.0123)


def test_a_broken_stream_is_charged_for_what_it_produced(ledger, as_user, monkeypatch):
    from providers import _AnthropicStreamWrapper

    monkeypatch.setenv("MIZAN_PRICE_OVERRIDES", "claude-haiku-5-5:10/40")
    as_user()
    snapshot = SimpleNamespace(
        usage=SimpleNamespace(input_tokens=50, output_tokens=1),
        stop_reason=None,
        model="claude-haiku-5-5",
    )

    class Stream:
        current_message_snapshot = snapshot

        def __iter__(self):
            yield SimpleNamespace(
                type="content_block_delta", delta=SimpleNamespace(type="text_delta", text="abcd")
            )
            raise ConnectionError("dropped")

    class Manager:
        def __enter__(self):
            return Stream()

        def __exit__(self, *args):
            return False

    wrapper = _AnthropicStreamWrapper(lambda request: Manager(), {"model": "claude-haiku-5-5"})
    wrapper.admit = lambda: iqtisad.admit("claude-haiku-5-5", 1000, "s")
    with pytest.raises(ConnectionError), wrapper as stream:
        for _ in stream.text_stream:
            pass
    spent = iqtisad.summary("alice", admin=False)["spent_usd"]["day"]
    # Input as reported (50); output never reported, so the 4 streamed bytes.
    assert spent == pytest.approx((50 * 10 + 4 * 40) / 1e6)


def test_the_budget_message_says_when_it_renews():
    from api.main import chat_failure_payload

    payload = chat_failure_payload(
        {
            "error_code": "budget_exhausted",
            "budget": {
                "period": "day",
                "limit_usd": 2.0,
                "spent_usd": 2.0,
                "resets_at": "2026-10-28T00:00:00+05:30",
                "reason": "limit",
            },
        }
    )
    assert payload["code"] == "budget_exhausted"
    # Plain words, no raw timestamp (PR C changed this from the ISO string), and a pointer to Spending.
    assert "$2.00" in payload["message"] and "28 Oct" in payload["message"]
    assert "T00:00" not in payload["message"] and "Settings" in payload["message"]
    assert payload["budget"]["period"] == "day"


def test_live_catalog_prices_are_used(tmp_path, monkeypatch):
    from api import prices

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MIZAN_PRICE_OVERRIDES", raising=False)
    monkeypatch.setattr(prices, "_LIVE", {})
    monkeypatch.setattr(prices, "_LIVE_LOADED", False)
    kept = prices.record_live(
        {
            "deepseek/deepseek-chat-v3-0324": ("0.0000003", "0.0000012"),
            "openrouter/auto": ("-1", "-1"),
        }
    )
    assert kept == 1
    rate_in, rate_out = prices.lookup("deepseek/deepseek-chat-v3-0324")
    assert math.isclose(rate_in, 0.3) and math.isclose(rate_out, 1.2)
    assert prices.lookup("openrouter/auto") is None
    monkeypatch.setattr(prices, "_LIVE", {})
    monkeypatch.setattr(prices, "_LIVE_LOADED", False)  # a restart reads the saved copy
    assert prices.lookup("deepseek/deepseek-chat-v3-0324") is not None


@pytest.fixture
def spending_api(tmp_path, monkeypatch, ledger):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    monkeypatch.setenv("MIZAN_OWNED_DB", str(tmp_path / "owned.sqlite3"))
    import api.main as main
    from security.auth import MizanAuth

    auth = MizanAuth("iqtisad-test-signing-key-" * 4, data_dir=str(tmp_path / "users"))
    alice = auth.create_user("alice", "test-password", roles=["user"])
    root = auth.create_user("root", "test-password", roles=["admin"])
    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "3")

    def headers(user):
        return {"Authorization": "Bearer " + auth.create_token(user)}

    return TestClient(main.app), alice, headers(alice), root, headers(root)


def test_users_see_and_lower_their_own_budget(spending_api):
    client, alice, alice_headers, _, _ = spending_api
    summary = client.get("/api/iqtisad", headers=alice_headers).json()
    assert summary["limits_usd"]["day"] == 3 and summary["spent_usd"]["day"] == 0
    lowered = client.put(
        "/api/iqtisad/limits", json={"daily_usd": 1.5, "monthly_usd": None}, headers=alice_headers
    ).json()
    assert lowered["limits_usd"]["day"] == 1.5 and lowered["own_limits_usd"]["day"] == 1.5
    raised = client.put(
        "/api/iqtisad/limits", json={"daily_usd": 50, "monthly_usd": None}, headers=alice_headers
    ).json()
    assert raised["limits_usd"]["day"] == 3  # the server's limit still applies
    assert client.get("/api/iqtisad/all", headers=alice_headers).status_code == 403
    assert (
        client.put(
            f"/api/iqtisad/limits/{alice.id}", json={"daily_usd": 9}, headers=alice_headers
        ).status_code
        == 403
    )


def test_administrators_set_limits_for_users(spending_api):
    client, alice, alice_headers, _, root_headers = spending_api
    response = client.put(
        f"/api/iqtisad/limits/{alice.id}", json={"daily_usd": 0.5}, headers=root_headers
    )
    assert response.status_code == 200
    assert client.get("/api/iqtisad", headers=alice_headers).json()["limits_usd"]["day"] == 0.5
    assert (
        client.put(
            "/api/iqtisad/limits/no-such-user", json={"daily_usd": 1}, headers=root_headers
        ).status_code
        == 404
    )
    assert client.get("/api/iqtisad/all", headers=root_headers).status_code == 200


async def test_an_exhausted_budget_ends_the_run_with_its_own_code(ledger, monkeypatch):
    from unittest.mock import MagicMock

    from agents.specialized import create_agent

    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0")
    binding = bind_principal(TokenPayload("alice", "alice", ["user"], 0, 0, "t"))
    agent = create_agent("general", name="Budgeted", wali=MagicMock(), izn=MagicMock())

    class Provider:
        provider_name = "anthropic"

        def create(self, **kwargs):
            iqtisad.admit("test-model", kwargs["max_tokens"], "s")

        def stream(self, **kwargs):
            iqtisad.admit("test-model", kwargs["max_tokens"], "s")

    agent.ai_client = Provider()
    agent.ai_model = "test-model"
    try:
        result = await agent.execute("Tell me a story about patience")
    finally:
        reset_principal(binding)
    assert result["success"] is False and result["error_code"] == "budget_exhausted"
    assert result["budget"]["period"] == "day"


def test_a_non_admin_gets_one_dollar_a_day_when_no_limit_is_set(ledger, monkeypatch):
    monkeypatch.delenv("MIZAN_BUDGET_BUILTIN", raising=False)  # the built-in default applies
    assert iqtisad.effective_limits("alice", admin=False)["day"] == 1.0
    assert iqtisad.effective_limits("alice", admin=False)["month"] is None
    assert iqtisad.effective_limits("root", admin=True)["day"] is None


def test_an_administrators_amount_replaces_the_built_in_limit(ledger, monkeypatch):
    monkeypatch.delenv("MIZAN_BUDGET_BUILTIN", raising=False)
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "5")
    assert iqtisad.effective_limits("alice", admin=False)["day"] == 5.0
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0")
    assert iqtisad.effective_limits("alice", admin=False)["day"] == 0.0


def test_the_built_in_limit_can_be_switched_off_on_purpose(ledger, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_BUILTIN", "off")
    assert iqtisad.effective_limits("alice", admin=False)["day"] is None


def test_the_built_in_limit_stops_a_non_admin_at_one_dollar(ledger, as_user, monkeypatch):
    monkeypatch.delenv("MIZAN_BUDGET_BUILTIN", raising=False)
    as_user()
    request = ("s", [{"role": "user", "content": "hi"}])
    refused = 0
    for _ in range(400):
        try:
            iqtisad.admit("test-model", 4000, request).settle({"input": 10, "output": 4000})
        except BudgetExhausted as exc:
            refused += 1
            assert exc.limit == 1.0
            break
    assert refused == 1
    assert iqtisad.summary("alice", admin=False)["spent_usd"]["day"] <= 1.0 + 1e-9


def test_a_free_local_model_is_not_locked_out_by_the_built_in_limit(ledger, as_user, monkeypatch):
    monkeypatch.delenv("MIZAN_BUDGET_BUILTIN", raising=False)
    as_user()
    ticket = iqtisad.admit("local/llama", 100, ("s", [{"role": "user", "content": "hi"}]))
    assert ticket.max_tokens == 100


def test_an_unpriced_hosted_model_follows_the_existing_unpriced_rule(ledger, as_user, monkeypatch):
    monkeypatch.delenv("MIZAN_BUDGET_BUILTIN", raising=False)
    as_user()
    request = ("s", [{"role": "user", "content": "hi"}])
    with pytest.raises(BudgetExhausted) as refused:
        iqtisad.admit("mystery-hosted-model", 100, request)
    assert refused.value.reason == "unpriced"
    monkeypatch.setenv("MIZAN_BUDGET_UNPRICED", "allow")
    assert iqtisad.admit("mystery-hosted-model", 100, request)


# ── the server-wide daily ceiling for everyone who is not an administrator ──


REQUEST = ("s", [{"role": "user", "content": "hi"}])


def test_the_server_ceiling_is_a_setting_with_a_default(ledger, monkeypatch):
    monkeypatch.delenv("MIZAN_BUDGET_ALL_DAILY_USD", raising=False)
    assert iqtisad.everyone_daily_limit() == 20.0
    for off in ("off", "OFF"):
        monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", off)
        assert iqtisad.everyone_daily_limit() is None
    monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", "0")
    assert iqtisad.everyone_daily_limit() == 0.0


def test_an_empty_server_ceiling_is_twenty_and_only_off_lifts_it(ledger, monkeypatch):
    """A variable set to nothing (outside compose, or a setting left blank) keeps the
    $20 day; only the written word off removes the ceiling, on the settings page too."""
    import runtime_settings as rs

    for empty in ("", "  "):
        monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", empty)
        assert iqtisad.everyone_daily_limit() == 20.0
    for off in ("off", " Off "):
        monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", off)
        assert iqtisad.everyone_daily_limit() is None
    setting = rs.BY_KEY["MIZAN_BUDGET_ALL_DAILY_USD"]
    assert rs.normalize(setting, "OFF") == "off"
    assert rs.normalize(setting, "5") == "5.0"
    assert rs.normalize(setting, "") == ""  # the default, $20
    for wrong in ("none", "-1", "nan"):
        with pytest.raises(ValueError):
            rs.normalize(setting, wrong)


def test_the_server_ceiling_refuses_a_second_person_once_others_used_it(
    ledger, as_user, monkeypatch
):
    monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", "0.05")
    as_user("alice")
    iqtisad.admit("test-model", 1000, REQUEST).settle({"input": 10, "output": 5000})
    as_user("bob")
    with pytest.raises(BudgetExhausted) as refused:
        iqtisad.admit("test-model", 1000, REQUEST)
    public = refused.value.public()
    assert public["scope"] == "server" and public["limit_usd"] == 0.05
    assert "everyone" in str(refused.value) and "administrator" in str(refused.value)
    assert iqtisad.summary("bob", admin=False)["spent_usd"]["day"] == 0  # bob spent nothing
    as_user("root", roles=("admin",))
    assert iqtisad.admit("test-model", 100, REQUEST).max_tokens == 100  # admins are not limited


def test_others_calls_in_flight_count_against_the_server_ceiling(ledger, as_user, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", "0.05")
    as_user("alice")
    held = iqtisad.admit("test-model", 5000, REQUEST)  # reserves nearly all of it
    as_user("bob")
    with pytest.raises(BudgetExhausted):
        iqtisad.admit("test-model", 1000, REQUEST)
    held.release()
    assert iqtisad.admit("test-model", 1000, REQUEST).max_tokens >= 1


def test_a_zero_ceiling_lets_no_one_but_administrators_spend(ledger, as_user, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", "0")
    as_user("alice")
    with pytest.raises(BudgetExhausted):
        iqtisad.admit("test-model", 100, REQUEST)
    as_user("root", roles=("admin",))
    assert iqtisad.admit("test-model", 100, REQUEST)


def test_a_refunded_fee_gives_its_money_back_to_the_server_day(ledger, as_user, monkeypatch):
    # A text Twilio surely did not send is refunded (settle_fee); the server-wide day
    # must count only what was really spent, or refunds would use up everyone's day.
    monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", "0.05")
    fee = iqtisad.charge_fee("alice", 0.04, "phone:sms")
    assert fee and iqtisad.everyone_spent_today() == pytest.approx(0.04)
    with pytest.raises(BudgetExhausted) as refused:
        iqtisad.charge_fee("bob", 0.02, "phone:sms")
    assert refused.value.public()["scope"] == "server"
    assert iqtisad.settle_fee("alice", fee, 0.01)
    assert iqtisad.everyone_spent_today() == pytest.approx(0.01)
    assert iqtisad.summary("alice", admin=False)["spent_usd"]["day"] == pytest.approx(0.01)
    assert iqtisad.charge_fee("bob", 0.02, "phone:sms")  # room again
    # A settlement never raises the amount, and a second one gives back only the rest.
    assert iqtisad.settle_fee("alice", fee, 0.5)
    assert iqtisad.everyone_spent_today() == pytest.approx(0.03)
    assert iqtisad.settle_fee("alice", fee, 0.0)
    assert iqtisad.everyone_spent_today() == pytest.approx(0.02)
    assert not iqtisad.settle_fee("bob", fee, 0.0)  # another person's fee is not theirs


def test_an_administrators_fee_neither_counts_nor_lowers_the_server_day(ledger, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", "0.05")
    iqtisad.charge_fee("alice", 0.03, "phone:sms")
    fee = iqtisad.charge_fee("root", 0.03, "phone:sms", admin=True)
    assert iqtisad.everyone_spent_today() == pytest.approx(0.03)
    assert iqtisad.settle_fee("root", fee, 0.0)
    assert iqtisad.everyone_spent_today() == pytest.approx(0.03)  # alice's is still counted


# ── the built-in day under an administrator's monthly-only limit ──


def test_the_built_in_day_holds_when_an_admin_sets_only_a_monthly_limit(ledger, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_BUILTIN", "on")
    ledger.set_limits("alice", "admin", None, 30.0)
    assert iqtisad.effective_limits("alice", admin=False) == {"day": 1.0, "month": 30.0}


# ── Qwen3 serverless is a paid call like the others ──


def test_the_qwen3_endpoint_is_admitted_and_settled(ledger, as_user, monkeypatch):
    from api import qwen3_client
    from providers import Qwen3ServerlessProvider

    monkeypatch.setenv("MIZAN_PRICE_OVERRIDES", f"{PRICE},qwen3/qwen3-0.6b-quran:10/40")
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.01")
    as_user()
    asked = []

    class Client(qwen3_client.Qwen3Client):
        """The real client with only the endpoint replaced."""

        def __init__(self):
            super().__init__(qwen3_client.Qwen3Config(enabled=True, model="qwen3-0.6b-quran"))

        def _require_ready(self):
            """This fake is the endpoint, so it is always ready."""

        def _post_sync(self, messages, **options):
            asked.append(options)
            return qwen3_client.Qwen3Result(
                text="ok",
                model="qwen3-0.6b-quran",
                usage={"prompt_tokens": 10, "completion_tokens": 20},
            )

    monkeypatch.setattr(qwen3_client, "get_client", lambda config=None: Client())
    provider = Qwen3ServerlessProvider(qwen3_client.Qwen3Config())
    provider.create("qwen3-0.6b-quran", 4000, "s", [{"role": "user", "content": "hi"}])
    assert asked[0]["max_tokens"] < 4000  # capped to what $0.01 can pay for
    spent = iqtisad.summary("alice", admin=False)["spent_usd"]["day"]
    assert spent == pytest.approx((10 * 10 + 20 * 40) / 1e6)
    ledger.record("alice", *iqtisad.periods("alice")[:2], "x", (0, 0), 1.0, "test")
    with pytest.raises(BudgetExhausted):
        provider.create("qwen3-0.6b-quran", 4000, "s", [{"role": "user", "content": "hi"}])
    assert len(asked) == 1  # the refused call never reached the endpoint


def answering(asked):
    """An OpenAI-compatible endpoint that records every call it receives."""

    def create(**kwargs):
        asked.append(kwargs["model"])
        message = SimpleNamespace(content="hi", tool_calls=None)
        return SimpleNamespace(
            model=kwargs["model"],
            choices=[SimpleNamespace(finish_reason="stop", message=message)],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1),
        )

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def test_a_personal_agents_model_name_is_never_a_free_local_row(ledger, as_user, monkeypatch):
    """Someone who is not an administrator chooses their own agent's provider and
    model. A local runtime's free name chosen for another provider is that provider's
    model, so a zero server ceiling refuses it before anything is sent."""
    import providers
    from api import qwen3_client

    monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", "0")
    monkeypatch.setenv("MIZAN_PRICE_OVERRIDES", f"{PRICE},qwen3/qwen3-0.6b-quran:10/40")
    as_user()
    hi = [{"role": "user", "content": "hi"}]
    asked: list = []

    class Qwen3(qwen3_client.Qwen3Client):
        """The real client with only the endpoint replaced."""

        def __init__(self):
            super().__init__(qwen3_client.Qwen3Config(enabled=True, model="qwen3-0.6b-quran"))

        def _require_ready(self):
            """This fake is the endpoint, so it is always ready."""

        def _post_sync(self, messages, **options):
            asked.append(options["model"])
            return qwen3_client.Qwen3Result(text="ok", model=options["model"], usage={})

    monkeypatch.setattr(qwen3_client, "get_client", lambda config=None: Qwen3())
    qwen3 = providers.Qwen3ServerlessProvider(qwen3_client.Qwen3Config())
    for name in ("llama3.2", "qwen3.8", "ruh-local", "local/llama3.2"):
        with pytest.raises(BudgetExhausted):
            qwen3.create(name, 100, "s", hi)
    # The same names on an OpenAI-compatible endpoint, as each provider prices them.
    credential = "k" * 8
    for provider_name, name in (
        ("xai", "llama3.2"),
        ("meta", "qwen3.8"),
        ("gemini", "ruh-local"),
        ("openrouter", "llama3.2"),
        ("openrouter", "openrouter/llama3.2"),
        ("openrouter", "someone/llama3.2"),
        ("openai", "ruh-local"),
    ):
        prefix = providers.COMPATIBLE_ENDPOINTS.get(provider_name, {}).get("price_prefix", "")
        endpoint = providers.OpenAICompatibleProvider(
            credential, provider_name=provider_name, price_prefix=prefix
        )
        endpoint._client = answering(asked)
        with pytest.raises(BudgetExhausted):
            endpoint.create(name, 100, "s", hi)
    # Anthropic admits the name it is given, as it is.
    with pytest.raises(BudgetExhausted):
        providers._admit("llama3.2", 100, REQUEST)
    assert asked == []  # nothing reached an endpoint
    # Ollama is a local runtime: its own llama3.2 stays free under the same ceiling.
    ollama = providers.OllamaProvider()
    ollama._client = answering(asked)
    ollama.create("llama3.2", 100, "s", hi)
    assert asked == ["llama3.2"]
    # Whatever Ollama serves is free, as any local runtime's model: a small model a
    # person pulled (Wazn's student) is not refused as an unknown price.
    ollama.create("qwen3:4b", 100, "s", hi)
    assert asked == ["llama3.2", "qwen3:4b"]
    # Ollama's cloud models run, and are billed, elsewhere: an unknown price, refused.
    for cloud in ("gpt-oss:120b-cloud", "glm-4.6:cloud", "GLM-4.6:Cloud", "gpt-oss:120b-cloud "):
        with pytest.raises(BudgetExhausted):
            ollama.create(cloud, 100, "s", hi)
    assert asked == ["llama3.2", "qwen3:4b"]


# ── admissions at the same moment, and free models ──


def admit_together(people, monkeypatch, tokens=5000):
    """Admit one call per person at the same moment, with the step between reading
    what is in flight and reserving made slow, as a busy server makes it."""
    import threading
    import time

    stats = iqtisad.Ledger.stats

    def slow(self, key):
        time.sleep(0.02)
        return stats(self, key)

    monkeypatch.setattr(iqtisad.Ledger, "stats", slow)
    barrier = threading.Barrier(len(people))
    admitted, refused = [], []

    def call(user_id):
        binding = bind_principal(TokenPayload(user_id, user_id, ["user"], 0, 0, "t"))
        try:
            barrier.wait()
            admitted.append(iqtisad.admit("test-model", tokens, REQUEST))
        except BudgetExhausted:
            refused.append(user_id)
        finally:
            reset_principal(binding)

    threads = [threading.Thread(target=call, args=(person,)) for person in people]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return admitted, refused


def test_calls_admitted_together_never_reserve_more_than_the_ceiling(ledger, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", "0.05")
    admitted, refused = admit_together([f"p{n}" for n in range(8)], monkeypatch)
    assert sum(ticket.reserved for ticket in admitted) <= 0.05 + 1e-9
    assert len(admitted) == 1 and len(refused) == 7


def test_one_persons_calls_admitted_together_never_pass_their_limit(ledger, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.05")
    admitted, _ = admit_together(["alice"] * 6, monkeypatch)
    assert sum(ticket.reserved for ticket in admitted) <= 0.05 + 1e-9


def test_a_free_model_still_answers_when_the_money_is_used_up(ledger, as_user, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", "0")
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.01")
    as_user("bob")
    with pytest.raises(BudgetExhausted):
        iqtisad.admit("test-model", 100, REQUEST)
    ticket = iqtisad.admit("local/llama3", 1000, REQUEST)  # priced at $0: a local runtime
    assert ticket.max_tokens == 1000 and ticket.reserved == 0
