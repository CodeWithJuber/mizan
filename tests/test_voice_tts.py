"""Loop 12 slice 1: TTS for normal users (BYO paid engine), voice registry
(original/consented only, no real-person clones), STT hint + provenance.
Mock engines only — no downloads, no network, no fake audio in production code.
"""

import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

os.environ.setdefault("MIZAN_BYO_MASTER_KEY", "")

from api import voice_tts  # noqa: E402
from byo.store import ByoStore  # noqa: E402
from perception import sama, tts  # noqa: E402
from security.auth import TokenPayload  # noqa: E402


def _user(roles=("user",)):
    return TokenPayload(
        user_id="u1", username="u1", roles=list(roles), exp=9999999999, iat=0, jti="t"
    )


class MockEngine:
    name = "mock-tts"
    model = "mock-model-1"
    paid = True
    media_type = "audio/mpeg"

    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    async def synthesize(self, *, text, language, voice, api_key):
        self.calls.append(
            {"text": text, "language": language, "voice": voice.voice_id, "key": api_key}
        )
        if self.fail:
            raise tts.TtsUnavailable("mock engine down")
        return b"ID3-mock-audio"


@pytest.fixture
def store(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet

    monkeypatch.setenv("MIZAN_BYO_MASTER_KEY", Fernet.generate_key().decode())
    return ByoStore(str(tmp_path / "byo.db"))


def _client(store, engine, roles=("user",)):
    app = FastAPI()
    app.include_router(voice_tts.router)
    app.dependency_overrides[voice_tts.require_voice_auth] = lambda: _user(roles)
    app.dependency_overrides[voice_tts.get_store] = lambda: store
    app.dependency_overrides[voice_tts.get_engine] = lambda: engine
    return TestClient(app, raise_server_exceptions=False)


def test_tts_normal_user_with_byo_key_and_ledger(store):
    store.put_key("u1", "elevenlabs", "sk-test-12345678")
    engine = MockEngine()
    r = _client(store, engine).post(
        "/api/voice/tts", json={"text": "Assalamu alaikum", "language": "hinglish"}
    )
    assert r.status_code == 200, r.text
    assert r.content == b"ID3-mock-audio"
    assert engine.calls[0]["language"] == "hi-latn"  # hinglish normalised
    assert engine.calls[0]["key"] == "sk-test-12345678"  # user's own key, not server's
    usage = store.list_usage("u1")
    assert len(usage) == 1
    assert usage[0]["provider"] == "elevenlabs"
    assert usage[0]["input_tokens"] == len("Assalamu alaikum")  # chars, labelled estimate
    assert usage[0]["tokens_estimated"] is True
    assert r.headers["x-mizan-tts-engine"] == "mock-tts"
    assert r.headers["x-mizan-tts-language"] == "hi-latn"


@pytest.mark.parametrize("lang", ["ar", "ur", "en", "hinglish", "hi-latn"])
def test_tts_languages(store, lang):
    store.put_key("u1", "elevenlabs", "sk-test-12345678")
    r = _client(store, MockEngine()).post(
        "/api/voice/tts", json={"text": "salam", "language": lang}
    )
    assert r.status_code == 200, r.text


def test_tts_no_key_honest_unavailable_not_fake_audio(store, monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    r = _client(store, MockEngine()).post(
        "/api/voice/tts", json={"text": "salam", "language": "en"}
    )
    assert r.status_code == 503
    assert "BYO" in r.text or "key" in r.text.lower()
    assert store.list_usage("u1") == []  # no charge for nothing


def test_tts_server_key_still_admin_only(store, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "server-key-123456")
    r = _client(store, MockEngine(), roles=("user",)).post(
        "/api/voice/tts", json={"text": "salam", "language": "en"}
    )
    assert r.status_code == 503  # normal user must not spend server key
    r = _client(store, MockEngine(), roles=("admin",)).post(
        "/api/voice/tts", json={"text": "salam", "language": "en"}
    )
    assert r.status_code == 200, r.text


def test_tts_text_cap_and_empty(store):
    store.put_key("u1", "elevenlabs", "sk-test-12345678")
    c = _client(store, MockEngine())
    assert c.post("/api/voice/tts", json={"text": "x" * (tts.MAX_TTS_CHARS + 1)}).status_code == 422
    assert c.post("/api/voice/tts", json={"text": "   "}).status_code == 422
    assert c.post("/api/voice/tts", json={"text": "salam", "language": "fr"}).status_code == 422


def test_tts_engine_failure_honest_503_no_ledger(store):
    store.put_key("u1", "elevenlabs", "sk-test-12345678")
    r = _client(store, MockEngine(fail=True)).post(
        "/api/voice/tts", json={"text": "salam", "language": "en"}
    )
    assert r.status_code == 503
    assert "mock engine down" in r.text
    assert store.list_usage("u1") == []


def test_clone_of_real_person_rejected(store):
    store.put_key("u1", "elevenlabs", "sk-test-12345678")
    c = _client(store, MockEngine())
    r = c.post(
        "/api/voice/tts",
        json={"text": "salam", "language": "ar", "clone_of": "a famous Qari"},
    )
    assert r.status_code == 422
    assert "clon" in r.text.lower()
    r = c.post("/api/voice/tts", json={"text": "salam", "voice_id": "sudais-clone"})
    assert r.status_code == 422  # unknown/unregistered voice never synthesised


def test_registry_only_original_or_consented():
    voices = tts.list_voices()
    assert voices and all(v.kind in ("original_synthetic", "consented_narrator") for v in voices)
    with pytest.raises(tts.VoiceRejected):
        tts.register_voice(tts.VoiceEntry("x1", "X", "clone", "prov-1", consent_basis="none"))
    with pytest.raises(tts.VoiceRejected):
        tts.register_voice(
            tts.VoiceEntry("x2", "X", "consented_narrator", "prov-2", consent_basis="")
        )
    ok = tts.register_voice(
        tts.VoiceEntry(
            "narrator-test",
            "Test narrator",
            "consented_narrator",
            "prov-3",
            consent_basis="written consent on file (test)",
        )
    )
    assert ok.voice_id == "narrator-test"


def test_voices_endpoint_lists_registry(store):
    r = _client(store, MockEngine()).get("/api/voice/tts/voices")
    assert r.status_code == 200
    body = r.json()
    assert body["languages"] == ["ar", "ur", "en", "hi-latn"]
    assert body["max_chars"] == tts.MAX_TTS_CHARS
    assert all("provider_voice_id" not in v for v in body["voices"])


def test_stt_language_hint_and_provenance(monkeypatch):
    """Hint reaches Whisper; Heard carries engine/language/confidence provenance."""
    import asyncio
    from types import SimpleNamespace

    import numpy as np

    seen = {}

    class FakeModel:
        def detect_language(self, audio, vad_filter):
            return "hi", 0.4, [("hi", 0.4), ("ur", 0.35), ("en", 0.25)]

        def transcribe(self, audio, **options):
            seen.update(options)
            info = SimpleNamespace(language=options["language"], language_probability=0.87)
            return iter([SimpleNamespace(text=" salam ")]), info

    monkeypatch.setattr(sama, "available", lambda: True)
    monkeypatch.setattr(sama, "_load", lambda: FakeModel())
    monkeypatch.setattr(sama, "_decode", lambda audio: np.zeros(16_000, dtype=np.float32))

    class Store:
        def __init__(self):
            self.data = {}

        def get(self, k, d=None):
            return self.data.get(k, d)

        def put(self, k, v):
            self.data[k] = v

    heard = asyncio.run(
        sama.hear(b"x", "audio/webm", owner="u1", store=Store(), language_hint="ur")
    )
    assert seen["language"] == "ur"  # explicit hint wins over detection
    assert heard.text == "salam"
    prov = heard.provenance()
    assert prov["engine"] == "faster-whisper"
    assert prov["language"] == "ur"
    assert prov["language_hint"] == "ur"
    assert prov["language_probability"] == 0.87
    assert "not transcript accuracy" in prov["confidence_note"]


def test_stt_bad_hint_rejected():
    import asyncio

    with pytest.raises(sama.HearingError):
        asyncio.run(sama.hear(b"x", "audio/webm", owner="u1", store=None, language_hint="fr"))
