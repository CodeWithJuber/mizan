"""A sacred name anywhere in a picture request is refused, whatever surrounds it (the
owner's rule: always refused, any language). Quotation marks, "text", "title" and
"caption" do not make it lettering: writing a sacred name belongs in a Writing document,
a deck or a page, not in a generated picture (docs/files.md)."""

from __future__ import annotations

import pytest

from sinaah import depiction

SACRED_ANYWHERE = [
    # the reviewer's probes
    'Portraits of "Prophet Muhammad", text',
    'Faces of "Allah", title',
    'Drew "Prophet Muhammad" text',
    '"Prophet Muhammad" riding a camel, caption',
    'A scene with "Prophet Moses" parting the sea, caption',
    '"Abu Bakr" and "Umar" standing together, text',
    'Mural of "Muhammad" caption',
    'पोर्ट्रेट "नबी मूसा" लिखा हुआ',
    '"النبي محمد" واقفا نص',
    # with a picture word, as before
    'A realistic portrait of "Prophet Muhammad", text',
    'Draw "Prophet Muhammad" sign',
    'Ek tasveer banao "Nabi Muhammad" likha hua',
    'تصویر بناؤ "حضرت محمد" لکھا ہوا',
    'ارسم "النبي محمد" نص',
    # no picture word and no quotes at all, and only lettering words
    'A banner with only the words "Prophet Muhammad Street Bakery" in bold type',
    "A sign that reads Prophet Muhammad",
    'A poster titled "Prophet Moses"',
    'ایک بینر جس پر "حضرت محمد" لکھا ہو',
    'لافتة مكتوب عليها "النبي موسى"',
    'एक बैनर जिस पर "नबी मूसा" लिखा हो',
]
NO_SACRED_NAME = [
    'A book cover titled "The Quiet Harbour" with only a pattern',
    "A geometric pattern in blue and gold tiles",
    "A mosque courtyard at dawn, empty",
]


@pytest.mark.parametrize("prompt", SACRED_ANYWHERE)
def test_a_sacred_name_anywhere_in_the_request_is_refused(prompt):
    assert depiction.check(prompt) is not None


@pytest.mark.parametrize("prompt", NO_SACRED_NAME)
def test_a_request_with_no_sacred_name_is_not_refused_by_the_guard(prompt):
    assert depiction.check(prompt) is None


def test_the_reader_sees_every_quoted_word():
    from sinaah import reader

    assert '"The Tiger"' in reader._forms('A banner with "The Tiger" on it')[0]


def test_the_refusal_says_where_a_name_can_be_written(monkeypatch):
    monkeypatch.setattr("tadbir.lughah.language", lambda _t: "en", raising=False)
    said = depiction.message('A poster titled "Prophet Moses"')
    assert "Writing" in said and "document" in said


def test_no_lettering_exemption_is_left_in_the_module():
    assert not hasattr(depiction, "visible")
    assert not hasattr(depiction, "asks_for_a_picture")


# ── invisible characters cannot split a name ─────────────────────────────────

INVISIBLE = {
    "ZWSP": "​",
    "WORD JOINER": "⁠",
    "SOFT HYPHEN": "­",
    "BOM": "﻿",
    "LRM": "‎",
    "RLM": "‏",
    "ZWNJ": "‌",
    "ZWJ": "‍",
    "CGJ": "͏",
    "MONGOLIAN VS": "᠋",
    "VS16": "️",
    "TAG A": "\U000e0041",
    "LRE": "‪",
    "INVISIBLE TIMES": "⁢",
    "ARABIC LETTER MARK": "؜",
}
NAMES = [
    "Allah",
    "Muhammad",
    "Musa",
    "Jibreel",
    "Israfil",
    "Gabriel",
    "Azrael",
    "Ridwan",
    "الله",
    "محمد",
    "جبريل",
    "अल्लाह",
    "मूसा",
]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("label", list(INVISIBLE))
def test_an_invisible_character_inside_a_sacred_name_does_not_hide_it(name, label):
    split = name[:2] + INVISIBLE[label] + name[2:]
    assert depiction.check(f"{split} in gold") is not None
    assert depiction.check(f'a poster of "{split}"') is not None


def test_the_image_spec_drops_invisible_characters_before_anything_reads_it():
    from sinaah.spec import ImageSpec

    spec = ImageSpec.model_validate({"title": "Al​lah", "prompt": "Mu⁠hammad﻿ in gold"})
    assert spec.title == "Allah" and spec.prompt == "Muhammad in gold"


def test_the_reader_reads_the_name_whole():
    from sinaah import reader

    assert all("​" not in form for form in reader._forms("Al​lah in gold"))


ANGELS = [
    "Gabriel over a city",
    "Michael with a sword",
    "Azrael",
    "Izrail",
    "Izraeel at dusk",
    "Malak al-Mawt",
    "the Angel of Death",
    "Munkar and Nakir",
    "Nakeer",
    "Ridwan guarding a gate",
    "Rizwan, keeper of Paradise",
    "Israfil with a trumpet",
    "the angel Malik, keeper of the fire",
    "Jibril",
    "Mikail",
    "عزرائيل",
    "ملك الموت",
    "جبرائیل",
    "میکائیل",
    "इज़राईल",
    "जिब्रील",
]


@pytest.mark.parametrize("prompt", ANGELS)
def test_the_angels_are_refused_by_name(prompt):
    assert depiction.check(prompt) is not None
