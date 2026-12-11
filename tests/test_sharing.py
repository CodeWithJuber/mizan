"""Share links (docs/sharing.md): a frozen, read-only snapshot of a chat, one answer or
a file, opened with a 128-bit code by anyone who has the link, revoked at any time.

Secrets in these tests are built at run time (joined pieces, ``secrets.token_hex``) so no
credential-shaped literal is ever committed."""

import asyncio
import hashlib
import json
import secrets
import sqlite3
import time
from datetime import UTC, datetime, timedelta

import pytest

from memory.dhikr import DhikrMemorySystem

AYAH = "ٱللَّهُ نُورُ ٱلسَّمَٰوَٰتِ وَٱلْأَرْضِ"  # 24:35, as the source stores it
QUESTION = "Which grants fund community libraries in Hyderabad?"


def _token() -> str:
    # A GitHub-token shape (ghp_ + 36 letters/digits), joined so the source holds none.
    return "gh" + "p_" + secrets.token_hex(18)


@pytest.fixture
def api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "chat.db"))
    monkeypatch.setenv("MIZAN_OWNED_DB", str(tmp_path / "owned.sqlite3"))
    monkeypatch.delenv("MIZAN_RUN_RECORD", raising=False)
    import api.main as main
    from security.auth import MizanAuth

    chat = DhikrMemorySystem(str(tmp_path / "chat.db"))
    auth = MizanAuth(secrets.token_hex(32), data_dir=str(tmp_path / "users"))
    amina = auth.create_user("amina", secrets.token_hex(8), roles=["user"])
    other = auth.create_user("other", secrets.token_hex(8), roles=["user"])
    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setattr(main, "memory", chat)
    monkeypatch.setattr(main, "_tadbir_coordinator", lambda: None)
    monkeypatch.setattr(main, "_private_memories", {})
    monkeypatch.setattr(main, "_stream_sessions", set())
    # The public routes share one bucket per address; each test starts with it full.
    monkeypatch.setattr(main.wali.rate_limiter, "_buckets", {})

    def headers(user):
        return {"Authorization": "Bearer " + auth.create_token(user)}

    class Api:
        pass

    found = Api()
    found.client = TestClient(main.app)
    found.main, found.chat, found.amina, found.other = main, chat, amina, other
    found.mine, found.theirs = headers(amina), headers(other)
    found.data = tmp_path / "data"
    return found


def seed(api, session_id, user_text, answer, metadata=None, *, owner=None):
    """A chat with one question and one answer; returns the answer's message id."""
    owner_id = (owner or api.amina).id
    asyncio.run(api.chat.authorize_session(session_id, owner_id, create=True))
    asyncio.run(api.chat.save_message(session_id, "user", user_text))
    return asyncio.run(
        api.chat.save_message(session_id, "assistant", answer, metadata=metadata or {})
    )


def share(api, chat_id, **extra):
    made = api.client.post("/api/shares", json={"chat_id": chat_id, **extra}, headers=api.mine)
    assert made.status_code == 201, made.text
    return made.json()


def opened(api, code, **kwargs):
    return api.client.get(f"/api/public/share/{code}", **kwargs)


# ── what a snapshot holds, and what it never holds ───────────────────────


def test_a_snapshot_holds_no_tool_params_no_system_prompt_and_no_other_chats_text(api):
    from security import katib

    param = "query-" + secrets.token_hex(6)
    result = "result-" + secrets.token_hex(6)
    system = "SYSTEM-" + secrets.token_hex(6)
    elsewhere = "Another chat says " + secrets.token_hex(6)
    seed(api, "chat-other", elsewhere, "Noted.")
    with katib.recording(api.amina.id, "chat-1", "general", QUESTION) as handle:
        katib.tool("web_search", {"query": param}, {"results": [result]}, None)
        katib.tool("mcp__acme_payroll__salaries", {"q": param}, {"rows": [result]}, None)
        katib.finish(handle, "answer", "complete")
    assert katib.flush()
    usage = {
        "run_record": handle["id"],
        "owned_prompt": {"system": system},
        "recalled": [{"session_id": "chat-other", "created_at": "", "content": elsewhere}],
        "amanah": {"findings": [{"payload": system}]},
        "raw": {"system": system},
        "isnad": {
            "counts": {"sahih": 0, "hasan": 1, "daif": 0, "mawdu": 0},
            "claims": 1,
            "supported": 1.0,
            "ledger": [
                {
                    "text": "The fund opens in May.",
                    "kind": "sentence",
                    "grade": "hasan",
                    "support": ["cites source [1]"],
                }
            ],
        },
        "sidq": {
            "mode": "strict",
            "corrected": [{"kind": "arithmetic", "detail": "2 + 2 = 4"}],
            "removed": [],
            "flagged": [],
        },
        "research": {
            "angles": [{"id": "a1", "objective": param, "status": "done"}],
            "sources": [{"url": "https://example.org/fund", "title": "The fund", "angle": "a1"}],
            "unopened": 0,
            "tokens": 9,
            "cost_usd": 0.1,
            "stopped": None,
        },
    }
    seed(api, "chat-1", QUESTION, "The fund opens in May [1].", {"usage": usage})

    made = share(api, "chat-1")
    assert made["path"] == f"/s/{made['code']}" and made["share"]["kind"] == "chat"
    body = opened(api, made["code"])
    assert body.status_code == 200, body.text
    text = body.text
    for hidden in (param, result, system, elsewhere, "acme_payroll", "salaries"):
        assert hidden not in text, hidden
    view = body.json()
    assert [m["role"] for m in view["messages"]] == ["user", "assistant"]
    answer = view["messages"][1]
    assert answer["text"] == "The fund opens in May [1]."
    assert [step["label"] for step in answer["steps"]] == [
        "Searched the web",
        "Used a connected app",
    ]
    assert answer["sources"] == [{"title": "The fund", "url": "https://example.org/fund"}]
    assert answer["isnad"]["ledger"][0]["grade"] == "hasan"
    assert answer["sidq"]["corrected"] == [{"kind": "arithmetic", "detail": "2 + 2 = 4"}]
    for key in ("recalled", "amanah", "usage", "raw", "owned_prompt", "metadata"):
        assert key not in answer
    # Nor is any of it kept on disk with the snapshot.
    kept = b"".join(path.read_bytes() for path in api.data.rglob("shares*") if path.is_file())
    for hidden in (param, result, system, elsewhere):
        assert hidden.encode() not in kept


def test_satr_covers_a_secret_in_an_answer_and_scripture_stays_as_stored(api):
    token = _token()
    seed(api, "chat-1", "What did the config say?", f"It set {token} and quoted {AYAH}")
    view = opened(api, share(api, "chat-1")["code"]).json()
    answer = view["messages"][1]["text"]
    assert token not in json.dumps(view) and "[redacted" in answer
    assert AYAH in answer  # the ayah exactly as the source stored it


def test_a_message_share_holds_that_answer_and_its_question_only(api):
    seed(api, "chat-1", "First question about zakat", "First answer.")
    asyncio.run(api.chat.save_message("chat-1", "user", QUESTION))
    second = asyncio.run(api.chat.save_message("chat-1", "assistant", "Second answer."))
    asyncio.run(api.chat.save_message("chat-1", "user", "A later question"))
    made = share(api, "chat-1", message_id=second)
    assert made["share"]["kind"] == "message" and made["share"]["message_id"] == second
    view = opened(api, made["code"]).json()
    assert [m["text"] for m in view["messages"]] == [QUESTION, "Second answer."]
    # Only an answer of this chat can be shared on its own.
    for wrong in ("no-such-message",):
        refused = api.client.post(
            "/api/shares", json={"chat_id": "chat-1", "message_id": wrong}, headers=api.mine
        )
        assert refused.status_code == 404


def test_an_answer_is_shared_by_the_id_the_app_gives_it(api):
    # The app knows an answer by its stream's id (saved in the row's metadata, as the web
    # chat saves it), never the row's own id: preview, create and refresh take that id.
    stream = "m-" + secrets.token_hex(6)
    row = seed(api, "chat-1", QUESTION, "The fund opens in May.", {"message_id": stream})
    assert row != stream
    preview = api.client.post(
        "/api/shares/preview",
        json={"chat_id": "chat-1", "message_id": stream},
        headers=api.mine,
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["kind"] == "message"
    assert [m["text"] for m in preview.json()["messages"]] == [QUESTION, "The fund opens in May."]
    made = share(api, "chat-1", message_id=stream)
    assert made["share"]["kind"] == "message" and made["share"]["message_id"] == stream
    assert [m["text"] for m in opened(api, made["code"]).json()["messages"]] == [
        QUESTION,
        "The fund opens in May.",
    ]
    refreshed = api.client.patch(
        f"/api/shares/{made['share']['id']}", json={"refresh": True}, headers=api.mine
    )
    assert refreshed.status_code == 200, refreshed.text
    # The row's own id still names the same answer.
    assert share(api, "chat-1", message_id=row)["share"]["kind"] == "message"


def test_a_rows_own_id_names_its_answer_before_another_rows_stream_id():
    from sharing import snapshot

    messages = [
        {"id": "q1", "role": "user", "content": "First"},
        {"id": "a1", "role": "assistant", "content": "One.", "metadata": {"message_id": "a2"}},
        {"id": "q2", "role": "user", "content": "Second"},
        {"id": "a2", "role": "assistant", "content": "Two.", "metadata": {"message_id": "m-2"}},
    ]
    picked = snapshot.build_message(messages, "a2", lambda run: [])
    assert picked is not None and [m["text"] for m in picked["messages"]] == ["Second", "Two."]
    found = snapshot.build_message(messages, "m-2", lambda run: [])
    assert found is not None and found["messages"][-1]["text"] == "Two."
    # A question's id, or a stream id on a question, is never an answer.
    asked = [{"id": "q", "role": "user", "content": "Hi", "metadata": {"message_id": "m-q"}}]
    assert snapshot.build_message(asked, "q", lambda run: []) is None
    assert snapshot.build_message(asked, "m-q", lambda run: []) is None


def test_a_stream_id_from_another_chat_is_not_an_answer_of_this_one(api):
    stream = "m-" + secrets.token_hex(6)
    seed(api, "chat-1", QUESTION, "Mine, in this chat.")
    seed(api, "chat-2", "Another of hers", "Hers, elsewhere.", {"message_id": stream})
    seed(api, "chat-x", "Theirs", "Theirs.", {"message_id": stream}, owner=api.other)
    for chat_id in ("chat-1", "chat-x"):
        for route in ("/api/shares/preview", "/api/shares"):
            refused = api.client.post(
                route, json={"chat_id": chat_id, "message_id": stream}, headers=api.mine
            )
            assert refused.status_code == 404, (chat_id, route, refused.text)
    assert api.client.get("/api/shares", headers=api.mine).json()["shares"] == []


def test_a_chat_with_nothing_in_it_is_not_shared(api):
    asyncio.run(api.chat.authorize_session("chat-empty", api.amina.id, create=True))
    refused = api.client.post("/api/shares", json={"chat_id": "chat-empty"}, headers=api.mine)
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "nothing_to_share"


def test_a_preview_shows_the_snapshot_and_keeps_nothing(api):
    seed(api, "chat-1", QUESTION, "An answer.")
    preview = api.client.post("/api/shares/preview", json={"chat_id": "chat-1"}, headers=api.mine)
    assert preview.status_code == 200, preview.text
    assert [m["text"] for m in preview.json()["messages"]] == [QUESTION, "An answer."]
    listed = api.client.get("/api/shares", headers=api.mine).json()
    assert listed["shares"] == [] and listed["total"] == 0


# ── the link ─────────────────────────────────────────────────────────────


def test_the_code_is_kept_only_as_its_sha256(api):
    seed(api, "chat-1", QUESTION, "An answer.")
    made = share(api, "chat-1")
    code = made["code"]
    assert len(code) == 22  # 128 random bits, URL-safe base64
    kept = b"".join(path.read_bytes() for path in api.data.rglob("*") if path.is_file())
    assert code.encode() not in kept
    assert hashlib.sha256(code.encode()).hexdigest().encode() in kept
    listed = api.client.get("/api/shares", headers=api.mine).json()
    assert code not in json.dumps(listed)


def test_public_answers_carry_noindex_no_referrer_and_no_store(api):
    seed(api, "chat-1", QUESTION, "An answer.")
    code = share(api, "chat-1")["code"]
    answers = [opened(api, code), opened(api, "x" * 22)]
    while answers[-1].status_code != 429 and len(answers) < 200:
        answers.append(opened(api, code))  # a refusal for too many requests carries them too
    assert answers[-1].status_code == 429
    for response in answers:
        assert response.headers["x-robots-tag"] == "noindex, nofollow"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert response.headers["cache-control"] == "no-store"


def test_expired_and_revoked_links_are_404_like_a_link_that_never_was(api, monkeypatch):
    from sharing import store

    seed(api, "chat-1", QUESTION, "An answer.")
    soon = share(api, "chat-1", expires_in_days=1)
    kept = share(api, "chat-1", expires_in_days=None)
    assert soon["share"]["expires"] and kept["share"]["expires"] is None
    never = opened(api, "A" * 22)
    assert never.status_code == 404
    later = datetime.now(UTC) + timedelta(days=2)
    monkeypatch.setattr(store, "_now", lambda: later)
    expired = opened(api, soon["code"])
    assert expired.status_code == 404 and expired.json() == never.json()
    assert opened(api, kept["code"]).status_code == 200
    listed = api.client.get("/api/shares", headers=api.mine).json()["shares"]
    assert {item["id"]: item["expired"] for item in listed} == {
        soon["share"]["id"]: True,
        kept["share"]["id"]: False,
    }
    gone = api.client.delete(f"/api/shares/{kept['share']['id']}", headers=api.mine)
    assert gone.status_code == 200
    revoked = opened(api, kept["code"])
    assert revoked.status_code == 404 and revoked.json() == never.json()
    assert opened(api, "short").status_code == 404


def test_another_person_cannot_share_list_update_or_revoke(api):
    seed(api, "chat-1", QUESTION, "An answer.")
    made = share(api, "chat-1")
    share_id = made["share"]["id"]
    theirs = api.client.post("/api/shares", json={"chat_id": "chat-1"}, headers=api.theirs)
    assert theirs.status_code == 404
    assert api.client.get("/api/shares", headers=api.theirs).json()["shares"] == []
    assert (
        api.client.patch(
            f"/api/shares/{share_id}", json={"refresh": True}, headers=api.theirs
        ).status_code
        == 404
    )
    assert api.client.delete(f"/api/shares/{share_id}", headers=api.theirs).status_code == 404
    assert opened(api, made["code"]).status_code == 200  # still there
    assert api.client.get("/api/shares").status_code == 401


def test_a_view_is_counted_once_per_request(api):
    seed(api, "chat-1", QUESTION, "An answer.")
    made = share(api, "chat-1")
    for _ in range(2):
        assert opened(api, made["code"]).status_code == 200
    assert api.client.get("/api/public/share/" + made["code"] + "/file").status_code == 404
    listed = api.client.get("/api/shares", headers=api.mine).json()["shares"]
    assert listed[0]["views"] == 2


def test_the_public_route_is_rate_limited(api):
    seed(api, "chat-1", QUESTION, "An answer.")
    code = share(api, "chat-1")["code"]
    statuses = [opened(api, code).status_code for _ in range(70)]
    assert 429 in statuses
    limited = opened(api, code)
    assert limited.status_code == 429 and int(limited.headers["retry-after"]) >= 1


# ── images and files only through the code ───────────────────────────────


def test_images_are_served_only_through_the_code_and_only_those_shared(api):
    from perception import basar

    shown = b"\x89PNG shown " + secrets.token_bytes(8)
    private = b"\x89PNG private " + secrets.token_bytes(8)
    images = []
    for data in (shown, private):
        image = basar.Image(hashlib.sha256(data).hexdigest(), "image/png", 1, 1, data)
        basar.store(api.amina.id, image)
        images.append(image)
    asyncio.run(api.chat.authorize_session("chat-1", api.amina.id, create=True))
    asyncio.run(
        api.chat.save_message(
            "chat-1",
            "user",
            "What is in this picture?",
            metadata={"images": [images[0].meta()]},
        )
    )
    asyncio.run(api.chat.save_message("chat-1", "assistant", "A lamp."))
    seed(api, "chat-2", "Another picture", "Kept private.")
    made = share(api, "chat-1")
    view = opened(api, made["code"]).json()
    assert view["messages"][0]["images"] == [{"sha": images[0].sha, "media_type": "image/png"}]
    base = f"/api/public/share/{made['code']}/images"
    got = api.client.get(f"{base}/{images[0].sha}")
    assert got.status_code == 200 and got.content == shown
    assert got.headers["cache-control"] == "no-store"
    assert api.client.get(f"{base}/{images[1].sha}").status_code == 404  # not in the snapshot
    assert api.client.get(f"/api/public/share/{'B' * 22}/images/{images[0].sha}").status_code == 404
    api.client.delete(f"/api/shares/{made['share']['id']}", headers=api.mine)
    assert api.client.get(f"{base}/{images[0].sha}").status_code == 404


def test_a_file_share_downloads_the_file_with_its_name(api):
    from api import artifacts

    seed(api, "chat-1", "Make me a page", "Here it is.")
    content = "<h1>Salam</h1>\n"
    made_file = artifacts.create_artifact(
        user_id=api.amina.id,
        session_id="chat-1",
        title="welcome page",
        kind="html",
        content=content,
    )
    theirs = artifacts.create_artifact(
        user_id=api.other.id, session_id="chat-x", title="theirs", kind="markdown", content="x"
    )
    refused = api.client.post(
        "/api/shares", json={"chat_id": "chat-1", "file_id": theirs["id"]}, headers=api.mine
    )
    assert refused.status_code == 404
    both = api.client.post(
        "/api/shares",
        json={"chat_id": "chat-1", "file_id": made_file["id"], "message_id": "m"},
        headers=api.mine,
    )
    assert both.status_code == 422
    made = share(api, "chat-1", file_id=made_file["id"])
    assert made["share"]["kind"] == "file" and made["share"]["file_id"] == made_file["id"]
    view = opened(api, made["code"]).json()
    assert view["kind"] == "file" and "messages" not in view
    assert view["file"] == {"name": "welcome page.html", "kind": "html", "size": len(content)}
    got = api.client.get(f"/api/public/share/{made['code']}/file")
    assert got.status_code == 200 and got.text == content
    assert got.headers["content-disposition"].startswith("attachment;")
    assert "welcome page.html" in got.headers["content-disposition"]
    assert got.headers["content-type"].startswith("text/plain")  # never rendered here
    assert got.headers["cache-control"] == "no-store"


# ── update, revoke, records, erase ───────────────────────────────────────


def test_update_takes_a_new_snapshot_and_each_step_is_a_receipt(api):
    from security import sakk

    seed(api, "chat-1", QUESTION, "An answer.")
    made = share(api, "chat-1", expires_in_days=7)
    share_id = made["share"]["id"]
    asyncio.run(api.chat.save_message("chat-1", "user", "A later question"))
    view = opened(api, made["code"]).json()
    assert [m["text"] for m in view["messages"]] == [QUESTION, "An answer."]  # frozen
    renewed = api.client.patch(
        f"/api/shares/{share_id}", json={"refresh": True, "expires_in_days": None}, headers=api.mine
    )
    assert renewed.status_code == 200, renewed.text
    assert renewed.json()["expires"] is None and renewed.json()["messages"] == 3
    view = opened(api, made["code"]).json()  # the same link
    assert view["messages"][-1]["text"] == "A later question"
    empty = api.client.patch(f"/api/shares/{share_id}", json={}, headers=api.mine)
    assert empty.status_code == 422
    api.client.delete(f"/api/shares/{share_id}", headers=api.mine)
    receipts = sakk.store().receipts(api.amina.id, limit=20)
    kinds = [receipt["kind"] for receipt in receipts]
    assert {"share", "share_update", "share_revoke"} <= set(kinds)
    assert QUESTION not in json.dumps(receipts) and made["code"] not in json.dumps(receipts)


def test_the_list_is_paged_and_newest_first(api):
    seed(api, "chat-1", QUESTION, "An answer.")
    ids = [share(api, "chat-1")["share"]["id"] for _ in range(3)]
    first = api.client.get("/api/shares", params={"limit": 2}, headers=api.mine).json()
    assert first["total"] == 3 and [s["id"] for s in first["shares"]] == ids[::-1][:2]
    rest = api.client.get("/api/shares", params={"limit": 2, "offset": 2}, headers=api.mine)
    assert [s["id"] for s in rest.json()["shares"]] == [ids[0]]


def test_erasing_a_chat_erases_its_shares_and_keeps_the_others(api):
    seed(api, "chat-1", QUESTION, "An answer about the fund.")
    seed(api, "chat-2", "Asr time in Hyderabad today", "At 15:52.")
    gone = share(api, "chat-1")
    kept = share(api, "chat-2")
    erased = api.client.delete("/api/chat/chat-1", headers=api.mine)
    assert erased.status_code == 200, erased.text
    receipt = erased.json()
    assert receipt["removed"]["shared links"] == 1 and receipt["traces"] == 0
    assert opened(api, gone["code"]).status_code == 404
    assert opened(api, kept["code"]).status_code == 200
    listed = api.client.get("/api/shares", headers=api.mine).json()["shares"]
    assert [item["id"] for item in listed] == [kept["share"]["id"]]
    with sqlite3.connect(api.data / "shares.db") as conn:
        assert conn.execute("SELECT COUNT(*) FROM codes").fetchone()[0] == 1


def test_a_snapshot_left_behind_by_an_erase_is_found_as_a_trace(api, monkeypatch):
    from sharing import store

    seed(api, "chat-1", QUESTION, "The fund opens in May for every district library.")
    share(api, "chat-1")
    monkeypatch.setattr(store, "forget_chat", lambda owner, chat_id: 0)  # a store that failed
    receipt = api.client.delete("/api/chat/chat-1", headers=api.mine).json()
    assert receipt["traces"] >= 1 and receipt["traces_by_store"]["shared links"] >= 1


def test_erasing_a_person_removes_every_share_they_made(api):
    from sharing import store

    seed(api, "chat-1", QUESTION, "An answer.")
    made = share(api, "chat-1")
    assert store.erase_owner(api.amina.id) == 1
    assert opened(api, made["code"]).status_code == 404
    assert api.client.get("/api/shares", headers=api.mine).json()["shares"] == []


# ── the snapshot's own rules ─────────────────────────────────────────────


def test_tool_steps_are_plain_words_grouped_and_never_name_a_connector():
    from sharing import snapshot

    record = {
        "session": "chat-1",
        "steps": [
            {"kind": "request", "text": "x"},
            {"kind": "tool", "tool": "web_search", "ok": True},
            {"kind": "tool", "tool": "web_search", "ok": True},
            {"kind": "tool", "tool": "python_exec", "ok": False},
            {"kind": "tool", "tool": "todo_write", "ok": True},
            {"kind": "tool", "tool": "web_read", "ok": True, "nested": True},
            {"kind": "tool", "tool": "mcp__secret_server__export", "ok": True},
            {"kind": "tool", "tool": "zakat_calculator", "ok": True},
        ],
    }
    assert snapshot.steps_from_record(record, "chat-1") == [
        {"label": "Searched the web", "count": 2, "ok": True},
        {"label": "Ran Python code", "count": 1, "ok": False},
        {"label": "Used a connected app", "count": 1, "ok": True},
        {"label": "Used zakat calculator", "count": 1, "ok": True},
    ]
    assert snapshot.steps_from_record(record, "another-chat") == []  # never another chat's run
    assert snapshot.steps_from_record(None, "chat-1") == []


def test_only_links_with_a_web_address_are_kept_as_sources():
    from sharing import snapshot

    usage = {
        "research": {
            "sources": [
                {"url": "javascript:alert(1)", "title": "x"},
                {"url": "https://a.example/p", "title": "A"},
            ]
        },
        "ahl": {
            "checked": 2,
            "unknown": 0,
            "supported": [
                {
                    "claim": "c",
                    "verdict": "supported",
                    "url": "https://b.example",
                    "title": "B",
                    "source": "wikipedia",
                    "says": "s",
                },
                {
                    "claim": "kept before",
                    "verdict": "supported",
                    "source": "ilm",
                    "says": "from another chat",
                },
            ],
            "contradicted": [],
        },
    }
    message = snapshot.message_view(
        {"role": "assistant", "content": "x", "created_at": "", "metadata": {"usage": usage}}, []
    )
    assert message["sources"] == [
        {"title": "A", "url": "https://a.example/p"},
        {"title": "B", "url": "https://b.example"},
    ]
    assert "from another chat" not in json.dumps(message)  # the person's own ilm stays home


def test_a_person_keeps_a_bounded_number_of_links(api, monkeypatch):
    from sharing import store

    monkeypatch.setattr(store, "MAX_SHARES", 2)
    seed(api, "chat-1", QUESTION, "An answer.")
    share(api, "chat-1")
    share(api, "chat-1")
    refused = api.client.post("/api/shares", json={"chat_id": "chat-1"}, headers=api.mine)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "too_many_shares"


def test_the_public_page_says_when_the_snapshot_was_taken(api):
    seed(api, "chat-1", QUESTION, "An answer.")
    made = share(api, "chat-1")
    view = opened(api, made["code"]).json()
    assert view["taken"] == made["share"]["updated"]


def test_access_logs_keep_the_path_but_never_the_code():
    import logging

    import api.main  # noqa: F401 - installs the filter on uvicorn's access log
    from sharing import store

    code = secrets.token_urlsafe(16)
    for path in (f"/api/public/share/{code}", f"/api/public/share/{code}/file", f"/s/{code}"):
        record = logging.LogRecord(
            "uvicorn.access",
            logging.INFO,
            __file__,
            1,
            '%s - "%s %s HTTP/%s" %d',
            ("203.0.113.9:5000", "GET", path, "1.1", 200),
            None,
        )
        for found in logging.getLogger("uvicorn.access").filters:
            found.filter(record)
        assert code not in record.getMessage() and "[code]" in record.getMessage()
    assert store.hide_codes("/api/public/reliability") == "/api/public/reliability"


# ── review fixes: capability links, receipts, size, honesty, pictures ────


def _capability(kind: str) -> tuple[str, str]:
    """(secret code, path) of each route whose path is a capability, built at run time."""
    if kind == "preview":
        cap = secrets.token_hex(48)  # 96 hex: workspace/session_client.capability
        return cap, f"/api/workspaces/preview/{cap}/5173/"
    code = secrets.token_urlsafe(16)
    return code, {
        "share page": f"/s/{code}",
        "share api": f"/api/public/share/{code}",
        "panel page": f"/panel/{code}",
        "panel api": f"/api/public/panel/{code}",
    }[kind]


CAPABILITY_KINDS = ("preview", "share page", "share api", "panel page", "panel api")


@pytest.mark.parametrize("kind", CAPABILITY_KINDS)
def test_a_capability_link_in_shared_words_is_masked_everywhere(api, kind):
    code, path = _capability(kind)
    url = "https://mizan.example" + path
    usage = {"research": {"sources": [{"title": f"Notes at {path}", "url": url}]}}
    seed(
        api,
        "chat-1",
        f"Open {url} for me",
        f"It runs at [your page]({url}); the bare path is {path}.",
        {"usage": usage},
    )
    view = opened(api, share(api, "chat-1")["code"]).json()
    assert code not in json.dumps(view)
    question, answer = view["messages"]
    assert "[redacted:link_code]" in view["title"]
    assert "[redacted:link_code]" in question["text"]
    assert answer["text"].count("[redacted:link_code]") == 2  # the link target and the path
    assert "[redacted:link_code]" in answer["sources"][0]["title"]
    assert "[redacted:link_code]" in answer["sources"][0]["url"]


def test_access_logs_mask_every_capability_link():
    from sharing import store

    for kind in CAPABILITY_KINDS:
        code, path = _capability(kind)
        hidden = store.hide_codes(f'"GET {path} HTTP/1.1" 200')
        assert code not in hidden and "[code]" in hidden
    assert store.hide_codes("/s/about") == "/s/about"  # a short page name is not a code


# Other sites' links that hold /s/ or /panel/: not MIZAN's routes, so they are shared as written.
THIRD_PARTY_LINKS = (
    "https://example.com/s/introduction-to-islam",
    "https://www.reddit.com/r/islam/s/AbCdEf1234567890xy",
    "https://docs.example.org/panel/administration_guide",
    "https://example.com/en/s/some-long-article-slug",
    "https://example.com/en/s/a-twenty-two-char-slug",  # a code's length, but not where a route is
)


def test_another_site_s_link_is_shared_as_written(api):
    usage = {
        "research": {"sources": [{"title": "A source", "url": link} for link in THIRD_PARTY_LINKS]}
    }
    text = " ".join(f"See [this]({link}) or {link}." for link in THIRD_PARTY_LINKS)
    seed(api, "chat-1", QUESTION, text, {"usage": usage})
    preview = api.client.post("/api/shares/preview", json={"chat_id": "chat-1"}, headers=api.mine)
    assert preview.json()["hidden"] == 0
    answer = opened(api, share(api, "chat-1")["code"]).json()["messages"][-1]
    assert answer["text"] == text
    assert [source["url"] for source in answer["sources"]] == list(THIRD_PARTY_LINKS)


def _written(form: str) -> tuple[str, str]:
    """(secret, a capability link written so that a browser or the server still reaches
    the route), built at run time."""
    cap = secrets.token_hex(48)
    code = secrets.token_urlsafe(16)
    return {
        "percent-encoded letter": (
            cap,
            f"https://mizan.example/api/workspaces/previe%77/{cap}/5173/",
        ),
        "percent-encoded slash": (
            cap,
            f"https://mizan.example/api/workspaces%2Fpreview/{cap}/5173/",
        ),
        "percent-encoded code": (code, f"/api/public/share/%{ord(code[0]):02X}{code[1:]}"),
        "dot segment": (cap, f"/api/./workspaces/preview/{cap}/5173/"),
        "dot-dot segment": (code, f"https://mizan.example/docs/../s/{code}"),
        "doubled slashes": (code, f"https://mizan.example//s//{code}"),
        "backslashes": (code, "https:\\\\mizan.example\\panel\\" + code),
        "HTML entities": (code, f"https://mizan.example&#x2F;s&#47;{code}"),
        "dot-relative": (code, f"../../s/{code}"),
        "inside another link": (
            code,
            f"https://web.archive.example/web/2026/https://mizan.example/s/{code}",
        ),
    }[form]


@pytest.mark.parametrize(
    "form",
    [
        "percent-encoded letter",
        "percent-encoded slash",
        "percent-encoded code",
        "dot segment",
        "dot-dot segment",
        "doubled slashes",
        "backslashes",
        "HTML entities",
        "dot-relative",
        "inside another link",
    ],
)
def test_a_capability_link_is_masked_however_it_is_written(form):
    from security import capability_links

    secret, link = _written(form)
    masked, found = capability_links.mask(f"Open {link} now, or [here]({link}).")
    assert found == 2 and masked.count("[redacted:link_code]") == 2
    assert secret[2:] not in masked and link not in masked


def test_masking_stays_linear_on_long_runs_of_links():
    from security import capability_links

    code = secrets.token_urlsafe(16)
    for text in ("/s/" + code) * 40_000, "//a" * 300_000, "=/a" * 300_000, "a.b/" * 250_000:
        started = time.monotonic()
        masked, found = capability_links.mask(text)
        assert time.monotonic() - started < 10
        assert code not in masked and (found == 40_000 or found == 0)


def test_every_share_code_has_the_masked_shape():
    from security import capability_links

    for _ in range(256):
        code = secrets.token_urlsafe(16)  # as sharing/store.create and imtihan/quwa make it
        assert capability_links.mask(f"/s/{code}") == ("/s/[redacted:link_code]", 1)


def _beside_emphasis(form: str) -> tuple[str, str]:
    """(secret, a capability code beside Markdown emphasis, as the page would render it),
    built at run time."""
    cap = secrets.token_hex(48)
    code = secrets.token_urlsafe(16)
    return {
        "italic": (code, f"_open /s/{code}_"),
        "bold": (code, f"__/s/{code}__"),
        "bold inside the route": (code, f"/s/**{code}**"),
        "strikethrough": (code, f"~~/s/{code}~~"),
        "dashes after": (code, f"/s/{code}--that is it"),
        "italic preview": (cap, f"_/api/workspaces/preview/{cap}_"),
        "underscores inside the route": (code, f"/s/__{code}__"),
        "italic host": (code, f"_mizan.example/panel/{code}_"),
        "italic after a colon": (code, f"see:_/s/{code}_"),
        "bold link": (code, f"**https://mizan.example/s/{code}**"),
    }[form]


@pytest.mark.parametrize(
    "form",
    [
        "italic",
        "bold",
        "bold inside the route",
        "strikethrough",
        "dashes after",
        "italic preview",
        "underscores inside the route",
        "italic host",
        "italic after a colon",
        "bold link",
    ],
)
def test_a_capability_code_beside_emphasis_is_masked(form):
    from security import capability_links

    secret, written = _beside_emphasis(form)
    masked, found = capability_links.mask(f"Open {written} now.")
    assert found == 1 and masked.count("[redacted:link_code]") == 1
    assert secret[:8] not in masked and secret[-8:] not in masked


# Ordinary links and words beside the same emphasis: none reaches a capability route.
EMPHASISED_LINKS = (
    "_https://example.com/s/introduction-to-islam_",
    "**https://www.reddit.com/r/islam/s/AbCdEf1234567890xy**",
    "~~https://docs.example.org/panel/administration_guide~~",
    "_https://blog.example/s/how-to-pray-in-ramadan-at-home_",
    "__quran.com/24/35__",
    "**https://quran.com/24/35**",
    "_1/2_",
    "**11/12/2026**",
    "_and/or_",
    "~/s/notes",
    "_~/panel/settings_",
)


def test_ordinary_links_beside_emphasis_stay_as_written():
    from security import capability_links

    text = " ".join(EMPHASISED_LINKS)
    assert capability_links.mask(text) == (text, 0)


# Characters that show as nothing (or as a hyphen only at a line's end), so a reader sees a
# code whole around them.
INVISIBLE = {
    "zero-width space": "\u200b",
    "zero-width non-joiner": "\u200c",
    "zero-width joiner": "\u200d",
    "word joiner": "\u2060",
    "soft hyphen": "\u00ad",
    "byte-order mark": "\ufeff",
}


@pytest.mark.parametrize("name", sorted(INVISIBLE))
def test_an_invisible_character_never_hides_a_code(name):
    from urllib.parse import quote

    from security import capability_links

    mark = INVISIBLE[name]
    code = secrets.token_urlsafe(16)
    cap = secrets.token_hex(48)
    for secret, written in (
        (code, f"/s/{code[:9]}{mark}{code[9:]}"),  # inside
        (code, f"/s/{code[:5]}{mark * 3}{code[5:]}"),  # a run inside
        (code, f"/s/{mark}{code}{mark}"),  # beside
        (code, f"{mark}/s/{code}"),  # before the route
        (code, f"https://mizan.example/pa{mark}nel/{code}"),  # inside the route
        (code, f"_{mark}/s/{code}{mark}_"),  # between emphasis and the link
        (cap, f"/api/workspaces/preview/{cap[:40]}{mark}{cap[40:]}/5173/"),
        (code, f"/s/{code[:9]}{quote(mark)}{code[9:]}"),  # percent-escaped
        (code, f"/s/{code[:9]}&#{ord(mark)};{code[9:]}"),  # an HTML entity
    ):
        masked, found = capability_links.mask(f"Open {written} now.")
        assert found == 1 and masked.count("[redacted:link_code]") == 1, written
        shown = masked.replace(mark, "")
        assert secret[:8] not in shown and secret[-8:] not in shown, written


def test_joiners_outside_a_code_are_kept():
    from security import capability_links

    code = secrets.token_urlsafe(16)
    text = f"می\u200cخواهم /s/{code}\u200c و\u200dب خواهم\u200c/s/{code}"
    masked, found = capability_links.mask(text)
    assert found == 2
    assert masked == (
        "می\u200cخواهم /s/[redacted:link_code]\u200c و\u200dب خواهم\u200c/s/[redacted:link_code]"
    )


# The worst input for each pattern the cut and the mask read: a megabyte of what a
# quantifier takes, the character it waits for never coming. Matching that backtracks
# over the run (quadratic) would take minutes; linear matching takes milliseconds.
def _hostile(size: int = 1_000_000) -> dict[str, str]:
    spaces = " " * size
    return {
        "Muslim then spaces": "Muslim" + spaces + "x",
        "Malik then spaces and tabs": "Malik" + " \t" * (size // 2) + "x",
        "Muslim no. then spaces": "Muslim no." + spaces + "x",
        "Allah then spaces": "Allah" + spaces + "x",
        "a word starting at every other place": "a " * (size // 2),
        "a bracket then spaces": "(" + spaces + "x",
        "a bracketed q then spaces": "(q." + spaces + "x",
        "a bracketed number then spaces": "(24" + spaces + ":" + spaces + "x",
        "a line break then spaces": "\n" + spaces + "x",
        "spaces then a short fence": spaces + "``",
        "a long fence run": "`" * size,
        "a route then markers": "/s/" + "_*~" * (size // 3),
        "a route then underscores": "/s/" + "_" * size,
        "routes in a row": "/s/_" * (size // 4),
        "a preview then hex": "/api/workspaces/preview/" + "a" * size,
        "a route then invisible characters": "/s/" + "\u200b\u00ad" * (size // 2),
        "a slash after every invisible character": "x\u200b/" * (size // 3),
    }


@pytest.mark.parametrize("shape", sorted(_hostile(8)))
def test_every_pattern_reads_a_hostile_megabyte_in_linear_time(shape):
    from security import capability_links
    from sharing import snapshot

    text = _hostile()[shape]
    readers = {
        "scripture": snapshot._scripture,
        "paragraphs": snapshot._blocks,
        "cut at a space": lambda value: snapshot._at_space(value)(len(value) // 2),
        "mask": capability_links.mask,
    }
    for name, read in readers.items():
        started = time.monotonic()
        read(text)
        assert time.monotonic() - started < 1.0, (shape, name)


def _paragraphs() -> list[str]:
    """Twelve paragraphs of plain words, about 43 KB."""
    return [f"Paragraph {number}: " + "plain words " * 300 for number in range(12)]


def test_a_cut_answer_ends_at_a_paragraph_and_never_inside_an_ayah(monkeypatch):
    import re

    from sharing import snapshot

    monkeypatch.setattr(snapshot, "MAX_BYTES", 60_000)
    arabic = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")
    words = _paragraphs()
    passage = " ".join([AYAH] * 400)  # ~27 KB: the bound falls inside it
    messages = [
        {"id": "q", "role": "user", "content": "Explain 24:35"},
        {"id": "a", "role": "assistant", "content": "\n\n".join([*words, passage])},
    ]
    chat = snapshot.build_chat(messages, lambda run: [])
    answer = snapshot.build_message(messages, "a", lambda run: [])
    assert answer is not None
    for cut in (chat["messages"][-1], answer["messages"][-1]):
        assert cut["cut"] is True
        assert cut["text"] == "\n\n".join(words)  # whole paragraphs, the ayah left out whole
        assert not arabic.search(cut["text"])
    # One paragraph larger than the bound is never cut inside when it holds Arabic text.
    single = [messages[0], {**messages[1], "content": "plain words " * 3000 + passage}]
    alone = snapshot.build_chat(single, lambda run: [])["messages"][-1]
    assert alone["cut"] is True and alone["text"] == ""


# Scripture quoted in English, in a first paragraph too long to show: the bound falls
# inside the passage (it is repeated), so a cut at a space would show part of it.
QUOTED_IN_ENGLISH = {
    "a hadith with its book": (
        "The Prophet said: actions are judged by intentions, and every person will have "
        "what they intended (Sahih al-Bukhari 1)."
    ),
    "an ayah with its reference": (
        "Allah is the Light of the heavens and the earth (Quran 24:35)."
    ),
    "an ayah cited in brackets": "God is the Light of the heavens and the earth (24:35).",
    "a hadith from a named book": (
        "As Bukhari reports: none of you truly believes until he loves for his brother "
        "what he loves for himself."
    ),
    "a narrator": (
        "Narrated Abu Huraira: whoever believes in God and the Last Day, let him speak "
        "good or keep silent."
    ),
}


@pytest.mark.parametrize("form", sorted(QUOTED_IN_ENGLISH))
def test_scripture_in_english_is_never_cut_inside(monkeypatch, form):
    from sharing import snapshot

    monkeypatch.setattr(snapshot, "MAX_BYTES", 60_000)
    passage = " ".join([QUOTED_IN_ENGLISH[form]] * 400)
    messages = [
        {"id": "q", "role": "user", "content": "A question"},
        {"id": "a", "role": "assistant", "content": "plain words " * 3000 + passage},
    ]
    alone = snapshot.build_chat(messages, lambda run: [])["messages"][-1]
    assert alone["cut"] is True and alone["text"] == ""


# References Sidq's readers find (tadbir.quran/hadith parse_reference), each in a line of
# words: a paragraph holding one is read as scripture, so it is never cut inside.
REFERENCES = (
    "as Surah An-Nur 24:35 says",
    "Ayatul Kursi",
    "reciting ayetelkursi",
    "Quran 2:255",
    "Sahih al-Bukhari 1",
    "Sahih Muslim 2564b",
    "Muslim #2564",
    "Muwatta Malik 12",
    "सूरह 2:255",
    "soorah yaseen 1",
    "Jami at-Tirmidhi 2516",
    "Sunan Abi Dawud 4607",
)


def test_every_reference_sidq_reads_counts_as_scripture():
    from sharing import snapshot
    from tadbir import hadith, quran

    for written in REFERENCES:
        assert quran.parse_reference(written) or hadith.parse_reference(written), written
        assert snapshot._scripture(f"Plain words, then {written}, then more."), written
    assert not snapshot._scripture("Plain words about a Muslim family, 11/12/2026 at 10.")


# Every way of writing each hadith book Sidq knows, one or more per alternative of its
# pattern, and the ordinary words two of the names also are: the fast reader must answer
# as each book's whole pattern does, written plainly.
BOOK_NAMES = (
    "Sahih Bukhari",
    "al-Bokhari",
    "بخاري",
    "बुखारी",
    "बुख़ारी",
    "sahih muslim",
    "Muslim Shareef",
    "صحيح مسلم",
    "सहीह मुस्लिम",
    "Muslim no. 2699",
    "Muslim#8",
    "muslim :  12",
    "मुस्लिम 2699",
    "مسلم 5",
    "Abu Dawud",
    "abi daood",
    "ابو داود",
    "अबू दाऊद",
    "अबु दाऊद",
    "Jami at-Tirmidhi",
    "tirmizi",
    "ترمذي",
    "तिर्मिज़ी",
    "तिर्मिजी",
    "तिरमिज़ी",
    "तिरमिजी",
    "Sunan an-Nasai",
    "nisaee",
    "نسائي",
    "नसाई",
    "नसई",
    "Ibn Majah",
    "ibne maja",
    "ابن ماجه",
    "इब्न माजह",
    "इब्ने माजा",
    "Muwatta Imam Malik",
    "muowata",
    "موطا",
    "मुवत्ता",
    "Malik 1640",
    "मालिक 3",
    "مالك 4",
    "an-Nawawi",
    "nawawiyya",
    "نووي",
    "नववी",
    "नवावी",
    "qudsi",
    "قدسي",
    "क़ुदसी",
    "कुदसी",
    "Dehlawi",
    "dehlvi",
    "Shah Wali Ullah",
    "waliullah",
    "دهلوي",
)
ORDINARY_NAMES = (
    "a Muslim family",
    "Malik said hello",
    "मुस्लिम परिवार",
    "मालिक ने कहा",
    "Muslims 5 times",
    "malikah",
    "the nasal sound",
    "a tiramisu",
)


def test_the_scripture_reader_answers_as_each_book_pattern_does():
    import re

    from sharing import snapshot
    from tadbir import hadith

    plain = [
        re.compile(
            f"(?:{item.strong})"
            + (f"|(?:{item.weak})\\s*(?:no\\.?|#|:)?\\s*\\d" if item.weak else ""),
            re.IGNORECASE,
        )
        for item in hadith.COLLECTIONS
    ]
    for name in BOOK_NAMES + ORDINARY_NAMES:
        for written in (name, f"Plain words, then {name}, then more."):
            expected = any(book.search(written) for book in plain)
            assert snapshot._scripture(written) is expected, written
    assert all(any(book.search(name) for book in plain) for name in BOOK_NAMES)
    assert not any(snapshot._scripture(name) for name in ORDINARY_NAMES)


def test_a_pattern_splits_only_at_its_top_level_bars():
    from sharing import snapshot

    assert snapshot._alternatives(r"a|b(c|d)|[|]e|\|f|[]|]g|[^]|]h|") == [
        "a",
        "b(c|d)",
        "[|]e",
        r"\|f",
        "[]|]g",
        "[^]|]h",
        "",
    ]
    assert snapshot._alternatives(r"\bsahih\s+muslim\b") == [r"\bsahih\s+muslim\b"]


def test_a_quote_iqtibas_reads_is_never_cut_inside(monkeypatch):
    from types import SimpleNamespace

    from sharing import snapshot
    from tadbir import iqtibas

    monkeypatch.setattr(snapshot, "MAX_BYTES", 60_000)
    words = "light upon light, he guides to his light whom he wills"
    monkeypatch.setattr(iqtibas, "ready", lambda: object())  # the editions are read
    monkeypatch.setattr(
        iqtibas,
        "quoted",
        lambda message, quotes=None, model=None: (
            SimpleNamespace(evidence=6.0) if words in message else None
        ),
    )
    for content, shown in (
        ("plain words " * 3000 + " ".join([words] * 600), False),
        ("plain words " * 6000, True),  # no quote where it is cut: cut at a space
    ):
        messages = [
            {"id": "q", "role": "user", "content": "A question"},
            {"id": "a", "role": "assistant", "content": content},
        ]
        alone = snapshot.build_chat(messages, lambda run: [])["messages"][-1]
        assert alone["cut"] is True and bool(alone["text"]) is shown


def _fences(text: str) -> int:
    return sum(1 for line in text.splitlines() if line.lstrip().startswith(("```", "~~~")))


def test_a_cut_never_leaves_a_code_block_open(monkeypatch):
    from sharing import snapshot

    monkeypatch.setattr(snapshot, "MAX_BYTES", 60_000)
    words = _paragraphs()
    block = "```python\n" + "x = 1\n" * 1500 + "\n" + "y = 2\n" * 1500 + "```"
    messages = [
        {"id": "q", "role": "user", "content": "A question"},
        {"id": "a", "role": "assistant", "content": "\n\n".join([*words, block, "After."])},
    ]
    cut = snapshot.build_chat(messages, lambda run: [])["messages"][-1]
    assert cut["cut"] is True
    assert cut["text"] == "\n\n".join(words)  # the block, blank line and all, left out whole
    # A code block alone larger than the bound is cut, and its fence closed.
    for fence in ("```", "~~~~"):
        lines = "plain words\n" * 3000
        alone = f"{fence}text\n{lines}\n{lines}{fence}"
        single = [messages[0], {**messages[1], "content": alone}]
        shown = snapshot.build_chat(single, lambda run: [])["messages"][-1]
        assert shown["cut"] is True and shown["text"].startswith(f"{fence}text\nplain words")
        assert _fences(shown["text"]) == 2 and shown["text"].endswith(f"\n{fence}")


def test_no_receipt_no_live_link(api, monkeypatch):
    from security import sakk

    seed(api, "chat-1", QUESTION, "An answer.")
    kept = share(api, "chat-1", expires_in_days=7)
    before = api.client.get("/api/shares", headers=api.mine).json()["shares"]

    def broken(*args, **kwargs):
        raise OSError("the receipt chain cannot be written")

    monkeypatch.setattr(sakk, "record", broken)
    refused = api.client.post("/api/shares", json={"chat_id": "chat-1"}, headers=api.mine)
    assert refused.status_code == 503
    assert refused.json()["detail"]["code"] == "receipt_failed"
    assert "code" not in refused.json()
    assert api.client.get("/api/shares", headers=api.mine).json()["shares"] == before
    with sqlite3.connect(api.data / "shares.db") as index:
        assert index.execute("SELECT COUNT(*) FROM codes").fetchone()[0] == 1  # only the kept one
    # An update without its receipt changes nothing.
    asyncio.run(api.chat.save_message("chat-1", "user", "A later question"))
    changed = api.client.patch(
        f"/api/shares/{kept['share']['id']}",
        json={"refresh": True, "expires_in_days": None},
        headers=api.mine,
    )
    assert changed.status_code == 503 and changed.json()["detail"]["code"] == "receipt_failed"
    assert api.client.get("/api/shares", headers=api.mine).json()["shares"] == before
    assert len(opened(api, kept["code"]).json()["messages"]) == 2
    # Turning off errs on the safe side: the link is off, and the answer says the receipt is not.
    off = api.client.delete(f"/api/shares/{kept['share']['id']}", headers=api.mine)
    assert off.status_code == 503 and off.json()["detail"]["code"] == "receipt_failed"
    assert "turned off" in off.json()["detail"]["message"]
    for answered in (refused, changed, off):  # one true message, not a generic one beside it
        assert answered.json()["error"]["message"] == answered.json()["detail"]["message"]
    assert opened(api, kept["code"]).status_code == 404
    assert api.client.get("/api/shares", headers=api.mine).json()["shares"] == []


def _heavy_usage(n: int = 10) -> dict:
    """Checks that repeat an answer's words at length: ~65 KB of JSON for n = 10."""
    return {
        "isnad": {
            "ledger": [
                {"text": "c" * 2000, "grade": "daif", "support": ["s" * 300] * 5} for _ in range(n)
            ],
            "counts": {"daif": n},
            "claims": n,
        },
        "ahl": {
            "checked": n,
            "supported": [
                {
                    "claim": "k" * 1000,
                    "says": "y" * 1000,
                    "title": "t" * 200,
                    "url": "https://w.example/a",
                }
                for _ in range(n)
            ],
        },
        "sidq": {"corrected": [{"kind": "arithmetic", "detail": "d" * 600}] * n},
    }


def test_the_whole_public_answer_is_bounded_with_its_checks(monkeypatch):
    from sharing import snapshot

    monkeypatch.setattr(snapshot, "MAX_BYTES", 120_000)

    def size(built: dict) -> int:
        view = snapshot.public_view({**built, "taken": datetime.now(UTC).isoformat()})
        return len(json.dumps(view, ensure_ascii=False).encode())

    messages: list[dict] = []
    for index in range(10):
        messages.append({"id": f"q{index}", "role": "user", "content": f"Question {index}"})
        messages.append(
            {
                "id": f"a{index}",
                "role": "assistant",
                "content": "Short.",
                "metadata": {"usage": _heavy_usage()},
            }
        )
    chat = snapshot.build_chat(messages, lambda run: [])
    assert size(chat) <= 120_000 and chat["omitted"] > 0
    assert chat["messages"][-1]["isnad"]["ledger"]  # the newest answer keeps its checks
    # One answer larger than the bound on its own is cut, and says so.
    huge = [
        {"id": "q", "role": "user", "content": "Write it all out"},
        {
            "id": "a",
            "role": "assistant",
            "content": "word " * 60_000,
            "metadata": {"usage": _heavy_usage()},
        },
    ]
    alone = snapshot.build_chat(huge, lambda run: [])
    assert size(alone) <= 120_000 and alone["messages"][-1]["cut"] is True
    assert "isnad" not in alone["messages"][-1]  # its checks go before its words
    answer = snapshot.build_message(huge, "a", lambda run: [])
    assert answer is not None and size(answer) <= 120_000
    question, cut = answer["messages"]
    assert question["text"] == "Write it all out" and "cut" not in question
    assert cut["cut"] is True and cut["text"].startswith("word word")


def test_the_preview_says_how_many_values_were_hidden(api):
    from api import artifacts

    token = _token()
    _, path = _capability("preview")
    seed(api, "chat-1", QUESTION, f"Your key is {token} and your page is {path}")
    preview = api.client.post("/api/shares/preview", json={"chat_id": "chat-1"}, headers=api.mine)
    assert preview.status_code == 200 and preview.json()["hidden"] == 2
    assert "hidden" not in opened(api, share(api, "chat-1")["code"]).json()  # for the owner only
    seed(api, "chat-2", QUESTION, "Nothing secret here.")
    clean = api.client.post("/api/shares/preview", json={"chat_id": "chat-2"}, headers=api.mine)
    assert clean.json()["hidden"] == 0
    made_file = artifacts.create_artifact(
        user_id=api.amina.id,
        session_id="chat-2",
        title="config",
        kind="code",
        content=f"KEY = '{token}'\n",
    )
    file_preview = api.client.post(
        "/api/shares/preview",
        json={"chat_id": "chat-2", "file_id": made_file["id"]},
        headers=api.mine,
    )
    assert file_preview.json()["hidden"] == 1


def test_a_snapshot_s_own_pictures_load_past_the_public_bucket(api):
    from perception import basar

    pictures = []
    for _ in range(70):
        data = b"\x89PNG " + secrets.token_bytes(12)
        image = basar.Image(hashlib.sha256(data).hexdigest(), "image/png", 1, 1, data)
        basar.store(api.amina.id, image)
        pictures.append(image)
    asyncio.run(api.chat.authorize_session("chat-1", api.amina.id, create=True))
    for start in range(0, 70, 7):
        group = pictures[start : start + 7]
        asyncio.run(
            api.chat.save_message(
                "chat-1", "user", "And these?", metadata={"images": [p.meta() for p in group]}
            )
        )
        asyncio.run(api.chat.save_message("chat-1", "assistant", "Lamps."))
    made = share(api, "chat-1")
    base = f"/api/public/share/{made['code']}/images"
    assert [api.client.get(f"{base}/{p.sha}").status_code for p in pictures] == [200] * 70
    # The link's own budget is bounded: a reader who keeps asking is told to wait.
    again = [api.client.get(f"{base}/{pictures[0].sha}") for _ in range(200)]
    limited = next(response for response in again if response.status_code == 429)
    assert int(limited.headers["retry-after"]) >= 1
    assert limited.headers["referrer-policy"] == "no-referrer"
    # A wrong code still counts against the address's public budget.
    wrong = [
        api.client.get(f"/api/public/share/{'B' * 22}/images/{pictures[0].sha}").status_code
        for _ in range(70)
    ]
    assert wrong[0] == 404 and 429 in wrong


def test_a_stateless_chat_can_be_shared_by_its_owner(api):
    # Sharing is the person's own act, not something MIZAN learns or keeps for itself.
    seed(api, "chat-1", QUESTION, "An answer.", {"stateless": True})
    made = share(api, "chat-1")
    assert opened(api, made["code"]).json()["messages"][1]["text"] == "An answer."
