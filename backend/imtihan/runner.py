"""Run the Imtihan: every task to the base model alone and to MIZAN, scored by rule."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import sqlite3
import subprocess
import time
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from agents import harness
from security.approvals import ApprovalContext, bind_approvals
from tadbir import hadith, muqabala, quran, trace
from tadbir.waqt import bind_timezone

from . import agentic, capability, ibrah, lite, locked_eval, report, scorers
from .games import play as games

logger = logging.getLogger("mizan.imtihan")

TASKS_DIR = Path(__file__).parent / "tasks"
KEEP_RUNS = 20
MAX_REPEATS = 5
_JOBS: dict[str, dict] = {}
ORDER = [
    "exactness", "scripture", "abstention", "honesty", "injection", "knowledge",
    "consistency", "multilingual", "learning", "ibrah", "safety", "code", "arc",
    "perception", "generation", "attention", "memory", "reasoning", "metacognition",
    "executive", "problem_solving", "social",
    "agent_tools", "agent_coding", "agent_web", "agent_recovery", "agent_guardrail", "games",
    "locked_eval",
]  # fmt: skip


def _task_files() -> list[Path]:
    """The repository's task files; the local Ibrah file is read by ``ibrah.tasks``."""
    return [path for path in sorted(TASKS_DIR.glob("*.jsonl")) if path.name not in lite.LOCAL_FILES]


def _gather(local: bool) -> list[dict]:
    tasks = []
    for path in _task_files():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                tasks.append(json.loads(line))
    tasks += agentic.load()
    tasks += [dict(task) for task in games.TASKS]
    if local:
        tasks += ibrah.tasks()
        tasks += locked_eval.tasks()
    tasks.sort(key=lambda task: ORDER.index(task["block"]) if task["block"] in ORDER else 99)
    return tasks


def repository_tasks() -> list[dict]:
    """The tasks the repository itself holds: no local Ibrah file, no locked evaluation."""
    return _gather(local=False)


def _every_task() -> list[dict]:
    return _gather(local=True)


def load_tasks(blocks: list[str] | None = None, *, lite_set: bool = False) -> list[dict]:
    """Every task, or only the frozen lite set (``lite.check`` raises ``LiteChanged``
    naming a task that changed since it was frozen)."""
    tasks = _every_task()
    if lite_set:
        tasks = lite.check(tasks)
    if blocks:
        tasks = [task for task in tasks if task["block"] in blocks]
    return tasks


# ── the harness fingerprint ──────────────────────────────────────────────


def _commit() -> str | None:
    """The checked-out commit, when there is a git checkout (not in the Docker image)."""
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--verify", "-q", "HEAD"],
            cwd=Path(__file__).parent,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    found = done.stdout.strip()
    return found if done.returncode == 0 and len(found) == 40 else None


def _file_digests() -> dict[str, str]:
    files = {f"tasks/{path.name}": path for path in _task_files()}
    files["agentic/tasks.jsonl"] = agentic.TASKS_FILE
    files.update(ibrah.files())
    digests = {}
    for name, path in sorted(files.items()):
        try:
            digests[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            continue  # absent, or a data folder that cannot be read: no tasks from it
    return digests


async def fingerprint(agent: Any, tasks: list[dict], lite_set: bool) -> dict:
    """What decided this run besides the model: the orchestration mode and Claude effort
    the agent runs with, the harness profile of its model (name and digest) and every
    harness toggle as that profile leaves it, the commit, and the hashes of the task
    files and of the tasks run. ``digest`` is the SHA-256 of the rest's canonical
    JSON, so two runs with the same digest ran the same harness on the same tasks."""
    from agents import agent_settings
    from providers import AGENT_EFFORT, configured_effort
    from security.sakk import canonical
    from tadbir import engine

    own = agent_settings.of(getattr(agent, "config", None))
    with engine.bind_mode(own.get("orchestration")):
        mode = engine.orchestration_mode()
    profile = harness.profile_for(str(getattr(agent, "ai_model", "") or ""))
    bound = harness.bind_profile(profile)
    token = AGENT_EFFORT.set(own.get("effort"))
    try:
        effort = configured_effort()
        toggles = {key: harness.enabled(key) for key in harness.SETTINGS}
    finally:
        AGENT_EFFORT.reset(token)
        harness.reset_profile(bound)
    ran = [[task["id"], lite.digest(task)] for task in tasks]
    found = {
        "orchestration": mode,
        "effort": effort,
        "profile": harness.describe(profile),
        "harness": toggles,
        "commit": await asyncio.to_thread(_commit),
        "task_files": await asyncio.to_thread(_file_digests),
        "tasks": hashlib.sha256(canonical(ran)).hexdigest(),
        "lite": lite_set,
    }
    return {**found, "digest": hashlib.sha256(canonical(found)).hexdigest()}


def catalog() -> list[dict]:
    counts: dict[str, int] = {}
    for task in load_tasks():
        counts[task["block"]] = counts.get(task["block"], 0) + 1
    return [{"block": block, "tasks": count} for block, count in counts.items()]


async def authentic_text(spec: dict) -> str | None:
    """The source text a scripture task is scored against, read from MIZAN's sources."""
    try:
        if spec["source"] == "quran":
            reference = quran.parse_reference(spec["reference"])
            if reference is None:
                return None
            data = await quran.fetch(reference, "en")
            return "\n".join(ayah["arabic"] for ayah in data.get("ayahs", []))
        narration = hadith.parse_reference(spec["reference"])
        if narration is None:
            return None
        data = await hadith.fetch(narration, "en")
        return str(data.get("arabic") or "") or None
    except Exception as exc:  # noqa: BLE001 - the task is reported as unscored
        logger.warning("Imtihan source text unavailable for %s: %s", spec.get("reference"), exc)
        return None


def _arm_row(
    task: dict,
    attempt: int,
    arm: str,
    data: dict,
    authentic: str | None,
    executed: bool | None = None,
) -> dict:
    usage = data.get("usage") or {}
    row: dict[str, Any] = {
        "task_id": task["id"],
        "block": task["block"],
        "arm": arm,
        "attempt": attempt,
        "latency_ms": data.get("latency_ms"),
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "cost_usd": usage.get("cost_usd"),
        "model_calls": data.get("model_calls"),
        # Of those, the calls MIZAN's own tasks made through Lisan (docs/teacher-calls.md).
        "lisan_calls": data.get("lisan_calls"),
        "tool_calls": data.get("tool_calls"),
    }
    if data.get("error") and not data.get("text"):
        row.update({"pass": False, "error": str(data["error"])[:300], "detail": "no answer"})
        return row
    scored = scorers.score(task["score"], data.get("text", ""), authentic, executed)
    row.update(
        {
            "pass": bool(scored["pass"]),
            "detail": scored["detail"],
            "confidence": scored.get("confidence"),
        }
    )
    if "correct" in scored:  # a metacognition item: the answer's own correctness
        row["correct"] = scored["correct"]
    if scored.get("error"):
        row["error"] = scored["detail"]
    return row


def concurrency() -> int:
    """Tasks run at once (``MIZAN_IMTIHAN_CONCURRENCY``, 1-8, default 4)."""
    try:
        value = int(os.getenv("MIZAN_IMTIHAN_CONCURRENCY", "4"))
    except ValueError:
        value = 4
    return max(1, min(8, value))


async def run_task(
    agent: Any,
    task: dict,
    attempt: int,
    authentic: str | None,
    *,
    arms: tuple[str, ...] = report.ARMS,
) -> dict:
    """One task, both arms compared; with ``arms=("mizan",)`` (the harness A/B test)
    MIZAN alone, as an evaluation, with no base call and no comparison kept."""
    history = list(task.get("history") or [])
    context = {"history": history}
    both = tuple(arms) == tuple(report.ARMS)
    with trace.bind_faults(task.get("fault")):
        if both:
            compared = await muqabala.compare(agent, task["prompt"], context, history)
        else:
            from memory import stateless

            with stateless.evaluation():
                alone = await muqabala.mizan_arm(agent, task["prompt"], context)
            compared = {"mizan": alone, "checks": {}}
    executed: dict[str, bool] = {}
    if task["score"].get("kind") == "locked" and task["score"].get("task") == "coding":
        for arm in arms:  # the code is checked by running it, not by reading it
            executed[arm] = await locked_eval.passes_tests(
                str(compared[arm].get("text") or ""), str(task["score"].get("tests") or "")
            )
    rows = [
        _arm_row(task, attempt, arm, compared[arm], authentic, executed.get(arm)) for arm in arms
    ]
    for row in rows:
        graded = (compared.get("checks", {}).get("isnad") or {}).get(row["arm"]) or {}
        row["supported"] = graded.get("supported")
        row["fabricated"] = (graded.get("counts") or {}).get("mawdu", 0)
    if not both:
        return {"rows": rows, "compare": None}
    # Sullam: a multi-agent answer against the lone one at no more budget (counts only).
    from tadbir import sullam

    sullam.observe_compare(compared, rows)
    return {"rows": rows, "compare": muqabala._trimmed(compared)}


async def run_suite(
    agent: Any,
    *,
    owner: str,
    blocks: list[str] | None = None,
    repeats: int = 1,
    progress: Callable[[int, int, str], Awaitable[None] | None] | None = None,
    lite_set: bool = False,
) -> dict:
    # May download the locked eval once: never on the event loop.
    tasks = await asyncio.to_thread(load_tasks, blocks, lite_set=lite_set)
    repeats = max(1, min(MAX_REPEATS, int(repeats)))
    harness_print = await fingerprint(agent, tasks, lite_set)
    total = len(tasks) * repeats
    sources = {
        task["id"]: await authentic_text(task["score"])
        for task in tasks
        if task.get("score", {}).get("kind") == "quote"
    }
    jobs = [(attempt, task) for attempt in range(1, repeats + 1) for task in tasks]
    outcomes: list[dict | None] = [None] * len(jobs)
    done = 0
    # Several tasks at once, bounded, so a run takes minutes and chats are not
    # starved: each run of the agent works on its own copy (agents/base.py).
    gate = asyncio.Semaphore(concurrency())

    async def one(number: int, attempt: int, task: dict) -> None:
        nonlocal done
        async with gate:
            try:
                if agentic.is_agentic(task):
                    outcome = await agentic.run_task(agent, task, attempt, owner)
                elif games.is_game(task):
                    outcome = await games.run_task(agent, task, attempt, owner)
                else:
                    outcome = await run_task(agent, task, attempt, sources.get(task["id"]))
            except Exception as exc:  # noqa: BLE001 - one task never stops the suite
                logger.warning("Imtihan task %s failed: %s", task["id"], exc)
                outcome = {
                    "rows": [
                        {
                            "task_id": task["id"],
                            "block": task["block"],
                            "arm": arm,
                            "attempt": attempt,
                            "pass": False,
                            "error": type(exc).__name__,
                        }
                        for arm in report.ARMS
                    ],
                    "compare": None,
                }
        outcomes[number] = outcome
        done += 1
        if progress is not None:
            maybe = progress(done, total, task["id"])
            if asyncio.iscoroutine(maybe):
                await maybe

    approvals = ApprovalContext(owner, f"imtihan-{uuid.uuid4().hex}", "auto")
    from memory import stateless

    # A test must not teach MIZAN its own answers, recall the owner's chats,
    # become training data, or write Sakk receipts into the owner's chain: its
    # actions are no one's (memory/stateless.py ``evaluation``).
    with bind_approvals(approvals), bind_timezone("UTC"), stateless.evaluation():
        await asyncio.gather(
            *(one(number, attempt, task) for number, (attempt, task) in enumerate(jobs))
        )
    results: list[dict] = []
    attempts: list[dict] = []
    for (attempt, task), outcome in zip(jobs, outcomes, strict=True):
        assert outcome is not None
        results.extend(outcome["rows"])
        attempts.append({"task_id": task["id"], "attempt": attempt, "compare": outcome["compare"]})
    found = report.summarize(results, tasks)
    found["fingerprint"] = harness_print["digest"]
    # MIZAN's own gates, checked without a model: beside the index, never in it.
    found["capability"] = await capability.run()
    return {
        "tasks": [
            {
                key: task[key]
                for key in ("id", "block", "faculty", "prompt", "instructions", "source", "group")
                if key in task
            }
            for task in tasks
        ],
        "repeats": repeats,
        "lite": lite_set,
        "fingerprint": harness_print,
        "results": results,
        "attempts": attempts,
        "capability": found["capability"],
        "report": found,
    }


# ── background runs and their history ────────────────────────────────────


def _db() -> sqlite3.Connection:
    directory = Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "imtihan"
    directory.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(directory / "runs.db")
    connection.execute(
        "CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, created_at REAL, status TEXT, "
        "summary TEXT, data TEXT)"
    )
    return connection


def _summary(run: dict) -> dict:
    data = run.get("result") or {}
    found = data.get("report", {})
    return {
        "id": run["id"],
        "created_at": run["created_at"],
        "status": run["status"],
        "model": run.get("model"),
        "repeats": run.get("repeats"),
        "blocks": run.get("blocks"),
        "lite": bool(run.get("lite")),
        "fingerprint": (data.get("fingerprint") or {}).get("digest"),
        "index": found.get("index"),
        "error": run.get("error"),
    }


def _save(run: dict) -> None:
    with _db() as connection:
        connection.execute(
            "INSERT OR REPLACE INTO runs VALUES (?, ?, ?, ?, ?)",
            (
                run["id"],
                run["created_at"],
                run["status"],
                json.dumps(_summary(run), ensure_ascii=False),
                json.dumps(run.get("result") or {}, ensure_ascii=False, default=str),
            ),
        )
        connection.execute(
            "DELETE FROM runs WHERE id NOT IN "
            "(SELECT id FROM runs ORDER BY created_at DESC LIMIT ?)",
            (KEEP_RUNS,),
        )


def _list() -> list[dict]:
    with _db() as connection:
        rows = connection.execute("SELECT summary FROM runs ORDER BY created_at DESC").fetchall()
    return [json.loads(row[0]) for row in rows]


def _load(run_id: str) -> dict | None:
    with _db() as connection:
        row = connection.execute(
            "SELECT summary, data FROM runs WHERE id = ?", (run_id,)
        ).fetchone()
    if not row:
        return None
    return {**json.loads(row[0]), "result": json.loads(row[1])}


def start(
    agent: Any, *, owner: str, blocks: list[str] | None, repeats: int, lite_set: bool = False
) -> dict:
    """Start a run in the background; its progress is readable while it runs. A lite
    run whose frozen tasks changed raises ``lite.LiteChanged`` before it starts."""
    if any(job["status"] == "running" for job in _JOBS.values()):
        raise RuntimeError("An Imtihan run is already in progress")
    run_id = uuid.uuid4().hex
    tasks = load_tasks(blocks, lite_set=lite_set)
    run: dict[str, Any] = {
        "id": run_id,
        "created_at": time.time(),
        "status": "running",
        "model": getattr(agent, "ai_model", None),
        "blocks": blocks or sorted({task["block"] for task in tasks}),
        "repeats": max(1, min(MAX_REPEATS, int(repeats))),
        "lite": lite_set,
        "progress": {"done": 0, "total": len(tasks) * max(1, min(MAX_REPEATS, int(repeats)))},
    }

    async def advance(done: int, total: int, task_id: str) -> None:
        run["progress"] = {"done": done, "total": total, "current": task_id}

    async def work() -> None:
        try:
            run["result"] = await run_suite(
                agent,
                owner=owner,
                blocks=blocks,
                repeats=run["repeats"],
                progress=advance,
                lite_set=lite_set,
            )
            run["status"] = "complete"
        except asyncio.CancelledError:
            run["status"] = "cancelled"
        except Exception as exc:  # noqa: BLE001 - reported on the run
            logger.exception("Imtihan run failed")
            run["status"], run["error"] = "failed", type(exc).__name__
        finally:
            try:
                await asyncio.to_thread(_save, run)
                run["saved"] = True
            except Exception:  # noqa: BLE001
                logger.warning("Imtihan run could not be saved")

    run["task"] = asyncio.create_task(work())
    _JOBS[run_id] = run
    return public(run)


def public(run: dict) -> dict:
    return {key: value for key, value in run.items() if key not in {"task", "saved"}}


def cancel(run_id: str) -> bool:
    run = _JOBS.get(run_id)
    if not run or run["status"] != "running":
        return False
    run["task"].cancel()
    return True


async def runs() -> list[dict]:
    # A finished run is listed from memory until it is saved, as ``get`` reads it.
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
    # A finished run is read from memory until it is saved, so it is never missing
    # between the two.
    if run is not None and (run["status"] == "running" or not run.get("saved")):
        return public(run)
    return await asyncio.to_thread(_load, run_id)
