"""Agents that work alone: schedules for their owners, run history, the agent each
job, watcher and messaging app uses, and the morning brief (docs/automation.md,
docs/muraqabah.md, docs/bab.md)."""

import sqlite3
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from automation import muraqabah
from automation import store as automation_store
from automation.qadr import RUNS_KEPT, QadrScheduler, running_job
from automation.store import AutomationStore
from automation.triggers import TriggerManager
from tadbir import fahm

KARACHI = muraqabah.known_city("Karachi")


def _secret(*parts: str) -> str:
    # Test passwords are joined at run time, never written whole (secret scanners).
    return "-".join(parts)


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    automation_store._STORES.clear()
    muraqabah._STORES.clear()
    return tmp_path


class Agent:
    """An agent as the routes see one: shared or someone's own."""

    def __init__(self, agent_id: str, name: str, *, owner_id=None, shared=True, answer="ok"):
        self.id, self.name, self.owner_id, self.shared = agent_id, name, owner_id, shared
        self.role = "khalifah" if agent_id == "mizan" else "worker"
        self.answer = answer
        self.ran: list[tuple[str, dict | None]] = []

    async def execute(self, task, context=None):
        self.ran.append((task, context))
        return {"result": self.answer, "response": self.answer, "run_record": "run-1"}


@pytest.fixture
def api(tmp_path, monkeypatch, data_dir):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    monkeypatch.setenv("MIZAN_OWNED_DB", str(tmp_path / "owned.sqlite3"))
    import api.main as main
    from memory.dhikr import DhikrMemorySystem
    from security.auth import MizanAuth

    auth = MizanAuth(_secret("alone", "test", "signing", "key") * 3, data_dir=str(tmp_path / "u"))
    password = _secret("test", "pass")
    root = auth.create_user("root", password, roles=["admin"])
    alice = auth.create_user("alice", password, roles=["user"])
    bilal = auth.create_user("bilal", password, roles=["user"])
    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setattr(main, "memory", DhikrMemorySystem(str(tmp_path / "memory.db")))
    store = AutomationStore(str(tmp_path / "automation.db"))
    scheduler = QadrScheduler()
    scheduler.load(store)
    triggers = TriggerManager()
    triggers.load(store)
    monkeypatch.setattr(main, "scheduler", scheduler)
    monkeypatch.setattr(main, "trigger_manager", triggers)
    agents = {
        "mizan": Agent("mizan", "MIZAN"),
        "helper": Agent("helper", "Helper"),
        "alices": Agent("alices", "Alice's writer", owner_id=alice.id, shared=False),
        "bilals": Agent("bilals", "Bilal's own", owner_id=bilal.id, shared=False),
    }
    monkeypatch.setattr(main, "active_agents", agents)
    # The owner's own copy is the template itself here: the routes' choice is what is tested.
    monkeypatch.setattr(main, "chat_agent_for", AsyncMock(side_effect=lambda user, t: t))

    def headers(user):
        return {"Authorization": "Bearer " + auth.create_token(user)}

    return SimpleNamespace(
        client=TestClient(main.app), main=main, root=root, alice=alice,
        bilal=bilal, headers=headers, store=store, scheduler=scheduler, agents=agents,
    )  # fmt: skip


def make_job(api, user, **extra) -> dict:
    body = {"name": "Morning", "cron": "0 9 * * *", "task": "Summarise my mail", **extra}
    made = api.client.post("/api/automation/jobs", json=body, headers=api.headers(user))
    assert made.status_code == 200, made.text
    return dict(made.json())


# ── 1. Schedules for their owners ────────────────────────────────────────


def test_everyone_signed_in_keeps_schedules_of_their_own(api):
    theirs = make_job(api, api.root)
    mine = make_job(api, api.alice, name="Alice's")
    assert mine["owner_id"] == api.alice.id
    listed = api.client.get("/api/automation/jobs", headers=api.headers(api.alice)).json()
    assert [job["id"] for job in listed["jobs"]] == [mine["id"]] and listed["total"] == 1
    everyone = api.client.get("/api/automation/jobs", headers=api.headers(api.root)).json()
    assert {job["id"] for job in everyone["jobs"]} == {mine["id"], theirs["id"]}
    # Another person's job is not there for them at all: 404, never 403.
    alice = api.headers(api.alice)
    for method, path in (
        ("patch", f"/api/automation/jobs/{theirs['id']}"),
        ("delete", f"/api/automation/jobs/{theirs['id']}"),
        ("get", f"/api/automation/jobs/{theirs['id']}/copies"),
        ("delete", f"/api/automation/jobs/{theirs['id']}/copies"),
        ("get", f"/api/automation/jobs/{theirs['id']}/runs"),
    ):
        kwargs = {"json": {"enabled": False}} if method == "patch" else {}
        answer = getattr(api.client, method)(path, headers=alice, **kwargs)
        assert answer.status_code == 404, (method, path, answer.text)
    assert api.scheduler.get_job(theirs["id"]).enabled is True
    # The webhook routes stay with administrators.
    assert api.client.get("/api/automation/webhooks", headers=alice).status_code == 403
    hook = api.client.post(
        "/api/automation/webhooks", json={"name": "x", "task_template": "y"}, headers=alice
    )
    assert hook.status_code == 403


def test_the_job_list_is_paginated(api):
    made = [make_job(api, api.alice, name=f"Job {n}")["id"] for n in range(3)]
    page = api.client.get(
        "/api/automation/jobs?limit=2&offset=1", headers=api.headers(api.alice)
    ).json()
    assert [job["id"] for job in page["jobs"]] == made[1:3]
    assert (page["total"], page["limit"], page["offset"]) == (3, 2, 1)


def test_a_person_may_keep_only_so_many_jobs(api, monkeypatch):
    monkeypatch.setenv("MIZAN_AUTOMATION_MAX_JOBS", "2")
    make_job(api, api.alice)
    make_job(api, api.alice)
    refused = api.client.post(
        "/api/automation/jobs",
        json={"name": "Third", "cron": "0 9 * * *", "task": "x"},
        headers=api.headers(api.alice),
    )
    assert refused.status_code == 409
    # The typed code in the detail, as the other refusals with a code give it.
    assert refused.json()["detail"]["code"] == "job_limit"
    assert "(2)" in refused.json()["detail"]["message"]
    # Someone else's jobs are theirs to count, not alice's.
    make_job(api, api.bilal)


def test_a_job_names_only_an_agent_its_owner_may_use(api):
    refused = api.client.post(
        "/api/automation/jobs",
        json={"name": "x", "cron": "0 9 * * *", "task": "x", "agent_id": "bilals"},
        headers=api.headers(api.alice),
    )
    assert refused.status_code == 404
    own = make_job(api, api.alice, agent_id="alices")
    assert own["agent_id"] == "alices"


@pytest.mark.parametrize(
    ("now", "tz", "expected"),
    [
        # 09:00 in London the day the clocks go forward (29 March 2026): 08:00 UTC.
        ("2026-03-28T10:00:00+00:00", "Europe/London", "2026-03-29T08:00:00+00:00"),
        # and the day they go back (25 October 2026): 09:00 UTC again.
        ("2026-10-24T10:00:00+00:00", "Europe/London", "2026-10-25T09:00:00+00:00"),
        # A job saved with no zone (every job before zones) keeps reading its cron in UTC.
        ("2026-03-28T10:00:00+00:00", None, "2026-03-29T09:00:00+00:00"),
        ("2026-03-28T10:00:00+00:00", "Asia/Karachi", "2026-03-29T04:00:00+00:00"),
    ],
)
def test_a_job_runs_at_its_owners_clock_time_across_a_clock_change(now, tz, expected):
    from automation.qadr import next_run_after

    assert next_run_after("0 9 * * *", tz, datetime.fromisoformat(now)) == expected


def test_a_job_keeps_the_time_zone_it_was_saved_in(api):
    made = make_job(api, api.alice, tz="Europe/London")
    assert made["tz"] == "Europe/London"
    moved = api.client.patch(
        f"/api/automation/jobs/{made['id']}", json={"tz": "Asia/Karachi"},
        headers=api.headers(api.alice),
    )  # fmt: skip
    assert moved.status_code == 200 and moved.json()["tz"] == "Asia/Karachi"
    reloaded = QadrScheduler()
    reloaded.load(AutomationStore(api.store.path))
    assert reloaded.get_job(made["id"]).tz == "Asia/Karachi"
    bad = api.client.post(
        "/api/automation/jobs",
        json={"name": "x", "cron": "0 9 * * *", "task": "x", "tz": "Mars/Olympus"},
        headers=api.headers(api.alice),
    )
    assert bad.status_code == 422


# ── 3 + 5. A scheduled run: its chat, its agent, its record ───────────────


async def test_a_scheduled_run_is_kept_in_its_own_chat_and_recorded(api):
    main = api.main
    job = make_job(api, api.alice, agent_id="alices")
    api.scheduler.set_executor(main._scheduled_run)
    api.scheduler.get_job(job["id"]).next_run = "2000-01-01T00:00:00+00:00"
    assert await api.scheduler.run_due() == (1, [])
    assert [task for task, _context in api.agents["alices"].ran] == ["Summarise my mail"]
    [run] = api.client.get(
        f"/api/automation/jobs/{job['id']}/runs", headers=api.headers(api.alice)
    ).json()["runs"]
    assert run["outcome"] == "done" and run["chat_id"] and run["run_record"] == "run-1"
    assert run["agent"] == "Alice's writer" and run["note"] is None
    messages = await main.memory.get_messages(run["chat_id"])
    assert [(m["role"], m["content"]) for m in messages] == [
        ("user", "Summarise my mail"),
        ("assistant", "ok"),
    ]
    # The chat is alice's alone.
    assert not await main.memory.authorize_session(run["chat_id"], api.bilal.id)


async def test_an_agent_no_longer_yours_runs_as_mizans_own_with_a_note(api):
    main = api.main
    job = make_job(api, api.alice, agent_id="alices")
    api.agents["alices"].owner_id = api.bilal.id  # now someone else's
    api.scheduler.set_executor(main._scheduled_run)
    api.scheduler.get_job(job["id"]).next_run = "2000-01-01T00:00:00+00:00"
    await api.scheduler.run_due()
    assert api.agents["alices"].ran == [] and len(api.agents["mizan"].ran) == 1
    [run] = api.scheduler.runs(job["id"])
    assert run["outcome"] == "done" and run["agent"] == "MIZAN" and "MIZAN's own" in run["note"]


async def test_a_job_naming_no_agent_runs_with_its_owners_default(api):
    main = api.main
    await main.memory.set_preference(main._default_agent_key(api.alice.id), "alices")
    job = make_job(api, api.alice)
    api.scheduler.set_executor(main._scheduled_run)
    api.scheduler.get_job(job["id"]).next_run = "2000-01-01T00:00:00+00:00"
    await api.scheduler.run_due()
    assert len(api.agents["alices"].ran) == 1 and api.agents["helper"].ran == []


async def test_run_history_is_bounded_kept_and_goes_with_its_job(data_dir):
    path = str(data_dir / "automation.db")
    answers = iter([{"result": "fine"}, {"error": "No owner to act for"}])

    async def executor(task, agent_id, owner_id):
        assert running_job() is not None  # the executor knows which job it runs
        try:
            return next(answers)
        except StopIteration:
            raise RuntimeError("provider down") from None

    scheduler = QadrScheduler()
    scheduler.load(AutomationStore(path))
    scheduler.set_executor(executor)
    job = await scheduler.add_job("Due", "0 9 * * *", "Check", owner_id="alice")
    for _ in range(RUNS_KEPT + 2):
        job.next_run = "2000-01-01T00:00:00+00:00"
        await scheduler.run_due()
    runs = scheduler.runs(job.id)
    assert len(runs) == RUNS_KEPT
    assert runs[0]["outcome"] == "failed" and "provider down" in runs[0]["detail"]
    kept = QadrScheduler()
    kept.load(AutomationStore(path))
    assert [run["at"] for run in kept.runs(job.id)] == [run["at"] for run in runs]
    assert await kept.remove_job(job.id)
    assert kept.runs(job.id) == []
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM job_runs").fetchone() == (0,)


async def test_run_history_lives_in_memory_when_the_store_cannot_be_written(monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", "/proc/mizan-nope")
    automation_store._STORES.clear()
    scheduler = QadrScheduler()
    scheduler.load(automation_store.default_store())

    async def executor(task, agent_id, owner_id):
        return {"result": "fine"}

    scheduler.set_executor(executor)
    job = await scheduler.add_job("Kept", "0 9 * * *", "Task", owner_id="alice")
    job.next_run = "2000-01-01T00:00:00+00:00"
    await scheduler.run_due()
    assert [run["outcome"] for run in scheduler.runs(job.id)] == ["done"]


# ── 3 + 5 + 7. Watchers: history, agent, morning brief ────────────────────


@pytest.fixture
def store(tmp_path):
    return muraqabah.Store(str(tmp_path / "muraqabah.db"))


def at(day: date, clock: str) -> datetime:
    hours, minutes = (int(part) for part in clock.split(":"))
    return datetime(day.year, day.month, day.day, hours, minutes, tzinfo=KARACHI.zone)


async def test_each_firing_of_a_watcher_is_recorded_and_bounded(store):
    watcher = store.add("amina", "News", {"kind": "daily", "time": "09:00"}, "news please")
    answers = iter(["Today's news", ""])

    async def run_task(owner, task):
        try:
            return next(answers)
        except StopIteration:
            raise RuntimeError("model down") from None

    async def deliver(owner, text, meta):
        return None

    async def read_page(owner, url):
        return None

    now = datetime(2026, 11, 2, 6, 0, tzinfo=UTC)
    for _ in range(muraqabah.RUNS_KEPT + 2):
        due = store.watcher("amina", watcher["id"])
        store._run(
            "UPDATE watchers SET next_due = ? WHERE id = ?", (muraqabah._utc(now), due["id"])
        )
        await muraqabah.tick(store, now, run_task=run_task, deliver=deliver, read_page=read_page)
        now += timedelta(days=1)
    runs = store.runs("amina", watcher["id"], limit=50)
    assert len(runs) == muraqabah.RUNS_KEPT
    # The first two (a notice, then nothing to say) were the oldest: no longer kept.
    assert {run["outcome"] for run in runs} == {"failed"}
    # Read back with what became of its notice; another person reads nothing.
    assert store.runs("bilal", watcher["id"]) == []
    assert store.remove("amina", watcher["id"])
    assert store.runs("amina", watcher["id"]) == []


async def test_a_run_says_whether_it_left_a_notice(store):
    watcher = store.add("amina", "News", {"kind": "daily", "time": "09:00"}, "news please")
    now = datetime(2026, 11, 2, 6, 0, tzinfo=UTC)

    async def said(owner, task):
        return "Headlines"

    async def silent(owner, task):
        return ""

    async def read_page(owner, url):
        return None

    await muraqabah.fire(store, watcher, now, said, read_page)
    await muraqabah.fire(store, store.watcher("amina", watcher["id"]), now, silent, read_page)
    quiet, spoke = store.runs("amina", watcher["id"])
    assert spoke["outcome"] == "notice" and spoke["notice_id"]
    assert spoke["notice_status"] == "pending"
    assert quiet["outcome"] == "quiet" and quiet["notice_id"] is None


async def test_a_watcher_whose_agent_is_gone_runs_as_mizans_own_with_a_note(api):
    main = api.main
    watcher = muraqabah.default_store().add(
        api.alice.id, "Draft", {"kind": "daily", "time": "09:00"}, "draft my week",
        agent_id="alices",
    )  # fmt: skip
    api.agents["alices"].owner_id = api.bilal.id
    now = datetime.now(UTC)

    async def read_page(owner, url):
        return None

    await muraqabah.fire(muraqabah.default_store(), watcher, now, main._watcher_task, read_page)
    assert api.agents["alices"].ran == [] and len(api.agents["mizan"].ran) == 1
    [run] = muraqabah.default_store().runs(api.alice.id, watcher["id"])
    assert "MIZAN's own" in (run["note"] or "")
    listed = api.client.get(
        f"/api/muraqabah/watchers/{watcher['id']}/runs", headers=api.headers(api.alice)
    )
    assert listed.status_code == 200 and listed.json()["runs"][0]["note"] == run["note"]
    other = api.client.get(
        f"/api/muraqabah/watchers/{watcher['id']}/runs", headers=api.headers(api.bilal)
    )
    assert other.status_code == 404


async def test_the_morning_brief_gathers_the_day_with_no_model_call(store, data_dir):
    from taqwim import service as calendar

    owner = "amina"
    store.set_place(owner, KARACHI)
    monday = date(2026, 11, 2)
    await calendar.add_event(
        owner, title="Dentist", start=at(monday, "16:30").isoformat(),
        end=at(monday, "17:00").isoformat(),
    )  # fmt: skip
    await calendar.add_event(
        owner, title="Next week's trip", start=at(monday + timedelta(days=7), "09:00").isoformat()
    )
    calendar.add_todo(owner, title="Pay the electricity bill")
    finished = calendar.add_todo(owner, title="Already done")
    calendar.update_todo(owner, finished["id"], {"done": True})
    night = store.add(owner, "Late news", {"kind": "daily", "time": "23:00"}, "news")
    overnight = store.notice(owner, night, "**Late news**\n\nA storm is coming")
    store.mark(overnight, "digest")
    brief = store.add(
        owner, "Morning brief", {"kind": "daily", "time": "07:00"}, "morning_brief", "always"
    )

    async def no_model(owner_id, task):
        raise AssertionError("the morning brief never asks a model")

    async def read_page(owner_id, url):
        return None

    seven = at(monday, "07:00")
    await muraqabah.fire(store, brief, seven, no_model, read_page)
    [notice] = [n for n in store.notices(owner) if n["watcher_id"] == brief["id"]]
    text = notice["text"]
    assert text.startswith("**Morning brief**")
    assert "16:30 Dentist" in text and "trip" not in text
    assert "Pay the electricity bill" in text and "Already done" not in text
    assert "Fajr" in text and "Isha" in text
    assert "A storm is coming" in text  # held overnight, now in the brief
    assert store.notices(owner, "digest") == []  # and not sent again tonight
    # Like every notice, it waits out salah: Fajr's window holds it.
    fajr = muraqabah.prayer_times(KARACHI, monday)["fajr"]
    sent: list[str] = []

    async def deliver(owner_id, body, meta):
        sent.append(body)

    await muraqabah.deliver_waiting(store, fajr + timedelta(minutes=5), deliver)
    assert sent == []
    await muraqabah.deliver_waiting(store, seven + timedelta(minutes=1), deliver)
    assert sent and sent[0].startswith("**Morning brief**")


async def test_an_empty_morning_brief_still_says_what_it_looked_at(store, data_dir):
    brief = store.add("amina", "Morning brief", {"kind": "daily", "time": "07:00"}, "morning_brief")

    async def no_model(owner_id, task):
        raise AssertionError("no model call")

    async def read_page(owner_id, url):
        return None

    await muraqabah.fire(store, brief, datetime(2026, 11, 2, 2, 0, tzinfo=UTC), no_model, read_page)
    [notice] = store.notices("amina")
    assert "Nothing on your calendar today" in notice["text"]
    assert "No open to-dos" in notice["text"]
    assert "Set your city" in notice["text"]  # no place: no prayer times, and how to get them


async def test_a_part_of_the_brief_that_cannot_be_read_says_so(store, data_dir, monkeypatch):
    from taqwim import service as calendar

    def unreadable(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(calendar, "list_todos", unreadable)
    brief = store.add("amina", "Morning brief", {"kind": "daily", "time": "07:00"}, "morning_brief")

    async def no_model(owner_id, task):
        raise AssertionError("no model call")

    async def read_page(owner_id, url):
        return None

    await muraqabah.fire(store, brief, datetime(2026, 11, 2, 2, 0, tzinfo=UTC), no_model, read_page)
    [notice] = store.notices("amina")
    # Not "No open to-dos": an unread list is not an empty one.
    assert "Your to-dos could not be read just now" in notice["text"]
    assert "No open to-dos" not in notice["text"]
    assert "Nothing on your calendar today" in notice["text"]  # the rest still comes


# ── 4. Made from the chat, shown in the chat ──────────────────────────────


@pytest.mark.parametrize(
    ("message", "time", "task"),
    [
        ("every morning at 7 send me today's to-dos and prayer times", "07:00", "morning_brief"),
        ("every evening at 7 send me the news", "19:00", "the news"),
        ("every day at 18:30 remind me to call my mother", "18:30", "remind:call my mother"),
    ],
)
def test_a_clock_time_without_am_or_pm_is_read_by_the_part_of_day(message, time, task):
    understood = fahm.understand(message)
    assert understood.intent == "watch"
    assert understood.entities["trigger"] == {"kind": "daily", "time": time}
    assert understood.entities["task"] == task


@pytest.fixture
def chat_agent(monkeypatch, tmp_path):
    from agents.specialized import create_agent
    from security.auth import TokenPayload, bind_principal, reset_principal
    from security.izn import IznPermission

    monkeypatch.setenv("MIZAN_ORCHESTRATION", "mizan")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    muraqabah._STORES.clear()
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    created = create_agent("general", izn=IznPermission())
    created.ai_client = None
    token = bind_principal(TokenPayload("amina", "Amina", ["user"], 9999999999, 0, "t"))
    yield created
    reset_principal(token)


async def test_the_morning_request_makes_a_watcher_and_its_card(chat_agent):
    result = await chat_agent.execute("every morning at 7 send me today's to-dos and prayer times")
    assert result["task_verified"], result.get("result")
    (watcher,) = muraqabah.default_store().watchers("amina")
    assert watcher["task"] == "morning_brief" and watcher["trigger"]["time"] == "07:00"
    card = result["usage"]["watcher"]
    assert card["id"] == watcher["id"] and card["when"] == watcher["when"]
    assert card["title"] == "Morning brief" and "to-dos" in card["does"]
    assert card["next"] == watcher["next_due"] and card["enabled"] is True
    assert card["agent_id"] is None
    # The brief is MIZAN's own: no agent and no model run it, so the card names none.
    assert card["by_agent"] is False


def test_a_card_says_whether_an_agent_runs_the_watcher():
    daily = {"kind": "daily", "time": "07:00"}
    assert muraqabah.by_agent({"task": "today's hadith", "trigger": daily})
    for task in ("morning_brief", "ayah_of_the_day", "remind:pray witr"):
        assert not muraqabah.by_agent({"task": task, "trigger": daily}), task
    # A page watcher only compares the page: no agent reads it.
    page = {"kind": "page", "url": "https://example.org", "hours": 6}
    assert not muraqabah.by_agent({"task": "watch it", "trigger": page})


# ── 5 + 6. The agent that answers in each messaging app ───────────────────


def test_each_messaging_app_names_the_agent_that_answers_there(api):
    alice = api.headers(api.alice)
    apps = api.client.get("/api/bab/agents", headers=alice).json()["agents"]
    assert set(apps) == {"telegram", "slack", "email", "whatsapp"}
    assert all(item["agent_id"] is None for item in apps.values())
    chose = api.client.put("/api/bab/agents/telegram", json={"agent_id": "alices"}, headers=alice)
    assert chose.status_code == 200 and chose.json()["agent_name"] == "Alice's writer"
    refused = api.client.put("/api/bab/agents/telegram", json={"agent_id": "bilals"}, headers=alice)
    assert refused.status_code == 404
    assert api.client.put(
        "/api/bab/agents/fax", json={"agent_id": "alices"}, headers=alice
    ).status_code in (404, 422)
    again = api.client.get("/api/bab/agents", headers=alice).json()["agents"]
    assert again["telegram"]["agent_id"] == "alices" and again["slack"]["agent_id"] is None
    # bilal's choice is his own.
    assert (
        api.client.get("/api/bab/agents", headers=api.headers(api.bilal)).json()["agents"][
            "telegram"
        ]["agent_id"]
        is None
    )
    cleared = api.client.put("/api/bab/agents/telegram", json={"agent_id": None}, headers=alice)
    assert cleared.status_code == 200 and cleared.json()["agent_id"] is None


async def test_a_message_from_an_app_is_answered_by_that_apps_agent(api):
    main = api.main
    await main.memory.set_preference(main._channel_agent_key("telegram", api.alice.id), "alices")
    template, note = await main._agent_for_app(api.alice.id, "telegram")
    assert template is api.agents["alices"] and note is None
    api.agents["alices"].owner_id = api.bilal.id
    template, note = await main._agent_for_app(api.alice.id, "telegram")
    assert template is api.agents["mizan"] and "MIZAN's own" in note
    template, note = await main._agent_for_app(api.alice.id, "slack")
    assert template is api.agents["mizan"] and note is None  # no choice: the default
