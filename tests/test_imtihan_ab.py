"""Harness A/B (docs/imtihan.md, Harness A/B test): one model, two harness profiles,
the MIZAN arm only, each task under both, paired per task and decided by
``core.adaptive.paired_e_value`` at e ≥ 2/α (α = 0.05 split over both directions)."""

import asyncio
import hashlib
import os

import httpx
import pytest

from agents import harness, harness_profiles
from core.adaptive import paired_e_value
from imtihan import ab, agentic, report, runner
from imtihan.games import play as games
from security.auth import current_user_id
from security.sakk import canonical
from tests.test_imtihan_bench import Stub


def profile(name, **fields):
    return harness_profiles.Profile(name=name, match="vendor-model-*", **fields)


SLOW = profile("slow", harness={harness.PRECOMPLETION: False})
FAST = profile("fast", harness={harness.PRECOMPLETION: True}, effort="low")


@pytest.fixture
def lab(monkeypatch, tmp_path):
    """Every task answered at once by a stub that passes when PreCompletion is on in
    the profile it runs under, and records what it saw."""
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv(harness.PRECOMPLETION, "off")
    monkeypatch.setattr(runner, "_commit", lambda: None)
    harness_profiles.save([SLOW, FAST], "admin")
    seen: list[dict] = []
    failing: set[str] = set()

    def answer(task, attempt, arms):
        seen.append(
            {
                "task": task["id"],
                "attempt": attempt,
                "arms": tuple(arms),
                "profile": getattr(harness.active_profile(), "name", None),
                "owner": current_user_id(),
            }
        )
        passed = harness.enabled(harness.PRECOMPLETION)
        row = {
            "task_id": task["id"],
            "block": task["block"],
            "arm": "mizan",
            "attempt": attempt,
            "pass": passed and task["id"] not in failing,
            "input_tokens": 100,
            "output_tokens": 10 if passed else 20,
            "cost_usd": 0.01,
            "model_calls": 2,
        }
        return {"rows": [row], "compare": None}

    async def qa(agent, task, attempt, authentic, *, arms=report.ARMS):
        return answer(task, attempt, arms)

    async def other(agent, task, attempt, owner, *, arms=("base", "mizan")):
        return answer(task, attempt, arms)

    async def authentic_text(spec):
        return None

    monkeypatch.setattr(runner, "run_task", qa)
    monkeypatch.setattr(runner, "authentic_text", authentic_text)
    monkeypatch.setattr(agentic, "run_task", other)
    monkeypatch.setattr(games, "run_task", other)
    return {"seen": seen, "failing": failing}


# ── The decision ──────────────────────────────────────────────────────────


def test_the_threshold_is_two_over_alpha_split_both_ways():
    assert ab.ALPHA == 0.05 and ab.THRESHOLD == 40.0


@pytest.mark.parametrize(
    "b_wins, a_wins, decision",
    [
        (8, 0, "B better"),  # 2^8·2/9·(1 − 2^−9) ≈ 56.8
        (7, 0, "no difference shown"),  # ≈ 31.9: not yet
        (0, 8, "A better"),
        (5, 5, "no difference shown"),
        (0, 0, "no difference shown"),
        (20, 6, "no difference shown"),  # ≈ 21.5: mostly B, not yet enough
        (20, 4, "B better"),  # ≈ 126
    ],
)
def test_the_decision_reads_both_one_sided_e_values(b_wins, a_wins, decision):
    found = ab.decide(b_wins, a_wins)
    assert found["decision"] == decision
    assert found["e_b"] == paired_e_value(b_wins, a_wins)
    assert found["e_a"] == paired_e_value(a_wins, b_wins)
    assert found["threshold"] == 40.0


def test_a_profile_is_named_from_the_registry_or_current(lab):
    assert ab.resolve("current") is None
    assert ab.resolve("fast") == FAST
    with pytest.raises(ValueError, match="nope"):
        ab.resolve("nope")


# ── A run: every task under both profiles, MIZAN only, paired per task ────


async def test_each_task_runs_under_both_profiles_on_the_mizan_arm_only(lab):
    before = dict(os.environ)
    found = await ab.run_ab(Stub(), owner="tester", a="slow", b="fast", repeats=2)
    tasks = runner.load_tasks(lite_set=True)
    seen = lab["seen"]
    assert len(seen) == len(tasks) * 2 * 2  # tasks × repeats × two profiles
    assert {item["arms"] for item in seen} == {("mizan",)}
    assert {item["profile"] for item in seen} == {"slow", "fast"}
    for task in tasks:
        runs = [(item["profile"], item["attempt"]) for item in seen if item["task"] == task["id"]]
        assert sorted(runs) == [("fast", 1), ("fast", 2), ("slow", 1), ("slow", 2)]
    assert dict(os.environ) == before  # the server's settings were never touched
    assert harness.enabled(harness.PRECOMPLETION) is False

    assert found["decision"]["decision"] == "B better"
    assert found["pairs"] == {"b_wins": len(tasks), "a_wins": 0, "ties": 0}
    assert found["decision"]["e_b"] == paired_e_value(len(tasks), 0)
    a, b = found["arms"]["A"], found["arms"]["B"]
    assert (a["profile"], b["profile"]) == (
        {"name": "slow", "digest": harness_profiles.digest(SLOW)},
        {"name": "fast", "digest": harness_profiles.digest(FAST)},
    )
    attempts = len(tasks) * 2
    assert b["passed"] == attempts and a["passed"] == 0 and b["attempts"] == attempts
    assert b["interval"] == list(report.wilson(attempts, attempts))
    assert a["interval"] == list(report.wilson(0, attempts))
    assert b["pass_at_k"]["2"] == 1.0 and a["pass_at_k"]["1"] == 0.0
    assert b["input_tokens"] == 100 * attempts and b["output_tokens"] == 10 * attempts
    assert a["output_tokens"] == 20 * attempts and b["cost_usd"] == pytest.approx(0.01 * attempts)
    assert b["model_calls"] == 2 * attempts
    # Each arm's fingerprint was taken under its own profile.
    prints = found["fingerprint"]
    assert prints["A"]["profile"]["name"] == "slow" and prints["B"]["profile"]["name"] == "fast"
    assert prints["A"]["harness"][harness.PRECOMPLETION] is False
    assert prints["B"]["harness"][harness.PRECOMPLETION] is True
    assert prints["B"]["effort"] == "low" and prints["A"]["lite"] is True
    body = {"A": prints["A"]["digest"], "B": prints["B"]["digest"], "repeats": 2}
    assert prints["digest"] == hashlib.sha256(canonical(body)).hexdigest()
    assert all(row["arm"] == "mizan" and row["profile"] in "AB" for row in found["results"])


async def test_current_is_todays_global_settings_without_any_profile(lab, monkeypatch):
    monkeypatch.setenv(harness.PRECOMPLETION, "on")
    found = await ab.run_ab(Stub(), owner="tester", a="current", b="slow", blocks=["exactness"])
    assert {item["profile"] for item in lab["seen"]} == {None, "slow"}
    assert found["arms"]["A"]["profile"] == {"name": "current", "digest": None}
    assert found["fingerprint"]["A"]["profile"] is None
    # Six exactness tasks all one way: too few for e ≥ 40.
    assert found["pairs"]["a_wins"] == 6 and found["decision"]["decision"] == "no difference shown"


async def test_ties_and_errors_count_as_the_pairing_says(lab, monkeypatch):
    lab["failing"].update({"exact-1", "exact-2"})

    async def flaky(agent, task, attempt, authentic, *, arms=report.ARMS):
        if task["id"] == "exact-3":
            raise RuntimeError("provider down")
        passed = harness.enabled(harness.PRECOMPLETION) and task["id"] not in lab["failing"]
        row = {"task_id": task["id"], "block": task["block"], "arm": "mizan",
               "attempt": attempt, "pass": passed}  # fmt: skip
        return {"rows": [row], "compare": None}

    monkeypatch.setattr(runner, "run_task", flaky)
    found = await ab.run_ab(Stub(), owner="tester", a="slow", b="fast", blocks=["exactness"])
    # Two tasks fail under both (ties), one errors under both (a failure each: a tie).
    assert found["pairs"] == {"b_wins": 3, "a_wins": 0, "ties": 3}
    assert found["arms"]["B"]["errors"] == 1 and found["arms"]["A"]["errors"] == 1


# ── Background runs with history, an estimate first ───────────────────────


async def test_a_background_run_is_kept_in_the_history(lab):
    started = ab.start(Stub(), owner="tester", a="slow", b="fast", blocks=["exactness"], repeats=1)
    assert started["status"] == "running" and started["progress"]["total"] == 6 * 2
    with pytest.raises(RuntimeError, match="already"):
        ab.start(Stub(), owner="tester", a="slow", b="fast", blocks=["exactness"], repeats=1)
    await ab._JOBS[started["id"]]["task"]
    listed = await ab.runs()
    entry = next(item for item in listed if item["id"] == started["id"])
    assert entry["status"] == "complete" and entry["decision"] == "no difference shown"
    assert entry["a"] == {"name": "slow", "digest": harness_profiles.digest(SLOW)}
    detail = await ab.get(started["id"])
    assert detail["result"]["pairs"]["b_wins"] == 6
    ab._JOBS.clear()
    assert (await ab.get(started["id"]))["result"]["decision"]["decision"] == "no difference shown"


async def test_the_estimate_counts_runs_and_prices_them_from_the_last_run(lab, monkeypatch):
    found = await ab.estimate(blocks=["exactness"], repeats=3)
    assert found["tasks"] == 6 and found["runs"] == 6 * 3 * 2
    assert found["cost_usd"] is None and found["basis"] is None
    last = {"report": {"cost": {"mizan": {"cost_usd": 0.5, "model_calls": 40}}},
            "results": [{"arm": "mizan"}] * 10 + [{"arm": "base"}] * 10}  # fmt: skip
    monkeypatch.setattr(ab, "_last_run", lambda: last)
    priced = await ab.estimate(blocks=None, repeats=1)
    assert priced["tasks"] == 30 and priced["lite"] is True
    assert priced["cost_usd"] == pytest.approx(0.05 * 60)
    assert priced["model_calls"] == 4 * 60 and priced["basis"] == "the latest AGI-test run"


# ── Routes (administrators) and the command line ──────────────────────────


@pytest.fixture
async def client(lab, monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-secret")
    from api import main

    monkeypatch.setitem(main.active_agents, "fixture", Stub())
    user = main.auth.create_user("abadmin", "pw", roles=["admin"])
    admin = main.auth.create_token(user)
    other = main.auth.create_token(main.auth.create_user("abuser", "pw", roles=["user"]))
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http, {"Authorization": f"Bearer {admin}"}, {"Authorization": f"Bearer {other}"}
    ab._JOBS.clear()


async def test_an_administrator_estimates_starts_and_reads_an_ab_run(client, lab):
    http, admin, _user = client
    estimate = await http.get(
        "/api/imtihan/ab/estimate",
        params={"a": "slow", "b": "fast", "blocks": "exactness", "repeats": 2},
        headers=admin,
    )
    assert estimate.status_code == 200 and estimate.json()["runs"] == 6 * 2 * 2
    body = {"a": "slow", "b": "fast", "blocks": ["exactness"], "repeats": 2, "agent_id": "fixture"}
    started = await http.post("/api/imtihan/ab", json=body, headers=admin)
    assert started.status_code == 200, started.text
    run_id = started.json()["id"]
    await ab._JOBS[run_id]["task"]
    # The job's model calls are the administrator's: Iqtisad charges whoever is bound.
    owners = {item["owner"] for item in lab["seen"]}
    assert len(owners) == 1 and owners != {None}
    listed = await http.get("/api/imtihan/ab/runs", headers=admin)
    assert [item["id"] for item in listed.json()["runs"]] == [run_id]
    detail = await http.get(f"/api/imtihan/ab/runs/{run_id}", headers=admin)
    assert detail.json()["result"]["pairs"]["b_wins"] == 6
    assert (await http.get("/api/imtihan/ab/runs/nope", headers=admin)).status_code == 404


async def test_bad_requests_are_refused(client):
    http, admin, user = client
    unknown = await http.post("/api/imtihan/ab", json={"a": "current", "b": "nope"}, headers=admin)
    assert unknown.status_code == 422 and "nope" in unknown.text
    assert (
        await http.post("/api/imtihan/ab", json={"a": "a", "b": "b", "repeats": 6}, headers=admin)
    ).status_code == 422
    blocks = {"a": "current", "b": "fast", "blocks": ["nonsense"]}
    assert (await http.post("/api/imtihan/ab", json=blocks, headers=admin)).status_code == 400
    assert (await http.post("/api/imtihan/ab", json=blocks, headers=user)).status_code == 403
    assert (await http.get("/api/imtihan/ab/runs", headers=user)).status_code == 403


def test_the_command_line_runs_an_ab_test(lab, monkeypatch, capsys):
    import imtihan.__main__ as cli

    agent = Stub()
    agent.ai_client = object()
    monkeypatch.setattr(cli, "create_agent", lambda *args, **kwargs: agent)
    assert cli.main(["--ab", "slow", "fast", "--blocks", "exactness"]) == 0
    printed = capsys.readouterr().out
    assert "Harness A/B" in printed and "no difference shown" in printed
    assert "slow" in printed and "fast" in printed


async def test_runner_tasks_can_run_the_mizan_arm_alone(monkeypatch):
    from tadbir import muqabala

    called = []

    async def mizan_arm(agent, prompt, context):
        called.append("mizan")
        return {"text": "4", "usage": {"input_tokens": 5}, "model_calls": 1}

    async def base_arm(*args, **kwargs):
        called.append("base")
        return {"text": "4"}

    monkeypatch.setattr(muqabala, "mizan_arm", mizan_arm)
    monkeypatch.setattr(muqabala, "base_arm", base_arm)
    task = next(t for t in runner.load_tasks(["exactness"]))
    found = await runner.run_task(Stub(), task, 1, None, arms=("mizan",))
    await asyncio.sleep(0)
    assert called == ["mizan"] and [row["arm"] for row in found["rows"]] == ["mizan"]


async def test_slow_task_loading_never_stalls_other_requests(client, monkeypatch):
    # Loading tasks may download the locked eval (a blocking call): the AGI test's
    # price and task list once held every other request behind it (#119).
    import asyncio
    import time

    from imtihan import runner

    http, admin, _user = client
    real = runner.load_tasks

    def slow(*args, **kwargs):
        time.sleep(0.8)
        return real(*args, **kwargs)

    monkeypatch.setattr(runner, "load_tasks", slow)

    began = time.perf_counter()

    async def done_at(path: str) -> float:
        response = await http.get(path, headers=admin)
        assert response.status_code == 200, response.text
        return time.perf_counter() - began

    async def quick_after_a_moment() -> float:
        await asyncio.sleep(0.1)  # the slow requests are already loading
        return await done_at("/api/imtihan/ab/runs")

    _price, _tasks, quick = await asyncio.gather(
        done_at("/api/imtihan/ab/estimate?repeats=1"),
        done_at("/api/imtihan/tasks"),
        quick_after_a_moment(),
    )
    assert quick < 0.6, f"a quick request finished {quick:.2f}s after the slow ones began"
