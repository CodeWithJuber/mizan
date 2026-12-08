"""Deleting an account: every store that holds anything of the person, then the account.

Each step is one store, written so that running it again finishes the job (a missing
file, table or row is not an error). The steps run in order and the account is removed
last: when a step fails the others still run, the account stays so the person can sign
in and try again, and the caller answers 503 naming the steps (never content). The
record of the deletion keeps counts per store and nothing of the person.

The list is ``STEPS``; ``docs/accounts.md`` ("What deleting your account erases")
describes each one. A new store that holds a person's data gets its step here and a
case in ``tests/test_account_deletion.py``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from memory import mahw

logger = logging.getLogger("mizan.erasure")

# People whose deletion is running now (a second request is refused, not queued).
_RUNNING: set[str] = set()


@dataclass
class Targets:
    """What the steps need from the running server; ``api.main`` builds it."""

    user_id: str
    memory: Any  # the chat database's memory system
    private: Any  # the person's own memory system
    scheduler: Any
    triggers: Any
    task_queue: Any
    delete_agents: Callable[[str], Awaitable[int]]
    drop_live: Callable[[str], None]  # in-memory copies: caches, live runs, agent copies
    forget_session: Callable[[str, str], None]  # a chat's in-memory state


Step = tuple[str, Callable[[Targets], Awaitable[int]]]


def _sql(path: str, table: str, column: str, value: str) -> int:
    # Names are fixed by the callers below; only the value is a parameter.
    return int(mahw._run(path, f"DELETE FROM {table} WHERE {column} = ?", (value,)))  # noqa: S608


def _tables(path: str, pairs: tuple[tuple[str, str], ...], value: str) -> int:
    return sum(_sql(path, table, column, value) for table, column in pairs)


def _folder(path: Any) -> int:
    folder = path
    if not folder.exists():
        return 0
    count = max(1, sum(1 for _ in folder.rglob("*")))
    shutil.rmtree(folder)
    return count


# ── the steps ────────────────────────────────────────────────────────────


async def _watchers(t: Targets) -> int:
    from automation import muraqabah

    store = muraqabah.default_store()
    count = 0
    for watcher in await asyncio.to_thread(store.watchers, t.user_id):
        count += int(await asyncio.to_thread(store.erase, t.user_id, watcher["id"]))
    count += _tables(
        store.path,
        (("notices", "owner_id"), ("attention", "owner_id"), ("places", "owner_id")),
        t.user_id,
    )
    return count


async def _chats(t: Targets) -> int:
    from api import artifacts
    from security.approvals import held_store

    ids = [
        str(row[0])
        for row in mahw._select(
            t.memory.db_path,
            "SELECT session_id FROM chat_sessions WHERE owner_id = ?",
            (t.user_id,),
        )
    ]
    for session_id in ids:
        await mahw.erase_chat(
            chat_db=t.memory.db_path,
            artifacts_db=artifacts._db_path(),
            private=t.private,
            owner=t.user_id,
            session_id=session_id,
            held_db=held_store().path,
        )
        t.forget_session(t.user_id, session_id)
    return len(ids)


async def _chat_records(t: Targets) -> int:
    path = t.memory.db_path
    return _tables(
        path,
        (
            ("chat_preferences", "owner_id"),
            ("chat_stream_requests", "owner_id"),
            ("chat_sessions", "owner_id"),
        ),
        t.user_id,
    )


async def _audit(t: Targets) -> int:
    """Security events kept in the chat database that name the person (sign-ins,
    tool checks); the in-process event list lives only until the server restarts."""
    return int(
        mahw._run(
            t.memory.db_path,
            "DELETE FROM audit_log WHERE user_id = ? OR instr(details, ?) > 0",
            (t.user_id, json.dumps(t.user_id)),
        )
    )


async def _session_state(t: Targets) -> int:
    """Every chat's plan file of the person, also of chats with no chat_sessions row
    (the chats step reaches only those with one)."""
    from agents import session_state

    return await asyncio.to_thread(_folder, session_state._path(t.user_id, "x").parent)


async def _artifacts(t: Targets) -> int:
    from api import artifacts

    path = artifacts._db_path()
    return _tables(path, (("artifact_versions", "user_id"), ("artifacts", "user_id")), t.user_id)


async def _agents(t: Targets) -> int:
    return await t.delete_agents(t.user_id)


async def _private_folder(t: Targets) -> int:
    t.drop_live(t.user_id)
    return await asyncio.to_thread(_folder, mahw.private_dir(t.user_id))


async def _projects(t: Targets) -> int:
    from api.coding_workspace import remove_project
    from workspace.store import WorkspaceStore

    store = WorkspaceStore(t.user_id)
    projects = [item["id"] for item in await asyncio.to_thread(store.list)]
    for project_id in projects:
        await remove_project(t.user_id, project_id)
    await asyncio.to_thread(_folder, store.root)
    return len(projects)


async def _connectors(t: Targets) -> int:
    from connectors import store
    from connectors.manager import manager

    servers = store.list_servers(t.user_id)
    for server in servers:
        try:
            await asyncio.wait_for(manager.signout(t.user_id, server["id"]), 15)
        except Exception:  # noqa: BLE001 - a remote that will not answer must not keep the data
            logger.warning("A connector could not be signed out while erasing an account")
            await manager.disconnect(t.user_id, server["id"])
    path = store._path(t.user_id)
    if path.exists():
        path.unlink()
    store.invalidate(t.user_id)
    return len(servers)


async def _channels(t: Targets) -> int:
    from gateway.store import store

    return _tables(
        store().path,
        (
            ("links", "owner_id"),
            ("codes", "owner_id"),
            ("threads", "owner_id"),
            ("push", "owner_id"),
        ),
        t.user_id,
    )


async def _jobs(t: Targets) -> int:
    from automation.store import default_store

    count = 0
    for job in [j for j in t.scheduler.jobs.values() if j.owner_id == t.user_id]:
        count += int(await t.scheduler.remove_job(job.id))
    for hook in [h for h in t.triggers.webhooks.values() if h.owner_id == t.user_id]:
        count += int(t.triggers.remove(hook.id))
    return count + _tables(
        default_store().path, (("jobs", "owner_id"), ("triggers", "owner_id")), t.user_id
    )


async def _queue(t: Targets) -> int:
    return int(await t.task_queue.erase_owner(t.user_id))


async def _held(t: Targets) -> int:
    from security.approvals import held_store

    return _tables(
        held_store().path, (("held", "owner_id"), ("chat_always", "owner_id")), t.user_id
    )


async def _escalations(t: Targets) -> int:
    from security import escalation

    return _sql(str(escalation._path()), "escalations", "owner", t.user_id)


async def _spending(t: Targets) -> int:
    from api import iqtisad

    ledger = iqtisad.ledger()
    if ledger is None:
        return 0
    return _tables(
        ledger.path,
        (("spend", "owner_id"), ("limits", "owner_id"), ("zones", "owner_id")),
        t.user_id,
    )


async def _votes(t: Targets) -> int:
    from compare import votes

    return int(await asyncio.to_thread(votes.erase, t.user_id))


async def _voice_counter(t: Targets) -> int:
    """Seconds of speech turned into text per day (Sama's allowance)."""
    from gateway.store import store

    prefix = f"stt:{t.user_id}:"
    return int(
        mahw._run(
            store().path,
            "DELETE FROM state WHERE substr(key, 1, ?) = ?",
            (len(prefix), prefix),
        )
    )


async def _owned_reviews(t: Targets) -> int:
    """Requests and answers the server's own model kept for review: a chat through an
    agent on the mizan-owned provider writes them under the person's id, although the
    review routes themselves are for administrators."""
    path = os.getenv("MIZAN_OWNED_DB", "data/mizan_owned.sqlite3")
    return _tables(path, (("proposals", "owner"), ("events", "owner")), t.user_id)


async def _media(t: Targets) -> int:
    from perception import basar

    return await asyncio.to_thread(_folder, basar._root(t.user_id))


async def _github(t: Targets) -> int:
    from workspace import github

    path = github._token_path(t.user_id)
    if not path.exists():
        return 0
    path.unlink()
    return 1


async def _learning_notes(t: Targets) -> int:
    from tadbir import sijill

    count = len(sijill.since(t.user_id, 0, 10_000))
    sijill.clear(t.user_id)
    return count


async def _pauses(t: Targets) -> int:
    from security import waqf

    return int(waqf.forget_owner(t.user_id))


async def _sign_in_helpers(t: Targets) -> int:
    from security import accounts

    store = accounts.store()
    before = store.recovery_left(t.user_id)
    store.erase_user(t.user_id)
    return int(before)


async def _erase_receipts(t: Targets) -> int:
    return _sql(str(mahw._receipts_path()), "receipts", "owner_id", t.user_id)


async def _receipt_chain(t: Targets) -> int:
    """The chain holds digests and no content, and signed checkpoints cover it, so it
    stays under a tombstone: one last receipt, then the digest key is deleted and
    nothing can link the digests to content again (D-0084)."""
    from security import sakk

    sakk.record(t.user_id, "account_erased", {"by": "owner"}, "account erased")
    return int(sakk.store().retire_key(t.user_id))


# Order matters only here: watchers first (their notices live in a chat), chats before
# the folder that holds the person's own memory, the chain's key last.
STEPS: list[Step] = [
    ("watchers", _watchers),
    ("chats", _chats),
    ("chat records", _chat_records),
    ("chat plans", _session_state),
    ("audit log", _audit),
    ("artifacts", _artifacts),
    ("agents", _agents),
    ("projects", _projects),
    ("connectors", _connectors),
    ("channels and devices", _channels),
    ("voice allowance", _voice_counter),
    ("jobs and webhooks", _jobs),
    ("queue", _queue),
    ("held actions", _held),
    ("escalations", _escalations),
    ("spending", _spending),
    ("compare votes", _votes),
    ("owned model reviews", _owned_reviews),
    ("media", _media),
    ("github token", _github),
    ("learning notes", _learning_notes),
    ("pauses", _pauses),
    ("private folder", _private_folder),
    ("recovery codes and email", _sign_in_helpers),
    ("erase receipts", _erase_receipts),
    ("receipt chain", _receipt_chain),
]


class Refused(Exception):
    """A deletion that is already running for this person."""


async def run(targets: Targets) -> tuple[dict[str, int], list[str]]:
    """Run every step; (what each removed, the steps that failed)."""
    owner = targets.user_id
    if owner in _RUNNING:
        raise Refused
    _RUNNING.add(owner)
    removed: dict[str, int] = {}
    failed: list[str] = []
    try:
        for name, step in STEPS:
            try:
                removed[name] = int(await step(targets))
            except Exception as exc:  # noqa: BLE001 - one store failing must not stop the rest
                logger.warning("Erasing %s failed: %s", name, type(exc).__name__)
                failed.append(name)
    finally:
        _RUNNING.discard(owner)
    return removed, failed


def record(owner: str, removed: dict[str, int]) -> dict:
    """What an administrator may read afterwards: counts per store, no name, no id
    (the owner column is a hash of the id), no content."""
    receipt = {
        "id": hashlib.sha256(f"{owner}:account".encode()).hexdigest()[:32],
        "owner_id": "deleted-" + hashlib.sha256(owner.encode()).hexdigest()[:16],
        "kind": "account",
        "scope": "account",
        "removed": {name: count for name, count in removed.items() if count},
    }
    from datetime import UTC, datetime

    receipt["created"] = datetime.now(UTC).isoformat()
    mahw._save_receipt(receipt)
    return receipt


def deletions(limit: int = 100) -> list[dict]:
    import json

    rows = mahw._select(
        str(mahw._receipts_path()),
        "SELECT data FROM receipts WHERE kind = 'account' ORDER BY created DESC LIMIT ?",
        (max(1, min(limit, 500)),),
    )
    out = []
    for row in rows:
        data = json.loads(row[0])
        out.append({"created": data.get("created"), "removed": data.get("removed", {})})
    return out
