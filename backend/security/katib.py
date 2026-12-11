"""Katib (كاتب, the scribe: "noble recorders, they know what you do", 82:10-12): a record
of every step of a run that a person can replay afterwards and judge.

Each top-level run of an agent is kept per person in
``$MIZAN_DATA_DIR/private/<sha256(owner)>/runs.sqlite3``: the request, every tool call
(its input and result, bounded and with secrets covered by Satr, and the hash of its
Sakk receipt), every model call (model and usage, never the prompt text), and the
answer. Steps are append-only and hash-chained (each step's SHA-256 covers the one
before), so a changed or removed step shows when the chain is checked.

The record is written as the run goes (the run's row first, as ``running``, then its
steps in order), so a run cut off by a crash keeps every step it took: a ``running`` row
no live run of this process owns reads as ``interrupted``, and ``resumable`` gives the
tool calls it completed, so a run continued from the record never repeats one
(``docs/oversight.md``).

A person marks a run of theirs ``sound`` or ``flawed`` with a note. A flawed run is an
Islah correction signal and stays listed as a candidate for an Ibrah regression task. Administrators may judge a sample of runs only of people who chose
``review: on`` (``MIZAN_REVIEW_RATE``, off by default); a scorecard counts verdicts
per agent.

Nothing is kept for stateless runs (evaluations, ``stateless: true`` chats) or when
``MIZAN_RUN_RECORD=off``. Runs older than ``MIZAN_RUN_RECORD_DAYS`` (30) are pruned, and
Mahw erases a chat's runs with the chat.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
import random
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

logger = logging.getLogger("mizan.katib")

GENESIS = "0" * 64
FIELD_CHARS = 4000  # each recorded input or result is cut here
MAX_STEPS = 400
VERDICTS = ("sound", "flawed")

_lock = threading.Lock()
_run: ContextVar[dict | None] = ContextVar("mizan_katib_run", default=None)


def enabled() -> bool:
    return os.getenv("MIZAN_RUN_RECORD", "on").strip().lower() not in {"off", "0", "false", "no"}


def _days() -> int:
    try:
        return max(1, min(3650, int(os.getenv("MIZAN_RUN_RECORD_DAYS", "30"))))
    except ValueError:
        return 30


def _path(owner: str) -> Path:
    root = Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "private"
    folder = root / hashlib.sha256(owner.encode()).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "runs.sqlite3"


_ready: set[str] = set()  # databases whose tables exist (made once per process)


def _connect(owner: str) -> sqlite3.Connection:
    path = _path(owner)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    if str(path) in _ready:
        return conn
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY, session TEXT NOT NULL, agent TEXT NOT NULL,
            request TEXT NOT NULL, started REAL NOT NULL, ended REAL, status TEXT,
            head TEXT NOT NULL, steps INTEGER NOT NULL DEFAULT 0, sampled INTEGER NOT NULL
            DEFAULT 0, verdict TEXT, note TEXT, judged_by TEXT, judged_at REAL);
        CREATE INDEX IF NOT EXISTS runs_session ON runs(session);
        CREATE INDEX IF NOT EXISTS runs_started ON runs(started);
        CREATE TABLE IF NOT EXISTS steps (
            run TEXT NOT NULL, seq INTEGER NOT NULL, at REAL NOT NULL, kind TEXT NOT NULL,
            data TEXT NOT NULL, prev TEXT NOT NULL, hash TEXT NOT NULL,
            PRIMARY KEY (run, seq));
        """
    )
    _ready.add(str(path))  # only once the tables exist
    return conn


def _plain(value: Any) -> Any:
    """Every key a string (a tool may return int, tuple or mixed keys)."""
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _dumps(value: Any) -> str:
    """Stable JSON of anything a tool returns."""
    try:
        return json.dumps(value, ensure_ascii=False, default=str, sort_keys=True)
    except TypeError:  # keys of mixed or non-JSON types
        return json.dumps(_plain(value), ensure_ascii=False, default=str, sort_keys=True)


def _bounded(value: Any) -> Any:
    from security.satr import cover

    covered = cover(value)
    text = _dumps(covered)
    if len(text) <= FIELD_CHARS:
        return json.loads(text)
    return {"cut": True, "text": text[:FIELD_CHARS]}


def _params_digest(params: Any) -> str:
    from security.approvals import params_digest

    return str(params_digest(params if isinstance(params, dict) else {"value": params}))


def _ok(result: Any) -> bool:
    from agents.execution_contract import tool_result_failed

    return not tool_result_failed(result)


def _status(row: Any) -> str | None:
    """A run's status as a person reads it: ``running`` only while this process runs it;
    a running row no live run owns was cut off (a crash or restart): ``interrupted``."""
    status = row["status"]
    return "interrupted" if status == "running" and row["id"] not in _live else status


def _words(text: Any) -> str:
    """A person's or the answer's words, with secrets covered (Satr), cut to size."""
    from security.satr import cover_text

    return str(cover_text(str(text or "")[:FIELD_CHARS]))


def as_recorded(text: Any) -> str:
    """Words as a record keeps them (``_words``), to tell a chat message is a run's request."""
    return _words(text)


def _hash(prev: str, kind: str, at: float, data: str) -> str:
    return hashlib.sha256(f"{prev}\n{kind}\n{at:.6f}\n{data}".encode()).hexdigest()


def _step(handle: dict, kind: str, data: dict) -> None:
    """Chain one step onto the run in memory; ``_hand_over`` sends it to the writer."""
    if len(handle["steps"]) >= MAX_STEPS:
        return
    body = _dumps(data)
    at = time.time()
    digest = _hash(handle["head"], kind, at, body)
    handle["steps"].append((len(handle["steps"]), at, kind, body, handle["head"], digest))
    handle["head"] = digest


# One writer thread keeps the records, in the order the steps were taken, so the event
# loop never waits on the disk; a run hands over its new steps as it goes.
_jobs: queue.Queue[dict] = queue.Queue()
_writer: threading.Thread | None = None
_live: set[str] = set()  # runs of this process still working


def _write(job: dict) -> None:
    with _lock, _connect(job["owner"]) as conn:
        if job["first"]:
            conn.execute(
                "INSERT OR IGNORE INTO runs (id, session, agent, request, started, ended, "
                "status, head, steps, sampled) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (job["id"], job["session"], job["agent"], job["request"], job["started"],
                 None, "running", GENESIS, 0, int(job["sampled"])),
            )  # fmt: skip
        conn.executemany(
            "INSERT OR IGNORE INTO steps VALUES (?,?,?,?,?,?,?)",
            [(job["id"], *step) for step in job["steps"]],
        )
        conn.execute(
            "UPDATE runs SET head = ?, steps = ?, ended = ?, status = ? WHERE id = ?",
            (job["head"], job["count"], job["ended"], job["status"] or "running", job["id"]),
        )


def _drain() -> None:
    while True:
        job = _jobs.get()
        try:
            _write(job)
        except Exception:  # noqa: BLE001 - one part of a record lost, never the writer
            logger.warning("[KATIB] run record not written", exc_info=True)
        finally:
            _jobs.task_done()


def _hand_over(handle: dict) -> None:
    """Send the steps taken since the last hand-over (and how the run stands) to the
    writer; the first hand-over also writes the run's row."""
    global _writer
    with _lock:
        if _writer is None or not _writer.is_alive():
            _writer = threading.Thread(target=_drain, name="katib-writer", daemon=True)
            _writer.start()
        sent = handle.get("sent", 0)
        steps = handle["steps"][sent:]
        handle["sent"] = sent + len(steps)
        job = {
            "owner": handle["owner"], "id": handle["id"], "first": sent == 0,
            "session": handle["session"], "agent": handle["agent"],
            "request": handle["request"], "started": handle["started"],
            "sampled": handle["sampled"], "steps": steps, "head": handle["head"],
            "count": handle["sent"], "ended": handle["ended"], "status": handle["status"],
        }  # fmt: skip
    _jobs.put(job)


def flush(timeout: float = 30.0) -> bool:
    """Wait until every finished run is written (before reading, and at shutdown);
    False when the writer is still busy after ``timeout`` seconds."""
    deadline = time.monotonic() + timeout
    while _jobs.unfinished_tasks:
        if time.monotonic() > deadline:
            return False
        time.sleep(0.005)
    return True


@contextmanager
def recording(
    owner: str, session: str, agent: str, request: str, *, harness_profile: dict | None = None
) -> Iterator[dict | None]:
    """Record the run in this block; yields its handle (None when nothing is kept).
    ``harness_profile`` (name and digest of the model's harness profile in force) is
    kept with the request, inside the hash chain."""
    from memory import stateless

    if not owner or not enabled() or stateless.active():
        yield None
        return
    try:
        words = _words(request)
        handle: dict = {
            "id": uuid.uuid4().hex,
            "owner": owner,
            "session": session or "",
            "agent": agent,
            "request": words,
            "started": time.time(),
            "ended": None,
            "status": None,
            "sampled": random.random() < _review_rate(),
            "head": GENESIS,
            "steps": [],
        }
        first: dict = {"text": words}
        if not stateless.learns():
            # learning: off: a skill is never drafted from it (agent_skills/recorder.py).
            first["learns"] = False
        if harness_profile:
            first["harness_profile"] = {
                "name": str(harness_profile.get("name") or ""),
                "digest": str(harness_profile.get("digest") or ""),
            }
        _step(handle, "request", first)
        _live.add(handle["id"])
        _hand_over(handle)  # the run exists on disk from its first step
    except Exception:  # noqa: BLE001 - a record that cannot be kept never stops a run
        logger.warning("[KATIB] run not recorded", exc_info=True)
        yield None
        return
    token = _run.set(handle)
    try:
        yield handle
    finally:
        _run.reset(token)
        _live.discard(handle["id"])


def tool(
    name: str, params: Any, result: Any, receipt: dict | None, *, nested: bool = False
) -> None:
    """One tool call of the bound run (after Satr covered its result); ``nested`` when
    a sub-agent or delegated agent of the run made it."""
    handle = _run.get()
    if handle is None:
        return
    try:
        data = {
            "tool": name,
            "input": _bounded(params),
            "result": _bounded(result),
            "receipt": (receipt or {}).get("hash"),
            # What makes a later identical call the same call (resumable).
            "params_sha256": _params_digest(params),
            "ok": _ok(result),
        }
        from agents import research

        angle = research.current_angle()
        if angle is not None:
            # A research sub-agent's step: which angle, so parallel ones read apart.
            data["by"], data["by_label"] = angle.id, angle.objective[:200]
        if nested:
            data["nested"] = True  # not the run's own call: a rerun compares the run's own
        from tadbir import amanah

        if amanah.tainted():
            # Made after Amanah found an instruction in this run: a skill recorded from
            # it asks before this step whatever it does (docs/skill-recorder.md).
            data["tainted"] = True
        _step(handle, "tool", data)
        _hand_over(handle)  # kept on disk now, should the process stop mid-run
    except Exception:  # noqa: BLE001 - never masks the tool's own result
        logger.warning("[KATIB] tool step not recorded", exc_info=True)


def model(name: str, usage: dict | None) -> None:
    """One model call of the bound run: which model and its usage, never the prompt."""
    handle = _run.get()
    if handle is None:
        return
    try:
        data: dict = {"model": name, "usage": usage or {}}
        from agents import research

        angle = research.current_angle()
        if angle is not None:
            data["by"], data["by_label"] = angle.id, angle.objective[:200]
        _step(handle, "model", data)
    except Exception:  # noqa: BLE001
        logger.warning("[KATIB] model step not recorded", exc_info=True)


def finish(handle: dict | None, answer: str, status: str, family: str = "") -> None:
    """The run's answer and how it ended (and the Fahm family MIZAN read its request
    as, when it read one); the record goes to the writer."""
    if handle is None:
        return
    try:
        _step(
            handle,
            "answer",
            {"text": _words(answer), **({"family": family[:60]} if family else {})},
        )
        handle["ended"], handle["status"] = time.time(), status[:40]
        _hand_over(handle)
    except Exception:  # noqa: BLE001 - never masks the run's own outcome
        logger.warning("[KATIB] run end not recorded", exc_info=True)


# ── reading, judging ─────────────────────────────────────────────────────


def runs(
    owner: str, *, session: str | None = None, verdict: str | None = None, limit: int = 50
) -> list[dict]:
    flush()
    session_ = session or ""
    verdict_ = verdict if verdict in VERDICTS else ""
    with _connect(owner) as conn:
        rows = conn.execute(
            "SELECT id, session, agent, substr(request, 1, 300) AS request, started, ended, "
            "status, steps, verdict, note FROM runs "
            "WHERE (? = '' OR session = ?) AND (? = '' OR verdict = ?) "
            "ORDER BY started DESC LIMIT ?",
            (session_, session_, verdict_, verdict_, max(1, min(200, limit))),
        ).fetchall()
    return [{**dict(row), "status": _status(row)} for row in rows]


def replay(owner: str, run: str) -> dict | None:
    """The run and its steps in order, with whether the chain still holds."""
    flush()
    with _connect(owner) as conn:
        found = conn.execute("SELECT * FROM runs WHERE id = ?", (run,)).fetchone()
        if found is None:
            return None
        steps = conn.execute(
            "SELECT seq, at, kind, data, prev, hash FROM steps WHERE run = ? ORDER BY seq", (run,)
        ).fetchall()
    return _read(found, steps)


def _read(found: Any, steps: list) -> dict:
    """A run's row and its stored steps as a person reads them, the chain checked."""
    prev, intact = GENESIS, True
    shown = []
    for step in steps:
        if (
            step["prev"] != prev
            or _hash(prev, step["kind"], step["at"], step["data"]) != step["hash"]
        ):
            intact = False
        prev = step["hash"]
        try:
            data = json.loads(step["data"])
        except ValueError:
            data = None
        if not isinstance(data, dict):
            data, intact = {"unreadable": True}, False
        # The step's own place and kind win over anything its stored data says.
        shown.append({**data, "seq": step["seq"], "at": step["at"], "kind": step["kind"]})
    intact = intact and prev == found["head"] and len(steps) == found["steps"]
    return {**dict(found), "status": _status(found), "steps": shown, "intact": intact}


def failures(owner: str, since: float, limit: int = 500) -> list[dict]:
    """This person's runs started since ``since`` that a failure cohort reads (failed,
    raised, interrupted, judged flawed, or with a failed tool call), newest first, each
    as ``replay`` gives it (security/asnaf.py)."""
    flush()
    with _connect(owner) as conn:
        found = conn.execute(
            # The steps read are the window's too (a run's steps come after it started),
            # so an old person's whole history is never scanned for one month's cohorts.
            "SELECT * FROM runs WHERE started >= ? AND (status IN ('failed', 'raised', "
            "'running') OR verdict = 'flawed' OR id IN (SELECT run FROM steps WHERE "
            "at >= ? AND kind = 'tool' AND json_valid(data) AND "
            "json_extract(data, '$.ok') = 0)) ORDER BY started DESC LIMIT ?",
            (since, since, max(1, min(2001, limit))),
        ).fetchall()
        read = []
        for row in found:
            steps = conn.execute(
                "SELECT seq, at, kind, data, prev, hash FROM steps WHERE run = ? ORDER BY seq",
                (row["id"],),
            ).fetchall()
            shown = _read(row, steps)
            if shown["status"] != "running":  # a run still going has not failed
                read.append(shown)
    return read


class Refused(Exception):
    """Why a run cannot be sent again (``code`` for the caller, ``message`` for people)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def rerunnable(owner: str, run: str) -> dict | None:
    """A finished run of this person to send again (agents/iada.py): its request, chat,
    agent, status, answer and Fahm family, and its tool steps, each with its recorded
    result. None when the run is not theirs; ``Refused`` when its record was changed
    (a changed record never stands in for a call), it is still running, or it holds no
    request."""
    found = replay(owner, run)
    if found is None:
        return None
    if not found["intact"]:
        raise Refused("record_changed", "This run's record was changed after it was written.")
    if found["status"] == "running":
        raise Refused("still_running", "This run is still running; rerun it once it ends.")
    request = next((s.get("text") for s in found["steps"] if s.get("kind") == "request"), "")
    if not str(request or "").strip():
        raise Refused("no_request", "This run's record holds no request to send again.")
    answer: dict = next((s for s in reversed(found["steps"]) if s.get("kind") == "answer"), {})
    return {
        "run": run,
        "session": found["session"],
        "agent": found["agent"],
        "started": found["started"],
        "status": found["status"],
        "request": request,
        "answer": str(answer.get("text") or ""),
        "family": str(answer.get("family") or ""),
        "steps": [step for step in found["steps"] if step.get("kind") == "tool"],
    }


def resumable(owner: str, run: str) -> dict | None:
    """An interrupted run of this person to continue: its request and chat, and the
    tool calls it completed (tool, parameters' SHA-256, recorded result), so the run that
    continues it is told what is done and never runs one of them again. None when the
    run is not theirs or was not interrupted."""
    found = replay(owner, run)
    # A record changed after it was written is not trusted to stand in for a call.
    if found is None or found["status"] != "interrupted" or not found["intact"]:
        return None
    done = [
        {
            "tool": step.get("tool"),
            "params_sha256": step.get("params_sha256"),
            "input": step.get("input"),
            "result": step.get("result"),
        }
        for step in found["steps"]
        if step.get("kind") == "tool" and step.get("ok") and step.get("params_sha256")
    ]
    request = next((s.get("text") for s in found["steps"] if s.get("kind") == "request"), "")
    return {
        "run": run,
        "session": found["session"],
        "agent": found["agent"],
        "request": request or found["request"],
        "done": done,
    }


def judge(owner: str, run: str, verdict: str, note: str, by: str) -> dict | None:
    """Mark a run sound or flawed (once more replaces the earlier verdict)."""
    if verdict not in VERDICTS:
        raise ValueError("verdict is sound or flawed")
    flush()
    with _lock, _connect(owner) as conn:
        found = conn.execute("SELECT request, session FROM runs WHERE id = ?", (run,)).fetchone()
        if found is None:
            return None
        conn.execute(
            "UPDATE runs SET verdict = ?, note = ?, judged_by = ?, judged_at = ? WHERE id = ?",
            (verdict, " ".join(note.split())[:500], by, time.time(), run),
        )
    if verdict == "flawed" and by == owner:
        # Only the person's own verdict teaches their account (an administrator's is kept).
        _learn_from(owner, run, str(found["request"]), str(found["session"]), note)
    return {"run": run, "verdict": verdict}


def _learn_from(owner: str, run: str, request: str, session: str, note: str) -> None:  # noqa: ARG001
    """A flawed run is an Islah correction signal. It also stays listed as a candidate
    for an Ibrah regression task (``runs(verdict="flawed")``): turning it into one needs
    a scoring rule a person writes, so none is made by itself."""
    try:
        from tadbir import khatimah

        khatimah.signal(owner, "complaint", chat=session)
    except Exception:  # noqa: BLE001
        logger.info("[KATIB] no Islah signal", exc_info=True)


def _review_rate() -> float:
    try:
        return max(0.0, min(1.0, float(os.getenv("MIZAN_REVIEW_RATE", "0") or 0)))
    except ValueError:
        return 0.0


def sampled(owner: str, limit: int = 50) -> list[dict]:
    """Runs of this person picked for review and not judged yet."""
    flush()
    with _connect(owner) as conn:
        rows = conn.execute(
            "SELECT id, session, agent, substr(request, 1, 300) AS request, started, status, "
            "steps FROM runs WHERE sampled = 1 AND verdict IS NULL ORDER BY started DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [{**dict(row), "owner": owner} for row in rows]


def scorecard(owners: list[str]) -> dict[str, dict]:
    """Verdicts per agent across these people's runs."""
    flush()
    card: dict[str, dict] = {}
    for owner in owners:
        try:
            with _connect(owner) as conn:
                rows = conn.execute(
                    "SELECT agent, verdict, COUNT(*) AS n FROM runs WHERE verdict IS NOT NULL "
                    "GROUP BY agent, verdict"
                ).fetchall()
        except (OSError, sqlite3.Error):
            continue
        for row in rows:
            entry = card.setdefault(row["agent"], {"sound": 0, "flawed": 0})
            entry[row["verdict"]] += int(row["n"])
    return card


def prune(owner: str) -> int:
    cutoff = time.time() - _days() * 86400
    with _lock, _connect(owner) as conn:
        old = [r[0] for r in conn.execute("SELECT id FROM runs WHERE started < ?", (cutoff,))]
        conn.executemany("DELETE FROM steps WHERE run = ?", [(i,) for i in old])
        conn.executemany("DELETE FROM runs WHERE id = ?", [(i,) for i in old])
    return len(old)


def prune_all() -> int:
    """Every person's runs past their days (daily, so no one's are kept for ever)."""
    cutoff = time.time() - _days() * 86400
    root = Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "private"
    removed = 0
    for path in root.glob("*/runs.sqlite3"):
        try:
            with _lock, sqlite3.connect(path, timeout=10) as conn:
                old = [
                    r[0] for r in conn.execute("SELECT id FROM runs WHERE started < ?", (cutoff,))
                ]
                conn.executemany("DELETE FROM steps WHERE run = ?", [(i,) for i in old])
                conn.executemany("DELETE FROM runs WHERE id = ?", [(i,) for i in old])
                removed += len(old)
        except sqlite3.Error:
            logger.warning("[KATIB] %s not pruned", path, exc_info=True)
    return removed


def forget_chat(owner: str, session: str) -> int:
    """Mahw: a chat's runs and their steps."""
    flush()
    if not _path(owner).exists():
        return 0
    with _lock, _connect(owner) as conn:
        gone = [r[0] for r in conn.execute("SELECT id FROM runs WHERE session = ?", (session,))]
        conn.executemany("DELETE FROM steps WHERE run = ?", [(i,) for i in gone])
        conn.executemany("DELETE FROM runs WHERE id = ?", [(i,) for i in gone])
    return len(gone)
