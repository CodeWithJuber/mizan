"""Paid endpoints a person who is not an administrator can reach (docs/iqtisad.md).

A RunPod job (Ruh remote, MiniMind, the hybrid over MiniMind) is a paid call like a
hosted model's: admitted by Iqtisad before it is sent, charged once, given back when
the endpoint refuses it, and never free for someone who is not an administrator.
The paid speech services answer administrators only. Nothing here leaves the host:
RunPod is faked at ``RuhRemoteProvider._run_job`` and speech at the voice backends.
"""

import urllib.error

import pytest

import providers
from api import iqtisad
from api.iqtisad import BudgetExhausted
from providers_minimind import CHECKPOINT_SHA256, MODEL_ID
from providers_ruh_remote import RuhRemoteProvider
from security.auth import TokenPayload, bind_principal, reset_principal

HI = [{"role": "user", "content": "hi"}]
USAGE = {"prompt_tokens": 10, "completion_tokens": 20}
PRICE = "runpod/ruh-remote:10/40"  # $10 per 1M input tokens, $40 per 1M output tokens


def completed(provider_name):
    """What each worker answers for a finished job, with the tokens it counted."""
    if provider_name == "mizan-minimind":
        output = {
            "response": "ok",
            "model": {"name": "mizan-minimind-full-sft", "checkpoint_sha256": CHECKPOINT_SHA256},
            "finish_reason": "eos",
            "usage": dict(USAGE),
        }
    else:
        output = {
            "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
            "usage": dict(USAGE),
        }
    return {"status": "COMPLETED", "output": output}


@pytest.fixture
def jobs(tmp_path, monkeypatch):
    """A fresh ledger with no price and nothing left for anyone but administrators
    (the server ceiling at 0), RunPod configured, and every job recorded, not sent."""
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    for name in (
        "MIZAN_BUDGET_DAILY_USD",
        "MIZAN_BUDGET_MONTHLY_USD",
        "MIZAN_BUDGET_UNPRICED",
        "MIZAN_PRICE_OVERRIDES",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", "0")
    monkeypatch.setenv("RUNPOD_ENDPOINT_ID", "ep1")
    monkeypatch.setenv("RUNPOD_API_KEY", "r" * 8)
    monkeypatch.setenv("MINIMIND_ENDPOINT_ID", "ep2")
    monkeypatch.setenv("RUH_ENABLED", "true")
    monkeypatch.setenv("MIZAN_HYBRID_ENABLED", "true")
    monkeypatch.setenv("MIZAN_BASE_PROVIDER", "mizan-minimind")
    monkeypatch.setenv("MIZAN_BASE_MODEL", MODEL_ID)
    monkeypatch.delenv("MIZAN_BASE_REVISION", raising=False)
    iqtisad._LEDGERS.clear()
    iqtisad._INFLIGHT.clear()
    iqtisad._INFLIGHT_ALL.clear()
    sent: list = []

    def job(self, payload):
        sent.append((self.provider_name, payload["input"]))
        return completed(self.provider_name)

    # MiniMind's own _run_job adds its policy and calls this one.
    monkeypatch.setattr(RuhRemoteProvider, "_run_job", job)
    return sent


def principal(user_id="bob", roles=("user",)):
    return TokenPayload(user_id, user_id, list(roles), 0, 0, "t")


@pytest.fixture
def as_user():
    bindings = []

    def bind(user_id="bob", roles=("user",)):
        bindings.append(bind_principal(principal(user_id, roles)))

    yield bind
    for binding in reversed(bindings):
        reset_principal(binding)


def runpod_calls():
    """Each way a person reaches a RunPod job through the provider layer: the chat's
    model field (``ruh-remote``), and their own agent on each RunPod provider."""
    return [
        (lambda: providers.create_provider(model="ruh-remote"), "ruh-remote"),
        (lambda: providers.create_provider("ruh-remote"), "ruh-remote"),
        (lambda: providers.create_provider("mizan-minimind"), MODEL_ID),
        (lambda: providers.create_provider("mizan-hybrid"), MODEL_ID),
    ]


def test_with_nothing_left_no_runpod_job_is_sent(jobs, as_user):
    as_user()
    for make, model in runpod_calls():
        provider = make()
        assert provider is not None
        with pytest.raises(BudgetExhausted):
            provider.create(model, 2048, "", HI)
        with pytest.raises(BudgetExhausted), provider.stream(model, 2048, "", HI):
            pass
    assert jobs == []  # nothing reached RunPod


def test_an_unpriced_runpod_job_is_never_free_for_someone_not_an_administrator(
    jobs, as_user, monkeypatch
):
    """No ceiling, no limit and unpriced models allowed: a job billed by the second to
    the server still needs a price before someone who is not an administrator runs it."""
    monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", "off")
    monkeypatch.setenv("MIZAN_BUDGET_BUILTIN", "off")
    monkeypatch.setenv("MIZAN_BUDGET_UNPRICED", "allow")
    as_user()
    for make, model in runpod_calls():
        with pytest.raises(BudgetExhausted) as refused:
            make().create(model, 64, "", HI)
        assert refused.value.public()["reason"] == "unpriced"
    assert jobs == []
    as_user("root", roles=("admin",))  # the owner's own GPU: an administrator's call
    providers.create_provider("ruh-remote").create("ruh-remote", 64, "", HI)
    assert [name for name, _ in jobs] == ["ruh-remote"]


def test_with_money_left_one_job_is_sent_capped_and_charged_once(jobs, as_user, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", "off")
    monkeypatch.setenv("MIZAN_PRICE_OVERRIDES", PRICE)
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.01")
    as_user()
    provider = providers.create_provider("ruh-remote")
    with provider.stream("ruh-remote", 4000, "s", HI) as stream:
        assert list(stream.text_stream) == ["ok"]
    assert len(jobs) == 1
    assert jobs[0][1]["max_tokens"] < 4000  # capped to what $0.01 can pay for
    summary = iqtisad.summary("bob", admin=False)
    assert summary["spent_usd"]["day"] == pytest.approx((10 * 10 + 20 * 40) / 1e6)
    assert [(row["model"], row["calls"]) for row in summary["by_model"]] == [
        ("runpod/ruh-remote", 1)
    ]
    assert iqtisad._INFLIGHT.get("bob", 0.0) == 0.0  # the reservation was given back


def refused_job(self, payload):
    raise urllib.error.HTTPError(
        f"https://api.runpod.ai/v2/{self.endpoint_id}/run", 400, "bad", {}, None
    )


def failed_job(self, payload):
    raise ValueError("RunPod job ended with status FAILED")


def test_a_job_the_endpoint_refuses_costs_nothing_and_one_that_ran_is_charged(
    jobs, as_user, monkeypatch
):
    monkeypatch.setenv("MIZAN_BUDGET_ALL_DAILY_USD", "off")
    monkeypatch.setenv("MIZAN_PRICE_OVERRIDES", PRICE)
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.01")
    as_user()
    provider = providers.create_provider("ruh-remote")
    monkeypatch.setattr(RuhRemoteProvider, "_run_job", refused_job)
    with pytest.raises(urllib.error.HTTPError):
        provider.create("ruh-remote", 200, "s", HI)
    summary = iqtisad.summary("bob", admin=False)
    assert summary["spent_usd"]["day"] == 0 and summary["by_model"] == []
    assert iqtisad._INFLIGHT.get("bob", 0.0) == 0.0  # released, not held
    # A job that was accepted and then failed used the GPU: charged once, at its bound.
    monkeypatch.setattr(RuhRemoteProvider, "_run_job", failed_job)
    with pytest.raises(ValueError, match="FAILED"):
        provider.create("ruh-remote", 200, "s", HI)
    summary = iqtisad.summary("bob", admin=False)
    assert summary["spent_usd"]["day"] >= 200 * 40 / 1e6
    assert [row["calls"] for row in summary["by_model"]] == [1]
    assert iqtisad._INFLIGHT.get("bob", 0.0) == 0.0


async def test_the_chat_model_field_and_a_personal_agent_end_with_budget_exhausted(jobs):
    from unittest.mock import MagicMock

    from agents.specialized import create_agent

    binding = bind_principal(principal())
    try:
        agent = create_agent("general", name="Own agent", wali=MagicMock(), izn=MagicMock())
        result = await agent.execute("Tell me a story about patience", model_override="ruh-remote")
        assert result["success"] is False and result["error_code"] == "budget_exhausted"
        for name in ("ruh-remote", "mizan-minimind", "mizan-hybrid"):
            mine = create_agent("general", name=f"On {name}", wali=MagicMock(), izn=MagicMock())
            mine.ai_client = providers.create_provider(name)
            mine.ai_model = "ruh-remote" if name == "ruh-remote" else MODEL_ID
            result = await mine.execute("Tell me a story about patience")
            assert result["success"] is False and result["error_code"] == "budget_exhausted"
    finally:
        reset_principal(binding)
    assert jobs == []


@pytest.fixture
def api(jobs, tmp_path, monkeypatch):
    """The app itself, with a fresh account of someone who is not an administrator."""
    from fastapi.testclient import TestClient

    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    monkeypatch.setenv("MIZAN_OWNED_DB", str(tmp_path / "owned.sqlite3"))
    import api.main as main
    from security.auth import MizanAuth

    signing = "paid-endpoints-test-" * 4
    auth = MizanAuth(signing, data_dir=str(tmp_path / "users"))
    phrase = "pw-" + "x" * 12
    person = auth.create_user("bob", phrase, roles=["user"])
    monkeypatch.setattr(main, "auth", auth)
    client = TestClient(main.app, raise_server_exceptions=False)
    return client, {"Authorization": "Bearer " + auth.create_token(person)}


def test_ruh_generate_and_compare_answer_402_before_any_job(api, jobs):
    client, headers = api
    response = client.post(
        "/api/ruh/generate", json={"prompt": "hi", "max_tokens": 2048}, headers=headers
    )
    assert response.status_code == 402
    assert response.json()["detail"]["code"] == "budget_exhausted"
    response = client.post(
        "/api/compare",
        json={"prompt": "hi", "models": ["ruh-remote", "gpt-unknown-x"]},
        headers=headers,
    )
    assert response.status_code == 402
    assert response.json()["detail"]["code"] == "budget_exhausted"
    assert jobs == []


def test_a_refused_compare_judge_answers_402_and_the_round_can_still_be_shown(api, monkeypatch):
    """The judge is one more paid call: refused by Iqtisad it is 402, as an arm is."""
    from api import modes

    async def answer(model, system, messages, max_tokens):
        if model is None:  # the judge runs on the server's default model
            raise BudgetExhausted("day", 0.0, 0.0, "2026-12-12T00:00:00+00:00")
        return "an answer", 1, 1

    monkeypatch.setattr(modes, "_chat_completion", answer)
    client, headers = api
    round_ = {"prompt": "hi", "models": ["m-a", "m-b"]}
    judged = client.post("/api/compare", json={**round_, "judge": True}, headers=headers)
    assert judged.status_code == 402
    assert judged.json()["detail"]["code"] == "budget_exhausted"
    blind = client.post("/api/compare", json=round_, headers=headers)
    assert blind.status_code == 200
    compare_id = blind.json()["compare_id"]
    judged = client.post(f"/api/compare/{compare_id}/reveal", json={"judge": True}, headers=headers)
    assert judged.status_code == 402
    assert judged.json()["detail"]["code"] == "budget_exhausted"
    shown = client.post(f"/api/compare/{compare_id}/reveal", json={}, headers=headers)
    assert shown.status_code == 200
    assert sorted(shown.json()["mapping"].values()) == ["m-a", "m-b"]


async def test_paid_speech_answers_administrators_only(monkeypatch):
    """The WebSocket's audio message reaches speech to text: a person who is not an
    administrator never makes the server's speech keys pay for it."""
    from perception.voice import VoiceProcessor

    monkeypatch.setenv("OPENAI_API_KEY", "o" * 8)
    monkeypatch.setenv("ELEVENLABS_API_KEY", "e" * 8)
    called: list = []

    async def heard(self, audio):
        called.append("stt")
        return "words"

    async def spoken(self, text, voice):
        called.append("tts")
        return b"audio"

    monkeypatch.setattr(VoiceProcessor, "_stt_whisper", heard)
    monkeypatch.setattr(VoiceProcessor, "_tts_elevenlabs", spoken)
    voice = VoiceProcessor()
    binding = bind_principal(principal())
    try:
        assert await voice.speech_to_text(b"\x00" * 16) is None
        assert await voice.text_to_speech("hi") is None
    finally:
        reset_principal(binding)
    assert called == []
    binding = bind_principal(principal("root", roles=("admin",)))
    try:
        assert await voice.speech_to_text(b"\x00" * 16) == "words"
        assert await voice.text_to_speech("hi") == b"audio"
    finally:
        reset_principal(binding)
    assert called == ["stt", "tts"]
