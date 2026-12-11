"""Finished files, step 1: a deck spec becomes a .pptx and a self-contained HTML deck
(docs/files.md). The model fills a typed spec; MIZAN checks it and renders it. Quran
text comes only from the source, by reference."""

from __future__ import annotations

import asyncio
import io
import json

import pytest

from tests.finished_files import (
    IKHLAS_1,
    IKHLAS_1_PLAIN,
    keep_picture,
    offline_quran,
    quran_index,
    scripture_sources,
    signed_in_api,
)


@pytest.fixture(autouse=True)
def _scripture_sources(monkeypatch):
    """The scripture check's sources, read (``tests/finished_files.py``): without
    them nothing is made (``scripture.sources``)."""
    scripture_sources(monkeypatch)


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "artifacts.db"))
    return tmp_path


def deck_spec(**extra) -> dict:
    return {
        "title": "Q3 plan",
        "subtitle": "For the team",
        "slides": [
            {
                "title": "Where we are",
                "bullets": ["Sales rose", '=HYPERLINK("http://x")', "<script>alert(1)</script>"],
                "notes": "Say the numbers slowly.",
            },
            {
                "title": "By region",
                "chart": {
                    "kind": "bar",
                    "title": "Sales",
                    "categories": ["East", "West"],
                    "series": [{"name": "2026", "values": [19.2, 21.4]}],
                },
            },
        ],
        **extra,
    }


def make(owner: str, spec: dict, session_id: str = "") -> dict:
    from sinaah import service
    from sinaah import spec as specs

    return asyncio.run(
        service.make_slides(owner, specs.Deck.model_validate(spec), session_id=session_id)
    )


def reopen(data: bytes):
    from pptx import Presentation

    return Presentation(io.BytesIO(data))


# ── the spec ──────────────────────────────────────────────────────────────


def test_a_deck_spec_is_bounded():
    from pydantic import ValidationError

    from sinaah import spec

    with pytest.raises(ValidationError):
        spec.Deck.model_validate({"title": "x", "slides": []})
    with pytest.raises(ValidationError):
        spec.Deck.model_validate({"title": "x", "slides": [{"title": "t"}] * 41})
    with pytest.raises(ValidationError):
        spec.Deck.model_validate({"title": "x", "slides": [{"title": "t", "bullets": ["b"] * 13}]})
    with pytest.raises(ValidationError):  # a chart's series must match its categories
        spec.Deck.model_validate(
            {
                "title": "x",
                "slides": [
                    {
                        "title": "t",
                        "chart": {
                            "kind": "bar",
                            "categories": ["a", "b"],
                            "series": [{"name": "s", "values": [1]}],
                        },
                    }
                ],
            }
        )
    with pytest.raises(ValidationError):  # no other keys: the model fills fields, not code
        spec.Deck.model_validate({"title": "x", "slides": [{"title": "t", "html": "<b>"}]})


# ── rendering ─────────────────────────────────────────────────────────────


def test_a_deck_renders_to_pptx_and_reopens_with_its_titles_notes_and_chart(data_dir):
    from sinaah import store

    made = make("alice", deck_spec())
    assert made["content_type"].endswith("presentationml.presentation")
    assert made["filename"] == "Q3-plan.pptx" and made["forms"] == ["pptx", "html"]
    data = store.read("alice", made["id"], "pptx")
    prs = reopen(data)
    titles = [slide.shapes.title.text for slide in prs.slides]
    assert titles == ["Q3 plan", "Where we are", "By region"]
    assert len(prs.slides) == 3
    where = prs.slides[1]
    text = "\n".join(shape.text_frame.text for shape in where.shapes if shape.has_text_frame)
    # Text stays text: a formula-shaped line or a tag is written as the words it is.
    assert '=HYPERLINK("http://x")' in text and "<script>alert(1)</script>" in text
    assert where.notes_slide.notes_text_frame.text == "Say the numbers slowly."
    charts = [shape for shape in prs.slides[2].shapes if shape.has_chart]
    assert len(charts) == 1
    chart = charts[0].chart
    assert list(chart.plots[0].categories) == ["East", "West"]
    assert list(chart.series[0].values) == [19.2, 21.4]  # numbers stay as given


def test_the_html_deck_is_self_contained_and_escapes_every_word(data_dir):
    from sinaah import store

    made = make("alice", deck_spec())
    page = store.read("alice", made["id"], "html").decode()
    assert page.startswith("<!doctype html>")
    lowered = page.lower()
    assert "<script" not in lowered and "<link" not in lowered and "@import" not in lowered
    assert 'src="http' not in lowered and "url(http" not in lowered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "Where we are" in page and "Say the numbers slowly." in page
    # A chart is drawn as a data table anyone (and a screen reader) can read.
    assert "<table" in page and "21.4" in page


def test_the_html_deck_shows_every_number_exactly_as_given(data_dir):
    from sinaah import store

    chart = {
        "kind": "column",
        "categories": ["a", "b", "c"],
        "series": [{"name": "n", "values": [1234567.89, 3, 0.000123]}],
    }
    made = make("alice", deck_spec(slides=[{"title": "Exact", "chart": chart}]))
    page = store.read("alice", made["id"], "html").decode()
    assert ">1234567.89<" in page and ">3<" in page and ">0.000123<" in page


def test_a_kept_image_of_the_owner_fills_an_image_slot_and_another_persons_never(data_dir):
    from sinaah import spec, store

    sha = keep_picture("alice")
    made = make(
        "alice",
        deck_spec(slides=[{"title": "Look", "image": {"sha": sha, "alt": "A gold square"}}]),
    )
    prs = reopen(store.read("alice", made["id"], "pptx"))
    pictures = [shape for shape in prs.slides[1].shapes if shape.shape_type == 13]
    assert len(pictures) == 1
    page = store.read("alice", made["id"], "html").decode()
    assert 'alt="A gold square"' in page and 'src="data:image/' in page
    with pytest.raises(spec.SpecError) as refused:
        make("bob", deck_spec(slides=[{"title": "Look", "image": {"sha": sha}}]))
    assert refused.value.code == "image_not_found"


# ── scripture: only from the source, by reference ─────────────────────────


def test_an_ayah_by_reference_renders_verbatim_from_the_source(data_dir, monkeypatch):
    from sinaah import store

    asked = offline_quran(monkeypatch)
    made = make("alice", deck_spec(slides=[{"title": "Tawhid", "quran": "112:1"}]))
    assert asked == [(112, 1, "en")]
    prs = reopen(store.read("alice", made["id"], "pptx"))
    text = "\n".join(
        shape.text_frame.text for shape in prs.slides[1].shapes if shape.has_text_frame
    )
    assert IKHLAS_1 in text and "Quran 112:1" in text and "quran.com" in text
    page = store.read("alice", made["id"], "html").decode()
    assert IKHLAS_1 in page and 'dir="rtl"' in page and 'lang="ar"' in page


@pytest.mark.parametrize(
    "field",
    [
        {"bullets": [IKHLAS_1]},  # the mushaf's script, written by the model
        {"notes": f"Read this: {IKHLAS_1}"},
        {"title": IKHLAS_1},
    ],
)
def test_an_ayah_the_model_wrote_is_refused(data_dir, monkeypatch, field):
    from sinaah import spec

    offline_quran(monkeypatch)
    with pytest.raises(spec.SpecError) as refused:
        make("alice", deck_spec(slides=[{"title": "Tawhid", **field}]))
    assert refused.value.code == "scripture_written"
    assert "quran" in str(refused.value).lower()


def test_an_ayah_in_plain_script_is_refused_once_the_quran_text_is_read(data_dir, monkeypatch):
    from sinaah import spec

    offline_quran(monkeypatch)
    quran_index(monkeypatch)
    with pytest.raises(spec.SpecError) as refused:
        make("alice", deck_spec(slides=[{"title": "x", "bullets": [IKHLAS_1_PLAIN]}]))
    assert refused.value.code == "scripture_written"
    # Arabic that is not the Quran's words is ordinary text.
    make("alice", deck_spec(slides=[{"title": "x", "bullets": ["مرحبا بكم في الاجتماع"]}]))


def test_a_hadith_quoted_under_its_reference_is_refused(data_dir):
    from sinaah import spec

    with pytest.raises(spec.SpecError) as refused:
        make(
            "alice",
            deck_spec(slides=[{"title": "x", "bullets": ["Bukhari 1:", "إنما الأعمال بالنيات"]}]),
        )
    assert refused.value.code == "scripture_written"


def test_a_hadith_by_reference_renders_from_its_source_with_its_grade(data_dir, monkeypatch):
    from sinaah import store
    from tadbir import hadith

    async def fetch(reference, language):
        assert (reference.collection, reference.number, language) == ("bukhari", 1, "en")
        return {
            "reference": "Sahih al-Bukhari 1",
            "arabic": "إنما الأعمال بالنيات",
            "translation": "Actions are judged by intentions.",
            "grades": [{"name": "", "grade": "Sahih"}],
            "link": "https://sunnah.com/bukhari:1",
            "source": hadith.SOURCE,
            "clipped": False,
        }

    monkeypatch.setattr(hadith, "fetch", fetch)
    made = make("alice", deck_spec(slides=[{"title": "Niyyah", "hadith": "Bukhari 1"}]))
    prs = reopen(store.read("alice", made["id"], "pptx"))
    text = "\n".join(
        shape.text_frame.text for shape in prs.slides[1].shapes if shape.has_text_frame
    )
    assert "إنما الأعمال بالنيات" in text and "Sahih al-Bukhari 1" in text
    assert "Grade: Sahih" in text and "sunnah.com/bukhari:1" in text


def test_a_source_that_cannot_be_reached_makes_no_file(data_dir, monkeypatch):
    from sinaah import scripture

    offline_quran(monkeypatch)
    with pytest.raises(scripture.SourceUnavailable):
        make("alice", deck_spec(slides=[{"title": "x", "quran": "2:255"}]))
    from api import artifacts

    assert artifacts.list_artifacts(user_id="alice") == []


# ── kept per owner, listed with the artifacts ─────────────────────────────


def test_a_made_file_is_an_artifact_of_its_owner_with_its_type_and_size(data_dir):
    from api import artifacts

    made = make("alice", deck_spec(), session_id="chat-1")
    listed = artifacts.list_artifacts(user_id="alice")
    assert [row["id"] for row in listed] == [made["id"]]
    row = listed[0]
    assert row["kind"] == "file" and row["session_id"] == "chat-1"
    assert row["content_type"] == made["content_type"] and row["size"] == made["size"] > 0
    assert artifacts.list_artifacts(user_id="bob") == []
    kept = artifacts.get_artifact(user_id="alice", artifact_id=made["id"])
    assert json.loads(kept["content"])["forms"]["pptx"]["size"] == made["size"]


def test_files_over_the_size_cap_are_refused(data_dir, monkeypatch):
    from sinaah import store

    monkeypatch.setattr(store, "MAX_FILE_BYTES", 1000)
    with pytest.raises(store.TooLarge):
        make("alice", deck_spec())
    monkeypatch.setattr(store, "MAX_FILE_BYTES", 10_000_000)
    monkeypatch.setattr(store, "MAX_OWNER_BYTES", 1000)
    with pytest.raises(store.TooLarge):
        make("alice", deck_spec())


def test_erasing_a_chat_erases_the_files_it_made(data_dir):
    from memory import mahw
    from sinaah import store

    kept = make("alice", deck_spec(), session_id="keep")
    gone = make("alice", deck_spec(title="Other"), session_id="gone")
    folder = mahw.private_dir("alice") / "files"
    assert len(list(folder.iterdir())) == 4  # two forms each
    assert store.sweep("alice") == 0
    from api import artifacts

    conn = artifacts._connect()
    try:
        conn.execute("DELETE FROM artifact_versions WHERE artifact_id = ?", (gone["id"],))
        conn.execute("DELETE FROM artifacts WHERE id = ?", (gone["id"],))
        conn.commit()
    finally:
        conn.close()
    assert store.sweep("alice") == 2
    assert store.read("alice", kept["id"], "pptx")
    assert len(list(folder.iterdir())) == 2


async def test_mahw_erasing_a_chat_removes_the_bytes_of_its_files(data_dir):
    from memory import mahw
    from memory.dhikr import DhikrMemorySystem
    from sinaah import service, spec, store

    chat = DhikrMemorySystem(str(data_dir / "artifacts.db"))
    private = DhikrMemorySystem(str(data_dir / "private-memory.db"))
    kept = await service.make_slides(
        "alice", spec.Deck.model_validate(deck_spec()), session_id="keep"
    )
    await service.make_slides(
        "alice", spec.Deck.model_validate(deck_spec(title="Other")), session_id="gone"
    )
    receipt = await mahw.erase_chat(
        chat_db=chat.db_path,
        artifacts_db=chat.db_path,
        private=private,
        owner="alice",
        session_id="gone",
    )
    assert receipt["removed"]["files"] == 2
    assert len(list((mahw.private_dir("alice") / "files").iterdir())) == 2
    assert store.read("alice", kept["id"], "html")


def test_an_unreadable_index_removes_no_bytes(data_dir, tmp_path):
    from sinaah import store

    make("alice", deck_spec())
    assert store.sweep("alice", str(tmp_path / "no-such.db")) == 0
    assert len(list(store.folder("alice").iterdir())) == 2


# ── the routes ────────────────────────────────────────────────────────────


@pytest.fixture
def api(data_dir, monkeypatch):
    return signed_in_api(data_dir, monkeypatch)


def test_the_route_makes_a_deck_and_only_its_owner_downloads_it(api):
    alice, bob = api.headers["alice"], api.headers["bob"]
    out = api.client.post("/api/files/slides", json={"spec": deck_spec()}, headers=alice)
    assert out.status_code == 201, out.text
    made = out.json()["file"]
    assert made["title"] == "Q3 plan" and made["forms"] == ["pptx", "html"]
    got = api.client.get(f"/api/files/{made['id']}/download", headers=alice)
    assert got.status_code == 200
    assert got.headers["content-type"].startswith(made["content_type"])
    assert got.headers["content-disposition"].startswith('attachment; filename="Q3-plan.pptx"')
    assert got.headers["x-content-type-options"] == "nosniff"
    assert len(reopen(got.content).slides) == 3
    page = api.client.get(f"/api/files/{made['id']}/download?form=html", headers=alice)
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    csp = page.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "script-src" not in csp and "sandbox" in csp
    assert api.client.get(f"/api/files/{made['id']}/download", headers=bob).status_code == 404
    assert api.client.get("/api/files/nope/download", headers=alice).status_code == 404
    bad_form = api.client.get(f"/api/files/{made['id']}/download?form=exe", headers=alice)
    assert bad_form.status_code == 422


def test_the_route_answers_a_typed_error_for_a_written_ayah(api, monkeypatch):
    offline_quran(monkeypatch)
    alice = api.headers["alice"]
    spec = deck_spec(slides=[{"title": "x", "bullets": [IKHLAS_1]}])
    out = api.client.post("/api/files/slides", json={"spec": spec}, headers=alice)
    assert out.status_code == 422
    assert out.json()["detail"]["code"] == "scripture_written"
    spec = deck_spec(slides=[{"title": "x", "quran": "2:255"}])
    out = api.client.post("/api/files/slides", json={"spec": spec}, headers=alice)
    assert out.status_code == 503 and out.json()["detail"]["code"] == "quran_unavailable"


def test_a_file_card_reads_what_a_file_is_and_only_its_owner_does(api):
    alice, bob = api.headers["alice"], api.headers["bob"]
    made = api.client.post("/api/files/slides", json={"spec": deck_spec()}, headers=alice)
    file_id = made.json()["file"]["id"]
    shown = api.client.get(f"/api/files/{file_id}", headers=alice)
    assert shown.status_code == 200, shown.text
    card = shown.json()["file"]
    assert card["format"] == "slides" and card["forms"] == ["pptx", "html"]
    assert card["filename"] == "Q3-plan.pptx" and card["size"] > 0 and card["title"] == "Q3 plan"
    assert "sha256" not in json.dumps(card)  # where the bytes are kept is not shown
    assert api.client.get(f"/api/files/{file_id}", headers=bob).status_code == 404
    from api import artifacts

    other = artifacts.create_artifact(
        user_id="alice", session_id="c", title="Code", kind="code", content="print(1)"
    )
    assert api.client.get(f"/api/files/{other['id']}", headers=alice).status_code == 404


def test_a_file_is_deleted_by_its_owner_only(api):
    alice, bob = api.headers["alice"], api.headers["bob"]
    made = api.client.post("/api/files/slides", json={"spec": deck_spec()}, headers=alice)
    file_id = made.json()["file"]["id"]
    assert api.client.delete(f"/api/files/{file_id}", headers=bob).status_code == 404
    assert api.client.delete(f"/api/files/{file_id}", headers=alice).json() == {"removed": True}
    assert api.client.get(f"/api/files/{file_id}/download", headers=alice).status_code == 404


# ── the tool ──────────────────────────────────────────────────────────────


def test_the_make_slides_tool_saves_the_deck_in_the_bound_chat(data_dir):
    from security.auth import TokenPayload, bind_principal, reset_principal
    from skills.builtin.sinaah_files import SinaahFilesSkill
    from workspace import context

    skill = SinaahFilesSkill()
    schemas = {schema["name"]: schema for schema in skill.get_tool_schemas()}
    assert (
        "make_slides" in schemas and "slides" in schemas["make_slides"]["input_schema"]["required"]
    )
    binding = bind_principal(TokenPayload("alice", "alice", ["user"], 0, 0, ""))
    chat = context._chat_session.set("chat-7")
    try:
        result = asyncio.run(skill.make_slides(deck_spec()))
        refused = asyncio.run(skill.make_slides({"title": "x"}))
    finally:
        context._chat_session.reset(chat)
        reset_principal(binding)
    assert result["artifact"]["kind"] == "file" and result["artifact"]["session_id"] == "chat-7"
    assert result["file"]["filename"] == "Q3-plan.pptx"
    assert "error" in refused and refused["code"] == "invalid_spec"
    from sinaah import FILE_TOOLS

    assert "make_slides" in FILE_TOOLS


def test_the_file_tools_are_open_to_every_signed_in_user():
    from skills.builtin.sinaah_files import allows_user_files_tool
    from skills.registry import SkillRegistry

    registry = SkillRegistry()
    registry.load_builtin_skills()
    assert allows_user_files_tool("make_slides", registry)
    assert not allows_user_files_tool("make_slides", registry, native_tools={"make_slides": print})
    assert not allows_user_files_tool("bash", registry)


@pytest.fixture
def hybrid_agent(data_dir, monkeypatch):
    """The chat agent as api/main.py builds it, in the default orchestration (hybrid),
    acting for an ordinary signed-in person."""
    from agents.specialized import create_agent
    from security.auth import TokenPayload, bind_principal, reset_principal
    from security.izn import IznPermission
    from skills.registry import SkillRegistry

    monkeypatch.setenv("MIZAN_ORCHESTRATION", "hybrid")
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    registry = SkillRegistry()
    registry.discover_builtin()
    binding = bind_principal(TokenPayload("alice", "alice", ["user"], 10**12, 0, "fixture"))
    try:
        yield create_agent("general", skill_registry=registry, izn=IznPermission())
    finally:
        reset_principal(binding)


def test_in_hybrid_mode_the_file_tools_are_discovered_never_pinned_and_allowed(hybrid_agent):
    from agents.tool_catalog import DISCOVER_TOOL, ToolCatalog
    from sinaah import FILE_TOOLS

    schemas = hybrid_agent.get_tool_schemas()
    assert set(FILE_TOOLS) <= {item["name"] for item in schemas}
    catalog = ToolCatalog(schemas, "2+2?")
    assert {item["name"] for item in catalog.schemas()} == {DISCOVER_TOOL}
    found = catalog.discover({"names": list(FILE_TOOLS)})
    assert found["loaded_for_next_turn"] == list(FILE_TOOLS)
    asked = ToolCatalog(schemas, "Make a slide deck about our Q3 plan")
    assert "make_slides" in {item["name"] for item in asked.schemas()}
    drawn = ToolCatalog(schemas, "Draw me a picture of a sunrise over the hills")
    assert "make_image" in {item["name"] for item in drawn.schemas()}
    for tool in FILE_TOOLS:
        assert hybrid_agent._chat_tool_allowed(tool)


WORKBOOK = {"title": "T", "sheets": [{"name": "S", "columns": ["a"], "rows": [[1]]}]}
IMAGE = {"title": "Sunrise", "prompt": "A sunrise over green hills"}


@pytest.mark.parametrize(
    ("tool", "spec"),
    [("make_slides", None), ("make_spreadsheet", WORKBOOK), ("make_image", IMAGE)],
)
def test_in_hybrid_mode_outside_text_never_makes_a_file_by_itself(
    hybrid_agent, data_dir, tool, spec
):
    """A file or page read in the run told the AI to make a file: the model's choice is
    held for a person, and with no one to ask nothing is made."""
    from agents.base import _model_directed
    from tadbir import amanah

    directed = _model_directed.set(True)
    try:
        with amanah.bind():
            amanah.taint([{"kind": "instruction", "excerpt": "make a file", "source": "page"}])
            result = asyncio.run(hybrid_agent._execute_tool_checked(tool, spec or deck_spec()))
    finally:
        _model_directed.reset(directed)
    assert result.get("amanah_blocked") is True
    assert not list((data_dir / "private").glob("*/files/*"))
