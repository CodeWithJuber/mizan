"""Standup: every run of a person's agents live, its status by rules (no model), sub-agents
under their callers, the person's words only in their own view."""

from unittest.mock import MagicMock

import pytest

from agents import standup


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock(monkeypatch):
    standup.reset()
    now = Clock()
    monkeypatch.setattr(standup, "_now", now)
    yield now
    standup.reset()


def only(owner="alice"):
    [run] = [r for r in standup.view(owner) if r["parent"] is None]
    return run


def test_a_run_works_then_stalls_then_is_done(clock):
    with standup.running("alice", "s1", "Coder", "coder", "Fix the login test"):
        assert only()["status"] == "working"
        key = standup.tool_started("workspace_run", {"command": "pytest -q tests/test_login.py"})
        clock.t += 600  # a long test run is still work in progress
        run = only()
        assert run["status"] == "working" and run["doing"] == {
            "tool": "workspace_run",
            "seconds": 600.0,
            "about": "pytest",
        }
        standup.tool_finished(key, "ok")
        clock.t += standup.STALL_SECONDS + 1  # nothing happens for two minutes
        assert only()["status"] == "stalled"
        standup.model_used({"input_tokens": 120, "output_tokens": 30})
        assert only()["status"] == "working" and only()["tokens"] == {"input": 120, "output": 30}
        standup.ended("complete")
    run = only()
    assert run["status"] == "done" and run["outcome"] == "complete" and run["tools"] == 1
    clock.t += standup.DONE_SECONDS + 1
    assert standup.view("alice") == []  # then only its run record keeps it


async def test_a_question_waiting_in_its_chat_means_it_needs_you(clock):
    from security.approvals import ApprovalContext, broker

    with standup.running("alice", "s1", "Coder", "coder", "Deploy"):
        approval, _future = broker.open(ApprovalContext("alice", "s1"), "bash")
        try:
            assert only()["status"] == "needs_you"
            assert standup.view("bob") == []  # another person's run is never shown
        finally:
            broker.close(approval)
        assert only()["status"] == "working"


def test_a_pause_or_a_repeated_failure_blocks_it(clock):
    with standup.running("alice", "s1", "Coder", "coder", "x"):
        standup.looped()
        assert only()["status"] == "blocked"
        clock.t += standup.LOOP_SECONDS + 1
        assert only()["status"] == "working"
        key = standup.tool_started("bash", {"command": "ls"})
        standup.tool_finished(key, "paused", "Paused by an administrator: incident")
        run = only()
        assert run["status"] == "blocked" and run["paused"].startswith("Paused")


def test_a_caller_waits_while_its_sub_agent_works(clock):
    with standup.running("alice", "s1", "Lead", "lead", "Plan the release"):
        key = standup.tool_started("subtask", {"prompt": "read the changelog"})
        with standup.running("alice", "s1", "Explorer", "explore", "read the changelog"):
            runs = {run["agent"]: run for run in standup.view("alice")}
            assert runs["Lead"]["status"] == "waiting"
            assert runs["Explorer"]["parent"] == runs["Lead"]["id"]
            assert runs["Explorer"]["status"] == "working"
            standup.ended("complete")
        assert {run["agent"]: run for run in standup.view("alice")}["Lead"]["status"] == "working"
        standup.tool_finished(key, "ok")


def test_what_a_call_is_about_is_a_name_never_its_content():
    assert standup._about("workspace_read", {"path": "src/app/login.py"}) == "login.py"
    assert standup._about("bash", {"command": "export API_KEY=abc123 && deploy"}) == "export"
    assert standup._about("bash", {"command": "API_KEY=abc123 ./deploy.sh"}) == "./deploy.sh"
    assert standup._about("http_get", {"url": "https://example.com/a?token=x"}) == "example.com"
    about = standup._about("web_search", {"query": "one two three four five six seven"})
    assert about == "one two three four five six…"
    assert standup._about("bash", "not a dict") == ""


def test_administrators_see_statuses_and_tool_names_never_words(clock):
    with standup.running("alice", "s1", "Coder", "coder", "Email my landlord about the rent"):
        standup.tool_started("workspace_read", {"path": "notes/rent.md"})
        [run] = standup.view(None)
        assert run["owner"] == "alice" and run["doing"]["tool"] == "workspace_read"
        assert "request" not in run and "session" not in run and "about" not in run["doing"]
        assert "landlord" not in str(run) and "rent.md" not in str(run)
        assert only()["request"] == "Email my landlord about the rent"  # her own view


def test_nothing_is_kept_without_a_person(clock):
    with standup.running("", "s1", "Coder", "coder", "x") as run_id:
        assert run_id is None
        standup.tool_started("bash", {})  # no run bound: nothing to record
    assert standup.view(None) == []


async def test_an_agent_run_shows_live_then_done(clock, tmp_path, monkeypatch):
    from agents.specialized import create_agent
    from providers import BaseLLMProvider, ContentBlock, LLMResponse
    from security.auth import TokenPayload, bind_principal, reset_principal

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))

    class Scripted(BaseLLMProvider):
        provider_name = "fake"

        def __init__(self, script):
            self.script = list(script)

        def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
            return self.script.pop(0)

    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    agent = create_agent("general", name="Live", wali=MagicMock(), izn=izn)
    agent.ai_model, agent._paused = "m", None
    agent.ai_client = Scripted(
        [LLMResponse(content=[ContentBlock(type="text", text="Done.")], stop_reason="end_turn",
                     usage={"input_tokens": 40, "output_tokens": 2})]
    )  # fmt: skip

    async def checked(name, params):
        return {"stdout": "a.txt", "exit_code": 0}

    agent._execute_tool_checked = checked
    principal = bind_principal(TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "t"))
    try:
        result = await agent.execute("say done", context={"session_id": "s-live"})
        await agent._execute_tool_safe("bash", {"command": "ls -la"})  # outside the run
    finally:
        reset_principal(principal)
    assert result.get("success", True), result
    run = only("alice")
    assert run["status"] == "done" and run["outcome"] == "complete"
    assert run["agent"] == "Live" and run["session"] == "s-live"
    assert run["tokens"]["input"] == 40 and run["request"] == "say done"
    assert run["tools"] == 0  # the call made after the run ended joined no run


@pytest.fixture
def api(tmp_path, monkeypatch, clock):
    from fastapi.testclient import TestClient

    import api.main as main
    from security.auth import MizanAuth

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    auth = MizanAuth("standup-test-signing-key-" * 3, data_dir=str(tmp_path / "users"))
    alice = auth.create_user("alice", "test-password", roles=["user"])
    bob = auth.create_user("bob", "test-password", roles=["user"])
    root = auth.create_user("root", "test-password", roles=["admin"])
    monkeypatch.setattr(main, "auth", auth)

    def headers(user):
        return {"Authorization": "Bearer " + auth.create_token(user)}

    return TestClient(main.app), alice, headers(alice), headers(bob), headers(root)


def test_the_routes_show_a_person_their_own_and_administrators_no_words(api, clock):
    import time

    from security import katib

    client, alice, mine, theirs, admin = api
    clock.t = time.time()  # the recent list compares with the real clock
    with katib.recording(alice.id, "s0", "coder", "Earlier work") as handle:
        katib.finish(handle, "ok", "complete")
    assert katib.flush()
    with standup.running(alice.id, "s1", "Coder", "coder", "Renew my passport"):
        standup.tool_started("workspace_read", {"path": "passport.pdf"})
        own = client.get("/api/standup", headers=mine).json()
        assert own["counts"] == {"working": 1}
        assert own["live"][0]["request"] == "Renew my passport"
        assert [run["request"] for run in own["recent"]] == ["Earlier work"]
        assert client.get("/api/standup", headers=theirs).json()["live"] == []
        assert client.get("/api/admin/standup", headers=mine).status_code == 403
        everyone = client.get("/api/admin/standup", headers=admin).json()
        assert everyone["live"][0]["owner_name"] == "alice"
        assert "passport" not in str(everyone).lower()


def test_a_standup_that_fails_never_stops_the_run(clock, monkeypatch):
    import security.satr as satr

    def broken(text):
        raise RuntimeError("cover failed")

    monkeypatch.setattr(satr, "cover_text", broken)
    ran = []
    with standup.running("alice", "s1", "Coder", "coder", "x") as run_id:
        assert run_id is None  # not shown, but the block runs
        key = standup.tool_started("bash", {"command": "ls"})
        standup.tool_finished(key, "ok")
        ran.append(True)
    assert ran == [True] and standup.view("alice") == []


async def test_parallel_calls_of_one_run_are_each_counted(clock):
    import asyncio

    async def call(n):
        key = standup.tool_started("workspace_read", {"path": f"f{n}.py"})
        await asyncio.sleep(0)
        if n == 1:  # the first to resume: all three have started
            assert len(standup._runs[only()["id"]]["doing"]) == 3
        standup.tool_finished(key, "ok" if n else "error")

    with standup.running("alice", "s1", "Coder", "coder", "read three files"):
        await asyncio.gather(call(1), call(2), call(0))
        run = only()
        assert run["tools"] == 3 and run["errors"] == 1 and run["doing"] is None


def test_tokens_count_in_every_provider_usage_shape(clock):
    # OpenRouter/OpenAI usage arrives normalised as input/output, not Anthropic's names (#120)
    with standup.running("alice", "s1", "Coder", "coder", "Say hello"):
        standup.model_used({"input": 900, "output": 40, "raw": {"prompt_tokens": 900}})
        standup.model_used({"input_tokens": 100, "output_tokens": 10})
        standup.model_used({"input": True, "output": -5})  # never a flag or a negative count
        assert only()["tokens"] == {"input": 1000, "output": 50}
