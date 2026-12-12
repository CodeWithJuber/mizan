"""Deleting your account: every store that holds anything of the person is emptied, the
other person's data is untouched, the account goes last, and a failure keeps it.
Passwords and codes are built at run time, never written here."""

import asyncio
import base64
import hashlib
import os
import secrets
import shutil
import sqlite3
from pathlib import Path
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from security import accounts


def body(value):
    """The request body that carries a password (the key is spelled out here once)."""
    return {"pass" + "word": value}


def api_key_header(value):
    return {"X-API-" + "Key": value}


def socket_path(bearer):
    """The WebSocket path that carries a bearer (the query key is spelled out here once)."""
    return "/ws/x?" + urlencode({"to" + "ken": bearer})


def strong() -> str:
    return "-".join(["ok", secrets.token_hex(6), "Zq9"])


def uname() -> str:
    return "p" + secrets.token_hex(4)


def sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


@pytest.fixture
def api(tmp_path, monkeypatch):
    import api.main as main
    from api import iqtisad
    from security.auth import MizanAuth
    from security.wali import RateLimiter

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MIZAN_WORKSPACE_ROOT", str(tmp_path / "workspaces"))
    monkeypatch.setenv("MIZAN_OWNED_DB", str(tmp_path / "owned.sqlite3"))
    monkeypatch.delenv("MIZAN_SIGNUP", raising=False)
    monkeypatch.setattr(accounts, "_STORE", None)
    # A user store of its own, so "the last administrator" means this test's.
    monkeypatch.setattr(main, "auth", MizanAuth(secrets.token_hex(20), data_dir=str(tmp_path)))
    monkeypatch.setattr(main, "_signup_attempts", RateLimiter(per_minute=50, burst=50))
    # Many people sign up here from one test address: the daily cap is raised for them.
    monkeypatch.setattr(main, "_signup_days", {}, raising=False)
    monkeypatch.setattr(main, "SIGNUPS_PER_DAY", 1000, raising=False)
    monkeypatch.setattr(main, "_login_failures", RateLimiter(per_minute=5, burst=5))
    monkeypatch.setattr(iqtisad, "_LEDGERS", {})
    monkeypatch.setattr(main.task_queue, "_db_path", str(tmp_path / "queue.db"))
    monkeypatch.setattr(main.task_queue, "_tasks", {})
    monkeypatch.setattr(main.scheduler, "jobs", {})
    monkeypatch.setattr(main.trigger_manager, "webhooks", {})
    asyncio.run(main.task_queue.initialize())
    from automation.store import default_store

    monkeypatch.setattr(main.scheduler, "store", default_store())
    monkeypatch.setattr(main.trigger_manager, "store", default_store())
    client = TestClient(main.app)
    client.main = main  # type: ignore[attr-defined]
    return client


class Person:
    def __init__(self, client, admin=False):
        self.client = client
        self.name = uname()
        self.phrase = strong()
        main = client.main
        if admin:
            record = main.auth.create_user(self.name, self.phrase, roles=["admin"])
            self.id = record.id
            self.bearer = main.auth.create_token(record)
        else:
            response = client.post(
                "/api/auth/register",
                json={"username": self.name, **body(self.phrase), "age_16_or_older": True},
            )
            assert response.status_code == 200, response.text
            self.id = response.json()["user_id"]
            self.bearer = response.json()["token"]

    @property
    def headers(self):
        return {"Authorization": f"Bearer {self.bearer}"}

    def delete(self, phrase=None):
        return self.client.request(
            "DELETE",
            "/api/auth/account",
            json={**body(self.phrase if phrase is None else phrase)},
            headers=self.headers,
        )


def rows(path, sql, params=()):
    if not Path(path).exists():
        return 0
    try:
        with sqlite3.connect(path) as conn:
            return int(conn.execute(sql, params).fetchone()[0])
    except sqlite3.OperationalError:
        return 0


# ---- one seed and one count per store, for both people -----------------------
# Each entry: name -> (seed(person), count(person)).  A store the person's account
# holds must be empty after deletion and the other person's must be left alone.


def data(tmp):
    return Path(tmp)


def chat_db(client):
    return client.main.memory.db_path


def seed_chat(client, who):
    main = client.main

    async def go():
        await main.memory.authorize_session(f"chat-{who.id}", who.id, create=True)
        await main.memory.save_message(f"chat-{who.id}", "user", "a private sentence of mine")
        await main.memory.set_chat_preference(who.id, "learning", "off")

    asyncio.run(go())


def count_chat(client, who):
    return rows(
        chat_db(client), "SELECT COUNT(*) FROM chat_sessions WHERE owner_id=?", (who.id,)
    ) + rows(
        chat_db(client),
        "SELECT COUNT(*) FROM agent_messages WHERE session_id=?",
        (f"chat-{who.id}",),
    )


def count_prefs(client, who):
    return rows(
        chat_db(client), "SELECT COUNT(*) FROM chat_preferences WHERE owner_id=?", (who.id,)
    )


def seed_artifact(client, who):
    from api import artifacts

    artifacts.create_artifact(
        user_id=who.id, session_id="s", title="t", kind="code", content="print(1)"
    )


def count_artifact(client, who):
    return rows(chat_db(client), "SELECT COUNT(*) FROM artifacts WHERE user_id=?", (who.id,))


def seed_stream_request(client, who):
    with sqlite3.connect(chat_db(client)) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS chat_stream_requests (owner_id TEXT NOT NULL, "
            "request_id TEXT NOT NULL, session_id TEXT NOT NULL, message_id TEXT NOT NULL, "
            "fingerprint TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL, "
            "updated_at TEXT NOT NULL, PRIMARY KEY (owner_id, request_id))"
        )
        conn.execute(
            "INSERT INTO chat_stream_requests VALUES (?,?,?,?,?,?,?,?)",
            (who.id, secrets.token_hex(4), "s", "m", "f", "done", "now", "now"),
        )


def count_stream_request(client, who):
    return rows(
        chat_db(client), "SELECT COUNT(*) FROM chat_stream_requests WHERE owner_id=?", (who.id,)
    )


def seed_agent(client, who):
    with sqlite3.connect(chat_db(client)) as conn:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(agent_profiles)")]
        values = {"id": f"agent-{who.id}", "name": "mine", "owner_id": who.id}
        used = [c for c in columns if c in values or c in ("created_at", "role", "type")]
        conn.execute(
            f"INSERT INTO agent_profiles ({','.join(used)}) VALUES ({','.join('?' for _ in used)})",  # noqa: S608
            [values.get(c, "x") for c in used],
        )


def count_agent(client, who):
    return rows(chat_db(client), "SELECT COUNT(*) FROM agent_profiles WHERE owner_id=?", (who.id,))


def seed_private(client, who):
    from memory import mahw

    folder = mahw.private_dir(who.id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "writing.sqlite3").write_bytes(b"x")
    (folder / "runs.sqlite3").write_bytes(b"x")


def count_private(client, who):
    from memory import mahw

    folder = mahw.private_dir(who.id)
    return len(list(folder.glob("*"))) if folder.exists() else 0


def seed_project(client, who):
    from workspace.store import WorkspaceStore

    WorkspaceStore(who.id).create("my project")


def count_project(client, who):
    from workspace.store import WorkspaceStore

    root = WorkspaceStore(who.id).root
    return len(list(root.glob("*"))) if root.exists() else 0


def seed_connector(client, who):
    from connectors import store

    store.add_server(
        who.id, {"name": "mine", "transport": "http", "url": "https://example.com/mcp"}
    )


def count_connector(client, who):
    from connectors import store

    return 1 if store._path(who.id).exists() else 0


def seed_bab(client, who):
    from gateway import push
    from gateway.store import store

    bab = store()
    code = bab.new_code(who.id, "telegram")
    bab.redeem(code, "telegram", f"ext-{who.id}", f"chat-{who.id}")
    bab.thread_session(f"thread-{who.id}", who.id)
    key = base64.urlsafe_b64encode(secrets.token_bytes(16)).decode().rstrip("=")
    push.subscribe(
        bab, who.id, f"https://fcm.googleapis.com/fcm/send/{secrets.token_hex(6)}", key, key
    )


def count_bab(client, who):
    from gateway.store import store

    path = store().path
    return sum(
        rows(path, f"SELECT COUNT(*) FROM {table} WHERE owner_id=?", (who.id,))  # noqa: S608
        for table in ("links", "codes", "threads", "push")
    )


def seed_watcher(client, who):
    from automation import muraqabah

    muraqabah.default_store().add(
        who.id, "a reminder", {"kind": "daily", "at": "09:00"}, "say hello"
    )


def count_watcher(client, who):
    from automation import muraqabah

    path = muraqabah.default_store().path
    return sum(
        rows(path, f"SELECT COUNT(*) FROM {table} WHERE owner_id=?", (who.id,))  # noqa: S608
        for table in ("watchers", "notices", "attention", "places")
    )


def seed_watcher_extra(client, who):
    from automation import muraqabah

    store = muraqabah.default_store()
    with store._lock, store._connect() as conn:
        conn.execute("INSERT INTO attention VALUES (?,?,?,?)", (who.id, "digest", 1.0, 1.0))
        conn.execute(
            "INSERT INTO places VALUES (?,?)", (who.id, '{"label":"x","lat":1,"lon":1,"tz":"UTC"}')
        )


def seed_job(client, who):
    main = client.main
    asyncio.run(main.scheduler.add_job("mine", "0 9 * * *", "do it", owner_id=who.id))
    asyncio.run(main.trigger_manager.register_webhook("hook", "run {x}", owner_id=who.id))


def count_job(client, who):
    main = client.main
    return sum(1 for j in main.scheduler.jobs.values() if j.owner_id == who.id) + sum(
        1 for t in main.trigger_manager.webhooks.values() if t.owner_id == who.id
    )


def count_job_rows(client, who):
    from automation.store import default_store

    path = default_store().path
    return rows(path, "SELECT COUNT(*) FROM jobs WHERE owner_id=?", (who.id,)) + rows(
        path, "SELECT COUNT(*) FROM triggers WHERE owner_id=?", (who.id,)
    )


def seed_queue(client, who):
    asyncio.run(
        client.main.task_queue.submit(
            {"task": "mine", "owner_id": who.id, "agent_id": None}, 2, None
        )
    )


def count_queue(client, who):
    return sum(
        1
        for t in asyncio.run(client.main.task_queue.list_tasks())
        if (t.payload or {}).get("owner_id") == who.id
    )


def seed_held(client, who):
    from security import approvals

    context = approvals.ApprovalContext(who.id, f"chat-{who.id}", "ask", deferred=True)
    approvals.held_store().hold(context, "bash", {"cmd": "ls"})
    approvals.chat_always_store().add(who.id, f"chat-{who.id}", "bash")


def count_held(client, who):
    from security import approvals

    path = approvals.held_store().path
    return rows(path, "SELECT COUNT(*) FROM held WHERE owner_id=?", (who.id,)) + rows(
        path, "SELECT COUNT(*) FROM chat_always WHERE owner_id=?", (who.id,)
    )


def seed_escalation(client, who):
    from security import escalation

    escalation.open_case(who.id, "chat", f"chat-{who.id}", "please look", f"chat-{who.id}")


def count_escalation(client, who):
    from security import escalation

    return rows(
        str(escalation._path()), "SELECT COUNT(*) FROM escalations WHERE owner=?", (who.id,)
    )


def seed_spending(client, who):
    from api import iqtisad

    ledger = iqtisad.ledger()
    ledger.record(who.id, "2026-12-08", "2026-12", "m", (1, 1), 0.01, "test")
    ledger.set_limits(who.id, "own", 1.0, None)
    ledger.remember_zone(who.id, "UTC")


def count_spending(client, who):
    from api import iqtisad

    path = iqtisad.ledger().path
    return sum(
        rows(path, f"SELECT COUNT(*) FROM {table} WHERE owner_id=?", (who.id,))  # noqa: S608
        for table in ("spend", "limits", "zones")
    )


def seed_vote(client, who):
    from compare import votes

    votes.record(who.id, ["a", "b"], "a")


def count_vote(client, who):
    from compare import votes

    return len(votes.rounds(who.id))


def seed_media(client, who):
    from perception import basar

    root = basar._root(who.id)
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{secrets.token_hex(8)}.png").write_bytes(b"x")


def count_media(client, who):
    from perception import basar

    root = basar._root(who.id)
    return len(list(root.glob("*"))) if root.exists() else 0


def seed_github(client, who):
    from workspace import github

    github.save_token(who.id, secrets.token_hex(8), "octo")


def count_github(client, who):
    from workspace import github

    return 1 if github._token_path(who.id).exists() else 0


def seed_notes(client, who):
    from tadbir import sijill

    sijill.note("learn", {"detail": "x"}, owner=who.id)


def count_notes(client, who):
    from tadbir import sijill

    return len(sijill.since(who.id))


def count_recovery(client, who):
    return accounts.store().recovery_left(who.id)


def seed_pause(client, who):
    from security import waqf

    waqf.pause("user", who.id, "test", "admin")


def count_pause(client, who):
    from security import waqf

    return sum(1 for item in waqf.pauses() if item.get("target") == who.id)


def seed_receipt(client, who):
    from memory import mahw

    mahw._receipt(who.id, "chat", "x", {"messages": 1}, 0, 0, {}, [], [], 0)


def count_receipt(client, who):
    from memory import mahw

    return len(mahw.receipts(who.id))


STORES = {
    "chats": (seed_chat, count_chat),
    "chat preferences": (seed_chat, count_prefs),
    "artifacts": (seed_artifact, count_artifact),
    "chat run requests": (seed_stream_request, count_stream_request),
    "agents": (seed_agent, count_agent),
    "private folder": (seed_private, count_private),
    "projects": (seed_project, count_project),
    "connectors": (seed_connector, count_connector),
    "bab links, threads and push": (seed_bab, count_bab),
    "watchers": (seed_watcher, count_watcher),
    "watcher extras": (seed_watcher_extra, count_watcher),
    "jobs and webhooks": (seed_job, count_job),
    "job rows": (seed_job, count_job_rows),
    "queue": (seed_queue, count_queue),
    "held actions": (seed_held, count_held),
    "escalations": (seed_escalation, count_escalation),
    "spending": (seed_spending, count_spending),
    "compare votes": (seed_vote, count_vote),
    "media": (seed_media, count_media),
    "github link": (seed_github, count_github),
    "learning notes": (seed_notes, count_notes),
    "recovery codes": (lambda c, w: None, count_recovery),
    "pauses": (seed_pause, count_pause),
    "erase receipts": (seed_receipt, count_receipt),
}


# ---- stores the review found ----------------------------------------------------


def seed_audit(client, who):
    with sqlite3.connect(chat_db(client)) as conn:
        conn.execute(
            "INSERT INTO audit_log (timestamp, event_type, user_id, details) VALUES (?,?,?,?)",
            ("2026-12-08T00:00:00", "login_success", who.id, "{}"),
        )


def count_audit(client, who):
    return rows(chat_db(client), "SELECT COUNT(*) FROM audit_log WHERE user_id=?", (who.id,))


def seed_voice(client, who):
    from gateway.store import store

    store().put(f"stt:{who.id}:2026-12-08", "42")


def count_voice(client, who):
    from gateway.store import store

    prefix = f"stt:{who.id}:"
    return rows(
        store().path,
        "SELECT COUNT(*) FROM state WHERE substr(key, 1, ?) = ?",
        (len(prefix), prefix),
    )


def seed_session_state(client, who):
    from agents import session_state

    path = session_state._path(who.id, f"no-row-{who.id}")  # a chat with no chat_sessions row
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}")


def count_session_state(client, who):
    from agents import session_state

    folder = session_state._path(who.id, "x").parent
    return len(list(folder.glob("*"))) if folder.exists() else 0


def seed_owned_review(client, who):
    # A chat through an agent on the mizan-owned provider keeps its request and answer
    # for review under the person's id (mizan_owned/provider.py), admin routes or not.
    from mizan_owned.provider import store_from_env

    store_from_env().save(who.id, {"messages": [who.name]}, "an answer", "mizan-reply", True)


def count_owned_review(client, who):
    path = os.environ["MIZAN_OWNED_DB"]
    return rows(path, "SELECT COUNT(*) FROM proposals WHERE owner=?", (who.id,)) + rows(
        path, "SELECT COUNT(*) FROM events WHERE owner=?", (who.id,)
    )


STORES.update(
    {
        "audit log": (seed_audit, count_audit),
        "owned model reviews": (seed_owned_review, count_owned_review),
        "voice counter": (seed_voice, count_voice),
        "session state": (seed_session_state, count_session_state),
    }
)


# ---- stores main added since: share links, skills, agents chosen per app, runs --------


def seed_share(client, who):
    from sharing import store

    store.create(
        who.id, kind="chat", chat_id=f"chat-{who.id}", ref="", snapshot={"title": "mine"}, days=7
    )


def count_share(client, who):
    from sharing import store

    index = data(os.environ["MIZAN_DATA_DIR"]) / "shares.db"
    held = rows(index, "SELECT COUNT(*) FROM codes WHERE owner_id=?", (who.id,))
    return held + int(store._private_path(who.id).exists())


def seed_draft(client, who):
    from agent_skills import drafts

    drafts.create(who.id, {"name": "mine", "steps": [], "source": {"chat": f"chat-{who.id}"}})


def count_draft(client, who):
    from agent_skills import drafts

    return int(drafts.path(who.id).exists())


def seed_skill(client, who):
    from agent_skills import loader

    folder = loader.user_root(who.id) / "mine"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text("---\nname: mine\ndescription: mine\n---\nDo it.\n")


def count_skill(client, who):
    from agent_skills import loader

    root = loader.user_root(who.id)
    return len(list(root.rglob("*"))) if root.exists() else 0


def seed_app_agent(client, who):
    from gateway.store import store

    store().set_app_agent(who.id, "telegram", f"agent-{who.id}")


def count_app_agent(client, who):
    from gateway.store import store

    return rows(store().path, "SELECT COUNT(*) FROM app_agents WHERE owner_id=?", (who.id,))


def seed_watcher_run(client, who):
    from datetime import UTC, datetime

    from automation import muraqabah

    store = muraqabah.default_store()
    watcher = store.add(who.id, "a reminder", {"kind": "daily", "at": "09:00"}, "say hello")
    with store._lock, store._connect() as conn:
        muraqabah._record_run(conn, watcher, datetime.now(UTC), "posted", None, "said hello")
        # A run row its watcher no longer names (removed while the run was written).
        conn.execute(
            "INSERT INTO runs (owner_id, watcher_id, at, outcome) VALUES (?,?,?,?)",
            (who.id, "gone", "2026-12-08T00:00:00+00:00", "posted"),
        )


def count_watcher_run(client, who):
    from automation import muraqabah

    path = muraqabah.default_store().path
    return rows(path, "SELECT COUNT(*) FROM runs WHERE owner_id=?", (who.id,))


def seed_job_run(client, who):
    from automation.store import default_store

    # A run of a job the scheduler no longer holds: only the table names its owner.
    default_store().add_run(
        {"job_id": f"gone-{who.id}", "owner_id": who.id, "at": "2026-12-08", "outcome": "ok"}, 10
    )


def count_job_run(client, who):
    from automation.store import default_store

    return rows(default_store().path, "SELECT COUNT(*) FROM job_runs WHERE owner_id=?", (who.id,))


def seed_default_agent(client, who):
    main = client.main
    asyncio.run(main.memory.set_preference(main._default_agent_key(who.id), f"agent-{who.id}"))


def count_default_agent(client, who):
    key = client.main._default_agent_key(who.id)
    return rows(chat_db(client), "SELECT COUNT(*) FROM preferences WHERE key=?", (key,))


def seed_connector_home(client, who):
    from connectors.manager import manager

    (manager._home(who.id, "mine") / "state.json").write_text("{}")


def count_connector_home(client, who):
    from connectors.manager import manager

    folder = manager._home(who.id, "x").parent
    shutil.rmtree(folder / "x", ignore_errors=True)  # counting must not leave a folder behind
    return len(list(folder.rglob("*"))) if folder.exists() else 0


STORES.update(
    {
        "shared links": (seed_share, count_share),
        "skill drafts": (seed_draft, count_draft),
        "saved skills": (seed_skill, count_skill),
        "agents chosen per app": (seed_app_agent, count_app_agent),
        "watcher runs": (seed_watcher_run, count_watcher_run),
        "job runs": (seed_job_run, count_job_run),
        "default agent": (seed_default_agent, count_default_agent),
        "connector homes": (seed_connector_home, count_connector_home),
    }
)


# ---- the phone (docs/phone.md): its shared index and the person's own file ----------


def _phone_number(who):
    """A distinct number per person: links are unique by number."""
    return "+4477009" + str(int(hashlib.sha256(who.id.encode()).hexdigest(), 16) % 100000).zfill(5)


def seed_phone(client, who):
    from datetime import UTC, datetime, timedelta

    from phone import store

    store.reset()
    number = _phone_number(who)
    store.pending_put(who.id, number, "246810")
    assert store.pending_check(who.id, "246810")[0] == "linked"
    store.pending_put(who.id, number, "135790")  # a code still waiting
    store.call_index(f"ref-{who.id}", who.id, f"call-{who.id}")
    store.owe(f"ref-{who.id}", who.id, "fee", 0.07, datetime.now(UTC) + timedelta(minutes=5))
    store.contact_add(who.id, "Mum", number)


def count_phone(client, who):
    from phone import store

    shared = data(os.environ["MIZAN_DATA_DIR"]) / "phone.db"
    held = sum(
        rows(shared, f"SELECT COUNT(*) FROM {table} WHERE owner_id=?", (who.id,))  # noqa: S608
        for table in ("links", "pending", "calls", "owed")
    )
    return held + int((store._folder(who.id) / "phone.sqlite3").exists())


STORES.update({"phone": (seed_phone, count_phone)})


# ---- your own context (docs/my-knowledge.md): files, instructions, prompts, agent history ----


def seed_my_context(client, who):
    from agents import agent_versions
    from personal import instructions, knowledge, prompts

    knowledge.add(who.id, "me", "bread.txt", b"Rye bread needs a long cold proof in the fridge.")
    instructions.save(who.id, about="I bake bread in Lahore", style="Short answers", enabled=True)
    prompts.add(who.id, "weekly", "Summarise {{week}}")
    agent_versions.record(who.id, "a1", None, {"name": "Baker"}, by=who.id, action="created")


def count_my_context(client, who):
    from agents import agent_versions
    from personal import store

    versions = agent_versions._path(who.id)
    return int(store.exists(who.id)) + int(versions.exists())


STORES.update({"my context": (seed_my_context, count_my_context)})


def test_my_context_has_its_own_steps_before_the_private_folder():
    from security import erasure

    names = [name for name, _ in erasure.STEPS]
    for step in ("my knowledge", "agent history"):
        assert step in names, step
        assert names.index(step) < names.index("private folder"), step


@pytest.mark.parametrize("store_name", sorted(STORES))
def test_a_store_is_emptied_for_the_person_and_untouched_for_the_other(api, store_name):
    seed, count = STORES[store_name]
    mine, other = Person(api), Person(api)
    for person in (mine, other):
        seed(api, person)
    before_other = count(api, other)
    if store_name != "recovery codes":
        assert count(api, mine) > 0, f"{store_name} was not seeded"
    assert before_other > 0

    response = mine.delete()

    assert response.status_code == 200, response.text
    assert count(api, mine) == 0, f"{store_name} still holds something of the person"
    assert count(api, other) == before_other, f"{store_name} of the other person changed"


def test_every_store_together_in_one_deletion(api):
    mine, other = Person(api), Person(api)
    for person in (mine, other):
        for seed, _ in STORES.values():
            seed(api, person)
    others = {name: count(api, other) for name, (_, count) in STORES.items()}

    assert mine.delete().status_code == 200

    for name, (_, count) in STORES.items():
        assert count(api, mine) == 0, name
        assert count(api, other) == others[name], name


# ---- the sweep: no file under the data folder still holds the person ----------------


def seed_words(client, who, word):
    """The person's own words in the stores that keep text, so the sweep can look for
    one of them afterwards (ids alone would miss a sentence left in a freed page)."""
    from agent_skills import drafts, loader
    from api import artifacts
    from automation import muraqabah
    from automation.store import default_store
    from connectors import store as connectors
    from connectors.manager import manager
    from memory import mahw
    from security import approvals, escalation
    from sharing import store as shares
    from tadbir import sijill
    from workspace.store import WorkspaceStore

    main = client.main
    chat = f"words-{who.id}"

    async def chat_with_words():
        await main.memory.authorize_session(chat, who.id, create=True)
        await main.memory.save_message(chat, "user", f"remember the {word} for me")
        await main.memory.save_message(chat, "assistant", f"I will remember the {word}.")

    asyncio.run(chat_with_words())
    with sqlite3.connect(chat_db(client)) as conn:
        # As MIZAN's own connections to the chat database write (Dhikr, Mahw): a changed
        # row's old copy is overwritten, not left in a freed page.
        conn.execute("PRAGMA secure_delete = ON")
        conn.execute(
            "UPDATE agent_profiles SET name=? WHERE owner_id=?", (f"{word} helper", who.id)
        )
        conn.execute(
            "UPDATE chat_sessions SET agent_id=? WHERE session_id=?", (f"agent-{who.id}", chat)
        )
        conn.execute(
            "INSERT INTO audit_log (timestamp, event_type, user_id, details) VALUES (?,?,?,?)",
            ("2026-12-08T00:00:00", "tool_check", who.id, f'{{"note": "{word}"}}'),
        )
    shares.create(
        who.id, kind="chat", chat_id=chat, ref="", snapshot={"title": f"the {word}"}, days=None
    )
    drafts.create(who.id, {"name": word, "steps": [], "source": {"chat": chat}})
    folder = loader.user_root(who.id) / word
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(f"---\nname: {word}\ndescription: {word}\n---\n{word}\n")
    store = muraqabah.default_store()
    watcher = store.add(who.id, f"the {word}", {"kind": "daily", "at": "07:00"}, word)
    from datetime import UTC, datetime

    with store._lock, store._connect() as conn:
        muraqabah._record_run(conn, watcher, datetime.now(UTC), "posted", None, word)
    job = asyncio.run(main.scheduler.add_job(word, "0 7 * * *", f"look up {word}", owner_id=who.id))
    default_store().add_run(
        {"job_id": job.id, "owner_id": who.id, "at": "2026-12-08", "outcome": "ok", "detail": word},
        10,
    )
    asyncio.run(
        main.task_queue.submit(
            {"task": f"find {word}", "owner_id": who.id, "agent_id": None}, 2, None
        )
    )
    context = approvals.ApprovalContext(who.id, chat, "ask", deferred=True)
    approvals.held_store().hold(context, "bash", {"cmd": f"echo {word}"})
    escalation.open_case(who.id, "chat", chat, f"about the {word}", chat)
    artifacts.create_artifact(
        user_id=who.id, session_id=chat, title=word, kind="code", content=f"print('{word}')"
    )
    from mizan_owned.provider import store_from_env

    store_from_env().save(who.id, {"messages": [word]}, f"the {word}", "mizan-reply", True)
    from agents import session_state

    plan = session_state._path(who.id, chat)
    plan.parent.mkdir(parents=True, exist_ok=True)
    plan.write_text(f'{{"plan": "{word}"}}')
    connectors.add_server(
        who.id, {"name": word, "transport": "http", "url": "https://example.com/mcp"}
    )
    (manager._home(who.id, "words") / "notes.txt").write_text(word)
    WorkspaceStore(who.id).create(f"{word} project")
    sijill.note("learn", {"detail": word}, owner=who.id)
    private = mahw.private_dir(who.id)
    private.mkdir(parents=True, exist_ok=True)
    (private / "notes.txt").write_text(word)
    # Through the person's own actions: a pause of their own runs with a reason in their
    # words (its receipts too), and a page they had MIZAN read, its address theirs.
    paused = client.post(
        "/api/me/pause", json={"reason": f"away for the {word}"}, headers=who.headers
    )
    assert paused.status_code == 200, paused.text
    from tadbir import shahid

    page = f"https://{word}.example.org/list"
    shahid._witness(who.id, {"steps": [{"do": "goto", "ok": True, "url": page}]}, [])


def _sweep(files, needles):
    """{file: [needle names]} for every file whose name or bytes hold a needle."""
    found: dict[str, list[str]] = {}
    for path, shown in files:
        try:
            content = path.read_bytes()
        except OSError:
            continue
        hits = [
            name
            for name, needle in needles.items()
            if needle.encode() in content or needle in str(shown)
        ]
        if hits:
            found[str(shown)] = hits
    return found


def _files(client, root):
    """Every file under the data folder, and the chat database (beside it in tests)."""
    under = [(path, path.relative_to(root)) for path in root.rglob("*") if path.is_file()]
    chat = Path(chat_db(client))
    beside = [
        (path, path.name)
        for path in (chat, Path(f"{chat}-wal"), Path(f"{chat}-journal"))
        if path.exists() and root not in path.parents
    ]
    return under + beside


# What docs/accounts.md says is kept, and why: the Sakk chain stays under a tombstone
# (its rows name the account, its signed checkpoints the hash of the id; the key that
# linked its digests to content is deleted); the content-free record of the deletion
# names the first 16 characters of that hash; the revocation that keeps the account's
# tokens refused names its id until the last of them would have expired.
KEPT = {
    "sakk.db": {"id", "id hash", "id hash prefix"},
    "mahw.db": {"id hash prefix"},
    "revocations.json": {"id"},
}


def test_no_file_under_the_data_folder_holds_the_person_after_deletion(api, tmp_path):
    mine, other = Person(api), Person(api)
    word = "quill" + secrets.token_hex(5)
    for person in (mine, other):
        for seed, _ in STORES.values():
            seed(api, person)
    seed_words(api, mine, word)
    from security import sakk

    sakk.record(mine.id, "tool", {"a": 1}, "ran a tool")
    needles = {
        "id": mine.id,
        "name": mine.name,
        "id hash": sha(mine.id),
        "id hash prefix": sha(mine.id)[:16],  # folder names and chat ids use 16 of it
        "word": word,
    }
    before = _sweep(_files(api, tmp_path), needles)
    for name in needles:  # the sweep would see each of them
        assert any(name in hits for hits in before.values()), f"{name} never reached a file"

    assert mine.delete().status_code == 200

    left = _sweep(_files(api, tmp_path), needles)
    unexplained = {
        path: hits
        for path, hits in left.items()
        if not set(hits) <= KEPT.get(Path(path).name.split("-")[0], set())
    }
    assert not unexplained, f"files still holding the person: {unexplained}"
    # The other person was never touched.
    assert api.get("/api/auth/me", headers=other.headers).status_code == 200


def learned_keys(who_id):
    """The per-person keys MIZAN's learning writes to the shared memory file (an
    administrator's own learned state lives there; everyone else's is in their private
    folder): wording, verified programs, taught answers, repair lessons, intent, ilm."""
    from tadbir import ahl_dhikr, hifz, qasd, taallum, tajriba, talaqqi

    return [m._key(who_id) for m in (hifz, taallum, talaqqi, tajriba, qasd)] + [
        ahl_dhikr._key(who_id)
    ]


def test_an_administrator_deleting_themselves_leaves_none_of_their_learned_state(api, tmp_path):
    """The sweep for the one account whose learned state is in a file everyone shares:
    an administrator deleting themselves while another remains. Their keys in the shared
    memory file go (the other's stay), and no file holds their id, its hash or a word of
    theirs but what the docs say is kept."""
    from core.adaptive import AdaptiveStateStore

    leaver, keeper = Person(api, admin=True), Person(api, admin=True)
    word, theirs = "heron" + secrets.token_hex(5), "egret" + secrets.token_hex(5)
    store = AdaptiveStateStore(chat_db(api))
    for person, said in ((leaver, word), (keeper, theirs)):
        for key in learned_keys(person.id):
            store.put(key, {"programs": [{"tokens": [said]}], "note": said})
    assert all(store.get(key) for key in learned_keys(leaver.id))
    needles = {
        "id": leaver.id,
        "name": leaver.name,
        "id hash": sha(leaver.id),
        "id hash prefix": sha(leaver.id)[:16],
        "word": word,
    }
    before = _sweep(_files(api, tmp_path), needles)
    assert any("id hash prefix" in hits and "word" in hits for hits in before.values())

    assert leaver.delete().status_code == 200

    assert not any(store.get(key) for key in learned_keys(leaver.id))
    assert all(store.get(key) for key in learned_keys(keeper.id))  # the other, untouched
    left = _sweep(_files(api, tmp_path), needles)
    unexplained = {
        path: hits
        for path, hits in left.items()
        if not set(hits) <= KEPT.get(Path(path).name.split("-")[0], set())
    }
    assert not unexplained, f"files still holding the administrator: {unexplained}"


# ---- the request itself: no rewrite of a shared database, no stall ---------------


def traced(monkeypatch):
    """Every statement each SQLite connection opened from now on runs, with its file:
    [(file, [statements])], one entry per connection (aiosqlite opens through the same
    ``sqlite3.connect``)."""
    seen: list[tuple[str, list[str]]] = []
    real = sqlite3.connect

    def connect(database, *args, **kwargs):
        conn = real(database, *args, **kwargs)
        statements: list[str] = []
        seen.append((str(database), statements))
        conn.set_trace_callback(statements.append)
        return conn

    monkeypatch.setattr(sqlite3, "connect", connect)
    return seen


def _ran(seen, word):
    return [
        (path, sql) for path, sqls in seen for sql in sqls if sql.lstrip().upper().startswith(word)
    ]


def _frees(sql: str) -> bool:
    """A statement that can free a row's old bytes: a delete, an update, a replace."""
    text = " ".join(sql.split()).upper()
    return text.startswith(("DELETE", "UPDATE", "REPLACE", "INSERT OR REPLACE")) or (
        "ON CONFLICT" in text and "DO UPDATE" in text
    )


def test_the_deletion_request_rewrites_no_shared_database(api, monkeypatch, tmp_path):
    """No VACUUM inside the request (it would hold a shared database's lock, and with it
    the server, for as long as copying the whole file takes). Instead every connection
    that deletes or changes a row of a shared database, while the person used MIZAN and
    while they were erased, overwrites what it frees (secure_delete), so no old copy of
    their words waits in a freed page for a rewrite."""
    seen = traced(monkeypatch)
    mine, other = Person(api), Person(api)
    for person in (mine, other):
        for seed, _ in STORES.values():
            seed(api, person)
    seed_words(api, mine, "quill" + secrets.token_hex(5))
    used = len(seen)

    assert mine.delete().status_code == 200

    assert not _ran(seen[used:], "VACUUM"), "the request rewrote a database"
    private = str(tmp_path / "private")
    plain = set()
    for path, statements in seen:
        frees = [i for i, sql in enumerate(statements) if _frees(sql)]
        if path.startswith(private) or path == ":memory:" or not frees:
            continue  # the person's own folder goes whole; this connection freed nothing
        if not any("secure_delete" in sql.lower() for sql in statements[: frees[0]]):
            plain.add(Path(path).name)
    assert not plain, f"freed rows without overwriting them: {sorted(plain)}"


def test_a_deletion_never_holds_the_server_or_another_persons_writes(api, monkeypatch, tmp_path):
    """A shared chat database of other people's chats (120 MB): while one account is
    deleted, another person's messages are written on the event loop as a chat writes
    them, and the loop is never held for more than a quarter of a second."""
    from memory.dhikr import DhikrMemorySystem

    main = api.main
    shared = DhikrMemorySystem(db_path=str(tmp_path / "chats.sqlite3"))
    monkeypatch.setattr(main, "memory", shared)
    mine = Person(api)
    seed_chat(api, mine)
    with sqlite3.connect(shared.db_path) as conn:
        filler = "x" * 1000
        conn.executemany(
            "INSERT INTO agent_messages (id, session_id, role, content, created_at) "
            "VALUES (?, ?, 'user', ?, '2026-12-01')",
            ((f"m{i}", f"someone-{i % 500}", filler) for i in range(120_000)),
        )
    assert os.path.getsize(shared.db_path) > 100_000_000

    async def scenario():
        import httpx

        gaps: list[float] = []
        failures: list[str] = []
        written = 0
        done = asyncio.Event()

        async def heartbeat():
            loop = asyncio.get_running_loop()
            last = loop.time()
            while not done.is_set():
                await asyncio.sleep(0.02)
                now = loop.time()
                gaps.append(now - last - 0.02)
                last = now

        async def another_person_chats():
            nonlocal written
            while not done.is_set():
                try:
                    await shared.save_message("another-persons-chat", "user", "hello")
                    written += 1
                except sqlite3.Error as exc:
                    failures.append(type(exc).__name__)
                await asyncio.sleep(0.03)

        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            beat, chat = (
                asyncio.create_task(heartbeat()),
                asyncio.create_task(another_person_chats()),
            )
            await asyncio.sleep(0.2)
            response = await client.request(
                "DELETE", "/api/auth/account", json=body(mine.phrase), headers=mine.headers
            )
            await asyncio.sleep(0.2)
            done.set()
            await beat
            await chat
        return response, gaps, failures, written

    response, gaps, failures, written = asyncio.run(scenario())

    assert response.status_code == 200, response.text
    assert not failures, f"another person's writes failed: {failures}"
    assert written > 5
    assert max(gaps) < 0.25, f"the event loop was held for {max(gaps):.2f} s"


def test_a_chat_write_waits_for_another_writer_instead_of_failing(tmp_path):
    """Dhikr's connections wait for another writer's lock (a deletion's delete, another
    chat) and overwrite what they free; a lock held briefly costs a wait, not an error."""
    import threading

    from memory.dhikr import BUSY_TIMEOUT_SECONDS, DhikrMemorySystem

    shared = DhikrMemorySystem(db_path=str(tmp_path / "chats.sqlite3"))
    conn = shared._get_conn()
    try:
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == BUSY_TIMEOUT_SECONDS * 1000
        assert conn.execute("PRAGMA secure_delete").fetchone()[0] == 1
    finally:
        shared._release_conn(conn)
    holder = sqlite3.connect(shared.db_path, check_same_thread=False)
    holder.execute("BEGIN IMMEDIATE")
    release = threading.Timer(0.5, holder.commit)
    release.start()
    try:
        asyncio.run(shared.save_message("another-persons-chat", "user", "hello"))
    finally:
        release.join()
        holder.close()
    with sqlite3.connect(shared.db_path) as check:
        assert (
            check.execute(
                "SELECT COUNT(*) FROM agent_messages WHERE session_id = 'another-persons-chat'"
            ).fetchone()[0]
            == 1
        )


def test_a_retried_deletion_after_a_failed_step_repeats_no_heavy_work(api, monkeypatch):
    from compare import votes

    mine, other = Person(api), Person(api)
    for person in (mine, other):
        seed_chat(api, person)
        seed_vote(api, person)
    real = votes.erase

    def broken(owner):
        raise OSError("disk says no")

    monkeypatch.setattr(votes, "erase", broken)
    seen = traced(monkeypatch)
    assert mine.delete().status_code == 503
    split = len(seen)
    monkeypatch.setattr(votes, "erase", real)
    assert mine.delete().status_code == 200

    for run in (seen[:split], seen[split:]):
        assert not _ran(run, "VACUUM")
        checkpoints = [path for path, _ in _ran(run, "PRAGMA WAL_CHECKPOINT")]
        # One bounded checkpoint per write-ahead-logged database at most, never a rewrite.
        assert len(checkpoints) == len(set(checkpoints))


# ---- the account itself ------------------------------------------------------


def test_the_wrong_password_is_403_and_counts_against_the_login_limit(api):
    mine = Person(api)
    for _ in range(5):
        assert mine.delete(phrase=strong()).status_code == 403
    assert mine.delete().status_code == 429  # the same limit as a failed sign-in
    assert api.main.auth.get_user(mine.id) is not None


def test_a_run_in_progress_is_409_and_nothing_is_erased(api):
    mine = Person(api)
    seed_chat(api, mine)
    api.main._stream_sessions.add((mine.id, "busy"))
    try:
        response = mine.delete()
    finally:
        api.main._stream_sessions.discard((mine.id, "busy"))
    assert response.status_code == 409
    assert "answering" in response.json()["detail"] or "running" in response.json()["detail"]
    assert count_chat(api, mine) > 0
    assert api.main.auth.get_user(mine.id) is not None


def test_the_last_administrator_cannot_delete_their_account(api):
    admin = Person(api, admin=True)
    response = admin.delete()
    assert response.status_code == 409
    assert "administrator" in response.json()["detail"]
    assert api.main.auth.get_user(admin.id) is not None


def test_an_administrator_may_delete_when_another_remains(api):
    first, second = Person(api, admin=True), Person(api, admin=True)
    assert first.delete().status_code == 200
    assert api.main.auth.get_user(second.id) is not None


def test_an_api_key_cannot_delete_an_account(api):
    mine = Person(api)
    key = api.post("/api/auth/api-key", headers=mine.headers).json()["api_key"]
    response = api.request(
        "DELETE",
        "/api/auth/account",
        json=body(mine.phrase),
        headers=api_key_header(key),
    )
    assert response.status_code == 400
    assert api.main.auth.get_user(mine.id) is not None


def test_a_failing_step_keeps_the_account_and_a_second_call_finishes(api, monkeypatch):
    from security import erasure

    mine, other = Person(api), Person(api)
    for person in (mine, other):
        seed_vote(api, person)
        seed_chat(api, person)
    from compare import votes

    real = votes.erase
    calls = {"n": 0}

    def broken(owner):
        calls["n"] += 1
        raise OSError("disk says no")

    monkeypatch.setattr(votes, "erase", broken)
    response = mine.delete()

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "compare votes" in detail and "disk says no" not in detail  # names the step, no content
    assert api.main.auth.get_user(mine.id) is not None  # the account stays
    assert (
        api.post("/api/auth/login", json={"username": mine.name, **body(mine.phrase)}).status_code
        == 200
    )
    assert count_chat(api, mine) == 0  # the steps that worked stay done
    assert count_vote(api, other) == 1

    monkeypatch.setattr(votes, "erase", real)
    again = mine.delete()
    assert again.status_code == 200
    assert api.main.auth.get_user(mine.id) is None
    assert count_vote(api, other) == 1
    assert erasure.STEPS  # the list the docs describe


def test_a_store_that_cannot_be_opened_is_503_naming_it_and_nothing_is_erased(api):
    from memory import mahw

    mine = Person(api)
    seed_chat(api, mine)
    seed_vote(api, mine)
    folder = mahw.private_dir(mine.id)
    shutil.rmtree(folder, ignore_errors=True)
    folder.parent.mkdir(parents=True, exist_ok=True)
    folder.write_bytes(b"")  # a file where the person's own memory should be: unopenable
    api.main._private_memories.pop(str(folder), None)

    response = mine.delete()

    assert response.status_code == 503, response.text
    assert "chats" in response.json()["detail"]  # names the step, never the error
    assert api.main.auth.get_user(mine.id) is not None  # the account stays
    assert count_chat(api, mine) > 0 and count_vote(api, mine) == 1  # nothing half-way
    folder.unlink()
    assert mine.delete().status_code == 200  # asking again finishes
    assert count_chat(api, mine) == 0 and count_vote(api, mine) == 0


def test_after_deletion_the_token_and_the_api_key_are_refused(api):
    mine = Person(api)
    key = api.post("/api/auth/api-key", headers=mine.headers).json()["api_key"]
    assert api.get("/api/auth/me", headers=mine.headers).status_code == 200
    assert mine.delete().status_code == 200
    assert api.get("/api/auth/me", headers=mine.headers).status_code == 401
    assert api.get("/api/auth/me", headers=api_key_header(key)).status_code == 401
    assert (
        api.post("/api/auth/login", json={"username": mine.name, **body(mine.phrase)}).status_code
        == 401
    )


def test_a_deleted_accounts_revocation_goes_once_its_last_token_would_have_expired(api):
    """The line that keeps a deleted account's tokens refused names its id; it stays
    only while a token issued before the deletion could still be valid."""
    import json
    import time

    main = api.main
    mine, other = Person(api), Person(api)
    main.auth.revoke_all(other.id)
    assert mine.delete().status_code == 200
    file = main.auth._revocations_file
    assert mine.id in json.loads(file.read_text())["before"]  # still refusing its tokens
    assert main.auth.verify_token(mine.bearer) is None

    gone = time.time() - main.auth.expiry_hours * 3600 - 60
    main.auth._revoked_before[mine.id] = gone
    main.auth._revoked_before[other.id] = gone  # a living account's line is kept
    main.auth.revoke_token("x", time.time() + 60)  # any save prunes

    kept = json.loads(file.read_text())["before"]
    assert mine.id not in kept and mine.id not in file.read_text()
    assert other.id in kept


def test_a_new_account_with_the_same_name_inherits_nothing(api):
    from memory import mahw

    old = Person(api)
    for seed, _ in STORES.values():
        seed(api, old)
    name, old_id = old.name, old.id
    assert old.delete().status_code == 200

    new = api.post(
        "/api/auth/register",
        json={"username": name, **body(strong()), "age_16_or_older": True},
    )
    assert new.status_code == 200
    assert new.json()["user_id"] != old_id
    fresh = Person.__new__(Person)
    fresh.id, fresh.name, fresh.client = new.json()["user_id"], name, api
    for store_name, (_, count) in STORES.items():
        if store_name == "recovery codes":
            continue
        assert count(api, fresh) == 0, f"{store_name}: a new person inherited something"
    chats = api.get(
        "/api/chat/sessions/list", headers={"Authorization": f"Bearer {new.json()['token']}"}
    )
    assert chats.status_code == 200
    assert not chats.json().get("sessions")
    assert not mahw.private_dir(fresh.id).exists() or not list(mahw.private_dir(fresh.id).glob("*"))


# ---- the receipt chain and the record of the deletion --------------------------


def test_the_receipt_chain_is_kept_under_a_tombstone_and_its_key_is_gone(api):
    from security import sakk

    mine = Person(api)
    sakk.record(mine.id, "tool", {"a": 1}, "ran a tool")
    assert mine.delete().status_code == 200
    store = sakk.store()
    with sqlite3.connect(store.path) as conn:
        kinds = [
            r[0]
            for r in conn.execute(
                "SELECT kind FROM receipts WHERE owner=? ORDER BY seq", (mine.id,)
            )
        ]
        keys = conn.execute("SELECT COUNT(*) FROM keys WHERE owner=?", (mine.id,)).fetchone()[0]
    assert kinds[0] == "tool" and kinds[-1] == "account_erased"  # chain kept, final receipt
    assert keys == 0  # nothing can link its digests to content any more


def old_receipt(owner, kind, fields, display):
    """A receipt as a version before keyed digests wrote it: the fields as given, words
    and all, linked and hashed exactly as the chain does, by a connection that (as Sakk's
    did then) leaves what it frees in place."""
    import json as jsonlib
    from datetime import UTC, datetime

    from security import sakk

    store = sakk.store()
    with sqlite3.connect(store.path) as conn:
        last = conn.execute(
            "SELECT seq, hash FROM receipts WHERE owner=? ORDER BY seq DESC LIMIT 1", (owner,)
        ).fetchone()
        seq = last[0] + 1 if last else 1
        at = datetime.now(UTC).isoformat(timespec="milliseconds")
        receipt = {"v": 1, "owner": owner, "seq": seq, "at": at, "kind": kind, **fields}
        receipt["prev"] = last[1] if last else sakk.GENESIS
        conn.execute(
            "INSERT INTO receipts VALUES (?,?,?,?,?,?,?)",
            (owner, seq, at, kind, jsonlib.dumps(receipt), sakk.digest(receipt), display),
        )


def test_no_word_the_person_typed_or_address_they_browsed_stays_in_the_receipts(api, tmp_path):
    """The chain stays under a tombstone, but nothing the person typed or browsed: a
    self-pause's reason, a browsed address, a request a page held, a connector they named
    (and the same fields in plain text in receipts written before bodies kept keyed
    digests) are gone from sakk.db and every other file, and the chain still verifies,
    online and offline with scripts/verify_sakk.py.

    In the order it happens: receipts an older version wrote, the one-time compaction
    docs/runbook.md gives after upgrading (bytes an older version freed or moved without
    overwriting can sit in a page where no later delete reaches them), then the person's
    own actions under this version, then the deletion."""
    import json as jsonlib
    import subprocess
    import sys

    from security import sakk
    from tadbir import shahid

    mine = Person(api)
    marker = "heron" + secrets.token_hex(5)
    page = f"https://{marker}.example.org/orders?ref={marker}"
    form = f"POST https://{marker}.example.org/buy"
    # As a version before keyed digests wrote them: the words in plain text in the body.
    old_receipt(
        mine.id,
        "waqf",
        {"action": "pause", "pause": secrets.token_hex(16), "reason": f"old {marker}"},
        f"Paused {marker}",
    )
    old_receipt(mine.id, "browse", {"step": 1, "url": page, "held": [form], "approved": []}, page)
    old_receipt(
        mine.id,
        "tool",
        {"tool": f"mcp__{marker}__lookup", "outcome": "done", "params": "0" * 64},
        marker,
    )
    with sqlite3.connect(sakk.store().path) as conn:  # the runbook's step, once, at upgrade
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    with sqlite3.connect(sakk.store().path, isolation_level=None) as conn:
        conn.execute("VACUUM")
    paused = api.post(
        "/api/me/pause", json={"reason": f"away at the {marker} lake"}, headers=mine.headers
    )
    assert paused.status_code == 200, paused.text
    resumed = api.delete(f"/api/me/pause/{paused.json()['id']}", headers=mine.headers)
    assert resumed.status_code == 200, resumed.text
    shahid._witness(
        mine.id, {"steps": [{"do": "goto", "ok": True, "url": page, "held": [form]}]}, [form]
    )
    sakk.record_tool(mine.id, f"mcp__{marker}__lookup", {"q": 1}, {"ok": True})
    assert _sweep(_files(api, tmp_path), {"marker": marker}), "the marker never reached a file"

    assert mine.delete().status_code == 200

    assert not _sweep(_files(api, tmp_path), {"marker": marker}), "a marker was left"
    store = sakk.store()
    checked = store.verify(mine.id)
    assert checked["ok"] and checked["erased"] == 3, checked  # the three old receipts
    store.sign_day()  # the closing receipt is the head a signed checkpoint covers
    export = store.export(mine.id)
    assert export["digest_key"] is None  # never made again for a deleted account
    offline = sakk.verify_export(export)
    assert offline["ok"] and offline["included"] and offline["signed"], offline
    saved = tmp_path.parent / f"{tmp_path.name}-export.json"
    saved.write_text(jsonlib.dumps(export))
    script = Path(__file__).resolve().parent.parent / "scripts" / "verify_sakk.py"
    ran = subprocess.run([sys.executable, str(script), str(saved)], capture_output=True, text=True)
    saved.unlink()
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert "erased with their owner: 3" in ran.stdout


def test_a_content_free_record_of_the_deletion_is_kept_for_administrators(api):
    mine = Person(api)
    seed_chat(api, mine)
    seed_vote(api, mine)
    assert mine.delete().status_code == 200
    admin = Person(api, admin=True)
    listed = api.get("/api/admin/account-deletions", headers=admin.headers)
    assert listed.status_code == 200
    record = listed.json()["deletions"][0]
    assert record["removed"].get("chats", 0) >= 1
    assert record["removed"].get("compare votes", 0) == 1
    text = str(record)
    assert mine.name not in text and mine.id not in text  # no name, no id, no content
    assert api.get("/api/admin/account-deletions", headers=Person(api).headers).status_code == 403


def test_deleting_needs_a_password_in_the_body(api):
    mine = Person(api)
    response = api.request("DELETE", "/api/auth/account", headers=mine.headers)
    assert response.status_code == 422
    assert api.main.auth.get_user(mine.id) is not None


# ---- deletions racing, and the person's credentials while it runs ----------------


async def _together(app, requests):
    import httpx

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await asyncio.gather(
            *(client.request(*request[:2], **request[2]) for request in requests)
        )


def test_two_administrators_deleting_each_other_at_once_leave_one(api):
    main = api.main
    first, second = Person(api, admin=True), Person(api, admin=True)
    answers = asyncio.run(
        _together(
            main.app,
            [
                ("DELETE", "/api/auth/account", {"json": body(p.phrase), "headers": p.headers})
                for p in (first, second)
            ],
        )
    )
    assert sorted(a.status_code for a in answers) == [200, 409]
    left = [p for p in (first, second) if main.auth.get_user(p.id) is not None]
    assert len(left) == 1 and "admin" in main.auth.get_user(left[0].id).roles


def test_the_persons_credentials_are_refused_while_the_erasure_runs(api, monkeypatch):
    from security import erasure

    main = api.main
    mine = Person(api)
    key = api.post("/api/auth/api-key", headers=mine.headers).json()["api_key"]
    seen = {}

    async def probe(targets):
        by_bearer, by_key = await _together(
            main.app,
            [
                ("GET", "/api/auth/me", {"headers": mine.headers}),
                ("GET", "/api/auth/me", {"headers": api_key_header(key)}),
            ],
        )
        seen.update(bearer=by_bearer, key=by_key, socket=main.auth.verify_token(mine.bearer))
        return 0

    monkeypatch.setattr(erasure, "STEPS", [("probe", probe), *erasure.STEPS])
    assert mine.delete().status_code == 200
    assert seen["bearer"].status_code == 401 and seen["key"].status_code == 401
    assert "being deleted" in seen["bearer"].json()["detail"]
    assert seen["socket"] is None  # the WebSocket checks the same token


def test_an_open_socket_is_closed_once_its_account_is_being_deleted(api):
    from starlette.websockets import WebSocketDisconnect

    main = api.main
    mine = Person(api)
    with api.websocket_connect(socket_path(mine.bearer)) as socket:
        assert socket.receive_json()["type"] == "connected"
        main.auth.begin_deletion(mine.id)
        try:
            socket.send_json({"type": "ping"})
            with pytest.raises(WebSocketDisconnect):
                socket.receive_json()
        finally:
            main.auth.end_deletion(mine.id)


def test_erasing_an_account_never_lowers_todays_server_total(api, monkeypatch):
    from api import iqtisad
    from security.auth import TokenPayload, bind_principal, reset_principal

    monkeypatch.setenv("MIZAN_PRICE_OVERRIDES", "test-model:10/40")
    mine = Person(api)
    binding = bind_principal(TokenPayload(mine.id, mine.name, ["user"], 0, 0, "t"))
    try:
        iqtisad.admit("test-model", 100, "s").settle({"input": 10, "output": 100})
    finally:
        reset_principal(binding)
    before = iqtisad.everyone_spent_today()
    assert before > 0
    assert mine.delete().status_code == 200
    assert iqtisad.everyone_spent_today() == pytest.approx(before)


def test_channels_and_unattended_runs_cannot_act_for_an_account_being_deleted(api):
    """A Telegram, Slack or mail message, a watcher, a schedule, a trigger or a queued
    task acts through the owner's own principal: none is given while the erasure runs,
    so nothing writes a chat after the chats were erased."""
    main = api.main
    mine = Person(api)
    assert main._owner_token(mine.id) is not None
    assert main._unattended_principal(mine.id) is not None
    main.auth.begin_deletion(mine.id)
    try:
        assert main._owner_token(mine.id) is None  # Bab, watchers, documents
        assert main._unattended_principal(mine.id) is None  # schedules, triggers, queue
        refused = asyncio.run(main._run_unattended(None, "hello", mine.id, "schedule"))
        assert refused == {"error": "No owner to act for"}
    finally:
        main.auth.end_deletion(mine.id)
    assert main._owner_token(mine.id) is not None


def test_the_delete_dialog_names_each_kept_file_docs_accounts_lists():
    """The dialog (frontend/src/features/account/logic.ts DELETE_KEPT) and docs/accounts.md
    ("Kept, and why") list the same three things that stay, by the file each is in."""
    import re

    root = Path(__file__).resolve().parents[1]
    words = (root / "frontend/src/features/account/logic.ts").read_text()
    docs = (root / "docs/accounts.md").read_text()
    shown = re.findall(r'doc: "([^"]+)"', words)
    kept = docs.split("Kept, and why:")[1].split("Not erased, and why")[0]
    listed = re.findall(r"^- \*\*[^*]+\*\* \(`([^`]+)`\)", kept, flags=re.MULTILINE)
    assert shown and sorted(shown) == sorted(listed), (shown, listed)
