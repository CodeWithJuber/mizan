"""Coding workspace, phase 2: a project's settings (FR-005 to FR-007).

- a project keeps its defaults (model, effort, permission mode) and a cap per run;
- a rule can be tried before it is saved (``POST .../rules/test``);
- each change is a Sakk receipt naming the fields changed, never their values, listed
  by ``GET .../settings/history``;
- a chat turn on the project uses its defaults for what the message leaves out, and the
  project's cap stops a run at the agent's own wrap-up (``_run_limit_reached``).
"""

import json
from datetime import datetime
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from api import coding_workspace as api
from security.auth import TokenPayload
from workspace.store import WorkspaceStore

USER = TokenPayload("amina", "Amina", ["user"], 9999999999, 0, "t")
OTHER = TokenPayload("other", "Other", ["user"], 9999999999, 0, "t")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_WORKSPACE_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    from security import sakk

    sakk._STORES.clear()
    workspace = WorkspaceStore(USER.user_id).create("App")["id"]
    app = FastAPI()
    app.include_router(api.router)
    who = {"user": USER}
    app.dependency_overrides[api.require_auth] = lambda: who["user"]
    return TestClient(app, raise_server_exceptions=False), workspace, who


def test_defaults_and_a_run_cap_are_saved_listed_and_cleared(client):
    http, workspace, _ = client
    base = f"/api/workspaces/{workspace}"
    saved = http.patch(
        base,
        json={
            "defaults": {"model": "claude-haiku-5-5", "effort": "low", "permission_mode": "ask"},
            "run_usd": 0.5,
        },
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["defaults"] == {
        "model": "claude-haiku-5-5",
        "effort": "low",
        "permission_mode": "ask",
    }
    assert body["run_usd"] == 0.5
    listed = {item["id"]: item for item in http.get("/api/workspaces").json()["workspaces"]}
    assert listed[workspace]["defaults"]["effort"] == "low"
    assert listed[workspace]["run_usd"] == 0.5
    # A part left out of defaults is the agent's own again; null clears the cap.
    partial = http.patch(base, json={"defaults": {"effort": "max"}, "run_usd": None}).json()
    assert partial["defaults"] == {"effort": "max"}
    assert partial["run_usd"] is None
    assert http.patch(base, json={"defaults": {}}).json()["defaults"] == {}


@pytest.mark.parametrize(
    "bad",
    [
        {"defaults": {"effort": "turbo"}},
        {"defaults": {"permission_mode": "yolo"}},
        {"defaults": {"model": "has spaces in it"}},
        {"defaults": {"agent_id": "x"}},  # no default agent (spec clarification)
        {"run_usd": 0},
        {"run_usd": 101},
        {"run_usd": -1},
    ],
)
def test_bad_settings_are_refused(client, bad):
    http, workspace, _ = client
    assert http.patch(f"/api/workspaces/{workspace}", json=bad).status_code == 422


def test_another_persons_project_answers_404(client):
    http, workspace, who = client
    who["user"] = OTHER
    base = f"/api/workspaces/{workspace}"
    assert http.patch(base, json={"run_usd": 1}).status_code == 404
    assert (
        http.post(f"{base}/rules/test", json={"tool": "bash", "command": "ls"}).status_code == 404
    )
    assert http.get(f"{base}/settings/history").status_code == 404


def test_a_rule_can_be_tried_before_it_is_saved(client):
    http, workspace, _ = client
    base = f"/api/workspaces/{workspace}"
    rules = [
        {"effect": "deny", "tool": "workspace_run", "match": "git push*"},
        {"effect": "allow", "tool": "workspace_run", "match": "npm test*"},
        {"effect": "ask", "tool": "workspace_write", "match": "migrations/**"},
    ]

    def effect(**body):
        response = http.post(f"{base}/rules/test", json=body)
        assert response.status_code == 200, response.text
        return response.json()

    # Rules sent with the question are tried as they are, saved or not.
    assert (
        effect(tool="workspace_run", command="git push origin main", rules=rules)["effect"]
        == "deny"
    )
    assert (
        effect(tool="workspace_run", command="npm test -- --watch", rules=rules)["effect"]
        == "allow"
    )
    assert effect(tool="workspace_write", path="migrations/001.sql", rules=rules)["effect"] == "ask"
    unmatched = effect(tool="workspace_run", command="ls -la", rules=rules)
    assert unmatched == {"effect": None, "decides": "mode"}
    # Without rules in the question, the project's saved rules answer.
    http.patch(base, json={"rules": rules[:1]})
    assert effect(tool="workspace_run", command="git push --force")["effect"] == "deny"
    assert effect(tool="workspace_run", command="npm test")["effect"] is None
    assert http.post(f"{base}/rules/test", json={"tool": "", "command": "x"}).status_code == 422


def test_each_change_is_a_receipt_naming_its_fields_not_their_values(client):
    http, workspace, _ = client
    base = f"/api/workspaces/{workspace}"
    http.patch(base, json={"run_usd": 2.5, "defaults": {"model": "secret-model-name"}})
    http.patch(base, json={"goal": "A prayer-times app"})
    history = http.get(f"{base}/settings/history")
    assert history.status_code == 200, history.text
    body = history.json()
    assert set(body) == {"changes"}
    changes = body["changes"]
    assert [change["fields"] for change in changes] == [["goal"], ["defaults", "run_usd"]]
    assert all(set(change) == {"fields", "at"} for change in changes)
    # `at` is the receipt's own time and nothing else; read as text it can hold "2.5"
    # (12.534 seconds), so the values are looked for everywhere but there.
    assert all(datetime.fromisoformat(change["at"]) for change in changes)
    text = json.dumps([change["fields"] for change in changes])
    assert "secret-model-name" not in text and "2.5" not in text and "prayer" not in text


def test_history_is_found_under_many_newer_receipts_of_other_kinds(client):
    """A person's chain holds every tool call too: the history reads past them."""
    from security import sakk

    http, workspace, _ = client
    base = f"/api/workspaces/{workspace}"
    http.patch(base, json={"run_usd": 1})
    chain = sakk.store()
    for number in range(600):
        chain.append(USER.user_id, "tool", {"tool": "workspace_read", "n": number})
    changes = http.get(f"{base}/settings/history").json()["changes"]
    assert [change["fields"] for change in changes] == [["run_usd"]]


def test_an_unreadable_chain_shows_no_history_not_an_error(client, monkeypatch):
    from security import sakk

    http, workspace, _ = client

    def broken():
        raise OSError("read-only data directory")

    monkeypatch.setattr(sakk, "store", broken)
    history = http.get(f"/api/workspaces/{workspace}/settings/history")
    assert history.status_code == 200, history.text
    assert history.json() == {"changes": []}


def test_a_null_name_changes_nothing_and_is_not_named_in_the_receipt(client):
    http, workspace, _ = client
    base = f"/api/workspaces/{workspace}"
    assert http.patch(base, json={"name": None}).status_code == 422
    assert http.patch(base, json={"name": None, "run_usd": 1}).status_code == 200
    assert http.get(base.rsplit("/", 1)[0]).json()["workspaces"][0]["name"] == "App"
    changes = http.get(f"{base}/settings/history").json()["changes"]
    assert [change["fields"] for change in changes] == [["run_usd"]]


def test_the_store_reads_a_projects_settings_for_a_chat_turn(client):
    _, workspace, _ = client
    store = WorkspaceStore(USER.user_id)
    assert store.settings(workspace) == {"defaults": {}, "run_usd": None}
    store.set_settings(workspace, defaults={"effort": "high"}, run_usd=0.25)
    assert store.settings(workspace) == {"defaults": {"effort": "high"}, "run_usd": 0.25}
    with pytest.raises(HTTPException) as missing:
        store.settings("ws-nope")
    assert missing.value.status_code == 404


async def test_the_projects_cap_stops_a_run_at_the_agents_wrap_up(tmp_path, monkeypatch):
    """The tighter of the agent's own cap and the project's applies, and says which."""
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    from agents.specialized import create_agent
    from api import iqtisad

    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    agent = create_agent("general", name="Coder", wali=MagicMock(), izn=izn)
    with iqtisad.bind_run() as spend:
        spend["usd"] = 0.30
        assert agent._run_limit_reached() is None  # no cap anywhere
        with iqtisad.project_cap(0.25):
            reached = agent._run_limit_reached()
        assert reached == {"limit": "usd", "max": 0.25, "used": 0.3, "source": "project"}
        agent.config["max_run_usd"] = 0.2  # the agent's own is tighter
        with iqtisad.project_cap(0.25):
            assert agent._run_limit_reached()["source"] == "agent"
        assert agent._run_limit_reached()["source"] == "agent"
    with pytest.raises(ValueError), iqtisad.project_cap(0):
        pass
