"""Text-to-speech for normal users (Loop 12 slice 1).

Honest state: there is no permissive local TTS engine bundled in this repo
today. The only engine wired is ElevenLabs (paid, optional ``voice`` extra;
the SDK is not bundled AGPL/CC-BY-NC code, it is a hosted API). A normal user
spends *their own* BYO ElevenLabs key; the server key stays admin-only so a
signed-in user cannot spend the operator's money. When no key/engine is
available the API says so (503) — it never fabricates audio.

Voice registry rule (Juber, standing): only original synthetic voices or
narrators with recorded consent. Cloning a real person — a Qari above all —
is rejected, always, with the reason stated.

Adding a permissive local engine later (e.g. Piper, MIT, with a voice whose
own licence permits the intended use — check the voice, not just the code):
implement ``synthesize`` below, set ``paid = False``, register its voices
here, and return it from ``api.voice_tts.get_engine``. No route change needed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

MAX_TTS_CHARS = 2000
LANGUAGES = ("ar", "ur", "en", "hi-latn")
_LANGUAGE_ALIASES = {"hinglish": "hi-latn", "hi": "hi-latn", "roman-urdu": "hi-latn"}


class TtsUnavailable(RuntimeError):
    """No engine/key can synthesise right now; the caller must say so honestly."""


class VoiceRejected(ValueError):
    """The requested voice is not in the registry, or is a real-person clone."""


def normalise_language(language: str | None) -> str:
    lang = (language or "en").strip().lower()
    lang = _LANGUAGE_ALIASES.get(lang, lang)
    if lang not in LANGUAGES:
        raise VoiceRejected(
            f"language must be one of {', '.join(LANGUAGES)} (or 'hinglish'), not {language!r}"
        )
    return lang


@dataclass(frozen=True)
class VoiceEntry:
    voice_id: str  # registry id the API exposes
    name: str
    kind: str  # "original_synthetic" | "consented_narrator" — nothing else registers
    provider_voice_id: str  # engine-side id; never returned by the API
    consent_basis: str = ""  # required for consented_narrator

    def public(self) -> dict:
        return {"voice_id": self.voice_id, "name": self.name, "kind": self.kind}


_REGISTRY: dict[str, VoiceEntry] = {}


def register_voice(entry: VoiceEntry) -> VoiceEntry:
    if entry.kind not in ("original_synthetic", "consented_narrator"):
        raise VoiceRejected(
            "only original synthetic voices or consented narrators can be registered; "
            f"{entry.kind!r} voices (including clones of real people) are never allowed"
        )
    if entry.kind == "consented_narrator" and not entry.consent_basis.strip():
        raise VoiceRejected("a consented narrator needs a recorded consent basis")
    if not entry.voice_id.strip() or not entry.provider_voice_id.strip():
        raise VoiceRejected("voice_id and provider_voice_id are required")
    _REGISTRY[entry.voice_id] = entry
    return entry


def list_voices() -> list[VoiceEntry]:
    return list(_REGISTRY.values())


def get_voice(voice_id: str | None) -> VoiceEntry:
    if not voice_id:
        return next(iter(_REGISTRY.values()))
    entry = _REGISTRY.get(voice_id)
    if entry is None:
        raise VoiceRejected(
            f"voice {voice_id!r} is not registered; only original or consented "
            "narrator voices are available — clones of real people are never synthesised"
        )
    return entry


# The one stock voice the old admin-only path used. It is a provider stock
# (synthetic) voice, not a clone of a named person; the operator can point
# MIZAN_TTS_VOICE_ID at a consented narrator's provider id instead.
register_voice(
    VoiceEntry(
        voice_id="mizan-narrator",
        name="MIZAN narrator (original synthetic)",
        kind="original_synthetic",
        provider_voice_id=os.getenv("MIZAN_TTS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM"),
        consent_basis="provider stock synthetic voice; not a clone of a real person",
    )
)


class ElevenLabsEngine:
    """Paid hosted engine. ``api_key`` is the caller's BYO key, or the server
    key for an admin — resolved by the route, never read from env here."""

    name = "elevenlabs"
    paid = True
    media_type = "audio/mpeg"

    @property
    def model(self) -> str:
        return os.getenv("MIZAN_TTS_MODEL", "eleven_multilingual_v2")

    async def synthesize(
        self, *, text: str, language: str, voice: VoiceEntry, api_key: str | None
    ) -> bytes:
        if not api_key:
            raise TtsUnavailable("no ElevenLabs key available for this request")
        try:
            from elevenlabs import ElevenLabs
        except ImportError as exc:
            raise TtsUnavailable(
                "the ElevenLabs SDK is not installed on this server "
                '(install the "voice" extra); no audio was generated'
            ) from exc
        try:
            client = ElevenLabs(api_key=api_key)
            chunks = client.text_to_speech.convert(
                text=text,
                voice_id=voice.provider_voice_id,
                model_id=self.model,
            )
            audio = b"".join(chunks)
        except Exception as exc:  # provider/network failure: honest, no fake audio
            raise TtsUnavailable(f"ElevenLabs synthesis failed: {exc}") from exc
        if not audio:
            raise TtsUnavailable("ElevenLabs returned no audio")
        return audio
