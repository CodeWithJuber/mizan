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
from collections.abc import AsyncIterator
from contextlib import ExitStack, asynccontextmanager
from datetime import UTC, datetime

from fastapi import HTTPException

from .context import (
    authorize_owned_workspace,
    bind_workspace,
    claimed,
    reset_workspace,
    running_in,
)
from .store import WorkspaceStore

logger = logging.getLogger("mizan.workspace.jobs")

NAME_LIMIT = 100


class ProjectUnavailable(RuntimeError):
    """The job's project cannot be used for this run; nothing was touched."""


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
    return ProjectUnavailable(f"{what}: {exc.detail}")


@asynccontextmanager
async def bound(
    owner_id: str, workspace_id: str, fresh_copy: bool, origin: str
) -> AsyncIterator[dict]:
    """When a job runs: check the project again, copy it if asked, and bind it for the
    run as a chat turn does. Yields what the result tells about the project."""
    from api import iqtisad

    try:
        source = authorize_owned_workspace(workspace_id, owner_id)
    except HTTPException as exc:
        raise _unavailable(exc, "The job's project cannot be used") from None
    store = WorkspaceStore(owner_id)
    with ExitStack() as stack:
        if fresh_copy:
            try:
                copy = await asyncio.to_thread(
                    store.copy_project, workspace_id, copy_name(str(source.get("name") or ""))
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
            await asyncio.to_thread(
                store.checkpoint,
                target,
                f"Before a background job ({origin})",
                kind="turn",
                origin={"job": origin},
            )
        except Exception:  # noqa: BLE001 - as a chat turn: reported, and the run goes on
            logger.warning("Checkpoint before a %s job failed for %s", origin, target)
        yield project
