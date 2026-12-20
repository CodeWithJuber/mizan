"""Settings → Oversight lists a person's runs by the agent's name, never its id (#120)."""

import uuid

import pytest
from fastapi.testclient import TestClient

from security import katib


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SECRET_KEY", "test-secret")
    monkeypatch.delenv("MIZAN_RUN_RECORD", raising=False)
    from api import main

    return main, TestClient(main.app, raise_server_exceptions=False)


def record(owner: str, agent: str) -> None:
    with katib.recording(owner, "s1", agent, "say hello") as handle:
        katib.finish(handle, "Hello.", "complete")
    assert katib.flush()


def test_runs_name_their_agent_and_a_gone_agent_has_no_name(api, monkeypatch):
    main, client = api
    made = main.auth.create_user(f"runs-{uuid.uuid4().hex[:8]}", "pw", roles=["user"])
    headers = {"Authorization": f"Bearer {main.auth.create_token(made)}"}

    class Agent:
        name = "Katib the writer"

    monkeypatch.setitem(main.active_agents, "agent-123", Agent())
    monkeypatch.setattr(main, "_agent_visible", lambda user, agent: True)
    record(made.id, "agent-123")
    record(made.id, "agent-gone")

    shown = client.get("/api/runs", headers=headers)
    assert shown.status_code == 200, shown.text
    names = {row["agent"]: row["agent_name"] for row in shown.json()["runs"]}
    assert names == {"agent-123": "Katib the writer", "agent-gone": None}
