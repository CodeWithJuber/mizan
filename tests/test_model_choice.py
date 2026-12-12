"""The model a person picks for a chat: what is listed and what is refused.

``GET /api/models`` lists the models of configured providers (live lists where a
provider has one) with their price; ``/api/chat/stream`` refuses a chosen model that
no provider serves (``model_unknown``), whose provider has no key or address here
(``model_not_configured``) or that is not a model id at all (``model_invalid``),
before the chat is created or anything is saved.
"""

import secrets

import pytest
from fastapi.testclient import TestClient

import providers
from api import model_choice

KEYS = (
    "ANTHROPIC_API_KEY",
    "OPENROUTER_API_KEY",
    "OPENAI_API_KEY",
    "XAI_API_KEY",
    "META_API_KEY",
    "MODEL_API_KEY",
    "GEMINI_API_KEY",
    "LLAMACPP_URL",
    "VLLM_URL",
    "LMSTUDIO_URL",
    "OLLAMA_URL",
    "RUNPOD_ENDPOINT_ID",
    "RUNPOD_API_KEY",
    "RUNPOD_API_TOKEN",
    "RUH_ENABLED",
    "DEFAULT_MODEL",
    "LLM_PROVIDER",
    "MIZAN_OWNED_ONLY",
)


def anthropic_key() -> str:
    return "sk-" + "ant-" + secrets.token_hex(12)


@pytest.fixture
def no_keys(monkeypatch):
    for name in KEYS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(providers, "_OPENROUTER_CATALOG", {})
    monkeypatch.setattr(providers, "_LIVE_MODELS", {})
    return monkeypatch


def refused(model: str) -> str:
    with pytest.raises(model_choice.ModelRefused) as caught:
        model_choice.check(model)
    return caught.value.code


@pytest.mark.parametrize("model", ["", " ", "claude opus", "x" * 201, "gpt-6;rm", "../etc"])
def test_a_name_that_is_not_a_model_id_is_invalid(no_keys, model):
    no_keys.setenv("ANTHROPIC_API_KEY", anthropic_key())
    assert refused(model) == "model_invalid"


def test_a_name_no_provider_serves_is_unknown(no_keys):
    no_keys.setenv("ANTHROPIC_API_KEY", anthropic_key())
    # Without the check this name went to the provider chosen by keys (Anthropic).
    assert refused("definitely-not-a-model") == "model_unknown"
    assert model_choice.check("claude-opus-5-5") == "anthropic"


def test_a_model_whose_provider_has_no_key_is_not_configured(no_keys):
    assert refused("claude-opus-5-5") == "model_not_configured"
    assert refused("gpt-6.1-sol") == "model_not_configured"
    assert refused("ruh-remote") == "model_not_configured"
    no_keys.setenv("ANTHROPIC_API_KEY", anthropic_key())
    # Grok's name never falls through to the Anthropic key.
    assert refused("grok-5") == "model_not_configured"
    no_keys.setenv("XAI_API_KEY", "xai-" + secrets.token_hex(8))
    assert model_choice.check("grok-5") == "xai"


def test_claude_through_openrouter_when_only_its_key_is_set(no_keys):
    no_keys.setenv("OPENROUTER_API_KEY", "sk-or-" + secrets.token_hex(8))
    assert model_choice.check("claude-opus-5-5") == "openrouter"


def test_a_live_list_that_was_read_decides_what_is_known(no_keys):
    no_keys.setenv("OPENROUTER_API_KEY", "sk-or-" + secrets.token_hex(8))
    # Before OpenRouter's catalog is read, a namespaced id cannot be judged: allowed.
    assert model_choice.check("vendor/any-model") == "openrouter"
    providers._OPENROUTER_CATALOG["vendor/real-model"] = {"tools": True, "name": "Real"}
    assert model_choice.check("vendor/real-model") == "openrouter"
    assert refused("vendor/any-model") == "model_unknown"
    no_keys.setenv("XAI_API_KEY", "xai-" + secrets.token_hex(8))
    providers._LIVE_MODELS["xai"] = (10**12, [{"id": "grok-5", "name": "Grok 5"}])
    providers._LIVE_BASES["xai"] = providers.compatible_base_url("xai")
    assert model_choice.check("grok-5") == "xai"
    assert refused("grok-0-imaginary") == "model_unknown"


def test_a_local_runtime_serves_only_what_it_lists(no_keys):
    no_keys.setenv("LLAMACPP_URL", "http://127.0.0.1:8080")
    providers._LIVE_MODELS["llamacpp"] = (10**12, [{"id": "my-local-model", "name": "Mine"}])
    providers._LIVE_BASES["llamacpp"] = providers.compatible_base_url("llamacpp")
    assert model_choice.check("my-local-model") == "llamacpp"
    assert refused("another-local-model") == "model_unknown"


def test_the_route_matches_what_create_provider_would_do(no_keys):
    no_keys.setenv("ANTHROPIC_API_KEY", anthropic_key())
    assert providers.model_route("claude-sonnet-5-5") == "anthropic"
    assert providers.model_route("vendor/x") == "openrouter"
    assert providers.model_route("hf.co/repo:Q4") == "ollama"
    assert providers.model_route("grok-5") is None  # no xAI key: create_provider falls back
    assert providers.model_family("grok-5") == "xai"
    assert providers.key_provider() == "anthropic"


# --- through the API ---------------------------------------------------------


@pytest.fixture
def app(tmp_path, no_keys):
    from api import main
    from memory.dhikr import DhikrMemorySystem
    from security.auth import MizanAuth

    no_keys.setenv("MIZAN_DATA_DIR", str(tmp_path))
    memory = DhikrMemorySystem(str(tmp_path / "memory.db"))
    password = "pw-" + secrets.token_hex(8)
    auth = MizanAuth("model-choice-signing-key-" * 4, data_dir=str(tmp_path / "users"))
    user = auth.create_user("hafsa", password, roles=["user"])
    token = auth.create_token(user)
    no_keys.setattr(main, "auth", auth)
    no_keys.setattr(main, "memory", memory)
    yield main, TestClient(main.app), user, token, memory


def as_(token: str) -> dict:
    return {"Authorization": "Bearer " + token}


async def test_the_chat_refuses_an_unknown_model_before_anything_is_saved(app):
    _, client, _, token, memory = app
    response = client.post(
        "/api/chat/stream",
        json={"session_id": "picked", "content": "hello", "model_override": "made-up-model"},
        headers=as_(token),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "model_unknown"
    assert await memory.get_messages("picked") == []
    unconfigured = client.post(
        "/api/chat/stream",
        json={"session_id": "picked", "content": "hello", "model_override": "gpt-6.1-sol"},
        headers=as_(token),
    )
    assert unconfigured.status_code == 422
    assert unconfigured.json()["detail"]["code"] == "model_not_configured"
    assert "OPENAI_API_KEY" not in unconfigured.text  # which setting is for an administrator


def test_models_lists_configured_providers_with_prices(app, monkeypatch):
    _, client, _, token, _ = app
    monkeypatch.setenv("ANTHROPIC_API_KEY", anthropic_key())
    listed = client.get("/api/models", headers=as_(token))
    assert listed.status_code == 200
    body = listed.json()
    ids = {row["id"]: row for row in body["models"]}
    assert "claude-opus-5-5" in ids and "gpt-6.1-sol" not in ids  # OpenAI has no key
    opus = ids["claude-opus-5-5"]
    assert opus["provider"] == "anthropic" and opus["name"] == "Claude Opus 5.5"
    assert opus["input_per_million"] is not None and opus["output_per_million"] is not None
    assert body["default"] == providers.get_default_model("anthropic")
    found = client.get("/api/models", params={"search": "haiku"}, headers=as_(token)).json()
    assert [row["id"] for row in found["models"]] == ["claude-haiku-5-5"]
    page = client.get("/api/models", params={"limit": 1, "offset": 1}, headers=as_(token)).json()
    assert page["total"] == body["total"] and len(page["models"]) == 1
    assert client.get("/api/models").status_code == 401
