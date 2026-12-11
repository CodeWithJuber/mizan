"""Shared helpers for the finished-files tests (docs/files.md): a signed-in API,
MIZAN's Quran source offline with a real ayah, the Quran and hadith texts the
scripture check reads, and a person's kept image."""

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


# Al-Ikhlas 112:2-4 in the same edition (read 11 Dec 2026), for the tests that quote a run.
IKHLAS_AYAHS = {
    1: IKHLAS_1,
    2: "ٱللَّهُ ٱلصَّمَدُ",
    3: "لَمْ يَلِدْ وَلَمْ يُولَدْ",
    4: "وَلَمْ يَكُن لَّهُۥ كُفُوًا أَحَدٌۢ",
}


def offline_quran(monkeypatch) -> list:
    """``quran.fetch`` answers Al-Ikhlas (112:1-4) from the text above; every reference
    asked is kept as (surah, first ayah, language)."""
    from tadbir import quran

    asked: list = []

    async def fetch(reference, language):
        asked.append((reference.surah, reference.start, language))
        if reference.surah != 112:
            raise quran.QuranUnavailable("only Al-Ikhlas is offline")
        first = reference.start or 1
        last = reference.end or (reference.start or 4)
        if reference.start is None:
            last = 4
        numbers = [n for n in IKHLAS_AYAHS if first <= n <= last]
        if not numbers:
            raise quran.QuranUnavailable("no such ayah offline")
        return {
            "reference": f"Quran 112:{first}" if first == last else f"Quran 112:{first}-{last}",
            "surah": 112,
            "surah_name": "Al-Ikhlas",
            "surah_arabic": "الإخلاص",
            "ayahs": [
                {"number": n, "arabic": IKHLAS_AYAHS[n], "translation": IKHLAS_1_EN}
                for n in numbers
            ],
            "translation": "Saheeh International",
            "source": "quran.com",
            "shown": (first, last),
            "requested": last - first + 1,
            "total": 4,
        }

    monkeypatch.setattr(quran, "fetch", fetch)
    return asked


# Al-Fatiha 1:1 and Al-Ikhlas 112:1-4 in the five editions Fihris keeps, as
# api.alquran.cloud gives them (quran-simple-clean, en.transliteration, en.sahih,
# ur.jalandhry, hi.hindi; read 11 Dec 2026).
QURAN_ROWS = {
    "ar": [
        (1, 1, "بسم الله الرحمن الرحيم"),
        (112, 1, "بسم الله الرحمن الرحيم قل هو الله أحد"),
        (112, 2, "الله الصمد"),
        (112, 3, "لم يلد ولم يولد"),
        (112, 4, "ولم يكن له كفوا أحد"),
    ],
    "tr": [
        (1, 1, "Bismillaahir Rahmaanir Raheem"),
        (112, 1, "Qul huwal laahu ahad"),
        (112, 2, "Allah hus-samad"),
        (112, 3, "Lam yalid wa lam yoolad"),
        (112, 4, "Wa lam yakul-lahu kufuwan ahad"),
    ],
    "en": [
        (1, 1, "In the name of Allah, the Entirely Merciful, the Especially Merciful."),
        (112, 1, 'Say, "He is Allah, [who is] One,'),
        (112, 2, "Allah, the Eternal Refuge."),
        (112, 3, "He neither begets nor is born,"),
        (112, 4, 'Nor is there to Him any equivalent."'),
    ],
    "ur": [
        (1, 1, "شروع الله کا نام لے کر جو بڑا مہربان نہایت رحم والا ہے"),
        (112, 1, "کہو کہ وہ (ذات پاک جس کا نام) الله (ہے) ایک ہے"),
        (112, 2, "معبود برحق جو بےنیاز ہے"),
        (112, 3, "نہ کسی کا باپ ہے اور نہ کسی کا بیٹا"),
        (112, 4, "اور کوئی اس کا ہمسر نہیں"),
    ],
    "hi": [
        (1, 1, "अल्लाह के नाम से जो रहमान व रहीम है।"),
        (112, 1, "(ऐ रसूल) तुम कह दो कि ख़ुदा एक है"),
        (112, 2, "ख़ुदा बरहक़ बेनियाज़ है"),
        (112, 3, "न उसने किसी को जना न उसको किसी ने जना,"),
        (112, 4, "और उसका कोई हमसर नहीं"),
    ],
}
# Two narrations as hadith-api's English editions give them (eng-bukhari,
# eng-ibnmajah; read 11 Dec 2026).
HADITHS = [
    (
        "bukhari",
        1,
        "Narrated 'Umar bin Al-Khattab: I heard Allah's Messenger (ﷺ) saying, \"The reward "
        "of deeds depends upon the intentions and every person will get the reward according "
        "to what he has intended. So whoever emigrated for worldly benefits or for a woman to "
        "marry, his emigration was for what he emigrated for",
    ),
    (
        "ibnmajah",
        66,
        "It was narrated from Anas bin Malik that:\"The Messenger of Allah (ﷺ) said: 'None of "
        'you truly believes until he loves for his brother" or he said "for his neighbor, '
        "what he loves for himself",
    ),
]


def scripture_sources(monkeypatch):
    """MIZAN's Quran editions and hadith books, holding only the rows above, as if
    they were read (``scripture.sources``); the built sources."""
    from sinaah import quotes, scripture
    from tadbir import iqtibas

    quran = iqtibas.build(QURAN_ROWS)
    built = scripture.Sources(quran, quotes.holdings(quran, HADITHS))

    async def sources():
        return built

    monkeypatch.setattr(scripture, "sources", sources)
    return built


# A double for ayah 9:30: the index and the source hold, under that number, the words of
# Al-Ikhlas 112:1-3 (the real 9:30 is not in these tests; only its number matters to them).
DOUBLE_930 = "قل هو الله أحد الله الصمد لم يلد ولم يولد"
DOUBLE_930_WRITTEN = "قُلْ هُوَ ٱللَّهُ أَحَدٌ ٱللَّهُ ٱلصَّمَدُ لَمْ يَلِدْ وَلَمْ يُولَدْ"


def with_ayah_930(monkeypatch) -> None:
    """``scripture.sources`` and ``quran.fetch`` also hold the double of 9:30 above."""
    from sinaah import quotes, scripture
    from tadbir import iqtibas, quran

    rows = {
        view: [*rows, (9, 30, DOUBLE_930 if view == "ar" else "double")]
        for view, rows in QURAN_ROWS.items()
    }
    built_quran = iqtibas.build(rows)
    built = scripture.Sources(built_quran, quotes.holdings(built_quran, HADITHS))

    async def sources():
        return built

    monkeypatch.setattr(scripture, "sources", sources)
    held = quran.fetch

    async def fetch(reference, language):
        if reference.surah != 9:
            return await held(reference, language)
        return {
            "reference": "Quran 9:30",
            "surah": 9,
            "surah_name": "At-Tawbah",
            "ayahs": [{"number": 30, "arabic": DOUBLE_930_WRITTEN, "translation": "double"}],
            "translation": "double",
            "source": "double",
            "shown": (30, 30),
            "requested": 1,
            "total": 1,
        }

    monkeypatch.setattr(quran, "fetch", fetch)


def quran_index(monkeypatch) -> None:
    """MIZAN's Quran and hadith texts as if their editions were read (the rows above)."""
    scripture_sources(monkeypatch)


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
