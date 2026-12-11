"""Shared helpers for the finished-files tests (docs/files.md): a signed-in API,
MIZAN's Quran source offline with a real ayah, and a person's kept image."""

from __future__ import annotations

import io
import secrets
from types import SimpleNamespace
from unittest.mock import AsyncMock

# Al-Ikhlas 112:1 as MIZAN's Quran source gives it (api.alquran.cloud, quran-uthmani,
# read 9 Dec 2026), the Basmala taken off as tadbir/quran.fetch does.
IKHLAS_1 = "قُلْ هُوَ ٱللَّهُ أَحَدٌ"
IKHLAS_1_PLAIN = "قل هو الله أحد"
IKHLAS_1_EN = 'Say, "He is Allah, [who is] One,'


def offline_quran(monkeypatch) -> list:
    """``quran.fetch`` answers 112:1 from the text above; every reference asked is kept."""
    from tadbir import quran

    asked: list = []

    async def fetch(reference, language):
        asked.append((reference.surah, reference.start, language))
        if (reference.surah, reference.start) != (112, 1):
            raise quran.QuranUnavailable("only 112:1 is offline")
        return {
            "reference": "Quran 112:1",
            "surah": 112,
            "surah_name": "Al-Ikhlas",
            "surah_arabic": "الإخلاص",
            "ayahs": [{"number": 1, "arabic": IKHLAS_1, "translation": IKHLAS_1_EN}],
            "translation": "Saheeh International",
            "source": "quran.com",
            "shown": (1, 1),
            "requested": 1,
            "total": 4,
        }

    monkeypatch.setattr(quran, "fetch", fetch)
    return asked


def quran_index(monkeypatch) -> None:
    """Iqtibas's Quran text, holding Al-Ikhlas only, as if its editions were read."""
    from tadbir import fihris, iqtibas

    rows = {
        "ar": [(112, 1, IKHLAS_1_PLAIN), (112, 2, "الله الصمد")],
        "tr": [(112, 1, "Qul huwa Allahu ahad"), (112, 2, "Allahu alssamad")],
        "en": [(112, 1, "Say He is Allah One"), (112, 2, "Allah the Eternal Refuge")],
        "ur": [(112, 1, "کہو کہ وہ اللہ ایک ہے"), (112, 2, "معبود برحق جو بےنیاز ہے")],
        "hi": [(112, 1, "कहो वह अल्लाह एक है"), (112, 2, "अल्लाह निरपेक्ष है")],
    }
    built = iqtibas.build({view: rows[view] for view in fihris.EDITIONS})
    monkeypatch.setattr(iqtibas, "available", lambda: built)


def picture(width: int = 40, height: int = 30, colour: str = "gold") -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(out, format="PNG")
    return out.getvalue()


def keep_picture(owner: str) -> str:
    """An image kept for ``owner`` as chat images are (Basar); its id."""
    from perception import basar

    image = basar.prepare(picture())
    basar.store(owner, image)
    return image.sha


def signed_in_api(data_dir, monkeypatch) -> SimpleNamespace:
    """The app with two people, alice and bob, each with a bearer token."""
    from fastapi.testclient import TestClient

    import api.main as main
    from memory.dhikr import DhikrMemorySystem
    from security.auth import MizanAuth

    monkeypatch.setenv("DB_PATH", str(data_dir / "artifacts.db"))
    auth = MizanAuth(secrets.token_hex(32), data_dir=str(data_dir / "users"))
    users = {
        name: auth.create_user(name, secrets.token_urlsafe(12), roles=["user"])
        for name in ("alice", "bob")
    }
    memory = DhikrMemorySystem(str(data_dir / "memory.db"))
    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setattr(main, "memory", memory)
    monkeypatch.setattr(main, "_default_agent_for", AsyncMock(return_value=None))
    headers = {
        name: {"Authorization": "Bearer " + auth.create_token(user)} for name, user in users.items()
    }
    return SimpleNamespace(
        main=main, client=TestClient(main.app), headers=headers, users=users, memory=memory
    )
