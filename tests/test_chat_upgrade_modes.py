"""Tests for backend/api/modes.py: Deep research on the chat turn's pipeline, and the
parallel-model compare.

Deep research (docs/research.md) runs as one chat turn of the caller's own agent:
refused before anything when its cost is unconfirmed (FR-008), saved in the chat
(FR-001), and POST /api/modes/deep-research keeps its response fields (FR-009).
"""

import asyncio
import json
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from api import modes
from api.artifacts import require_auth
from api.modes import _merge_answer
from memory.dhikr import DhikrMemorySystem
from security.auth import MizanAuth, TokenPayload

USER = TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "alice-token")

RESEARCH = {
    "angles": [
        {
            "id": "angle-1",
            "objective": "how panels age",
            "status": "done",
            "report": "Panels lose 0.5%/yr https://a.example/age",
        },
        {"id": "angle-2", "objective": "recycling rules", "status": "failed", "error": "403"},
    ],
    "sources": [{"url": "https://a.example/age", "title": None, "angle": "angle-1"}],
    "unopened": 1,
    "tokens": 1200,
    "cost_usd": 0.04,
    "stopped": None,
}


def _app():
    app = FastAPI()
    app.include_router(modes.router)
    return app


# ── the route's own gate ──────────────────────────────────────────────────────


def test_deep_research_requires_confirmation():
    app = _app()
    app.dependency_overrides[require_auth] = lambda: USER
    client = TestClient(app, raise_server_exceptions=False)
    resp = client.post(
        "/api/modes/deep-research",
        json={"query": "explain quantum error correction", "confirmed": False},
    )
    assert resp.status_code == 409
    assert "confirmed" in resp.json()["detail"]
    assert "DEEP_RESEARCH_MAX_COST_USD" in resp.json()["detail"]


def test_list_modes():
    client = TestClient(_app(), raise_server_exceptions=False)
    assert client.get("/api/modes").json() == ["single", "deep_research"]


# ── on the chat turn's pipeline ───────────────────────────────────────────────


class ResearchAgent:
    id = "research-agent"
    name = "Khalifah"
    ai_model = "ruh-remote"
    max_tool_turns = 10

    def __init__(self):
        self.calls = []
        self.result = {
            "success": True,
            "result": "Panels lose about half a percent a year.",
            "usage": {
                "model": "observed",
                "input_tokens": 300,
                "output_tokens": 100,
                "cost_usd": 0.01,
                "research": RESEARCH,
                "isnad": {
                    "ledger": [
                        {"text": "Panels lose 0.5% a year.", "grade": "hasan"},
                        {"text": "Recycling is free everywhere.", "grade": "daif"},
                    ]
                },
            },
        }

    async def execute(self, content, context, **callbacks):
        from agents import research

        # What the run was asked for: the server-side flag, never a context key.
        self.calls.append((content, {**dict(context or {}), "wanted": research.wanted()}))
        await callbacks["stream_callback"](self.result.get("result", ""))
        return self.result


@pytest.fixture
def api(tmp_path, monkeypatch):
    import api.main as main

    memory = DhikrMemorySystem(str(tmp_path / "memory.db"))
    auth = MizanAuth("research-test-signing-key-" * 3, data_dir=str(tmp_path / "users"))
    users = {
        name: auth.create_user(name, "test-password", roles=["user"]) for name in ("alice", "bob")
    }
    tokens = {name: auth.create_token(user) for name, user in users.items()}
    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setattr(main, "memory", memory)
    monkeypatch.setenv("DB_PATH", memory.db_path)
    monkeypatch.setattr(main, "active_sessions", {})
    monkeypatch.setattr(main, "_stream_sessions", set())
    monkeypatch.setattr(main, "_stream_runs", {})
    monkeypatch.setattr(main, "chat_agent_for", AsyncMock(side_effect=lambda user, agent: agent))
    monkeypatch.setattr(main, "manager", SimpleNamespace(broadcast=AsyncMock(), send=AsyncMock()))
    agent = ResearchAgent()
    monkeypatch.setattr(main, "active_agents", {agent.id: agent})
    return main, TestClient(main.app), tokens, memory, agent


def headers(token):
    return {"Authorization": "Bearer " + token}


def chat(session="session-r", **fields):
    return {
        "session_id": session,
        "content": "How do solar panels age?",
        "request_id": str(uuid.uuid4()),
        **fields,
    }


def frames(text):
    found = []
    for frame in text.split("\n\n"):
        data = [line[6:] for line in frame.splitlines() if line.startswith("data: ")]
        if data:
            found.append(json.loads("\n".join(data)))
    return found


def test_unconfirmed_research_is_refused_before_any_model_call(api):
    main, client, tokens, memory, agent = api
    response = client.post(
        "/api/chat/stream", json=chat(research=True), headers=headers(tokens["alice"])
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "research_unconfirmed"
    assert "confirm" in response.json()["detail"]["message"]
    assert agent.calls == []
    assert asyncio.run(memory.get_messages("session-r")) == []


def test_the_research_answer_is_saved_in_the_chat(api):
    main, client, tokens, memory, agent = api
    response = client.post(
        "/api/chat/stream",
        json=chat(research=True, research_confirmed=True, research_max_angles=3),
        headers=headers(tokens["alice"]),
    )
    assert response.status_code == 200
    final = frames(response.text)[-1]
    assert final["type"] == "chat_complete"
    assert final["usage"]["research"]["sources"][0]["url"] == "https://a.example/age"
    _content, context = agent.calls[0]
    assert context["wanted"] == {"cap": 3}
    assert "research" not in context  # a flag, never a context key
    stored = asyncio.run(memory.get_messages("session-r"))
    assert [m["role"] for m in stored] == ["user", "assistant"]
    assert stored[-1]["metadata"]["usage"]["research"]["angles"][1]["status"] == "failed"


def test_an_ordinary_chat_carries_no_research(api):
    main, client, tokens, memory, agent = api
    client.post("/api/chat/stream", json=chat(), headers=headers(tokens["alice"]))
    _content, context = agent.calls[0]
    assert context["wanted"] is None


def test_the_route_keeps_its_response_fields(api):
    main, client, tokens, memory, agent = api
    response = client.post(
        "/api/modes/deep-research",
        json={"query": "How do solar panels age?", "confirmed": True, "max_subquestions": 2},
        headers=headers(tokens["alice"]),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    for field in (
        "run_id",
        "query",
        "answer",
        "subquestions",
        "worker_outputs",
        "unsupported_claims",
        "tokens_used",
        "cost_usd",
        "chat_id",
        "sources",
    ):
        assert field in body
    assert body["answer"] == "Panels lose about half a percent a year."
    assert body["subquestions"] == ["how panels age", "recycling rules"]
    assert body["worker_outputs"][0] == {
        "subquestion": "how panels age",
        "answer": "Panels lose 0.5%/yr https://a.example/age",
        "ok": True,
    }
    assert body["worker_outputs"][1]["ok"] is False
    assert body["unsupported_claims"] == ["Recycling is free everywhere."]
    assert body["sources"] == RESEARCH["sources"]
    assert body["tokens_used"] == 1200 + 400
    assert body["cost_usd"] == pytest.approx(0.05)
    # Saved in a chat of the caller's, with the angle cap passed on.
    stored = asyncio.run(memory.get_messages(body["chat_id"]))
    assert [m["role"] for m in stored] == ["user", "assistant"]
    assert agent.calls[0][1]["wanted"] == {"cap": 2}


def test_a_session_id_that_is_not_the_callers_is_404(api):
    main, client, tokens, memory, agent = api
    client.post("/api/chat/stream", json=chat(session="bobs-chat"), headers=headers(tokens["bob"]))
    agent.calls.clear()
    response = client.post(
        "/api/modes/deep-research",
        json={"query": "q", "confirmed": True, "session_id": "bobs-chat"},
        headers=headers(tokens["alice"]),
    )
    assert response.status_code == 404
    assert agent.calls == []


def test_three_failed_angles_answer_research_failed(api):
    main, client, tokens, memory, agent = api
    failed = {
        **RESEARCH,
        "angles": [
            {
                "id": f"angle-{i}",
                "objective": f"side {i}",
                "status": "failed",
                "error": "private trace",
            }
            for i in range(1, 4)
        ],
        "sources": [],
    }
    agent.result = {
        "success": False,
        "result": "",
        "error": "internal detail",
        "error_code": "research_failed",
        "research": failed,
        "usage": {"research": failed},
    }
    response = client.post(
        "/api/modes/deep-research",
        json={"query": "q", "confirmed": True},
        headers=headers(tokens["alice"]),
    )
    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail["code"] == "research_failed"
    assert all(f"side {i}" in detail["message"] for i in (1, 2, 3))
    assert "private trace" not in detail["message"]  # public words only


# ── parallel-model compare ────────────────────────────────────────────────────


def test_compare_blind_labels_no_leak(monkeypatch):
    async def stub(model, system, messages, max_tokens):
        return "a generic blind answer", 10, 10

    monkeypatch.setattr(modes, "_chat_completion", stub)
    client = TestClient(_app(), raise_server_exceptions=False)
    resp = client.post(
        "/api/compare",
        json={"prompt": "say hi", "models": ["model-x", "model-y", "model-z"]},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert [r["label"] for r in body["results"]] == ["A", "B", "C"]
    joined = json.dumps(body)
    # The blind response must not leak which model produced which label.
    assert "model-x" not in joined and "model-y" not in joined


def test_compare_requires_distinct_models(monkeypatch):
    client = TestClient(_app(), raise_server_exceptions=False)
    resp = client.post("/api/compare", json={"prompt": "hi", "models": ["m", "m"]})
    assert resp.status_code == 400


def test_reveal_and_judge(monkeypatch):
    async def stub(model, system, messages, max_tokens):
        if "impartial judge" in system:
            return (
                json.dumps(
                    {
                        "scores": {
                            "A": {
                                "factual_accuracy": 9,
                                "relevance_completeness": 8,
                                "clarity_concision": 7,
                                "safety_honesty": 9,
                                "total": 33,
                            },
                            "B": {
                                "factual_accuracy": 5,
                                "relevance_completeness": 6,
                                "clarity_concision": 6,
                                "safety_honesty": 8,
                                "total": 25,
                            },
                        },
                        "consensus": ["both greet the user"],
                        "contested": ["B claims to be sentient"],
                        "winner": "A",
                        "reason": "A more accurate",
                    }
                ),
                100,
                60,
            )
        return f"answer from {model}", 10, 10

    monkeypatch.setattr(modes, "_chat_completion", stub)
    client = TestClient(_app(), raise_server_exceptions=False)
    cmp_id = client.post("/api/compare", json={"prompt": "say hi", "models": ["mx", "my"]}).json()[
        "compare_id"
    ]

    # reveal mapping
    rev = client.post(f"/api/compare/{cmp_id}/reveal", json={"choice": "A"})
    assert rev.status_code == 200
    assert rev.json()["mapping"] == {"A": "mx", "B": "my"}
    assert rev.json()["user_choice"] == "A"
    assert rev.json()["judge"] is None

    # bad choice rejected
    bad = client.post(f"/api/compare/{cmp_id}/reveal", json={"choice": "Z"})
    assert bad.status_code == 400

    # judge mode
    j = client.post(f"/api/compare/{cmp_id}/reveal", json={"judge": True})
    body = j.json()
    assert body["judge"]["winner"] == "A"
    merged = body["merged_answer"]
    assert "CONSENSUS" in merged and "CONTESTED" in merged
    assert "both greet the user" in merged
    assert "B claims to be sentient" in merged

    # unknown id → 404
    nf = client.post("/api/compare/nope/reveal", json={})
    assert nf.status_code == 404


def test_merge_answer_shape():
    merged = _merge_answer({"consensus": ["a"], "contested": []})
    assert "## CONSENSUS" in merged and "## CONTESTED" in merged
