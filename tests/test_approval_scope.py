"""What an approval card says about an action before the person decides: where it acts
(the project, a host, a connector) and whether it can be taken back (Rewind puts the
project's files back; a command may have done more; a request sent out cannot)."""

from unittest.mock import MagicMock

import pytest

from agents.events import bind_event_sink
from agents.specialized import create_agent
from security.approvals import ApprovalContext, approval_scope, broker, request_decision
from security.auth import TokenPayload, bind_principal, reset_principal
from workspace.context import bind_workspace, reset_workspace
from workspace.store import WorkspaceStore

USER = TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "alice-token")


def test_a_project_edit_can_be_rewound_when_a_checkpoint_comes_before_it():
    scope = approval_scope("workspace_write", {"path": "a.py"}, project="shop", checkpoint=True)
    assert scope == {"where": {"kind": "project", "name": "shop"}, "undo": "checkpoint"}
    # No checkpoint before it: nothing to rewind to, so the card makes no promise.
    assert approval_scope("workspace_edit", {}, project="shop", checkpoint=False) == {
        "where": {"kind": "project", "name": "shop"}
    }


def test_a_command_rewinds_only_the_files():
    for tool in ("bash", "workspace_run", "workspace_sandbox"):
        scope = approval_scope(tool, {"command": "npm test"}, project="shop", checkpoint=True)
        assert scope == {"where": {"kind": "project", "name": "shop"}, "undo": "files_only"}


def test_what_goes_out_cannot_be_taken_back():
    assert approval_scope("http_post", {"url": "https://api.example.com/v1/items?x=1"}) == {
        "where": {"kind": "host", "name": "api.example.com"},
        "undo": "none",
    }
    assert approval_scope("mcp__github__create_issue", {"repo": "a/b"}) == {
        "where": {"kind": "connector", "name": "github"},
        "undo": "none",
    }
    assert approval_scope("workspace_pull_request", {}, project="shop", checkpoint=True) == {
        "where": {"kind": "project", "name": "shop"},
        "undo": "none",
    }


def test_nothing_is_claimed_where_nothing_is_known():
    assert approval_scope("calendar_add_event", {"title": "x"}) == {}
    # A link that is not a web address names no host.
    assert approval_scope("http_post", {"url": "file:///etc/passwd"}) == {"undo": "none"}
    # A project name is cut to what a card shows.
    long = approval_scope("workspace_write", {}, project="p" * 300, checkpoint=False)
    assert long["where"]["name"] == "p" * 100


async def test_the_approval_request_carries_the_scope():
    events = []

    async def sink(kind, payload):
        events.append((kind, payload))
        if kind == "approval_request":
            broker.resolve("u", payload["approval_id"], "allow")

    scope = {"where": {"kind": "host", "name": "example.com"}, "undo": "none"}
    with bind_event_sink(sink):
        await request_decision(ApprovalContext("u", "s", "ask"), "http_post", {}, scope=scope)
        await request_decision(ApprovalContext("u", "s", "ask"), "bash", {})
    asked = [payload for kind, payload in events if kind == "approval_request"]
    assert asked[0]["scope"] == scope
    assert "scope" not in asked[1]


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_WORKSPACE_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    store = WorkspaceStore(USER.user_id)
    workspace = store.create("shop")["id"]
    store.write(workspace, "a.py", "print(1)\n")
    return store, workspace


def test_the_agent_reads_the_scope_from_the_bound_project(project):
    store, workspace = project
    agent = create_agent("general", name="Scoped", wali=MagicMock(), izn=MagicMock())
    principal, selected = bind_principal(USER), bind_workspace(workspace)
    try:
        before = agent._approval_scope("workspace_write", {"path": "a.py"})
        store.checkpoint(workspace, "Before a chat message", kind="turn")
        after = agent._approval_scope("workspace_write", {"path": "a.py"})
    finally:
        reset_workspace(selected)
        reset_principal(principal)
    assert before == {"where": {"kind": "project", "name": "shop"}}
    assert after == {"where": {"kind": "project", "name": "shop"}, "undo": "checkpoint"}
    # Outside any project nothing is read from the store.
    assert agent._approval_scope("http_post", {"url": "https://example.com"}) == {
        "where": {"kind": "host", "name": "example.com"},
        "undo": "none",
    }
