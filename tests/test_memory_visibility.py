"""Loop 7 slice 1: memory is visible, deletable and isolated per user.

Acceptance (written before the code):
1. A user lists their own memories with provenance: source, created,
   confidence and tags on every entry.
2. A user deletes one memory; it leaves list and recall, and the audit
   receipt (tombstone) carries no content.
3. Another user cannot list, read or delete it (404); anonymous gets 401.
4. Episodic shadow memories are surfaced labelled shadow / not used in
   recall — never silently recalled — and are deletable like the rest.
"""

import httpx
import pytest


@pytest.fixture
def people(monkeypatch, tmp_path):
    monkeypatch.setenv("SECRET_KEY", "test-secret")
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MIZAN_EPISODIC", "shadow")
    from api import main

    monkeypatch.setattr(main, "_private_memories", {})
    users = {
        name: main.auth.create_user(f"vis-{name}", "pw", roles=["user"])
        for name in ("amina", "bilal")
    }
    headers = {
        name: {"Authorization": f"Bearer {main.auth.create_token(user)}"}
        for name, user in users.items()
    }
    return main, users, headers


async def _client(main):
    transport = httpx.ASGITransport(app=main.app)
    return httpx.AsyncClient(transport=transport, base_url="http://test")


async def test_list_carries_provenance_and_delete_leaves_content_free_receipt(people):
    main, _users, headers = people
    async with await _client(main) as client:
        saved = await client.post(
            "/api/daftar",
            json={"content": "Amina's exam is on Thursday", "tags": ["exam"]},
            headers=headers["amina"],
        )
        assert saved.status_code == 200, saved.text
        note_id = saved.json()["id"]

        mine = (await client.get("/api/daftar", headers=headers["amina"])).json()
        (entry,) = [e for e in mine["entries"] if e["id"] == note_id]
        assert entry["source"]["label"] == "you added it"
        assert entry["created"]
        assert entry["confidence"] is not None
        assert entry["tags"] == ["exam"]
        assert entry["shadow"] is False

        deleted = await client.delete(f"/api/daftar/{note_id}", headers=headers["amina"])
        assert deleted.status_code == 200, deleted.text
        body = deleted.json()
        assert body["forgotten"] == {"note": 1}
        receipt = body["receipt"]
        assert receipt["kind"] == "notes" and receipt["removed"]["notes"] == 1
        assert "Thursday" not in str(receipt)  # tombstone carries no content

        after = (await client.get("/api/daftar", headers=headers["amina"])).json()
        assert not [e for e in after["entries"] if e["id"] == note_id]
        receipts = (await client.get("/api/daftar/receipts", headers=headers["amina"])).json()
        assert receipts["receipts"] and "Thursday" not in str(receipts)

        again = await client.delete(f"/api/daftar/{note_id}", headers=headers["amina"])
        assert again.status_code == 404


async def test_cross_user_isolation_and_anonymous(people):
    main, _users, headers = people
    async with await _client(main) as client:
        saved = await client.post(
            "/api/daftar",
            json={"content": "Amina's private address note", "tags": ["private"]},
            headers=headers["amina"],
        )
        note_id = saved.json()["id"]

        theirs = (await client.get("/api/daftar", headers=headers["bilal"])).json()
        assert not [e for e in theirs["entries"] if e["id"] == note_id]
        assert "private address" not in str(theirs)

        denied = await client.delete(f"/api/daftar/{note_id}", headers=headers["bilal"])
        assert denied.status_code == 404
        # Still there for its owner: the denied delete removed nothing.
        mine = (await client.get("/api/daftar", headers=headers["amina"])).json()
        assert [e["id"] for e in mine["entries"] if e["id"] == note_id] == [note_id]

        for method, url in (
            ("GET", "/api/daftar"),
            ("DELETE", f"/api/daftar/{note_id}"),
            ("GET", "/api/daftar/receipts"),
        ):
            anon = await client.request(method, url)
            assert anon.status_code == 401, (method, url, anon.status_code)


async def test_episodic_shadow_surfaced_labelled_and_deletable(people):
    main, users, headers = people
    from memory import episodic

    kept = episodic.hear_now(
        users["amina"].id, "chat-a", "My daughter starts school in Lahore next week."
    )
    assert kept["kept"], kept

    async with await _client(main) as client:
        mine = (await client.get("/api/daftar?kind=episode", headers=headers["amina"])).json()
        (episode,) = mine["entries"]
        assert episode["kind"] == "episode"
        assert "school in Lahore" in episode["content"]
        assert episode["shadow"] is True
        assert episode["used_in_recall"] is False
        assert episode["source"]["kind"] == "chat"
        assert episode["created"]
        assert "shadow" in episode["tags"]

        theirs = (await client.get("/api/daftar?kind=episode", headers=headers["bilal"])).json()
        assert theirs["entries"] == []
        denied = await client.delete(f"/api/daftar/{episode['id']}", headers=headers["bilal"])
        assert denied.status_code == 404

        deleted = await client.delete(f"/api/daftar/{episode['id']}", headers=headers["amina"])
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["forgotten"] == {"episode": 1}
        assert "Lahore" not in str(deleted.json().get("receipt", {}))
        after = (await client.get("/api/daftar?kind=episode", headers=headers["amina"])).json()
        assert after["entries"] == []
    assert episodic.counts(users["amina"].id) == {"episodes": 0, "lasting": 0}
