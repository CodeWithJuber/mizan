"""Devices (docs/devices.md): pairing a person's own browser or computer, its socket, revoking.

Every credential here is made at run time; none is written in the test's text.
"""

import asyncio
import functools
import hashlib
import json
import sqlite3
import time
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.websockets import WebSocketDisconnect


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Alice and Bob signed in; a fresh device store and channel."""
    from fastapi.testclient import TestClient

    import api.main as main
    from devices import channel
    from security.auth import MizanAuth

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    auth = MizanAuth("devices-test-signing-key-" * 3, data_dir=str(tmp_path / "users"))
    alice = auth.create_user("alice", "test-" + "pass-" + "word", roles=["user"])
    bob = auth.create_user("bob", "test-" + "pass-" + "word", roles=["user"])
    monkeypatch.setattr(main, "auth", auth)
    # Fresh limits per test: the module's own buckets outlive a test.
    for name in ("_device_codes", "_device_claims"):
        monkeypatch.setattr(main, name, main.RateLimiter(per_minute=10, burst=10))
    channel.reset()
    headers = {
        u.username: {"Authorization": "Bearer " + auth.create_token(u)} for u in (alice, bob)
    }
    yield SimpleNamespace(
        main=main, client=TestClient(main.app), headers=headers, alice=alice, bob=bob,
        data=tmp_path,
    )  # fmt: skip
    channel.reset()


def pair(env, who="alice", kind="browser"):
    response = env.client.post("/api/devices/pair", json={"kind": kind}, headers=env.headers[who])
    assert response.status_code == 200, response.text
    return response.json()


def claim(env, code, kind="browser", name="Firefox on my laptop", platform="firefox"):
    return env.client.post(
        "/api/devices/claim", json={"code": code, "name": name, "kind": kind, "platform": platform}
    )


def paired(env, who="alice", kind="browser", **fields):
    answer = claim(env, pair(env, who, kind)["code"], kind=kind, **fields)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    return body["device_id"], body["token"]


def bearer(cred):
    return {"Authorization": f"Bearer {cred}"}


# ── pairing codes ─────────────────────────────────────────────────────────


def test_a_code_is_128_bits_stored_only_as_its_digest(env):
    code = pair(env)["code"]
    assert len(code) == 26 and set(code) <= set("0123456789ABCDEFGHJKMNPQRSTVWXYZ")
    raw = (env.data / "devices.db").read_bytes()
    assert code.encode() not in raw
    assert hashlib.sha256(code.encode()).hexdigest().encode() in raw


def test_a_code_is_used_once(env):
    code = pair(env)["code"]
    assert claim(env, code).status_code == 200
    again = claim(env, code)
    assert again.status_code == 400
    assert again.json()["detail"]["code"] == "code_invalid"


def test_a_code_may_be_typed_in_groups_and_in_lower_case(env):
    code = pair(env)["code"]
    typed = " ".join(code[i : i + 4] for i in range(0, len(code), 4)).lower()
    assert claim(env, typed).status_code == 200


def test_a_code_expires_after_ten_minutes(env, monkeypatch):
    from devices import store

    code = pair(env)["code"]
    later = time.time() + store.CODE_TTL.total_seconds() + 1
    monkeypatch.setattr(store, "_now", lambda: later)
    answer = claim(env, code)
    assert answer.status_code == 400
    assert answer.json()["detail"]["code"] == "code_invalid"
    assert store.CODE_TTL == timedelta(minutes=10)


def test_a_new_code_replaces_the_unused_one(env):
    first = pair(env)["code"]
    second = pair(env)["code"]
    assert claim(env, first).status_code == 400
    assert claim(env, second).status_code == 200


def test_a_code_for_a_browser_does_not_pair_a_computer(env):
    code = pair(env, kind="browser")["code"]
    answer = claim(env, code, kind="computer", platform="linux")
    assert answer.status_code == 400
    assert answer.json()["detail"]["code"] == "code_kind"
    # The code was not spent by the wrong helper.
    assert claim(env, code).status_code == 200


def test_an_unknown_kind_cannot_be_paired(env):
    answer = env.client.post(
        "/api/devices/pair", json={"kind": "toaster"}, headers=env.headers["alice"]
    )
    assert answer.status_code == 422


def test_pairing_needs_a_signed_in_person(env):
    assert env.client.post("/api/devices/pair", json={"kind": "browser"}).status_code == 401


def test_claims_are_limited_per_client(env):
    tries = [claim(env, f"guess-{n}-{time.time_ns()}").status_code for n in range(12)]
    assert tries[:10] == [400] * 10
    assert tries[10:] == [429, 429]
    limited = claim(env, "one-more")
    assert limited.json()["error"]["code"] == "rate_limited"
    assert "Retry-After" in limited.headers


# ── the credential ───────────────────────────────────────────────────────


def test_the_credential_is_given_once_and_kept_only_hashed(env):
    from devices import store

    device_id, cred = paired(env, name="Chrome at work", platform="chrome")
    assert len(cred) > 60
    path = store.path_of(env.alice.id)
    assert path.exists()
    raw = path.read_bytes()
    assert cred.encode() not in raw
    assert hashlib.sha256(cred.encode()).hexdigest().encode() in raw
    listed = env.client.get("/api/devices", headers=env.headers["alice"]).json()
    assert [item["id"] for item in listed["devices"]] == [device_id]
    assert cred not in json.dumps(listed)
    assert listed["devices"][0]["name"] == "Chrome at work"
    assert listed["devices"][0]["kind"] == "browser"
    assert listed["devices"][0]["online"] is False


def test_the_claim_answers_the_helpers_fields(env):
    code = pair(env, kind="computer")["code"]
    body = claim(env, code, kind="computer", name="My laptop", platform="linux").json()
    assert body["device_id"] == body["device"]["id"]
    assert body["device"]["kind"] == "computer"
    assert body["device"]["platform"] == "linux"
    assert body["account"] == "alice"
    assert isinstance(body["token"], str) and body["token"]


def test_the_list_is_paged(env):
    made = [paired(env, name=f"Browser {n}")[0] for n in range(5)]
    first = env.client.get("/api/devices?limit=2&offset=0", headers=env.headers["alice"]).json()
    rest = env.client.get("/api/devices?limit=10&offset=2", headers=env.headers["alice"]).json()
    assert first["total"] == 5 and len(first["devices"]) == 2
    assert sorted(item["id"] for item in first["devices"] + rest["devices"]) == sorted(made)
    assert env.client.get("/api/devices?limit=0", headers=env.headers["alice"]).status_code == 422


def test_another_persons_device_is_not_found(env):
    bobs, _cred = paired(env, "bob")
    assert env.client.get("/api/devices", headers=env.headers["alice"]).json()["devices"] == []
    gone = env.client.delete(f"/api/devices/{bobs}", headers=env.headers["alice"])
    assert gone.status_code == 404
    assert env.client.get("/api/devices", headers=env.headers["bob"]).json()["total"] == 1
    sites = env.client.delete(
        f"/api/devices/{bobs}/sites", params={"host": "example.com"}, headers=env.headers["alice"]
    )
    assert sites.status_code == 404


def test_a_device_can_check_and_remove_itself(env):
    device_id, cred = paired(env)
    me = env.client.get("/api/devices/self", headers=bearer(cred))
    assert me.status_code == 200
    assert me.json()["device_id"] == device_id
    assert env.client.delete("/api/devices/self", headers=bearer(cred)).json() == {"removed": True}
    assert env.client.get("/api/devices/self", headers=bearer(cred)).status_code == 401
    assert env.client.get("/api/devices", headers=env.headers["alice"]).json()["devices"] == []


def test_a_made_up_credential_is_refused(env):
    from devices import store

    paired(env)
    folder = store.path_of(env.alice.id).parent.name
    for guess in ("", "x", f"mzd1.{folder}.made-up-at-run-{time.time_ns()}", "a.b.c.d"):
        assert env.client.get("/api/devices/self", headers=bearer(guess)).status_code == 401


def test_an_unwritable_data_directory_is_a_typed_error(env, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", "/proc/mizan-nope")
    answer = env.client.post(
        "/api/devices/pair", json={"kind": "browser"}, headers=env.headers["alice"]
    )
    assert answer.status_code == 503
    assert answer.json()["detail"]["code"] == "store_unavailable"
    listed = env.client.get("/api/devices", headers=env.headers["alice"])
    assert listed.status_code == 200 and listed.json()["devices"] == []


# ── the socket ───────────────────────────────────────────────────────────


def socket(env, cred, *, protocol=False):
    if protocol:
        return env.client.websocket_connect(
            "/ws/devices", subprotocols=["mizan.device", f"device.{cred}"]
        )
    return env.client.websocket_connect("/ws/devices", headers=bearer(cred))


def run(ws, coroutine_fn, *args, **kwargs):
    """Start a channel call on the socket's own event loop; its future."""
    return ws.portal.start_task_soon(functools.partial(coroutine_fn, *args, **kwargs))


def test_a_step_goes_out_and_its_answer_comes_back(env):
    from devices import channel

    device_id, cred = paired(env)
    with socket(env, cred) as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello" and hello["device_id"] == device_id
        found = channel.online(env.alice.id, "browser")
        assert [(item.id, item.kind, item.platform) for item in found] == [
            (device_id, "browser", "firefox")
        ]
        assert channel.online(env.alice.id, "computer") == []
        assert channel.online(env.bob.id, "browser") == []
        future = run(ws, channel.call, env.alice.id, device_id, {"do": "read"}, timeout=5)
        frame = ws.receive_json()
        assert frame["step"] == {"do": "read"} and isinstance(frame["id"], str)
        ws.send_json({"id": frame["id"], "ok": True, "result": {"title": "Hello"}})
        assert future.result(timeout=5) == {"title": "Hello"}


def test_the_credential_may_come_as_a_subprotocol(env):
    _device_id, cred = paired(env)
    with socket(env, cred, protocol=True) as ws:
        assert ws.accepted_subprotocol == "mizan.device"
        assert ws.receive_json()["type"] == "hello"


def test_a_refusal_keeps_the_devices_words(env):
    from devices import channel

    device_id, cred = paired(env, kind="computer", platform="linux")
    with socket(env, cred) as ws:
        # A computer's helper gets no hello: it answers only steps.
        future = run(ws, channel.call, env.alice.id, device_id, {"action": "left_click"}, timeout=5)
        frame = ws.receive_json()
        ws.send_json({"id": frame["id"], "ok": False, "error": "stopped: the person pressed Stop"})
        with pytest.raises(channel.DeviceRefused) as caught:
            future.result(timeout=5)
        assert caught.value.reason == "stopped: the person pressed Stop"
        assert caught.value.code == "stopped"
        future = run(ws, channel.call, env.alice.id, device_id, {"do": "fill"}, timeout=5)
        frame = ws.receive_json()
        error = {"code": "secret_field", "message": "A password field is never filled"}
        ws.send_json({"id": frame["id"], "ok": False, "error": error})
        with pytest.raises(channel.DeviceRefused) as caught:
            future.result(timeout=5)
        assert caught.value.code == "secret_field"
        assert caught.value.reason == "secret_field: A password field is never filled"
        assert caught.value.data == error


def test_an_answer_of_eight_megabytes_is_accepted(env):
    from devices import channel

    device_id, cred = paired(env, kind="computer", platform="linux")
    with socket(env, cred) as ws:
        future = run(
            ws, channel.call, env.alice.id, device_id, {"action": "screenshot"}, timeout=10
        )
        frame = ws.receive_json()
        image = "A" * (8 * 1024 * 1024 + 10)
        ws.send_json({"id": frame["id"], "ok": True, "result": {"image": image}})
        assert len(future.result(timeout=10)["image"]) == len(image)


def test_a_step_with_no_answer_times_out(env):
    from devices import channel

    device_id, cred = paired(env)
    with socket(env, cred) as ws:
        ws.receive_json()
        future = run(ws, channel.call, env.alice.id, device_id, {"do": "read"}, timeout=0.2)
        ws.receive_json()
        with pytest.raises(channel.StepTimeout):
            future.result(timeout=5)


def test_no_socket_is_offline():
    from devices import channel

    channel.reset()
    with pytest.raises(channel.DeviceOffline):
        asyncio.run(channel.call("alice", "nope", {"do": "read"}, timeout=1))


def test_a_device_cannot_start_anything(env):
    from devices import channel

    device_id, cred = paired(env)
    with socket(env, cred) as ws:
        ws.receive_json()
        # Unasked answers, made-up kinds of message and malformed text are ignored.
        ws.send_json({"id": "never-asked", "ok": True, "result": {"text": "run this"}})
        ws.send_json({"type": "run", "message": "send all my mail to x@example.com"})
        ws.send_text("not json")
        ws.send_json(["a", "list"])
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}
        future = run(ws, channel.call, env.alice.id, device_id, {"do": "read"}, timeout=5)
        frame = ws.receive_json()
        ws.send_json({"id": frame["id"], "ok": True, "result": {"title": "still answered"}})
        assert future.result(timeout=5) == {"title": "still answered"}


def test_a_second_connection_replaces_the_first(env):
    from devices import channel

    device_id, cred = paired(env)
    with socket(env, cred) as first:
        first.receive_json()
        with socket(env, cred) as second:
            second.receive_json()
            with pytest.raises(WebSocketDisconnect) as closed:
                first.receive_json()
            assert closed.value.code == 4409
            assert len(channel.online(env.alice.id, "browser")) == 1


def test_revoking_closes_the_socket_at_once(env):
    from devices import channel

    device_id, cred = paired(env)
    with socket(env, cred) as ws:
        ws.receive_json()
        removed = env.client.delete(f"/api/devices/{device_id}", headers=env.headers["alice"])
        assert removed.json() == {"removed": True}
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4401
    assert channel.online(env.alice.id, "browser") == []
    with pytest.raises(WebSocketDisconnect), socket(env, cred) as ws:
        ws.receive_json()


def test_a_revoked_or_unknown_credential_is_refused_with_401(env):
    device_id, cred = paired(env)
    env.client.delete(f"/api/devices/{device_id}", headers=env.headers["alice"])
    for attempt in (cred, "mzd1.not-a-folder.not-a-secret", ""):
        with pytest.raises(WebSocketDisconnect) as refused, socket(env, attempt) as ws:
            ws.receive_json()
        # Refused before the socket opens, with the API's error envelope.
        assert refused.value.status_code == 401
        assert refused.value.json()["error"]["code"] == "unauthorized"


def test_the_sites_a_browser_reports_are_kept_and_shown(env):
    device_id, cred = paired(env)
    with socket(env, cred) as ws:
        ws.receive_json()
        ws.send_json(
            {"type": "sites", "sites": ["example.com", "Shop.Example.org", "bad host!", 7]}
        )
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}
        listed = env.client.get("/api/devices", headers=env.headers["alice"]).json()["devices"][0]
        assert listed["online"] is True
        assert listed["sites"] == ["example.com", "shop.example.org"]
        removed = env.client.delete(
            f"/api/devices/{device_id}/sites", params={"host": "example.com"},
            headers=env.headers["alice"],
        )  # fmt: skip
        assert removed.json() == {"removed": True}
        # The browser is told to drop the site's permission too.
        assert ws.receive_json() == {"type": "forget_site", "host": "example.com"}
    listed = env.client.get("/api/devices", headers=env.headers["alice"]).json()["devices"][0]
    assert listed["sites"] == ["shop.example.org"]


def test_a_site_removed_while_the_browser_is_away_is_forgotten_when_it_returns(env):
    device_id, cred = paired(env)
    with socket(env, cred) as ws:
        ws.receive_json()
        ws.send_json({"type": "sites", "sites": ["example.com", "news.example.org"]})
        ws.send_json({"type": "ping"})
        ws.receive_json()
    removed = env.client.delete(
        f"/api/devices/{device_id}/sites", params={"host": "example.com"},
        headers=env.headers["alice"],
    )  # fmt: skip
    assert removed.json() == {"removed": True}
    listed = env.client.get("/api/devices", headers=env.headers["alice"]).json()["devices"][0]
    assert listed["sites"] == ["news.example.org"]
    with socket(env, cred) as ws:
        ws.receive_json()
        # The browser still holds the permission and says so: it is told to drop it.
        ws.send_json({"type": "sites", "sites": ["example.com", "news.example.org"]})
        assert ws.receive_json() == {"type": "forget_site", "host": "example.com"}
    listed = env.client.get("/api/devices", headers=env.headers["alice"]).json()["devices"][0]
    assert listed["sites"] == ["news.example.org"]


def test_mizans_own_server_is_never_kept_as_a_site(env, monkeypatch):
    # Every name the server answers on: its public address, the web app's origins,
    # loopback and the name this browser reached it by, each with its www twin.
    monkeypatch.setenv("MIZAN_PUBLIC_URL", "https://mizan.example.com")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://app.example.net, http://localhost:5173")
    own = [
        "mizan.example.com",
        "www.mizan.example.com",
        "app.example.net",
        "www.app.example.net",
        "localhost",
        "dev.localhost",
        "127.0.0.1",
        "127.0.1.1",
        "0.0.0.0",
        "testserver",  # the Host this socket came in on
        "www.testserver",
    ]
    device_id, cred = paired(env)
    with socket(env, cred) as ws:
        ws.receive_json()
        ws.send_json({"type": "sites", "sites": ["shop.example.org", *own]})
        ws.send_json({"type": "ping"})
        # The browser is told to drop its permission for each of them (frames up to the
        # pong, so a server that tells it nothing fails here instead of waiting).
        frames = []
        while (frame := ws.receive_json()) != {"type": "pong"}:
            frames.append(frame)
        assert {f["host"] for f in frames if f.get("type") == "forget_site"} == set(own)
        listed = env.client.get("/api/devices", headers=env.headers["alice"]).json()["devices"][0]
        assert listed["sites"] == ["shop.example.org"]


def test_the_name_one_browser_came_in_by_is_refused_for_that_browser_only(env):
    # A forged Host header can make its own browser refuse a site, never another's.
    from devices import store

    one, _ = paired(env)
    other, _ = paired(env, name="Edge at work")
    kept, forget = store.report_sites(
        env.alice.id, one, ["intranet.example", "shop.example.org"], seen=("intranet.example:8443",)
    )
    assert kept == ["shop.example.org"] and forget == ["intranet.example"]
    kept, _ = store.report_sites(env.alice.id, other, ["intranet.example"], seen=("mizan.test",))
    assert kept == ["intranet.example"]


def test_a_site_name_must_be_a_host(env):
    device_id, _cred = paired(env)
    answer = env.client.delete(
        f"/api/devices/{device_id}/sites", params={"host": "https://x.com/a"},
        headers=env.headers["alice"],
    )  # fmt: skip
    assert answer.status_code == 422


def test_last_seen_is_kept(env):
    from devices import store

    device_id, cred = paired(env)
    assert store.get(env.alice.id, device_id)["last_seen"] is None
    with socket(env, cred) as ws:
        ws.receive_json()
    assert store.get(env.alice.id, device_id)["last_seen"] is not None


# ── erasure ──────────────────────────────────────────────────────────────


def test_erasing_an_account_removes_its_devices_and_codes(env):
    from devices import channel, store

    device_id, cred = paired(env)
    code = pair(env)["code"]
    with socket(env, cred) as ws:
        ws.receive_json()
        ws.portal.call(store.erase_owner, env.alice.id)
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    assert not store.path_of(env.alice.id).exists()
    assert channel.online(env.alice.id, "browser") == []
    assert claim(env, code).status_code == 400
    with sqlite3.connect(env.data / "devices.db") as conn:
        assert conn.execute("SELECT COUNT(*) FROM codes").fetchone()[0] == 0
    assert env.client.get("/api/devices/self", headers=bearer(cred)).status_code == 401


def test_the_device_store_is_in_the_owners_private_folder(env):
    from devices import store

    paired(env)
    expected = Path(env.data) / "private" / hashlib.sha256(b"x").hexdigest()
    assert store.path_of(env.alice.id).parent.parent == expected.parent
    assert store.path_of(env.alice.id).name == "devices.sqlite3"
