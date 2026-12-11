"""
Voice Processing (Sama' - سَمْع)
===================================

"Say: He is the one who created you and made for you hearing and vision and hearts" — Quran 67:23

Text-to-Speech and Speech-to-Text with multiple backends.
"""

import logging
import os
from typing import cast

logger = logging.getLogger("mizan.voice")


def _may_pay() -> bool:
    """Only an administrator's request spends the server's speech keys: these calls
    are billed per use outside Iqtisad. Anyone else's recording is heard by Sama'
    (``perception/sama.py``) on MIZAN's own server, within their day's seconds."""
    from security.auth import request_has_role

    return bool(request_has_role("admin"))


class VoiceProcessor:
    """
    Voice I/O processor.
    Supports ElevenLabs for TTS and Whisper for STT.
    """

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self._elevenlabs_key = os.getenv("ELEVENLABS_API_KEY", "")
        self._openai_key = os.getenv("OPENAI_API_KEY", "")

    async def text_to_speech(self, text: str, voice: str = "default") -> bytes | None:
        """Convert text to speech audio bytes (administrators only: a paid service)."""
        if self._elevenlabs_key and _may_pay():
            return await self._tts_elevenlabs(text, voice)
        return None

    async def speech_to_text(self, audio_bytes: bytes) -> str | None:
        """Convert speech audio to text (administrators only: a paid service).

        Everyone else has Sama' (``perception/sama.py``), on MIZAN's own server.
        """
        if self._openai_key and _may_pay():
            return await self._stt_whisper(audio_bytes)
        return None

    async def _tts_elevenlabs(self, text: str, voice: str) -> bytes | None:
        """Text-to-Speech via ElevenLabs"""
        try:
            from elevenlabs import ElevenLabs

            client = ElevenLabs(api_key=self._elevenlabs_key)

            audio_generator = client.text_to_speech.convert(
                text=text[:5000],
                voice_id=voice if voice != "default" else "21m00Tcm4TlvDq8ikWAM",
                # Multilingual (incl. Arabic, Urdu, Hindi); eleven_monolingual_v1
                # was English-only and is legacy. MIZAN_TTS_MODEL overrides it.
                model_id=os.getenv("MIZAN_TTS_MODEL", "eleven_multilingual_v2"),
            )

            # Collect audio bytes
            audio_bytes = b""
            for chunk in audio_generator:
                audio_bytes += chunk

            return audio_bytes

        except ImportError:
            logger.warning("[VOICE] elevenlabs not installed")
            return None
        except Exception as e:
            logger.error(f"[VOICE] ElevenLabs TTS failed: {e}")
            return None

    async def _stt_whisper(self, audio_bytes: bytes) -> str | None:
        """Speech-to-Text via OpenAI Whisper API"""
        try:
            import httpx

            async with httpx.AsyncClient(timeout=60) as client:
                response = await client.post(
                    "https://api.openai.com/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {self._openai_key}"},
                    files={"file": ("audio.wav", audio_bytes, "audio/wav")},
                    data={"model": os.getenv("MIZAN_STT_MODEL", "gpt-4o-transcribe")},
                )

                if response.status_code == 200:
                    return cast(str | None, response.json().get("text", ""))
                else:
                    logger.error(f"[VOICE] Whisper API error: {response.text}")
                    return None

        except Exception as e:
            logger.error(f"[VOICE] Whisper STT failed: {e}")
            return None
