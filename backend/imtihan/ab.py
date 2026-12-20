"""Harness A/B: one model, two harness profiles, MIZAN's arm only (docs/imtihan.md).

Each task of the lite set (or of the chosen blocks) runs ``repeats`` times under
profile A and as often under profile B (``harness.bind_profile``: a saved profile by
name, or ``current`` for today's global settings), interleaved, in one process and
without touching the server's settings. The base model is not asked: both arms are
MIZAN, so only the harness differs.

Pairs are tasks. A task's outcome under a profile is its share of passed attempts (an
attempt that ended in an error counts as failed: a harness that times out is worse);
B wins a task when its share is higher, A when lower, and equal shares are ties. Over
the tasks that differ, ``core.adaptive.paired_e_value`` gives the evidence that B is
better (and, read the other way, that A is): if the two profiles were the same, each
differing task would go either way with probability ½, and the e-value is a test
supermartingale under "not better". Two one-sided tests share α = 0.05, so either
direction is claimed only at e ≥ 2/α = 40, and the chance of claiming a difference
between two equal profiles is at most 5%. Below that: no difference shown.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from agents import harness, harness_profiles
from core.adaptive import paired_e_value
from security.approvals import ApprovalContext, bind_approvals
from tadbir.waqt import bind_timezone

from . import agentic, report, runner
from .games import play as games

logger = logging.getLogger("mizan.imtihan")

ALPHA = 0.05
THRESHOLD = 2 / ALPHA  # α split over "B better" and "A better"
LABELS = ("A", "B")
_JOBS: dict[str, dict] = {}


def resolve(name: str) -> harness_profiles.Profile | None:
    """A saved profile by name, or None for ``current`` (today's global settings)."""
    if name == harness_profiles.CURRENT:
        return None
    for profile in harness_profiles.load().profiles:
        if profile.name == name:
            return profile
    raise ValueError(f"No harness profile named {name!r}")


def label(profile: harness_profiles.Profile | None) -> dict:
    if profile is None:
        return {"name": harness_profiles.CURRENT, "digest": None}
    return {"name": profile.name, "digest": harness_profiles.digest(profile)}


def decide(b_wins: int, a_wins: int) -> dict:
    """The two one-sided e-values over the tasks that differed, and what they show."""
    e_b, e_a = paired_e_value(b_wins, a_wins), paired_e_value(a_wins, b_wins)
    if e_b >= THRESHOLD:
        decision = "B better"
    elif e_a >= THRESHOLD:
        decision = "A better"
    else:
        decision = "no difference shown"
    return {"decision": decision, "e_b": e_b, "e_a": e_a, "threshold": THRESHOLD, "alpha": ALPHA}


def _pairs(results: list[dict], tasks: list[dict]) -> dict:
    shares: dict[tuple[str, str], list[int]] = {}
    for row in results:
        counted = shares.setdefault((row["task_id"], row["profile"]), [0, 0])
        counted[0] += 1 if row.get("pass") and not row.get("error") else 0
        counted[1] += 1
    found = {"b_wins": 0, "a_wins": 0, "ties": 0}
    for task in tasks:
        a = shares.get((task["id"], "A"), [0, 0])
        b = shares.get((task["id"], "B"), [0, 0])
        rate_a = a[0] / a[1] if a[1] else 0.0
        rate_b = b[0] / b[1] if b[1] else 0.0
        key = "b_wins" if rate_b > rate_a else "a_wins" if rate_a > rate_b else "ties"
        found[key] += 1
    return found


def _arm(rows: list[dict], profile: dict) -> dict:
    attempts = len(rows)
    passed = sum(1 for row in rows if row.get("pass") and not row.get("error"))
    costs = [float(row["cost_usd"]) for row in rows if row.get("cost_usd") is not None]
    return {
        "profile": profile,
        "attempts": attempts,
        "passed": passed,
        "rate": round(passed / attempts, 3) if attempts else None,
        "interval": list(report.wilson(passed, attempts)),
        "errors": sum(1 for row in rows if row.get("error")),
        "pass_at_k": report._pass_at(report._attempts(rows)),
        "input_tokens": sum(int(row.get("input_tokens") or 0) for row in rows),
        "output_tokens": sum(int(row.get("output_tokens") or 0) for row in rows),
        "cost_usd": round(sum(costs), 6) if costs else None,
        "model_calls": sum(int(row.get("model_calls") or 0) for row in rows),
    }


async def _one(agent: Any, task: dict, attempt: int, owner: str, source: str | None) -> dict:
    mizan = ("mizan",)
    if agentic.is_agentic(task):
        return await agentic.run_task(agent, task, attempt, owner, arms=mizan)
    if games.is_game(task):
        return await games.run_task(agent, task, attempt, owner, arms=mizan)
    return await runner.run_task(agent, task, attempt, source, arms=mizan)


def _tasks(blocks: list[str] | None) -> tuple[list[dict], bool]:
    """The chosen blocks' tasks, or the frozen lite set when none are chosen."""
    lite_set = not blocks
    return runner.load_tasks(blocks or None, lite_set=lite_set), lite_set


async def run_ab(
    agent: Any,
    *,
    owner: str,
    a: str,
    b: str,
    blocks: list[str] | None = None,
    repeats: int = 1,
    progress: Callable[[int, int, str], Awaitable[None] | None] | None = None,
) -> dict:
    profiles = {"A": resolve(a), "B": resolve(b)}
    tasks, lite_set = _tasks(blocks)
    repeats = max(1, min(runner.MAX_REPEATS, int(repeats)))
    prints: dict[str, Any] = {}
    for name in LABELS:
        token = harness.bind_profile(profiles[name])
        try:
            prints[name] = await runner.fingerprint(agent, tasks, lite_set)
        finally:
            harness.reset_profile(token)
    from security.sakk import canonical

    both = {"A": prints["A"]["digest"], "B": prints["B"]["digest"], "repeats": repeats}
    prints["digest"] = hashlib.sha256(canonical(both)).hexdigest()
    sources = {
        task["id"]: await runner.authentic_text(task["score"])
        for task in tasks
        if task.get("score", {}).get("kind") == "quote"
    }
    # Interleaved: each attempt of a task under A, then under B, so drift over the run
    # (a provider slowing down, a cache warming) falls on both arms alike.
    jobs = [
        (attempt, task, name)
        for attempt in range(1, repeats + 1)
        for task in tasks
        for name in LABELS
    ]
    outcomes: list[list[dict]] = [[] for _ in jobs]
    done = 0
    gate = asyncio.Semaphore(runner.concurrency())

    async def one(number: int, attempt: int, task: dict, name: str) -> None:
        nonlocal done
        async with gate:
            token = harness.bind_profile(profiles[name])
            try:
                outcome = await _one(agent, task, attempt, owner, sources.get(task["id"]))
                rows = [row for row in outcome["rows"] if row.get("arm") == "mizan"]
            except Exception as exc:  # noqa: BLE001 - one task never stops the test
                logger.warning("Harness A/B task %s failed: %s", task["id"], exc)
                rows = [
                    {
                        "task_id": task["id"],
                        "block": task["block"],
                        "arm": "mizan",
                        "attempt": attempt,
                        "pass": False,
                        "error": type(exc).__name__,
                    }
                ]
            finally:
                harness.reset_profile(token)
        outcomes[number] = [{**row, "profile": name} for row in rows]
        done += 1
        if progress is not None:
            maybe = progress(done, len(jobs), task["id"])
            if asyncio.iscoroutine(maybe):
                await maybe

    approvals = ApprovalContext(owner, f"imtihan-ab-{uuid.uuid4().hex}", "auto")
    from memory import stateless

    # As the AGI test: no learning, recall, training data or receipts (stateless.py).
    with bind_approvals(approvals), bind_timezone("UTC"), stateless.evaluation():
        await asyncio.gather(
            *(one(number, attempt, task, name) for number, (attempt, task, name) in enumerate(jobs))
        )
    results = [row for rows in outcomes for row in rows]
    pairs = _pairs(results, tasks)
    return {
        "model": getattr(agent, "ai_model", None),
        "tasks": [{"id": task["id"], "block": task["block"]} for task in tasks],
        "repeats": repeats,
        "lite": lite_set,
        "arms": {
            name: _arm([row for row in results if row["profile"] == name], label(profiles[name]))
            for name in LABELS
        },
        "pairs": pairs,
        "decision": decide(pairs["b_wins"], pairs["a_wins"]),
        "fingerprint": prints,
        "results": results,
    }


def markdown(found: dict) -> str:
    arms, decided, pairs = found["arms"], found["decision"], found["pairs"]

    def named(entry: dict) -> str:
        digest = entry["profile"]["digest"]
        return str(entry["profile"]["name"]) + (f" (`{digest[:12]}`)" if digest else "")

    lines = [
        "# Harness A/B",
        "",
        f"Model `{found.get('model')}`; A = {named(arms['A'])}, B = {named(arms['B'])}; "
        f"{len(found['tasks'])} tasks × {found['repeats']} "
        f"{'(lite set)' if found.get('lite') else '(chosen blocks)'}",
        f"**Decision: {decided['decision']}** (e for B better {decided['e_b']:.3g}, for A "
        f"better {decided['e_a']:.3g}; each needs {decided['threshold']:.0f} = 2/α, α = "
        f"{decided['alpha']})",
        f"Tasks: B better on {pairs['b_wins']}, A better on {pairs['a_wins']}, "
        f"{pairs['ties']} tied",
        "",
        "| Arm | Profile | Pass rate (95%) | Errors | Tokens in / out | Cost | Model calls |",
        "|---|---|---|---|---|---|---|",
    ]
    for name in LABELS:
        entry = arms[name]
        low, high = entry["interval"]
        cost = "—" if entry["cost_usd"] is None else f"${entry['cost_usd']:.4f}"
        lines.append(
            f"| {name} | {named(entry)} | {report._pct(entry['rate'])} "
            f"({report._pct(low)}–{report._pct(high)}) | {entry['errors']} | "
            f"{entry['input_tokens']} / {entry['output_tokens']} | {cost} | "
            f"{entry['model_calls']} |"
        )
    prints = found["fingerprint"]
    lines += [
        "",
        f"Fingerprint `{prints['digest'][:12]}` (A `{prints['A']['digest'][:12]}`, "
        f"B `{prints['B']['digest'][:12]}`)",
    ]
    return "\n".join(lines) + "\n"


# ── Background runs and their history ─────────────────────────────────────


def _db() -> Any:
    connection = runner._db()
    connection.execute(
        "CREATE TABLE IF NOT EXISTS ab_runs (id TEXT PRIMARY KEY, created_at REAL, "
        "status TEXT, summary TEXT, data TEXT)"
    )
    return connection


def _summary(run: dict) -> dict:
    data = run.get("result") or {}
    return {
        "id": run["id"],
        "created_at": run["created_at"],
        "status": run["status"],
        "model": run.get("model"),
        "repeats": run.get("repeats"),
        "blocks": run.get("blocks"),
        "lite": bool(run.get("lite")),
        "a": run.get("a"),
        "b": run.get("b"),
        "decision": (data.get("decision") or {}).get("decision"),
        "fingerprint": (data.get("fingerprint") or {}).get("digest"),
        "error": run.get("error"),
    }


def _save(run: dict) -> None:
    with _db() as connection:
        connection.execute(
            "INSERT OR REPLACE INTO ab_runs VALUES (?, ?, ?, ?, ?)",
            (
                run["id"],
                run["created_at"],
                run["status"],
                json.dumps(_summary(run), ensure_ascii=False),
                json.dumps(run.get("result") or {}, ensure_ascii=False, default=str),
            ),
        )
        connection.execute(
            "DELETE FROM ab_runs WHERE id NOT IN "
            "(SELECT id FROM ab_runs ORDER BY created_at DESC LIMIT ?)",
            (runner.KEEP_RUNS,),
        )


def _list() -> list[dict]:
    with _db() as connection:
        rows = connection.execute("SELECT summary FROM ab_runs ORDER BY created_at DESC").fetchall()
    return [json.loads(row[0]) for row in rows]


def _load(run_id: str) -> dict | None:
    with _db() as connection:
        row = connection.execute(
            "SELECT summary, data FROM ab_runs WHERE id = ?", (run_id,)
        ).fetchone()
    if not row:
        return None
    return {**json.loads(row[0]), "result": json.loads(row[1])}


def start(
    agent: Any,
    *,
    owner: str,
    a: str,
    b: str,
    blocks: list[str] | None = None,
    repeats: int = 1,
) -> dict:
    """Start an A/B test in the background (one at a time). An unknown profile raises
    ValueError, a changed lite task ``lite.LiteChanged`` (a RuntimeError), before it
    starts. Its model calls are charged to whoever started it (Iqtisad)."""
    if any(job["status"] == "running" for job in _JOBS.values()):
        raise RuntimeError("A harness A/B test is already in progress")
    profiles = {"A": resolve(a), "B": resolve(b)}
    tasks, lite_set = _tasks(blocks)
    repeats = max(1, min(runner.MAX_REPEATS, int(repeats)))
    run: dict[str, Any] = {
        "id": uuid.uuid4().hex,
        "created_at": time.time(),
        "status": "running",
        "model": getattr(agent, "ai_model", None),
        "blocks": blocks or sorted({task["block"] for task in tasks}),
        "repeats": repeats,
        "lite": lite_set,
        "a": label(profiles["A"]),
        "b": label(profiles["B"]),
        "progress": {"done": 0, "total": len(tasks) * repeats * 2},
    }

    async def advance(done: int, total: int, task_id: str) -> None:
        run["progress"] = {"done": done, "total": total, "current": task_id}

    async def work() -> None:
        try:
            run["result"] = await run_ab(
                agent, owner=owner, a=a, b=b, blocks=blocks, repeats=repeats, progress=advance
            )
            run["status"] = "complete"
        except asyncio.CancelledError:
            run["status"] = "cancelled"
        except Exception as exc:  # noqa: BLE001 - reported on the run
            logger.exception("Harness A/B test failed")
            run["status"], run["error"] = "failed", type(exc).__name__
        finally:
            try:
                await asyncio.to_thread(_save, run)
                run["saved"] = True
            except Exception:  # noqa: BLE001
                logger.warning("Harness A/B test could not be saved")

    # The task copies this request's context: the administrator stays the current
    # user, so Iqtisad admits and charges every model call to them.
    run["task"] = asyncio.create_task(work())
    _JOBS[run["id"]] = run
    return runner.public(run)


def cancel(run_id: str) -> bool:
    run = _JOBS.get(run_id)
    if not run or run["status"] != "running":
        return False
    run["task"].cancel()
    return True


async def runs() -> list[dict]:
    live = [
        {**_summary(run), "progress": run.get("progress")}
        for run in _JOBS.values()
        if run["status"] == "running" or not run.get("saved")
    ]
    shown = {run["id"] for run in live}
    stored = [run for run in await asyncio.to_thread(_list) if run["id"] not in shown]
    return sorted(live + stored, key=lambda run: -(run.get("created_at") or 0))


async def get(run_id: str) -> dict | None:
    run = _JOBS.get(run_id)
    if run is not None and (run["status"] == "running" or not run.get("saved")):
        return runner.public(run)
    return await asyncio.to_thread(_load, run_id)


# ── The estimate shown before a run starts ────────────────────────────────


def _last_run() -> dict | None:
    """The latest finished AGI-test run's result: its MIZAN arm prices an attempt."""
    try:
        for entry in runner._list():
            if entry.get("status") == "complete":
                loaded = runner._load(entry["id"])
                return (loaded or {}).get("result") or None
    except Exception:  # noqa: BLE001 - no history: no price, never an error
        logger.debug("No AGI-test history to price an A/B test from", exc_info=True)
    return None


async def estimate(*, blocks: list[str] | None, repeats: int) -> dict:
    """How many MIZAN runs an A/B test makes, and what they may cost: the latest
    finished AGI-test run's MIZAN cost and model calls per attempt, times the runs."""
    # Loading the tasks may download the locked eval once: never on the event loop.
    tasks, lite_set = await asyncio.to_thread(_tasks, blocks)
    repeats = max(1, min(runner.MAX_REPEATS, int(repeats)))
    runs_needed = len(tasks) * repeats * 2
    found: dict[str, Any] = {
        "tasks": len(tasks),
        "repeats": repeats,
        "lite": lite_set,
        "runs": runs_needed,
        "cost_usd": None,
        "model_calls": None,
        "basis": None,
    }
    last = await asyncio.to_thread(_last_run)
    if last:
        mizan = ((last.get("report") or {}).get("cost") or {}).get("mizan") or {}
        attempts = sum(1 for row in last.get("results") or [] if row.get("arm") == "mizan")
        if attempts and mizan.get("cost_usd") is not None:
            found["cost_usd"] = round(float(mizan["cost_usd"]) / attempts * runs_needed, 4)
            calls = float(mizan.get("model_calls") or 0)
            found["model_calls"] = round(calls / attempts * runs_needed)
            found["basis"] = "the latest AGI-test run"
    return found
