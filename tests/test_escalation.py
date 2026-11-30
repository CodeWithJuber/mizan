"""Escalation: the person hands one case up with a note; an administrator answers with
advice and may deny a held action, never allow one; the person closes it."""

import pytest

from security import escalation


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))


def test_a_person_hands_a_case_up_once():
    case = escalation.open_case("alice", "held", "a" * 32, "  is this deploy   safe? ")
    assert case["note"] == "is this deploy safe?" and case["status"] == "open"
    with pytest.raises(ValueError):
        escalation.open_case("alice", "held", "a" * 32, "again")
    with pytest.raises(ValueError):
        escalation.open_case("alice", "email", "x", "")
    assert [c["id"] for c in escalation.waiting()] == [case["id"]]
    assert escalation.mine("bob") == []


def test_an_administrator_advises_or_denies_but_never_allows():
    case = escalation.open_case("alice", "held", "b" * 32, "?")
    with pytest.raises(ValueError):
        escalation.answer(case["id"], "root", "go ahead", action="allow")
    done = escalation.answer(case["id"], "root", "Wrong server: denied.", action="deny")
    assert done["status"] == "answered" and done["action"] == "deny"
    assert escalation.answer(case["id"], "root", "twice") is None  # answered once
    assert escalation.waiting() == []
    assert not escalation.close(case["id"], "bob")  # only its person closes it
    assert escalation.close(case["id"], "alice")


def test_erasing_a_chat_erases_its_cases():
    escalation.open_case("alice", "chat", "s1", "?", session="s1")
    escalation.open_case("alice", "run", "c" * 32, "?", session="s1")  # a run of that chat
    escalation.open_case("alice", "held", "d" * 32, "?", session="s2")
    assert escalation.forget_chat("bob", "s1") == 0
    assert escalation.forget_chat("alice", "s1") == 2
    assert [c["session"] for c in escalation.mine("alice")] == ["s2"]


@pytest.fixture
def api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import api.main as main
    from memory.dhikr import DhikrMemorySystem
    from security.auth import MizanAuth

    monkeypatch.setenv("DB_PATH", str(tmp_path / "chat.db"))
    chat = DhikrMemorySystem(str(tmp_path / "chat.db"))
    auth = MizanAuth("escalation-test-signing-key-" * 3, data_dir=str(tmp_path / "users"))
    amina = auth.create_user("amina", "test-password", roles=["user"])
    other = auth.create_user("other", "test-password", roles=["user"])
    root = auth.create_user("root", "test-password", roles=["admin"])
    notices = []

    async def notify(owner, text, metadata):
        notices.append((owner, text))

    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setattr(main, "memory", chat)
    monkeypatch.setattr(main, "_bab_notify", notify)

    def headers(user):
        return {"Authorization": "Bearer " + auth.create_token(user)}

    people = {
        "amina": amina,
        "mine": headers(amina),
        "theirs": headers(other),
        "admin": headers(root),
    }
    return TestClient(main.app), chat, people, notices


def held_for(owner, session="s1", params=None):
    from security.approvals import ApprovalContext, held_store

    context = ApprovalContext(owner, session, "ask", deferred=True)
    return held_store().hold(
        context, "bash", params or {"command": "deploy --token sk-ant-api03-" + "a" * 40}
    )


def test_a_person_asks_about_their_own_held_action_and_an_admin_denies_it(api):
    from security.approvals import held_store

    client, _chat, people, notices = api
    held = held_for(people["amina"].id)
    asked = {"kind": "held", "ref": held, "note": "Is this the right server?"}
    assert client.post("/api/escalations", json=asked, headers=people["theirs"]).status_code == 404
    case = client.post("/api/escalations", json=asked, headers=people["mine"])
    assert case.status_code == 200, case.text
    case_id = case.json()["id"]
    assert client.post("/api/escalations", json=asked, headers=people["mine"]).status_code == 409
    assert any("asked an administrator" in text for _o, text in notices)  # admins told

    assert client.get("/api/admin/escalations", headers=people["mine"]).status_code == 403
    queue = client.get("/api/admin/escalations", headers=people["admin"]).json()["cases"]
    assert [c["id"] for c in queue] == [case_id] and queue[0]["owner_name"] == "amina"
    shown = client.get(f"/api/admin/escalations/{case_id}", headers=people["admin"]).json()
    assert shown["context"]["held"]["tool"] == "bash"
    assert "sk-ant-api03" not in str(shown["context"]["held"]["params"])  # Satr covered

    answer = {"answer": "Wrong server.", "deny": True}
    done = client.post(
        f"/api/admin/escalations/{case_id}/answer", json=answer, headers=people["admin"]
    )
    assert done.status_code == 200, done.text
    assert done.json()["action"] == "deny"
    item = held_store().get(people["amina"].id, held)
    assert item["status"] == "done" and item["result"]["declined"]  # denied for her, never run
    assert "An administrator: Wrong server." in item["denied_reason"]
    again = client.post(
        f"/api/admin/escalations/{case_id}/answer", json=answer, headers=people["admin"]
    )
    assert again.status_code == 404  # answered once
    assert any(o == people["amina"].id and "answered" in t for o, t in notices)
    mine = client.get("/api/escalations", headers=people["mine"]).json()["cases"]
    assert mine[0]["answer"] == "Wrong server."
    assert (
        client.post(f"/api/escalations/{case_id}/close", headers=people["theirs"]).status_code
        == 404
    )
    assert (
        client.post(f"/api/escalations/{case_id}/close", headers=people["mine"]).status_code == 200
    )


def test_only_a_held_action_is_denied_and_a_chat_case_shows_the_chat(api):
    import asyncio

    client, chat, people, _notices = api
    owner = people["amina"].id
    asyncio.run(chat.authorize_session("s-9", owner, create=True))
    asyncio.run(chat.save_message("s-9", "user", "my key is sk-ant-api03-" + "b" * 40))
    asked = {"kind": "chat", "ref": "s-9", "note": "?"}
    assert client.post("/api/escalations", json=asked, headers=people["theirs"]).status_code == 404
    case_id = client.post("/api/escalations", json=asked, headers=people["mine"]).json()["id"]
    shown = client.get(f"/api/admin/escalations/{case_id}", headers=people["admin"]).json()
    assert shown["context"]["messages"][0]["role"] == "user"
    assert "sk-ant-api03" not in shown["context"]["messages"][0]["content"]
    deny = {"answer": "No.", "deny": True}
    refused = client.post(
        f"/api/admin/escalations/{case_id}/answer", json=deny, headers=people["admin"]
    )
    assert refused.status_code == 422
    advice = {"answer": "That chat looks fine."}
    done = client.post(
        f"/api/admin/escalations/{case_id}/answer", json=advice, headers=people["admin"]
    )
    assert done.status_code == 200 and done.json()["action"] is None
    assert (
        client.get("/api/admin/escalations/" + "f" * 32, headers=people["admin"]).status_code == 404
    )
    assert (
        client.get("/api/admin/escalations/not-an-id", headers=people["admin"]).status_code == 404
    )


def test_a_person_has_at_most_twenty_open_cases_and_old_answered_ones_are_pruned():
    for n in range(escalation.MAX_OPEN):
        escalation.open_case("alice", "chat", f"s{n}", "?", session=f"s{n}")
    with pytest.raises(ValueError):
        escalation.open_case("alice", "chat", "one-more", "?")
    first = escalation.mine("alice")[-1]
    escalation.answer(first["id"], "root", "ok")
    assert escalation.prune(days=0) == 1  # the answered one; open ones wait
    assert len(escalation.mine("alice")) == escalation.MAX_OPEN - 1  # open ones stay


def test_a_case_is_shown_only_while_it_waits_and_a_late_deny_is_not_claimed(api):
    from security.approvals import held_store

    client, _chat, people, _notices = api
    held = held_for(people["amina"].id)
    case_id = client.post(
        "/api/escalations", json={"kind": "held", "ref": held}, headers=people["mine"]
    ).json()["id"]
    # The person decided it themselves before the administrator answered.
    assert held_store().claim(people["amina"].id, held, "deny") is not None
    deny = {"answer": "No.", "deny": True}
    late = client.post(
        f"/api/admin/escalations/{case_id}/answer", json=deny, headers=people["admin"]
    )
    assert late.status_code == 409  # nothing recorded: answer without denying
    advice = client.post(
        f"/api/admin/escalations/{case_id}/answer",
        json={"answer": "Fine."},
        headers=people["admin"],
    )
    assert advice.status_code == 200
    assert (
        client.get(f"/api/admin/escalations/{case_id}", headers=people["admin"]).status_code == 404
    )
