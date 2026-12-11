"""Finished files, step 4: images (docs/files.md#images). The model writes a prompt;
MIZAN refuses one that holds or names Quran or hadith text, checks the image model is
in the provider's live list, holds a fee through Iqtisad before anything is sent, asks
OpenRouter's Images API once, charges what the provider says the picture cost (else the
held fee), and keeps the picture as a chat image is kept (Basar: re-encoded, its
metadata dropped) and as a finished file the person can download."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import uuid

import httpx
import pytest

from tests.finished_files import (
    IKHLAS_1,
    IKHLAS_1_PLAIN,
    quran_index,
    scripture_sources,
    signed_in_api,
)

FEE = 0.06  # held before sending
COST = 0.04  # what the provider's answer says the picture cost
MODEL = "test/draws-images"


@pytest.fixture(autouse=True)
def _scripture_sources(monkeypatch):
    """The scripture check's sources, read (``tests/finished_files.py``): without
    them nothing is made (``scripture.sources``)."""
    scripture_sources(monkeypatch)


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    from api import iqtisad

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "artifacts.db"))
    monkeypatch.setenv("OPENROUTER_API_KEY", "-".join(["test", "key", "value"]))
    monkeypatch.setenv("MIZAN_IMAGE_GENERATION", "on")
    monkeypatch.setenv("MIZAN_IMAGE_MODEL", MODEL)
    monkeypatch.setenv("MIZAN_IMAGE_FEE_USD", str(FEE))
    for name in ("MIZAN_BUDGET_DAILY_USD", "MIZAN_BUDGET_MONTHLY_USD"):
        monkeypatch.delenv(name, raising=False)
    iqtisad._LEDGERS.clear()
    iqtisad._INFLIGHT.clear()
    from tadbir import ahl_dhikr

    # The NLI model that reads a request's subject (sinaah/reader.py), replaced by one
    # that reads every request as an object; tests/test_finished_reader.py has its own.
    monkeypatch.setattr(
        ahl_dhikr,
        "_infer",
        lambda pairs: [
            {
                "entailment": 0.9 if "an object" in h else 0.01,
                "neutral": 0.05,
                "contradiction": 0.04,
            }
            for _p, h in pairs
        ],
    )
    return tmp_path


def drawn(colour: str = "teal") -> bytes:
    """What an image provider sends: a PNG carrying a text chunk of its own."""
    from PIL import Image
    from PIL.PngImagePlugin import PngInfo

    info = PngInfo()
    info.add_text("Comment", "made-by-provider-xyz")
    out = io.BytesIO()
    Image.new("RGB", (64, 48), colour).save(out, format="PNG", pnginfo=info)
    return out.getvalue()


def answer(
    data: bytes | None = None,
    *,
    url: str | None = None,
    media_type: str = "image/png",
    cost: object = COST,
) -> dict:
    """An Images API answer in the shape OpenRouter documents (read 11 Dec 2026,
    openrouter.ai/docs/features/multimodal/image-generation): inline bytes, their media
    type, and ``usage.cost``; ``url`` gives the signed-link form instead of the bytes."""
    picture: dict = {"media_type": media_type}
    if url is None:
        picture["b64_json"] = base64.b64encode(data or drawn()).decode()
    else:
        picture["url"] = url
    usage: dict = {"prompt_tokens": 0, "completion_tokens": 4175, "total_tokens": 4175}
    if cost is not None:
        usage["cost"] = cost
    return {"created": 1765411200, "data": [picture], "usage": usage}


def model_list(*ids: str) -> dict:
    return {"data": [{"id": name, "name": name} for name in ids]}


@pytest.fixture
def provider(monkeypatch):
    """The image provider, offline: every drawing request it is sent is kept in
    ``sent`` (reads of its model list in ``listed``), and the next reply can be changed
    (a status, a body, or an exception), as can the list of models it offers."""
    from sinaah import images

    sent: list[httpx.Request] = []
    listed: list[httpx.Request] = []
    reply: dict = {"status": 200, "json": answer()}
    offered: dict = {"status": 200, "json": model_list("other/model", MODEL)}

    def handle(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and str(request.url) == images.MODELS:
            listed.append(request)
            return httpx.Response(offered["status"], json=offered["json"])
        sent.append(request)
        if "raise" in reply:
            raise reply["raise"]
        if "content" in reply:
            return httpx.Response(reply["status"], content=reply["content"])
        return httpx.Response(reply["status"], json=reply["json"])

    monkeypatch.setattr(images, "TRANSPORT", httpx.MockTransport(handle))
    monkeypatch.setattr(images, "_LISTED", None)
    return {"sent": sent, "reply": reply, "listed": listed, "offered": offered}


def as_person(user_id: str = "alice"):
    from security.auth import TokenPayload, bind_principal

    return bind_principal(TokenPayload(user_id, user_id, ["user"], 0, 0, "t"))


def make(spec: dict, owner: str = "alice", session_id: str = "chat-1") -> dict:
    from security.auth import reset_principal
    from sinaah import service
    from sinaah.spec import ImageSpec

    binding = as_person(owner)
    try:
        return asyncio.run(
            service.make_image(owner, ImageSpec.model_validate(spec), session_id=session_id)
        )
    finally:
        reset_principal(binding)


def spent(owner: str = "alice") -> list[dict]:
    from api import iqtisad

    ledger = iqtisad.ledger()
    assert ledger is not None
    return ledger.by_model(owner, iqtisad.periods(owner)[1])


SPEC = {"title": "Sunrise over hills", "prompt": "A calm sunrise over green hills, watercolour"}


# ── the spec ──────────────────────────────────────────────────────────────


def test_an_image_spec_is_bounded():
    from pydantic import ValidationError

    from sinaah.spec import ImageSpec

    assert ImageSpec.model_validate(SPEC).prompt.startswith("A calm sunrise")
    for bad in (
        {**SPEC, "prompt": "hi"},
        {**SPEC, "prompt": "x" * 2001},
        {**SPEC, "prompt": "a cat\x00"},
        {**SPEC, "title": ""},
        {**SPEC, "size": "huge"},
        {"prompt": SPEC["prompt"]},
    ):
        with pytest.raises(ValidationError):
            ImageSpec.model_validate(bad)


# ── made, kept, charged ───────────────────────────────────────────────────


def test_an_image_is_drawn_once_kept_like_a_chat_image_and_charged_once(data_dir, provider):
    from perception import basar
    from sinaah import store

    made = make(SPEC)
    assert len(provider["sent"]) == 1
    request = provider["sent"][0]
    assert request.method == "POST"
    assert str(request.url) == "https://openrouter.ai/api/v1/images"
    assert request.headers["authorization"] == "Bearer test-key-value"
    body = json.loads(request.content)
    assert body["model"] == MODEL and body["n"] == 1
    # Inline bytes are asked for: a signed link would expire and is never fetched.
    assert body["response_format"] == "b64_json" and "modalities" not in body
    prompt = body["prompt"]
    assert prompt.startswith(SPEC["prompt"]) and "Quran" in prompt  # MIZAN's own line
    # The model was looked up in the provider's live list, on the server, first.
    assert [str(read.url) for read in provider["listed"]] == [
        "https://openrouter.ai/api/v1/images/models"
    ]
    # A finished file of its owner, in the chat it was asked in.
    assert made["format"] == "image" and made["title"] == SPEC["title"]
    assert made["forms"] == ["jpg"] and made["content_type"] == "image/jpeg"
    assert made["filename"] == "Sunrise-over-hills.jpg"
    assert made["session_id"] == "chat-1"
    kept = store.read("alice", made["id"], "jpg")
    assert kept[:3] == b"\xff\xd8\xff" and b"made-by-provider-xyz" not in kept
    # Kept as chat images are: by its SHA-256, for its owner only.
    assert made["image"] == {"sha": made["image"]["sha"], "media_type": "image/jpeg"}
    assert basar.load("alice", made["image"]["sha"]).data == kept
    assert basar.load("bob", made["image"]["sha"]) is None
    # Charged once, what the provider said it cost, not the held fee.
    assert made["fee"] == {"usd": COST, "held_usd": FEE}
    assert spent() == [
        {"model": f"image:{MODEL}", "cost_usd": COST, "calls": 1, "estimated_calls": 1}
    ]
    from api import iqtisad

    assert iqtisad._INFLIGHT == {}  # nothing left held


def test_an_image_is_refused_once_the_money_is_gone(data_dir, provider, monkeypatch):
    # 0.04 spent + 0.06 held for the next is above 0.09.
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.09")
    make(SPEC)
    from api import iqtisad

    with pytest.raises(iqtisad.BudgetExhausted):
        make(SPEC)
    assert len(provider["sent"]) == 1  # the second never reached the provider
    assert spent()[0]["calls"] == 1 and spent()[0]["cost_usd"] == COST


def test_no_image_provider_means_no_request_and_no_charge(data_dir, provider, monkeypatch):
    from sinaah import images

    monkeypatch.delenv("OPENROUTER_API_KEY")
    with pytest.raises(images.ImageFailed) as refused:
        make(SPEC)
    assert refused.value.code == "image_unavailable"
    assert provider["sent"] == [] and spent() == []


@pytest.mark.parametrize(
    ("prompt", "why"),
    [
        (f"Gold calligraphy of {IKHLAS_1} on a wall", "mushaf"),
        (f"A poster with the words {IKHLAS_1_PLAIN} in gold", "Quran's own words"),
        ("Ayat al-Kursi in calligraphy on blue tiles", "names a Quran passage"),
        ("Surah Ikhlas painted over a mosque door", "names a Quran passage"),
        ("Sahih al-Bukhari 1 as a framed poster", "names a hadith"),
        (f"A banner reading\nQuran 112:1\n{IKHLAS_1_PLAIN}", "Arabic under a Quran or hadith"),
    ],
)
def test_a_prompt_holding_quran_or_hadith_text_is_refused_with_the_reason(
    data_dir, provider, monkeypatch, prompt, why
):
    from sinaah.spec import SpecError

    quran_index(monkeypatch)
    with pytest.raises(SpecError) as refused:
        make({**SPEC, "prompt": prompt})
    assert refused.value.code == "scripture_in_image"
    assert why in refused.value.message and "never" in refused.value.message
    assert provider["sent"] == [] and spent() == []  # nothing sent, nothing charged


def test_islamic_art_with_no_scripture_and_no_deen_subject_is_drawn(
    data_dir, provider, monkeypatch
):
    """A pattern is drawn; a picture about the deen itself is not (test_finished_scripture)."""
    quran_index(monkeypatch)
    made = make({**SPEC, "prompt": "A geometric Islamic pattern in blue and gold tiles"})
    assert made["format"] == "image" and len(provider["sent"]) == 1


# ── what the provider answers ─────────────────────────────────────────────


def test_a_request_the_provider_refused_costs_nothing(data_dir, provider):
    from sinaah import images

    provider["reply"].update(status=400, json={"error": {"message": "no such model"}})
    with pytest.raises(images.ImageFailed) as failed:
        make(SPEC)
    assert failed.value.code == "image_failed" and "400" in failed.value.message
    assert "no such model" not in failed.value.message  # the provider's words are not shown
    assert spent() == []


@pytest.mark.parametrize(
    "reply",
    [
        {"raise": httpx.ReadTimeout("slow")},
        {"json": {"created": 1765411200, "data": []}},
        {"json": answer(url="https://images.example/picture.png")},
        {"json": answer(b"not an image at all")},
        {"content": b"{not json"},
    ],
)
def test_an_answer_with_no_readable_image_keeps_its_fee(data_dir, provider, reply):
    """The provider may have made (and billed) it: the held fee stays, nothing is
    kept, and a link in the answer is never fetched (only one request was sent)."""
    from sinaah import images

    provider["reply"].update(reply)
    with pytest.raises(images.ImageFailed) as failed:
        make(SPEC)
    assert failed.value.code == "image_failed"
    assert len(provider["sent"]) == 1
    assert spent()[0]["calls"] == 1 and spent()[0]["cost_usd"] == FEE
    assert failed.value.fee_usd == FEE
    assert not list((data_dir / "private").glob("*/files/*"))


def test_the_answer_is_read_with_a_bound(data_dir, provider, monkeypatch):
    from sinaah import images

    monkeypatch.setattr(images, "MAX_ANSWER_BYTES", 2_000)
    provider["reply"]["json"] = answer(drawn() + b"\x00" * 5_000)
    with pytest.raises(images.ImageFailed) as failed:
        make(SPEC)
    assert failed.value.code == "image_failed" and "too large" in failed.value.message


def gif() -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(out, format="GIF")
    return out.getvalue()


def test_an_answer_with_no_stated_cost_is_charged_the_held_fee(data_dir, provider):
    provider["reply"]["json"] = answer(cost=None)
    made = make(SPEC)
    assert made["fee"] == {"usd": FEE, "held_usd": FEE}
    assert spent()[0]["cost_usd"] == FEE and spent()[0]["calls"] == 1


@pytest.mark.parametrize("cost", ["0.04", True, -1, float("nan")])
def test_a_stated_cost_that_is_not_a_number_is_not_believed(data_dir, provider, cost):
    # Sent as the provider's own bytes: Python's JSON writes and reads a bare NaN.
    provider["reply"]["content"] = json.dumps(answer(cost=cost)).encode()
    assert make(SPEC)["fee"]["usd"] == FEE


def test_a_stated_cost_above_the_hold_is_charged_and_logged(data_dir, provider, caplog):
    provider["reply"]["json"] = answer(cost=0.11)
    with caplog.at_level("WARNING", logger="mizan.iqtisad"):
        made = make(SPEC)
    assert made["fee"] == {"usd": 0.11, "held_usd": FEE}
    assert spent()[0]["cost_usd"] == pytest.approx(0.11)
    assert "above the 0.0600 held" in caplog.text and "alice" not in caplog.text


def test_an_answer_with_only_a_link_is_charged_its_held_fee_and_never_fetched(data_dir, provider):
    from sinaah import images

    provider["reply"]["json"] = answer(url="https://images.example/signed/picture.png?sig=1")
    with pytest.raises(images.ImageFailed) as failed:
        make(SPEC)
    assert "without the picture's bytes" in failed.value.message
    assert [request.method for request in provider["sent"]] == ["POST"]  # no GET of the link
    assert spent()[0]["cost_usd"] == FEE


@pytest.mark.parametrize(
    ("data", "media_type"),
    [
        (b'<svg xmlns="http://www.w3.org/2000/svg"><script>x()</script></svg>', "image/svg+xml"),
        (None, "image/gif"),
        (None, "image/png"),  # declared PNG, but GIF bytes
    ],
)
def test_an_svg_or_gif_answer_is_refused_and_keeps_its_fee(data_dir, provider, data, media_type):
    from sinaah import images

    provider["reply"]["json"] = answer(data or gif(), media_type=media_type)
    with pytest.raises(images.ImageFailed) as failed:
        make(SPEC)
    assert failed.value.code == "image_failed"
    assert spent()[0]["cost_usd"] == FEE
    assert not list((data_dir / "private").glob("*/files/*"))


@pytest.mark.parametrize("media_type", ["image/jpeg", "image/webp"])
def test_jpeg_and_webp_answers_are_kept_re_encoded(data_dir, provider, media_type):
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (40, 30), "navy").save(out, format=media_type.split("/")[1].upper())
    provider["reply"]["json"] = answer(out.getvalue(), media_type=media_type)
    made = make(SPEC)
    assert made["format"] == "image" and made["content_type"] == "image/jpeg"


def test_a_model_the_provider_does_not_list_is_refused_before_any_fee_is_held(
    data_dir, provider, caplog, monkeypatch
):
    from api import iqtisad
    from sinaah import images

    provider["offered"]["json"] = model_list("other/model")
    held: list[float] = []
    real = iqtisad.hold_fee

    def watch(owner, usd, what, **kwargs):
        held.append(usd)
        return real(owner, usd, what, **kwargs)

    monkeypatch.setattr(iqtisad, "hold_fee", watch)
    with (
        caplog.at_level("WARNING", logger="sinaah.images"),
        pytest.raises(images.ImageFailed) as refused,
    ):
        make(SPEC)
    assert refused.value.code == "image_unavailable" and not refused.value.charged
    assert "nothing was charged" in refused.value.message
    assert held == [] and provider["sent"] == [] and spent() == []
    assert "MIZAN_IMAGE_MODEL is not in the provider's list" in caplog.text


@pytest.mark.parametrize(
    "offered",
    [{"status": 503, "json": {}}, {"status": 200, "json": {"models": "?"}}],
)
def test_an_unreadable_model_list_makes_nothing_and_charges_nothing(
    data_dir, provider, caplog, offered
):
    from sinaah import images

    provider["offered"].update(offered)
    with (
        caplog.at_level("WARNING", logger="sinaah.images"),
        pytest.raises(images.ImageFailed) as refused,
    ):
        make(SPEC)
    assert refused.value.code == "image_unavailable" and "Try again" in refused.value.message
    assert provider["sent"] == [] and spent() == []
    assert "model list could not be read" in caplog.text


def test_the_model_list_is_read_once_an_hour(data_dir, provider, monkeypatch):
    from sinaah import images

    make(SPEC)
    make(SPEC)
    assert len(provider["listed"]) == 1 and len(provider["sent"]) == 2
    when, ids = images._LISTED
    monkeypatch.setattr(images, "_LISTED", (when - images.LIST_SECONDS - 1, ids))
    make(SPEC)
    assert len(provider["listed"]) == 2


def test_an_image_needs_room_in_the_persons_files_before_it_is_paid_for(
    data_dir, provider, monkeypatch
):
    from sinaah import store

    monkeypatch.setattr(store, "MAX_OWNER_BYTES", 1_000)
    with pytest.raises(store.TooLarge):
        make(SPEC)
    assert provider["sent"] == [] and spent() == []


# ── the tool and the chat ─────────────────────────────────────────────────


def test_the_make_image_tool_saves_the_image_in_the_bound_chat(data_dir, provider):
    from security.auth import reset_principal
    from skills.builtin.sinaah_files import SinaahFilesSkill
    from workspace import context

    skill = SinaahFilesSkill()
    schemas = {schema["name"]: schema for schema in skill.get_tool_schemas()}
    assert set(schemas["make_image"]["input_schema"]["required"]) == {"title", "prompt"}
    binding = as_person("alice")
    chat = context._chat_session.set("chat-9")
    try:
        result = asyncio.run(skill.make_image(dict(SPEC)))
        holy = asyncio.run(skill.make_image({**SPEC, "prompt": "Surah Ikhlas in gold"}))
        invalid = asyncio.run(skill.make_image({"title": "x"}))
    finally:
        context._chat_session.reset(chat)
        reset_principal(binding)
    assert result["artifact"]["kind"] == "file" and result["artifact"]["session_id"] == "chat-9"
    assert result["image"]["media_type"] == "image/jpeg" and len(result["image"]["sha"]) == 64
    # The fee leads the result, so the run's timeline shows what the picture cost.
    assert next(iter(result)) == "fee" and result["fee"] == {"usd": COST, "held_usd": FEE}
    assert "fee" not in result["file"]
    assert holy["code"] == "scripture_in_image" and "error" in holy
    assert invalid["code"] == "invalid_spec"
    assert len(provider["sent"]) == 1


def test_the_tool_says_when_the_money_is_gone(data_dir, provider, monkeypatch):
    from security.auth import reset_principal
    from skills.builtin.sinaah_files import SinaahFilesSkill

    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.01")
    binding = as_person("alice")
    try:
        result = asyncio.run(SinaahFilesSkill().make_image(dict(SPEC)))
    finally:
        reset_principal(binding)
    assert result["code"] == "budget_exhausted" and "budget" in result["error"]
    assert provider["sent"] == []


def test_the_tool_shows_the_fee_a_failed_picture_kept(data_dir, provider):
    from security.auth import reset_principal
    from skills.builtin.sinaah_files import SinaahFilesSkill

    provider["reply"]["json"] = answer(url="https://images.example/p.png")
    binding = as_person("alice")
    try:
        result = asyncio.run(SinaahFilesSkill().make_image(dict(SPEC)))
        provider["reply"].update(status=400, json={})
        refused = asyncio.run(SinaahFilesSkill().make_image(dict(SPEC)))
    finally:
        reset_principal(binding)
    assert result["code"] == "image_failed" and result["fee"] == {"usd": FEE}
    assert refused["code"] == "image_failed" and "fee" not in refused


def test_making_an_image_is_an_edit_open_to_every_user():
    from security.approvals import EDIT_TOOLS
    from sinaah import FILE_TOOLS
    from skills.builtin.sinaah_files import allows_user_files_tool
    from skills.registry import SkillRegistry

    registry = SkillRegistry()
    registry.load_builtin_skills()
    assert "make_image" in FILE_TOOLS and "make_image" in EDIT_TOOLS
    assert allows_user_files_tool("make_image", registry)


def test_the_answer_shows_the_images_its_tools_made():
    from api.main import _made_images

    receipts = [
        {"name": "make_image", "result": {"image": {"sha": "a" * 64, "media_type": "image/jpeg"}}},
        {"name": "make_image", "result": {"error": "no"}},
        {"name": "web_read", "result": {"image": {"sha": "b" * 64, "media_type": "image/png"}}},
        {"name": "make_image", "result": {"image": {"sha": "../x", "media_type": "image/png"}}},
    ]
    assert _made_images(receipts) == [{"sha": "a" * 64, "media_type": "image/jpeg"}]


# ── the route ─────────────────────────────────────────────────────────────


def test_only_its_owner_downloads_an_image(data_dir, provider, monkeypatch):
    api = signed_in_api(data_dir, monkeypatch)
    made = make(SPEC, owner=api.users["alice"].id)
    alice, bob = api.headers["alice"], api.headers["bob"]
    got = api.client.get(f"/api/files/{made['id']}/download?form=jpg", headers=alice)
    assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert got.headers["content-disposition"].startswith(
        'attachment; filename="Sunrise-over-hills.jpg"'
    )
    assert api.client.get(f"/api/files/{made['id']}/download", headers=bob).status_code == 404
    card = api.client.get(f"/api/files/{made['id']}", headers=alice).json()["file"]
    assert card["format"] == "image" and card["forms"] == ["jpg"]


class DrawingAgent:
    """An agent whose run calls the real make_image tool, as the model loop would."""

    id = "drawing-agent"
    name = "Khalifah"
    ai_model = "test-model"
    max_tool_turns = 10

    def __init__(self):
        self._llm_calls = []
        self._last_tool_results = []

    async def execute(self, content, context, **callbacks):
        from skills.builtin.sinaah_files import SinaahFilesSkill
        from workspace.context import bind_chat_session, reset_chat_session

        # As BaseAgent.execute binds the chat its tools save into.
        binding = bind_chat_session(context["session_id"])
        try:
            made = await SinaahFilesSkill().make_image(dict(SPEC))
        finally:
            reset_chat_session(binding)
        self._last_tool_results = [{"name": "make_image", "result": made}]
        await callbacks["stream_callback"]("Here is your picture.")
        return {"success": True, "result": "Here is your picture.", "usage": {}}


def test_a_drawn_picture_is_shown_with_the_answer_and_erased_with_the_chat(
    data_dir, provider, monkeypatch
):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    api = signed_in_api(data_dir, monkeypatch)
    main, client, alice = api.main, api.client, api.headers["alice"]
    from memory.dhikr import DhikrMemorySystem

    agent = DrawingAgent()
    agent.memory = DhikrMemorySystem(str(data_dir / "alice-private.db"))
    for name, value in {
        "active_sessions": {},
        "_stream_sessions": set(),
        "_stream_runs": {},
        "active_agents": {agent.id: agent},
        "chat_agent_for": AsyncMock(side_effect=lambda user, agent: agent),
        "manager": SimpleNamespace(broadcast=AsyncMock(), send=AsyncMock()),
    }.items():
        monkeypatch.setattr(main, name, value)
    body = {"session_id": "pictures", "content": "Draw a sunrise", "request_id": str(uuid.uuid4())}
    streamed = client.post("/api/chat/stream", json=body, headers=alice)
    assert streamed.status_code == 200, streamed.text
    complete = next(
        json.loads(line[len("data: ") :])
        for line in streamed.text.splitlines()
        if line.startswith("data: ") and '"chat_complete"' in line
    )
    (shown,) = complete["images"]
    assert shown["media_type"] == "image/jpeg" and len(shown["sha"]) == 64
    (file_id,) = complete["artifacts"]
    saved = asyncio.run(api.memory.get_messages("pictures"))
    answer_row = next(row for row in saved if row["role"] == "assistant")
    assert answer_row["metadata"]["images"] == [shown]
    assert answer_row["metadata"]["artifacts"] == [file_id]
    assert client.get(f"/api/media/{shown['sha']}", headers=alice).status_code == 200
    assert client.get(f"/api/files/{file_id}", headers=alice).status_code == 200

    erased = client.delete("/api/chat/pictures", headers=alice)
    assert erased.status_code == 200, erased.text
    assert client.get(f"/api/media/{shown['sha']}", headers=alice).status_code == 404
    assert client.get(f"/api/files/{file_id}", headers=alice).status_code == 404
