"""Inkling 2 Mini (Thinking Machines, Apache 2.0) as a local model through Ollama.

Its names route to the Ollama provider whatever cloud keys are set, it is served in
MIZAN's local window (32K in, 8K out unless the provider declares its own), and as a
local model it is in the weak tier, so its project edits get the fuzzy fallback.
"""

import pytest

import providers


@pytest.mark.parametrize(
    "model",
    ["inkling-2-mini", "inkling-2-mini:latest", "hf.co/unsloth/Inkling-2-Mini-GGUF:UD-Q4_K_M"],
)
def test_inkling_names_run_on_ollama(model, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:11434")
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    provider = providers.create_provider(model=model)
    assert provider is not None and provider.provider_name == "ollama"
    assert providers.weak_tier(provider)
    assert providers.model_limits(model) == (32_768, 8_192)
