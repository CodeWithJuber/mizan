"""Behaviour that comes from settings, not code: changing a setting changes what MIZAN
does, with no code touched, and a setting that does not parse is a typed error, never a
quiet fallback (runtime_settings.current, api/model_routing.py, security/approvals.py)."""

from __future__ import annotations

import json

import pytest

import runtime_settings
from api import model_routing
from security import approvals

ROUTES = [
    {"when": {"modes": ["ask", "plan"], "max_chars": 400}, "model": "claude-haiku-5-5"},
    {"when": {"providers": ["openrouter"]}, "model": "vendor/big"},
    {"model": "claude-sonnet-5-5"},
]


def test_an_empty_routing_policy_routes_nothing(monkeypatch):
    monkeypatch.delenv(model_routing.KEY, raising=False)
    assert model_routing.route(mode="ask", provider="anthropic", chars=10) is None


def test_changing_the_routing_setting_changes_the_model_with_no_code_change(monkeypatch):
    monkeypatch.setenv(model_routing.KEY, json.dumps(ROUTES))
    assert model_routing.route(mode="ask", provider="anthropic", chars=50) == "claude-haiku-5-5"
    # Too long for the first route, not on OpenRouter: the catch-all answers.
    assert model_routing.route(mode="ask", provider="anthropic", chars=401) == "claude-sonnet-5-5"
    assert model_routing.route(mode="auto", provider="openrouter", chars=50) == "vendor/big"

    # Same request, a new policy: a new model, no code touched.
    monkeypatch.setenv(model_routing.KEY, json.dumps([{"model": "claude-opus-5-5"}]))
    assert model_routing.route(mode="ask", provider="anthropic", chars=50) == "claude-opus-5-5"


def test_no_matching_route_means_the_agents_own_model(monkeypatch):
    monkeypatch.setenv(model_routing.KEY, json.dumps(ROUTES[:2]))
    assert model_routing.route(mode="auto", provider="anthropic", chars=50) is None


@pytest.mark.parametrize(
    ("raw", "says"),
    [
        ("{not json", "not JSON"),
        ('{"model": "x"}', "expected a JSON list"),
        ('[{"model": ""}]', "route 0: model"),
        ('[{"when": {"mode": ["ask"]}, "model": "x"}]', "route 0: when.mode"),
        ('[{"when": {"max_chars": -1}, "model": "x"}]', "route 0: when.max_chars"),
        ('[{"model": "bad model id"}]', "route 0: model"),
    ],
)
def test_a_routing_policy_that_does_not_parse_is_a_typed_error(monkeypatch, raw, says):
    monkeypatch.setenv(model_routing.KEY, raw)
    with pytest.raises(runtime_settings.ConfigError) as raised:
        model_routing.route(mode="ask", provider="anthropic", chars=1)
    assert raised.value.key == model_routing.KEY
    assert raised.value.code == "config_invalid"
    assert says in str(raised.value)


def test_saving_a_bad_routing_policy_is_refused():
    with pytest.raises(ValueError, match="not JSON"):
        runtime_settings.normalize(runtime_settings.BY_KEY[model_routing.KEY], "[oops")
    good = json.dumps(ROUTES)
    assert runtime_settings.normalize(runtime_settings.BY_KEY[model_routing.KEY], good) == good


def test_the_default_permission_mode_is_ask_and_follows_the_setting(monkeypatch):
    monkeypatch.delenv("MIZAN_DEFAULT_PERMISSION_MODE", raising=False)
    assert approvals.default_mode() == "ask"
    monkeypatch.setenv("MIZAN_DEFAULT_PERMISSION_MODE", "plan")
    assert approvals.default_mode() == "plan"


def test_an_unknown_permission_mode_is_a_typed_error_not_a_quiet_auto(monkeypatch):
    monkeypatch.setenv("MIZAN_DEFAULT_PERMISSION_MODE", "yolo")
    with pytest.raises(runtime_settings.ConfigError) as raised:
        approvals.default_mode()
    assert raised.value.key == "MIZAN_DEFAULT_PERMISSION_MODE"


def test_the_fatigue_thresholds_follow_their_settings(monkeypatch):
    monkeypatch.delenv("MIZAN_APPROVAL_FATIGUE_STREAK", raising=False)
    monkeypatch.delenv("MIZAN_APPROVAL_FAST_ALLOW_SECONDS", raising=False)
    assert approvals.fatigue_streak() == 10
    assert approvals.fast_allow_seconds() == 3.0
    monkeypatch.setenv("MIZAN_APPROVAL_FATIGUE_STREAK", "3")
    monkeypatch.setenv("MIZAN_APPROVAL_FAST_ALLOW_SECONDS", "8")
    assert approvals.fatigue_streak() == 3
    assert approvals.fast_allow_seconds() == 8.0
    monkeypatch.setenv("MIZAN_APPROVAL_FATIGUE_STREAK", "1")  # below the minimum of 2
    with pytest.raises(runtime_settings.ConfigError, match="Minimum is 2"):
        approvals.fatigue_streak()


async def test_what_counts_as_a_quick_allow_follows_the_setting(monkeypatch):
    """The same 5-second Allow is quick or not by the setting alone."""
    context = approvals.ApprovalContext("alice", "chat", "ask")
    broker = approvals.ApprovalBroker()

    def allow_after_five_seconds() -> int:
        approval_id, _ = broker.open(context, "bash")
        broker._pending[approval_id].created -= 5
        assert broker.resolve("alice", approval_id, "allow")
        return broker.quick_allows("alice")

    monkeypatch.setenv("MIZAN_APPROVAL_FAST_ALLOW_SECONDS", "3")
    assert allow_after_five_seconds() == 0
    monkeypatch.setenv("MIZAN_APPROVAL_FAST_ALLOW_SECONDS", "8")
    assert allow_after_five_seconds() == 1
    assert allow_after_five_seconds() == 2
