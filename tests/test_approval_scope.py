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
ADMIN = TokenPayload("root", "Root", ["admin"], 9999999999, 0, "root-token")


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
    from workspace.context import bind_turn_checkpoint, reset_turn_checkpoint

    store, workspace = project
    agent = create_agent("general", name="Scoped", wali=MagicMock(), izn=MagicMock())
    principal, selected = bind_principal(USER), bind_workspace(workspace)
    try:
        before = agent._approval_scope("workspace_write", {"path": "a.py"})
        saved = store.checkpoint(workspace, "Before a chat message", kind="turn")
        kept = bind_turn_checkpoint(workspace, saved["id"])
        try:
            after = agent._approval_scope("workspace_write", {"path": "a.py"})
        finally:
            reset_turn_checkpoint(kept)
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


def test_undo_is_promised_only_from_this_turns_own_checkpoint(project):
    """An older checkpoint is no promise: this message's own may have failed
    (api/main.py _turn_checkpoint), and Rewind would then go back further than it says."""
    store, workspace = project
    store.checkpoint(workspace, "Before an earlier message", kind="turn")
    agent = create_agent("general", name="Scoped", wali=MagicMock(), izn=MagicMock())
    principal, selected = bind_principal(USER), bind_workspace(workspace)
    try:
        assert agent._approval_scope("workspace_write", {"path": "a.py"}) == {
            "where": {"kind": "project", "name": "shop"}
        }
        assert agent._approval_scope("bash", {"command": "npm test"}) == {
            "where": {"kind": "project", "name": "shop"}
        }
        from workspace.context import bind_turn_checkpoint, reset_turn_checkpoint

        # A checkpoint this turn kept of another project promises nothing here.
        elsewhere = bind_turn_checkpoint("another-project", "cp-1")
        try:
            assert agent._approval_scope("workspace_write", {"path": "a.py"}) == {
                "where": {"kind": "project", "name": "shop"}
            }
        finally:
            reset_turn_checkpoint(elsewhere)
    finally:
        reset_workspace(selected)
        reset_principal(principal)


def test_an_administrators_command_runs_on_the_server_and_cannot_be_undone(tmp_path, monkeypatch):
    """An administrator's bash, Python and file writes run on the server itself
    (agents/base.py _tool_bash and the host tools), never in the bound project: the card
    names no project and promises no undo."""
    monkeypatch.setenv("MIZAN_WORKSPACE_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    store = WorkspaceStore(ADMIN.user_id)
    workspace = store.create("ops")["id"]
    saved = store.checkpoint(workspace, "Before a chat message", kind="turn")
    agent = create_agent("general", name="Scoped", wali=MagicMock(), izn=MagicMock())
    principal, selected = bind_principal(ADMIN), bind_workspace(workspace)
    try:
        for tool, params in (
            ("bash", {"command": "rm -rf build"}),
            ("python_exec", {"code": "print(1)"}),
            ("write_file", {"path": "/etc/motd", "content": "x"}),
        ):
            assert agent._approval_scope(tool, params) == {
                "where": {"kind": "server"},
                "undo": "none",
            }, tool
        from workspace.context import bind_turn_checkpoint, reset_turn_checkpoint

        # With this turn's checkpoint kept, the project's own tools still act in the
        # project and Rewind puts their edits back; the server's commands stay as they are.
        kept = bind_turn_checkpoint(workspace, saved["id"])
        try:
            assert agent._approval_scope("workspace_write", {"path": "a.py"}) == {
                "where": {"kind": "project", "name": "ops"},
                "undo": "checkpoint",
            }
            assert agent._approval_scope("bash", {"command": "ls"}) == {
                "where": {"kind": "server"},
                "undo": "none",
            }
        finally:
            reset_turn_checkpoint(kept)
    finally:
        reset_workspace(selected)
        reset_principal(principal)


def test_everyone_elses_command_keeps_the_project_scope(project):
    from workspace.context import bind_turn_checkpoint, reset_turn_checkpoint

    store, workspace = project
    saved = store.checkpoint(workspace, "Before a chat message", kind="turn")
    agent = create_agent("general", name="Scoped", wali=MagicMock(), izn=MagicMock())
    principal, selected = bind_principal(USER), bind_workspace(workspace)
    kept = bind_turn_checkpoint(workspace, saved["id"])
    try:
        scope = agent._approval_scope("bash", {"command": "npm test"})
    finally:
        reset_turn_checkpoint(kept)
        reset_workspace(selected)
        reset_principal(principal)
    assert scope == {"where": {"kind": "project", "name": "shop"}, "undo": "files_only"}


@pytest.mark.parametrize(
    ("url", "host"),
    [
        # Userinfo before an @ is not the host the request goes to.
        ("https://good.example@evil.example/", "evil.example"),
        ("https://good.example\\@evil.example/", "evil.example"),
        # Userinfo written like a host and port (its colon encoded) is not the host.
        ("https://evil.example%3A443@good.example/", "good.example"),
        # A trailing dot and capitals name the same host, written one way.
        ("https://Evil.Example./x", "evil.example"),
        ("https://EVIL.example/path?x=1", "evil.example"),
        # A name in other letters is shown as the ASCII name the request uses, so a
        # look-alike cannot pass for a familiar one.
        ("https://bücher.example/", "xn--bcher-kva.example"),
    ],
)
def test_the_card_names_the_host_the_request_goes_to(url, host):
    import httpx

    # The client http_get/http_post send with (agents/base.py, connectors/net_guard.py).
    assert httpx.URL(url).raw_host.decode("ascii").rstrip(".").lower() == host
    assert approval_scope("http_post", {"url": url}) == {
        "where": {"kind": "host", "name": host},
        "undo": "none",
    }


def test_an_address_with_no_host_names_none():
    assert approval_scope("http_post", {"url": "https:///nohost"}) == {"undo": "none"}
    assert approval_scope("http_post", {"url": "ftp://files.example/x"}) == {"undo": "none"}
    assert approval_scope("http_post", {"url": 42}) == {"undo": "none"}


def test_the_chat_page_reads_the_same_steps_as_reads():
    """The chat's Stop note says "Nothing was changed" only after steps that only read
    (frontend/src/features/chat/runOutcome.ts): its copy of the list is this one."""
    import re
    from pathlib import Path

    from security.approvals import READ_ONLY_TOOLS

    page = Path(__file__).resolve().parents[1] / "frontend/src/features/chat/runOutcome.ts"
    source = page.read_text(encoding="utf-8")
    block = source.split("export const READ_ONLY_TOOLS")[1].split("]);")[0]
    assert set(re.findall(r'"([a-z_]+)"', block)) == set(READ_ONLY_TOOLS)
