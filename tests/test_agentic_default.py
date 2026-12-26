"""Mizan acts by default: in hybrid mode the agent loop calls tools itself.

The 19 Dec test chat ran under ``MIZAN_ORCHESTRATION=mizan`` (the compose default):
the model had no tools, so a research request got "search the web for …" lines for
the person to send instead of a search. Hybrid keeps MIZAN's recipes first and lets
the model chain the tools MIZAN gates for everything else.
"""

from __future__ import annotations

import asyncio
import re
from copy import deepcopy
from pathlib import Path

import pytest

from agents.specialized import create_agent
from providers import BaseLLMProvider, ContentBlock, LLMResponse
from security.izn import IznPermission

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = "Determistic coding model maths aur llm par nayi research karo jo kisi ne nahi socha"


class ScriptedProvider(BaseLLMProvider):
    provider_name = "fixture"

    def __init__(self, replies=()):
        self.replies = list(replies)
        self.requests: list[dict] = []

    def create(self, **kwargs):
        self.requests.append(deepcopy(kwargs))
        # The last reply repeats: extra passes (checks, rewrites) hear the same words.
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, LLMResponse):
            return reply
        return LLMResponse([ContentBlock(type="text", text=reply)], model="fixture")


def tool_call(name, call_id="call-1", **arguments):
    return LLMResponse(
        content=[ContentBlock(type="tool_use", id=call_id, name=name, input=arguments)],
        stop_reason="tool_use",
    )


@pytest.fixture
def agent(monkeypatch, tmp_path):
    monkeypatch.delenv("MIZAN_ORCHESTRATION", raising=False)
    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    created = create_agent("general", izn=IznPermission())
    created.ai_client = ScriptedProvider()
    monkeypatch.setattr(
        created,
        "get_tool_schemas",
        lambda: [
            {
                "name": "web_search",
                "description": "Search the web",
                "input_schema": {"type": "object"},
            }
        ],
    )
    monkeypatch.setattr(created, "_chat_tool_allowed", lambda name: True)
    return created


def searches(agent, monkeypatch):
    calls: list[tuple[str, dict]] = []

    async def run(name, params):
        calls.append((name, deepcopy(params)))
        return {"results": [{"title": "Batch-invariant kernels", "url": "https://a.example/1"}]}

    monkeypatch.setattr(agent, "_execute_tool_safe", run)
    return calls


@pytest.mark.parametrize("compose", ["docker-compose.yml", "docker-compose.prod.yml"])
def test_the_compose_files_default_to_hybrid(compose):
    text = (ROOT / compose).read_text(encoding="utf-8")
    assert re.search(r"MIZAN_ORCHESTRATION=\$\{MIZAN_ORCHESTRATION:-hybrid\}", text)


async def test_a_research_request_is_searched_by_the_agent_not_handed_back(agent, monkeypatch):
    calls = searches(agent, monkeypatch)
    # The model finds the search tool itself, then uses it (the catalog loads by need).
    agent.ai_client = ScriptedProvider(
        [
            tool_call("mizan_discover_tools", query="web search"),
            tool_call("web_search", "call-2", query="batch-invariant LLM inference determinism"),
            "Found [1].",
        ]
    )
    await agent.execute(RESEARCH)
    first = agent.ai_client.requests[0]
    assert "mizan_discover_tools" in [tool["name"] for tool in first.get("tools") or []]
    assert "```ask" not in first["system"]
    assert ("web_search", {"query": "batch-invariant LLM inference determinism"}) in calls


async def test_an_agent_set_to_mizan_answers_in_words_on_a_hybrid_server(agent, monkeypatch):
    agent.config = {**(agent.config or {}), "settings": {"orchestration": "mizan"}}
    calls = searches(agent, monkeypatch)
    agent.ai_client = ScriptedProvider(["Words only."])
    await agent.execute(RESEARCH)
    assert not agent.ai_client.requests[0].get("tools") and not calls


async def test_a_claimed_search_with_no_receipt_is_removed(agent, monkeypatch):
    monkeypatch.setenv("MIZAN_TRUTH_GATE", "strict")
    searches(agent, monkeypatch)
    agent.ai_client = ScriptedProvider(
        ["Determinism is studied. I searched the web and found three new papers on it."]
    )
    result = await agent.execute(RESEARCH)
    assert "I searched the web" not in result["result"]


@pytest.mark.parametrize("mode", ["ask", "plan"])
async def test_a_project_change_waits_for_the_person_and_plan_mode_refuses_it(
    monkeypatch, tmp_path, mode
):
    """The real gate, not a patched one: hybrid hands the model project tools, and a
    write still needs a yes (Ask) or never runs (Plan)."""
    from agents.events import bind_event_sink
    from security import approvals
    from security.auth import TokenPayload, bind_principal, reset_principal
    from skills.registry import SkillRegistry
    from workspace.context import bind_workspace, reset_workspace
    from workspace.store import WorkspaceStore

    monkeypatch.delenv("MIZAN_ORCHESTRATION", raising=False)
    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MIZAN_WORKSPACE_ROOT", str(tmp_path / "projects"))
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    user = TokenPayload("amina", "Amina", ["user"], 9999999999, 0, "t")
    principal = bind_principal(user)
    store = WorkspaceStore(user.user_id)
    workspace = store.create("Notes")["id"]
    registry = SkillRegistry()
    registry.discover_builtin()
    created = create_agent("general", skill_registry=registry, izn=IznPermission())
    created.ai_client = ScriptedProvider(
        [tool_call("workspace_write", path="notes.md", content="hi"), "I could not write it."]
    )
    asked: list[str] = []

    async def sink(kind, payload):
        if kind == "approval_request":
            asked.append(payload["tool"])
            asyncio.get_running_loop().call_soon(
                approvals.broker.resolve, user.user_id, payload["approval_id"], "deny"
            )

    context = approvals.ApprovalContext(user.user_id, "chat-1", mode, interactive=True)
    selected = bind_workspace(workspace)
    try:
        with bind_event_sink(sink), approvals.bind_approvals(context):
            await created.execute("explain how the files here fit together, then tidy them")
    finally:
        reset_workspace(selected)
        reset_principal(principal)
    offered = {tool["name"] for tool in created.ai_client.requests[0].get("tools") or []}
    assert "workspace_read" in offered
    assert ("workspace_write" in offered) is (mode == "ask")
    assert asked == (["workspace_write"] if mode == "ask" else [])
    assert store.files(workspace) == {}
