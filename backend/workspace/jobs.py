"""Background coding jobs (docs/task-queue.md, docs/automation.md): a queued task or a
scheduled job may name one of its owner's projects, and may run on a fresh copy of it.

- The owner is checked when the job is saved (``check_saved``) and again when it runs
  (``bound``). Every project lives under its owner's own root, so an id that is not
  theirs, or a project deleted since, is not found: the run fails with a clear error
  (``ProjectUnavailable``) before anything is touched.
- ``fresh_copy``: the run works on a new project of the same owner, a copy of the
  source's files made when the run starts (``WorkspaceStore.copy_project``: no ``.git``,
  the source's protected paths, rules, goal, defaults and cap kept). It counts against
  the owner's project quota: refused at save when they are at it, and at run when they
  reached it since.
- Without it, a project another run is working in refuses the job (``claimed``).
- The run is bound as a chat turn is: the project bound for the tools, marked busy, its
  cap per run in force, and a checkpoint before it (so its changes can be undone).
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator, Callable
from contextlib import ExitStack, asynccontextmanager
from datetime import UTC, datetime

from fastapi import HTTPException

from .context import (
    authorize_owned_workspace,
    bind_turn_checkpoint,
    bind_workspace,
    claimed,
    reset_turn_checkpoint,
    reset_workspace,
    running_in,
)
from .store import WorkspaceStore

logger = logging.getLogger("mizan.workspace.jobs")

NAME_LIMIT = 100
# The end of a name ``copy_name`` gives: how a copy made before copies named their
# job is told from a copy the person made themselves (D-0080).
_COPY_SUFFIX = re.compile(r" \(job \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC\)\Z")


class ProjectUnavailable(RuntimeError):
    """The job's project cannot be used for this run; nothing was touched. Its message
    is written for the job's owner, so a run's history and chat say it as it is."""

    code = "project_unavailable"

    @property
    def public(self) -> str:
        return str(self)


def copy_name(source: str, when: datetime | None = None) -> str:
    """ "<source name> (job <UTC date-time>)", the source's name shortened to fit 100."""
    stamp = (when or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%d %H:%M")
    suffix = f" (job {stamp} UTC)"
    return source.strip()[: NAME_LIMIT - len(suffix)] + suffix


def check_saved(owner_id: str, workspace_id: str | None, fresh_copy: bool) -> None:
    """When a job is saved: the project is the owner's (404 otherwise), and a fresh
    copy has room under the owner's project quota (413)."""
    if not workspace_id:
        if fresh_copy:
            raise HTTPException(422, "Choose a project to run on a fresh copy of")
        return
    authorize_owned_workspace(workspace_id, owner_id)
    if fresh_copy:
        WorkspaceStore(owner_id).check_quota()


def _unavailable(exc: HTTPException, what: str) -> ProjectUnavailable:
    if exc.status_code == 404:
        return ProjectUnavailable(
            "The job's project is no longer available (deleted, or not yours): not run"
        )
    # A typed refusal ({code, message}) says its message, never its dict.
    detail = exc.detail.get("message") if isinstance(exc.detail, dict) else exc.detail
    return ProjectUnavailable(f"{what}: {detail}")


def _drop_unstarted(store: WorkspaceStore, target: str, started: Callable[[], bool]) -> None:
    if started():
        return
    try:
        store.remove(target)
    except Exception:  # noqa: BLE001 - the run's own error is what the caller sees
        logger.warning("A fresh copy %s whose job never started was not removed", target)


@asynccontextmanager
async def bound(
    owner_id: str,
    workspace_id: str,
    fresh_copy: bool,
    origin: str,
    job_id: str | None = None,
) -> AsyncIterator[dict]:
    """When a job runs: check the project again, copy it if asked, and bind it for the
    run as a chat turn does. Yields what the result tells about the project. A copy
    made for a scheduled job names it (``job_id``), so its old copies can be found."""
    from api import iqtisad

    try:
        source = authorize_owned_workspace(workspace_id, owner_id)
    except HTTPException as exc:
        raise _unavailable(exc, "The job's project cannot be used") from None
    store = WorkspaceStore(owner_id)
    started = False
    with ExitStack() as stack:
        if fresh_copy:
            try:
                copy = await asyncio.to_thread(
                    store.copy_project,
                    workspace_id,
                    copy_name(str(source.get("name") or "")),
                    job_id,
                )
            except HTTPException as exc:
                raise _unavailable(exc, "A fresh copy of the job's project was not made") from None
            target = str(copy["id"])
            project = {
                "id": target,
                "name": copy["name"],
                "fresh_copy": True,
                "copied_from": workspace_id,
            }
            # A copy whose run never started holds nothing to review: removed, so it
            # does not take a place in the owner's quota. Once the run starts it is kept.
            stack.callback(_drop_unstarted, store, target, lambda: started)
            stack.enter_context(running_in(owner_id, target))
        else:
            try:
                stack.enter_context(claimed(owner_id, workspace_id, "run the job"))
            except HTTPException as exc:
                raise _unavailable(exc, "The job did not run") from None
            target = workspace_id
            project = {"id": target, "name": source.get("name"), "fresh_copy": False}
        settings = store.settings(target)
        token = bind_workspace(target)
        stack.callback(reset_workspace, token)
        stack.enter_context(iqtisad.project_cap(settings["run_usd"]))
        try:
            saved = await asyncio.to_thread(
                store.checkpoint,
                target,
                f"Before a background job ({origin})",
                kind="turn",
                origin={"job": origin},
            )
        except Exception:  # noqa: BLE001 - as a chat turn: reported, and the run goes on
            logger.warning("Checkpoint before a %s job failed for %s", origin, target)
        else:
            # What an approval of this run may promise Rewind goes back to.
            kept = bind_turn_checkpoint(target, saved["id"])
            stack.callback(reset_turn_checkpoint, kept)
        started = True
        yield project


def job_copies(owner_id: str, job_id: str, source_id: str | None, legacy: bool) -> list[dict]:
    """The owner's projects a scheduled job's runs made, newest first.

    A copy names its job (``copy_project(job=)``). One made before copies did counts
    only when ``legacy`` (the caller found this job the owner's only fresh-copy job on
    ``source_id``), it names no job, was copied from ``source_id`` and still carries the
    name a job's copy is given (D-0080). Only ``owner_id``'s own projects are read.
    """
    found = []
    for item in WorkspaceStore(owner_id).list():
        if item.get("reserved"):
            continue
        named = item.get("job")
        if named:
            if named != job_id:
                continue
        elif not (
            legacy
            and source_id
            and item.get("copied_from") == source_id
            and _COPY_SUFFIX.search(str(item.get("name") or ""))
        ):
            continue
        found.append(item)
    found.sort(
        key=lambda item: (
            str(item.get("created_at") or ""),
            str(item.get("name") or ""),
            item["id"],
        ),
        reverse=True,
    )
    return found
