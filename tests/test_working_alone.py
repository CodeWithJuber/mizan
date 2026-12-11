"""Agents that work alone: schedules for their owners, run history, the agent each
job, watcher and messaging app uses, and the morning brief (docs/automation.md,
docs/muraqabah.md, docs/bab.md)."""

import asyncio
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
    # A failure is said in plain words with its code; the exception's own text is only
    # in the server's log (review F7).
    assert runs[0]["outcome"] == "failed" and "run_failed" in runs[0]["detail"]
    assert "provider down" not in runs[0]["detail"]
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
        # The person's own task, never swapped for the brief (review F3).
        (
            "every morning at 7 send me today's to-dos and prayer times",
            "07:00",
            "today's to-dos and prayer times",
        ),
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
    # The person's own words are the task (review F3): the brief is a kind on the
    # Watchers page, never what a chat request is turned into.
    assert watcher["task"] == "today's to-dos and prayer times"
    assert watcher["trigger"]["time"] == "07:00"
    card = result["usage"]["watcher"]
    assert card["id"] == watcher["id"] and card["when"] == watcher["when"]
    assert card["title"] == watcher["title"] and "to-dos" in card["does"]
    assert card["next"] == watcher["next_due"] and card["enabled"] is True
    assert card["agent_id"] is None
    # The person's default agent runs it each morning, so the card says an agent does.
    assert card["by_agent"] is True


async def test_a_built_in_watcher_made_in_the_chat_names_no_agent(chat_agent):
    result = await chat_agent.execute(
        "Har subah Fajr ke baad ek ayat aur Hijri date bhejo, Karachi"
    )
    assert result["task_verified"], result.get("result")
    (watcher,) = muraqabah.default_store().watchers("amina")
    assert watcher["task"] == "ayah_of_the_day"
    card = result["usage"]["watcher"]
    # The ayah of the day is MIZAN's own: no agent and no model run it.
    assert card["id"] == watcher["id"] and card["by_agent"] is False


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
    chose = api.client.put(
        "/api/bab/agents/telegram", json={"agent_id": "alices"}, headers=api.headers(api.alice)
    )
    assert chose.status_code == 200
    template, note = await main._agent_for_app(api.alice.id, "telegram")
    assert template is api.agents["alices"] and note is None
    api.agents["alices"].owner_id = api.bilal.id
    template, note = await main._agent_for_app(api.alice.id, "telegram")
    assert template is api.agents["mizan"] and "MIZAN's own" in note
    template, note = await main._agent_for_app(api.alice.id, "slack")
    assert template is api.agents["mizan"] and note is None  # no choice: the default


# ── Review fixes (docs/automation.md, docs/muraqabah.md, docs/bab.md) ─────

PAST = "2000-01-01T00:00:00+00:00"


async def _until(check, seconds: float = 3.0) -> None:
    """Wait for ``check()`` in 10 ms steps; fail after ``seconds``."""
    loop = asyncio.get_running_loop()
    end = loop.time() + seconds
    while not check():
        if loop.time() > end:
            raise AssertionError("timed out waiting")
        await asyncio.sleep(0.01)


def _codes(answer) -> tuple[int, str | None]:
    detail = answer.json().get("detail")
    return answer.status_code, detail.get("code") if isinstance(detail, dict) else None


# F1 (a): a minimum interval between runs for everyone but administrators.


def test_a_schedule_may_run_at_most_once_an_hour(api, monkeypatch):
    monkeypatch.delenv("MIZAN_AUTOMATION_MIN_INTERVAL_MINUTES", raising=False)
    alice = api.headers(api.alice)
    body = {"name": "Often", "task": "Check", "cron": "*/5 * * * *"}
    refused = api.client.post("/api/automation/jobs", json=body, headers=alice)
    assert _codes(refused) == (422, "schedule_too_often")
    assert refused.json()["detail"]["message"].startswith("Schedules can run at most once an hour")
    # Two runs an hour apart are fine; one hour apart is the minimum, not less.
    hourly = make_job(api, api.alice, cron="0 * * * *")
    changed = api.client.patch(
        f"/api/automation/jobs/{hourly['id']}", json={"cron": "*/30 * * * *"}, headers=alice
    )
    assert _codes(changed) == (422, "schedule_too_often")
    assert api.scheduler.get_job(hourly["id"]).cron == "0 * * * *"
    # Two times close together on the same day are as often as their gap.
    close = api.client.post(
        "/api/automation/jobs", json={**body, "cron": "0,20 9 * * *"}, headers=alice
    )
    assert _codes(close) == (422, "schedule_too_often")
    # Administrators keep any schedule.
    make_job(api, api.root, cron="*/5 * * * *")
    listed = api.client.get("/api/automation/jobs", headers=alice).json()
    assert listed["min_interval_minutes"] == 60
    assert (
        api.client.get("/api/automation/jobs", headers=api.headers(api.root)).json()[
            "min_interval_minutes"
        ]
        is None
    )


def test_the_minimum_interval_is_a_setting_and_says_itself_in_words(api, monkeypatch):
    monkeypatch.setenv("MIZAN_AUTOMATION_MIN_INTERVAL_MINUTES", "1440")
    alice = api.headers(api.alice)
    refused = api.client.post(
        "/api/automation/jobs",
        json={"name": "Hourly", "task": "Check", "cron": "0 * * * *"},
        headers=alice,
    )
    assert _codes(refused) == (422, "schedule_too_often")
    assert "once a day" in refused.json()["detail"]["message"]
    make_job(api, api.alice, cron="0 9 * * *")  # once a day is allowed
    monkeypatch.setenv("MIZAN_AUTOMATION_MIN_INTERVAL_MINUTES", "120")
    two = api.client.post(
        "/api/automation/jobs",
        json={"name": "Hourly", "task": "Check", "cron": "0 * * * *"},
        headers=alice,
    )
    assert "once every 2 hours" in two.json()["detail"]["message"]


# F1 (b): due jobs run side by side, within limits per job, per person and in all.


def _slow_scheduler(release: asyncio.Event, started: list[str], slow: set[str]) -> QadrScheduler:
    async def executor(task, agent_id, owner_id):
        started.append(task)
        if owner_id in slow:
            await release.wait()
        return {"result": "fine"}

    scheduler = QadrScheduler()
    scheduler.set_executor(executor)
    return scheduler


async def test_one_persons_backlog_does_not_hold_up_anothers_job(data_dir, monkeypatch):
    monkeypatch.delenv("MIZAN_AUTOMATION_RUNS_PER_PERSON", raising=False)
    monkeypatch.delenv("MIZAN_AUTOMATION_RUNS_AT_ONCE", raising=False)
    release, started = asyncio.Event(), []
    scheduler = _slow_scheduler(release, started, {"mallory"})
    for n in range(3):
        job = await scheduler.add_job(f"Slow {n}", "0 9 * * *", f"slow {n}", owner_id="mallory")
        job.next_run = PAST
    first = await scheduler.add_job("First", "0 9 * * *", "alice first", owner_id="alice")
    first.next_run = PAST
    tick = asyncio.create_task(scheduler.run_due())
    # Due in the same minute: alice's job does not wait behind mallory's.
    await _until(lambda: bool(scheduler.runs(first.id)))
    # One person runs at most two jobs at a time; the third waits its turn.
    assert sorted(task for task in started if task.startswith("slow")) in (
        ["slow 0", "slow 1"], ["slow 0", "slow 2"], ["slow 1", "slow 2"]
    )  # fmt: skip
    # A job of alice's that comes due while mallory's still run is not held up either.
    later = await scheduler.add_job("Later", "0 9 * * *", "alice later", owner_id="alice")
    later.next_run = PAST
    assert await asyncio.wait_for(scheduler.run_due(), 3) == (1, [])
    assert [run["outcome"] for run in scheduler.runs(later.id)] == ["done"]
    release.set()
    assert await asyncio.wait_for(tick, 3) == (4, [])
    assert len([task for task in started if task.startswith("slow")]) == 3


async def test_a_job_still_running_when_it_comes_due_again_is_skipped_and_says_so(data_dir):
    path = str(data_dir / "automation.db")
    release, started = asyncio.Event(), []
    scheduler = _slow_scheduler(release, started, {"alice"})
    scheduler.load(AutomationStore(path))
    job = await scheduler.add_job("Long", "0 9 * * *", "long", owner_id="alice")
    job.next_run = PAST
    first = asyncio.create_task(scheduler.run_due())
    await _until(lambda: started == ["long"])
    job.next_run = PAST  # due again while its run goes on
    assert await asyncio.wait_for(scheduler.run_due(), 3) == (0, [])
    assert started == ["long"]  # not started twice
    [skipped] = scheduler.runs(job.id)
    assert skipped["outcome"] == "skipped"
    assert skipped["detail"] == "Not run: its run before had not finished."
    release.set()
    assert await asyncio.wait_for(first, 3) == (1, [])
    runs = scheduler.runs(job.id)
    assert [run["outcome"] for run in runs] == ["skipped", "done"]  # newest first
    kept = QadrScheduler()
    kept.load(AutomationStore(path))
    assert [run["outcome"] for run in kept.runs(job.id)] == ["skipped", "done"]
    assert job.run_count == 1  # a skip is not a run


async def test_no_more_runs_go_at_once_than_the_server_allows(data_dir, monkeypatch):
    monkeypatch.setenv("MIZAN_AUTOMATION_RUNS_AT_ONCE", "2")
    release, started = asyncio.Event(), []
    scheduler = _slow_scheduler(release, started, {"a", "b", "c"})
    for owner in ("a", "b", "c"):
        job = await scheduler.add_job(owner, "0 9 * * *", owner, owner_id=owner)
        job.next_run = PAST
    tick = asyncio.create_task(scheduler.run_due())
    await _until(lambda: len(started) == 2)
    await asyncio.sleep(0.1)
    assert len(started) == 2
    release.set()
    assert await asyncio.wait_for(tick, 3) == (3, [])
    assert sorted(started) == ["a", "b", "c"]


async def test_the_scheduler_loop_starts_due_runs_without_waiting_for_them(data_dir):
    release, started = asyncio.Event(), []
    scheduler = _slow_scheduler(release, started, {"alice"})
    job = await scheduler.add_job("Long", "0 9 * * *", "long", owner_id="alice")
    job.next_run = PAST
    running = scheduler.start_due(datetime.now(UTC))
    assert len(running) == 1  # started, not awaited
    await _until(lambda: started == ["long"])
    release.set()
    await asyncio.wait_for(asyncio.gather(*running), 3)
    assert [run["outcome"] for run in scheduler.runs(job.id)] == ["done"]


# F1 (c): a job's chat keeps its last runs only.


async def test_a_jobs_chat_keeps_only_its_last_runs(api):
    main = api.main
    job = make_job(api, api.alice)
    api.scheduler.set_executor(main._scheduled_run)
    for _ in range(RUNS_KEPT + 3):
        api.scheduler.get_job(job["id"]).next_run = PAST
        assert await api.scheduler.run_due() == (1, [])
    chat = main.job_session(api.alice.id, job["id"])
    messages = await main.memory.get_messages(chat, limit=None)
    assert len(messages) == 2 * RUNS_KEPT
    # Whole runs are kept: the task, then its answer.
    assert [m["role"] for m in messages[:2]] == ["user", "assistant"]


# F2: a local time that happens twice runs once; one that does not happen runs once.


def _walk(cron: str, tz: str, start: str, count: int) -> list[str]:
    from automation.qadr import next_run_after

    moments, now = [], datetime.fromisoformat(start)
    for _ in range(count):
        moment = next_run_after(cron, tz, now)
        assert moment is not None
        moments.append(moment)
        now = datetime.fromisoformat(moment)
    return moments


@pytest.mark.parametrize(
    ("tz", "start", "expected"),
    [
        # London's clocks go back on 25 October 2026: 01:30 comes twice.
        ("Europe/London", "2026-10-23T12:00:00+00:00",
         ["2026-10-24T00:30:00+00:00", "2026-10-25T00:30:00+00:00",
          "2026-10-26T01:30:00+00:00", "2026-10-27T01:30:00+00:00"]),
        # New York's on 1 November 2026.
        ("America/New_York", "2026-10-30T12:00:00+00:00",
         ["2026-10-31T05:30:00+00:00", "2026-11-01T05:30:00+00:00",
          "2026-11-02T06:30:00+00:00", "2026-11-03T06:30:00+00:00"]),
    ],
)  # fmt: skip
def test_a_local_time_that_happens_twice_runs_once(tz, start, expected):
    assert _walk("30 1 * * *", tz, start, 4) == expected


def test_an_hourly_job_runs_once_in_the_hour_that_comes_twice():
    # 01:00 BST (00:00Z), then 01:00 GMT is the same wall time again: skipped.
    assert _walk("0 * * * *", "Europe/London", "2026-10-24T23:30:00+00:00", 3) == [
        "2026-10-25T00:00:00+00:00",
        "2026-10-25T02:00:00+00:00",
        "2026-10-25T03:00:00+00:00",
    ]


@pytest.mark.parametrize(
    ("tz", "start", "days"),
    [
        # London's clocks go forward on 29 March 2026: 01:30 does not happen.
        ("Europe/London", "2026-03-28T12:00:00+00:00", [29, 30, 31]),
        # New York's on 8 March 2026: 02:30 does not happen.
        ("America/New_York", "2026-03-07T12:00:00+00:00", [8, 9, 10]),
    ],
)
def test_a_local_time_that_does_not_happen_still_runs_once(tz, start, days):
    from zoneinfo import ZoneInfo

    cron = "30 1 * * *" if tz == "Europe/London" else "30 2 * * *"
    moments = _walk(cron, tz, start, 3)
    assert [datetime.fromisoformat(m).astimezone(ZoneInfo(tz)).day for m in moments] == days


# F3: a chat request keeps its own task; the brief is a kind on the Watchers page.


@pytest.mark.parametrize(
    ("message", "task"),
    [
        ("every day at 8 am post my agenda to the team slack channel",
         "post my agenda to the team slack channel"),
        ("every morning at 7 send me today's to-dos and prayer times",
         "today's to-dos and prayer times"),
        ("every night at 12 send me my agenda", "my agenda"),
        ("every evening at 7 check the calendar of the mosque website and tell me new events",
         "check the calendar of the mosque website and tell me new events"),
    ],
)  # fmt: skip
def test_a_request_naming_the_agenda_keeps_its_own_task(message, task):
    found = fahm.watch_request(message)
    assert found is not None and found["task"] == task


def test_no_chat_request_becomes_the_morning_brief():
    for message in (
        "every day at 8 post my agenda to the team slack channel",
        "every morning at 7 am send me my calendar",
        "har subah 7 baje mujhe todo list bhejo",
    ):
        assert (fahm.watch_request(message) or {}).get("task") != "morning_brief", message


# F4: midnight is midnight; an hour with no part of the day is not guessed.


@pytest.mark.parametrize(
    ("message", "time"),
    [
        ("every night at 12 remind me to sleep", "00:00"),
        ("har raat 12 baje mujhe news bhejo", "00:00"),
        ("every night at 2 check the backups", "02:00"),
        ("every night at 10 send me the news", "22:00"),
        ("every evening at 7 send me the news", "19:00"),
        ("har shaam 7 baje mujhe news bhejo", "19:00"),
        ("every morning at 7 send me the news", "07:00"),
        ("har roz 7 baje mujhe news bhejo", "07:00"),
        ("every day at 18:30 remind me to call my mother", "18:30"),
        ("every day at 07:30 send me the news", "07:30"),
    ],
)
def test_a_clock_time_is_read_by_the_part_of_the_day_it_names(message, time):
    found = fahm.watch_request(message)
    assert found is not None and found["trigger"] == {"kind": "daily", "time": time}


@pytest.mark.parametrize(
    "message",
    [
        "every day at 7 send me the news",
        "every day at 12 send me the news",
        "every day at 2:30 send me my agenda",
        "the meeting is every day at 7 in room 5",
    ],
)
def test_an_hour_with_no_part_of_the_day_is_not_guessed(message):
    assert fahm.watch_request(message) is None


async def test_a_statement_with_a_time_in_it_makes_no_watcher(chat_agent):
    await chat_agent.execute("the meeting is every day at 7 in room 5")
    assert muraqabah.default_store().watchers("amina") == []


# F5: the agent each app uses is the person's own, in a store of their own.


async def test_one_persons_app_agent_is_seen_and_changed_by_no_one_else(api):
    main = api.main
    alice, bilal = api.headers(api.alice), api.headers(api.bilal)
    chose = api.client.put("/api/bab/agents/telegram", json={"agent_id": "alices"}, headers=alice)
    assert chose.status_code == 200
    for path in ("/api/preferences", "/api/chat/preferences", "/api/bab/agents"):
        seen = api.client.get(path, headers=bilal)
        assert seen.status_code == 200, path
        assert api.alice.id not in seen.text and "alices" not in seen.text, path
    # Writing the old shared key names nothing of alice's.
    api.client.post(
        "/api/preferences", json={f"channel_agent:telegram:{api.alice.id}": "helper"},
        headers=bilal,
    )  # fmt: skip
    template, note = await main._agent_for_app(api.alice.id, "telegram")
    assert template is api.agents["alices"] and note is None
    mine = api.client.get("/api/bab/agents", headers=alice).json()["agents"]["telegram"]
    assert mine["agent_id"] == "alices"


# F6: a job's run never makes watchers.


async def test_a_jobs_run_never_makes_a_watcher(chat_agent):
    request = "every morning at 7 send me today's to-dos and prayer times"
    made = await chat_agent.execute(request)
    assert made["task_verified"], made.get("result")
    assert len(muraqabah.default_store().watchers("amina")) == 1

    async def executor(task, agent_id, owner_id):
        return await chat_agent.execute(task)

    scheduler = QadrScheduler()
    scheduler.set_executor(executor)
    job = await scheduler.add_job("Morning", "0 7 * * *", request, owner_id="amina")
    job.next_run = PAST
    executed, _errors = await scheduler.run_due()
    assert executed == 1
    assert len(muraqabah.default_store().watchers("amina")) == 1


# F7: an erased chat is not pointed at; a failure is said in plain words.


async def test_erasing_a_jobs_chat_clears_its_runs_links_and_says_so(api, tmp_path):
    from memory.dhikr import DhikrMemorySystem

    main = api.main
    api.agents["mizan"].memory = DhikrMemorySystem(str(tmp_path / "own.db"))
    job = make_job(api, api.alice)
    api.scheduler.set_executor(main._scheduled_run)
    api.scheduler.get_job(job["id"]).next_run = PAST
    await api.scheduler.run_due()
    [run] = api.scheduler.runs(job["id"])
    chat = run["chat_id"]
    assert chat
    erased = api.client.delete(f"/api/chat/{chat}", headers=api.headers(api.alice))
    assert erased.status_code == 200, erased.text
    [run] = api.client.get(
        f"/api/automation/jobs/{job['id']}/runs", headers=api.headers(api.alice)
    ).json()["runs"]
    assert run["chat_id"] is None and run["chat_erased"] is True
    kept = QadrScheduler()
    kept.load(AutomationStore(api.store.path))
    [stored] = kept.runs(job["id"])
    assert stored["chat_id"] is None and stored["chat_erased"] is True


async def test_a_failed_run_says_so_in_plain_words_and_logs_the_detail(api, caplog):
    main = api.main

    async def broken(task, context=None):
        raise RuntimeError("socket closed at /srv/internal/provider.py")

    api.agents["alices"].execute = broken
    job = make_job(api, api.alice, agent_id="alices")
    api.scheduler.set_executor(main._scheduled_run)
    api.scheduler.get_job(job["id"]).next_run = PAST
    with caplog.at_level("ERROR"):
        await api.scheduler.run_due()
    [run] = api.scheduler.runs(job["id"])
    assert run["outcome"] == "failed" and "run_failed" in run["detail"]
    assert "/srv/internal" not in run["detail"]
    messages = await main.memory.get_messages(main.job_session(api.alice.id, job["id"]))
    said = messages[-1]["content"]
    assert "could not finish" in said and "run_failed" in said and "/srv/internal" not in said
    assert "/srv/internal" in caplog.text  # the detail is in the server's log


# F8: a zone cleared back to UTC; a schedule that never comes; switched-off owners.


def test_a_jobs_time_zone_can_be_cleared_back_to_utc(api):
    made = make_job(api, api.alice, tz="Europe/London")
    cleared = api.client.patch(
        f"/api/automation/jobs/{made['id']}", json={"tz": None}, headers=api.headers(api.alice)
    )
    assert cleared.status_code == 200 and cleared.json()["tz"] is None
    reloaded = QadrScheduler()
    reloaded.load(AutomationStore(api.store.path))
    assert reloaded.get_job(made["id"]).tz is None
    # Leaving tz out changes nothing.
    renamed = api.client.patch(
        f"/api/automation/jobs/{made['id']}", json={"name": "Renamed"},
        headers=api.headers(api.alice),
    )  # fmt: skip
    assert renamed.json()["tz"] is None


def test_a_schedule_that_never_comes_is_refused(api):
    alice = api.headers(api.alice)
    never = {"name": "Never", "task": "Check", "cron": "0 0 31 2 *"}
    refused = api.client.post("/api/automation/jobs", json=never, headers=alice)
    assert _codes(refused) == (422, "schedule_never_runs")
    assert "never" in refused.json()["detail"]["message"]
    made = make_job(api, api.alice)
    changed = api.client.patch(
        f"/api/automation/jobs/{made['id']}", json={"cron": "0 0 30 2 *"}, headers=alice
    )
    assert _codes(changed) == (422, "schedule_never_runs")


async def test_a_switched_off_accounts_watcher_task_runs_nothing(api):
    main = api.main
    main.auth.get_user(api.alice.id).enabled = False
    assert await main._watcher_task(api.alice.id, "news please") == ""
    assert await main._watcher_page(api.alice.id, "https://example.org") is None
    assert all(agent.ran == [] for agent in api.agents.values())


async def test_watchers_of_a_switched_off_or_deleted_account_do_not_run(api):
    main = api.main
    store = muraqabah.default_store()
    daily = {"kind": "daily", "time": "09:00"}
    mine = store.add(api.alice.id, "News", daily, "news please")
    gone = store.add("no-such-person", "News", daily, "news please")
    now = datetime.now(UTC)
    for watcher in (mine, gone):
        store._run(
            "UPDATE watchers SET next_due = ? WHERE id = ?",
            (muraqabah._utc(now - timedelta(minutes=1)), watcher["id"]),
        )
    main.auth.get_user(api.alice.id).enabled = False
    await main._muraqabah_pass(now)
    assert (
        store.runs(api.alice.id, mine["id"]) == []
        and store.runs("no-such-person", gone["id"]) == []
    )
    assert all(agent.ran == [] for agent in api.agents.values())
    # Still due: switched back on, it runs at the next pass.
    main.auth.get_user(api.alice.id).enabled = True
    await main._muraqabah_pass(now)
    assert [run["outcome"] for run in store.runs(api.alice.id, mine["id"])] in (
        ["notice"], ["quiet"]
    )  # fmt: skip


# ── Re-review of a85ebcc (docs/automation.md, docs/bab.md) ─────────────────

# R1 (a): a person with nothing running takes the next slot that frees.


def _gated_scheduler(started: list[str], gates: dict[str, asyncio.Event], slow: set[str]):
    """Runs of ``slow`` owners wait until their own gate opens (one gate per task)."""

    async def executor(task, agent_id, owner_id):
        started.append(task)
        if owner_id in slow:
            await gates.setdefault(task, asyncio.Event()).wait()
        return {"result": "fine"}

    scheduler = QadrScheduler()
    scheduler.set_executor(executor)
    return scheduler


async def test_a_person_with_nothing_running_takes_the_next_free_slot(data_dir, monkeypatch):
    monkeypatch.delenv("MIZAN_AUTOMATION_RUNS_PER_PERSON", raising=False)
    monkeypatch.delenv("MIZAN_AUTOMATION_RUNS_AT_ONCE", raising=False)
    started, gates, slow = [], {}, {"m1", "m2"}
    scheduler = _gated_scheduler(started, gates, slow)
    # Two accounts with many slow jobs each, and one job of alice's, made last.
    for owner in ("m1", "m2"):
        for n in range(8):
            job = await scheduler.add_job(f"{owner}-{n}", "0 * * * *", f"{owner}-{n}",
                                          owner_id=owner)  # fmt: skip
            job.next_run = PAST
    mine = await scheduler.add_job("Mine", "0 9 * * *", "alice", owner_id="alice")
    mine.next_run = PAST
    running = scheduler.start_due()
    await _until(lambda: len(started) == 4)  # the server's four slots: two each
    assert sorted(started) == ["m1-0", "m1-1", "m2-0", "m2-1"]
    gates["m1-0"].set()  # the first slot frees
    # Alice's run is quick, so the slot it frees may already have gone on to m1's next.
    await _until(lambda: len(started) >= 5)
    assert started[4] == "alice"  # not m1's next job: alice had nothing running
    assert scheduler.runs(mine.id)[0]["outcome"] == "done"
    slow.clear()
    for gate in list(gates.values()):
        gate.set()
    await asyncio.wait_for(asyncio.gather(*running), 5)
    assert len(started) == 17


async def test_among_people_with_as_many_running_the_one_served_longest_ago_goes_first(
    data_dir, monkeypatch
):
    monkeypatch.setenv("MIZAN_AUTOMATION_RUNS_AT_ONCE", "3")
    started, gates, slow = [], {}, {"x", "d", "e"}
    scheduler = _gated_scheduler(started, gates, slow)
    for name in ("x-0", "d-0", "e-0", "e-1", "d-1"):
        job = await scheduler.add_job(name, "0 9 * * *", name, owner_id=name[0])
        job.next_run = PAST
    running = scheduler.start_due()
    await _until(lambda: len(started) == 3)
    assert started == ["x-0", "d-0", "e-0"]
    gates["x-0"].set()
    await _until(lambda: len(started) == 4)
    # d and e have one run going each: d's started before e's, so d goes first, though
    # e's next job came earlier.
    assert started[3] == "d-1"
    gates["d-0"].set()
    await _until(lambda: len(started) == 5)
    assert started[4] == "e-1"
    slow.clear()
    for gate in list(gates.values()):
        gate.set()
    await asyncio.wait_for(asyncio.gather(*running), 5)


# R1 (b): a job the limits held back is not dropped: it runs once, late, and says so.


async def test_a_job_held_back_by_the_limits_runs_once_later_and_is_not_lost(data_dir, monkeypatch):
    monkeypatch.setenv("MIZAN_AUTOMATION_RUNS_AT_ONCE", "1")
    release, started = asyncio.Event(), []
    scheduler = _slow_scheduler(release, started, {"mallory"})
    busy = await scheduler.add_job("Busy", "0 9 * * *", "busy", owner_id="mallory")
    busy.next_run = PAST
    daily = await scheduler.add_job("Daily", "0 9 * * *", "daily", owner_id="alice")
    daily.next_run = PAST
    first = scheduler.start_due()
    await _until(lambda: started == ["busy"])
    # Alice's job comes due twice more while it waits for the one slot.
    for _ in range(2):
        daily.next_run = PAST
        assert scheduler.start_due() == []
    assert scheduler.runs(daily.id) == []  # nothing skipped, nothing dropped
    release.set()
    await asyncio.wait_for(asyncio.gather(*first), 3)
    assert started.count("daily") == 1  # the missed times are one run
    [run] = scheduler.runs(daily.id)
    assert run["outcome"] == "done"
    assert run["note"].startswith("Started ") and " late: " in run["note"]
    assert "the server was already running 1 scheduled job" in run["note"]
    assert "came due 2 more times while it waited" in run["note"]
    assert daily.run_count == 1
    # Run once, it is due on its own clock again, and on time it says nothing more.
    daily.next_run = PAST
    await asyncio.wait_for(asyncio.gather(*scheduler.start_due()), 3)
    newest = scheduler.runs(daily.id)[0]
    assert newest["outcome"] == "done" and newest["note"] is None


async def test_a_late_start_says_whose_runs_it_waited_for(data_dir, monkeypatch):
    monkeypatch.setenv("MIZAN_AUTOMATION_RUNS_PER_PERSON", "1")
    release, started = asyncio.Event(), []
    scheduler = _slow_scheduler(release, started, {"alice"})
    for name in ("one", "two"):
        job = await scheduler.add_job(name, "0 9 * * *", name, owner_id="alice")
        job.next_run = PAST
    running = scheduler.start_due()
    await _until(lambda: started == ["one"])
    release.set()
    await asyncio.wait_for(asyncio.gather(*running), 3)
    second = next(job for job in scheduler.jobs.values() if job.task == "two")
    note = scheduler.runs(second.id)[0]["note"]
    assert "your other scheduled jobs" in note and "1 at a time" in note


# R2: no calendar date escapes the minimum interval.


def test_a_leap_day_schedule_is_held_to_the_minimum_interval(api, monkeypatch):
    from automation.qadr import shortest_gap

    monkeypatch.delenv("MIZAN_AUTOMATION_MIN_INTERVAL_MINUTES", raising=False)
    alice = api.headers(api.alice)
    for cron in ("* * 29 2 *", "*/5 * 29 2 *"):
        refused = api.client.post(
            "/api/automation/jobs", json={"name": "Leap", "task": "Check", "cron": cron},
            headers=alice,
        )  # fmt: skip
        assert _codes(refused) == (422, "schedule_too_often"), cron
    make_job(api, api.alice, cron="0 0 29 2 *")  # once in four years is allowed
    assert shortest_gap("* * 29 2 *") == 1
    assert shortest_gap("0 0 29 2 *") is None
    # 23:59 on 28 February and 00:00 on the 29th: a minute apart, in leap years only.
    assert shortest_gap("0,59 0,23 28,29 2 *") == 1
    # Two times a minute apart across midnight, on days that never follow each other.
    assert shortest_gap("0,59 0,23 * * 1,3,5") == 59


# R3: the minimum interval at run time, held-action cards, unlinking.


async def test_a_job_never_starts_sooner_than_the_minimum_after_its_last_start(api, monkeypatch):
    main = api.main
    monkeypatch.setenv("MIZAN_AUTOMATION_MIN_INTERVAL_MINUTES", "30")
    job = make_job(api, api.alice, cron="*/30 * * * *")  # saved when 30 minutes was allowed
    hers = api.scheduler.get_job(job["id"])
    mine = api.scheduler.get_job(make_job(api, api.root, cron="*/30 * * * *")["id"])
    monkeypatch.setenv("MIZAN_AUTOMATION_MIN_INTERVAL_MINUTES", "60")  # raised later
    main._start_automation()  # the server's own wiring (it loads the saved jobs again)
    hers, mine = api.scheduler.get_job(hers.id), api.scheduler.get_job(mine.id)
    ten = datetime(2026, 12, 11, 10, 0, 5, tzinfo=UTC)
    for job_now in (hers, mine):
        job_now.next_run = "2026-12-11T10:00:00+00:00"
    assert await api.scheduler.run_due(ten) == (2, [])
    for job_now in (hers, mine):
        job_now.next_run = "2026-12-11T10:30:00+00:00"
    # Half an hour later only the administrator's job runs.
    assert await api.scheduler.run_due(ten + timedelta(minutes=30)) == (1, [])
    assert hers.run_count == 1 and mine.run_count == 2
    assert hers.next_run == "2026-12-11T11:00:00+00:00"
    mine.next_run = hers.next_run  # its own next time, not one read off the real clock
    assert await api.scheduler.run_due(ten + timedelta(minutes=60)) == (2, [])
    assert hers.run_count == 2


async def test_the_minimum_is_read_on_the_jobs_own_clock_so_a_clock_change_holds_nothing(
    data_dir,
):
    started: list[str] = []

    async def executor(task, agent_id, owner_id):
        started.append(task)
        return {"result": "fine"}

    scheduler = QadrScheduler()
    scheduler.set_executor(executor)
    scheduler.set_pacing(lambda owner: 1440)  # once a day at most
    daily = await scheduler.add_job("Daily", "0 3 * * *", "daily", owner_id="alice",
                                    tz="Europe/London")  # fmt: skip
    # 03:00 GMT on 27 March 2027, then 03:00 BST on the 28th: 23 hours apart in UTC,
    # a day apart on the job's own clock.
    for due in ("2027-03-27T03:00:00+00:00", "2027-03-28T02:00:00+00:00"):
        daily.next_run = due
        now = datetime.fromisoformat(due) + timedelta(seconds=5)
        assert await scheduler.run_due(now) == (1, [])
    assert started == ["daily", "daily"]


async def test_trimming_a_jobs_chat_keeps_a_card_whose_action_still_waits(api):
    from security.approvals import current_approvals, held_store, hold_action

    main = api.main
    asked = []

    async def holds_once(task, context=None):
        if not asked:
            asked.append(hold_action(current_approvals(), "send_email", {"to": "team"}, "mail"))
        return {"result": "ok", "response": "ok"}

    api.agents["alices"].execute = holds_once
    job = make_job(api, api.alice, agent_id="alices")
    api.scheduler.set_executor(main._scheduled_run)
    for _ in range(RUNS_KEPT + 3):
        api.scheduler.get_job(job["id"]).next_run = PAST
        assert await api.scheduler.run_due() == (1, [])
    chat = main.job_session(api.alice.id, job["id"])
    messages = await main.memory.get_messages(chat, limit=None)
    cards = [m for m in messages if (m.get("metadata") or {}).get("held")]
    assert [card["metadata"]["held"][0]["id"] for card in cards] == asked
    assert held_store().get(api.alice.id, asked[0])["status"] == "pending"
    # The card and its task stay beside the newest runs.
    assert len(messages) == 2 * RUNS_KEPT + 2
    # Decided, it goes at the next trim.
    assert held_store().claim(api.alice.id, asked[0], "deny") is not None
    api.scheduler.get_job(job["id"]).next_run = PAST
    assert await api.scheduler.run_due() == (1, [])
    messages = await main.memory.get_messages(chat, limit=None)
    assert len(messages) == 2 * RUNS_KEPT
    assert not [m for m in messages if (m.get("metadata") or {}).get("held")]


def test_unlinking_an_app_forgets_the_agent_chosen_for_it(api):
    from gateway import store as bab_store

    alice = api.headers(api.alice)
    for app in ("telegram", "email"):
        chose = api.client.put(f"/api/bab/agents/{app}", json={"agent_id": "alices"},
                               headers=alice)  # fmt: skip
        assert chose.status_code == 200
    assert api.client.delete("/api/bab/telegram/link", headers=alice).status_code == 200
    assert bab_store.store().app_agent(api.alice.id, "telegram") is None
    assert bab_store.store().app_agent(api.alice.id, "email") == "alices"  # that app only
    agents = api.client.get("/api/bab/agents", headers=alice).json()["agents"]
    assert agents["telegram"]["agent_id"] is None and agents["email"]["agent_id"] == "alices"


# ── Re-review of 03cf5f2 (docs/automation.md, Runs at once) ────────────────

# (A) A run that waited for a slot runs the job as saved when the slot comes.


def _project_scheduler(release: asyncio.Event, ran: list[tuple], slow: set[str]):
    """Records what each run was given (task, agent, owner, project); runs of ``slow``
    owners wait for ``release``."""

    async def executor(task, agent_id, owner_id, **project):
        ran.append((task, agent_id, owner_id, project))
        if owner_id in slow:
            await release.wait()
        return {"result": "fine"}

    scheduler = QadrScheduler()
    scheduler.set_executor(executor)
    return scheduler


async def _busy(scheduler):
    """Mallory's slow job, made first so it takes the server's one slot."""
    return await scheduler.add_job("Busy", "0 9 * * *", "busy", owner_id="mallory")


async def _waiting_behind_mallory(scheduler, ran):
    """Every job comes due; all but mallory's wait for the slot her run holds."""
    for job in scheduler.jobs.values():
        job.next_run = PAST
    running = scheduler.start_due()
    await _until(lambda: [run[0] for run in ran] == ["busy"])
    await asyncio.sleep(0.05)  # every other run is waiting for the slot now
    return running


async def test_a_job_deleted_while_it_waits_for_a_slot_never_runs(data_dir, monkeypatch):
    monkeypatch.setenv("MIZAN_AUTOMATION_RUNS_AT_ONCE", "1")
    release, ran = asyncio.Event(), []
    scheduler = _project_scheduler(release, ran, {"mallory"})
    await _busy(scheduler)
    gone = await scheduler.add_job("Gone", "0 9 * * *", "gone", owner_id="alice")
    given = await scheduler.add_job("Given", "0 9 * * *", "given", owner_id="alice")
    running = await _waiting_behind_mallory(scheduler, ran)
    assert await scheduler.remove_job(gone.id)
    await scheduler.update_job(given.id, owner_id="bilal")  # no longer alice's
    release.set()
    await asyncio.wait_for(asyncio.gather(*running), 3)
    assert [run[0] for run in ran] == ["busy"]
    assert scheduler.runs(given.id) == [] and given.run_count == 0
    assert given.due == given.next_run  # passed over: a restart finds nothing missed
    # The slots they took were handed back: the next job starts at once.
    later = await scheduler.add_job("Later", "0 9 * * *", "later", owner_id="alice")
    later.next_run = PAST
    assert await asyncio.wait_for(scheduler.run_due(), 3) == (1, [])


async def test_a_job_paused_while_it_waits_never_runs_and_its_history_says_why(
    data_dir, monkeypatch
):
    monkeypatch.setenv("MIZAN_AUTOMATION_RUNS_AT_ONCE", "1")
    release, ran = asyncio.Event(), []
    scheduler = _project_scheduler(release, ran, {"mallory"})
    await _busy(scheduler)
    daily = await scheduler.add_job("Daily", "0 9 * * *", "daily", owner_id="alice")
    running = await _waiting_behind_mallory(scheduler, ran)
    assert await scheduler.set_job_enabled(daily.id, False)
    release.set()
    await asyncio.wait_for(asyncio.gather(*running), 3)
    assert [run[0] for run in ran] == ["busy"]
    [run] = scheduler.runs(daily.id)
    assert run["outcome"] == "skipped"
    assert run["detail"] == "Not run: it was switched off while it waited for a free slot."
    assert daily.run_count == 0 and daily.last_run is None


async def test_a_job_edited_while_it_waits_runs_what_is_saved_now(data_dir, monkeypatch):
    monkeypatch.setenv("MIZAN_AUTOMATION_RUNS_AT_ONCE", "1")
    release, ran = asyncio.Event(), []
    scheduler = _project_scheduler(release, ran, {"mallory"})
    await _busy(scheduler)
    daily = await scheduler.add_job("Daily", "0 9 * * *", "old task", owner_id="alice")
    running = await _waiting_behind_mallory(scheduler, ran)
    await scheduler.update_job(daily.id, task="new task", agent_id="writer",
                               workspace_id="project-2", fresh_copy=True)  # fmt: skip
    release.set()
    await asyncio.wait_for(asyncio.gather(*running), 3)
    project = {"workspace_id": "project-2", "fresh_copy": True, "job_id": daily.id}
    assert ran[1:] == [("new task", "writer", "alice", project)]
    assert scheduler.runs(daily.id)[0]["outcome"] == "done"


# (B) Ties go to the person served longest ago, at every cap value.


async def test_with_one_slot_another_persons_job_takes_the_first_freed_slot(data_dir, monkeypatch):
    monkeypatch.setenv("MIZAN_AUTOMATION_RUNS_PER_PERSON", "1")
    monkeypatch.setenv("MIZAN_AUTOMATION_RUNS_AT_ONCE", "1")
    started, gates, slow = [], {}, {"m"}
    scheduler = _gated_scheduler(started, gates, slow)
    for n in range(4):
        job = await scheduler.add_job(f"m-{n}", "0 9 * * *", f"m-{n}", owner_id="m")
        job.next_run = PAST
    mine = await scheduler.add_job("Mine", "0 9 * * *", "alice", owner_id="alice")
    mine.next_run = PAST  # due last, behind all four of m's
    running = scheduler.start_due()
    await _until(lambda: started == ["m-0"])
    gates["m-0"].set()  # the first slot frees
    await _until(lambda: len(started) >= 2)
    assert started[1] == "alice"  # not m's next: m was served last
    slow.clear()
    for gate in list(gates.values()):
        gate.set()
    await asyncio.wait_for(asyncio.gather(*running), 5)
    assert started == ["m-0", "alice", "m-1", "m-2", "m-3"]


# (3) A run the server never started (stopped, or still waiting for a slot) is one
# line in its job's history; it is not made up after the restart.

MISSED = (
    "Not run: the server stopped or restarted before this run could start. "
    "Missed runs are not made up: it runs again at its next time."
)


async def test_a_run_still_waiting_when_the_server_stops_is_one_line_and_not_made_up(
    data_dir, monkeypatch
):
    monkeypatch.setenv("MIZAN_AUTOMATION_RUNS_AT_ONCE", "1")
    path = str(data_dir / "automation.db")
    release, ran = asyncio.Event(), []
    before = _project_scheduler(release, ran, {"mallory"})
    before.load(AutomationStore(path))
    busy = await _busy(before)
    daily = await before.add_job("Daily", "0 9 * * *", "daily", owner_id="alice")
    running = await _waiting_behind_mallory(before, ran)
    for task in reversed(running):  # the server stops
        task.cancel()
    await asyncio.gather(*running, return_exceptions=True)
    after = _project_scheduler(release, ran, set())
    after.load(AutomationStore(path))
    [missed] = after.runs(daily.id)
    assert (missed["outcome"], missed["detail"], missed["at"]) == ("skipped", MISSED, PAST)
    assert after.runs(busy.id) == []  # it had started: nothing was missed
    # Its next run is its next time from now: nothing is run to catch up.
    assert datetime.fromisoformat(after.get_job(daily.id).next_run) > datetime.now(UTC)
    assert await after.run_due() == (0, [])
    assert [run[0] for run in ran] == ["busy"]
    # Said once: the next restart finds nothing more.
    again = QadrScheduler()
    again.load(AutomationStore(path))
    assert len(again.runs(daily.id)) == 1


async def test_a_time_that_passed_while_the_server_was_stopped_is_one_line(data_dir):
    path = str(data_dir / "automation.db")
    first = QadrScheduler()
    first.load(AutomationStore(path))
    daily = await first.add_job("Daily", "0 9 * * *", "daily", owner_id="alice")
    paused = await first.add_job("Paused", "0 9 * * *", "paused", owner_id="alice")
    await first.set_job_enabled(paused.id, False)
    due = datetime.fromisoformat(daily.next_run)
    # The server comes back three days and an hour after the job was next due.
    back = QadrScheduler()
    back.load(AutomationStore(path), now=due + timedelta(days=3, hours=1))
    [missed] = back.runs(daily.id)
    assert (missed["outcome"], missed["detail"]) == ("skipped", MISSED)
    assert datetime.fromisoformat(missed["at"]) == due
    assert back.get_job(daily.id).next_run == (due + timedelta(days=4)).isoformat()
    assert back.runs(paused.id) == []  # switched off: nothing was due
