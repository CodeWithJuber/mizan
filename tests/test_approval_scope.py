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


def _allowing(events):
    async def sink(kind, payload):
        events.append((kind, payload))
        if kind == "approval_request":
            broker.resolve("u", payload["approval_id"], "allow")

    return sink


async def test_the_card_is_told_what_was_cut_from_a_long_request():
    from agents.events import MAX_TEXT_CHARS

    events: list = []
    code = "print('a')\n" * 4000  # 44,000 characters: longer than an event carries
    with bind_event_sink(_allowing(events)):
        await request_decision(ApprovalContext("u", "s", "ask"), "python_exec", {"code": code})
        await request_decision(ApprovalContext("u", "s", "ask"), "bash", {"command": "ls"})
    asked = [payload for kind, payload in events if kind == "approval_request"]
    assert asked[0]["input"]["code"].startswith(code[:MAX_TEXT_CHARS])
    assert asked[0]["cut"] == [{"at": "input.code", "more": len(code) - MAX_TEXT_CHARS}]
    assert "cut" not in asked[1]


async def test_a_request_too_large_for_one_event_keeps_its_shape_and_says_what_was_cut():
    import json

    from agents.events import MAX_EVENT_BYTES

    events: list = []
    # Arabic letters take two bytes each: three long fields make one event too large.
    data = {name: "ب" * 30000 for name in ("a", "b", "c")}
    params = {"url": "https://hooks.example/", "data": data}
    with bind_event_sink(_allowing(events)):
        decision = await request_decision(
            ApprovalContext("u", "s", "ask"), "http_post", params, timeout=2
        )
    # The card's buttons still answer this approval: its id reached the page as it is.
    assert decision == ("allow", "")
    asked = next(payload for kind, payload in events if kind == "approval_request")
    assert len(json.dumps(asked, ensure_ascii=False).encode("utf-8")) <= MAX_EVENT_BYTES
    assert asked["input"]["url"] == "https://hooks.example/"
    shown = asked["input"]["data"]
    assert set(shown) == {"a", "b", "c"}
    cut = {item["at"]: item["more"] for item in asked["cut"]}
    for name in ("a", "b", "c"):
        kept = shown[name].removesuffix("…")
        assert kept == "ب" * len(kept)
        assert cut[f"input.data.{name}"] == 30000 - len(kept)


async def test_past_every_shortening_an_event_still_names_its_approval_and_its_cut():
    import json

    from agents.events import MAX_EVENT_BYTES, emit

    sent: list = []

    async def sink(kind, payload):
        sent.append(payload)

    # A hundred long fields stay too large even with every text halved to its least.
    params = {f"field{index}": "ب" * 1500 for index in range(100)}
    with bind_event_sink(sink):
        await emit("approval_request", {"approval_id": "ap1", "input": params}, cuts_key="cut")
    event = sent[0]
    assert len(json.dumps(event, ensure_ascii=False).encode("utf-8")) <= MAX_EVENT_BYTES
    # Its id arrives as it is (not as JSON text), so the card's buttons still answer it.
    assert event["approval_id"] == "ap1"
    assert isinstance(event["input"], str)
    [cut] = event["cut"]
    assert cut["at"] == "input"
    assert cut["more"] >= 100 * 1500 - len(event["input"])


def _streamed(events):
    """Like the chat stream: a frame over its limit never reaches the page
    (api/chat_stream.py), so no one there can answer it."""
    import json

    from api.chat_stream import MAX_FRAME_BYTES

    async def sink(kind, payload):
        size = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        events.append((kind, payload, size))
        if kind == "approval_request" and size <= MAX_FRAME_BYTES:
            broker.resolve("u", payload["approval_id"], "allow")

    return sink


async def test_deeply_nested_arguments_stay_within_one_event_and_can_be_answered():
    """A connector's nested blocks are cut past the sixth level: what was cut is counted
    per argument inside the event's own size, never added after it (review T1)."""
    import json

    from agents.events import MAX_EVENT_BYTES

    events: list = []
    text = {"type": "text", "text": "hi"}
    leaf = {"children": [text]}
    params = {
        "parent": "page-1",
        "children": [{"type": "toggle", "children": [leaf] * 12} for _ in range(200)],
    }
    with bind_event_sink(_streamed(events)):
        decision = await request_decision(
            ApprovalContext("u", "s", "ask"), "mcp__notion__append_blocks", params, timeout=2
        )
    assert decision == ("allow", "")
    [(_, asked, size)] = [event for event in events if event[0] == "approval_request"]
    assert size <= MAX_EVENT_BYTES
    assert asked["input"]["parent"] == "page-1"
    # 2,400 values cut at the same depth: one count, on the argument they belong to.
    assert asked["cut"] == [
        {"at": "input.children", "more": 200 * 12 * len(json.dumps(text, ensure_ascii=False))}
    ]


async def test_cuts_under_long_names_are_merged_until_the_event_fits():
    """Cuts under long argument names (each path repeats them) are merged to the level
    that fits: the event that reaches the page, cut list and all, is within
    MAX_EVENT_BYTES, and every cut character is still counted."""
    import json

    from agents.events import MAX_EVENT_BYTES, emit

    sent: list = []

    async def sink(kind, payload):
        sent.append(payload)

    deepest = [[["x"]]]
    rows = {f"{index:03d}{'n' * 77}": [[deepest]] * 200 for index in range(15)}
    params = {"k" * 80: {"l" * 80: {"m" * 80: rows}}}
    with bind_event_sink(sink):
        await emit("approval_request", {"approval_id": "ap2", "input": params}, cuts_key="cut")
    [event] = sent
    assert len(json.dumps(event, ensure_ascii=False).encode("utf-8")) <= MAX_EVENT_BYTES
    assert event["approval_id"] == "ap2"
    # 3,000 values cut, one count per row of 200 that holds them.
    place = f"input.{'k' * 80}.{'l' * 80}.{'m' * 80}"
    assert event["cut"] == [
        {"at": f"{place}.{name}", "more": 200 * len(json.dumps(deepest))} for name in rows
    ]


def test_past_fifty_places_the_rest_of_the_cuts_are_one_count():
    """An event cut in more places than a card can list names the first ones and
    counts the rest as one, so a card still says how much it does not show."""
    import json

    from agents.events import MAX_EVENT_BYTES, MAX_TEXT_CHARS, fit

    payload = {f"field{index:03d}": "x" * (MAX_TEXT_CHARS + 7) for index in range(120)}
    event, cuts = fit(payload, cuts_key="cut")
    assert len(json.dumps(event, ensure_ascii=False).encode("utf-8")) <= MAX_EVENT_BYTES
    assert event["cut"] == cuts
    assert len(cuts) <= 50
    assert cuts[-1]["at"] == ""
    shown = len(json.dumps({k: v for k, v in event.items() if k != "cut"}, ensure_ascii=False))
    whole = len(json.dumps(payload, ensure_ascii=False))
    assert sum(cut["more"] for cut in cuts) >= whole - shown


async def test_past_every_shortening_the_scope_stays_structured():
    """The card reads where an action runs and whether it can be undone from ``scope``:
    it arrives as it is in every fallback, like the id and the tool (review T2)."""
    from agents.events import emit

    sent: list = []

    async def sink(kind, payload):
        sent.append(payload)

    scope = {"where": {"kind": "server"}, "undo": "none"}
    params = {"items": [["y" * 1100] * 200 for _ in range(5)]}
    with bind_event_sink(sink):
        await emit(
            "approval_request",
            {
                "approval_id": "ap3",
                "tool": "python_exec",
                "input": params,
                "scope": scope,
                "fatigue": {"quick_allows": 12},
            },
            cuts_key="cut",
        )
    [event] = sent
    assert isinstance(event["input"], str)
    assert event["tool"] == "python_exec"
    assert event["scope"] == scope
    assert event["fatigue"] == {"quick_allows": 12}


def _secret_shaped(prefix: str) -> str:
    """A credential-shaped value made at run time, so no credential is written here."""
    import random
    import string

    letters = random.Random(prefix).choices(string.ascii_letters + string.digits, k=60)
    return prefix + "".join(letters)


@pytest.mark.parametrize("before_the_cut", [4, 8, 14])
async def test_a_secret_the_cut_would_split_shows_only_its_marker(before_the_cut):
    """Satr covers the whole value before the cut: a credential starting just before the
    cut is never shown in part (review T3)."""
    import re

    from agents.events import MAX_TEXT_CHARS

    secret = _secret_shaped("-".join(("sk", "ant", "api03", "")))
    command = "A" * (MAX_TEXT_CHARS - before_the_cut - 1) + " " + secret + " tail"
    events: list = []
    with bind_event_sink(_allowing(events)):
        await request_decision(ApprovalContext("u", "s", "ask"), "bash", {"command": command})
    asked = next(payload for kind, payload in events if kind == "approval_request")
    shown = asked["input"]["command"]
    assert secret[:before_the_cut] not in shown[-40:]
    assert re.search(r" \[redacted(?::[a-z_]+)?\]…$", shown)
    assert asked["cut"] == [{"at": "input.command", "more": len(" tail")}]


def _covered_whole_then_cut(value: str, limit: int) -> str:
    """What the card showed when Satr covered the whole value before the cut: the text the
    window must show too."""
    from security.satr import MARKER, cover_text

    text = cover_text(value)
    if len(text) <= limit:
        return text
    end = limit
    for marker in MARKER.finditer(text, max(0, limit - 64), limit + 64):
        if marker.start() < limit < marker.end():
            end = marker.end()
    return text if end >= len(text) else text[:end] + "…"


def _jwt_shaped(seed: str, part: int) -> str:
    """A token of a JWT's shape, three parts of ``part`` characters, made at run time."""
    import random
    import string

    pick = random.Random(seed).choices
    letters = string.ascii_letters + string.digits
    return "eyJ" + ".".join("".join(pick(letters, k=part)) for _ in range(3))


def _private_key_shaped(lines: int) -> str:
    """A private key block made at run time (written out, the commit gate reads it as one)."""
    import base64
    import random

    body = base64.b64encode(random.Random(lines).randbytes(48 * lines)).decode()
    label, dashes = " ".join(("PRIVATE", "KEY")), "-" * 5
    rows = [body[i : i + 64] for i in range(0, len(body), 64)]
    return "\n".join([f"{dashes}BEGIN {label}{dashes}", *rows, f"{dashes}END {label}{dashes}"])


def _filler(size: int) -> str:
    """Log lines Satr leaves as they are."""
    line = "build step ok, nothing to report here\n"
    return (line * (size // len(line) + 1))[:size]


# The window's margin (agents.events.COVER_MARGIN): the cases below aim at its end.
MARGIN = 16 * 1024
WINDOW_CASES = (
    "cut in two by the cut",
    "a token ending inside the margin",
    "a private key ending inside the margin",
    "a credential cut by the window's end",
)


def _window_cases() -> dict[str, tuple[str, str]]:
    """Values longer than the cut plus the window's margin, each with a secret Satr must
    cover: (value, a piece of the secret that must never be shown)."""
    from agents.events import MAX_TEXT_CHARS

    after = _filler(3 * MARGIN)
    split = _secret_shaped("-".join(("sk", "ant", "api03", "")))
    token = _jwt_shaped("margin", 3500)
    key = _private_key_shaped(150)
    # Secrets covered before the cut shorten the window's covered start, which would bring
    # a credential cut in two by the window's end into view (its first part alone is no
    # longer one Satr matches).
    many = " ".join(_jwt_shaped(f"many{n}", 1300) for n in range(6)) + "\n"
    straddling = _secret_shaped("-".join(("sk", "live", "")))
    start = many + _filler(MAX_TEXT_CHARS + MARGIN - 10 - len(many))
    return {
        "cut in two by the cut": (
            "A" * (MAX_TEXT_CHARS - 9) + " " + split + " tail\n" + after,
            split[:8],
        ),
        "a token ending inside the margin": (
            _filler(MAX_TEXT_CHARS - 200) + token + "\n" + after,
            token[50:90],
        ),
        "a private key ending inside the margin": (
            _filler(MAX_TEXT_CHARS - 300) + key + "\n" + after,
            key.splitlines()[3],
        ),
        "a credential cut by the window's end": (
            start + straddling + " " + after,
            straddling[:10],
        ),
    }


@pytest.mark.parametrize("case", WINDOW_CASES)
def test_a_long_value_shows_what_covering_it_whole_would(case):
    """Satr covers only the start of a long value, to the cut plus a margin longer than
    anything it matches: what is shown is what covering the whole value shows, and a
    secret ending inside the margin is covered whole."""
    from agents.events import MAX_TEXT_CHARS, fit

    value, never = _window_cases()[case]
    assert len(value) > MAX_TEXT_CHARS + MARGIN
    assert never in value
    event, cuts = fit({"tool": "bash", "input": {"command": value}}, cuts_key="cut")
    shown = event["input"]["command"]
    assert shown == _covered_whole_then_cut(value, MAX_TEXT_CHARS)
    assert never not in shown
    assert [cut["at"] for cut in cuts] == ["input.command"]


def test_the_margin_is_longer_than_anything_satr_matches():
    """The longest text one Satr pattern matches (a JWT's three parts) fits inside the
    margin, with room for secrets covered before the cut."""
    from agents.events import COVER_MARGIN, LONGEST_MATCH
    from security.satr import secrets_in

    longest = _jwt_shaped("longest", 4096 + 50)
    assert max(len(piece) for piece in secrets_in(longest + " after")) <= LONGEST_MATCH
    assert COVER_MARGIN == MARGIN > LONGEST_MATCH


def test_a_value_of_megabytes_hands_satr_only_its_start(monkeypatch):
    """A 5 MB value reaches an event and a tool result's summary with only its start
    handed to Satr (counted, not timed, so a busy machine cannot fail it), and what is
    shown is still covered."""
    from agents import events

    handed: list[int] = []
    cover = events.cover_text

    def counted(text: str, **kwargs) -> str:
        handed.append(len(text))
        return cover(text, **kwargs)

    monkeypatch.setattr(events, "cover_text", counted)
    secret = _secret_shaped("-".join(("sk", "ant", "api03", "")))
    huge = "run started\n" + secret + "\n" + _filler(5 * 1024 * 1024)
    # The cut plus a 16 KB margin, twice at most: never the value's length.
    bound = 2 * (events.MAX_TEXT_CHARS + 16 * 1024)

    event, cuts = events.fit(
        {"approval_id": "a1", "tool": "bash", "input": {"command": huge}}, cuts_key="cut"
    )
    assert sum(handed) <= bound
    assert secret[:12] not in event["input"]["command"]
    assert "[redacted:" in event["input"]["command"]
    [cut] = cuts
    assert cut["at"] == "input.command" and cut["more"] > len(huge) - bound

    handed.clear()
    summary = events.summarize({"stdout": huge, "returncode": 0}, 4000)
    assert sum(handed) <= bound
    assert secret[:12] not in summary and "[redacted:" in summary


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


def test_with_no_project_bound_the_card_names_the_project_the_arguments_name(project):
    """A chat with no project bound acts in the project a project tool's arguments name
    (workspace.context.selected_workspace): the card names it (review T4)."""
    store, workspace = project
    other = WorkspaceStore("someone-else").create("theirs")["id"]
    agent = create_agent("general", name="Scoped", wali=MagicMock(), izn=MagicMock())
    principal = bind_principal(USER)
    try:
        named = {"workspace_id": workspace, "path": "a.py", "content": "x"}
        assert agent._approval_scope("workspace_write", named) == {
            "where": {"kind": "project", "name": "shop"}
        }
        assert agent._approval_scope(
            "workspace_git", {"workspace_id": workspace, "action": "commit"}
        ) == {"where": {"kind": "project", "name": "shop"}}
        # Another person's project is not named (the tool refuses it), nor a command's
        # stray argument: bash takes no project and runs in the person's Scratch project.
        assert agent._approval_scope("workspace_write", {**named, "workspace_id": other}) == {}
        assert agent._approval_scope("bash", {"command": "ls", "workspace_id": workspace}) == {
            "where": {"kind": "scratch"}
        }
    finally:
        reset_principal(principal)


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


def test_with_no_project_a_persons_commands_run_in_their_scratch_project(project):
    """A person's bash, Python and file tools run in their own sandbox project: the chat's
    bound project, else their Scratch project (agents/base.py _sandbox_project, made on
    first use), as workspace_run does with none bound or named. The card names it, with
    the undo rule of any project: only from this turn's own checkpoint of it."""
    from skills.builtin.coding_workspace import scratch_project
    from workspace.context import bind_turn_checkpoint, reset_turn_checkpoint

    store, workspace = project
    agent = create_agent("general", name="Scoped", wali=MagicMock(), izn=MagicMock())
    calls = (
        ("bash", {"command": "rm -rf build"}),
        ("python_exec", {"code": "print(1)"}),
        ("write_file", {"path": "notes.txt", "content": "x"}),
        ("workspace_run", {"command": "npm test"}),
    )
    principal = bind_principal(USER)
    try:
        for tool, params in calls:
            assert agent._approval_scope(tool, params) == {"where": {"kind": "scratch"}}, tool
        # The card does not make the project: the tool does, when it runs.
        assert [item["name"] for item in store.list()] == ["shop"]
        scratch = scratch_project(store)
        saved = store.checkpoint(scratch, "Before a chat message", kind="turn")
        kept = bind_turn_checkpoint(scratch, saved["id"])
        try:
            undo = {tool: agent._approval_scope(tool, params).get("undo") for tool, params in calls}
        finally:
            reset_turn_checkpoint(kept)
        assert undo == {
            "bash": "files_only",
            "python_exec": "files_only",
            "write_file": "checkpoint",
            "workspace_run": "files_only",
        }
        selected = bind_workspace(workspace)
        try:
            for tool, params in calls:
                assert agent._approval_scope(tool, params) == {
                    "where": {"kind": "project", "name": "shop"}
                }, tool
        finally:
            reset_workspace(selected)
    finally:
        reset_principal(principal)
    # An administrator's command still runs on the server itself, bound or not.
    principal = bind_principal(ADMIN)
    try:
        assert agent._approval_scope("bash", {"command": "ls"}) == {
            "where": {"kind": "server"},
            "undo": "none",
        }
        assert agent._approval_scope("workspace_run", {"command": "ls"}) == {
            "where": {"kind": "scratch"}
        }
    finally:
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
        # A user and password before the @ (built from parts: the commit gate reads the
        # written-out form as a credential) are not the host either.
        ("https://" + ":".join(("good.example", "443")) + "@evil.example/", "evil.example"),
        ("https://" + ":".join(("user", "pass")) + "@evil.example/", "evil.example"),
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
