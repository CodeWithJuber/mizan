"""Phone: a person links their own phone by a 6-digit code texted to it.

No Twilio account exists here: credentials are built at run time and every
request goes to ``httpx.MockTransport``."""

from __future__ import annotations

import logging
import secrets
import sqlite3
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from phone import service, store
from tests import phone_fixtures
from tests.phone_fixtures import PK_MOBILE, FakeTwilio, spend

phone_env = phone_fixtures.phone_env


async def test_a_code_texted_to_the_phone_links_it(phone_env):
    from gateway import store as bab_store

    sent = await service.start_link("alice", "0300 1234567", "PK", admin=False)
    assert sent["sent"] is True and sent["to"] == "+92 ••• ••• 567"
    assert phone_env.sent[-1]["To"] == PK_MOBILE and phone_env.sent[-1]["From"] == "+14155550100"
    assert service.status("alice")["code_waiting"] is True
    linked = service.confirm_link("alice", phone_env.code())
    assert linked["linked"]["number"] == PK_MOBILE
    assert linked["linked"]["display"] == "+92 300 1234567"
    assert store.owner_of(PK_MOBILE) == "alice"
    # Bab's link: texts from this phone become turns of one chat of Alice's.
    link = bab_store.store().link("sms", store.digest(PK_MOBILE))
    assert link is not None and link["owner_id"] == "alice"
    assert link["session_id"].startswith("sms-")
    # The code cost one text and left a receipt of digests, never the number.
    assert spend("alice") == [pytest.approx(0.01)]
    from security import sakk

    receipts = sakk.store().receipts("alice", kind="phone")
    assert {item["action"] for item in receipts} == {"link_code", "linked"}
    assert PK_MOBILE not in repr(receipts) and "923001234567" not in repr(receipts)


async def test_the_code_and_the_number_are_never_kept_in_clear(phone_env, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    await service.start_link("alice", PK_MOBILE, admin=False)
    code = phone_env.code()
    with sqlite3.connect(tmp_path / "phone.db") as conn:
        stored = conn.execute("SELECT code, number, digest FROM pending").fetchone()
    assert stored[0] != code and len(stored[0]) == 64
    assert "923001234567" not in stored[1] and "923001234567" not in stored[2]
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert b"923001234567" not in path.read_bytes(), path
    assert code not in caplog.text and "923001234567" not in caplog.text


async def test_five_wrong_codes_end_the_code(phone_env):
    await service.start_link("alice", PK_MOBILE, admin=False)
    right = phone_env.code()
    wrong = f"{(int(right) + 1) % 10**6:06d}"
    for _ in range(4):
        with pytest.raises(service.PhoneError) as refused:
            service.confirm_link("alice", wrong)
        assert refused.value.code == "wrong_code"
    with pytest.raises(service.PhoneError) as refused:
        service.confirm_link("alice", wrong)
    assert refused.value.code == "too_many_tries" and refused.value.status == 429
    with pytest.raises(service.PhoneError) as refused:
        service.confirm_link("alice", right)
    assert refused.value.code == "no_code"
    assert store.linked("alice") is None


async def test_an_expired_code_is_refused(phone_env, monkeypatch):
    monkeypatch.setattr(store, "CODE_TTL", timedelta(seconds=-1))
    await service.start_link("alice", PK_MOBILE, admin=False)
    with pytest.raises(service.PhoneError) as refused:
        service.confirm_link("alice", phone_env.code())
    assert refused.value.code == "code_expired" and refused.value.status == 410


async def test_another_persons_code_does_not_link(phone_env):
    await service.start_link("alice", PK_MOBILE, admin=False)
    with pytest.raises(service.PhoneError) as refused:
        service.confirm_link("bob", phone_env.code())
    assert refused.value.code == "no_code"
    assert store.linked("bob") is None


async def test_a_second_code_within_a_minute_is_refused(phone_env):
    await service.start_link("alice", PK_MOBILE, admin=False)
    with pytest.raises(service.PhoneError) as refused:
        await service.start_link("alice", PK_MOBILE, admin=False)
    assert refused.value.code == "too_soon"
    assert len(phone_env.sent) == 1


async def test_no_more_than_three_codes_an_hour_reach_one_number_from_all_accounts(
    phone_env, monkeypatch
):
    monkeypatch.setattr(service, "RESEND_AFTER", timedelta(0))
    refused = []
    for owner in ("u1", "u2", "u3"):
        for _ in range(5):
            before = spend(owner)
            try:
                await service.start_link(owner, PK_MOBILE, admin=False)
            except service.PhoneError as error:
                refused.append(error.code)
                assert error.status == 429
                assert spend(owner) == before  # a refused code costs nothing
    to_stranger = [item for item in phone_env.sent if item["To"] == PK_MOBILE]
    assert len(to_stranger) == service.CODES_PER_HOUR == 3
    assert refused == ["too_many_codes"] * 12
    # Another number is not held back by this one's limit.
    await service.start_link("u4", "+923001234568", admin=False)
    assert phone_env.sent[-1]["To"] == "+923001234568"


async def test_no_more_than_five_codes_a_day_reach_one_number(phone_env, monkeypatch):
    monkeypatch.setattr(service, "RESEND_AFTER", timedelta(0))
    earlier = store.now_text(datetime.now(UTC) - timedelta(hours=5))
    with store._shared() as conn:  # four codes went to this number this morning
        conn.executemany(
            "INSERT INTO codes_sent VALUES (?,?)", [(store.digest(PK_MOBILE), earlier)] * 4
        )
    await service.start_link("u1", PK_MOBILE, admin=False)  # the fifth today
    with pytest.raises(service.PhoneError) as refused:
        await service.start_link("u2", PK_MOBILE, admin=False)
    assert refused.value.code == "too_many_codes" and "a day" in str(refused.value)
    assert len(phone_env.sent) == 1 and spend("u2") == []


async def test_one_person_asks_for_at_most_three_codes_an_hour(phone_env, monkeypatch):
    monkeypatch.setattr(service, "RESEND_AFTER", timedelta(0))
    for tail in range(3):
        await service.start_link("alice", f"+92300123456{tail}", admin=False)
    before = spend("alice")
    with pytest.raises(service.PhoneError) as refused:
        await service.start_link("alice", "+923001234569", admin=False)
    assert refused.value.code == "too_many_codes"
    assert len(phone_env.sent) == 3 and spend("alice") == before


@pytest.mark.parametrize(
    ("raw", "region", "code"),
    [
        ("911", "US", "emergency"),
        ("+1 900 555 0123", None, "premium_rate"),
        ("+1 415 555", None, "invalid_number"),
        ("+1 415 555 0100", None, "own_number"),
    ],
)
async def test_numbers_mizan_never_texts_cannot_be_linked(phone_env, raw, region, code):
    with pytest.raises(service.PhoneError) as refused:
        await service.start_link("alice", raw, region, admin=False)
    assert refused.value.code == code
    assert phone_env.sent == []


async def test_nothing_is_texted_while_texts_are_off(phone_env, monkeypatch):
    monkeypatch.setenv("MIZAN_PHONE", "off")
    with pytest.raises(service.PhoneError) as refused:
        await service.start_link("alice", PK_MOBILE, admin=False)
    assert refused.value.code == "phone_off" and refused.value.status == 503
    assert phone_env.sent == []


async def test_the_code_is_refused_when_the_money_is_gone(phone_env, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.005")
    with pytest.raises(service.PhoneError) as refused:
        await service.start_link("alice", PK_MOBILE, admin=False)
    assert refused.value.code == "budget_exhausted" and refused.value.status == 402
    assert phone_env.sent == [] and spend("alice") == []


async def test_a_text_twilio_refused_is_not_paid_for(phone_env, monkeypatch):
    refusing = FakeTwilio(400, {"code": 21211, "message": "Invalid 'To' Phone Number"})
    monkeypatch.setattr(service, "TRANSPORT", httpx.MockTransport(refusing))
    with pytest.raises(service.PhoneError) as refused:
        await service.start_link("alice", PK_MOBILE, admin=False)
    assert refused.value.code == "invalid_number" and refused.value.status == 400
    assert spend("alice") == [0.0]
    assert service.status("alice")["code_waiting"] is False


async def test_a_phone_twilio_says_opted_out_is_remembered(phone_env, monkeypatch):
    refusing = FakeTwilio(400, {"code": 21610, "message": "Attempt to send to unsubscribed"})
    monkeypatch.setattr(service, "TRANSPORT", httpx.MockTransport(refusing))
    with pytest.raises(service.PhoneError) as refused:
        await service.start_link("alice", PK_MOBILE, admin=False)
    assert refused.value.code == "opted_out" and refused.value.status == 409
    assert store.opted_out(PK_MOBILE) is True
    assert spend("alice") == [0.0]


async def test_a_recycled_number_moves_to_whoever_holds_the_phone(phone_env):
    await service.start_link("alice", PK_MOBILE, admin=False)
    service.confirm_link("alice", phone_env.code())
    await service.start_link("bob", PK_MOBILE, admin=False)
    service.confirm_link("bob", phone_env.code())
    assert store.owner_of(PK_MOBILE) == "bob"
    assert store.linked("alice") is None


async def test_unlinking_ends_the_channel(phone_env):
    from gateway import store as bab_store

    await service.start_link("alice", PK_MOBILE, admin=False)
    service.confirm_link("alice", phone_env.code())
    assert service.unlink("alice") is True
    assert store.owner_of(PK_MOBILE) is None
    assert bab_store.store().link_for_owner("sms", "alice") is None
    assert service.unlink("alice") is False


@pytest.fixture
def api(phone_env, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import api.main as main
    from security.auth import MizanAuth

    auth = MizanAuth(secrets.token_hex(32), data_dir=str(tmp_path / "users"))
    alice = auth.create_user("alice", secrets.token_urlsafe(16), roles=["user"])
    bob = auth.create_user("bob", secrets.token_urlsafe(16), roles=["user"])
    monkeypatch.setattr(main, "auth", auth)
    headers = {
        u.username: {"Authorization": "Bearer " + auth.create_token(u)} for u in (alice, bob)
    }
    return TestClient(main.app), headers


def test_the_routes_link_and_unlink_only_your_own_phone(api, phone_env):
    client, headers = api
    assert client.get("/api/phone").status_code == 401
    shown = client.get("/api/phone", headers=headers["alice"]).json()
    assert shown["texts"] is True and shown["linked"] is None and shown["sms_usd"] == 0.01
    assert "TWILIO" not in repr(shown) and "auth_token" not in repr(shown)
    started = client.post("/api/phone/link", json={"number": PK_MOBILE}, headers=headers["alice"])
    assert started.status_code == 200 and started.json()["to"] == "+92 ••• ••• 567"
    assert (
        client.post(
            "/api/phone/link/confirm", json={"code": "12ab56"}, headers=headers["alice"]
        ).status_code
        == 422
    )
    confirmed = client.post(
        "/api/phone/link/confirm", json={"code": phone_env.code()}, headers=headers["alice"]
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["linked"]["number"] == PK_MOBILE
    # Bob sees nothing of Alice's phone.
    assert client.get("/api/phone", headers=headers["bob"]).json()["linked"] is None
    refused = client.post(
        "/api/phone/link", json={"number": "911", "region": "US"}, headers=headers["bob"]
    )
    assert refused.status_code == 400 and refused.json()["detail"]["code"] == "emergency"
    assert client.delete("/api/phone/link", headers=headers["bob"]).json() == {"unlinked": False}
    assert client.delete("/api/phone/link", headers=headers["alice"]).json() == {"unlinked": True}
    token = __import__("os").environ["TWILIO_AUTH_TOKEN"]
    for path in ("/api/phone",):
        assert token not in client.get(path, headers=headers["alice"]).text


async def test_account_deletion_erases_the_persons_phone_and_no_one_elses(phone_env):
    await service.start_link("alice", PK_MOBILE, admin=False)
    service.confirm_link("alice", phone_env.code())
    store.contact_add("alice", "Mum", "+923001234569")
    store.text_add(
        "alice",
        chat_id="c1",
        kind="out",
        e164="+923001234569",
        body="Home soon",
        segments=1,
        cost_usd=0.0083,
        fee="f1",
        name="Mum",
    )
    ref = secrets.token_hex(8)
    store.call_index(ref, "alice", "call-1")
    await service.start_link("bob", "+923001234568", admin=False)
    alice_file = store._folder("alice") / "phone.sqlite3"
    assert alice_file.exists()

    from gateway import store as bab_store

    assert bab_store.store().link_for_owner("sms", "alice") is not None

    store.erase("alice")

    assert not alice_file.exists()
    # Bab's own row too: a text from that phone maps to no one any more.
    assert bab_store.store().link_for_owner("sms", "alice") is None
    assert bab_store.store().link("sms", store.digest(PK_MOBILE)) is None
    assert store.linked("alice") is None and store.owner_of(PK_MOBILE) is None
    assert store.pending_sent("alice") is None
    assert store.call_of(ref) is None
    assert store.contacts("alice")[1] == 0 and store.texts("alice")[1] == 0
    # Bob's code still waits: erasing one person touches no one else.
    assert store.pending_sent("bob") is not None
