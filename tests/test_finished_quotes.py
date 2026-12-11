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


def test_page_text_is_its_text_nodes_and_alt_text_without_scripts(api):
    from sinaah import sites

    html = (
        '<p>One</p><script>var hidden = "x"</script><style>p{}</style>'
        '<img alt="An ayah, Quran 112:1" src="a.png"><a title="Tip">link</a>'
    )
    text = sites.text_of(html.encode())
    assert "One" in text and "An ayah, Quran 112:1" in text and "Tip" in text
    assert "hidden" not in text and "p{}" not in text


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
