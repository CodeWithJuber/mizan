"""Headless runs (mizan run): one task over the chat stream, its answer back, every
approval answered Deny because no one is there, an exit status by outcome."""

import json
import time

import httpx
import pytest

import headless


def sse(*events) -> bytes:
    return "".join(f"event: {kind}\ndata: {json.dumps(data)}\n\n" for kind, data in events).encode()


class Server:
    def __init__(self, events, status=200):
        self.events, self.status = events, status
        self.posts: list[tuple[str, dict]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        self.posts.append((request.url.path, body))
        assert request.headers.get("x-api-key") == "key-1"
        if request.url.path == "/api/chat/stream":
            if self.status != 200:
                return httpx.Response(self.status, json={"detail": "nope"})
            return httpx.Response(200, content=sse(*self.events))
        return httpx.Response(200, json={"ok": True})


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.delenv("MIZAN_TOKEN", raising=False)
    monkeypatch.setenv("MIZAN_API_KEY", "key-1")


def test_a_task_comes_back_with_its_answer_and_usage():
    server = Server(
        [
            ("chat_stream", {"chunk": "Hel"}),
            ("tool_start", {"name": "workspace_run"}),
            ("chat_stream", {"chunk": "lo"}),
            ("chat_complete", {"response": "Hello", "usage": {"tokens": 12}, "success": True}),
        ]
    )
    shown: list[str] = []
    outcome = headless.run(
        "say hello", url="http://localhost:8000/api", mode="plan", project="p1",
        transport=httpx.MockTransport(server), on_text=shown.append,
    )  # fmt: skip
    assert outcome.ok and outcome.answer == "Hello" and outcome.usage == {"tokens": 12}
    assert outcome.tools == ["workspace_run"] and "".join(shown) == "Hello"
    path, body = server.posts[0]
    assert path == "/api/chat/stream" and body["content"] == "say hello"
    assert body["permission_mode"] == "plan" and body["workspace_id"] == "p1"
    assert body["session_id"].startswith("headless-")


def test_every_question_is_answered_deny_with_the_reason():
    approval = "a" * 32
    server = Server(
        [
            ("approval_request", {"approval_id": approval, "tool": "bash"}),
            ("chat_complete", {"response": "I could not run it.", "success": True}),
        ]
    )
    outcome = headless.run("clean up", url="http://x", transport=httpx.MockTransport(server))
    assert outcome.denied == ["bash"]
    path, body = server.posts[1]
    assert path == f"/api/chat/approvals/{approval}"
    assert body == {"decision": "deny", "reason": headless.NO_ONE}


def test_a_failure_or_a_refusal_is_not_ok():
    failed = Server([("error", {"error_code": "paused", "message": "MIZAN is paused"})])
    outcome = headless.run("x", url="http://x", transport=httpx.MockTransport(failed))
    assert not outcome.ok and outcome.error["error_code"] == "paused"
    refused = Server([], status=401)
    outcome = headless.run("x", url="http://x", transport=httpx.MockTransport(refused))
    assert not outcome.ok and outcome.error["status"] == 401


def test_it_needs_credentials_and_a_web_address(monkeypatch):
    monkeypatch.delenv("MIZAN_API_KEY")
    with pytest.raises(ValueError):
        headless.credentials()
    with pytest.raises(ValueError):
        headless.base_url("ftp://x")


def test_mizan_run_prints_json_and_exits_by_the_outcome(monkeypatch):
    from backend import cli
    from backend import headless as module
    from click.testing import CliRunner

    calls = []

    def fake(task, **options):
        calls.append((task, options))
        return module.Outcome(ok=task == "fine", answer="done", denied=["bash"])

    monkeypatch.setattr(module, "run", fake)
    result = CliRunner().invoke(cli.main, ["run", "fine", "--json", "--mode", "plan"])
    assert result.exit_code == 0, result.output
    printed = json.loads(result.output)
    assert printed["ok"] is True and printed["denied"] == ["bash"]
    assert calls[0][1]["mode"] == "plan" and calls[0][1]["on_text"] is None
    failed = CliRunner().invoke(cli.main, ["run", "broken", "--json"])
    assert failed.exit_code == 1


def test_a_stream_that_keeps_sending_stops_at_the_timeout():
    def chatty(request: httpx.Request) -> httpx.Response:
        def beats():
            for _ in range(400):
                time.sleep(0.005)
                yield b": still working\n\n"

        return httpx.Response(200, content=beats())

    started = time.monotonic()
    outcome = headless.run("x", url="http://localhost:8000", timeout=0.3,
                           transport=httpx.MockTransport(chatty))  # fmt: skip
    assert time.monotonic() - started < 1.5
    assert not outcome.ok and outcome.error["code"] == "timeout"


def test_mizan_run_exits_2_with_json_when_it_cannot_start(monkeypatch):
    from backend import cli
    from backend import headless as module
    from click.testing import CliRunner

    monkeypatch.delenv("MIZAN_API_KEY")
    missing = CliRunner().invoke(cli.main, ["run", "x", "--json"])
    assert missing.exit_code == 2
    assert json.loads(missing.stdout)["error"]["code"] == "usage"

    def refused(task, **options):
        raise httpx.ConnectError("[/x] connection refused")  # markup-like text is harmless

    monkeypatch.setattr(module, "run", refused)
    gone = CliRunner().invoke(cli.main, ["run", "x", "--json"])
    assert gone.exit_code == 2 and json.loads(gone.stdout)["error"]["code"] == "unreachable"
    plain = CliRunner().invoke(cli.main, ["run", "x"])
    assert plain.exit_code == 2 and plain.stdout == ""  # the note went to stderr
