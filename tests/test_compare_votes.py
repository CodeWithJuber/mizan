"""Blind Compare votes (docs/compare.md): a vote counts only with the first reveal, before
any label was seen; the store keeps who voted only as a hash and never the prompt or the
answers; the leaderboard and the vote list show a person their own votes, and everyone's
only to administrators."""

import hashlib
import json
import sqlite3

import pytest
from fastapi import Depends, FastAPI, Header
from fastapi.testclient import TestClient

from api import modes
from api.artifacts import require_auth
from compare import votes
from security.auth import TokenPayload, bind_principal, reset_principal

PEOPLE = {
    name: TokenPayload(name, name.title(), roles, 9999999999, 0, f"{name}-session")
    for name, roles in (("alice", ["user"]), ("bob", ["user"]), ("root", ["admin"]))
}
PROMPT = "which river is longest"
ANSWER = "an answer only its model wrote"


async def signed_in(x_user: str = Header("alice")):
    """As enforce_api_access in api/main.py: the request's principal is bound while it runs."""
    principal = PEOPLE[x_user]
    binding = bind_principal(principal)
    try:
        yield principal
    finally:
        reset_principal(binding)


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def client(data, monkeypatch):
    async def answer(model, system, messages, max_tokens):
        if model == "model-down":
            raise RuntimeError("provider refused the request")
        return f"{ANSWER} ({model})", 10, 10

    monkeypatch.setattr(modes, "_chat_completion", answer)
    app = FastAPI(dependencies=[Depends(signed_in)])
    app.include_router(modes.router)
    app.dependency_overrides[require_auth] = signed_in
    return TestClient(app, raise_server_exceptions=False)


def blind(client, models=("model-a", "model-b"), user="alice", judge=False):
    resp = client.post(
        "/api/compare",
        json={"prompt": PROMPT, "models": list(models), "judge": judge},
        headers={"X-User": user},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def reveal(client, compare_id, user="alice", **body):
    return client.post(f"/api/compare/{compare_id}/reveal", json=body, headers={"X-User": user})


# ── vote integrity ────────────────────────────────────────────────────────────


def test_a_vote_sent_with_the_first_reveal_counts(client):
    round_ = blind(client)
    first = reveal(client, round_["compare_id"], choice="B")
    assert first.status_code == 200
    body = first.json()
    assert body["mapping"] == {"A": "model-a", "B": "model-b"}
    assert body["vote_recorded"] is True and body["reason"] is None
    assert body["user_choice"] == "B"
    entry = modes._COMPARE_STORE[round_["compare_id"]]
    assert entry["revealed"] is True and entry["voted"] == "B"


def test_a_vote_after_the_labels_were_seen_is_refused(client):
    round_ = blind(client)
    seen = reveal(client, round_["compare_id"])
    assert seen.status_code == 200
    assert seen.json()["vote_recorded"] is False and seen.json()["reason"] == "no_choice"
    late = reveal(client, round_["compare_id"], choice="A")
    assert late.status_code == 409
    assert late.json()["detail"]["code"] == "already_revealed"
    # The mapping is still shown to its owner when no vote comes with it.
    again = reveal(client, round_["compare_id"])
    assert again.status_code == 200 and again.json()["mapping"]["A"] == "model-a"
    assert votes.mine("alice")[1] == 0


def test_a_second_vote_is_refused_too(client):
    round_ = blind(client)
    assert reveal(client, round_["compare_id"], choice="A").json()["vote_recorded"] is True
    assert reveal(client, round_["compare_id"], choice="B").status_code == 409
    rows, total = votes.mine("alice")
    assert total == 1 and rows[0]["winner"] == "model-a"


def test_a_judged_round_is_revealed_and_takes_no_vote(client, monkeypatch):
    async def answer(model, system, messages, max_tokens):
        if "impartial judge" in system:
            return json.dumps({"scores": {}, "winner": "A", "reason": "r"}), 10, 10
        return f"{ANSWER} ({model})", 10, 10

    monkeypatch.setattr(modes, "_chat_completion", answer)
    judged = blind(client, judge=True)
    assert judged["mapping"] == {"A": "model-a", "B": "model-b"}
    assert judged["vote_recorded"] is False
    assert reveal(client, judged["compare_id"], choice="A").status_code == 409
    assert votes.mine("alice")[1] == 0


def test_a_tie_is_a_vote_for_neither(client):
    round_ = blind(client, models=("model-a", "model-b", "model-c"))
    body = reveal(client, round_["compare_id"], choice="tie").json()
    assert body["vote_recorded"] is True
    (row,), _ = votes.mine("alice")
    assert row["tie"] is True and row["winner"] is None
    assert row["models"] == ["model-a", "model-b", "model-c"]


def test_an_unknown_choice_is_refused_before_anything(client):
    round_ = blind(client)
    assert reveal(client, round_["compare_id"], choice="Z").status_code == 400
    # Nothing was revealed: the vote can still come.
    assert reveal(client, round_["compare_id"], choice="A").json()["vote_recorded"] is True


def test_a_round_with_an_unavailable_model_stores_no_vote(client):
    round_ = blind(client, models=("model-a", "model-down"))
    assert round_["results"][1]["response"].startswith("[model unavailable:")
    body = reveal(client, round_["compare_id"], choice="A").json()
    assert body["vote_recorded"] is False and body["reason"] == "model_unavailable"
    assert body["mapping"] == {"A": "model-a", "B": "model-down"}
    assert votes.mine("alice")[1] == 0


def test_a_model_writing_the_unavailable_text_itself_does_not_void_the_vote(client, monkeypatch):
    async def answer(model, system, messages, max_tokens):
        return "[model unavailable: just kidding]", 10, 10

    monkeypatch.setattr(modes, "_chat_completion", answer)
    round_ = blind(client)
    assert reveal(client, round_["compare_id"], choice="A").json()["vote_recorded"] is True


def test_only_the_owner_reveals_or_votes(client):
    round_ = blind(client, user="alice")
    assert reveal(client, round_["compare_id"], user="bob", choice="A").status_code == 404
    assert reveal(client, round_["compare_id"], user="root", choice="A").status_code == 404
    assert reveal(client, round_["compare_id"], choice="A").json()["vote_recorded"] is True


def test_an_unwritable_data_dir_still_reveals(client, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", "/proc/mizan-nope")
    round_ = blind(client)
    resp = reveal(client, round_["compare_id"], choice="A")
    assert resp.status_code == 200
    assert resp.json()["mapping"] == {"A": "model-a", "B": "model-b"}
    assert resp.json()["vote_recorded"] is False and resp.json()["reason"] == "store_unavailable"
    # Reads and deletes say what they found: nothing.
    assert client.get("/api/compare/votes").json()["total"] == 0
    assert client.get("/api/compare/leaderboard").json()["models"] == []
    assert client.delete("/api/compare/votes").json() == {"deleted": 0}


# ── what is stored ────────────────────────────────────────────────────────────


def test_a_vote_keeps_a_hash_of_its_owner_and_no_text(client, data):
    round_ = blind(client, models=("model-b", "model-a"))
    reveal(client, round_["compare_id"], choice="A")
    path = data / "compare_votes.db"
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        rows = [dict(row) for row in conn.execute("SELECT * FROM votes")]
    assert len(rows) == 1
    row = rows[0]
    assert set(row) == {"id", "owner", "models", "winner", "tie", "created_at"}
    assert row["owner"] == hashlib.sha256(b"alice").hexdigest()
    assert json.loads(row["models"]) == ["model-b", "model-a"]
    assert row["winner"] == "model-b" and row["tie"] == 0
    assert row["created_at"].endswith("+00:00")
    raw = path.read_bytes()
    assert b"alice" not in raw
    assert PROMPT.encode() not in raw and ANSWER.encode() not in raw


def test_an_older_store_gains_missing_columns_when_opened(data):
    with sqlite3.connect(data / "compare_votes.db") as conn:
        conn.execute("CREATE TABLE votes (id TEXT PRIMARY KEY, owner TEXT NOT NULL)")
    votes.record("alice", ["model-a", "model-b"], "model-a")
    (row,), total = votes.mine("alice")
    assert total == 1 and row["models"] == ["model-a", "model-b"] and row["tie"] is False


# ── routes ────────────────────────────────────────────────────────────────────


def vote(client, user, winner, loser, times=1):
    for _ in range(times):
        round_ = blind(client, models=(winner, loser), user=user)
        assert reveal(client, round_["compare_id"], user=user, choice="A").json()["vote_recorded"]


def test_the_leaderboard_shows_your_votes_and_everyones_only_to_admins(client):
    vote(client, "alice", "model-a", "model-b", times=3)
    vote(client, "alice", "model-b", "model-a")
    vote(client, "bob", "model-c", "model-a", times=2)

    mine = client.get("/api/compare/leaderboard").json()
    assert mine["scope"] == "me" and mine["rounds"] == 4 and mine["tie_param"] == 0
    assert [row["model"] for row in mine["models"]] == ["model-a", "model-b"]
    top = mine["models"][0]
    assert top["score"] == pytest.approx(0.5 * 1.0986123, abs=1e-6)
    assert (top["rounds"], top["wins"], top["losses"], top["ties"]) == (4, 3, 1, 0)
    assert top["low"] <= top["high"]
    assert mine["unrated"] == []

    assert client.get("/api/compare/leaderboard?scope=all").status_code == 403
    assert (
        client.get("/api/compare/leaderboard?scope=all", headers={"X-User": "bob"}).status_code
        == 403
    )
    everyone = client.get("/api/compare/leaderboard?scope=all", headers={"X-User": "root"}).json()
    assert everyone["scope"] == "all" and everyone["rounds"] == 6
    assert {row["model"] for row in everyone["models"]} == {"model-a", "model-b", "model-c"}
    # An administrator's own board holds only their own votes (none).
    assert client.get("/api/compare/leaderboard", headers={"X-User": "root"}).json()["rounds"] == 0
    assert client.get("/api/compare/leaderboard?scope=team").status_code == 422


def test_your_votes_are_listed_a_page_at_a_time_without_text(client):
    vote(client, "alice", "model-a", "model-b", times=3)
    vote(client, "bob", "model-c", "model-a")
    page = client.get("/api/compare/votes?limit=2&offset=0").json()
    assert page["total"] == 3 and page["limit"] == 2 and page["offset"] == 0
    assert len(page["votes"]) == 2
    rest = client.get("/api/compare/votes?limit=2&offset=2").json()
    assert len(rest["votes"]) == 1
    ids = {v["id"] for v in page["votes"]} | {v["id"] for v in rest["votes"]}
    assert len(ids) == 3
    assert set(page["votes"][0]) == {"id", "models", "winner", "tie", "created_at"}
    assert PROMPT not in json.dumps(page) and ANSWER not in json.dumps(page)
    assert client.get("/api/compare/votes?limit=201").status_code == 422
    assert client.get("/api/compare/votes?offset=-1").status_code == 422


def test_deleting_your_votes_removes_only_yours(client):
    vote(client, "alice", "model-a", "model-b", times=2)
    vote(client, "bob", "model-c", "model-a", times=3)
    assert client.delete("/api/compare/votes").json() == {"deleted": 2}
    assert client.get("/api/compare/votes").json()["total"] == 0
    assert client.get("/api/compare/votes", headers={"X-User": "bob"}).json()["total"] == 3
    assert client.delete("/api/compare/votes").json() == {"deleted": 0}
    everyone = client.get("/api/compare/leaderboard?scope=all", headers={"X-User": "root"}).json()
    assert everyone["rounds"] == 3
