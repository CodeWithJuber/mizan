"""Scripture in a hosted site and in a Writing export (docs/files.md#scripture-in-sites-and-exports).

Publishing a site reads every page's text (HTML text nodes and alt text) like a deck is
read: an altered Quran or hadith quote refuses the publish, naming the page and the
reference, and without the indexes nothing is published. A Writing export keeps the
person's own words as they are; a passage given under a reference that differs from the
source is listed with the source text, and the person decides whether to replace it."""

from __future__ import annotations

import pytest

from tests import test_finished_sites as sites_tests
from tests.finished_files import offline_quran, scripture_sources

api = sites_tests.api
project, draft, publish = sites_tests.project, sites_tests.draft, sites_tests.publish

RIGHT = "قُلْ هُوَ ٱللَّهُ أَحَدٌ"
ALTERED = "قل هو ربي أحد"
PAGE_RIGHT = f"<!doctype html><title>t</title><p>Quran 112:1</p><blockquote>{RIGHT}</blockquote>"
PAGE_ALTERED = (
    f"<!doctype html><title>t</title><p>Quran 112:1</p><blockquote>{ALTERED}</blockquote>"
)


@pytest.fixture(autouse=True)
def sources(monkeypatch):
    scripture_sources(monkeypatch)
    offline_quran(monkeypatch)


def built(api, page: str) -> str:
    return project(api, files={"dist/index.html": page.encode()})


def code(response) -> str:
    return response.json()["detail"]["code"]


def test_page_text_is_every_place_a_file_holds_words(api):
    from sinaah import sites

    html = (
        '<p>One</p><script>var shown = "from a script"</script><style>p{}</style>'
        '<img alt="An ayah, Quran 112:1" src="a.png"><a title="Tip" data-verse="V">link</a>'
        '<meta name="description" content="About">'
    )
    text = sites.text_of(html.encode())
    for word in ("One", "from a script", "An ayah, Quran 112:1", "Tip", "V", "About", "p"):
        assert word in text


def test_an_altered_ayah_on_a_page_refuses_the_publish_and_names_it(api):
    workspace = built(api, PAGE_ALTERED)
    site = draft(api, workspace).json()["site"]
    refused = publish(api, workspace, site)
    assert refused.status_code == 422 and code(refused) == "site_quote_altered"
    message = refused.json()["detail"]["message"]
    assert "index.html" in message and "Quran 112:1" in message
    assert "nothing was published" in message.lower()
    listed = api.client.get(
        f"/api/workspaces/{workspace}/sites", headers=api.headers["alice"]
    ).json()
    assert [s["status"] for s in listed["sites"]] == ["draft"]


def test_a_correct_ayah_on_a_page_publishes(api):
    workspace = built(api, PAGE_RIGHT)
    site = draft(api, workspace).json()["site"]
    done = publish(api, workspace, site)
    assert done.status_code == 200, done.text


def test_a_site_without_scripture_publishes_as_before(api):
    workspace = project(api)
    assert publish(api, workspace, draft(api, workspace).json()["site"]).status_code == 200


def test_without_the_indexes_nothing_is_published(api, monkeypatch):
    from sinaah import scripture

    async def none():
        return None

    monkeypatch.setattr(scripture, "sources", none)
    workspace = built(api, PAGE_RIGHT)
    site = draft(api, workspace).json()["site"]
    refused = publish(api, workspace, site)
    assert refused.status_code == 503 and code(refused) == "scripture_check_unavailable"
    assert "nothing was published" in refused.json()["detail"]["message"].lower()
    assert sites_tests.receipts(api, "site_publish") == []


# ── nothing is skipped: every reference, every place, every file ──────────────


def refuses_altered(api, files: dict[str, bytes], where: str | None = None):
    workspace = project(api, files=files)
    site = draft(api, workspace).json()["site"]
    refused = publish(api, workspace, site)
    assert refused.status_code == 422, refused.text
    assert code(refused) == "site_quote_altered"
    if where:
        assert where in refused.json()["detail"]["message"]


def publishes(api, files: dict[str, bytes]):
    workspace = project(api, files=files)
    site = draft(api, workspace).json()["site"]
    done = publish(api, workspace, site)
    assert done.status_code == 200, done.text


def test_a_source_that_cannot_be_read_stops_the_publish(api, monkeypatch):
    from tadbir import quran

    async def down(reference, language):
        raise quran.QuranUnavailable("the source is down")

    monkeypatch.setattr(quran, "fetch", down)
    workspace = built(api, PAGE_ALTERED)
    site = draft(api, workspace).json()["site"]
    refused = publish(api, workspace, site)
    assert refused.status_code == 503 and code(refused) == "scripture_check_unavailable"
    message = refused.json()["detail"]["message"]
    assert "112:1" in message and "nothing was published" in message.lower()
    assert sites_tests.receipts(api, "site_publish") == []


def test_every_reference_on_a_page_is_checked_not_the_first_four(api):
    right = "".join(f"<p>Quran 112:1</p><p>{RIGHT}</p>" for _ in range(4))
    page = f"<!doctype html><title>t</title>{right}<p>Quran 112:1</p><p>{ALTERED}</p>"
    refuses_altered(api, {"dist/index.html": page.encode()}, "index.html")


def test_a_page_with_more_references_than_the_bound_is_refused_not_skipped(api, monkeypatch):
    from tadbir import muhasaba

    monkeypatch.setattr(muhasaba, "STRICT_LIMIT", 3)
    page = "<!doctype html><title>t</title>" + f"<p>Quran 112:1</p><p>{RIGHT}</p>" * 4
    workspace = project(api, files={"dist/index.html": page.encode()})
    site = draft(api, workspace).json()["site"]
    refused = publish(api, workspace, site)
    assert refused.status_code == 422 and code(refused) == "site_too_many_quotations"
    message = refused.json()["detail"]["message"]
    assert "index.html" in message and "3" in message


def test_the_bound_is_stated():
    from tadbir import muhasaba

    assert muhasaba.STRICT_LIMIT == 100


ALTERED_TEXT = {
    "script text": b'<!doctype html><script>const q = "Quran 112:1: %s";</script>',
    "json in a script": b'<!doctype html><script type="application/json">'
    b'{"ref": "Quran 112:1", "text": "%s"}</script>',
    "a data attribute": b'<!doctype html><div data-verse="Quran 112:1 %s">x</div>',
    "a meta tag": b'<!doctype html><meta name="description" content="Quran 112:1 %s">',
    "a style": b'<!doctype html><style>p::after { content: "Quran 112:1 %s"; }</style>',
    "an html comment": b"<!doctype html><!-- Quran 112:1 %s -->",
    "an entity": b"<!doctype html><p>Quran 112:1</p><p>&#1602;&#1604; &#1607;&#1608; "
    b"&#1585;&#1576;&#1610; &#1571;&#1581;&#1583;</p>",
}


@pytest.mark.parametrize("name", list(ALTERED_TEXT))
def test_an_altered_ayah_is_found_wherever_a_page_holds_text(api, name):
    page = ALTERED_TEXT[name]
    page = page % ALTERED.encode() if b"%s" in page else page
    refuses_altered(api, {"dist/index.html": page}, "index.html")


def escaped(text: str) -> bytes:
    return "".join(f"\\u{ord(c):04x}" if ord(c) > 127 else c for c in text).encode()


TEXT_FILES = {
    "dist/assets/app.js": b'export const verse = "Quran 112:1 %s";',
    "dist/assets/app.mjs": b'export default "Quran 112:1 %s";',
    "dist/assets/escaped.js": b'var v = "Quran 112:1 ' + escaped(ALTERED) + b'";',
    "dist/assets/site.css": b'p::before { content: "Quran 112:1 %s"; }',
    "dist/assets/logo.svg": b'<svg xmlns="http://www.w3.org/2000/svg"><text>Quran 112:1</text>'
    b"<text>%s</text></svg>",
    "dist/assets/data.json": b'{"ref": "Quran 112:1", "text": "%s"}',
    "dist/assets/escaped.json": b'{"ref": "Quran 112:1", "text": "' + escaped(ALTERED) + b'"}',
    "dist/assets/notes.md": b"Quran 112:1\n\n%s\n",
    "dist/assets/notes.txt": b"Quran 112:1\n%s\n",
    "dist/assets/feed.xml": b"<feed><entry>Quran 112:1</entry><entry>%s</entry></feed>",
}


@pytest.mark.parametrize("path", list(TEXT_FILES))
def test_an_altered_ayah_in_any_text_file_the_site_publishes_is_found(api, path):
    body = TEXT_FILES[path]
    body = body % ALTERED.encode() if b"%s" in body else body
    refuses_altered(
        api, {"dist/index.html": PAGE_RIGHT.encode(), path: body}, path.split("dist/")[1]
    )


def test_a_correct_ayah_in_a_script_or_a_data_file_publishes(api):
    publishes(
        api,
        {
            "dist/index.html": PAGE_RIGHT.encode(),
            "dist/assets/app.js": f'var v = "Quran 112:1 {RIGHT}";'.encode(),
            "dist/assets/data.json": f'{{"ref": "Quran 112:1", "text": "{RIGHT}"}}'.encode(),
        },
    )


def test_a_binary_file_is_not_read_as_text(api):
    publishes(
        api,
        {"dist/index.html": PAGE_RIGHT.encode(), "dist/assets/a.png": b"\x89PNG\r\n\x1a\n" * 50},
    )


UNREFERENCED = "قل هو الله أحد الله الصمد لم يلد ولم يكن"
UNREFERENCED_RIGHT = "قل هو الله أحد الله الصمد لم يلد ولم يولد"


def test_a_run_of_quranic_words_with_no_reference_is_checked_against_its_ayah(api):
    refuses_altered(
        api, {"dist/index.html": f"<!doctype html><p>{UNREFERENCED}</p>".encode()}, "index.html"
    )


def test_the_same_run_correctly_given_publishes(api):
    publishes(api, {"dist/index.html": f"<!doctype html><p>{UNREFERENCED_RIGHT}</p>".encode()})


CITATIONS = [
    "Q 112:1",
    "Q. 112:1",
    "Al-Ikhlas 112:1",
    "Surah Al-Ikhlas, 1",
    "(112:1)",
    "[112:1]",
    "﴿112:1﴾",
    "Quran ١١٢:١",
    "Surah Al-Ikhlas verse 1",
]


@pytest.mark.parametrize("citation", CITATIONS)
def test_the_usual_ways_of_writing_a_reference_are_read(api, citation):
    page = f"<!doctype html><p>{citation}</p><blockquote>{ALTERED}</blockquote>"
    refuses_altered(api, {"dist/index.html": page.encode()}, "index.html")


# ── a number in brackets is not a citation unless Quranic words follow it ─────

UNRELATED = [
    "<p>أوقات العمل (9:30) صباحا</p><p>مرحبا بكم في مخبزنا الجديد</p>",
    "<p>(9:30)</p><p>یہ ایک عام اردو جملہ ہے جو قرآن کا حصہ نہیں</p>",
    "<p>[2:1]</p><p>مرحبا بكم في موقعنا الجديد</p>",
    # "Q 3:1 ..." was listed here in the third round; "Q 3:1" names the Quran (D-0305), so
    # whatever follows it is read as its quotation and these two moved to EXPLICIT_UNRELATED
    "<p>مواعيد الدوام ﴿8:30﴾</p><p>نحن نعمل كل يوم من الصباح</p>",
]


EXPLICIT_UNRELATED = [
    "<p>Q 3:1 What is this?</p><p>مرحبا بكم في موقعنا الجديد</p>",
    "<p>Q 3:1 یہ کیا ہے؟</p><p>مرحبا بكم في موقعنا الجديد</p>",
]


@pytest.mark.parametrize("page", EXPLICIT_UNRELATED)
def test_arabic_after_an_explicit_reference_is_read_as_its_quotation(api, page):
    """ "Q 3:1" says the Quran: the Arabic under it is checked (a design decision of round 5,
    D-0305; d25e921 did the same), so it is not published when it is not the ayah."""
    from tadbir import quran

    async def fetch(reference, language):
        return {
            "reference": "Quran 3:1", "surah": 3, "surah_name": "Ali 'Imran",
            "ayahs": [{"number": 1, "arabic": "الم", "translation": "t"}],
            "translation": "t", "source": "quran.com", "shown": (1, 1), "requested": 1, "total": 1,
        }  # fmt: skip

    from _pytest.monkeypatch import MonkeyPatch

    with MonkeyPatch.context() as patch:
        patch.setattr(quran, "fetch", fetch)
        refuses_altered(api, {"dist/index.html": f"<!doctype html>{page}".encode()})


@pytest.mark.parametrize("page", UNRELATED)
def test_a_time_or_a_number_before_ordinary_arabic_or_urdu_is_not_a_citation(api, page):
    publishes(api, {"dist/index.html": f"<!doctype html>{page}".encode()})


@pytest.mark.parametrize("page", UNRELATED)
def test_the_export_does_not_mark_ordinary_text_after_a_number(api, page):
    doc = make_doc(api, page.replace("<p>", "").replace("</p>", "\n\n"))
    listed = api.client.get(f"/api/writing/{doc}/quotes", headers=api.headers["alice"]).json()
    assert listed["altered"] == [] and listed["unchecked"] == []


def test_a_quranic_run_after_an_unrelated_number_is_still_checked(api, monkeypatch):
    """Words that read as Quranic (Iqtibas finds the span) are checked against the reference
    given, whatever the reference looks like."""
    from tadbir import quran

    held = quran.fetch  # the offline Al-Ikhlas source

    async def fetch(reference, language):
        # a double: the source of 9:30 says what Al-Ikhlas says, so the altered run differs
        return await held(quran.Reference(112, 1, 4), language)

    monkeypatch.setattr(quran, "fetch", fetch)
    page = f"<!doctype html><p>(9:30)</p><p>{UNREFERENCED}</p>"
    refuses_altered(api, {"dist/index.html": page.encode()}, "index.html")


def test_an_altered_word_of_the_cited_ayah_after_brackets_is_still_refused(api):
    page = (
        f"<!doctype html><p>(112:1)</p><p>{ALTERED}</p>"  # three of its four words are the ayah's
    )
    refuses_altered(api, {"dist/index.html": page.encode()}, "index.html")


# ── a Writing export ──────────────────────────────────────────────────────

DOC = f"# Notes\n\nMy own words.\n\nQuran 112:1\n\n{ALTERED}\n"


def make_doc(api, markdown: str = DOC) -> str:
    made = api.client.post(
        "/api/writing", json={"title": "Notes", "markdown": markdown}, headers=api.headers["alice"]
    )
    return made.json()["id"]


def test_an_altered_quote_is_listed_with_its_source_and_nothing_is_changed(api):
    doc = make_doc(api)
    listed = api.client.get(f"/api/writing/{doc}/quotes", headers=api.headers["alice"])
    assert listed.status_code == 200
    (found,) = listed.json()["altered"]
    assert found["reference"] == "Quran 112:1"
    assert found["source"] == RIGHT and found["given"] == ALTERED
    kept = api.client.get(f"/api/writing/{doc}", headers=api.headers["alice"]).json()
    assert kept["markdown"] == DOC  # nothing was replaced silently


@pytest.mark.parametrize("format", ["docx", "pdf"])
def test_an_export_keeps_the_persons_words_and_lists_the_altered_quote(api, format):
    doc = make_doc(api)
    out = api.client.get(f"/api/writing/{doc}/export?format={format}", headers=api.headers["alice"])
    assert out.status_code == 200
    assert out.headers["x-altered-quotes"] == "Quran 112:1"
    kept = api.client.get(f"/api/writing/{doc}", headers=api.headers["alice"]).json()
    assert kept["markdown"] == DOC


def test_a_correct_quote_exports_with_nothing_listed(api):
    doc = make_doc(api, f"Quran 112:1\n\n{RIGHT}\n")
    out = api.client.get(f"/api/writing/{doc}/export?format=docx", headers=api.headers["alice"])
    assert out.status_code == 200 and "x-altered-quotes" not in out.headers
    assert (
        api.client.get(f"/api/writing/{doc}/quotes", headers=api.headers["alice"]).json()["altered"]
        == []
    )


def test_another_person_cannot_check_a_document(api):
    doc = make_doc(api)
    assert (
        api.client.get(f"/api/writing/{doc}/quotes", headers=api.headers["bob"]).status_code == 404
    )


@pytest.mark.parametrize("citation", CITATIONS)
def test_the_export_marks_a_quote_under_any_reference_form(api, citation):
    doc = make_doc(api, f"{citation}\n\n{ALTERED}\n")
    (found,) = api.client.get(f"/api/writing/{doc}/quotes", headers=api.headers["alice"]).json()[
        "altered"
    ]
    assert found["given"] == ALTERED and found["source"] == RIGHT


def test_a_source_that_cannot_be_read_is_said_not_silent(api, monkeypatch):
    from tadbir import quran

    async def down(reference, language):
        raise quran.QuranUnavailable("down")

    monkeypatch.setattr(quran, "fetch", down)
    doc = make_doc(api)
    listed = api.client.get(f"/api/writing/{doc}/quotes", headers=api.headers["alice"]).json()
    assert listed["altered"] == [] and listed["unchecked"]
    out = api.client.get(f"/api/writing/{doc}/export?format=docx", headers=api.headers["alice"])
    assert out.status_code == 200 and "x-unchecked-quotes" in out.headers


# ── an explicit reference always cites, however little of the ayah is left ────

HALF_930 = "قل ربي الله كتاب الله نبي لم رسول ولم عبد"  # every second word of the double replaced
EXPLICIT_930 = ["Quran 9:30", "Surah At-Tawbah 9:30", "Q 9:30", "(9:30)"]


@pytest.fixture
def ayah_930(monkeypatch):
    from tests.finished_files import with_ayah_930

    with_ayah_930(monkeypatch)


@pytest.mark.parametrize("citation", EXPLICIT_930)
def test_a_half_altered_ayah_refuses_the_publish_under_any_reference(api, ayah_930, citation):
    page = f"<!doctype html><p>{citation}</p><p>{HALF_930}</p>"
    refuses_altered(api, {"dist/index.html": page.encode()}, "index.html")


@pytest.mark.parametrize("citation", EXPLICIT_930)
def test_the_export_marks_a_half_altered_ayah_under_any_reference(api, ayah_930, citation):
    doc = make_doc(api, f"{citation}\n\n{HALF_930}\n")
    listed = api.client.get(f"/api/writing/{doc}/quotes", headers=api.headers["alice"]).json()
    assert [found["reference"] for found in listed["altered"]] == ["Quran 9:30"]
    out = api.client.get(f"/api/writing/{doc}/export?format=docx", headers=api.headers["alice"])
    assert out.status_code == 200 and out.headers["x-altered-quotes"] == "Quran 9:30"
    kept = api.client.get(f"/api/writing/{doc}", headers=api.headers["alice"]).json()
    assert kept["markdown"] == f"{citation}\n\n{HALF_930}\n"
