"""Quran references: MIZAN's own surah index and an authentic text source.

Ayah text is never generated or rewritten by a language model. MIZAN parses
the reference itself, validates it against the surah index (Hafs count, 6236
ayahs) and fetches the Uthmani text with a translation from the public Tanzil
based API at api.alquran.cloud. The answer quotes that text verbatim.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

import httpx

# (Latin name, Arabic name, ayah count) in mushaf order.
SURAHS: tuple[tuple[str, str, int], ...] = (
    ("Al-Fatihah", "الفاتحة", 7), ("Al-Baqarah", "البقرة", 286),
    ("Aal-Imran", "آل عمران", 200), ("An-Nisa", "النساء", 176),
    ("Al-Ma'idah", "المائدة", 120), ("Al-An'am", "الأنعام", 165),
    ("Al-A'raf", "الأعراف", 206), ("Al-Anfal", "الأنفال", 75),
    ("At-Tawbah", "التوبة", 129), ("Yunus", "يونس", 109), ("Hud", "هود", 123),
    ("Yusuf", "يوسف", 111), ("Ar-Ra'd", "الرعد", 43), ("Ibrahim", "إبراهيم", 52),
    ("Al-Hijr", "الحجر", 99), ("An-Nahl", "النحل", 128), ("Al-Isra", "الإسراء", 111),
    ("Al-Kahf", "الكهف", 110), ("Maryam", "مريم", 98), ("Ta-Ha", "طه", 135),
    ("Al-Anbiya", "الأنبياء", 112), ("Al-Hajj", "الحج", 78),
    ("Al-Mu'minun", "المؤمنون", 118), ("An-Nur", "النور", 64),
    ("Al-Furqan", "الفرقان", 77), ("Ash-Shu'ara", "الشعراء", 227),
    ("An-Naml", "النمل", 93), ("Al-Qasas", "القصص", 88),
    ("Al-Ankabut", "العنكبوت", 69), ("Ar-Rum", "الروم", 60), ("Luqman", "لقمان", 34),
    ("As-Sajdah", "السجدة", 30), ("Al-Ahzab", "الأحزاب", 73), ("Saba", "سبأ", 54),
    ("Fatir", "فاطر", 45), ("Ya-Sin", "يس", 83), ("As-Saffat", "الصافات", 182),
    ("Sad", "ص", 88), ("Az-Zumar", "الزمر", 75), ("Ghafir", "غافر", 85),
    ("Fussilat", "فصلت", 54), ("Ash-Shura", "الشورى", 53),
    ("Az-Zukhruf", "الزخرف", 89), ("Ad-Dukhan", "الدخان", 59),
    ("Al-Jathiyah", "الجاثية", 37), ("Al-Ahqaf", "الأحقاف", 35),
    ("Muhammad", "محمد", 38), ("Al-Fath", "الفتح", 29), ("Al-Hujurat", "الحجرات", 18),
    ("Qaf", "ق", 45), ("Adh-Dhariyat", "الذاريات", 60), ("At-Tur", "الطور", 49),
    ("An-Najm", "النجم", 62), ("Al-Qamar", "القمر", 55), ("Ar-Rahman", "الرحمن", 78),
    ("Al-Waqi'ah", "الواقعة", 96), ("Al-Hadid", "الحديد", 29),
    ("Al-Mujadilah", "المجادلة", 22), ("Al-Hashr", "الحشر", 24),
    ("Al-Mumtahanah", "الممتحنة", 13), ("As-Saff", "الصف", 14),
    ("Al-Jumu'ah", "الجمعة", 11), ("Al-Munafiqun", "المنافقون", 11),
    ("At-Taghabun", "التغابن", 18), ("At-Talaq", "الطلاق", 12),
    ("At-Tahrim", "التحريم", 12), ("Al-Mulk", "الملك", 30), ("Al-Qalam", "القلم", 52),
    ("Al-Haqqah", "الحاقة", 52), ("Al-Ma'arij", "المعارج", 44), ("Nuh", "نوح", 28),
    ("Al-Jinn", "الجن", 28), ("Al-Muzzammil", "المزمل", 20),
    ("Al-Muddaththir", "المدثر", 56), ("Al-Qiyamah", "القيامة", 40),
    ("Al-Insan", "الإنسان", 31), ("Al-Mursalat", "المرسلات", 50),
    ("An-Naba", "النبأ", 40), ("An-Nazi'at", "النازعات", 46), ("Abasa", "عبس", 42),
    ("At-Takwir", "التكوير", 29), ("Al-Infitar", "الانفطار", 19),
    ("Al-Mutaffifin", "المطففين", 36), ("Al-Inshiqaq", "الانشقاق", 25),
    ("Al-Buruj", "البروج", 22), ("At-Tariq", "الطارق", 17), ("Al-A'la", "الأعلى", 19),
    ("Al-Ghashiyah", "الغاشية", 26), ("Al-Fajr", "الفجر", 30), ("Al-Balad", "البلد", 20),
    ("Ash-Shams", "الشمس", 15), ("Al-Layl", "الليل", 21), ("Ad-Duha", "الضحى", 11),
    ("Ash-Sharh", "الشرح", 8), ("At-Tin", "التين", 8), ("Al-Alaq", "العلق", 19),
    ("Al-Qadr", "القدر", 5), ("Al-Bayyinah", "البينة", 8),
    ("Az-Zalzalah", "الزلزلة", 8), ("Al-Adiyat", "العاديات", 11),
    ("Al-Qari'ah", "القارعة", 11), ("At-Takathur", "التكاثر", 8), ("Al-Asr", "العصر", 3),
    ("Al-Humazah", "الهمزة", 9), ("Al-Fil", "الفيل", 5), ("Quraysh", "قريش", 4),
    ("Al-Ma'un", "الماعون", 7), ("Al-Kawthar", "الكوثر", 3),
    ("Al-Kafirun", "الكافرون", 6), ("An-Nasr", "النصر", 3), ("Al-Masad", "المسد", 5),
    ("Al-Ikhlas", "الإخلاص", 4), ("Al-Falaq", "الفلق", 5), ("An-Nas", "الناس", 6),
)  # fmt: skip

# Common alternative spellings (normalized on lookup).
ALIASES = {
    "fatiha": 1, "alhamd": 1, "baqara": 2, "imran": 3, "aliimran": 3, "nisaa": 4,
    "maida": 5, "anaam": 6, "araaf": 7, "tauba": 9, "taubah": 9, "baraah": 9,
    "younus": 10, "yousuf": 12, "raad": 13, "bani israil": 17, "baniisrail": 17,
    "kahaf": 18, "taha": 20, "mominun": 23, "muminoon": 23, "noor": 24,
    "shuara": 26, "ankaboot": 29, "room": 30, "sajda": 32, "yasin": 36, "yaseen": 36,
    "saffaat": 37, "suad": 38, "mumin": 40, "hamimsajdah": 41, "fussilat": 41,
    "shoora": 42, "zukhruf": 43, "dukhaan": 44, "jasiyah": 45, "hujraat": 49,
    "zariyat": 51, "toor": 52, "rehman": 55, "rahman": 55, "waqia": 56, "waqiah": 56,
    "mujadila": 58, "mumtahina": 60, "juma": 62, "jumma": 62, "munafiqoon": 63,
    "tahreem": 66, "haaqqa": 69, "maarij": 70, "nooh": 71, "muzammil": 73,
    "mudassir": 74, "qiyama": 75, "dahr": 76, "insaan": 76, "mursalaat": 77,
    "nabaa": 78, "naziat": 79, "abas": 80, "takweer": 81, "infitaar": 82,
    "mutaffifeen": 83, "inshiqaaq": 84, "burooj": 85, "taariq": 86, "aala": 87,
    "ghashiya": 88, "shams": 91, "lail": 92, "zuha": 93, "duha": 93, "inshirah": 94,
    "alamnashrah": 94, "teen": 95, "alaq": 96, "iqra": 96, "bayyina": 98,
    "zilzal": 99, "zilzaal": 99, "aadiyat": 100, "qaria": 101, "takasur": 102,
    "takathur": 102, "asr": 103, "humaza": 104, "feel": 105, "quraish": 106,
    "maoon": 107, "kausar": 108, "kauthar": 108, "kafiroon": 109, "kafirun": 109,
    "lahab": 111, "tabbat": 111, "ikhlaas": 112, "qulhuwallah": 112, "falak": 113,
    "naas": 114,
}  # fmt: skip

# Common Devanagari spellings.
ALIASES.update(
    {
        "फातिहा": 1, "फ़ातिहा": 1, "बकरा": 2, "बक़रा": 2, "बकरह": 2, "कहफ": 18, "कहफ़": 18,
        "यासीन": 36, "रहमान": 55, "वाकिआ": 56, "वाक़िआ": 56, "मुल्क": 67, "अस्र": 103,
        "कौसर": 108, "काफिरून": 109, "नस्र": 110, "इखलास": 112, "इख़लास": 112, "फलक": 113,
        "फ़लक़": 113, "नास": 114,
    }
)  # fmt: skip

# Common Urdu spellings.
ALIASES.update({"يسين": 36, "یٰسین": 36, "فاتحہ": 1, "بقرہ": 2, "رحمٰن": 55, "کہف": 18, "واقعہ": 56})

# Ayahs widely known by name.
NAMED_AYAHS = {
    "ayatulkursi": (2, 255),
    "ayatalkursi": (2, 255),
    "ayetelkursi": (2, 255),
    "آيةالكرسي": (2, 255),
    "آیتالکرسی": (2, 255),
}

TRANSLATIONS = {
    "en": "en.sahih",
    "hi-latn": "en.sahih",
    "ur": "ur.jalandhry",
    "hi": "hi.hindi",
    "ar": "",
}
TRANSLATION_NAMES = {
    "en.sahih": "Saheeh International",
    "ur.jalandhry": "Fateh Muhammad Jalandhry",
    "hi.hindi": "Suhel Farooq Khan and Saifur Rahman Nadwi",
}
API = "https://api.alquran.cloud/v1"
BASMALA = "بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ"
MAX_AYAHS = 10
TOTAL_AYAHS = 6236


# Urdu/Persian letter forms and hamza seats fold to one spelling for lookup.
_ARABIC_VARIANTS = str.maketrans(
    {
        "ی": "ي",
        "ى": "ي",
        "ے": "ي",
        "ک": "ك",
        "ہ": "ه",
        "ۃ": "ه",
        "ة": "ه",
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
    }
)


# The Arabic article as Latin spellings write it before a surah's name ("Al-Fatihah",
# "An-Nas", "Ash-Shams").
_ARTICLES = frozenset({"al", "an", "ash", "ad", "at", "ar", "as", "az", "adh", "aal", "ul", "el"})


def _key(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    if re.search(r"[؀-ۿ]", text):
        stripped = re.sub("[\\s\u064b-\u0652\u0670\u0640]+", "", text)
        return re.sub("^(?:سورة|سورہ|سوره)", "", stripped).translate(_ARABIC_VARIANTS)
    if re.search("[\u0900-\u097f]", text):
        return re.sub("[\\s\u093c]+", "", text).removeprefix("सूरह").removeprefix("सूरा")
    text = re.sub(r"[^a-z ]+", "", text.replace("-", " "))
    words = [w for w in text.split() if w not in {"surah", "surat", "sura", "soorah"}]
    if words and words[0] in _ARTICLES:
        words = words[1:]
    joined = "".join(words)
    joined = re.sub(r"(.)\1+", r"\1", joined)
    return joined[:-1] if joined.endswith("h") and len(joined) > 3 else joined


_INDEX: dict[str, int] = {}
for _number, (_latin, _arabic, _count) in enumerate(SURAHS, start=1):
    _INDEX[_key(_latin)] = _number
    _INDEX[_key(_arabic)] = _number
    _INDEX[_key("ال" + _arabic) if not _arabic.startswith("ال") else _key(_arabic[2:])] = _number
for _alias, _number in ALIASES.items():
    _INDEX[_key(_alias)] = _number


def surah_number(name: str) -> int | None:
    key = _key(name)
    return _INDEX.get(key) if key else None


# Only the source's own names (the Latin and Arabic names of ``SURAHS``), spellings
# folded as ``_key`` folds them: "Al-Fatiha" and "Al-Fatihah" are one name, "Noor" (an
# alias for An-Nur, and an ordinary name) is not.
_OWN: dict[str, int] = {}
for _number, (_latin, _arabic, _count) in enumerate(SURAHS, start=1):
    _OWN[_key(_latin)] = _number
    _OWN[_key(_arabic)] = _number
    _OWN[_key("ال" + _arabic) if not _arabic.startswith("ال") else _key(_arabic[2:])] = _number


def _loose(text: str) -> list[str]:
    """How people spell a surah's Latin name without the source's hyphens and vowels:
    letters only, doubled letters and "aa"/"ee"/"oo" once, e as i and o as u ("Fateha" =
    "Fatiha", "Yaseen" = "Yasin", "Noor" = "Nur"), no final h, and the article ("al",
    "an", "ash" …) taken off when it is written joined ("Alfatihah"). Every reading."""
    text = re.sub(r"[^a-z ]+", "", unicodedata.normalize("NFKC", text).lower().replace("-", " "))
    words = [w for w in text.split() if w not in {"surah", "surat", "sura", "soorah"}]
    if words and words[0] in _ARTICLES:
        words = words[1:]
    joined = re.sub(r"(.)\1+", r"\1", "".join(words)).translate(str.maketrans("eo", "iu"))
    joined = re.sub(r"(.)\1+", r"\1", joined)
    joined = joined[:-1] if joined.endswith("h") and len(joined) > 3 else joined
    found = [joined]
    for article in sorted(_ARTICLES, key=len, reverse=True):
        if (
            len(words) == 1
            and joined.startswith(article)
            and len(joined) - len(article) >= _LOOSE_LEAST
        ):
            found.append(joined[len(article) :])
    return found


_LOOSE_LEAST = 4  # a bare name this short ("Sad", "Nas", "Noor") is an ordinary word or name
_LOOSE: dict[str, int] = {}
_AMBIGUOUS: set[str] = set()
for _number, (_latin, _arabic, _count) in enumerate(SURAHS, start=1):
    _read = _loose(_latin)[0]
    if _LOOSE.setdefault(_read, _number) != _number:
        _AMBIGUOUS.add(_read)
for _read in _AMBIGUOUS:
    del _LOOSE[_read]


def _joined_article(name: str) -> bool:
    """The name is written with its article joined ("Alfatihah", "alfatiha")."""
    words = re.sub(r"[^a-z ]+", "", name.lower().replace("-", " ")).split()
    return len(words) == 1 and len(_loose(name)) > 1 and _loose(name)[1] in _LOOSE


def _loose_number(name: str) -> int | None:
    words = re.sub(r"[^a-z ]+", "", name.lower().replace("-", " ")).split()
    articled = bool(words) and words[0] in _ARTICLES
    for read in _loose(name):
        if read in _LOOSE and (articled or len(read) >= _LOOSE_LEAST):
            return _LOOSE[read]
    return None


# Devanagari read as Latin letters, one letter for each (ISO 15919 / Hunterian, without
# diacritics): the scheme Hindi names of the surahs are written in. Vowels are kept
# (a consonant with no vowel sign says "a", and a word-final one says none: schwa
# deletion), so a spelling can be read by sound (``scripture_words.spelled``) or by its
# consonants (``_skeleton``).
_DEV_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "ch", "ज": "j",
    "झ": "jh", "ञ": "n", "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t",
    "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p", "फ": "f", "ब": "b", "भ": "bh",
    "म": "m", "य": "y", "र": "r", "ल": "l", "व": "w", "श": "sh", "ष": "sh", "स": "s",
    "ह": "h",
}  # fmt: skip
_DEV_NUKTA = {"क": "q", "ख": "kh", "ग": "g", "ज": "z", "ड": "r", "ढ": "rh", "फ": "f"}
_DEV_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ii", "उ": "u", "ऊ": "uu", "ए": "e", "ऐ": "ai",
    "ओ": "o", "औ": "au", "ऑ": "o", "ऋ": "ri",
}  # fmt: skip
_DEV_SIGNS = {
    "ा": "aa", "ि": "i", "ी": "ii", "ु": "u", "ू": "uu", "े": "e", "ै": "ai", "ो": "o",
    "ौ": "au", "ॉ": "o", "ृ": "ri", "ं": "n", "ँ": "",
}  # fmt: skip


def translit(text: str) -> str:
    """Devanagari as Latin letters (lower case), other characters kept: "कुरान" is
    "kuraan", "यूसुफ" is "yuusuf", "इब्राहीम" is "ibraahiim"."""
    chars = unicodedata.normalize("NFD", text)
    out: list[str] = []
    index = 0
    while index < len(chars):
        char = chars[index]
        index += 1
        if char in _DEV_CONSONANTS:
            nukta = index < len(chars) and chars[index] == "\u093c"
            if nukta:
                index += 1
            out.append(_DEV_NUKTA[char] if nukta and char in _DEV_NUKTA else _DEV_CONSONANTS[char])
            after = chars[index] if index < len(chars) else ""
            if after in _DEV_SIGNS and after not in ("ं", "ँ"):
                continue  # its vowel sign follows and is written next
            if after == "\u094d":
                index += 1  # virama: no vowel
            elif after in _DEV_CONSONANTS or after in _DEV_VOWELS:
                out.append("a")  # inherent vowel, deleted at the end of a word
        elif char in _DEV_VOWELS:
            out.append(_DEV_VOWELS[char])
        elif char in _DEV_SIGNS:
            out.append(_DEV_SIGNS[char])
        elif char not in ("\u093c", "\u094d"):
            out.append(char)
    return "".join(out)


def _skeleton(latin: str) -> str:
    """A name's consonants, as its Latin and its Devanagari spellings share them: q, c as
    k, v as w, z as s, a digraph's h dropped, vowels, doubled letters and a final h
    dropped ("Yusuf" and "यूसुफ" are "ysf", "Maryam" and "मरयम" are "mrym")."""
    text = re.sub(r"[^a-z]", "", latin.lower())
    text = text.translate(str.maketrans("qcvz", "kkws"))
    text = re.sub(r"(?<=[bcdgjkpstr])h", "", text)
    text = re.sub(r"[aeiou]", "", text)
    text = re.sub(r"(.)\1+", r"\1", text)
    return text[:-1] if text.endswith("h") and len(text) > 2 else text


_SKELETONS: dict[str, int] = {}
_SKELETON_AMBIGUOUS: set[str] = set()
for _number, (_latin, _arabic, _count) in enumerate(SURAHS, start=1):
    _words = re.sub(r"[^a-z ]+", "", _latin.lower().replace("-", " ")).split()
    _read = _skeleton("".join(_words[1:] if _words[0] in _ARTICLES else _words))
    if _SKELETONS.setdefault(_read, _number) != _number:
        _SKELETON_AMBIGUOUS.add(_read)
for _read in _SKELETON_AMBIGUOUS:
    del _SKELETONS[_read]


def _devanagari_number(name: str) -> int | None:
    """The surah a Hindi spelling names, by its consonants against the Latin names of
    the source's own index ("यूसुफ", "मरयम", "इब्राहीम", "लुक़मान", "अल-बकरा"); None when
    two surahs share them."""
    latin = translit(re.sub(r"(?:सूरह|सूरा|सूरत)", " ", name))
    words = re.sub(r"[^a-z ]+", "", latin.replace("-", " ")).split()
    if not words:
        return None
    if words[0] in _ARTICLES:
        words = words[1:]
    return _SKELETONS.get(_skeleton("".join(words)))


_NAMED_SURAH = re.compile(
    r"\s*(?P<name>[^\d:：]+?)[\s,]*"
    r"(?:(?P<n>\d{1,3})\s*[:：]\s*(?P<a>\d{1,3})(?:\s*[-–]\s*(?P<e>\d{1,3}))?"
    r"|(?P<ayah>\d{1,3})(?:\s*[-–]\s*(?P<end>\d{1,3}))?)?\s*"
)


def named_surah(text: str) -> Reference | None:
    """The reference a whole item names by a surah's own name, written as people write
    one: with its Arabic article ("Al-Fatiha", "An-Nas"), in Arabic or Devanagari
    script, or beside an ayah ("Al-Baqarah 255", "Al-Baqarah 2:255"). A bare "Ibrahim"
    or "Noor" is a name like any other. None when the text is not exactly that. A bare
    name of four letters or more ("Fatiha", "Yasin", "Maryam") and the spellings people
    write ("Al-Fateha", "Alfatihah", "Yaseen") are read too (``_loose``); a name of three
    letters or fewer ("Sad", "Nas", "Hud") is an ordinary word or name unless it has the
    article, a number or its script."""
    match = _NAMED_SURAH.fullmatch(text or "")
    if not match:
        return None
    name = match["name"].strip()
    number = _OWN.get(_key(name))
    if number is None:
        number = _loose_number(name)
    if number is None and re.search(r"[\u0600-\u06ff\u0900-\u097f]", name):
        number = surah_number(name)  # a name written in its script, aliases included
        if number is None and re.search(r"[\u0900-\u097f]", name):
            number = _devanagari_number(name)
    if number is None:
        return None
    if match["n"] and int(match["n"]) != number:
        return None
    first = match["a"] or match["ayah"]
    last = match["e"] or match["end"]
    # A bare name is a person's name or a word ("Ibrahim", "Yusuf", "Maryam"): it is the
    # surah only with a reference context: the word surah in any script, an ayah number
    # or n:m (``first``), or the article that marks a surah's own name ("Al-Fatiha",
    # "الفاتحة", "Alfatihah").
    marked = bool(first) or re.search(rf"\b{_SURAH_WORD}", text or "", re.IGNORECASE) is not None
    if not marked:
        words = re.sub(r"[^a-z ]+", "", name.replace("-", " ").lower()).split()
        marked = (
            (bool(words) and words[0] in _ARTICLES)
            or name.startswith("ال")
            or _joined_article(name)
        )
    if not marked:
        return None
    if first is None:
        return Reference(number, None, None)
    return _validated(number, int(first), int(last or first))


@dataclass(frozen=True)
class Reference:
    surah: int
    start: int | None  # None: the whole surah
    end: int | None

    @property
    def label(self) -> str:
        name = SURAHS[self.surah - 1][0]
        if self.start is None:
            return f"Surah {name} ({self.surah})"
        span = f"{self.start}" if self.end in (None, self.start) else f"{self.start}-{self.end}"
        return f"Surah {name} {self.surah}:{span}"


_NUMERIC = re.compile(r"(?<![\d.])(\d{1,3})\s*[:：]\s*(\d{1,3})(?:\s*[-–]\s*(\d{1,3}))?(?![\d.])")
_SURAH_WORD = r"(?:surah|surat|sura|soorah|سورة|سورہ|सूरह|सूरा|सूरत)"
_AYAH_WORD = r"(?:ayah|ayat|aayat|ayaat|verse|verses|آية|آیت|آيت|आयत)"


_ORDINAL_WORDS = {
    "pehli": 1, "pahli": 1, "first": 1, "doosri": 2, "dusri": 2, "second": 2, "teesri": 3,
    "tisri": 3, "third": 3, "chauthi": 4, "fourth": 4, "paanchvi": 5, "panchvi": 5, "fifth": 5,
    "chhathi": 6, "chhati": 6, "sixth": 6, "saatvi": 7, "satvi": 7, "seventh": 7,
    "aathvi": 8, "athvi": 8, "eighth": 8, "nauvi": 9, "nauvin": 9, "ninth": 9, "dasvi": 10,
    "daswi": 10, "tenth": 10, "gyarahvi": 11, "eleventh": 11, "barahvi": 12, "twelfth": 12,
    "terahvi": 13, "tehravi": 13, "thirteenth": 13, "chaudahvi": 14, "fourteenth": 14,
    "pandrahvi": 15, "fifteenth": 15, "solahvi": 16, "sixteenth": 16, "satrahvi": 17,
    "seventeenth": 17, "atharahvi": 18, "eighteenth": 18, "unnisvi": 19, "nineteenth": 19,
    "beesvi": 20, "twentieth": 20,
}  # fmt: skip


# Words that put a count of ayahs at a surah's end ("last 3 ayat") rather
# than its start ("first 5", "pehli 5 ayaat", "5 ayaat").
_LAST_WORDS = {
    "last", "final", "aakhri", "akhri", "aakhiri", "akhiri", "aakhir", "akhir",
    "آخری", "آخر", "الأخيرة", "الاخيرة", "अंतिम", "आख़िरी", "आखिरी", "आख़री", "आखरी",
}  # fmt: skip
# The languages a translation can be asked in, by the names people write.
TRANSLATION_ASKED = {
    "ur": ("urdu", "اردو", "उर्दू"),
    "hi": ("hindi", "ہندی", "हिंदी", "हिन्दी"),
    "en": ("english", "angrezi", "انگریزی", "अंग्रेज़ी", "अंग्रेजी"),
    "ar": ("arabic", "arbi", "arabi", "عربی", "عربي", "العربية", "अरबी"),
}


def requested_translation(text: str) -> str | None:
    """The language the person names for the text ("Urdu tarjuma", "in Hindi"),
    as a key of ``TRANSLATIONS``; "ar" when only Arabic is named (no
    translation); None when none is named."""
    found = {
        language
        for language, names in TRANSLATION_ASKED.items()
        for word in re.findall(r"[^\W\d_]+", text.lower())
        if word in names
    }
    other = sorted(found - {"ar"})
    if other:
        return other[0]
    return "ar" if found else None


def _counted(surah: int, count: int, text: str) -> Reference | None:
    """A count of ayahs ("pehli 5 ayaat", "last 3 verses") as a range."""
    total = SURAHS[surah - 1][2]
    if not 1 <= count <= total:
        return None
    if any(word in _LAST_WORDS for word in re.findall(r"[^\W\d_]+", text.lower())):
        return Reference(surah, total - count + 1, total)
    return Reference(surah, 1, count)


_COUNT = re.compile(r"(?<![\d:.])(\d{1,3})\s*" + _AYAH_WORD, re.IGNORECASE)


def _is_count(text: str, end: int) -> bool:
    """The number ending at ``end`` counts ayahs: an ayah word follows it."""
    return bool(re.match(r"\s*" + _AYAH_WORD, text[end:], re.IGNORECASE))


def ordinal_ayah(text: str) -> int | None:
    """An ayah given as an ordinal ("13th", "13vi", "terahvi"), next to an ayah word."""
    if not re.search(_AYAH_WORD, text, re.IGNORECASE):
        return None
    numeric = re.search(
        r"\b(\d{1,3})\s*(?:st|nd|rd|th|vi|vin|wi|wa|va|wan|ween|vein|veen)\b", text, re.I
    )
    if numeric:
        return int(numeric[1])
    for word in re.findall(r"[a-z]+", text.lower()):
        if word in _ORDINAL_WORDS:
            return _ORDINAL_WORDS[word]
    return None


def parse_reference(text: str) -> Reference | None:
    """Find one Quran reference in free text (digits, names, Arabic or Urdu)."""
    compact = _key(text)
    for name, (surah, ayah) in NAMED_AYAHS.items():
        if _key(name) and _key(name) in compact:
            return Reference(surah, ayah, ayah)
    if re.search(_SURAH_WORD + r"|\b(?:quran|qur'an|ayah|ayat)\b|قرآن|आयत", text, re.IGNORECASE):
        match = _NUMERIC.search(text)
        if match:
            return _validated(int(match[1]), int(match[2]), int(match[3] or match[2]))
    elif match := re.fullmatch(
        r"\s*(\d{1,3})\s*[:：]\s*(\d{1,3})(?:\s*[-–]\s*(\d{1,3}))?\s*\??\s*", text
    ):
        return _validated(int(match[1]), int(match[2]), int(match[3] or match[2]))
    named = re.search(
        _SURAH_WORD + r"\s+([^\d,.;:!?()]{2,40})(?:(?:" + _AYAH_WORD + r"\s*)?(\d{1,3})"
        r"(?:\s*[-–]\s*(\d{1,3}))?)?(?=[\s,.;:!?()]|$)",
        text,
        re.IGNORECASE,
    )
    if named:
        words = named[1].split()
        # Longest name prefix that is a known surah (names have 1-3 words).
        for size in range(min(3, len(words)), 0, -1):
            number = surah_number(" ".join(words[:size]))
            if number:
                if named[2] and not named[3] and _is_count(text, named.end(2)):
                    return _counted(number, int(named[2]), text)
                if named[2]:
                    return _validated(number, int(named[2]), int(named[3] or named[2]))
                counted = _COUNT.search(text)
                if counted:
                    return _counted(number, int(counted[1]), text)
                ordinal = ordinal_ayah(text)
                if ordinal is not None:
                    return _validated(number, ordinal, ordinal)
                return Reference(number, None, None)
        if words and words[0].isdigit():
            return _validated(int(words[0]), None, None)
    numbered = re.search(_SURAH_WORD + r"\s+(\d{1,3})(?:\D+?(\d{1,3}))?", text, re.IGNORECASE)
    if numbered:
        if numbered[2] and 1 <= int(numbered[1]) <= 114 and _is_count(text, numbered.end(2)):
            return _counted(int(numbered[1]), int(numbered[2]), text)
        if numbered[2] and re.search(_AYAH_WORD, text, re.IGNORECASE):
            return _validated(int(numbered[1]), int(numbered[2]), int(numbered[2]))
        return _validated(int(numbered[1]), None, None)
    return None


def _validated(surah: int, start: int | None, end: int | None) -> Reference | None:
    if not 1 <= surah <= 114:
        return None
    count = SURAHS[surah - 1][2]
    if start is None:
        return Reference(surah, None, None)
    end = end or start
    if not 1 <= start <= end <= count:
        return None
    return Reference(surah, start, end)


def strip_basmala(text: str) -> str:
    """Remove a leading Basmala, comparing canonically (mark order varies by source)."""
    words = text.split(" ")
    target = unicodedata.normalize("NFC", BASMALA)
    if len(words) > 4 and unicodedata.normalize("NFC", " ".join(words[:4])) == target:
        return " ".join(words[4:]).strip()
    return text


class QuranUnavailable(RuntimeError):
    pass


async def fetch(reference: Reference, language: str) -> dict:
    """Uthmani text (+ translation) for the reference, verbatim from the source."""
    translation = TRANSLATIONS.get(language, "en.sahih")
    editions = "quran-uthmani" + (f",{translation}" if translation else "")
    surah_count = SURAHS[reference.surah - 1][2]
    start = reference.start or 1
    end = reference.end or surah_count
    requested = end - start + 1
    # Long passages are shown in parts; the reply says which part.
    end = min(end, start + MAX_AYAHS - 1)
    ayahs: list[dict] = []
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        if reference.start is None or end > start:
            urls = [
                f"{API}/surah/{reference.surah}/editions/{editions}"
                f"?offset={start - 1}&limit={end - start + 1}"
            ]
        else:
            urls = [f"{API}/ayah/{reference.surah}:{start}/editions/{editions}"]
        for url in urls:
            try:
                response = await client.get(url)
                response.raise_for_status()
                data = response.json()["data"]
            except (httpx.HTTPError, KeyError, ValueError):
                raise QuranUnavailable("The Quran text source is not reachable right now") from None
            if reference.start is None or end > start:
                arabic, *rest = data
                for index, item in enumerate(arabic["ayahs"]):
                    ayahs.append(
                        {
                            "number": item["numberInSurah"],
                            "arabic": item["text"],
                            "translation": rest[0]["ayahs"][index]["text"] if rest else "",
                        }
                    )
            else:
                arabic, *rest = data
                ayahs.append(
                    {
                        "number": arabic["numberInSurah"],
                        "arabic": arabic["text"],
                        "translation": rest[0]["text"] if rest else "",
                    }
                )
    for ayah in ayahs:
        # A byte-order mark is a source artifact, not part of the text.
        ayah["arabic"] = ayah["arabic"].lstrip("\ufeff").strip()
        ayah["translation"] = ayah["translation"].lstrip("\ufeff").strip()
        # The source prefixes ayah 1 with the Basmala; it is part of the text
        # only in Al-Fatihah.
        if reference.surah != 1 and ayah["number"] == 1:
            ayah["arabic"] = strip_basmala(ayah["arabic"])
    return {
        "reference": reference.label,
        "surah": reference.surah,
        "surah_name": SURAHS[reference.surah - 1][0],
        "surah_arabic": SURAHS[reference.surah - 1][1],
        "ayahs": ayahs,
        "translation": TRANSLATION_NAMES.get(translation, ""),
        "source": "api.alquran.cloud (Tanzil Uthmani text)",
        "shown": (start, start + len(ayahs) - 1),
        "requested": requested,
        "total": surah_count,
    }
