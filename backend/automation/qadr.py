"""
Qadr Scheduler (قَدَر — Predestination)
==========================================

"Indeed, all things We created with predestination (Qadr)" — Quran 54:49

Cron-like task scheduler that executes through the full agent pipeline.

Every job runs for its owner, the person who made it, through that person's
own gates (the executor binds them); a job with no owner never runs. Jobs are
kept in :class:`automation.store.AutomationStore` once :meth:`QadrScheduler.load`
has given the scheduler a store, so they outlive a restart.
"""

import asyncio
import functools
import itertools
import logging
import os
import re
import uuid
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Optional, cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

if TYPE_CHECKING:
    from automation.store import AutomationStore

logger = logging.getLogger("mizan.qadr")

NO_OWNER_NOTE = (
    "Switched off: this job was made before jobs had owners, so MIZAN does not know whom "
    "it runs for. An administrator who saves it again becomes its owner."
)


# How many runs each job keeps in its history (docs/automation.md, Run history).
RUNS_KEPT = 10
_running_job: ContextVar[str | None] = ContextVar("mizan_running_job", default=None)


def running_job() -> str | None:
    """The id of the job whose run is in progress (its executor reads it to name
    the job's chat)."""
    return _running_job.get()


def run_outcome(result: object) -> tuple[str, str | None]:
    """(outcome, detail) of one run from what its executor returned: ``failed`` with
    the error it gave, ``held`` when actions wait for the owner, else ``done``."""
    if not isinstance(result, dict):
        return "done", None
    if result.get("error"):
        return "failed", str(result["error"])[:300]
    if result.get("held"):
        return "held", f"{len(result['held'])} action(s) wait for your approval"
    return "done", None


# What a run that was due but not started says (docs/automation.md, Runs at once).
SKIPPED = "Not run: its run before had not finished."
PAUSED_WHILE_WAITING = "Not run: it was switched off while it waited for a free slot."
# A time a job came due that no run started before the server stopped (kept across
# restarts, docs/automation.md): said once, never run to catch up.
MISSED = (
    "Not run: the server stopped or restarted before this run could start. "
    "Missed runs are not made up: it runs again at its next time."
)
# A run that raised: its code in plain words; the exception's own text goes to the log.
RUN_FAILED = "This run could not finish ({code}). The details are in the server's log."
_CODE = re.compile(r"^[a-z][a-z_]{1,40}$")


def _plural(count: int, word: str, many: str | None = None) -> str:
    return f"{count} {word if count == 1 else many or word + 's'}"


def _delay_words(seconds: float) -> str:
    """12 → "less than a minute", 300 → "5 minutes", 5460 → "1 hour 31 minutes"."""
    minutes = int(seconds // 60)
    if minutes < 1:
        return "less than a minute"
    hours, minutes = divmod(minutes, 60)
    parts = [_plural(hours, "hour")] if hours else []
    if minutes or not hours:
        parts.append(_plural(minutes, "minute"))
    return " ".join(parts)


def late_note(held_by: str, seconds: float, again: int) -> str:
    """What a run that waited for a slot says: how late it started, whose runs it waited
    for (``person``: the owner's own; ``server``: everyone's) and how many more times it
    came due meanwhile, all served by this one run."""
    if held_by == "person":
        why = (
            "your other scheduled jobs were running, and one person's jobs run "
            f"{runs_per_person()} at a time."
        )
    else:
        why = (
            f"the server was already running {_plural(runs_at_once(), 'scheduled job')}, "
            "the most it runs at once."
        )
    note = f"Started {_delay_words(seconds)} late: {why}"
    if again:
        note += (
            f" It came due {_plural(again, 'more time', 'more times')} while it waited"
            " and ran once for all of them."
        )
    return note


def _moment(value: str | None) -> datetime | None:
    """An ISO time as kept on a job (UTC when it names no zone); None when unreadable."""
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def failure(error: BaseException) -> tuple[str, str]:
    """(code, sentence) for a run that raised. An error written for the person who reads
    it (one with a ``public`` sentence) says that sentence; any other says its code
    (``run_failed`` unless it names one), never the exception's own text."""
    code = getattr(error, "code", None)
    code = code if isinstance(code, str) and _CODE.match(code) else "run_failed"
    public = getattr(error, "public", None)
    if isinstance(public, str) and public:
        return code, public
    return code, RUN_FAILED.format(code=code)


def _setting(name: str, default: int, low: int, high: int) -> int:
    """An administrator's number (System settings), read on each use so a change applies
    without a restart; out of range or unreadable: the nearest allowed value or the default."""
    try:
        value = int(os.getenv(name, "") or default)
    except ValueError:
        value = default
    return max(low, min(value, high))


def min_interval_minutes() -> int:
    """The least time between two runs of one person's job, in minutes
    (``MIZAN_AUTOMATION_MIN_INTERVAL_MINUTES``, 1-1440, default 60); administrators'
    jobs are not held to it."""
    return _setting("MIZAN_AUTOMATION_MIN_INTERVAL_MINUTES", 60, 1, 1440)


def runs_per_person() -> int:
    """How many of one person's jobs run at once (``MIZAN_AUTOMATION_RUNS_PER_PERSON``,
    1-8, default 2); the rest wait their turn."""
    return _setting("MIZAN_AUTOMATION_RUNS_PER_PERSON", 2, 1, 8)


def runs_at_once() -> int:
    """How many jobs run at once on the server (``MIZAN_AUTOMATION_RUNS_AT_ONCE``, 1-32,
    default 4)."""
    return _setting("MIZAN_AUTOMATION_RUNS_AT_ONCE", 4, 1, 32)


def interval_words(minutes: int) -> str:
    """60 → "once an hour", 1440 → "once a day", 120 → "once every 2 hours"."""
    if minutes == 1:
        return "once a minute"
    if minutes == 1440:
        return "once a day"
    if minutes == 60:
        return "once an hour"
    if minutes % 60 == 0:
        return f"once every {minutes // 60} hours"
    return f"once every {minutes} minutes"


_FROM = datetime(2026, 1, 1)
# Weekdays and leap years repeat every 28 years from 1901 to 2099, so 28 years hold every
# pair of following days a schedule without a year field can name; croniter's years end
# with 2099, so a schedule with one is read to then.
_CALENDAR_YEARS = 28
_LAST_YEAR = 2099


def _times_of_day(expanded: list[list]) -> list[float]:
    """The minutes after midnight a schedule's fields name (a seconds field, the sixth,
    as a fraction of a minute); the same on every day it runs."""

    def values(index: int, every: int) -> list[int]:
        field_values = expanded[index] if len(expanded) > index else [0]
        return list(range(every)) if field_values == ["*"] else [int(v) for v in field_values]

    return sorted(
        {
            hour * 60 + minute + second / 60
            for hour in values(1, 24)
            for minute in values(0, 60)
            for second in values(5, 60)
        }
    )


def _runs_on_following_days(cron: str, with_year: bool) -> bool:
    """Whether ``cron`` runs on two days in a row on any date, walked one day it runs at
    a time (its weekday and day-of-month rules as croniter keeps them)."""
    from datetime import time

    from croniter import CroniterBadDateError, croniter

    fires = croniter(cron, _FROM)
    end = datetime(_LAST_YEAR + 1, 1, 1) if with_year else _FROM.replace(
        year=_FROM.year + _CALENDAR_YEARS
    )  # fmt: skip
    last_day = None
    for _ in range((end - _FROM).days + 1):  # each step moves at least a day on
        try:
            moment = cast(datetime, fires.get_next(datetime))
        except CroniterBadDateError:
            return False  # no day after this one
        if moment >= end:
            return False
        if last_day is not None and (moment.date() - last_day).days == 1:
            return True
        last_day = moment.date()
        fires.set_current(datetime.combine(last_day, time.max))
    return True  # not settled: counted as following days, the stricter reading


def shortest_gap(cron: str) -> float | None:
    """The fewest minutes between two runs of ``cron`` on any calendar date (read on its
    own clock, where no hour comes twice); None when no two runs come within a day of
    each other. Worked out from the fields, so a date far ahead (29 February) counts."""
    from croniter import croniter

    expanded, _ = croniter.expand(cron)
    times = _times_of_day(expanded)
    within = min((b - a for a, b in itertools.pairwise(times)), default=None)
    # From the day's last run to the next day's first, when it runs on following days.
    across = 1440 - times[-1] + times[0]
    if within is not None and within <= across:
        return within
    if _runs_on_following_days(cron, with_year=len(expanded) > 6):
        return across
    return within


def never_runs(cron: str) -> bool:
    """Whether a valid ``cron`` names no day that exists (``0 0 31 2 *``: 31 February)."""
    from croniter import CroniterBadDateError, croniter

    try:
        croniter(cron, _FROM).get_next(datetime)
    except CroniterBadDateError:
        return True
    return False


def valid_zone(tz: str | None) -> bool:
    """Whether ``tz`` is an IANA time zone this server knows (None: UTC)."""
    if not tz:
        return True
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


def next_run_after(cron: str, tz: str | None, now: datetime) -> str | None:
    """The next moment ``cron`` names after ``now``, read on the clock of ``tz`` (the
    owner's zone, so 09:00 stays 09:00 across a clock change; None: UTC), as UTC ISO."""
    from croniter import croniter

    zone = ZoneInfo(tz) if tz else UTC
    fires = croniter(cron, now.astimezone(zone))
    moment = cast(datetime, fires.get_next(datetime))
    # The night the clocks go back, a wall time comes twice: it runs at the first and
    # the second is passed over (fold 1 is the later of the two). A wall time the clocks
    # skip runs once, at the moment croniter gives for it. An hour of minutes at most
    # repeats; the bound only keeps a strange zone from looping.
    for _ in range(24 * 60):
        # Read back from UTC: astimezone to the zone a moment already carries changes
        # nothing, fold included.
        if moment.astimezone(UTC).astimezone(zone).fold == 0:
            break
        moment = cast(datetime, fires.get_next(datetime))
    return moment.astimezone(UTC).isoformat()


def valid_cron(cron: str) -> bool:
    """Whether ``cron`` is a cron expression croniter can schedule."""
    try:
        from croniter import croniter
    except ImportError:
        return bool(cron.strip())
    return bool(croniter.is_valid(cron))


class _Slots:
    """Who may start a run now: at most ``runs_per_person()`` of one owner's and
    ``runs_at_once()`` in all. A freed slot goes to the waiting owner with the fewest
    runs going; among those, to the one whose last run started longest ago (one never
    served first); and of that owner's runs, to the one that has waited longest. So
    people take turns at every limit, one slot in all included: a person with nothing
    running starts next, however many runs others have queued, and one person's backlog
    (or several accounts') never holds up anyone else."""

    def __init__(self) -> None:
        self.by_owner: dict[str, int] = {}
        self.total = 0
        # (arrival number, owner, waiter): the lower number has waited longer.
        self._waiting: list[tuple[int, str, asyncio.Future[None]]] = []
        self._arrivals = itertools.count()
        # When each owner was last given a slot (a grant number: lower is longer ago).
        self._served: dict[str, int] = {}
        self._grants = itertools.count()

    def _take(self, owner: str) -> None:
        self.total += 1
        self.by_owner[owner] = self.by_owner.get(owner, 0) + 1
        self._served[owner] = next(self._grants)

    def _turn(self, entry: tuple[int, str, asyncio.Future[None]]) -> tuple[int, int, int]:
        arrival, owner, _ = entry
        return self.by_owner.get(owner, 0), self._served.get(owner, -1), arrival

    def _wake(self) -> None:
        self._waiting = [entry for entry in self._waiting if not entry[2].done()]
        while self.total < runs_at_once():
            each = runs_per_person()
            ready = [entry for entry in self._waiting if self.by_owner.get(entry[1], 0) < each]
            if not ready:
                return
            chosen = min(ready, key=self._turn)
            self._waiting.remove(chosen)
            self._take(chosen[1])
            chosen[2].set_result(None)

    def blocked_by(self, owner: str) -> str:
        """Why ``owner``'s run cannot start now: their own runs (``person``) or the
        server's (``server``)."""
        return "person" if self.by_owner.get(owner, 0) >= runs_per_person() else "server"

    async def acquire(self, owner: str) -> str | None:
        """Wait for a slot; returns None when one was free at once, else why it waited."""
        waiter: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._waiting.append((next(self._arrivals), owner, waiter))
        self._wake()
        reason = None if waiter.done() else self.blocked_by(owner)
        try:
            await waiter
        except asyncio.CancelledError:
            if waiter.done() and not waiter.cancelled():
                self.release(owner)  # given a slot as it was cancelled: hand it on
            raise
        return reason

    def release(self, owner: str) -> None:
        self.total = max(0, self.total - 1)
        left = self.by_owner.get(owner, 0) - 1
        if left > 0:
            self.by_owner[owner] = left
        else:
            self.by_owner.pop(owner, None)
        self._wake()


@dataclass
class ScheduledJob:
    """A scheduled job"""

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = ""
    cron: str = ""  # Cron expression (e.g., "0 9 * * *")
    task: str = ""  # Task description for agent
    agent_id: str | None = None
    owner_id: str | None = None  # whom it runs for; None only for rows older than owners
    enabled: bool = True
    note: str | None = None  # why it is switched off, when MIZAN switched it off
    last_run: str | None = None
    next_run: str | None = None
    run_count: int = 0
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    # The owner's project it runs on (checked at save and at each run), and whether
    # each run works on a fresh copy of it (workspace/jobs.py).
    workspace_id: str | None = None
    fresh_copy: bool = False
    # The owner's time zone its cron is read in (None: UTC, as every job before zones).
    tz: str | None = None
    # The earliest time it came due that no run has started for yet (else its next
    # time), kept so a restart can say what it missed; not part of the API's shape.
    due: str | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "cron": self.cron,
            "task": self.task,
            "agent_id": self.agent_id,
            "owner_id": self.owner_id,
            "enabled": self.enabled,
            "note": self.note,
            "last_run": self.last_run,
            "next_run": self.next_run,
            "run_count": self.run_count,
            "created_at": self.created_at,
            "workspace_id": self.workspace_id,
            "fresh_copy": self.fresh_copy,
            "tz": self.tz,
        }

    def row(self) -> dict:
        """What the store keeps (``next_run`` is computed again at load)."""
        data = self.to_dict()
        data.pop("next_run")
        data["due"] = self.due
        return data


class QadrScheduler:
    """
    Cron-like task scheduler.
    Jobs execute through the full MIZAN agent pipeline, each as its owner:
    the executor is called as ``executor(task, agent_id, owner_id)``, plus
    ``workspace_id=`` and ``fresh_copy=`` for a job on a project.
    """

    def __init__(self):
        self.jobs: dict[str, ScheduledJob] = {}
        self._running = False
        self._task: asyncio.Task | None = None
        self._executor: Callable | None = None
        self.store: AutomationStore | None = None
        # Each job's last runs, newest first (also on disk when the store is writable).
        self._runs: dict[str, list[dict]] = {}
        # The run of each job now going (one at a time per job), and who may start next.
        self._in_flight: dict[str, asyncio.Task] = {}
        self._slots = _Slots()
        # A run still waiting for a slot, by job: how many more times the job came due
        # meanwhile (one run serves them all).
        self._queued: dict[str, int] = {}
        # When each job last came due and was run (the minimum interval at run time).
        self._last_due: dict[str, datetime] = {}
        self._pacing: Callable[[str], int | None] | None = None

    def set_executor(self, executor: Callable):
        """Set the function to execute scheduled tasks"""
        self._executor = executor

    def set_pacing(self, pacing: Callable[[str], int | None] | None) -> None:
        """``pacing(owner_id)``: the fewest minutes between two runs of that owner's job,
        or None for no such rule (administrators)."""
        self._pacing = pacing

    def load(self, store: "AutomationStore", now: datetime | None = None) -> int:
        """Keep jobs in ``store`` from now on, and take back the ones it holds.
        A job without an owner comes back switched off, with a note. A job that came
        due and never started a run (the server stopped, or its run still waited for a
        slot) gets one line in its history (``MISSED``) and runs at its next time after
        ``now``: missed times are never run to catch up."""
        self.store = store
        now = now or datetime.now(UTC)
        loaded = 0
        for row in store.jobs():
            job = ScheduledJob(
                id=row["id"],
                name=row["name"],
                cron=row["cron"],
                task=row["task"],
                agent_id=row.get("agent_id"),
                owner_id=row.get("owner_id") or None,
                enabled=bool(row["enabled"]),
                note=row.get("note"),
                last_run=row.get("last_run"),
                run_count=int(row.get("run_count") or 0),
                created_at=row["created_at"],
                workspace_id=row.get("workspace_id") or None,
                fresh_copy=bool(row.get("fresh_copy")) and bool(row.get("workspace_id")),
                tz=row.get("tz") if valid_zone(row.get("tz")) else None,
                due=row.get("due"),
            )
            if job.owner_id is None and (job.enabled or job.note != NO_OWNER_NOTE):
                job.enabled, job.note = False, NO_OWNER_NOTE
                logger.warning(
                    "[QADR] Job %s (%s) has no owner: loaded switched off", job.id, job.name
                )
                self._persist(job)
            job.next_run = self._next_run_time(job.cron, job.tz, after=now) if job.enabled else None
            self.jobs[job.id] = job
            self._runs[job.id] = store.runs(job.id, RUNS_KEPT)
            # Loaded again while a run of it goes on here, nothing was missed.
            if job.enabled and job.id not in self._in_flight:
                missed = _moment(job.due)
                if missed is not None and missed < now:
                    logger.info("[QADR] Job %s missed its run due at %s", job.id, job.due)
                    self._record_run(job, missed, None, MISSED, outcome="skipped")
                self._note_due(job, job.next_run)
            loaded += 1
        if loaded:
            logger.info(f"[QADR] {loaded} scheduled jobs loaded")
        return loaded

    def _persist(self, job: ScheduledJob) -> None:
        if self.store is not None:
            self.store.save_job(job.row())

    def _note_due(self, job: ScheduledJob, due: str | None) -> None:
        """Keep when ``job`` is due next, or the time a run of it still waits from."""
        if job.due != due:
            job.due = due
            if self.jobs.get(job.id) is job:
                self._persist(job)

    def get_job(self, job_id: str) -> ScheduledJob | None:
        return self.jobs.get(job_id)

    async def add_job(
        self,
        name: str,
        cron: str,
        task: str,
        agent_id: str | None = None,
        *,
        owner_id: str,
        workspace_id: str | None = None,
        fresh_copy: bool = False,
        tz: str | None = None,
    ) -> ScheduledJob:
        """Add a new scheduled job, run for ``owner_id`` (on ``workspace_id``, the
        owner's project the caller checked, or a fresh copy of it each run), its cron
        read on the clock of ``tz`` (the owner's zone; None: UTC)."""
        if not owner_id:
            raise ValueError("A scheduled job needs an owner")
        job = ScheduledJob(
            name=name,
            cron=cron,
            task=task,
            agent_id=agent_id,
            owner_id=owner_id,
            workspace_id=workspace_id or None,
            fresh_copy=bool(fresh_copy and workspace_id),
            tz=tz or None,
        )

        # Calculate next run
        job.next_run = self._next_run_time(cron, job.tz)
        job.due = job.next_run

        self.jobs[job.id] = job
        self._persist(job)
        logger.info(f"[QADR] Job added: {name} ({cron}) -> next: {job.next_run}")
        return job

    async def update_job(self, job_id: str, **changes) -> ScheduledJob | None:
        """Change a job's name, cron, task, agent, owner or enabled state, and its
        project (``workspace_id``, ``None`` takes it off) and ``fresh_copy``, which
        the caller checked as the owner's."""
        job = self.jobs.get(job_id)
        if not job:
            return None
        for name in ("name", "cron", "task", "agent_id", "owner_id", "enabled"):
            if name in changes and changes[name] is not None:
                setattr(job, name, changes[name])
        if "tz" in changes:
            job.tz = changes["tz"] or None  # None: back to UTC
        if "workspace_id" in changes:
            job.workspace_id = changes["workspace_id"] or None
        if "fresh_copy" in changes:
            job.fresh_copy = bool(changes["fresh_copy"])
        job.fresh_copy = bool(job.fresh_copy and job.workspace_id)
        if job.owner_id is None:
            job.enabled = False  # never runs for no one
        elif job.note == NO_OWNER_NOTE:
            job.note = None
        job.next_run = self._next_run_time(job.cron, job.tz) if job.enabled else None
        if job.id not in self._queued:  # a run still waiting keeps the time it waits from
            job.due = job.next_run
        self._persist(job)
        return job

    async def remove_job(self, job_id: str) -> bool:
        """Remove a scheduled job"""
        if job_id in self.jobs:
            del self.jobs[job_id]
            self._runs.pop(job_id, None)
            self._last_due.pop(job_id, None)
            if self.store is not None:
                self.store.delete_job(job_id)  # its run history goes with it
            return True
        return False

    def runs(self, job_id: str, limit: int = RUNS_KEPT) -> list[dict]:
        """The job's last runs, newest first (at most ``RUNS_KEPT``)."""
        return [dict(run) for run in self._runs.get(job_id, [])[: max(0, limit)]]

    def _record_run(self, job: ScheduledJob, at: datetime, result: object,
                    error: str | None, outcome: str | None = None,
                    late: str | None = None) -> None:  # fmt: skip
        if outcome is not None:
            detail: str | None = error
        elif error is not None:
            outcome, detail = "failed", error[:300]
        else:
            outcome, detail = run_outcome(result)
        data = result if isinstance(result, dict) else {}
        run = {
            "job_id": job.id,
            "owner_id": job.owner_id,
            "at": at.isoformat(),
            "outcome": outcome,
            "detail": detail,
            "chat_id": data.get("chat_id") or None,
            "chat_erased": False,
            "run_record": data.get("run_record") or None,
            "agent": data.get("agent_name") or None,
            "note": " ".join(n for n in (data.get("agent_note"), late) if n) or None,
        }
        # Newest first by when each run was due: a long run is recorded when it ends,
        # after the skips it caused, and still sorts before them.
        kept = sorted([run, *self._runs.get(job.id, [])], key=lambda r: r["at"], reverse=True)
        self._runs[job.id] = kept[:RUNS_KEPT]
        if self.store is not None:
            self.store.add_run(run, RUNS_KEPT)

    def forget_chat(self, owner_id: str, chat_id: str) -> int:
        """A chat its owner erased (Mahw): their runs that point at it point nowhere and
        say it was erased. Returns how many runs changed."""
        changed = 0
        for job_id, runs in self._runs.items():
            job = self.jobs.get(job_id)
            if job is None or job.owner_id != owner_id:
                continue
            for run in runs:
                if run.get("chat_id") == chat_id:
                    run["chat_id"], run["chat_erased"] = None, True
                    changed += 1
        if self.store is not None:
            self.store.erase_chat(owner_id, chat_id)
        return changed

    async def set_job_enabled(self, job_id: str, enabled: bool) -> bool:
        """Enable or pause a scheduled job"""
        job = await self.update_job(job_id, enabled=enabled)
        if job is None:
            return False
        logger.info(f"[QADR] Job {'enabled' if job.enabled else 'paused'}: {job.name}")
        return job.enabled == enabled

    async def start(self):
        """Start the scheduler loop"""
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._scheduler_loop())
        logger.info("[QADR] Scheduler started")

    async def stop(self):
        """Stop the scheduler"""
        self._running = False
        if self._task:
            self._task.cancel()
        logger.info("[QADR] Scheduler stopped")

    def pending(self) -> list[ScheduledJob]:
        """Jobs that will run: switched on, scheduled and owned."""
        return [job for job in self.jobs.values() if job.enabled and job.next_run and job.owner_id]

    def start_due(self, now: datetime | None = None) -> list[asyncio.Task]:
        """Start every pending job whose time has come, each as its owner, without
        waiting for any of them. Each job runs once at a time: one still running when it
        comes due again is skipped, and its run history says so. Runs wait for a slot
        (``runs_per_person()``, ``runs_at_once()``) before they start; a job that comes
        due again while its run still waits is not dropped: that one run serves both.
        A job due sooner than its owner's minimum interval after its last run waits
        for its first time after that (``set_pacing``)."""
        now = now or datetime.now(UTC)
        started: list[asyncio.Task] = []
        for job in self.pending():
            due = datetime.fromisoformat(cast(str, job.next_run))
            if now < due:
                continue
            held = self._held_until(job, due)
            if held is not None:
                logger.info("[QADR] Job %s held to its minimum interval until %s", job.id, held)
                job.next_run = held
                if job.id not in self._queued:
                    self._note_due(job, held)
                continue
            came_due = job.next_run
            job.next_run = self._next_run_time(job.cron, job.tz)
            if job.id in self._queued:
                self._queued[job.id] += 1
                self._last_due[job.id] = due
                logger.info("[QADR] Job %s came due again while its run waits", job.id)
                continue
            if job.id in self._in_flight:
                logger.info("[QADR] Job %s skipped: its last run has not finished", job.id)
                self._record_run(job, now, None, SKIPPED, outcome="skipped")
                self._note_due(job, job.next_run)
                continue
            self._queued[job.id] = 0
            self._last_due[job.id] = due
            self._note_due(job, came_due)  # waiting from then until its run starts
            task = asyncio.create_task(self._run(job, now))
            self._in_flight[job.id] = task
            task.add_done_callback(functools.partial(self._finished, job.id))
            started.append(task)
        return started

    def _held_until(self, job: ScheduledJob, due: datetime) -> str | None:
        """The time ``job`` waits for when it came due sooner than its owner's minimum
        interval after its last run; None when it may run. Read on the job's own clock,
        as the schedule was checked when it was saved, so only a minimum raised since
        holds a run back (a clock change never does)."""
        least = self._pacing(cast(str, job.owner_id)) if self._pacing else None
        last = self._last_due.get(job.id) or _moment(job.last_run)
        if not least or last is None:
            return None
        zone = ZoneInfo(job.tz) if job.tz else UTC

        def wall(moment: datetime) -> datetime:
            return moment.astimezone(zone).replace(tzinfo=None, second=0, microsecond=0)

        allowed = wall(last) + timedelta(minutes=least)
        if wall(due) >= allowed:
            return None
        after = (allowed - timedelta(seconds=1)).replace(tzinfo=zone)
        return self._next_run_time(job.cron, job.tz, after=after)

    def _finished(self, job_id: str, task: asyncio.Task) -> None:
        if self._in_flight.get(job_id) is task:
            del self._in_flight[job_id]
            self._queued.pop(job_id, None)  # a run cancelled before it ever waited

    async def run_due(self, now: datetime | None = None) -> tuple[int, list[str]]:
        """Run every pending job whose time has come (see :meth:`start_due`) and wait
        for those runs. Returns how many started and the errors met."""
        started = self.start_due(now)
        errors = [error for error in await asyncio.gather(*started) if error]
        return len(started), errors

    def _still_to_run(self, job: ScheduledJob, owner: str, now: datetime) -> ScheduledJob | None:
        """The job as saved now, when its run, which waited for a slot, may go ahead: None
        when it was deleted, given to someone else or switched off meanwhile (switched
        off, its history says so)."""
        current = self.jobs.get(job.id)
        if current is None or current.owner_id != owner:
            logger.info("[QADR] Job %s not run: deleted or not %s's any more", job.id, owner)
            if current is not None:
                self._note_due(current, current.next_run)  # passed over, never missed
            return None
        if not current.enabled:
            logger.info("[QADR] Job %s not run: switched off while it waited", job.id)
            self._record_run(current, now, None, PAUSED_WHILE_WAITING, outcome="skipped")
            return None
        return current

    async def _run(self, job: ScheduledJob, now: datetime) -> str | None:
        """One run of ``job``, due at ``now``, as its owner; the error met, if any. It
        runs the job as saved when its slot comes (task, agent and project)."""
        logger.info("[QADR] Executing job %s", job.id)
        message: str | None = None
        if self._executor:
            owner = cast(str, job.owner_id)
            result: object = None
            error: str | None = None
            waiting = asyncio.get_running_loop().time()
            try:
                held_by = await self._slots.acquire(owner)
            finally:
                again = self._queued.pop(job.id, 0)
            current = self._still_to_run(job, owner, now)
            if current is None:
                self._slots.release(owner)
                return None
            job = current
            self._note_due(job, job.next_run)  # started: a restart now misses nothing
            # A job on a project names it; any other is called as it always was.
            project = (
                {
                    "workspace_id": job.workspace_id,
                    "fresh_copy": job.fresh_copy,
                    "job_id": job.id,  # a fresh copy names the job that made it
                }
                if job.workspace_id
                else {}
            )
            late = (
                late_note(held_by, asyncio.get_running_loop().time() - waiting, again)
                if held_by
                else None
            )
            running = _running_job.set(job.id)
            try:
                result = await self._executor(job.task, job.agent_id, job.owner_id, **project)
            except Exception as e:
                message = f"Job {job.name} failed: {e}"
                logger.error("[QADR] Job %s failed: %s", job.id, e)
                error = failure(e)[1]
            finally:
                _running_job.reset(running)
                self._slots.release(owner)
            if self.jobs.get(job.id) is job:  # a job removed while it ran keeps no history
                self._record_run(job, now, result, error, late=late)
        job.last_run = now.isoformat()
        job.run_count += 1
        if self.jobs.get(job.id) is job:
            self._persist(job)
        return message

    async def _scheduler_loop(self):
        """Main scheduler loop: every 60 seconds it starts what is due; runs go on
        side by side and never hold up the next minute's check."""
        while self._running:
            try:
                self.start_due(datetime.now(UTC))
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"[QADR] Scheduler error: {e}")

            await asyncio.sleep(60)  # Check every minute

    def _next_run_time(self, cron: str, tz: str | None = None, *,
                       after: datetime | None = None) -> str | None:  # fmt: skip
        """The next run after now (or ``after``), the cron read on the owner's clock (``tz``)."""
        try:
            return next_run_after(cron, tz, after or datetime.now(UTC))
        except ImportError:
            logger.warning("[QADR] croniter not installed, using 1-hour interval")
            return (datetime.now(UTC) + timedelta(hours=1)).isoformat()
        except Exception as e:
            logger.error(f"[QADR] Invalid cron: {cron}: {e}")
            return None

    def add_heartbeat(self, interval_minutes: int = 5, callback: Callable | None = None):
        """Add a heartbeat that runs alongside cron jobs.

        The heartbeat fires every *interval_minutes* and invokes *callback*
        (if provided) with the list of pending/due jobs.  Results are also
        forwarded to the configured executor when appropriate.
        """
        self._heartbeat = HeartbeatScheduler(
            interval_minutes=interval_minutes,
            callback=callback,
            scheduler=self,
        )
        logger.info(f"[QADR] Heartbeat attached (interval={interval_minutes}m)")
        return self._heartbeat

    def list_jobs(self) -> list[dict]:
        """List all scheduled jobs"""
        return [job.to_dict() for job in self.jobs.values()]


# ---------------------------------------------------------------------------
# Heartbeat Scheduler
# ---------------------------------------------------------------------------


@dataclass
class HeartbeatEntry:
    """Audit record for a single heartbeat tick."""

    timestamp: str
    pending_jobs: int
    due_jobs_executed: int
    errors: list[str] = field(default_factory=list)


class HeartbeatScheduler:
    """
    Proactive heartbeat that runs at a configurable interval.

    On each tick it:
      1. Checks for pending scheduled jobs in the parent QadrScheduler.
      2. Executes any jobs that are due.
      3. Logs the heartbeat to an internal audit trail.
      4. Invokes an optional callback with a summary dict.

    Fully async-compatible — use ``await start()`` / ``await stop()``.
    """

    def __init__(
        self,
        interval_minutes: int = 5,
        callback: Callable | None = None,
        scheduler: Optional["QadrScheduler"] = None,
    ):
        self.interval_minutes = interval_minutes
        self._callback = callback
        self._scheduler = scheduler
        self._running = False
        self._task: asyncio.Task | None = None
        self._audit_log: list[HeartbeatEntry] = []

    # -- public API ---------------------------------------------------------

    async def start(self):
        """Start the heartbeat loop."""
        if self._running:
            logger.warning("[HEARTBEAT] Already running")
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info(f"[HEARTBEAT] Started (every {self.interval_minutes}m)")

    async def stop(self):
        """Stop the heartbeat loop gracefully."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("[HEARTBEAT] Stopped")

    @property
    def is_running(self) -> bool:
        return self._running

    def get_audit_log(self) -> list[dict]:
        """Return the heartbeat audit trail as a list of dicts."""
        return [
            {
                "timestamp": e.timestamp,
                "pending_jobs": e.pending_jobs,
                "due_jobs_executed": e.due_jobs_executed,
                "errors": e.errors,
            }
            for e in self._audit_log
        ]

    # -- internals ----------------------------------------------------------

    async def _loop(self):
        """Core heartbeat loop."""
        interval_seconds = self.interval_minutes * 60
        while self._running:
            try:
                summary = await self._tick()
                if self._callback:
                    try:
                        result = self._callback(summary)
                        # Support both sync and async callbacks
                        if asyncio.iscoroutine(result):
                            await result
                    except Exception as exc:
                        logger.error(f"[HEARTBEAT] Callback error: {exc}")
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error(f"[HEARTBEAT] Loop error: {exc}")

            await asyncio.sleep(interval_seconds)

    async def _tick(self) -> dict:
        """Execute a single heartbeat tick."""
        now = datetime.now(UTC)
        errors: list[str] = []
        due_executed = 0
        pending_count = 0

        if self._scheduler:
            # The scheduler runs due jobs itself, each as its owner (never ownerless).
            pending_count = len(self._scheduler.pending())
            due_executed, errors = await self._scheduler.run_due(now)

        entry = HeartbeatEntry(
            timestamp=now.isoformat(),
            pending_jobs=pending_count,
            due_jobs_executed=due_executed,
            errors=errors,
        )
        self._audit_log.append(entry)

        summary = {
            "timestamp": entry.timestamp,
            "pending_jobs": entry.pending_jobs,
            "due_jobs_executed": entry.due_jobs_executed,
            "errors": entry.errors,
        }
        logger.info(
            f"[HEARTBEAT] tick — pending={pending_count} "
            f"executed={due_executed} errors={len(errors)}"
        )
        return summary
