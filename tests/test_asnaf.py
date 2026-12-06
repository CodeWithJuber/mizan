"""Asnaf: failed runs grouped into cohorts by what went wrong. A person's own Katib runs
(failed, interrupted, judged flawed, or with a failed tool call) and, for administrators,
an AGI-test run's failed rows, keyed by (kind, tool, error class and message as Tawbah
normalises them, Fahm family), counted, deterministic, no model."""

import time

import pytest
from fastapi.testclient import TestClient

from core import tawbah
from security import katib

OWNER = "alice"
TIMED_OUT = "ReadTimeoutError: https://api.example.org/v2/items/{n} timed out after {n}.5 s"


def asnaf():
    from security import asnaf as module

    return module


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MIZAN_RUN_RECORD", raising=False)
    return tmp_path


def run(steps=(), *, status="complete", answer="Done.", family="", owner=OWNER, session="s1"):
    with katib.recording(owner, session, "agent-x", "fetch the items") as handle:
        for name, params, result in steps:
            katib.tool(name, params, result, None)
        if status != "interrupted":
            katib.finish(handle, answer, status, **({"family": family} if family else {}))
    assert katib.flush()
    return handle["id"]


def timed_out(n):
    return ("http_get", {"url": f"https://api.example.org/v2/items/{n}"},
            {"error": TIMED_OUT.format(n=n)})  # fmt: skip


def test_failed_calls_with_the_same_error_form_one_cohort():
    first = run([timed_out(1)])
    second = run([("web_search", {"query": "x"}, {"results": []}), timed_out(22)])
    third = run([timed_out(333)])
    run([("workspace_run", {"command": "python a.py"},
          {"stdout": "", "stderr": "ModuleNotFoundError: No module named 'pandas'",
           "exit_code": 1})])  # fmt: skip
    run([("web_search", {"query": "fine"}, {"results": [{"title": "ok"}]})])  # no failure
    found = asnaf().of_person(OWNER, days=7)
    cohorts = found["cohorts"]
    top = cohorts[0]
    assert (top["kind"], top["tool"], top["error_class"]) == (
        "tool_failed", "http_get", "ReadTimeoutError"
    )  # fmt: skip
    assert top["count"] == 3 and top["runs"] == 3
    assert set(top["examples"]) == {first, second, third}
    assert top["first_seen"] <= top["last_seen"]
    # Tawbah's own normalisation, not a copy: what varies between the failures is gone.
    assert top["message"] == tawbah.normalize_error(TIMED_OUT.format(n=1)).splitlines()[0]
    assert [c["count"] for c in cohorts] == sorted((c["count"] for c in cohorts), reverse=True)
    pandas = next(c for c in cohorts if c["tool"] == "workspace_run")
    assert pandas["error_class"] == "ModuleNotFoundError" and pandas["count"] == 1
    assert found["runs"] == 4  # the runs read: the clean one is not a failure


def test_run_level_failures_and_verdicts_are_their_own_kinds():
    failed = run([timed_out(5)], status="failed", answer="Budget exhausted for today")
    cut = run([("web_search", {"query": "a"}, {"results": []})], status="interrupted")
    judged = run([("web_search", {"query": "b"}, {"results": []})], answer="Wrong city.")
    katib.judge(OWNER, judged, "flawed", "it answered for Lahore", OWNER)
    run([("web_search", {"query": "c"}, {"results": []})], status="stopped")  # a person stopped it
    cohorts = asnaf().of_person(OWNER, days=7)["cohorts"]
    by_kind = {c["kind"]: c for c in cohorts}
    assert by_kind["run_failed"]["tool"] == "http_get"  # the last call that failed
    assert by_kind["run_failed"]["examples"] == [failed]
    assert by_kind["run_interrupted"]["tool"] == "web_search"  # the last call it made
    assert by_kind["run_interrupted"]["examples"] == [cut]
    assert by_kind["flawed"]["examples"] == [judged]
    assert "stopped" not in {c["kind"] for c in cohorts}
    assert "Lahore" not in str(cohorts)  # a person's note is never a key


def test_the_family_splits_cohorts_and_the_window_and_owner_bound_them(data):
    for family in ("web_search", "web_search", "compute"):
        run([timed_out(7)], family=family)
    run([timed_out(8)], owner="bob")
    old = run([timed_out(9)])
    with katib._connect(OWNER) as conn:
        conn.execute("UPDATE runs SET started = ? WHERE id = ?", (time.time() - 40 * 86400, old))
    cohorts = asnaf().of_person(OWNER, days=30)["cohorts"]
    assert [(c["family"], c["count"]) for c in cohorts] == [("web_search", 2), ("compute", 1)]
    assert old not in str(cohorts)  # outside the window
    assert all(c["count"] < 4 for c in cohorts)  # bob's run is his alone


def test_at_most_five_examples_and_a_changed_record_is_counted_apart(data):
    made = [run([timed_out(n)]) for n in range(7)]
    with katib._connect(OWNER) as conn:
        conn.execute(
            "UPDATE steps SET data = replace(data, 'timed out', 'was fine') "
            "WHERE run = ? AND kind = 'tool'",
            (made[0],),
        )
    found = asnaf().of_person(OWNER, days=7)
    [cohort] = found["cohorts"]
    assert cohort["count"] == 6 and len(cohort["examples"]) == 5
    assert made[0] not in cohort["examples"] and found["changed"] == 1


def test_a_window_with_more_failed_runs_than_are_read_says_so(data, monkeypatch):
    monkeypatch.setattr(asnaf(), "RUNS", 3)
    for n in range(2):
        run([timed_out(n)])
    found = asnaf().of_person(OWNER, days=7)
    assert found["runs"] == 2 and found["truncated"] is False
    for n in range(3):
        run([timed_out(n)])
    found = asnaf().of_person(OWNER, days=7)
    assert found["runs"] == 3 and found["truncated"] is True
    assert sum(c["count"] for c in found["cohorts"]) == 3


def test_evidence_carries_each_examples_covered_steps():
    secret = "ghp_" + "Ab1" * 12
    run([("http_get", {"url": "https://x", "headers": {"Authorization": f"token {secret}"}},
          {"error": "Unauthorized: bad credentials"})])  # fmt: skip
    [cohort] = asnaf().of_person(OWNER, days=7, evidence=True)["cohorts"]
    [example] = cohort["evidence"]
    assert example["request"] == "fetch the items" and example["steps"][0]["tool"] == "http_get"
    assert secret not in str(example)  # Satr covered it when it was recorded
    assert "evidence" not in asnaf().of_person(OWNER, days=7)["cohorts"][0]


# ── an AGI-test run ──────────────────────────────────────────────────────


def agi_run():
    span = {"op": "execute_tool", "name": "web_search",
            "attributes": {"ok": False, "result": "{'error': 'HTTP 503 from search, try 2'}"}}  # fmt: skip
    rows = [
        {"task_id": "nisab", "block": "knowledge", "arm": "mizan", "attempt": 1, "pass": False,
         "detail": "missing: 85"},
        {"task_id": "nisab", "block": "knowledge", "arm": "mizan", "attempt": 2, "pass": False,
         "detail": "missing: 85"},
        {"task_id": "nisab", "block": "knowledge", "arm": "base", "attempt": 1, "pass": False,
         "detail": "missing: 85"},
        {"task_id": "dates", "block": "time", "arm": "mizan", "attempt": 1, "pass": False,
         "error": "TimeoutError", "detail": "no answer"},
        {"task_id": "fix-bug", "block": "agentic", "arm": "mizan", "attempt": 1, "pass": False,
         "detail": "tests pass"},
        {"task_id": "sum", "block": "math", "arm": "mizan", "attempt": 1, "pass": True},
    ]  # fmt: skip
    compare = {"mizan": {"spans": [span]}, "checks": {"intent": "web_search"}}
    attempts = [
        {"task_id": "nisab", "attempt": 1, "compare": compare},
        {"task_id": "nisab", "attempt": 2, "compare": compare},
        {"task_id": "dates", "attempt": 1, "compare": None},
        {"task_id": "fix-bug", "attempt": 1, "compare": {"agentic": {"mizan": {"calls": [
            {"name": "workspace_edit", "ok": True, "error": None},
            {"name": "workspace_run", "ok": False, "error": "AssertionError: 3 != 4"},
        ]}}}},
        {"task_id": "sum", "attempt": 1, "compare": compare},
    ]  # fmt: skip
    return {"id": "a" * 32, "created_at": 1_764_000_000.0, "status": "complete",
            "result": {"results": rows, "attempts": attempts}}  # fmt: skip


def test_an_agi_runs_failed_rows_form_cohorts_of_mizans_arm():
    found = asnaf().of_imtihan(agi_run())
    cohorts = found["cohorts"]
    top = cohorts[0]
    assert (top["kind"], top["tool"], top["family"], top["count"]) == (
        "task_failed", "web_search", "web_search", 2
    )  # fmt: skip
    assert top["examples"] == ["nisab#1", "nisab#2"] and top["error_class"] == "error"
    assert top["first_seen"] == top["last_seen"] == 1_764_000_000.0
    by_task = {c["examples"][0].split("#")[0]: c for c in cohorts}
    assert by_task["dates"]["kind"] == "task_error" and by_task["dates"]["error_class"] == (
        "TimeoutError"
    )
    assert by_task["fix-bug"]["tool"] == "workspace_run"
    assert by_task["fix-bug"]["error_class"] == "AssertionError"
    assert "sum" not in by_task and sum(c["count"] for c in cohorts) == 4  # base arm left out


# ── the routes ───────────────────────────────────────────────────────────


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-secret")
    from api import main

    return main, TestClient(main.app, raise_server_exceptions=False)


def person(main, name, roles=("user",)):
    import uuid

    made = main.auth.create_user(f"{name}-{uuid.uuid4().hex[:8]}", "pw", roles=list(roles))
    return made, {"Authorization": f"Bearer {main.auth.create_token(made)}"}


def test_the_cohort_routes(api, monkeypatch):
    main, client = api
    member, as_member = person(main, "cohort-member")
    admin, as_admin = person(main, "cohort-admin", ("admin",))
    run([timed_out(1)], owner=member.id)
    run([timed_out(2)], owner=admin.id)
    mine = client.get("/api/runs/cohorts?days=7", headers=as_member)
    assert mine.status_code == 200, mine.text  # not read as a run id
    [cohort] = mine.json()["cohorts"]
    assert cohort["tool"] == "http_get" and cohort["count"] == 1
    assert client.get("/api/runs/cohorts?days=0", headers=as_member).status_code == 422

    from imtihan import runner

    async def get(run_id):
        return agi_run() if run_id == "a" * 32 else None

    monkeypatch.setattr(runner, "get", get)
    path = f"/api/imtihan/runs/{'a' * 32}/cohorts"
    assert client.get(path, headers=as_member).status_code == 403
    shown = client.get(path, headers=as_admin)
    assert shown.status_code == 200 and shown.json()["cohorts"][0]["count"] == 2
    missing = client.get(f"/api/imtihan/runs/{'b' * 32}/cohorts", headers=as_admin)
    assert missing.status_code == 404
