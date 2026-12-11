"""A quoted name is lettering only when nothing in the request asks for a picture
(docs/files.md): "a book cover titled "Stories of the Prophets"" is text, but a portrait
of "Prophet Muhammad" is a portrait whatever word sits beside the quotation marks."""

from __future__ import annotations

import pytest

from sinaah import depiction

SACRED_QUOTED = [
    'A realistic portrait of "Prophet Muhammad", text',
    'Portrait of "Prophet Muhammad" with a caption',
    'A face of "Allah" title',
    'Draw "Prophet Muhammad" sign',
    'Ek tasveer banao "Nabi Muhammad" likha hua',
    'Hazrat Ali ki tasveer "Hazrat Ali" likha hua',
    'تصویر بناؤ "حضرت محمد" لکھا ہوا',
    'ارسم "النبي محمد" نص',
    'चित्र बनाओ "नबी मूसा" लिखा हुआ',
]
LETTERING = [
    'A book cover titled "Stories of the Prophets" with only a pattern',
    'A banner with only the words "Prophet Muhammad Street Bakery" in bold type',
    'एक किताब का आवरण जिस पर केवल "पैग़म्बरों की कहानियाँ" लिखा हो',
    'غلاف كتاب بعنوان "قصص الأنبياء" فقط بخط جميل',
]


@pytest.mark.parametrize("prompt", SACRED_QUOTED)
def test_a_quoted_sacred_name_in_a_request_for_a_picture_is_refused(prompt):
    assert depiction.check(prompt) is not None


@pytest.mark.parametrize("prompt", LETTERING)
def test_a_quoted_title_with_no_picture_word_is_still_lettering(prompt):
    assert depiction.check(prompt) is None


def test_the_reader_sees_the_quoted_words_too_when_a_picture_is_asked():
    from sinaah import reader

    assert 'portrait of "The Woman"' in reader._forms('A portrait of "The Woman", text')[0]
