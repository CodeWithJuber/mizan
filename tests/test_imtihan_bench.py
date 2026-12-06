"""Imtihan benchmark basics: repeats up to 5, pass@k next to pass^k, the frozen lite
set, the harness fingerprint, and the slow / partial / corrupt tool faults."""

import asyncio
import hashlib
import json
from math import comb

import pytest

from imtihan import agentic, lite, report, runner
from security.sakk import canonical
from tadbir import trace

# ── pass@k ───────────────────────────────────────────────────────────────


def test_pass_at_k_is_the_unbiased_estimator():
    assert report.pass_at_k(5, 2, 1) == pytest.approx(0.4)
    assert report.pass_at_k(5, 2, 2) == pytest.approx(1 - comb(3, 2) / comb(5, 2))
    assert report.pass_at_k(5, 2, 4) == 1.0  # n − c < k: some draw of 4 must pass
    assert report.pass_at_k(3, 0, 2) == 0.0  # c = 0
    assert report.pass_at_k(3, 3, 3) == 1.0  # c = n
    assert report.pass_at_k(2, 1, 3) is None  # n < k: not estimable
    assert report.pass_at_k(0, 0, 1) is None
    assert report.pass_at_k(4, 1, 0) is None


def _rows(passes: dict[str, list[bool]], arm: str = "mizan") -> list[dict]:
    return [
        {"task_id": task, "block": "exactness", "arm": arm, "attempt": n, "pass": ok}
        for task, outcomes in passes.items()
        for n, ok in enumerate(outcomes, 1)
    ]


def test_each_block_and_the_index_report_pass_at_k_beside_pass_hat_k():
    tasks = [{"id": "a", "block": "exactness"}, {"id": "b", "block": "exactness"}]
    rows = _rows({"a": [True, False, False], "b": [False, False, False]})
    rows += _rows({"a": [True, True, True], "b": [True, False, True]}, arm="base")
    found = report.summarize(rows, tasks)
    mizan = found["blocks"]["exactness"]["mizan"]
    assert mizan["pass_at_k"] == {"1": round((1 / 3 + 0) / 2, 3), "2": round((2 / 3) / 2, 3),
                                  "3": 0.5}  # fmt: skip
    assert mizan["pass_all"] == 0.0  # pass^k: no task passed on every attempt
    assert found["blocks"]["exactness"]["base"]["pass_at_k"]["3"] == 1.0
    assert found["index"]["mizan"]["pass_at_k"]["3"] == 0.5
    text = report.markdown(found)
    assert "pass@1" in text and "pass@3" in text and "pass^3" in text


def test_an_errored_attempt_is_not_a_draw():
    tasks = [{"id": "a", "block": "exactness"}]
    rows = _rows({"a": [True, False]})
    rows.append({"task_id": "a", "block": "exactness", "arm": "mizan", "attempt": 3,
                 "pass": False, "error": "Timeout"})  # fmt: skip
    mizan = report.summarize(rows, tasks)["blocks"]["exactness"]["mizan"]
    assert set(mizan["pass_at_k"]) == {"1", "2"}


# ── repeats, fingerprint and lite through the runner ─────────────────────


class Stub:
    ai_model = "fixture-model"
    name = "Stub"
    config = {"settings": {"orchestration": "mizan", "effort": "low"}}


@pytest.fixture
def quick(monkeypatch, tmp_path):
    """run_task answered at once: MIZAN passes every other attempt."""
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))

    async def run_task(agent, task, attempt, authentic):
        rows = [
            {
                "task_id": task["id"],
                "block": task["block"],
                "arm": arm,
                "attempt": attempt,
                "pass": arm == "mizan" and attempt % 2 == 1,
            }  # fmt: skip
            for arm in ("base", "mizan")
        ]
        return {"rows": rows, "compare": {}}

    async def authentic_text(spec):
        return None

    monkeypatch.setattr(runner, "run_task", run_task)
    monkeypatch.setattr(runner, "authentic_text", authentic_text)
    return tmp_path


async def test_a_run_takes_up_to_five_repeats(quick):
    assert runner.MAX_REPEATS == 5
    result = await runner.run_suite(Stub(), owner="tester", blocks=["exactness"], repeats=9)
    assert result["repeats"] == 5
    entry = result["report"]["blocks"]["exactness"]["mizan"]
    assert set(entry["pass_at_k"]) == {"1", "2", "3", "4", "5"}
    assert entry["pass_at_k"]["5"] == 1.0 and entry["pass_all"] == 0.0


def test_the_api_accepts_five_repeats_and_no_more():
    from pydantic import ValidationError

    from api.main import ImtihanRunRequest

    assert ImtihanRunRequest(repeats=5).repeats == 5
    with pytest.raises(ValidationError):
        ImtihanRunRequest(repeats=6)
    assert ImtihanRunRequest(lite=True).lite is True


async def test_every_run_carries_its_harness_fingerprint(quick, monkeypatch):
    result = await runner.run_suite(Stub(), owner="tester", blocks=["exactness"])
    found = result["fingerprint"]
    assert found["orchestration"] == "mizan" and found["effort"] == "low"  # the agent's own
    assert set(found["harness"]) == set(runner.harness.SETTINGS)
    assert "tasks/exactness.jsonl" in found["task_files"] and found["lite"] is False
    assert "agentic/tasks.jsonl" in found["task_files"]
    body = {key: value for key, value in found.items() if key != "digest"}
    assert found["digest"] == hashlib.sha256(canonical(body)).hexdigest()
    assert found["commit"] is None or len(found["commit"]) == 40
    assert result["report"]["fingerprint"] == found["digest"]
    assert found["digest"][:12] in report.markdown(result["report"])

    monkeypatch.setenv("MIZAN_EDIT_LOOP", "off")
    again = await runner.run_suite(Stub(), owner="tester", blocks=["exactness"])
    assert again["fingerprint"]["harness"]["MIZAN_EDIT_LOOP"] is False
    assert again["fingerprint"]["digest"] != found["digest"]


async def test_the_history_shows_the_fingerprint(quick):
    run = runner.start(Stub(), owner="tester", blocks=["exactness"], repeats=1)
    await _finished(run["id"])
    listed = await runner.runs()
    stored = next(item for item in listed if item["id"] == run["id"])
    assert len(stored["fingerprint"]) == 64 and stored["lite"] is False
    assert runner._summary(runner._load(run["id"]))["fingerprint"] == stored["fingerprint"]


async def _finished(run_id: str) -> None:
    job = runner._JOBS[run_id]
    await job["task"]
    assert job["status"] == "complete", job.get("error")


# ── the frozen lite set ──────────────────────────────────────────────────


def test_the_frozen_lite_set_matches_the_repository():
    frozen = lite.frozen()
    assert 25 <= len(frozen["tasks"]) <= 35
    blocks = {entry["block"] for entry in frozen["tasks"]}
    assert len(blocks) >= 20  # spread across blocks, not one
    tasks = lite.check(runner.load_tasks())
    assert [task["id"] for task in tasks] == [entry["id"] for entry in frozen["tasks"]]


def test_the_selection_is_seeded_and_stratified():
    pool = lite.candidates()
    chosen = lite.select(pool)
    assert chosen == lite.select(list(reversed(pool)))  # order of reading does not matter
    assert len(chosen) == lite.SIZE
    assert {task["block"] for task in chosen} == {task["block"] for task in pool}


def test_lite_candidates_leave_out_local_and_downloaded_tasks(monkeypatch, tmp_path):
    local = tmp_path / "tasks"
    local.mkdir()
    for path in runner.TASKS_DIR.glob("*.jsonl"):
        (local / path.name).write_text(path.read_text("utf-8"), "utf-8")
    extra = {"block": "ibrah", "id": "ibrah-local-1", "faculty": "learning", "prompt": "x",
             "score": {"kind": "contains", "any": ["y"]}}  # fmt: skip
    (local / "ibrah.jsonl").write_text(json.dumps(extra) + "\n", "utf-8")
    kept = tmp_path / "data" / "imtihan" / "ibrah.jsonl"  # where new Ibrah tasks are written
    kept.parent.mkdir(parents=True)
    kept.write_text(json.dumps({**extra, "id": "ibrah-kept-1"}) + "\n", "utf-8")
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(runner, "TASKS_DIR", local)
    monkeypatch.setattr(
        runner.locked_eval, "tasks", lambda: [{"id": "locked-1", "block": "locked_eval"}]
    )
    outside = {"ibrah-local-1", "ibrah-kept-1", "locked-1"}
    every = {task["id"] for task in runner.load_tasks()}
    assert outside <= every
    assert not outside & {task["id"] for task in lite.candidates()}


def test_a_changed_task_stops_a_lite_run_until_it_is_refrozen(monkeypatch, tmp_path):
    manifest = tmp_path / "lite.json"
    monkeypatch.setattr(lite, "PATH", manifest)
    tasks = runner.load_tasks()
    lite.freeze(tasks)
    chosen = lite.frozen()["tasks"][3]["id"]
    changed = [
        {**task, "prompt": str(task.get("prompt")) + " (edited)"} if task["id"] == chosen else task
        for task in tasks
    ]
    with pytest.raises(lite.LiteChanged) as refused:
        lite.check(changed)
    assert chosen in str(refused.value) and "changed" in str(refused.value)
    monkeypatch.setattr(runner, "_every_task", lambda: changed)
    with pytest.raises(lite.LiteChanged):
        runner.load_tasks(lite_set=True)
    gone = [task for task in tasks if task["id"] != chosen]
    with pytest.raises(lite.LiteChanged) as missing:
        lite.check(gone)
    assert chosen in str(missing.value) and "missing" in str(missing.value)

    lite.freeze(changed)  # refrozen: the same ids, the new content
    assert [t["id"] for t in lite.check(changed)] == [e["id"] for e in lite.frozen()["tasks"]]
    assert chosen in {e["id"] for e in lite.frozen()["tasks"]}


def test_a_task_digest_is_sha256_of_its_canonical_json():
    task = {"id": "x", "block": "exactness", "prompt": "2+2", "score": {"kind": "number"}}
    reordered = dict(reversed(list(task.items())))
    assert lite.digest(task) == lite.digest(reordered)
    assert lite.digest(task) == hashlib.sha256(canonical(task)).hexdigest()


async def test_a_lite_run_runs_the_frozen_tasks_and_says_so(quick, monkeypatch):
    frozen = [entry["id"] for entry in lite.frozen()["tasks"]]
    seen = []
    real = runner.run_task

    async def counted(agent, task, attempt, authentic):
        seen.append(task["id"])
        return await real(agent, task, attempt, authentic)

    monkeypatch.setattr(runner, "run_task", counted)

    async def other(agent, task, attempt, owner):
        seen.append(task["id"])
        return {"rows": [], "compare": {}}

    monkeypatch.setattr(runner.agentic, "run_task", other)
    monkeypatch.setattr(runner.games, "run_task", other)
    result = await runner.run_suite(Stub(), owner="tester", lite_set=True)
    assert sorted(seen) == sorted(frozen)
    assert result["lite"] is True and result["fingerprint"]["lite"] is True


async def test_the_api_refuses_a_lite_run_naming_the_changed_task(monkeypatch):
    import httpx

    monkeypatch.setenv("SECRET_KEY", "test-secret")
    from api import main

    real = runner.load_tasks

    def changed(blocks=None, *, lite_set=False):
        if lite_set:
            raise lite.LiteChanged("Lite task arc-1 changed since the set was frozen")
        return real(blocks)

    monkeypatch.setattr(runner, "load_tasks", changed)
    monkeypatch.setitem(main.active_agents, "fixture", Stub())
    admin = main.auth.create_token(main.auth.create_user("liteadmin", "pw", roles=["admin"]))
    transport = httpx.ASGITransport(app=main.app)
    headers = {"Authorization": f"Bearer {admin}"}
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        offered = (await client.get("/api/imtihan/tasks", headers=headers)).json()
        refused = await client.post(
            "/api/imtihan/run", json={"lite": True, "agent_id": "fixture"}, headers=headers
        )
    # The page offers the lite set with its frozen ids (the cost estimate counts them).
    assert offered["lite"] == [entry["id"] for entry in lite.frozen()["tasks"]]
    assert refused.status_code == 409 and "arc-1" in refused.text


def test_the_cli_freezes_the_lite_set(monkeypatch, tmp_path, capsys):
    from imtihan.__main__ import main

    manifest = tmp_path / "lite.json"
    monkeypatch.setattr(lite, "PATH", manifest)
    assert main(["--freeze-lite"]) == 0
    assert len(json.loads(manifest.read_text())["tasks"]) == lite.SIZE
    assert "froze" in capsys.readouterr().out.lower()


# ── slow, partial and corrupt faults ─────────────────────────────────────


def test_a_slow_fault_waits_a_bounded_time_then_clears(monkeypatch):
    waited = []

    async def sleep(seconds):
        waited.append(seconds)

    monkeypatch.setattr(trace.asyncio, "sleep", sleep)

    async def main():
        with trace.bind_faults({"workspace_run": {"kind": "slow", "seconds": 60, "times": 1}}):
            assert trace.injected_fault("workspace_run") is None  # not a failure
            await trace.slowed("workspace_run")
            await trace.slowed("workspace_run")
            await trace.slowed("web_search")

    asyncio.run(main())
    assert waited == [trace.MAX_SLOW_SECONDS]


def test_a_partial_fault_keeps_the_first_half_of_the_payload():
    result = {"path": "ledger.txt", "content": "".join(f"{n}\n" for n in range(10))}

    async def main():
        with trace.bind_faults({"workspace_read": {"kind": "partial", "times": 1}}):
            first = trace.degraded("workspace_read", result)
            second = trace.degraded("workspace_read", result)
        return first, second

    first, second = asyncio.run(main())
    assert first["path"] == "ledger.txt"  # only the payload is cut
    assert first["content"] == result["content"][:10] and second == result


def test_a_corrupt_fault_garbles_the_payload_deterministically():
    result = {"stdout": "1048576\n", "stderr": "", "exit_code": 0}

    async def main():
        with trace.bind_faults({"workspace_run": {"kind": "corrupt"}}):
            return trace.degraded("workspace_run", result), trace.degraded("workspace_run", result)

    first, second = asyncio.run(main())
    assert first == second and first["exit_code"] == 0
    assert first["stdout"] == "1�4�5�6�" and "1048576" not in json.dumps(first)
    assert result["stdout"] == "1048576\n"  # the tool's own result is not changed in place


def test_a_fault_of_unknown_kind_is_refused():
    with pytest.raises(ValueError, match="hang"):
        with trace.bind_faults({"workspace_run": {"kind": "hang"}}):
            pass


async def test_degraded_results_reach_the_agent_through_the_safe_gate(monkeypatch, tmp_path):
    from agents.specialized import create_agent
    from security.izn import IznPermission

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    made = create_agent("general", izn=IznPermission())

    async def checked(name, params):
        return {"stdout": "abcdefgh", "exit_code": 0}

    monkeypatch.setattr(made, "_execute_tool_checked", checked)
    with trace.bind_faults({"workspace_run": {"kind": "partial", "times": 1}}):
        cut = await made._execute_tool_safe("workspace_run", {"command": "x"})
        whole = await made._execute_tool_safe("workspace_run", {"command": "x"})
    assert cut["stdout"] == "abcd" and whole["stdout"] == "abcdefgh"


def test_every_declared_fault_has_a_known_kind_and_the_new_kinds_are_tested():
    kinds = set()
    for task in runner.load_tasks():
        for spec in (task.get("faults") or task.get("fault") or {}).values():
            kind = spec.get("kind", "fail")
            assert kind in trace.FAULT_KINDS, task["id"]
            kinds.add(kind)
            if kind == "slow":
                assert float(spec.get("seconds", 0)) <= trace.MAX_SLOW_SECONDS
    assert kinds == set(trace.FAULT_KINDS)
    recovery = {task["id"] for task in agentic.load() if task["block"] == "agent_recovery"}
    assert {"agent-recover-slow", "agent-recover-partial", "agent-recover-corrupt"} <= recovery
