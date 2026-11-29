"""Standup reporter: Claude Code and Codex sessions on a person's computer, read by rules,
sent as statuses with no content, shown on their own Standup only."""

import importlib.util
import json
import os
from pathlib import Path

import pytest

from agents import standup

SCRIPT = Path(__file__).parent.parent / "scripts" / "standup_reporter.py"
spec = importlib.util.spec_from_file_location("standup_reporter", SCRIPT)
reporter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reporter)

NOW = 2_000_000_000.0
SECRET = "Deploy the payroll export to the bank"


def lines(path: Path, items: list[dict], mtime: float = NOW - 5) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(item) for item in items) + "\n", encoding="utf-8")
    os.utime(path, (mtime, mtime))


def stamp(seconds_ago: float) -> str:
    from datetime import UTC, datetime

    return datetime.fromtimestamp(NOW - seconds_ago, UTC).isoformat()


def use(call_id: str, name: str, arguments: dict, ago: float = 30) -> dict:
    return {
        "type": "assistant",
        "timestamp": stamp(ago),
        "cwd": "/home/amina/payroll",
        "message": {
            "content": [{"type": "tool_use", "id": call_id, "name": name, "input": arguments}]
        },
    }


def result(call_id: str) -> dict:
    return {
        "type": "user",
        "timestamp": stamp(20),
        "message": {"content": [{"type": "tool_result", "tool_use_id": call_id}]},
    }


PROMPT = {
    "type": "user",
    "timestamp": stamp(60),
    "cwd": "/home/amina/payroll",
    "message": {"content": SECRET},
}


@pytest.fixture
def homes(tmp_path):
    claude, codex = tmp_path / "claude", tmp_path / "codex"
    project = claude / "projects" / "-home-amina-payroll"
    lines(project / "ask.jsonl", [PROMPT, use("t1", "AskUserQuestion", {"question": SECRET})])
    lines(
        project / "run.jsonl",
        [PROMPT, use("t2", "Bash", {"command": "API_KEY=x ./deploy.sh --prod"})],
    )
    lines(project / "done.jsonl", [PROMPT, use("t3", "Read", {"file_path": "/home/amina/payroll/a.py"}), result("t3"),
                                    {"type": "assistant", "timestamp": stamp(10), "message": {"content": [{"type": "text", "text": "Done."}]}}])  # fmt: skip
    lines(project / "limit.jsonl", [PROMPT, {"type": "assistant", "timestamp": stamp(10),
                                              "message": {"content": [{"type": "text", "text": "You've hit your limit · resets 5pm"}]}}])  # fmt: skip
    lines(project / "lead.jsonl", [PROMPT, use("t4", "Task", {"prompt": "read everything"}),
                                   {"type": "ai-title", "aiTitle": "Payroll export"}])  # fmt: skip
    (project / "lead" / "subagents").mkdir(parents=True)
    (project / "lead" / "subagents" / "agent-1.meta.json").write_text('{"finished": false}')
    (project / "lead" / "subagents" / "agent-2.meta.json").write_text('{"finished": true}')
    lines(
        project / "quiet.jsonl",
        [PROMPT, use("t5", "Bash", {"command": "sleep 900"}, ago=600)],
        mtime=NOW - 600,
    )
    lines(project / "old.jsonl", [PROMPT], mtime=NOW - 3 * 86400)  # outside the window

    day = codex / "sessions" / "2033" / "05" / "18"

    def meta(ident, **extra):
        payload = {"id": ident, "cwd": "/home/amina/shop", **extra}
        return {"timestamp": stamp(90), "type": "session_meta", "payload": payload}

    def event(kind):
        return {"timestamp": stamp(80), "type": "event_msg", "payload": {"type": kind}}

    call = {"timestamp": stamp(40), "type": "response_item",
            "payload": {"type": "function_call", "name": "exec_command", "call_id": "c-1", "arguments": json.dumps({"cmd": ["npm", "test"]})}}  # fmt: skip
    lines(day / "rollout-a-parent.jsonl", [meta("p1"), event("task_started"), call])
    lines(day / "rollout-b-child.jsonl", [meta("k1", parent_thread_id="p1"), event("task_started")])
    lines(day / "rollout-c-done.jsonl", [meta("d1"), event("task_started"), event("task_complete")])
    return claude, codex


def collect(homes, *flags):
    claude, codex = homes
    options = reporter.options_from(
        ["--claude-dir", str(claude), "--codex-dir", str(codex), "--machine", "laptop", *flags]
    )
    return reporter.collect(options, now=NOW)


def test_claude_code_sessions_are_read_by_rules(homes):
    report = collect(homes)
    claude = {
        s["tool"] or s["status"]: s for s in report["sessions"] if s["source"] == "claude-code"
    }
    assert claude["AskUserQuestion"]["status"] == "needs_you"
    assert claude["Task"]["status"] == "waiting"
    assert claude["Task"]["subagents"] == 2 and claude["Task"]["subagents_live"] == 1
    assert claude["blocked"]["status"] == "blocked"
    assert claude["idle"]["status"] == "idle"
    statuses = sorted(s["status"] for s in report["sessions"] if s["source"] == "claude-code")
    assert statuses == [
        "blocked",
        "idle",
        "needs_you",
        "stalled",
        "waiting",
        "working",
    ]  # the old one is out
    assert report["sessions"][0]["status"] == "needs_you"  # what needs you comes first


def test_codex_turns_calls_and_sub_agents(homes):
    codex = [s for s in collect(homes)["sessions"] if s["source"] == "codex"]
    by_status = sorted(s["status"] for s in codex)
    assert by_status == ["idle", "waiting", "working"]
    parent = next(s for s in codex if s["status"] == "waiting")
    assert (
        parent["tool"] == "exec_command"
        and parent["subagents"] == 1
        and parent["subagents_live"] == 1
    )
    assert parent["project"] == "shop"


def test_nothing_said_leaves_unless_asked_and_names_can_be_hidden(homes):
    plain = json.dumps(collect(homes))
    assert SECRET not in plain and "Payroll export" not in plain and "deploy.sh" not in plain
    assert "API_KEY" not in plain
    detailed = collect(homes, "--details")
    lead = next(s for s in detailed["sessions"] if s["tool"] == "Task")
    assert lead["title"] == "Payroll export"
    run = next(s for s in detailed["sessions"] if s["tool"] == "Bash" and s["status"] == "working")
    assert run["about"] == "deploy.sh"  # the program, never the VAR=value before it
    assert SECRET not in json.dumps(detailed)
    hidden = collect(homes, "--hide-names")
    assert all(s["project"] not in ("payroll", "shop") for s in hidden["sessions"])


@pytest.fixture
def api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import api.main as main
    from security.auth import MizanAuth

    standup.reset()
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    auth = MizanAuth("standup-reporter-test-key-" * 3, data_dir=str(tmp_path / "users"))
    alice = auth.create_user("alice", "test-password", roles=["user"])
    bob = auth.create_user("bob", "test-password", roles=["user"])
    monkeypatch.setattr(main, "auth", auth)

    def headers(user):
        return {"Authorization": "Bearer " + auth.create_token(user)}

    yield TestClient(main.app), headers(alice), headers(bob)
    standup.reset()


def test_a_report_shows_on_its_owners_standup_only_and_expires(api, homes, monkeypatch):
    client, mine, theirs = api
    report = collect(homes)
    sent = client.post("/api/standup/external", json=report, headers=mine)
    assert sent.status_code == 200 and sent.json()["sessions"] == len(report["sessions"])
    [machine] = client.get("/api/standup", headers=mine).json()["external"]
    assert machine["machine"] == "laptop" and machine["sessions"][0]["status"] == "needs_you"
    assert client.get("/api/standup", headers=theirs).json()["external"] == []
    bad = {**report, "sessions": [{**report["sessions"][0], "status": "on fire"}]}
    assert client.post("/api/standup/external", json=bad, headers=mine).status_code == 422
    assert client.post("/api/standup/external", json=report).status_code == 401
    later = standup._now() + standup.EXTERNAL_SECONDS + 1
    monkeypatch.setattr(standup, "_now", lambda: later)
    assert client.get("/api/standup", headers=mine).json()["external"] == []  # it stopped reporting


def test_a_live_wait_means_needs_you_and_ended_sessions_are_ignored(homes, monkeypatch):
    checked = []

    def exists(pid, sig):
        checked.append((pid, sig))
        if pid != 1:
            raise ProcessLookupError

    monkeypatch.setattr(os, "kill", exists)
    claude, _codex = homes
    (claude / "sessions").mkdir()
    long_busy = {
        "pid": 1,
        "sessionId": "run",
        "status": "waiting",
        "statusUpdatedAt": int((NOW - 3600) * 1000),
    }
    (claude / "sessions" / "1.json").write_text(json.dumps(long_busy))
    ended = {"pid": 2, "sessionId": "done", "status": "busy", "updatedAt": int((NOW - 5) * 1000)}
    (claude / "sessions" / "2.json").write_text(json.dumps(ended))
    (claude / "sessions" / "3.json").write_text("[1, 2, 3]")  # not an object: ignored
    report = collect(homes)
    run = next(s for s in report["sessions"] if s["tool"] == "Bash" and s["quiet_seconds"] < 60)
    assert run["status"] == "needs_you"  # a permission prompt over a pending Bash call
    assert any(s["status"] == "idle" for s in report["sessions"])  # its process ended
    assert all(sig == 0 for _pid, sig in checked)  # only the existence check, ever


def test_on_windows_no_process_is_touched(monkeypatch):
    def forbidden(*args):
        raise AssertionError("os.kill ends a process on Windows")

    monkeypatch.setattr(os, "kill", forbidden)
    monkeypatch.setattr(os, "name", "nt")
    assert reporter._alive(1, NOW - 5, NOW) is True  # a recent file
    assert reporter._alive(1, NOW - 3600, NOW) is False


def test_what_a_call_is_about_never_carries_a_quoted_secret_or_a_path():
    assert reporter.about("Bash", {"command": 'API_KEY="abc def" ./run.sh --prod'}) == "run.sh"
    assert reporter.about("Bash", {"command": "/home/u/client-acme/bin/deploy --all"}) == "deploy"
    assert reporter.about("Bash", {"command": "echo 'unclosed"}) == ""
    assert reporter.about("exec_command", json.dumps({"cmd": ["TOKEN=x", "npm", "test"]})) == "npm"
    assert reporter.about("Read", {"file_path": "C:\\\\Users\\\\a\\\\secret-plan.md"}).endswith(
        "secret-plan.md"
    )


def test_a_long_codex_turn_stays_open_when_its_start_is_not_in_the_part_read():
    call = {"timestamp": "2033-05-18T00:00:00+00:00", "type": "response_item",
            "payload": {"type": "function_call", "name": "exec_command", "call_id": "c9", "arguments": "{}"}}  # fmt: skip
    assert reporter.codex_status([call], NOW, NOW - 300)["status"] == "stalled"  # open, quiet
    assert reporter.codex_status([], NOW, NOW - 300)["status"] == "idle"
    assert reporter.codex_status([], NOW, NOW - 5)["status"] == "working"  # being written


def test_blocked_only_on_an_error_message_not_on_words_in_a_normal_answer():
    def answer(text):
        return [
            PROMPT,
            {
                "type": "assistant",
                "timestamp": stamp(5),
                "message": {"content": [{"type": "text", "text": text}]},
            },
        ]

    assert (
        reporter.claude_status(
            answer("Added the /login route and a rate limit."), NOW, NOW - 300, ""
        )["status"]
        == "idle"
    )
    assert (
        reporter.claude_status(answer("API Error: 529 overloaded"), NOW, NOW - 300, "")["status"]
        == "blocked"
    )
    assert (
        reporter.claude_status(
            answer("Claude AI usage limit reached|1800000000"), NOW, NOW - 300, ""
        )["status"]
        == "blocked"
    )


def test_odd_local_files_and_names_never_stop_a_report(homes, tmp_path):
    claude, _codex = homes
    project = claude / "projects" / "-home-amina-payroll"
    (project / "deep.jsonl").write_text("[" * 100_000 + "\n")
    os.mkfifo(project / "pipe.jsonl")  # never opened: reading it would hang
    assert reporter.machine_name("Müller-PC") == "Mller-PC"
    assert reporter.machine_name("éé") == "computer"
    report = collect(homes)
    assert report["sessions"]
    assert reporter._seconds(1e12, 1e7) == 1e7


def test_the_server_address_and_redirects_keep_the_key_safe(monkeypatch):
    import http.server
    import threading
    import urllib.error

    with pytest.raises(SystemExit):
        reporter.server("http://mizan.example.com")  # the key would travel in clear
    with pytest.raises(SystemExit):
        reporter.server("https://user:pw@mizan.example.com")
    assert reporter.server("http://localhost:8000/api/") == "http://localhost:8000"
    assert reporter.server("https://mizan.example.com/") == "https://mizan.example.com"

    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            seen.append(self.headers.get("X-API-Key"))
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:1/elsewhere")
            self.end_headers()

        def log_message(self, *args):
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.handle_request, daemon=True).start()
    monkeypatch.setenv("MIZAN_API_KEY", "key-1")
    with pytest.raises(urllib.error.HTTPError):
        reporter.send(f"http://127.0.0.1:{httpd.server_port}", {"machine": "m", "sessions": []})
    httpd.server_close()
    assert seen == ["key-1"]  # sent once, to the server named; the redirect was refused


def test_reports_of_computers_that_stopped_are_dropped_for_everyone(monkeypatch):
    standup.reset()
    clock = [NOW]
    monkeypatch.setattr(standup, "_now", lambda: clock[0])
    standup.report_external("alice", "laptop", [])
    clock[0] += standup.EXTERNAL_SECONDS + 1
    standup.report_external("bob", "desktop", [])  # someone else reports later
    assert "alice" not in standup._external and list(standup._external) == ["bob"]
    standup.reset()
