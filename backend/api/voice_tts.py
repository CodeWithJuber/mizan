"""TTS API for normal users (Loop 12 slice 1).

    GET  /api/voice/tts/voices   registry (original/consented only) + languages
    POST /api/voice/tts          text -> audio, auth-gated for every signed-in
                                 user (not admin-only)

Spend rule: a paid engine runs on the caller's own BYO key; the server key is
admin-only. No key / no engine = honest 503, never fabricated audio. Paid
runs write a usage-ledger entry (characters as estimated units, labelled).
Cloning a real person is rejected with the reason.
"""

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field

from api.artifacts import require_auth as _delegate_require_auth
from api.byo import get_store
from byo.store import ByoStore
from perception import tts
from security.auth import TokenPayload

router = APIRouter(prefix="/api/voice/tts", tags=["voice"])


async def require_voice_auth(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> TokenPayload:
    if not authorization and not x_api_key:
        raise HTTPException(401, "Authentication required")
    return await _delegate_require_auth(authorization=authorization, x_api_key=x_api_key)


def get_engine():
    return tts.ElevenLabsEngine()


class TtsIn(BaseModel):
    text: str = Field(min_length=1, max_length=tts.MAX_TTS_CHARS)
    language: str = "en"
    voice_id: str | None = None
    clone_of: str | None = None


@router.get("/voices")
async def voices(user: TokenPayload = Depends(require_voice_auth)):
    return {
        "voices": [v.public() for v in tts.list_voices()],
        "languages": list(tts.LANGUAGES),
        "max_chars": tts.MAX_TTS_CHARS,
        "clone_policy": "clones of real people are never synthesised",
    }


@router.post("")
async def synthesise(
    body: TtsIn,
    user: TokenPayload = Depends(require_voice_auth),
    store: ByoStore = Depends(get_store),
    engine=Depends(get_engine),
):
    if body.clone_of:
        raise HTTPException(
            422,
            "voice cloning of a real person is not allowed in MIZAN; "
            "choose an original or consented narrator voice",
        )
    text = body.text.strip()
    if not text:
        raise HTTPException(422, "text is empty")
    try:
        language = tts.normalise_language(body.language)
        voice = tts.get_voice(body.voice_id)
    except tts.VoiceRejected as exc:
        raise HTTPException(422, str(exc)) from exc

    api_key: str | None = None
    if engine.paid:
        api_key = store.get_key(user.user_id, "elevenlabs")
        if not api_key and user.has_role("admin"):
            api_key = os.getenv("ELEVENLABS_API_KEY", "").strip() or None
        if not api_key:
            raise HTTPException(
                503,
                "text-to-speech needs your own ElevenLabs key (BYO, "
                "PUT /api/byo/keys/elevenlabs); no audio was generated",
            )
        check = store.check_before_run(user.user_id, None)
        if not check["allowed"]:
            raise HTTPException(402, check["reason"])

    try:
        audio = await engine.synthesize(text=text, language=language, voice=voice, api_key=api_key)
    except tts.TtsUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc

    headers = {
        "X-Mizan-Tts-Engine": engine.name,
        "X-Mizan-Tts-Language": language,
        "X-Mizan-Tts-Voice": voice.voice_id,
    }
    if engine.paid:
        entry = store.record_usage(
            user.user_id,
            "elevenlabs",
            engine.model,
            len(text),  # characters as estimated units, labelled as such
            0,
            tokens_estimated=True,
        )
        headers["X-Mizan-Usage-Id"] = str(entry["id"])
    return Response(content=audio, media_type=engine.media_type, headers=headers)
