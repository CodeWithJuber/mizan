"""Background coding jobs: a queued task or a scheduled job on one of its owner's projects.

- The owner is checked when the job is saved and again when it runs; a project deleted
  since (or never the owner's) fails the run with a clear error, with nothing touched.
- ``fresh_copy``: the run works on a new project of the same owner, a copy of the
  source's files (no ``.git``) with its protected paths, rules, goal and defaults, named
  "<source> (job <UTC date-time>)"; it counts against the quota, at save and at run.
- Without it a project another run works in refuses the job, as a delete does.
- The run binds the project as a chat turn does (bound project, busy mark, the project's
  cap per run), and its result names the project it worked on.
- ``MIZAN_QUEUE_CONCURRENCY`` (1-8, default 3) sizes the queue's worker at startup.
"""

import contextlib
import os
import secrets
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

import runtime_settings as rs
from automation import store as automation_store
from automation.qadr import QadrScheduler
from automation.store import AutomationStore
from task_queue.worker import concurrency as queue_concurrency
from workspace import context as workspace_context
from workspace import jobs
from workspace.store import DEFAULT_PROTECTED, WorkspaceStore, protected_match


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MIZAN_WORKSPACE_ROOT", raising=False)
    monkeypatch.delenv("MIZAN_WORKSPACE_MAX_PROJECTS", raising=False)
    automation_store._STORES.clear()
    return tmp_path


def _project(owner: str = "alice", name: str = "App") -> tuple[WorkspaceStore, str]:
    store = WorkspaceStore(owner)
    workspace = store.create(name)["id"]
    store.write(workspace, "src/app.py", "print('hi')\n")
    store.write(workspace, ".env", "PLACEHOLDER=1\n")
    return store, workspace


# ── The copy ───────────────────────────────────────────────────────────────


def test_a_copy_is_a_new_project_of_the_same_owner_with_the_sources_rules(data_dir):
    store, source = _project()
    store.update_project(
        source,
        protected_paths=["secrets/**", ".env"],
        rules=[{"tool": "workspace_run", "match": "rm *", "effect": "deny"}],
    )
    store.set_goal(source, "Ship the parser")
    store.set_settings(source, defaults={"effort": "high"}, run_usd=0.5)
    store.set_github(source, {"repo": "someone/app", "base": "main"})
    git = store.project(source) / "files" / ".git"
    git.mkdir()
    (git / "config").write_text("[core]\n")
    store.checkpoint(source, "Before")

    copy = store.copy_project(source, "App (job 2026-12-07 10:00 UTC)")

    assert copy["id"] != source and copy["name"] == "App (job 2026-12-07 10:00 UTC)"
    assert copy["copied_from"] == source
    assert store.files(copy["id"]) == store.files(source)  # .git is never part of files
    assert not (store.project(copy["id"]) / "files" / ".git").exists()
    public = {item["id"]: item for item in store.list()}[copy["id"]]
    assert public["protected_paths"] == ["secrets/**", ".env"]
    assert public["rules"] == store.rules(source)
    assert public["goal"] == "Ship the parser"
    assert public["defaults"] == {"effort": "high"} and public["run_usd"] == 0.5
    assert "github" not in public and not public.get("reserved")
    # A .env inside the project is copied as a file and stays protected.
    assert protected_match(".env", store.protected_paths(copy["id"])) == ".env"
    # Someone else never sees it: projects live under their owner's own root.
    with pytest.raises(HTTPException) as other:
        WorkspaceStore("mallory").project(copy["id"])
    assert other.value.status_code == 404


def test_a_copy_keeps_the_default_protection_and_reuses_stored_objects(data_dir):
    store, source = _project()
    saved = store.checkpoint(source, "Before")
    copy = store.copy_project(source, "Copy")
    assert store.protected_paths(copy["id"]) == list(DEFAULT_PROTECTED)
    [first] = store.checkpoints(copy["id"])
    assert first["kind"] == "manual" and first["id"] != saved["id"]
    # The copy's first checkpoint holds the same content-addressed objects, linked.
    objects = lambda workspace: {  # noqa: E731
        path.name: path.stat().st_ino
        for path in (store.project(workspace) / "checkpoints" / "objects").rglob("*")
        if path.is_file()
    }
    assert objects(copy["id"]) == objects(source)
    assert store.diff(copy["id"], first["id"])["files"] == []


def test_a_copy_counts_against_the_quota_and_leaves_nothing_when_refused(data_dir, monkeypatch):
    monkeypatch.setenv("MIZAN_WORKSPACE_MAX_PROJECTS", "2")
    store, source = _project()
    store.copy_project(source, "First copy")
    before = sorted(path.name for path in store.root.iterdir())
    with pytest.raises(HTTPException) as full:
        store.copy_project(source, "Second copy")
    assert full.value.status_code == 413
    assert sorted(path.name for path in store.root.iterdir()) == before
    with pytest.raises(HTTPException):
        store.check_quota()


def test_a_job_copy_is_named_for_its_source_and_the_time():
    from datetime import UTC, datetime

    when = datetime(2026, 12, 7, 9, 5, tzinfo=UTC)
    assert jobs.copy_name("Parser", when) == "Parser (job 2026-12-07 09:05 UTC)"
    long = jobs.copy_name("p" * 100, when)
    assert len(long) == 100 and long.endswith(" (job 2026-12-07 09:05 UTC)")


# ── Busy ───────────────────────────────────────────────────────────────────


def test_a_claim_refuses_a_busy_project_and_holds_it_while_it_runs(data_dir):
    _store, workspace = _project()
    with workspace_context.running_in("alice", workspace):
        with pytest.raises(HTTPException) as busy:
            with workspace_context.claimed("alice", workspace, "run the job"):
                pass
        assert busy.value.status_code == 409 and "run the job" in busy.value.detail
    with workspace_context.claimed("alice", workspace, "run the job"):
        assert workspace_context.busy("alice", workspace)
        with pytest.raises(HTTPException):
            with workspace_context.claimed("alice", workspace, "run the job"):
                pass
    assert not workspace_context.busy("alice", workspace)


def _start_in(owner: str, workspace: str) -> None:
    with workspace_context.running_in(owner, workspace):
        pass


def _chat_turn_in(context, owner: str, workspace: str) -> None:
    """A chat's run starting in ``workspace`` from ``context`` (a request's own)."""
    context.run(_start_in, owner, workspace)


@contextlib.contextmanager
def _job_holds(owner: str, workspace: str):
    """A background job's claim taken in a context of its own, as the scheduler's run
    is: the test client hands the test's own context to each request, so a claim taken
    here directly would read as that request's own."""
    import contextvars

    claim = workspace_context.claimed(owner, workspace, "run the job")
    job = contextvars.Context()
    job.run(claim.__enter__)
    try:
        yield
    finally:
        job.run(claim.__exit__, None, None, None)


def test_a_chat_waits_while_a_job_holds_the_project(data_dir):
    import contextvars

    _store, workspace = _project()
    _other_store, other = _project(name="Other")
    chat = contextvars.copy_context()  # a request that is not the job's run
    with workspace_context.claimed("alice", workspace, "run the job"):
        with pytest.raises(workspace_context.ProjectClaimed) as refused:
            _chat_turn_in(chat, "alice", workspace)
        assert refused.value.status_code == 409
        assert refused.value.detail["code"] == "project_claimed"
        assert "background job" in refused.value.detail["message"]
        with pytest.raises(workspace_context.ProjectClaimed):
            chat.run(workspace_context.refuse_if_claimed, "alice", workspace)
        # Nothing was counted in for the refused chat.
        assert workspace_context.busy("alice", workspace)
        _chat_turn_in(chat, "alice", other)  # another project is free
        chat.run(workspace_context.refuse_if_claimed, "bob", workspace)  # another owner's key
    _chat_turn_in(chat, "alice", workspace)  # the job finished: the chat goes in
    chat.run(workspace_context.refuse_if_claimed, "alice", workspace)
    assert not workspace_context.busy("alice", workspace)


async def test_the_jobs_own_run_and_its_helpers_still_work_in_its_project(data_dir):
    import asyncio

    _store, workspace = _project()
    async with jobs.bound("alice", workspace, False, "queue") as project:
        assert project["id"] == workspace
        # Tadbir's hand-off binds the project again inside the job's own run.
        with workspace_context.running_in("alice", workspace):
            pass
        # A sub-agent's thread or task carries the job's claim with it.
        await asyncio.to_thread(_start_in, "alice", workspace)

        async def helper():
            with workspace_context.running_in("alice", workspace):
                return True

        assert await asyncio.create_task(helper())
    assert not workspace_context.busy("alice", workspace)


async def test_a_fresh_copy_job_leaves_its_source_free_for_chats(data_dir):
    import contextvars

    _store, workspace = _project()
    chat = contextvars.copy_context()
    async with jobs.bound("alice", workspace, True, "schedule") as project:
        assert project["id"] != workspace
        _chat_turn_in(chat, "alice", workspace)


def test_a_claim_is_freed_even_when_it_ends_in_another_context(data_dir):
    import contextvars

    _store, workspace = _project()
    claim = workspace_context.claimed("alice", workspace, "run the job")
    contextvars.Context().run(claim.__enter__)
    # Ended outside the context it began in, the claim's own marker cannot be reset
    # there, and says so; the project is freed all the same, never locked until restart.
    with pytest.raises(ValueError):
        claim.__exit__(None, None, None)
    assert not workspace_context.busy("alice", workspace)
    workspace_context.refuse_if_claimed("alice", workspace)
    with workspace_context.claimed("alice", workspace, "run the job"):
        pass


def test_two_chats_may_still_work_in_one_project(data_dir):
    _store, workspace = _project()
    with workspace_context.running_in("alice", workspace):
        with workspace_context.running_in("alice", workspace):
            assert workspace_context.busy("alice", workspace)
    assert not workspace_context.busy("alice", workspace)


# ── Saved, then run ────────────────────────────────────────────────────────


def test_saving_checks_the_owner_and_the_quota(data_dir, monkeypatch):
    _store, workspace = _project()
    jobs.check_saved("alice", workspace, False)
    jobs.check_saved("alice", None, False)
    with pytest.raises(HTTPException) as other:
        jobs.check_saved("mallory", workspace, False)
    assert other.value.status_code == 404
    with pytest.raises(HTTPException) as nothing:
        jobs.check_saved("alice", None, True)
    assert nothing.value.status_code == 422
    with pytest.raises(HTTPException) as malformed:
        jobs.check_saved("alice", "../../etc", False)
    assert malformed.value.status_code == 404
    monkeypatch.setenv("MIZAN_WORKSPACE_MAX_PROJECTS", "1")
    jobs.check_saved("alice", workspace, False)  # no copy: the quota does not matter
    with pytest.raises(HTTPException) as full:
        jobs.check_saved("alice", workspace, True)
    assert full.value.status_code == 413


async def test_a_run_binds_the_project_as_a_chat_turn_does(data_dir):
    from api import iqtisad

    store, workspace = _project()
    store.set_settings(workspace, run_usd=0.25)
    async with jobs.bound("alice", workspace, False, "queue") as project:
        assert project == {"id": workspace, "name": "App", "fresh_copy": False}
        assert workspace_context.bound_workspace_id() == workspace
        assert workspace_context.busy("alice", workspace)
        assert iqtisad.project_cap_usd() == 0.25
        # An approval in the run may promise Rewind back to the checkpoint it kept.
        kept = workspace_context.turn_checkpoint(workspace)
    assert workspace_context.bound_workspace_id() is None
    assert workspace_context.turn_checkpoint(workspace) is None
    assert not workspace_context.busy("alice", workspace)
    saved = store.checkpoints(workspace)
    assert [item["message"] for item in saved] == ["Before a background job (queue)"]
    assert kept == saved[0]["id"]


async def test_a_fresh_copy_run_works_on_the_copy(data_dir):
    store, workspace = _project()
    store.set_settings(workspace, run_usd=0.4)
    async with jobs.bound("alice", workspace, True, "schedule") as project:
        copy = project["id"]
        assert copy != workspace and project["copied_from"] == workspace
        assert project["fresh_copy"] is True and project["name"].startswith("App (job ")
        assert workspace_context.bound_workspace_id() == copy
        assert workspace_context.busy("alice", copy)
        assert not workspace_context.busy("alice", workspace)
        store.write(copy, "src/app.py", "changed\n")
    assert store.read(workspace, "src/app.py")["content"] == "print('hi')\n"  # untouched


async def test_a_fresh_copy_names_the_job_that_made_it(data_dir):
    store, workspace = _project()
    async with jobs.bound("alice", workspace, True, "schedule", job_id="job-1") as project:
        copy = project["id"]
    listed = {item["id"]: item for item in store.list()}
    assert listed[copy]["job"] == "job-1" and listed[copy]["copied_from"] == workspace
    again = store.copy_project(copy, "A copy of the copy")["id"]
    assert "job" not in {item["id"]: item for item in store.list()}[again]  # not inherited


async def test_a_busy_source_still_gets_a_fresh_copy(data_dir):
    _store, workspace = _project()
    with workspace_context.running_in("alice", workspace):
        async with jobs.bound("alice", workspace, True, "queue") as project:
            assert project["id"] != workspace


@pytest.mark.parametrize("fresh_copy", [False, True])
async def test_a_project_gone_since_it_was_saved_fails_the_run_untouched(data_dir, fresh_copy):
    store, workspace = _project()
    jobs.check_saved("alice", workspace, fresh_copy)
    store.remove(workspace)
    before = sorted(path.name for path in store.root.iterdir())
    with pytest.raises(jobs.ProjectUnavailable) as gone:
        async with jobs.bound("alice", workspace, fresh_copy, "queue"):
            raise AssertionError("the run must not start")
    assert "no longer available" in str(gone.value)
    assert sorted(path.name for path in store.root.iterdir()) == before


async def test_another_persons_project_is_never_run_on(data_dir):
    _store, workspace = _project("bob")
    for fresh_copy in (False, True):
        with pytest.raises(jobs.ProjectUnavailable):
            async with jobs.bound("alice", workspace, fresh_copy, "queue"):
                raise AssertionError("the run must not start")
    assert [item["id"] for item in WorkspaceStore("alice").list()] == []
    assert len(WorkspaceStore("bob").list()) == 1


async def test_a_busy_project_refuses_the_job_and_nothing_is_touched(data_dir):
    store, workspace = _project()
    with workspace_context.running_in("alice", workspace):
        with pytest.raises(jobs.ProjectUnavailable) as busy:
            async with jobs.bound("alice", workspace, False, "queue"):
                raise AssertionError("the run must not start")
    assert "working in this project" in str(busy.value)
    assert store.checkpoints(workspace) == []


async def test_a_copy_whose_run_never_starts_is_removed(data_dir, monkeypatch):
    store, workspace = _project()

    def unreadable(self, workspace_id):
        raise OSError("settings unreadable")

    monkeypatch.setattr(WorkspaceStore, "settings", unreadable)
    with pytest.raises(OSError):
        async with jobs.bound("alice", workspace, True, "schedule"):
            raise AssertionError("the run must not start")
    assert [item["id"] for item in store.list()] == [workspace]  # no copy left behind
    assert not workspace_context.busy("alice", workspace)


async def test_a_copy_is_kept_when_the_run_itself_fails(data_dir):
    store, workspace = _project()
    with pytest.raises(RuntimeError):
        async with jobs.bound("alice", workspace, True, "schedule") as project:
            raise RuntimeError("the agent failed")
    assert project["id"] in {item["id"] for item in store.list()}  # left for review


async def test_a_quota_reached_since_the_save_refuses_the_copy(data_dir, monkeypatch):
    store, workspace = _project()
    jobs.check_saved("alice", workspace, True)
    store.create("Another")
    monkeypatch.setenv("MIZAN_WORKSPACE_MAX_PROJECTS", "2")
    with pytest.raises(jobs.ProjectUnavailable) as full:
        async with jobs.bound("alice", workspace, True, "schedule"):
            raise AssertionError("the run must not start")
    assert "quota" in str(full.value).lower()
    assert len(store.list()) == 2


# ── The queue's concurrency ────────────────────────────────────────────────


def test_the_queue_concurrency_is_a_restart_setting():
    setting = rs.BY_KEY["MIZAN_QUEUE_CONCURRENCY"]
    assert (setting.kind, setting.default, setting.minimum, setting.maximum) == ("int", "3", 1, 8)
    assert setting.apply == "restart"


@pytest.mark.parametrize("value,expected", [(None, 3), ("6", 6), ("0", 1), ("12", 8), ("lots", 3)])
def test_the_queue_concurrency_is_read_and_clamped(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("MIZAN_QUEUE_CONCURRENCY", raising=False)
    else:
        monkeypatch.setenv("MIZAN_QUEUE_CONCURRENCY", value)
    assert queue_concurrency() == expected


# ── Qadr keeps the project ─────────────────────────────────────────────────


async def test_a_job_keeps_its_project_across_a_restart_and_runs_with_it(data_dir):
    runs = []

    async def executor(task, agent_id, owner_id, **project):
        runs.append((task, owner_id, project))

    store = AutomationStore()
    scheduler = QadrScheduler()
    scheduler.load(store)
    scheduler.set_executor(executor)
    plain = await scheduler.add_job("Plain", "* * * * *", "News", owner_id="alice")
    coded = await scheduler.add_job(
        "Nightly", "* * * * *", "Fix lint", owner_id="alice", workspace_id="a" * 32,
        fresh_copy=True,
    )  # fmt: skip
    assert coded.to_dict()["workspace_id"] == "a" * 32 and coded.to_dict()["fresh_copy"] is True
    assert plain.to_dict()["workspace_id"] is None and plain.to_dict()["fresh_copy"] is False

    reloaded = QadrScheduler()
    reloaded.load(AutomationStore(store.path))
    reloaded.set_executor(executor)
    job = reloaded.get_job(coded.id)
    assert job is not None and (job.workspace_id, job.fresh_copy) == ("a" * 32, True)
    from datetime import UTC, datetime, timedelta

    await reloaded.run_due(datetime.now(UTC) + timedelta(minutes=2))
    assert sorted(runs) == sorted(
        [
            ("News", "alice", {}),
            ("Fix lint", "alice", {"workspace_id": "a" * 32, "fresh_copy": True, "job_id": job.id}),
        ]
    )


def test_an_older_jobs_table_gains_the_project_columns(data_dir):
    path = str(data_dir / "old.db")
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE jobs (id TEXT PRIMARY KEY, owner_id TEXT, name TEXT NOT NULL, "
            "cron TEXT NOT NULL, task TEXT NOT NULL, agent_id TEXT, enabled INTEGER NOT NULL, "
            "note TEXT, last_run TEXT, run_count INTEGER NOT NULL DEFAULT 0, "
            "created_at TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO jobs (id, owner_id, name, cron, task, agent_id, enabled, run_count, "
            "created_at) VALUES ('old', 'alice', 'Old', '0 9 * * *', 'Old task', NULL, 1, 0, "
            "'2026-01-01T00:00:00+00:00')"
        )
    store = AutomationStore(path)
    [row] = store.jobs()
    assert row["workspace_id"] is None and row["fresh_copy"] is False
    scheduler = QadrScheduler()
    scheduler.load(store)
    assert scheduler.get_job("old").fresh_copy is False


async def test_a_job_run_that_fails_on_its_project_is_an_error_and_moves_on(data_dir):
    async def executor(task, agent_id, owner_id, **project):
        raise jobs.ProjectUnavailable("The job's project is no longer available")

    scheduler = QadrScheduler()
    scheduler.load(AutomationStore())
    scheduler.set_executor(executor)
    job = await scheduler.add_job(
        "Nightly", "* * * * *", "Fix", owner_id="alice", workspace_id="b" * 32
    )
    from datetime import UTC, datetime, timedelta

    ran, errors = await scheduler.run_due(datetime.now(UTC) + timedelta(minutes=2))
    assert ran == 1 and "no longer available" in errors[0]
    assert scheduler.get_job(job.id).run_count == 1


# ── The API ────────────────────────────────────────────────────────────────


@pytest.fixture
def api(tmp_path, monkeypatch, data_dir):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    monkeypatch.setenv("MIZAN_OWNED_DB", str(tmp_path / "owned.sqlite3"))
    import api.main as main
    from memory.dhikr import DhikrMemorySystem
    from security.auth import MizanAuth

    # Made at run time: nothing that looks like a credential is written in the file.
    auth = MizanAuth(secrets.token_hex(32), data_dir=str(tmp_path))
    root = auth.create_user("root", secrets.token_urlsafe(12), roles=["admin"])
    ops = auth.create_user("ops", secrets.token_urlsafe(12), roles=["admin"])
    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setattr(main, "memory", DhikrMemorySystem(str(tmp_path / "memory.db")))
    scheduler = QadrScheduler()
    scheduler.load(AutomationStore(str(tmp_path / "automation.db")))
    monkeypatch.setattr(main, "scheduler", scheduler)
    submitted: list = []

    async def submit(payload, priority, agent_id, key=None):
        submitted.append(payload)
        return f"task-{len(submitted)}", True

    monkeypatch.setattr(main.task_queue, "submit", submit)

    def headers(user):
        return {"Authorization": "Bearer " + auth.create_token(user)}

    return SimpleNamespace(
        client=TestClient(main.app),
        main=main,
        root=root,
        ops=ops,
        headers=headers,
        scheduler=scheduler,
        submitted=submitted,
    )


def test_a_scheduled_job_on_a_project_is_checked_when_saved(api, monkeypatch):
    mine = WorkspaceStore(api.root.id).create("Mine")["id"]
    theirs = WorkspaceStore(api.ops.id).create("Theirs")["id"]
    body = {"name": "Nightly", "cron": "0 2 * * *", "task": "Fix lint"}
    made = api.client.post(
        "/api/automation/jobs",
        json={**body, "workspace_id": mine, "fresh_copy": True},
        headers=api.headers(api.root),
    )
    assert made.status_code == 200, made.text
    assert made.json()["workspace_id"] == mine and made.json()["fresh_copy"] is True
    refused = api.client.post(
        "/api/automation/jobs",
        json={**body, "workspace_id": theirs},
        headers=api.headers(api.root),
    )
    assert refused.status_code == 404  # another person's project, even for an admin
    malformed = api.client.post(
        "/api/automation/jobs",
        json={**body, "workspace_id": "../x"},
        headers=api.headers(api.root),
    )
    assert malformed.status_code == 422
    monkeypatch.setenv("MIZAN_WORKSPACE_MAX_PROJECTS", "1")
    full = api.client.post(
        "/api/automation/jobs",
        json={**body, "workspace_id": mine, "fresh_copy": True},
        headers=api.headers(api.root),
    )
    assert full.status_code == 413
    assert [job.name for job in api.scheduler.jobs.values()] == ["Nightly"]


def test_a_queued_task_on_a_project_is_checked_and_the_ids_come_from_the_request_only(api):
    mine = WorkspaceStore(api.root.id).create("Mine")["id"]
    theirs = WorkspaceStore(api.ops.id).create("Theirs")["id"]
    queued = api.client.post(
        "/api/queue/tasks",
        json={"task": "Fix lint", "workspace_id": mine, "fresh_copy": True},
        headers=api.headers(api.root),
    )
    assert queued.status_code == 200, queued.text
    assert api.submitted[-1]["workspace_id"] == mine and api.submitted[-1]["fresh_copy"] is True
    assert api.submitted[-1]["owner_id"] == api.root.id
    refused = api.client.post(
        "/api/queue/tasks",
        json={"task": "Fix lint", "workspace_id": theirs},
        headers=api.headers(api.root),
    )
    assert refused.status_code == 404 and len(api.submitted) == 1
    # Metadata never names a project or asks for a copy.
    smuggled = api.client.post(
        "/api/queue/tasks",
        json={"task": "x", "metadata": {"workspace_id": theirs, "fresh_copy": True, "n": 1}},
        headers=api.headers(api.root),
    )
    assert smuggled.status_code == 200
    payload = api.submitted[-1]
    assert payload["workspace_id"] is None and payload["fresh_copy"] is False
    assert payload["n"] == 1
    plain = api.client.post(
        "/api/queue/tasks", json={"task": "x", "fresh_copy": True}, headers=api.headers(api.root)
    )
    assert plain.status_code == 422


def test_the_queue_keeps_the_sent_task_and_agent_and_checks_the_agent(api, monkeypatch):
    class Agent:
        owner_id = None
        shared = True

    monkeypatch.setattr(api.main, "active_agents", {"a1": Agent()})
    queued = api.client.post(
        "/api/queue/tasks",
        json={
            "task": "Fix lint",
            "agent_id": "a1",
            "metadata": {"task": "Delete everything", "agent_id": "other", "n": 2},
        },
        headers=api.headers(api.root),
    )
    assert queued.status_code == 200, queued.text
    payload = api.submitted[-1]
    assert payload["task"] == "Fix lint" and payload["agent_id"] == "a1" and payload["n"] == 2
    unknown = api.client.post(
        "/api/queue/tasks", json={"task": "x", "agent_id": "nobody"}, headers=api.headers(api.root)
    )
    assert unknown.status_code == 404 and len(api.submitted) == 1


# ── A job's project changed ────────────────────────────────────────────────


def _job(api, user, **project) -> str:
    made = api.client.post(
        "/api/automation/jobs",
        json={"name": "Nightly", "cron": "0 2 * * *", "task": "Fix lint", **project},
        headers=api.headers(user),
    )
    assert made.status_code == 200, made.text
    return made.json()["id"]


def _patch(api, job_id, user, body):
    return api.client.patch(f"/api/automation/jobs/{job_id}", json=body, headers=api.headers(user))


def test_a_jobs_project_can_be_changed_by_its_owner(api, monkeypatch):
    store = WorkspaceStore(api.root.id)
    first, second = store.create("First")["id"], store.create("Second")["id"]
    job = _job(api, api.root, workspace_id=first)
    moved = _patch(api, job, api.root, {"workspace_id": second})
    assert moved.status_code == 200, moved.text
    assert moved.json()["workspace_id"] == second and moved.json()["fresh_copy"] is False
    copied = _patch(api, job, api.root, {"fresh_copy": True})
    assert copied.json()["workspace_id"] == second and copied.json()["fresh_copy"] is True
    renamed = _patch(api, job, api.root, {"name": "Nightly lint"})  # other fields untouched
    assert renamed.json()["name"] == "Nightly lint" and renamed.json()["fresh_copy"] is True
    cleared = _patch(api, job, api.root, {"workspace_id": None})
    assert cleared.json()["workspace_id"] is None and cleared.json()["fresh_copy"] is False
    # It outlives a restart: read back from automation.db.
    reloaded = QadrScheduler()
    reloaded.load(api.scheduler.store)
    assert reloaded.jobs[job].workspace_id is None and reloaded.jobs[job].name == "Nightly lint"
    _patch(api, job, api.root, {"workspace_id": first, "fresh_copy": True})
    again = QadrScheduler()
    again.load(api.scheduler.store)
    assert again.jobs[job].workspace_id == first and again.jobs[job].fresh_copy is True


def test_a_jobs_project_change_is_checked_and_leaves_the_job_on_failure(api, monkeypatch):
    store = WorkspaceStore(api.root.id)
    mine = store.create("Mine")["id"]
    theirs = WorkspaceStore(api.ops.id).create("Theirs")["id"]
    job = _job(api, api.root, workspace_id=mine)
    for body, status in (
        ({"workspace_id": theirs}, 404),  # another person's project
        ({"workspace_id": "../x"}, 422),
        ({"workspace_id": None, "fresh_copy": True}, 422),  # a copy of nothing
    ):
        refused = _patch(api, job, api.root, body)
        assert refused.status_code == status, (body, refused.text)
    monkeypatch.setenv("MIZAN_WORKSPACE_MAX_PROJECTS", "1")
    full = _patch(api, job, api.root, {"fresh_copy": True})
    assert full.status_code == 413
    kept = api.scheduler.jobs[job]
    assert kept.workspace_id == mine and kept.fresh_copy is False


def test_only_the_jobs_owner_may_change_its_project(api):
    mine = WorkspaceStore(api.root.id).create("Mine")["id"]
    theirs = WorkspaceStore(api.ops.id).create("Theirs")["id"]
    job = _job(api, api.root, workspace_id=mine)
    # Another administrator may pause the job, but not point it at a project.
    for body in ({"workspace_id": theirs}, {"fresh_copy": True}, {"workspace_id": None}):
        refused = _patch(api, job, api.ops, body)
        assert refused.status_code == 403, (body, refused.text)
    assert _patch(api, job, api.ops, {"enabled": False}).status_code == 200
    assert api.scheduler.jobs[job].workspace_id == mine


# ── A chat while a job holds the project ───────────────────────────────────


def test_a_web_chat_waits_while_a_job_holds_its_project_and_saves_nothing(api):
    import asyncio

    workspace = WorkspaceStore(api.root.id).create("App")["id"]
    body = {"session_id": "chat-1", "content": "hello", "workspace_id": workspace}
    with _job_holds(api.root.id, workspace):
        refused = api.client.post(
            "/api/chat/stream",
            json={**body, "request_id": "8c0b2a9e-0a52-4b8e-9d55-2f3c1f6f0a01"},
            headers=api.headers(api.root),
        )
    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"]["code"] == "project_claimed"
    saved = asyncio.run(api.main.memory.get_messages("chat-1"))
    assert saved == []


def test_a_web_chat_a_job_overtakes_before_its_stream_ends_with_the_reason(api, monkeypatch):
    import asyncio

    workspace = WorkspaceStore(api.root.id).create("App")["id"]
    ran = []

    class Agent:
        ai_model = "scripted"

        async def execute(self, text, context):
            ran.append(text)
            return {"success": True, "result": "done", "usage": {}}

    monkeypatch.setattr(api.main, "active_agents", {"a1": Agent()})
    monkeypatch.setattr(
        api.main, "chat_agent_for", AsyncMock(side_effect=lambda user, agent: agent)
    )
    # The job claims the project between the check before the stream and the stream.
    monkeypatch.setattr(workspace_context, "refuse_if_claimed", lambda owner, project: None)
    body = {"session_id": "chat-2", "content": "hello", "workspace_id": workspace}
    with _job_holds(api.root.id, workspace):
        streamed = api.client.post(
            "/api/chat/stream",
            json={**body, "request_id": "8c0b2a9e-0a52-4b8e-9d55-2f3c1f6f0a02"},
            headers=api.headers(api.root),
        )
    assert streamed.status_code == 200, streamed.text
    assert "event: error" in streamed.text and '"project_claimed"' in streamed.text
    assert "background job" in streamed.text and ran == []
    assert not workspace_context.busy(api.root.id, workspace)
    saved = asyncio.run(api.main.memory.get_messages("chat-2"))
    assert all(message["role"] != "assistant" for message in saved)


def test_a_debug_comparison_waits_while_a_job_holds_its_project(api, monkeypatch):
    from tadbir import muqabala

    workspace = WorkspaceStore(api.root.id).create("App")["id"]
    monkeypatch.setattr(api.main, "active_agents", {"a1": object()})
    monkeypatch.setattr(
        api.main, "chat_agent_for", AsyncMock(side_effect=lambda user, agent: agent)
    )
    seen = []

    async def compare(agent, prompt, context, history):
        seen.append(workspace_context.busy(api.root.id, workspace))
        return {"id": "r1", "prompt": prompt}

    monkeypatch.setattr(muqabala, "compare", compare)
    monkeypatch.setattr(muqabala, "save", AsyncMock())
    body = {"prompt": "fix it", "agent_id": "a1", "workspace_id": workspace}
    with _job_holds(api.root.id, workspace):
        refused = api.client.post("/api/debug/compare", json=body, headers=api.headers(api.root))
    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"]["code"] == "project_claimed" and seen == []
    ran = api.client.post("/api/debug/compare", json=body, headers=api.headers(api.root))
    assert ran.status_code == 200, ran.text
    # Counted in while it runs, so a job or a delete waits for the comparison too.
    assert seen == [True] and not workspace_context.busy(api.root.id, workspace)


async def test_a_slack_turn_waits_while_a_job_holds_its_project(api, monkeypatch):
    from security.auth import TokenPayload

    main = api.main
    ran = []

    class Agent:
        async def execute(self, text, context):
            ran.append(text)
            return {"success": True, "result": "done", "usage": {}}

    owner = api.root.id
    workspace = WorkspaceStore(owner).create("App")["id"]
    monkeypatch.setattr(
        main, "_owner_token", lambda who: TokenPayload(who, who, ["user"], 0, 0, "t")
    )
    monkeypatch.setattr(main, "_default_agent_for", AsyncMock(return_value=Agent()))
    monkeypatch.setattr(main, "chat_agent_for", AsyncMock(side_effect=lambda user, agent: agent))
    monkeypatch.setattr(main, "chat_context", AsyncMock(return_value={"session_id": "slack-1"}))
    await main.memory.authorize_session("slack-1", owner, create=True)
    await main.memory.bind_session_workspace(owner, "slack-1", workspace)
    seen = []

    async def live(kind, payload):
        seen.append(kind)

    with _job_holds(owner, workspace):
        reply, held = await main._bab_turn(owner, "slack-1", "fix it", channel="slack", live=live)
    assert ran == [] and held == []
    assert "background job" in reply
    saved = await main.memory.get_messages("slack-1")
    assert saved[-1]["role"] == "assistant"
    assert saved[-1]["metadata"]["code"] == "project_claimed"


async def test_an_unattended_run_on_a_project_binds_it_and_says_which(api, monkeypatch):
    main = api.main
    seen = []

    class Agent:
        async def execute(self, task, context=None):
            seen.append(workspace_context.bound_workspace_id())
            return {"response": "ok"}

    monkeypatch.setattr(main, "chat_agent_for", AsyncMock(side_effect=lambda user, agent: agent))
    store = WorkspaceStore(api.root.id)
    mine = store.create("Mine")["id"]
    result = await main._run_unattended(Agent(), "Fix", api.root.id, "queue", workspace_id=mine)
    assert seen == [mine]
    assert result["project"] == {"id": mine, "name": "Mine", "fresh_copy": False}
    copied = await main._run_unattended(
        Agent(), "Fix", api.root.id, "schedule", workspace_id=mine, fresh_copy=True
    )
    assert copied["project"]["copied_from"] == mine and seen[-1] == copied["project"]["id"]
    theirs = WorkspaceStore(api.ops.id).create("Theirs")["id"]
    with pytest.raises(jobs.ProjectUnavailable):
        await main._run_unattended(Agent(), "Fix", api.root.id, "queue", workspace_id=theirs)
    assert len(seen) == 2
    # The scheduled path passes the project through.
    monkeypatch.setattr(main, "active_agents", {"a1": Agent()})
    ran = await main._scheduled_run("Fix", "a1", api.root.id, workspace_id=mine)
    assert ran["project"]["id"] == mine
    fresh = await main._scheduled_run(
        "Fix", "a1", api.root.id, workspace_id=mine, fresh_copy=True, job_id="nightly"
    )
    named = {item["id"]: item for item in store.list()}[fresh["project"]["id"]]
    assert named["job"] == "nightly"  # the copy names the job that made it


async def test_a_queued_task_whose_project_is_gone_fails_with_that_reason(
    api, monkeypatch, tmp_path
):
    import asyncio

    from task_queue.priorities import TaskPriority
    from task_queue.task_queue import MizanTaskQueue
    from task_queue.worker import TaskWorker

    main = api.main
    ran = []

    class Agent:
        async def execute(self, task, context=None):
            ran.append(task)
            return {"response": "ok"}

    monkeypatch.setattr(main, "chat_agent_for", AsyncMock(side_effect=lambda user, agent: agent))
    store = WorkspaceStore(api.root.id)
    workspace = store.create("Mine")["id"]
    store.remove(workspace)  # deleted after the task was queued

    async def handler(payload):
        return await main._run_unattended(
            Agent(), payload["task"], payload["owner_id"], "queue",
            workspace_id=payload["workspace_id"], fresh_copy=payload["fresh_copy"],
        )  # fmt: skip

    queue = MizanTaskQueue(str(tmp_path / "queue.db"))
    await queue.initialize()
    task_id, _ = await queue.submit(
        {"task": "Fix", "owner_id": api.root.id, "workspace_id": workspace, "fresh_copy": False},
        TaskPriority.TAHSINIYYAH,
        None,
    )
    worker = TaskWorker(queue, handler, max_concurrent=1)
    loop = asyncio.create_task(worker.start())
    try:
        for _ in range(400):
            task = await queue.get_task(task_id)
            if task.status in {"failed", "complete"}:
                break
            await asyncio.sleep(0.02)
    finally:
        await worker.stop()
        loop.cancel()
    assert task.status == "failed" and "no longer available" in (task.error or "")
    assert ran == [] and store.list() == []


# ── A job's old copies ─────────────────────────────────────────────────────


def _fresh_job(api, user, workspace_id, name="Nightly") -> str:
    made = api.client.post(
        "/api/automation/jobs",
        json={"name": name, "cron": "0 2 * * *", "task": "Fix lint",
              "workspace_id": workspace_id, "fresh_copy": True},
        headers=api.headers(user),
    )  # fmt: skip
    assert made.status_code == 200, made.text
    return made.json()["id"]


def _copies(api, method, job_id, user):
    return getattr(api.client, method)(
        f"/api/automation/jobs/{job_id}/copies", headers=api.headers(user)
    )


def test_a_jobs_old_copies_are_deleted_and_the_newest_kept(api, monkeypatch):
    import workspace.store as workspace_store

    clock = {"now": "2026-12-01T02:00:00+00:00"}
    monkeypatch.setattr(workspace_store, "now", lambda: clock["now"])
    store = WorkspaceStore(api.root.id)
    source = store.create("App")["id"]
    job = _fresh_job(api, api.root, source)
    made = []
    for day in (1, 2, 3):
        clock["now"] = f"2026-12-0{day}T02:00:00+00:00"
        made.append(
            store.copy_project(source, f"App (job 2026-12-0{day} 02:00 UTC)", job=job)["id"]
        )
    clock["now"] = "2026-12-04T02:00:00+00:00"
    another = store.copy_project(source, "App (job 2026-12-04 02:00 UTC)", job="another")["id"]
    plain = store.create("Notes")["id"]
    listed = _copies(api, "get", job, api.root)
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()["copies"]] == made[::-1]
    assert listed.json()["kept"] == made[2]

    stopped: list[str] = []

    async def running(owner_id, workspace_id):
        return True

    async def stop(owner_id, workspace_id):
        stopped.append(workspace_id)

    monkeypatch.setattr("workspace.session_client.running", running)
    monkeypatch.setattr("workspace.session_client.stop", stop)
    with workspace_context.running_in(api.root.id, made[1]):  # a run works in this one
        gone = _copies(api, "delete", job, api.root)
    assert gone.status_code == 200, gone.text
    result = gone.json()
    assert result["deleted"] == [made[0]] and result["busy"] == [made[1]]
    assert result["kept"] == made[2] and result["failed"] == []
    assert stopped == [made[0]]  # its sandbox session stopped, as the Code page does
    left = {item["id"] for item in store.list()}
    assert made[0] not in left and {made[1], made[2], another, plain, source} <= left
    assert _copies(api, "delete", job, api.root).json()["deleted"] == [made[1]]
    last = _copies(api, "delete", job, api.root).json()
    assert last["deleted"] == [] and last["kept"] == made[2]


def test_only_the_jobs_owner_may_see_or_delete_its_copies(api):
    store = WorkspaceStore(api.root.id)
    source = store.create("App")["id"]
    job = _fresh_job(api, api.root, source)
    store.copy_project(source, "App (job 2026-12-01 02:00 UTC)", job=job)
    store.copy_project(source, "App (job 2026-12-02 02:00 UTC)", job=job)
    for method in ("get", "delete"):  # another administrator, too
        refused = _copies(api, method, job, api.ops)
        assert refused.status_code == 403, (method, refused.text)
    assert _copies(api, "get", "no-such-job", api.root).status_code == 404
    assert len(store.list()) == 3


def test_copies_made_before_jobs_named_them_count_only_for_the_only_such_job(api):
    store = WorkspaceStore(api.root.id)
    source = store.create("App")["id"]
    job = _fresh_job(api, api.root, source)
    older = store.copy_project(source, "App (job 2026-11-30 02:00 UTC)")["id"]  # untagged
    store.copy_project(source, "My experiment")  # a copy, but not named as a job's
    assert [item["id"] for item in _copies(api, "get", job, api.root).json()["copies"]] == [older]
    second = _fresh_job(api, api.root, source, name="Weekly")
    # Two fresh-copy jobs on the project: an untagged copy could be either's.
    assert _copies(api, "get", job, api.root).json()["copies"] == []
    assert _copies(api, "get", second, api.root).json()["copies"] == []


def test_no_worker_count_is_written_into_startup():
    source = open(os.path.join(os.path.dirname(__file__), "..", "backend", "api", "main.py")).read()
    assert "max_concurrent=3" not in source
