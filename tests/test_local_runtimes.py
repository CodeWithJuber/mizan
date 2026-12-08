"""Local runtimes: llama.cpp, vLLM and LM Studio as keyless OpenAI-compatible providers.

Each is off until its URL is set, lists its models live from GET {url}/v1/models, sends
no Authorization header unless the server was started with a key, and costs nothing.
"""

import json
import secrets

import httpx
import httpx2
import pytest

import providers
import runtime_settings as rs
from api import prices

LOCAL = ("llamacpp", "vllm", "lmstudio")
URLS = ("LLAMACPP_URL", "VLLM_URL", "LMSTUDIO_URL")
KEYS = ("LLAMACPP_API_KEY", "VLLM_API_KEY", "LMSTUDIO_API_KEY")
HOSTED = ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "OPENAI_API_KEY", "XAI_API_KEY")
HOSTED += ("META_API_KEY", "MODEL_API_KEY", "GEMINI_API_KEY", "DEFAULT_MODEL", "LLM_PROVIDER")


def run_time_credential() -> str:
    # Made at run time, so no credential-shaped value is ever written in the repository.
    return "local-fixture-" + secrets.token_hex(12)


def listing(*ids):
    return httpx.Response(200, json={"object": "list", "data": [{"id": i} for i in ids]})


@pytest.fixture
def clean(monkeypatch):
    for name in (*HOSTED, *URLS, *KEYS):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(providers, "_LIVE_MODELS", {})
    monkeypatch.setattr(providers, "_LIVE_BASES", {})
    return monkeypatch


@pytest.mark.parametrize(
    ("given", "base"),
    [
        ("http://127.0.0.1:9931", "http://127.0.0.1:9931/v1"),
        ("http://localhost:1234/v1", "http://localhost:1234/v1"),
        ("http://10.0.0.5:8000/v1/", "http://10.0.0.5:8000/v1"),
        ("https://gpu.lan/vllm", "https://gpu.lan/vllm/v1"),
        ("http://[::1]:8000", "http://[::1]:8000/v1"),
        ("", ""),
        ("   ", ""),
        ("ftp://127.0.0.1:8000", ""),
        ("127.0.0.1:8000", ""),
        ("http://", ""),
        ("http://someone@127.0.0.1:8000", ""),
        ("http://127.0.0.1:8000/v1?x=1", ""),
        ("http://127.0.0.1:8000/#v1", ""),
        ("http://127.0.0.1:port", ""),
    ],
)
def test_the_base_url_is_the_servers_address_with_v1_and_never_credentials(given, base):
    assert providers.local_base_url(given) == base


def test_local_runtimes_are_off_until_their_url_is_set(clean):
    names = {p["name"] for p in providers.get_provider_status()["providers"]}
    assert not names & set(LOCAL)
    for name in LOCAL:
        assert not providers.compatible_configured(name)
        assert providers.create_provider(provider=name) is None
    assert providers.create_provider() is None  # the old fallback (Anthropic) has no key


async def test_off_runtimes_read_nothing(clean):
    def refuse(request):
        raise AssertionError(f"no request while off: {request.url}")

    for name in LOCAL:
        assert (
            await providers.fetch_compatible_models(name, transport=httpx.MockTransport(refuse))
            == []
        )
        assert (await providers.check_provider_health(name))["error"] == "No URL"


async def test_a_keyless_runtime_lists_its_models_with_no_authorization_header(clean):
    clean.setenv("LLAMACPP_URL", "http://127.0.0.1:9931")
    seen = []

    def answer(request):
        seen.append((str(request.url), dict(request.headers)))
        return listing("served-fixture")

    models = await providers.fetch_compatible_models(
        "llamacpp", transport=httpx.MockTransport(answer)
    )
    assert [m["id"] for m in models] == ["served-fixture"]
    assert seen[0][0] == "http://127.0.0.1:9931/v1/models"
    assert "authorization" not in seen[0][1]
    status = {p["name"]: p for p in providers.get_provider_status()["providers"]}
    assert status["llamacpp"]["configured"] and status["llamacpp"]["local"]
    assert status["llamacpp"]["base_url"] == "http://127.0.0.1:9931/v1"
    assert status["llamacpp"]["default_model"] == "served-fixture"
    assert providers.get_default_model("llamacpp") == "served-fixture"
    assert "vllm" not in status and "lmstudio" not in status


async def test_a_runtime_started_with_a_key_gets_it_as_a_bearer_token(clean):
    credential = run_time_credential()
    clean.setenv("VLLM_URL", "http://127.0.0.1:8000/v1")
    clean.setenv("VLLM_API_KEY", credential)
    seen = []

    def answer(request):
        seen.append(request.headers.get("authorization"))
        return listing("org/served-fixture")

    models = await providers.fetch_compatible_models("vllm", transport=httpx.MockTransport(answer))
    assert [m["id"] for m in models] == ["org/served-fixture"]
    assert seen == [f"Bearer {credential}"]


async def test_a_new_url_is_read_afresh_not_from_the_old_servers_cache(clean):
    clean.setenv("LMSTUDIO_URL", "http://127.0.0.1:1234")
    first = httpx.MockTransport(lambda request: listing("first-fixture"))
    await providers.fetch_compatible_models("lmstudio", transport=first)
    clean.setenv("LMSTUDIO_URL", "http://10.0.0.9:1234")
    assert providers.compatible_models("lmstudio") == []  # not the other server's list
    second = httpx.MockTransport(lambda request: listing("second-fixture"))
    models = await providers.fetch_compatible_models("lmstudio", transport=second)
    assert [m["id"] for m in models] == ["second-fixture"]


async def test_a_local_list_is_kept_seconds_not_an_hour(clean):
    # A model loaded or unloaded in LM Studio shows up on the next read after a short
    # wait, while a hosted provider's list is still kept an hour.
    clean.setenv("LMSTUDIO_URL", "http://127.0.0.1:1234")
    served = ["first-fixture"]
    transport = httpx.MockTransport(lambda request: listing(*served))
    now = [1_000_000.0]
    clean.setattr(providers.time, "time", lambda: now[0])
    await providers.fetch_compatible_models("lmstudio", transport=transport)
    served[0] = "second-fixture"
    now[0] += providers.LOCAL_MODELS_SECONDS - 1
    models = await providers.fetch_compatible_models("lmstudio", transport=transport)
    assert [m["id"] for m in models] == ["first-fixture"]
    now[0] += 2
    models = await providers.fetch_compatible_models("lmstudio", transport=transport)
    assert [m["id"] for m in models] == ["second-fixture"]
    assert providers.LOCAL_MODELS_SECONDS < providers.LIVE_MODELS_SECONDS


def test_auto_picks_a_local_runtime_after_every_hosted_key_in_order(clean):
    clean.setenv("LMSTUDIO_URL", "http://127.0.0.1:1234")
    assert providers.create_provider().provider_name == "lmstudio"
    clean.setenv("VLLM_URL", "http://127.0.0.1:8000")
    assert providers.create_provider().provider_name == "vllm"
    clean.setenv("LLAMACPP_URL", "http://127.0.0.1:9931")
    assert providers.create_provider().provider_name == "llamacpp"
    assert providers.get_provider_status()["active"] == "llamacpp"
    clean.setenv("XAI_API_KEY", run_time_credential())
    assert providers.create_provider().provider_name == "xai"  # a hosted key comes first


def completion(text):
    return {
        "id": "c",
        "object": "chat.completion",
        "created": 0,
        "model": "served-fixture",
        "choices": [
            {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}
        ],
        "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4},
    }


def test_a_keyless_provider_sends_no_authorization_on_its_calls(clean):
    # The SDK's own client (httpx2) with the real request hook; only the transport is mocked.
    clean.setenv("LLAMACPP_URL", "http://127.0.0.1:9931")
    seen = []

    def answer(request):
        seen.append((str(request.url), request.headers.get("authorization")))
        if request.url.path.endswith("/chat/completions"):
            return httpx2.Response(200, json=completion("salam"))
        return httpx2.Response(200, json={"object": "list", "data": [{"id": "served-fixture"}]})

    real = providers._keyless_http_client
    clean.setattr(
        providers,
        "_keyless_http_client",
        lambda transport=None: real(transport=httpx2.MockTransport(answer)),
    )
    provider = providers.create_provider(provider="llamacpp")
    assert provider.provider_name == "llamacpp" and providers.weak_tier(provider)
    provider._client.models.list()
    response = provider.create("served-fixture", 64, "system", [{"role": "user", "content": "hi"}])
    assert seen[0] == ("http://127.0.0.1:9931/v1/models", None)
    assert seen[1] == ("http://127.0.0.1:9931/v1/chat/completions", None)
    assert "salam" in json.dumps([getattr(b, "text", "") for b in response.content])


def test_a_keyed_provider_sends_its_key(clean):
    credential = run_time_credential()
    clean.setenv("VLLM_URL", "http://127.0.0.1:8000")
    clean.setenv("VLLM_API_KEY", credential)
    provider = providers.create_provider(provider="vllm")
    seen = []

    def answer(request):
        seen.append(request.headers.get("authorization"))
        return httpx2.Response(200, json={"object": "list", "data": [{"id": "org/fixture"}]})

    client = provider._client.with_options(
        http_client=httpx2.Client(transport=httpx2.MockTransport(answer), trust_env=False)
    )
    client.models.list()
    assert seen == [f"Bearer {credential}"]


def test_local_models_are_free_whatever_they_are_called(clean):
    clean.setenv("MIZAN_PRICE_OVERRIDES", "")
    provider = providers.OpenAICompatibleProvider(
        "",
        base_url="http://127.0.0.1:8000/v1",
        provider_name="vllm",
        price_prefix="local",
        keyless=True,
    )
    assert provider._priced("org/served-fixture") == "local/org/served-fixture"
    assert provider._priced("served-fixture") == "local/served-fixture"
    assert prices.lookup("local/org/served-fixture") == (0.0, 0.0)
    assert prices.estimate_cost("local/served-fixture", 10_000, 10_000) == 0.0


def test_only_a_local_runtimes_own_calls_are_admitted_free(clean, monkeypatch):
    from api import iqtisad

    clean.setenv("MIZAN_PRICE_OVERRIDES", "")
    admitted = []
    monkeypatch.setattr(iqtisad, "admit", lambda model, *args, **kw: admitted.append(model))
    providers._admit("local/served-fixture", 10, None, local=True)
    # The same name chosen for a paid provider's model is priced as an unknown model.
    providers._admit("local/served-fixture", 10, None)
    providers._admit("LOCAL/served-fixture", 10, None)
    assert admitted[0] == "local/served-fixture"
    assert all(prices.lookup(name) != (0.0, 0.0) for name in admitted[1:])


async def test_a_local_runtime_that_does_not_answer_holds_the_settings_page_briefly(
    clean, monkeypatch
):
    clean.setenv("VLLM_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(providers, "_LIVE_MODELS", {})
    waits = []

    class Recorded(httpx.AsyncClient):
        def __init__(self, *args, timeout=None, **kwargs):
            waits.append(timeout)
            super().__init__(*args, timeout=timeout, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", Recorded)
    assert await providers.fetch_compatible_models("vllm") == []
    assert waits == [providers.LOCAL_MODELS_TIMEOUT] and providers.LOCAL_MODELS_TIMEOUT <= 5


def test_runtime_settings_hold_the_urls_and_seal_the_keys(clean, tmp_path):
    clean.setenv("MIZAN_DATA_DIR", str(tmp_path))
    for url, key in zip(URLS, KEYS, strict=True):
        assert (rs.BY_KEY[url].kind, rs.BY_KEY[url].apply) == ("url", "provider")
        assert (rs.BY_KEY[key].kind, rs.BY_KEY[key].apply) == ("secret", "provider")
    assert set(LOCAL) <= set(rs.BY_KEY["LLM_PROVIDER"].choices)
    assert (
        rs.normalize(rs.BY_KEY["VLLM_URL"], "http://192.168.1.20:8000")
        == "http://192.168.1.20:8000"
    )
    # A URL carrying a password, built at run time (no credential-shaped literal in the file).
    with_userinfo = "http://someone:" + run_time_credential() + "@127.0.0.1:8000"
    for bad in (with_userinfo, "http://127.0.0.1:8000/?k=1", "file:///x"):
        with pytest.raises(ValueError):
            rs.normalize(rs.BY_KEY["VLLM_URL"], bad)
    credential = run_time_credential()
    vllm_url, vllm_key = URLS[1], KEYS[1]
    change = rs.update({vllm_url: "http://127.0.0.1:8000", vllm_key: credential}, "root")
    assert change.provider_changed and rs.os.environ["VLLM_API_KEY"] == credential
    raw = (tmp_path / "runtime_settings.json").read_text()
    assert credential not in raw and json.loads(raw)["values"]["VLLM_API_KEY"]["sealed"]
    assert credential not in json.dumps(rs.public_view())
    rs.update({"VLLM_URL": None, "VLLM_API_KEY": None}, "root")
    assert "VLLM_API_KEY" not in rs.os.environ
