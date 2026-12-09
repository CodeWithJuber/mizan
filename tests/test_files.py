"""Files (docs/tasks-and-files.md): everything a person's agents made (artifacts) and
the documents they saved (Writing), newest first, for their owner only."""

import asyncio
import secrets
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from api import artifacts, files
from writing import store as writing


@pytest.fixture
def api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import api.main as main
    from memory.dhikr import DhikrMemorySystem
    from security.auth import MizanAuth

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "artifacts.db"))
    auth = MizanAuth(secrets.token_hex(32), data_dir=str(tmp_path / "users"))
    users = {
        name: auth.create_user(name, secrets.token_urlsafe(12), roles=["user"])
        for name in ("alice", "bob")
    }
    memory = DhikrMemorySystem(str(tmp_path / "memory.db"))
    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setattr(main, "memory", memory)
    monkeypatch.setattr(main, "_default_agent_for", AsyncMock(return_value=None))
    headers = {
        name: {"Authorization": "Bearer " + auth.create_token(user)} for name, user in users.items()
    }
    return SimpleNamespace(client=TestClient(main.app), headers=headers, users=users, memory=memory)


def made(owner: str, title: str, *, chat: str = "chat-a", kind: str = "html") -> str:
    return artifacts.create_artifact(
        user_id=owner, session_id=chat, title=title, kind=kind, content=f"<p>{title}</p>"
    )["id"]


# ── the merge, pure ──────────────────────────────────────────────────────


def test_files_are_merged_newest_first_by_time_not_by_spelling():
    """Artifacts are dated to the second, Writing to the microsecond: a string sort
    would put a later artifact after an earlier document."""
    at = datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC)
    arts = [
        {
            "id": "a1",
            "session_id": "c1",
            "title": "Page",
            "kind": "html",
            "language": None,
            "version": 2,
            "created_at": at.isoformat(timespec="seconds"),
            "updated_at": (at + timedelta(seconds=1)).isoformat(timespec="seconds"),
        }
    ]
    docs = [
        {
            "id": "d1",
            "title": "Notes",
            "updated": (at + timedelta(microseconds=500_000)).isoformat(timespec="microseconds"),
            "source": {"chat_id": "c2", "message_id": "7"},
        },
        {"id": "d2", "title": "Old", "updated": "2026-01-01T00:00:00+00:00", "source": None},
    ]
    items, next_offset = files.merge(arts, docs, limit=2, offset=0)
    assert [item["id"] for item in items] == ["a1", "d1"] and next_offset == 2
    assert items[0] == {
        "kind": "artifact",
        "id": "a1",
        "title": "Page",
        "type": "html",
        "language": None,
        "version": 2,
        "chat_id": "c1",
        "updated": arts[0]["updated_at"],
    }
    assert items[1]["kind"] == "document" and items[1]["type"] == "markdown"
    assert items[1]["chat_id"] == "c2" and items[1]["version"] is None
    rest, done = files.merge(arts, docs, limit=2, offset=2)
    assert [item["id"] for item in rest] == ["d2"] and done is None
    assert files.merge([], [], limit=5, offset=0) == ([], None)


# ── the route ────────────────────────────────────────────────────────────


@pytest.fixture
def clock(monkeypatch):
    """Each file made a minute after the last: artifacts are dated to the second, so
    files made within one second could not be told apart."""
    ticks = iter(datetime(2026, 12, 9, 9, 0, tzinfo=UTC) + timedelta(minutes=n) for n in range(99))
    monkeypatch.setattr(artifacts, "_utcnow", lambda: next(ticks).isoformat(timespec="seconds"))
    monkeypatch.setattr(writing, "_now", lambda after="": next(ticks).isoformat())


def test_your_files_are_listed_newest_first_and_paginated(api, clock):
    alice = api.users["alice"].id
    asyncio.run(api.memory.authorize_session("chat-a", alice, create=True))
    first = made(alice, "First page")
    doc = writing.create(
        alice,
        title="Saved answer",
        markdown="Hello",
        source={"chat_id": "chat-a", "message_id": "1"},
    )
    loose = writing.create(alice, title="Loose notes", markdown="No chat")
    newest = made(alice, "Newest page")

    out = api.client.get("/api/files?limit=3", headers=api.headers["alice"])
    assert out.status_code == 200, out.text
    body = out.json()
    assert [item["id"] for item in body["files"]] == [newest, loose["id"], doc["id"]]
    assert body["next_offset"] == 3 and body["limit"] == 3 and body["offset"] == 0
    shown = {item["id"]: item for item in body["files"]}
    assert shown[newest]["kind"] == "artifact" and shown[newest]["chat_open"] is True
    assert shown[doc["id"]]["chat_id"] == "chat-a" and shown[doc["id"]]["chat_open"] is True
    assert shown[loose["id"]]["chat_id"] is None and shown[loose["id"]]["chat_open"] is False

    rest = api.client.get("/api/files?limit=3&offset=3", headers=api.headers["alice"]).json()
    assert [item["id"] for item in rest["files"]] == [first] and rest["next_offset"] is None
    assert (
        api.client.get("/api/files?offset=99999", headers=api.headers["alice"]).status_code == 422
    )
    assert api.client.get("/api/files").status_code == 401


def test_another_persons_files_are_never_listed_and_read_as_404(api):
    alice, bob = api.users["alice"].id, api.users["bob"].id
    asyncio.run(api.memory.authorize_session("chat-a", alice, create=True))
    secret = made(alice, "Alice's page")
    writing.create(alice, title="Alice's notes", markdown="private")
    mine = made(bob, "Bob's page", chat="chat-a")  # a chat id Bob does not own

    listed = api.client.get("/api/files", headers=api.headers["bob"]).json()
    assert [item["id"] for item in listed["files"]] == [mine]
    # The chat it names is Alice's: Bob is never offered a way into it.
    assert listed["files"][0]["chat_open"] is False
    assert api.client.get(f"/api/artifacts/{secret}", headers=api.headers["bob"]).status_code == 404
    versions = api.client.get(f"/api/artifacts/{secret}/versions", headers=api.headers["bob"])
    assert versions.status_code == 404


def test_a_chat_erased_since_is_not_offered(api):
    alice = api.users["alice"].id
    made(alice, "Orphan", chat="gone-chat")
    listed = api.client.get("/api/files", headers=api.headers["alice"]).json()
    assert listed["files"][0]["chat_id"] == "gone-chat" and listed["files"][0]["chat_open"] is False


def test_with_the_documents_store_unreadable_the_artifacts_are_still_listed(api, monkeypatch):
    alice = api.users["alice"].id
    page = made(alice, "Still here")

    def down(*args, **kwargs):
        raise writing.Unavailable("OperationalError")

    monkeypatch.setattr(writing, "listing", down)
    body = api.client.get("/api/files", headers=api.headers["alice"]).json()
    assert [item["id"] for item in body["files"]] == [page]
    assert body["documents_unavailable"] is True
