"""Mahw: deleting a chat or forgetting a note leaves no trace, and says so."""

import json
import sqlite3
import time

import pytest

from core.adaptive import AdaptiveStateStore
from memory import mahw
from memory.dhikr import DhikrMemorySystem

OWNER = "user-amina"
SECRET = "My daughter Maryam starts school at Al-Huda Academy next Tuesday morning"
KEPT = "Remind me what time Asr is in Hyderabad today please"


@pytest.fixture
def stores(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "chat.db"))
    chat = DhikrMemorySystem(str(tmp_path / "chat.db"))
    folder = mahw.private_dir(OWNER)
    folder.mkdir(parents=True)
    private = DhikrMemorySystem(str(folder / "memory.db"))
    return chat, private, folder


async def seed_chat(chat, private, folder, session_id, text):
    """A chat and every copy MIZAN makes of it while answering."""
    await chat.authorize_session(session_id, OWNER, create=True)
    first = await chat.save_message(session_id, "user", text)
    await chat.save_message(
        session_id, "assistant", f"Noted. {text[:30]} — may Allah make it easy."
    )
    await chat.save_session_summary(
        session_id,
        summary=f"The user said: {text}",
        covered_last_id=first,
        covered_count=2,
        method="test",
    )
    await private.remember(f"Asked in chat: {text}", source=f"chat:{session_id}:{first}")
    await private.save_task("agent", text, f"Answered about: {text}", True, 12.0)
    private.masalik.encode(f"{text} response Answered", importance=0.7)
    await private.store_hikmah("pattern", text[:200], "success")
    await private.knowledge_graph.add_entity(text[:100], "task", {"success": True})
    adaptive = AdaptiveStateStore(private.db_path)
    from tadbir import hifz, qasd

    qasd.learn(adaptive, OWNER, text, "converse", False)
    hifz.keep(adaptive, OWNER, text, "en", "print('ok')", "ok")
    from learner.ruh_learner import RuhLearner

    learner = RuhLearner(str(folder / "learner.sqlite3"))
    await learner.initialize()
    await learner.capture(text, "reply", "test", "m", {"session_id": session_id})
    with sqlite3.connect(folder / "debug_runs.db") as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS debug_runs (id TEXT PRIMARY KEY, created_at REAL, "
            "prompt TEXT, summary TEXT, data TEXT)"
        )
        conn.execute(
            "INSERT INTO debug_runs VALUES (?,?,?,?,?)", (session_id, time.time(), text, "", "{}")
        )
    from agents import session_state

    session_state.update(OWNER, session_id, "todos", [{"content": text, "status": "pending"}])
    return first


async def test_deleting_a_chat_removes_every_copy_and_finds_no_trace(stores):
    chat, private, folder = stores
    await seed_chat(chat, private, folder, "chat-secret", SECRET)
    await seed_chat(chat, private, folder, "chat-kept", KEPT)
    assert "maryam" in private.masalik.concepts

    receipt = await mahw.erase_chat(
        chat_db=chat.db_path,
        artifacts_db=chat.db_path,
        private=private,
        owner=OWNER,
        session_id="chat-secret",
    )

    removed = receipt["removed"]
    for store in (
        "chat messages",
        "chat summary",
        "notes",
        "task records",
        "wisdom",
        "knowledge graph",
        "learned from requests",
        "learner examples",
        "debug runs",
        "chat plan",
        "chat",
    ):
        assert removed.get(store), store
    assert receipt["checked"] > 0 and receipt["traces"] == 0
    assert SECRET not in json.dumps(receipt)  # the receipt keeps no content
    # The pathways are rebuilt from what is kept.
    assert "maryam" not in private.masalik.concepts
    assert any(word in private.masalik.concepts for word in ("asr", "hyderabad"))
    # The other chat is untouched.
    assert len(await chat.get_messages("chat-kept")) == 2
    assert await chat.get_messages("chat-secret") == []
    assert [r["kind"] for r in mahw.receipts(OWNER)] == ["chat"]


async def test_a_task_record_of_the_chat_goes_even_when_its_text_differs(stores):
    chat, private, folder = stores
    await seed_chat(chat, private, folder, "chat-secret", SECRET)
    # The agent records the request as it ran it (rewritten, or a refusal), and
    # long chats keep compaction facts; both carry the chat they came from.
    await private.save_task(
        "agent",
        f"[rewritten] {SECRET}",
        "Today's limit is used up",
        False,
        1.0,
        metadata={"session": "chat-secret"},
    )
    await private.save_task(
        "agent",
        "context_compaction_facts",
        json.dumps([SECRET]),
        True,
        0,
        metadata={"session": "chat-secret"},
    )
    await private.save_task("agent", "other chat", "kept", True, 1.0, metadata={"session": "x"})

    receipt = await mahw.erase_chat(
        chat_db=chat.db_path,
        artifacts_db=chat.db_path,
        private=private,
        owner=OWNER,
        session_id="chat-secret",
    )
    assert receipt["removed"]["task records"] == 3 and receipt["traces"] == 0
    left = [row["task"] for row in await private.get_task_history(limit=10)]
    assert left == ["other chat"]


async def test_a_copy_mahw_does_not_know_about_is_reported(stores):
    chat, private, folder = stores
    await seed_chat(chat, private, folder, "chat-secret", SECRET)
    # A copy outside the chat's provenance: Mahw does not remove it, so the
    # check must find it instead of claiming success.
    await private.remember(f"Pasted elsewhere: {SECRET}", source="manual")

    receipt = await mahw.erase_chat(
        chat_db=chat.db_path,
        artifacts_db=chat.db_path,
        private=private,
        owner=OWNER,
        session_id="chat-secret",
    )
    assert receipt["traces"] > 0 and "notes" in receipt["traces_by_store"]


async def test_the_same_words_in_a_kept_chat_are_not_traces(stores):
    chat, private, folder = stores
    await seed_chat(chat, private, folder, "chat-secret", SECRET)
    await chat.authorize_session("chat-other", OWNER, create=True)
    await chat.save_message("chat-other", "user", SECRET)  # said again elsewhere

    receipt = await mahw.erase_chat(
        chat_db=chat.db_path,
        artifacts_db=chat.db_path,
        private=private,
        owner=OWNER,
        session_id="chat-secret",
    )
    assert receipt["traces"] == 0
    assert len(await chat.get_messages("chat-other")) == 1


async def test_forgetting_a_note_removes_it_from_pathways_too(stores):
    _, private, _ = stores
    note = await private.remember("Allergic to peanuts and sesame, carry the EpiPen always")
    await private.remember("Prefers Urdu for duas")
    assert "epipen" in private.masalik.concepts

    receipt = await mahw.erase_notes(private=private, owner=OWNER, note_ids=[note])
    assert receipt["removed"]["notes"] == 1 and receipt["traces"] == 0
    assert "epipen" not in private.masalik.concepts
    assert "urdu" in private.masalik.concepts


@pytest.fixture
def chat_api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "chat.db"))
    monkeypatch.setenv("MIZAN_OWNED_DB", str(tmp_path / "owned.sqlite3"))
    import api.main as main
    from security.auth import MizanAuth

    chat = DhikrMemorySystem(str(tmp_path / "chat.db"))
    auth = MizanAuth("mahw-test-signing-key-" * 4, data_dir=str(tmp_path / "users"))
    amina = auth.create_user("amina", "test-password", roles=["user"])
    other = auth.create_user("other", "test-password", roles=["user"])
    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setattr(main, "memory", chat)
    monkeypatch.setattr(main, "_tadbir_coordinator", lambda: None)
    monkeypatch.setattr(main, "_private_memories", {})
    monkeypatch.setattr(main, "_stream_sessions", set())

    def headers(user):
        return {"Authorization": "Bearer " + auth.create_token(user)}

    return TestClient(main.app), main, chat, amina, headers(amina), headers(other)


def test_only_the_owner_deletes_a_chat_and_not_while_it_runs(chat_api):
    import asyncio

    client, main, chat, amina, mine, theirs = chat_api
    asyncio.run(chat.authorize_session("s-1", amina.id, create=True))
    asyncio.run(chat.save_message("s-1", "user", SECRET))
    title = "Maryam's first day at Al-Huda"
    named = client.patch("/api/chat/s-1", json={"title": title}, headers=mine)
    assert named.status_code == 200, named.text

    assert client.delete("/api/chat/s-1", headers=theirs).status_code == 404
    main._stream_sessions.add((amina.id, "s-1"))
    assert client.delete("/api/chat/s-1", headers=mine).status_code == 409
    main._stream_sessions.clear()
    response = client.delete("/api/chat/s-1", headers=mine)
    assert response.status_code == 200, response.text
    assert response.json()["traces"] == 0 and response.json()["removed"]["chat messages"] == 1
    assert response.json()["removed"]["chat"] == 1  # the chat's row, with its title
    assert title not in response.text  # the receipt keeps no content
    assert client.get("/api/chat/s-1", headers=mine).status_code == 404
    # The title went with the chat: no row holds it, the list does not show
    # it, and naming the erased chat does not bring it back.
    with sqlite3.connect(chat.db_path) as conn:
        left = conn.execute(
            "SELECT COUNT(*) FROM chat_sessions WHERE session_id = ? OR title = ?", ("s-1", title)
        ).fetchone()[0]
    assert left == 0
    listing = client.get("/api/chat/sessions/list", params={"q": "Maryam"}, headers=mine).json()
    assert listing["sessions"] == []
    assert client.patch("/api/chat/s-1", json={"title": title}, headers=mine).status_code == 404
    listed = client.get("/api/daftar/receipts", headers=mine).json()["receipts"]
    assert listed and listed[0]["kind"] == "chat"


async def test_lessons_notes_and_failure_signatures_of_the_chat_go_too(stores, monkeypatch):
    """The stores the 29 Oct audit found Mahw missed: Tajriba repair lessons,
    the live learning record (Sijill) and the instruction harness's failure
    signatures (Tajdid)."""
    from tadbir import sijill, tajdid, tajriba
    from workspace.context import bind_chat_session, reset_chat_session

    chat, private, folder = stores
    await seed_chat(chat, private, folder, "chat-secret", SECRET)
    await seed_chat(chat, private, folder, "chat-kept", KEPT)
    adaptive = AdaptiveStateStore(private.db_path)
    harness = AdaptiveStateStore(str(folder / "harness.db"))
    monkeypatch.setattr(tajdid, "store", lambda: harness)

    def learn_in(session_id: str, request: str, failing: str, error: str) -> None:
        token = bind_chat_session(session_id)
        try:
            tajriba.learn(adaptive, OWNER, "build_and_run", request, failing, error, "x = 1")
            sijill.note("tajriba", {"signature": request[:40]}, owner=OWNER)
            tajdid.record("write_code", "base", False, f"failed in {session_id}")
        finally:
            reset_chat_session(token)

    learn_in("chat-secret", SECRET, "print(maryam_school)", "NameError: name 'm' is not defined")
    learn_in("chat-kept", KEPT, "print(1/0)", "ZeroDivisionError: division by zero")
    # A lesson kept before lessons named their chat: found by its request's words.
    legacy = tajriba._load(adaptive, OWNER)
    secret = next(lesson for lesson in legacy if lesson["chats"] == ["chat-secret"])
    legacy.append({**secret, "id": "old", "chats": [], "change": "y = 2"})
    adaptive.put(tajriba._key(OWNER), {"lessons": legacy})

    receipt = await mahw.erase_chat(
        chat_db=chat.db_path,
        artifacts_db=chat.db_path,
        private=private,
        owner=OWNER,
        session_id="chat-secret",
    )

    removed = receipt["removed"]
    assert removed["learning notes"] == 1
    assert removed["instruction failure notes"] == 1
    lessons = tajriba._load(adaptive, OWNER)
    assert [lesson["chats"] for lesson in lessons] == [["chat-kept"]]
    notes = sijill.since(OWNER)
    assert [note["chat"] for note in notes] == ["chat-kept"]
    failures = tajdid._state("write_code")["failures"]
    assert [tajdid._failure_text(item) for item in failures] == ["failed in chat-kept"]
    assert SECRET not in json.dumps(receipt)
    sijill.clear(OWNER)


async def test_the_chats_episodes_and_the_repeats_it_gave_go_too(stores, monkeypatch):
    """Episodic memory (docs/episodic-memory.md): the erased chat's episodes and
    every strengthening it gave an earlier episode are deleted, and no piece of
    its words is left in the episode store."""
    from memory import episodic

    monkeypatch.setenv("MIZAN_EPISODIC", "shadow")
    chat, private, folder = stores
    await seed_chat(chat, private, folder, "chat-secret", SECRET)
    await seed_chat(chat, private, folder, "chat-kept", KEPT)
    episodic.hear_now(OWNER, "chat-kept", KEPT)
    assert episodic.hear_now(OWNER, "chat-secret", SECRET)["kept"]
    assert episodic.hear_now(OWNER, "chat-secret", "Asr in Hyderabad today, what time is it?")[
        "came_up_again"
    ]
    assert episodic.counts(OWNER) == {"episodes": 3, "lasting": 1}

    receipt = await mahw.erase_chat(
        chat_db=chat.db_path,
        artifacts_db=chat.db_path,
        private=private,
        owner=OWNER,
        session_id="chat-secret",
    )

    assert receipt["removed"]["episodes"] == 2
    assert receipt["removed"]["episode repeats"] == 1
    assert receipt["traces"] == 0
    assert episodic.counts(OWNER) == {"episodes": 1, "lasting": 0}


async def test_lessons_earned_skills_and_replay_runs_of_the_chat_go_too(stores):
    """Islah, Itqan and Athar (docs/automatic-learning.md): what the erased chat
    taught leaves the person's learning store; the kept chat's stays."""
    from agent_skills import loader
    from tadbir import athar, islah, itqan, khatimah

    chat, private, folder = stores
    await seed_chat(chat, private, folder, "chat-secret", SECRET)
    await seed_chat(chat, private, folder, "chat-kept", KEPT)
    kept = khatimah.store(OWNER)
    steps = [{"tool": "web_search", "params": {"query": "x"}, "outcome": "done",
              "receipt": "b" * 64, "path": ""}]  # fmt: skip
    for at, chat_id in ((1.0, "chat-secret"), (2.0, "chat-kept")):
        secret = "secret" in chat_id
        islah.observe(kept, chat=chat_id, request=SECRET if secret else KEPT,
                      tools=["web_search" if secret else "salah_times"], files=[],
                      signals=["check_fixed"], shown=[], workspace=f"p-{chat_id}",
                      now=1_800_000_000 + at)  # fmt: skip
        islah.signal(kept, "restored", workspace=f"p-{chat_id}", now=1_800_000_000 + at)
        athar.learn(kept, f"look up {chat_id}", steps, chat=chat_id)
    for n in range(3):
        earned = itqan.observe(kept, OWNER, intent="web_search", request=SECRET, steps=steps,
                               verified=True, chat="chat-secret", now=1_800_000_000 + n)  # fmt: skip
    name = earned["proposed"]
    assert name and islah.summary(kept)["lessons"] == 2

    receipt = await mahw.erase_chat(
        chat_db=chat.db_path,
        artifacts_db=chat.db_path,
        private=private,
        owner=OWNER,
        session_id="chat-secret",
    )

    removed = receipt["removed"]
    assert removed["lessons from corrections"] == 1
    assert removed["earned skills and their runs"] == 4
    assert removed["replay runs"] == 1
    assert [lesson["chats"] for lesson in islah._load(kept)["lessons"]] == [["chat-kept"]]
    assert name not in {skill.name for skill in loader.user_skills(OWNER)}
    assert [e["chat"] for f in athar._load(kept) for e in f["examples"]] == ["chat-kept"]
    assert "Maryam" not in str(kept.get(islah.KEY)) + str(kept.get(itqan.KEY))


async def test_the_chats_run_records_go_too(stores, monkeypatch):
    """Katib (docs/oversight.md): the step-by-step records of the erased chat's runs
    are deleted with it; another chat's run is kept."""
    from security import katib

    monkeypatch.delenv("MIZAN_RUN_RECORD", raising=False)
    chat, private, folder = stores
    await seed_chat(chat, private, folder, "chat-secret", SECRET)
    for session in ("chat-secret", "chat-kept"):
        with katib.recording(OWNER, session, "general", "deploy the site") as handle:
            katib.finish(handle, "Deployed.", "complete")
    assert katib.flush()

    receipt = await mahw.erase_chat(
        chat_db=chat.db_path,
        artifacts_db=chat.db_path,
        private=private,
        owner=OWNER,
        session_id="chat-secret",
    )

    assert receipt["removed"]["run records"] == 1
    assert [run["session"] for run in katib.runs(OWNER)] == ["chat-kept"]


async def test_the_skill_drafts_from_the_chats_runs_go_too(stores, monkeypatch):
    """Skill Recorder (docs/skill-recorder.md): drafts made from the erased chat's runs
    are deleted; a skill the person saved from one stays theirs and the receipt says so."""
    from agent_skills import drafts, recorder
    from security import katib

    monkeypatch.delenv("MIZAN_RUN_RECORD", raising=False)
    chat, private, folder = stores
    await seed_chat(chat, private, folder, "chat-secret", SECRET)
    made = []
    for session in ("chat-secret", "chat-secret", "chat-kept"):
        with katib.recording(OWNER, session, "general", "search the zakat rate") as handle:
            katib.tool("web_search", {"query": "zakat rate"}, {"results": []}, None)
            katib.finish(handle, "Found.", "complete")
        katib.flush()
        made.append(drafts.create(OWNER, recorder.from_run(OWNER, handle["id"])))
    drafts.save(OWNER, drafts.update(OWNER, made[1]["id"], {"name": "zakat-rate"})["id"])

    receipt = await mahw.erase_chat(
        chat_db=chat.db_path,
        artifacts_db=chat.db_path,
        private=private,
        owner=OWNER,
        session_id="chat-secret",
    )

    assert receipt["removed"]["skill drafts"] == 1
    assert [item["id"] for item in drafts.page(OWNER)[0]] == [made[2]["id"]]
    assert any("skill(s) you saved" in line for line in receipt["kept"])
    assert "chat" not in drafts.recipe(OWNER, "zakat-rate")["source"]


async def test_the_cases_handed_to_an_administrator_about_the_chat_go_too(stores):
    """Escalation (docs/oversight.md): the person's cases about the erased chat, its runs
    or its held actions are deleted; a case about another chat is kept."""
    from security import escalation

    chat, private, folder = stores
    await seed_chat(chat, private, folder, "chat-secret", SECRET)
    escalation.open_case(OWNER, "chat", "chat-secret", SECRET[:40], session="chat-secret")
    escalation.open_case(OWNER, "run", "a" * 32, "why?", session="chat-secret")
    escalation.open_case(OWNER, "chat", "chat-kept", "?", session="chat-kept")

    receipt = await mahw.erase_chat(
        chat_db=chat.db_path,
        artifacts_db=chat.db_path,
        private=private,
        owner=OWNER,
        session_id="chat-secret",
    )

    assert receipt["removed"]["escalations"] == 2
    assert [case["ref"] for case in escalation.mine(OWNER)] == ["chat-kept"]


async def test_regression_tasks_made_from_the_chat_go_too(stores, monkeypatch, tmp_path):
    """Ibrah (docs/imtihan.md): a regression task an administrator made from an answer
    in the erased chat keeps its request, so it is erased with the chat; a task from
    another chat is kept."""
    from imtihan import ibrah, runner

    monkeypatch.setattr(runner, "TASKS_DIR", tmp_path / "tasks")  # no local file
    chat, private, folder = stores
    await seed_chat(chat, private, folder, "chat-secret", SECRET)
    await seed_chat(chat, private, folder, "chat-kept", KEPT)
    for text, session in ((SECRET, "chat-secret"), (KEPT, "chat-kept")):
        ibrah.add(ibrah.build(text, "It should answer kindly.", "complaint",
                              say_none=["I cannot"], origin={"chat": session, "message": "m"}))  # fmt: skip

    receipt = await mahw.erase_chat(
        chat_db=chat.db_path,
        artifacts_db=chat.db_path,
        private=private,
        owner=OWNER,
        session_id="chat-secret",
    )

    assert receipt["removed"]["regression tasks"] == 1
    assert receipt["traces"] == 0
    assert [task["prompt"] for task in ibrah.tasks()] == [KEPT]
    assert SECRET not in ibrah.path().read_text("utf-8")


async def test_a_regression_task_holding_the_chats_words_is_reported(stores, monkeypatch, tmp_path):
    """A copy in a regression task Mahw cannot tie to the chat (written by hand, or from
    another chat) is not removed; the check must find it."""
    from imtihan import ibrah, runner

    monkeypatch.setattr(runner, "TASKS_DIR", tmp_path / "tasks")
    chat, private, folder = stores
    await seed_chat(chat, private, folder, "chat-secret", SECRET)
    ibrah.add(ibrah.build(SECRET, "It should answer kindly.", "complaint", say_none=["I cannot"]))

    receipt = await mahw.erase_chat(
        chat_db=chat.db_path,
        artifacts_db=chat.db_path,
        private=private,
        owner=OWNER,
        session_id="chat-secret",
    )

    assert "regression tasks" not in receipt["removed"]
    assert receipt["traces_by_store"].get("regression tasks", 0) > 0


async def test_a_chats_citations_of_your_files_go_with_it_and_the_files_stay(stores):
    from personal import knowledge

    chat, private, folder = stores
    knowledge.add(OWNER, "me", "handbook.md", b"The Noor Bakery closes on the 25th of December.")
    await chat.authorize_session("chat-cites", OWNER, create=True)
    await chat.save_message("chat-cites", "user", "When does the bakery close in December?")
    snippet = "The Noor Bakery closes on the 25th"
    await chat.save_message(
        "chat-cites",
        "assistant",
        "It closes on the 25th.",
        metadata={
            "usage": {"knowledge": [{"id": "x-0", "file": "handbook.md", "passage": snippet}]}
        },
    )
    receipt = await mahw.erase_chat(
        chat_db=chat.db_path,
        artifacts_db=chat.db_path,
        private=private,
        owner=OWNER,
        session_id="chat-cites",
    )
    assert await chat.get_messages("chat-cites") == []
    with sqlite3.connect(chat.db_path) as conn:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM agent_messages WHERE instr(metadata, ?) > 0", (snippet,)
            ).fetchone()[0]
            == 0
        )
    # The file is the person's own and stays; the receipt says so and where to remove it.
    assert knowledge.listing(OWNER)[1] == 1
    assert any("My knowledge" in line for line in receipt["kept"])
