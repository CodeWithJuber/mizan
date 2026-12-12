"""A selected project is bound by authenticated chat code, never by model arguments."""

import threading
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar

from fastapi import HTTPException

from security.auth import current_user_id

from .store import WorkspaceStore

_selected: ContextVar[str | None] = ContextVar("coding_workspace", default=None)
_chat_session: ContextVar[str | None] = ContextVar("workspace_chat_session", default=None)
# The checkpoint kept of a project before this run's message (a chat turn, a job): what
# an approval card may promise Rewind goes back to. None when it was not made.
_turn_checkpoint: ContextVar[tuple[str, str] | None] = ContextVar(
    "workspace_turn_checkpoint", default=None
)
# Projects a chat run is working in right now, so a delete or restore waits for it.
_running: Counter[tuple[str, str]] = Counter()
_running_lock = threading.Lock()
# Projects a background job holds alone (``claimed``): no chat starts in one meanwhile.
_claims: Counter[tuple[str, str]] = Counter()
# The claims this run holds. A ContextVar, so the job's own nested bindings (Tadbir's
# hand-off) and its sub-agents' tasks and threads carry it; a chat request does not.
_holding: ContextVar[frozenset[tuple[str, str]]] = ContextVar(
    "workspace_claims", default=frozenset()
)

PROJECT_CLAIMED = "A background job is working in this project. Send your message when it finishes."


class ProjectClaimed(HTTPException):
    """A chat refused while a background job holds the project (409 ``project_claimed``)."""

    def __init__(self) -> None:
        super().__init__(409, {"code": "project_claimed", "message": PROJECT_CLAIMED})


def _claimed_elsewhere(key: tuple[str, str]) -> bool:
    """Held by a job that is not this run (call under ``_running_lock``)."""
    return _claims.get(key, 0) > 0 and key not in _holding.get()


def refuse_if_claimed(owner_id: str, workspace_id: str) -> None:
    """Before a chat starts in a project: refused while a background job holds it."""
    with _running_lock:
        if _claimed_elsewhere((owner_id, workspace_id)):
            raise ProjectClaimed()


@contextmanager
def running_in(owner_id: str, workspace_id: str | None):
    """Mark a project busy for the length of a run (nothing when no project is bound).
    Refused (``ProjectClaimed``) while a background job holds the project, unless this
    is that job's own run: two runs never edit one project's files at once."""
    if not workspace_id:
        yield
        return
    key = (owner_id, workspace_id)
    with _running_lock:
        if _claimed_elsewhere(key):
            raise ProjectClaimed()
        _running[key] += 1
    try:
        yield
    finally:
        with _running_lock:
            _running[key] -= 1
            if _running[key] <= 0:
                del _running[key]


def busy(owner_id: str, workspace_id: str) -> bool:
    with _running_lock:
        return _running.get((owner_id, workspace_id), 0) > 0


def refuse_if_busy(owner_id: str, workspace_id: str, action: str) -> None:
    if busy(owner_id, workspace_id):
        raise HTTPException(409, f"A chat is working in this project; {action} when it finishes")


@contextmanager
def claimed(owner_id: str, workspace_id: str, action: str):
    """Mark a project busy for a run that must start alone in it (a background job):
    refused at once, as a delete is, while another run works in it. Checked and marked
    under one lock, so two jobs never both start in one project, and while the job holds
    it no chat starts there (``running_in`` refuses with ``ProjectClaimed``)."""
    key = (owner_id, workspace_id)
    with _running_lock:
        if _running.get(key, 0) > 0:
            raise HTTPException(
                409, f"A chat or job is working in this project; {action} when it finishes"
            )
        _running[key] += 1
        _claims[key] += 1
    before = _holding.set(_holding.get() | {key})
    try:
        yield
    finally:
        # Freed first: a reset that fails (ended in another context) must not leave the
        # project locked until a restart.
        with _running_lock:
            _running[key] -= 1
            if _running[key] <= 0:
                del _running[key]
            _claims[key] -= 1
            if _claims[key] <= 0:
                del _claims[key]
        _holding.reset(before)


def bind_chat_session(session_id: str | None):
    return _chat_session.set(session_id)


def reset_chat_session(token):
    _chat_session.reset(token)


def current_chat_session() -> str | None:
    """The chat session bound by the authenticated route for this run, if any."""
    return _chat_session.get()


def artifact_session(session_id: str) -> str:
    bound = _chat_session.get()
    if bound and session_id and bound != session_id:
        raise HTTPException(403, "Artifacts belong to the current chat session")
    result = bound or session_id
    if not result:
        raise HTTPException(422, "A chat session is required to publish an artifact")
    return result


def authorize_owned_workspace(workspace_id: str, owner_id: str) -> dict:
    store = WorkspaceStore(owner_id)
    return store._metadata(store.project(workspace_id))


def bind_workspace(workspace_id: str | None):
    return _selected.set(workspace_id)


def reset_workspace(token):
    _selected.reset(token)


def bind_turn_checkpoint(workspace_id: str, checkpoint_id: str):
    return _turn_checkpoint.set((workspace_id, checkpoint_id))


def reset_turn_checkpoint(token):
    _turn_checkpoint.reset(token)


def turn_checkpoint(workspace_id: str | None) -> str | None:
    """The checkpoint this run kept of ``workspace_id`` before its message, if it kept
    one. An older checkpoint is no promise: this one may have failed to save."""
    kept = _turn_checkpoint.get()
    return kept[1] if kept and workspace_id and kept[0] == workspace_id else None


def bound_workspace_id() -> str | None:
    """Return the server-bound project for tool-policy checks, never a model argument."""
    return _selected.get()


def selected_workspace(workspace_id: str | None) -> str:
    selected = _selected.get()
    if selected and workspace_id and selected != workspace_id:
        raise HTTPException(403, "This chat is scoped to its selected project")
    result = workspace_id or selected
    if not result:
        raise HTTPException(422, "Select or create a coding project first")
    authorize_owned_workspace(result, current_user_id() or "")
    return result
