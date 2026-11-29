"""Katib: every step of a run, kept per person, hash-chained, replayable and judged."""

import pytest

from memory import stateless
from security import katib


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MIZAN_RUN_RECORD", raising=False)
    monkeypatch.delenv("MIZAN_REVIEW_RATE", raising=False)
    return tmp_path


def recorded(owner="alice", session="s1", agent="coder"):
    with katib.recording(owner, session, agent, "deploy the site") as handle:
        katib.model("claude-opus-5-5", {"input_tokens": 120, "output_tokens": 30})
        katib.tool(
            "bash",
            {"command": "export API_KEY=sk-ant-api03-" + "a" * 40},
            {"stdout": "done", "exit_code": 0},
            {"hash": "f" * 64},
        )
        katib.finish(handle, "Deployed.", "complete")
    assert katib.flush()  # the writer has stored it
    return handle["id"]


def test_a_run_is_replayed_step_by_step():
    run = recorded()
    shown = katib.replay("alice", run)
    assert [s["kind"] for s in shown["steps"]] == ["request", "model", "tool", "answer"]
    assert shown["intact"] and shown["status"] == "complete"
    tool = shown["steps"][2]
    assert tool["tool"] == "bash" and tool["receipt"] == "f" * 64
    assert "sk-ant-api03" not in str(tool["input"])  # Satr covered the secret
    assert shown["steps"][1] == {**shown["steps"][1], "model": "claude-opus-5-5"}
    assert katib.replay("bob", run) is None  # another person's record holds nothing


def test_a_changed_step_breaks_the_chain(data):
    run = recorded()
    with katib._connect("alice") as conn:
        conn.execute("UPDATE steps SET data = ? WHERE run = ? AND seq = 3", ('{"text": "x"}', run))
    assert not katib.replay("alice", run)["intact"]
    with katib._connect("alice") as conn:
        conn.execute("DELETE FROM steps WHERE run = ? AND seq = 3", (run,))
    assert not katib.replay("alice", run)["intact"]


def test_nothing_is_kept_for_stateless_runs_or_when_off(monkeypatch):
    with stateless.bind(True), katib.recording("alice", "s", "a", "x") as handle:
        assert handle is None
    monkeypatch.setenv("MIZAN_RUN_RECORD", "off")
    with katib.recording("alice", "s", "a", "x") as handle:
        assert handle is None
    katib.tool("bash", {}, {}, None)  # nothing bound: nothing written
    assert katib.runs("alice") == []


def test_verdicts_and_the_scorecard():
    good, bad = recorded(), recorded()
    katib.judge("alice", good, "sound", "", "alice")
    katib.judge("alice", bad, "flawed", "deployed to the wrong server", "alice")
    flawed = katib.runs("alice", verdict="flawed")
    assert [r["id"] for r in flawed] == [bad] and flawed[0][
        "note"
    ] == "deployed to the wrong server"
    assert katib.scorecard(["alice"]) == {"coder": {"sound": 1, "flawed": 1}}
    with pytest.raises(ValueError):
        katib.judge("alice", good, "meh", "", "alice")
    assert katib.judge("alice", "0" * 32, "sound", "", "alice") is None


def test_only_sampled_runs_wait_for_review(monkeypatch):
    monkeypatch.setenv("MIZAN_REVIEW_RATE", "1")
    picked = recorded()
    monkeypatch.setenv("MIZAN_REVIEW_RATE", "0")
    recorded()
    assert [r["id"] for r in katib.sampled("alice")] == [picked]
    katib.judge("alice", picked, "sound", "", "admin")
    assert katib.sampled("alice") == []


def test_a_chat_erased_takes_its_runs_and_old_runs_are_pruned(monkeypatch):
    kept, erased = recorded(session="keep"), recorded(session="gone")
    assert katib.forget_chat("alice", "gone") == 1
    assert [r["id"] for r in katib.runs("alice")] == [kept]
    assert katib.replay("alice", erased) is None
    with katib._connect("alice") as conn:
        conn.execute("UPDATE runs SET started = 0")
    assert katib.prune("alice") == 1 and katib.runs("alice") == []


async def test_an_agent_run_is_recorded_with_its_tool_steps(monkeypatch):
    from unittest.mock import MagicMock

    from agents.base import BaseAgent
    from agents.specialized import create_agent
    from security.auth import TokenPayload, bind_principal, reset_principal

    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    agent = create_agent("general", name="Recorder", wali=MagicMock(), izn=izn)

    async def impl(self, task, context, *_args, **_kwargs):
        async def tool(**_params):
            return {"stdout": "ok", "exit_code": 0}

        self.tools["probe"] = tool
        await self._execute_tool_safe("probe", {"path": "a.txt"})
        return {"success": True, "result": "All done.", "task_verified": True, "isnad": {}}

    monkeypatch.setattr(BaseAgent, "_execute_impl", impl)
    principal = bind_principal(TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "t"))
    try:
        await agent.execute("check the file", {"session_id": "chat-7"})
    finally:
        reset_principal(principal)
    [row] = katib.runs("alice")
    assert row["session"] == "chat-7" and row["status"] == "complete"
    shown = katib.replay("alice", row["id"])
    kinds = [s["kind"] for s in shown["steps"]]
    assert kinds[0] == "request" and kinds[-1] == "answer" and "tool" in kinds
    assert shown["steps"][-1]["text"] == "All done." and shown["intact"]


def test_odd_tool_results_never_break_a_run():
    with katib.recording("alice", "s", "a", "x") as handle:
        katib.tool("t", {"k": 1}, {1: "a", "b": 2, (1, 2): object()}, None)  # mixed keys
        katib.finish(handle, "done", "complete")
    shown = katib.replay("alice", handle["id"])
    assert shown["intact"] and shown["steps"][1]["tool"] == "t"


def test_secrets_in_the_request_and_answer_are_covered():
    secret = "sk-ant-api03-" + "b" * 40
    with katib.recording("alice", "s", "a", f"use {secret} please") as handle:
        katib.finish(handle, f"I used {secret}", "complete")
    shown = katib.replay("alice", handle["id"])
    assert secret not in str(shown) and "use" in shown["request"]


def test_only_the_persons_own_flawed_verdict_teaches_their_account(monkeypatch):
    from tadbir import khatimah

    signals = []
    monkeypatch.setattr(khatimah, "signal", lambda owner, kind, chat="": signals.append(owner))
    run = recorded()
    katib.judge("alice", run, "flawed", "wrong", "root")  # an administrator's verdict
    assert signals == []
    katib.judge("alice", run, "flawed", "wrong", "alice")
    assert signals == ["alice"]


def test_a_corrupt_step_reads_as_changed_not_as_an_error():
    run = recorded()
    with katib._connect("alice") as conn:
        conn.execute("UPDATE steps SET data = 'not json' WHERE run = ? AND seq = 1", (run,))
    shown = katib.replay("alice", run)
    assert not shown["intact"] and shown["steps"][1]["unreadable"]


def test_everyones_old_runs_are_pruned_daily():
    recorded(owner="alice")
    recorded(owner="bob")
    for owner in ("alice", "bob"):
        with katib._connect(owner) as conn:
            conn.execute("UPDATE runs SET started = 0")
    assert katib.prune_all() == 2
    assert katib.runs("alice") == [] and katib.runs("bob") == []
