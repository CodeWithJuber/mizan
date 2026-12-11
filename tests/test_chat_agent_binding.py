"""The agent belongs to the chat (docs/personal-agents.md, "Which agent answers a chat").

``PATCH /api/chat/{id}`` binds a chat to an agent the person may use (``null``: MIZAN's
own agent); a message that names an agent binds its chat to it. A message that names
none is answered by the chat's agent, then the person's default agent, then MIZAN's
own. Each saved answer records the agent that wrote it.
"""

import asyncio
import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from memory.dhikr import DhikrMemorySystem
from security.auth import MizanAuth


class AnsweringAgent:
    """An agent that only says which agent answered."""

    ai_model = "test"
    max_tool_turns = 10

    def __init__(self, agent_id, name, *, role="wakil", owner_id=None, shared=True):
        self.id, self.name, self.role = agent_id, name, role
        self.owner_id, self.shared = owner_id, shared
        self.config: dict = {}
        self.answered: list[str] = []
        self._llm_calls: list = []
        self._last_tool_results: list = []
        self.artifacts: list = []

    def to_dict(self):
        return {"id": self.id, "name": self.name, "role": self.role}

    async def execute(self, content, context, **callbacks):
        self.answered.append(content)
        await callbacks["stream_callback"](self.name)
        return {"success": True, "result": self.name, "usage": {"model": "test"}}


@pytest.fixture
def team(tmp_path, monkeypatch):
    import api.main as main

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path / "data"))
    memory = DhikrMemorySystem(str(tmp_path / "memory.db"))
    auth = MizanAuth("agent-binding-signing-key-" * 4, data_dir=str(tmp_path / "users"))
    users = {name: auth.create_user(name, "pw", roles=["user"]) for name in ("amina", "omar")}
    tokens = {
        name: {"Authorization": "Bearer " + auth.create_token(user)} for name, user in users.items()
    }
    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setattr(main, "memory", memory)
    monkeypatch.setenv("DB_PATH", memory.db_path)
    monkeypatch.setattr(main, "active_sessions", {})
    monkeypatch.setattr(main, "_stream_sessions", set())
    monkeypatch.setattr(main, "_stream_runs", {})
    monkeypatch.setattr(main, "chat_agent_for", AsyncMock(side_effect=lambda user, agent: agent))
    monkeypatch.setattr(main, "manager", SimpleNamespace(broadcast=AsyncMock(), send=AsyncMock()))
    agents = {
        "first": AnsweringAgent("first-agent", "First"),
        "mizan": AnsweringAgent("mizan-agent", "Khalifah", role="khalifah"),
        "amina": AnsweringAgent("amina-agent", "Zaid", owner_id=users["amina"].id, shared=False),
        "tutor": AnsweringAgent("tutor-agent", "Tutor", owner_id=users["amina"].id, shared=False),
        "omar": AnsweringAgent("omar-agent", "Omar's", owner_id=users["omar"].id, shared=False),
    }
    monkeypatch.setattr(main, "active_agents", {agent.id: agent for agent in agents.values()})
    return SimpleNamespace(
        main=main,
        client=TestClient(main.app),
        tokens=tokens,
        users=users,
        memory=memory,
        agents=agents,
    )


def send(team, session, who="amina", **extra):
    body = {"session_id": session, "content": "salam", "request_id": str(uuid.uuid4())}
    response = team.client.post(
        "/api/chat/stream", json={**body, **extra}, headers=team.tokens[who]
    )
    assert response.status_code == 200, response.text
    events = []
    for frame in response.text.split("\n\n"):
        data = [line[6:] for line in frame.splitlines() if line.startswith("data: ")]
        if data:
            events.append(json.loads("\n".join(data)))
    return next(event for event in events if event["type"] == "chat_complete")


def saved_agents(team, session):
    rows = asyncio.run(team.memory.get_messages(session))
    return [row["agent_id"] for row in rows if row["role"] == "assistant"]


def chat_agent(team, session, who="amina"):
    response = team.client.get(f"/api/chat/{session}", headers=team.tokens[who])
    assert response.status_code == 200, response.text
    return response.json()["agent_id"]


def test_a_message_naming_no_agent_uses_the_chat_then_the_default_then_mizans_own(team):
    agents = team.agents
    # No chat agent, no default: MIZAN's own agent answers, and the answer says so.
    done = send(team, "c-1")
    assert done["agent"] == "Khalifah" and done["agent_id"] == "mizan-agent"
    assert agents["mizan"].answered == ["salam"]
    assert saved_agents(team, "c-1") == ["mizan-agent"]
    assert chat_agent(team, "c-1") is None  # nothing was bound by a message naming none

    # The person's default agent comes next.
    put = team.client.put(
        "/api/agents/default", json={"agent_id": "amina-agent"}, headers=team.tokens["amina"]
    )
    assert put.json() == {"agent_id": "amina-agent"}
    assert send(team, "c-1")["agent_id"] == "amina-agent"

    # The chat's own agent wins over the default: here MIZAN's own (null).
    bound = team.client.patch(
        "/api/chat/c-1", json={"agent_id": None}, headers=team.tokens["amina"]
    )
    assert bound.status_code == 200, bound.text
    assert bound.json() == {"session_id": "c-1", "agent_id": "mizan-agent"}
    assert chat_agent(team, "c-1") == "mizan-agent"
    assert send(team, "c-1")["agent_id"] == "mizan-agent"

    # And another of the person's own agents.
    tutor = team.client.patch(
        "/api/chat/c-1", json={"agent_id": "tutor-agent"}, headers=team.tokens["amina"]
    )
    assert tutor.json() == {"session_id": "c-1", "agent_id": "tutor-agent"}
    assert send(team, "c-1")["agent_id"] == "tutor-agent"
    assert saved_agents(team, "c-1") == [
        "mizan-agent",
        "amina-agent",
        "mizan-agent",
        "tutor-agent",
    ]


def test_a_message_naming_an_agent_binds_its_chat(team):
    assert send(team, "c-2", agent_id="tutor-agent")["agent_id"] == "tutor-agent"
    assert chat_agent(team, "c-2") == "tutor-agent"
    # The next message names none: the chat's agent answers it.
    assert send(team, "c-2")["agent_id"] == "tutor-agent"
    assert team.agents["tutor"].answered == ["salam", "salam"]


def test_another_persons_private_agent_is_refused_and_nothing_changes(team):
    send(team, "c-3", agent_id="tutor-agent")
    refused = team.client.patch(
        "/api/chat/c-3",
        json={"agent_id": "omar-agent", "title": "Renamed"},
        headers=team.tokens["amina"],
    )
    assert refused.status_code == 404
    assert chat_agent(team, "c-3") == "tutor-agent"
    titles = team.client.get("/api/chat/sessions/list", headers=team.tokens["amina"]).json()
    assert [row["title"] for row in titles["sessions"]] == [None]
    # Unknown agents and someone else's chat are refused alike.
    for body in ({"agent_id": "no-such-agent"}, {"agent_id": ""}):
        response = team.client.patch("/api/chat/c-3", json=body, headers=team.tokens["amina"])
        assert response.status_code in (404, 422), body
    assert (
        team.client.patch(
            "/api/chat/c-3", json={"agent_id": "omar-agent"}, headers=team.tokens["omar"]
        ).status_code
        == 404
    )
    # A message naming someone else's private agent is answered by MIZAN's own, which
    # its saved answer records, and the chat keeps its own agent.
    done = send(team, "c-3", agent_id="omar-agent")
    assert done["agent_id"] == "mizan-agent" and team.agents["omar"].answered == []
    assert saved_agents(team, "c-3")[-1] == "mizan-agent"
    assert chat_agent(team, "c-3") == "tutor-agent"


def test_the_binding_survives_a_restart(team):
    send(team, "c-4", agent_id="amina-agent")
    reopened = DhikrMemorySystem(team.memory.db_path)
    assert asyncio.run(reopened.session_agent(team.users["amina"].id, "c-4")) == "amina-agent"
    # Someone else never reads it.
    assert asyncio.run(reopened.session_agent(team.users["omar"].id, "c-4")) is None
    team.main.memory = reopened
    assert chat_agent(team, "c-4") == "amina-agent"


def test_a_deleted_agent_falls_back_cleanly(team):
    send(team, "c-5", agent_id="amina-agent")
    team.client.put(
        "/api/agents/default", json={"agent_id": "amina-agent"}, headers=team.tokens["amina"]
    )
    del team.main.active_agents["amina-agent"]
    # The chat no longer names an agent, the default is gone: MIZAN's own answers.
    assert chat_agent(team, "c-5") is None
    done = send(team, "c-5")
    assert done["agent_id"] == "mizan-agent"
    assert asyncio.run(team.memory.session_agent(team.users["amina"].id, "c-5")) is None
    # A stale page that still names the deleted agent is answered too, not refused.
    assert send(team, "c-5", agent_id="amina-agent")["agent_id"] == "mizan-agent"
    # Earlier answers keep the id of the agent that wrote them.
    assert saved_agents(team, "c-5") == ["amina-agent", "mizan-agent", "mizan-agent"]


def test_mizans_own_agent_is_found_once_per_listing(team, monkeypatch):
    # The review of PR D: GET /api/agents looked MIZAN's own agent up once per agent.
    calls = []
    looked_up = team.main._mizan_own_agent

    def counted():
        calls.append(1)
        return looked_up()

    monkeypatch.setattr(team.main, "_mizan_own_agent", counted)
    response = team.client.get("/api/agents", headers=team.tokens["amina"])
    assert response.status_code == 200, response.text
    listed = response.json()["agents"]
    assert len(listed) == 4  # the two shared agents and Amina's two own
    assert [agent["id"] for agent in listed if agent["mizan_own"]] == ["mizan-agent"]
    assert len(calls) == 1


def test_an_administrators_shared_agent_is_never_mizans_own(team, monkeypatch):
    # With no agent that no person owns, MIZAN has no agent of its own: an administrator's
    # shared agent, even a Khalifah, is never taken for it (docs/personal-agents.md).
    main, users = team.main, team.users
    admins = AnsweringAgent("admin-agent", "Admin's", role="khalifah", owner_id="admin-1")
    zaid = team.agents["amina"]
    monkeypatch.setattr(main, "active_agents", {admins.id: admins, zaid.id: zaid})
    assert main._mizan_own_agent() is None

    listed = team.client.get("/api/agents", headers=team.tokens["amina"]).json()["agents"]
    assert {agent["id"] for agent in listed} == {"admin-agent", "amina-agent"}
    assert not any(agent["mizan_own"] for agent in listed)
    # A chat naming none is answered by the person's own agent first, named as itself...
    assert send(team, "c-own")["agent_id"] == "amina-agent"
    # ...and by a shared one when they have none of their own.
    assert send(team, "c-omar", who="omar")["agent_id"] == "admin-agent"
    # "Back to MIZAN's own agent" with none to go back to unbinds the chat.
    send(team, "c-back", agent_id="amina-agent")
    answer = team.client.patch(
        "/api/chat/c-back", json={"agent_id": None}, headers=team.tokens["amina"]
    )
    assert answer.status_code == 200 and answer.json()["agent_id"] is None
    # Channels and watchers fall back the same way.
    assert asyncio.run(main._default_agent_for(users["amina"].id)) is zaid
    assert asyncio.run(main._default_agent_for(users["omar"].id)) is admins
