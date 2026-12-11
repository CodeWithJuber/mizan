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
# A run that raised: its code in plain words; the exception's own text goes to the log.
RUN_FAILED = "This run could not finish ({code}). The details are in the server's log."
_CODE = re.compile(r"^[a-z][a-z_]{1,40}$")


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


# How far ahead a schedule is read for its shortest gap and its first run: a year and a
# little more covers every month and weekday; the fire count bounds a minute-by-minute one.
_LOOK_AHEAD = timedelta(days=400)
_LOOK_FIRES = 1000
_FROM = datetime(2026, 1, 1)


def shortest_gap(cron: str) -> float | None:
    """The fewest minutes between two runs of ``cron`` within a year (read on UTC's
    clock, where no hour comes twice); None when it runs at most once in that year."""
    from croniter import croniter

    fires = croniter(cron, _FROM)
    last = cast(datetime, fires.get_next(datetime))
    shortest: float | None = None
    for _ in range(_LOOK_FIRES):
        moment = cast(datetime, fires.get_next(datetime))
        if moment - _FROM > _LOOK_AHEAD:
            break
        gap = (moment - last).total_seconds() / 60
        shortest = gap if shortest is None else min(shortest, gap)
        if shortest <= 1:
            break
        last = moment
    return shortest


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
    ``runs_at_once()`` in all. Waiters are served in the order they came, except that
    one whose owner is at their own limit lets the next person's run go first, so one
    person's backlog never holds up anyone else's job."""

    def __init__(self) -> None:
        self.by_owner: dict[str, int] = {}
        self.total = 0
        self._waiting: list[tuple[str, asyncio.Future[None]]] = []

    def _free(self, owner: str) -> bool:
        return self.total < runs_at_once() and self.by_owner.get(owner, 0) < runs_per_person()

    def _take(self, owner: str) -> None:
        self.total += 1
        self.by_owner[owner] = self.by_owner.get(owner, 0) + 1

    def _wake(self) -> None:
        still: list[tuple[str, asyncio.Future[None]]] = []
        for owner, waiter in self._waiting:
            if waiter.done():
                continue  # cancelled while it waited
            if self._free(owner):
                self._take(owner)
                waiter.set_result(None)
            else:
                still.append((owner, waiter))
        self._waiting = still

    async def acquire(self, owner: str) -> None:
        waiter: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._waiting.append((owner, waiter))
        self._wake()
        try:
            await waiter
        except asyncio.CancelledError:
            if waiter.done() and not waiter.cancelled():
                self.release(owner)  # given a slot as it was cancelled: hand it on
            raise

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

    def set_executor(self, executor: Callable):
        """Set the function to execute scheduled tasks"""
        self._executor = executor

    def load(self, store: "AutomationStore") -> int:
        """Keep jobs in ``store`` from now on, and take back the ones it holds.
        A job without an owner comes back switched off, with a note."""
        self.store = store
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
            )
            if job.owner_id is None and (job.enabled or job.note != NO_OWNER_NOTE):
                job.enabled, job.note = False, NO_OWNER_NOTE
                logger.warning(
                    "[QADR] Job %s (%s) has no owner: loaded switched off", job.id, job.name
                )
                self._persist(job)
            job.next_run = self._next_run_time(job.cron, job.tz) if job.enabled else None
            self.jobs[job.id] = job
            self._runs[job.id] = store.runs(job.id, RUNS_KEPT)
            loaded += 1
        if loaded:
            logger.info(f"[QADR] {loaded} scheduled jobs loaded")
        return loaded

    def _persist(self, job: ScheduledJob) -> None:
        if self.store is not None:
            self.store.save_job(job.row())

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
        self._persist(job)
        return job

    async def remove_job(self, job_id: str) -> bool:
        """Remove a scheduled job"""
        if job_id in self.jobs:
            del self.jobs[job_id]
            self._runs.pop(job_id, None)
            if self.store is not None:
                self.store.delete_job(job_id)  # its run history goes with it
            return True
        return False

    def runs(self, job_id: str, limit: int = RUNS_KEPT) -> list[dict]:
        """The job's last runs, newest first (at most ``RUNS_KEPT``)."""
        return [dict(run) for run in self._runs.get(job_id, [])[: max(0, limit)]]

    def _record_run(self, job: ScheduledJob, at: datetime, result: object,
                    error: str | None, outcome: str | None = None) -> None:  # fmt: skip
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
            "note": data.get("agent_note") or None,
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
        (``runs_per_person()``, ``runs_at_once()``) before they start."""
        now = now or datetime.now(UTC)
        started: list[asyncio.Task] = []
        for job in self.pending():
            if now < datetime.fromisoformat(cast(str, job.next_run)):
                continue
            job.next_run = self._next_run_time(job.cron, job.tz)
            if job.id in self._in_flight:
                logger.info("[QADR] Job %s skipped: its last run has not finished", job.id)
                self._record_run(job, now, None, SKIPPED, outcome="skipped")
                continue
            task = asyncio.create_task(self._run(job, now))
            self._in_flight[job.id] = task
            task.add_done_callback(functools.partial(self._finished, job.id))
            started.append(task)
        return started

    def _finished(self, job_id: str, task: asyncio.Task) -> None:
        if self._in_flight.get(job_id) is task:
            del self._in_flight[job_id]

    async def run_due(self, now: datetime | None = None) -> tuple[int, list[str]]:
        """Run every pending job whose time has come (see :meth:`start_due`) and wait
        for those runs. Returns how many started and the errors met."""
        started = self.start_due(now)
        errors = [error for error in await asyncio.gather(*started) if error]
        return len(started), errors

    async def _run(self, job: ScheduledJob, now: datetime) -> str | None:
        """One run of ``job``, due at ``now``, as its owner; the error met, if any."""
        logger.info("[QADR] Executing job %s", job.id)
        message: str | None = None
        if self._executor:
            owner = cast(str, job.owner_id)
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
            result: object = None
            error: str | None = None
            await self._slots.acquire(owner)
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
                self._record_run(job, now, result, error)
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

    def _next_run_time(self, cron: str, tz: str | None = None) -> str | None:
        """The next run after now, the cron read on the owner's clock (``tz``)."""
        try:
            return next_run_after(cron, tz, datetime.now(UTC))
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
