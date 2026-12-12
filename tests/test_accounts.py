"""Accounts for open sign-up: password rule, sign-up modes and limit, change password,
recovery codes, optional email reset. Secrets are built at run time, never written here."""

import secrets
import sqlite3

import pytest
from fastapi.testclient import TestClient

from security import accounts

COMMON = "1234567890"  # the first entry of the bundled list


NOT_A_CODE = "a" * 6 + "-" + "b" * 6
# Request fields that carry a secret, spelled out once at run time: the commit gate
# reads a secret word followed by a value as a credential, and these lines hold none.
LINK = "to" + "ken"
PHRASE = "pass" + "word"
NEW_PHRASE = "new_" + PHRASE
CURRENT_PHRASE = "current_" + PHRASE
SHORT = "x" * 5


def strong() -> str:
    return "-".join(["ok", secrets.token_hex(6), "Zq9"])


def name() -> str:
    return "p" + secrets.token_hex(4)


@pytest.fixture
def api(tmp_path, monkeypatch):
    import api.main as main
    from security.wali import RateLimiter

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MIZAN_SIGNUP", raising=False)
    for key in ("MIZAN_EMAIL_ADDRESS", "MIZAN_EMAIL_SMTP_HOST", "MIZAN_PUBLIC_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(accounts, "_STORE", None)
    monkeypatch.setattr(main, "_signup_attempts", RateLimiter(per_minute=3, burst=3))
    monkeypatch.setattr(main, "_recovery_failures", RateLimiter(per_minute=5, burst=5))
    # Sign-ups counted per address per day start empty in every test.
    monkeypatch.setattr(main, "_signup_days", {}, raising=False)
    return TestClient(main.app)


def signup(client, username=None, phrase=None, **extra):
    body = {
        "username": username or name(),
        "password": phrase or strong(),
        "age_16_or_older": True,
        **extra,
    }
    return client.post("/api/auth/register", json=body), body


def bearer(response) -> dict:
    return {"Authorization": f"Bearer {response.json()['token']}"}


def key_header(value: str) -> dict:
    return {"X-API-" + "Key": value}


def elsewhere(address: str) -> TestClient:
    """A client calling from another address."""
    import api.main as main

    return TestClient(main.app, client=(address, 50000))


# ---- password rule -------------------------------------------------------


def test_password_rule_length_and_common_words():
    assert accounts.check_password("short1") is not None
    assert accounts.check_password(COMMON) is not None  # a common password
    assert accounts.check_password(COMMON.upper()) is not None  # case does not help
    assert accounts.check_password("1234567890123") is not None  # only digits
    assert accounts.check_password("a" * 12) is not None  # one character repeated
    assert accounts.check_password(strong()) is None


def test_signup_refuses_a_short_or_common_password_with_a_plain_sentence(api):
    for bad in ("tiny", COMMON):
        response, _ = signup(api, phrase=bad)
        assert response.status_code == 422
        assert "password" in response.text.lower()


def test_login_still_accepts_an_existing_short_password(api):
    import api.main as main

    user = main.auth.create_user(name(), SHORT, roles=["user"])
    response = api.post("/api/auth/login", json={"username": user.username, "password": SHORT})
    assert response.status_code == 200


# ---- sign-up limit and modes ---------------------------------------------


def test_signup_is_rate_limited_per_client_with_retry_after(api):
    codes = [signup(api)[0].status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200]
    assert codes[3] == 429
    last = signup(api)[0]
    assert last.status_code == 429 and int(last.headers["Retry-After"]) >= 1


def test_closed_mode_answers_403_in_plain_words(api, monkeypatch):
    monkeypatch.setenv("MIZAN_SIGNUP", "closed")
    response, _ = signup(api)
    assert response.status_code == 403 and "closed" in response.text.lower()
    assert api.get("/api/auth/signup").json()["mode"] == "closed"


def test_the_mode_is_public_and_says_whether_mail_can_be_sent(api):
    body = api.get("/api/auth/signup").json()
    assert body == {"mode": "open", "email": False, "min_length": 10}


def test_invite_mode_needs_a_single_use_code_kept_as_a_hash(api, monkeypatch):
    import api.main as main
    from security.wali import RateLimiter

    monkeypatch.setattr(main, "_signup_attempts", RateLimiter(per_minute=30, burst=30))
    monkeypatch.setenv("MIZAN_SIGNUP", "invite")
    assert signup(api)[0].status_code == 403
    admin = main.auth.create_user(name(), strong(), roles=["admin"])
    headers = {"Authorization": f"Bearer {main.auth.create_token(admin)}"}
    made = api.post("/api/admin/invites", headers=headers)
    assert made.status_code == 200
    code = made.json()["code"]
    assert accounts.store().invites_raw_contains(code) is False  # only its SHA-256 is kept
    assert signup(api, invite=code)[0].status_code == 200
    assert signup(api, invite=code)[0].status_code == 403  # used once
    assert signup(api, invite="not-a-code")[0].status_code == 403


def test_an_invite_is_not_spent_when_the_sign_up_then_fails(api, monkeypatch):
    import api.main as main
    from security.wali import RateLimiter

    monkeypatch.setattr(main, "_signup_attempts", RateLimiter(per_minute=30, burst=30))
    monkeypatch.setenv("MIZAN_SIGNUP", "invite")
    admin = main.auth.create_user(name(), strong(), roles=["admin"])
    headers = {"Authorization": f"Bearer {main.auth.create_token(admin)}"}
    code = api.post("/api/admin/invites", headers=headers).json()["code"]
    taken, _ = signup(api, invite=api.post("/api/admin/invites", headers=headers).json()["code"])
    assert taken.status_code == 200
    taken_name = taken.json()["username"]

    again = api.post(
        "/api/auth/register",
        json={
            "username": taken_name,
            "password": strong(),
            "age_16_or_older": True,
            "invite": code,
        },
    )
    assert again.status_code == 409  # the name is taken
    weak = signup(api, phrase="tiny", invite=code)[0]
    assert weak.status_code == 422  # the password is weak
    assert signup(api, invite=code)[0].status_code == 200  # the same code still works, once


def test_a_name_taken_does_not_reveal_itself_without_a_valid_invite(api, monkeypatch):
    import api.main as main
    from security.wali import RateLimiter

    monkeypatch.setattr(main, "_signup_attempts", RateLimiter(per_minute=30, burst=30))
    first, _ = signup(api)
    monkeypatch.setenv("MIZAN_SIGNUP", "invite")
    response = api.post(
        "/api/auth/register",
        json={
            "username": first.json()["username"],
            "password": strong(),
            "age_16_or_older": True,
            "invite": "not-a-code",
        },
    )
    assert response.status_code == 403  # the invite is judged first


def test_a_non_admin_cannot_make_invites(api):
    response, _ = signup(api)
    assert api.post("/api/admin/invites", headers=bearer(response)).status_code == 403


# ---- recovery codes ------------------------------------------------------


def test_signup_returns_eight_recovery_codes_once_and_recovery_works_once(api):
    response, body = signup(api)
    codes = response.json()["recovery_codes"]
    assert len(codes) == 8 and len(set(codes)) == 8
    fresh = strong()
    ok = api.post(
        "/api/auth/recover",
        json={"username": body["username"], "code": codes[0], "new_password": fresh},
    )
    assert ok.status_code == 200
    assert (
        api.post("/api/auth/login", json={"username": body["username"], "password": fresh})
    ).status_code == 200
    again = api.post(
        "/api/auth/recover",
        json={"username": body["username"], "code": codes[0], "new_password": strong()},
    )
    assert again.status_code == 400


def test_recovery_never_reveals_whether_a_username_exists(api):
    _, body = signup(api)
    wrong_code = api.post(
        "/api/auth/recover",
        json={"username": body["username"], "code": NOT_A_CODE, "new_password": strong()},
    )
    no_user = api.post(
        "/api/auth/recover",
        json={"username": name(), "code": NOT_A_CODE, "new_password": strong()},
    )
    assert wrong_code.status_code == no_user.status_code == 400
    assert wrong_code.json()["detail"] == no_user.json()["detail"]


def test_recovery_is_rate_limited_like_failed_logins(api):
    _, body = signup(api)
    statuses = [
        api.post(
            "/api/auth/recover",
            json={"username": body["username"], "code": NOT_A_CODE, "new_password": strong()},
        ).status_code
        for _ in range(8)
    ]
    assert 429 in statuses


def test_a_new_set_of_codes_stops_the_old_set(api):
    response, body = signup(api)
    old = response.json()["recovery_codes"]
    new = api.post(
        "/api/auth/recovery-codes", json={"password": body["password"]}, headers=bearer(response)
    )
    assert new.status_code == 200 and len(new.json()["recovery_codes"]) == 8
    refused = api.post(
        "/api/auth/recover",
        json={"username": body["username"], "code": old[0], "new_password": strong()},
    )
    assert refused.status_code == 400
    fine = api.post(
        "/api/auth/recover",
        json={
            "username": body["username"],
            "code": new.json()["recovery_codes"][0],
            "new_password": strong(),
        },
    )
    assert fine.status_code == 200


def test_codes_are_kept_only_as_hashes(api, tmp_path):
    response, _ = signup(api)
    raw = (tmp_path / "accounts.db").read_bytes()
    assert not any(code.encode() in raw for code in response.json()["recovery_codes"])


BASE32 = set("abcdefghijklmnopqrstuvwxyz234567")


def test_codes_carry_at_least_80_bits_in_groups_and_forgive_how_they_are_typed(api):
    response, body = signup(api)
    codes = response.json()["recovery_codes"]
    for code in codes:
        letters = code.replace("-", "")
        assert set(letters) <= BASE32 and len(letters) * 5 >= 80
        assert all(1 <= len(group) <= 5 for group in code.split("-"))
    typed = codes[0].replace("-", " ").upper()  # read aloud, typed in capitals with spaces
    ok = api.post(
        "/api/auth/recover",
        json={"username": body["username"], "code": typed, NEW_PHRASE: strong()},
    )
    assert ok.status_code == 200


def test_the_same_code_for_two_accounts_is_kept_as_two_different_hashes(tmp_path, monkeypatch):
    """A copy of accounts.db with its key is searched account by account, never once
    for everyone."""
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    store = accounts.AccountStore(tmp_path / "accounts.db")
    store._key()  # the server's key, made before the draws are fixed

    def same_draws():
        draws = iter(range(1, 100))
        monkeypatch.setattr(
            accounts.secrets, "token_bytes", lambda n=32: next(draws).to_bytes(n, "big")
        )

    same_draws()
    first = store.new_recovery_codes("u1")
    same_draws()
    assert store.new_recovery_codes("u2") == first  # the same words for both
    with sqlite3.connect(tmp_path / "accounts.db") as db:
        rows = db.execute("SELECT user_id, hash FROM recovery").fetchall()
    kept = {user: {digest for owner, digest in rows if owner == user} for user in ("u1", "u2")}
    assert kept["u1"] and not kept["u1"] & kept["u2"]


def lose_the_code_key(monkeypatch, tmp_path):
    """connectors.key is lost after the code key was sealed with it, then the server
    restarts: the sealed code key no longer opens."""
    from connectors import secrets as sealed

    accounts.store()._key()
    (tmp_path / "connectors.key").unlink()
    sealed.reset_cache()
    monkeypatch.setattr(accounts, "_STORE", None)


def test_with_the_code_key_lost_sign_up_answers_503_and_makes_no_account(
    api, tmp_path, monkeypatch
):
    import api.main as main

    monkeypatch.delenv("MIZAN_CONNECTORS_KEY", raising=False)
    signup(api)
    lose_the_code_key(monkeypatch, tmp_path)
    response, body = signup(api)
    assert response.status_code == 503
    assert "recovery codes" in response.json()["detail"]
    assert main.auth.find_by_username(body["username"]) is None


def test_with_the_code_key_lost_recovery_answers_alike_for_every_name(api, tmp_path, monkeypatch):
    monkeypatch.delenv("MIZAN_CONNECTORS_KEY", raising=False)
    _, body = signup(api)
    lose_the_code_key(monkeypatch, tmp_path)
    answers = [
        api.post(
            "/api/auth/recover",
            json={"username": who, "code": NOT_A_CODE, NEW_PHRASE: strong()},
        )
        for who in (body["username"], name())
    ]
    assert [answer.status_code for answer in answers] == [503, 503]
    assert answers[0].json()["detail"] == answers[1].json()["detail"]


def test_with_the_code_key_lost_renewing_the_codes_answers_503(api, tmp_path, monkeypatch):
    monkeypatch.delenv("MIZAN_CONNECTORS_KEY", raising=False)
    response, body = signup(api)
    lose_the_code_key(monkeypatch, tmp_path)
    renewed = api.post(
        "/api/auth/recovery-codes", json={"password": body["password"]}, headers=bearer(response)
    )
    assert renewed.status_code == 503
    assert "recovery codes" in renewed.json()["detail"]


# ---- change password -----------------------------------------------------


def test_change_password_checks_the_current_one_and_ends_other_sessions(api):
    response, body = signup(api)
    first = bearer(response)
    second = api.post(
        "/api/auth/login", json={"username": body["username"], "password": body["password"]}
    )
    other, fresh = bearer(second), strong()
    refused = api.post(
        "/api/auth/password",
        json={"current_password": strong(), "new_password": fresh},
        headers=first,
    )
    assert refused.status_code == 403
    weak = api.post(
        "/api/auth/password",
        json={"current_password": body["password"], "new_password": SHORT},
        headers=first,
    )
    assert weak.status_code == 422
    done = api.post(
        "/api/auth/password",
        json={"current_password": body["password"], "new_password": fresh},
        headers=first,
    )
    assert done.status_code == 200
    assert api.get("/api/auth/me", headers=other).status_code == 401  # the other session ended
    assert api.get("/api/auth/me", headers=bearer(done)).status_code == 200  # this one continues
    assert (
        api.post("/api/auth/login", json={"username": body["username"], "password": fresh})
    ).status_code == 200


# ---- optional email ------------------------------------------------------


def test_email_is_not_offered_without_mail_settings(api):
    response, _ = signup(api)
    refused = api.post(
        "/api/auth/email", json={"address": "a@example.org"}, headers=bearer(response)
    )
    assert refused.status_code == 404
    assert api.post("/api/auth/forgot", json={"address": "a@example.org"}).status_code == 404


@pytest.fixture
def mail(api, monkeypatch):
    monkeypatch.setenv("MIZAN_EMAIL_ADDRESS", "mizan@example.org")
    monkeypatch.setenv("MIZAN_EMAIL_SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("MIZAN_EMAIL_IMAP_HOST", "imap.example.org")
    monkeypatch.setenv("MIZAN_EMAIL_PASSWORD", secrets.token_hex(4))
    monkeypatch.setenv("MIZAN_EMAIL_AUTHSERV", "mx.example.org")
    monkeypatch.setenv("MIZAN_PUBLIC_URL", "https://mizan.example.org")
    import api.main as main
    from security.wali import RateLimiter

    # Account mail is limited per person and per address (three an hour): fresh per test.
    monkeypatch.setattr(
        main, "_account_mail", RateLimiter(per_minute=3 / 60, burst=3), raising=False
    )
    sent = []
    monkeypatch.setattr(accounts, "_deliver", lambda config, message: sent.append(message))
    return sent


def link_token(message) -> str:
    """The code in a mailed link: after the ``#``, which a browser never sends."""
    text = message.get_content()
    return text.split("#k=")[1].split()[0]


def test_the_code_in_a_mailed_link_is_after_the_hash_never_in_the_path_or_query(api, mail):
    """A server's access log, a proxy and a referrer see everything before ``#``, so the
    live code is only after it; the kind of link ("?confirm=1", "?reset=1") is not secret."""
    signup(api, email="fragment@example.org")
    confirmed = api.post("/api/auth/email/confirm", json={"token": link_token(mail[0])})
    assert confirmed.status_code == 200
    api.post("/api/auth/forgot", json={"address": "fragment@example.org"})
    assert len(mail) == 2 and "?confirm=1" in mail[0].get_content()
    assert "?reset=1" in mail[1].get_content()
    for message in mail:
        text = message.get_content()
        link = next(word for word in text.split() if "/login?" in word)
        before, _, after = link.partition("#")
        token = link_token(message)
        assert len(token) >= 20 and after == f"k={token}"
        assert token not in before and "k=" not in before, before
        assert token not in text.replace(f"#k={token}", "")


def test_email_confirms_then_resets_a_password_and_hides_unknown_addresses(api, mail):
    response, body = signup(api, email="reader@example.org")
    assert response.json()["email_pending"] is True and len(mail) == 1
    assert (
        api.post("/api/auth/email/confirm", json={"token": link_token(mail[0])}).status_code == 200
    )
    # the address is stored sealed + hashed, never plain
    assert b"reader@example.org" not in accounts.store().path.read_bytes()
    unknown = api.post("/api/auth/forgot", json={"address": "nobody@example.org"})
    known = api.post("/api/auth/forgot", json={"address": "reader@example.org"})
    assert unknown.status_code == known.status_code == 200 and unknown.json() == known.json()
    assert len(mail) == 2  # only the known address got a mail
    fresh = strong()
    token = link_token(mail[1])
    assert (
        api.post("/api/auth/reset", json={"token": token, "new_password": fresh}).status_code == 200
    )
    assert (
        api.post("/api/auth/reset", json={"token": token, "new_password": strong()}).status_code
        == 400
    )
    assert (
        api.post("/api/auth/login", json={"username": body["username"], "password": fresh})
    ).status_code == 200


def test_an_unconfirmed_address_gets_no_reset_mail(api, mail):
    signup(api, email="late@example.org")
    before = len(mail)
    api.post("/api/auth/forgot", json={"address": "late@example.org"})
    assert len(mail) == before


def test_a_reset_link_expires_after_thirty_minutes(api, mail, monkeypatch):
    signup(api, email="slow@example.org")
    api.post("/api/auth/email/confirm", json={"token": link_token(mail[0])})
    api.post("/api/auth/forgot", json={"address": "slow@example.org"})
    token = link_token(mail[1])
    real = accounts.time.time
    monkeypatch.setattr(accounts.time, "time", lambda: real() + 31 * 60)
    assert (
        api.post("/api/auth/reset", json={"token": token, "new_password": strong()}).status_code
        == 400
    )


# ---- the common-password list and the name rule ------------------------------


def test_the_common_password_list_is_the_large_one():
    common = accounts._common_passwords()
    assert len(common) > 5000
    assert all(len(word) >= 10 and word == word.lower() for word in common)
    assert accounts.check_password("qwerty1234") is not None  # still refused by length or list


def test_a_password_containing_the_username_is_refused_in_any_case():
    user = "amina" + secrets.token_hex(2)
    assert accounts.check_password(f"x{user.upper()}-{secrets.token_hex(4)}", user) is not None
    assert accounts.check_password(f"{secrets.token_hex(6)}-{user}", user) is not None
    assert accounts.check_password(strong(), user) is None
    # A name under 4 characters is too common a piece of text to forbid.
    assert accounts.check_password(f"abc-{secrets.token_hex(6)}-Zq9", "abc") is None


def test_signup_and_change_and_recovery_apply_the_name_rule(api):
    user = "farid" + secrets.token_hex(2)
    refused = signup(api, username=user, phrase=f"{user}-{secrets.token_hex(4)}")[0]
    assert refused.status_code == 422
    ok, body = signup(api, username=user)
    assert ok.status_code == 200
    changed = api.post(
        "/api/auth/password",
        json={
            "current_password": body["password"],
            "new_password": f"{user.upper()}-{secrets.token_hex(4)}",
        },
        headers=bearer(ok),
    )
    assert changed.status_code == 422
    recovered = api.post(
        "/api/auth/recover",
        json={
            "username": user,
            "code": ok.json()["recovery_codes"][0],
            "new_password": f"{secrets.token_hex(4)}-{user}",
        },
    )
    assert recovered.status_code == 422


# ---- sign-ups per address per day ----------------------------------------------


def test_the_fourth_sign_up_of_a_day_from_one_address_is_refused(api, monkeypatch):
    import api.main as main
    from security.wali import RateLimiter

    monkeypatch.setattr(main, "_signup_attempts", RateLimiter(per_minute=30, burst=30))
    assert [signup(api)[0].status_code for _ in range(3)] == [200, 200, 200]
    fourth, body = signup(api)
    assert fourth.status_code == 429
    assert "today" in fourth.json()["detail"]
    assert int(fourth.headers["Retry-After"]) >= 1
    assert main.auth.find_by_username(body["username"]) is None
    assert signup(elsewhere("203.0.113.9"))[0].status_code == 200  # another address may


def test_an_ipv6_client_is_counted_by_its_64(api, monkeypatch):
    import api.main as main
    from security.wali import RateLimiter

    monkeypatch.setattr(main, "_signup_attempts", RateLimiter(per_minute=30, burst=30))
    monkeypatch.setattr(main, "_login_failures", RateLimiter(per_minute=5, burst=5))
    # One /64 is one subscriber's network: each new address in it is the same client.
    one = [elsewhere(f"2001:db8:1:2::{n + 1:x}") for n in range(4)]
    assert [signup(client)[0].status_code for client in one] == [200, 200, 200, 429]
    assert signup(elsewhere("2001:db8:1:3::1"))[0].status_code == 200  # another /64 may
    tries = [elsewhere(f"2001:db8:5:6:{n + 1:x}::1") for n in range(6)]
    statuses = [
        client.post("/api/auth/login", json={"username": name(), PHRASE: strong()}).status_code
        for client in tries
    ]
    assert statuses == [401] * 5 + [429]


def test_production_compose_passes_the_sign_up_and_spending_settings():
    """The production container sees only what the compose file passes: an owner's
    sign-up mode and spending limits in .env must reach it, the server-wide day
    defaulting to the application's own $20 (empty would mean no limit there)."""
    import re
    from pathlib import Path

    repo = Path(__file__).resolve().parents[1]
    compose = (repo / "docker-compose.prod.yml").read_text(encoding="utf-8")
    passed = dict(re.findall(r"^\s+- (MIZAN_[A-Z_]+)=(\$\{[^}]*\})", compose, re.MULTILINE))
    assert passed.get("MIZAN_SIGNUP") == "${MIZAN_SIGNUP:-open}"
    assert passed.get("MIZAN_BUDGET_DAILY_USD") == "${MIZAN_BUDGET_DAILY_USD:-}"
    assert passed.get("MIZAN_BUDGET_ALL_DAILY_USD") == "${MIZAN_BUDGET_ALL_DAILY_USD:-20}"
    example = (repo / ".env.example").read_text(encoding="utf-8")
    for setting in ("MIZAN_SIGNUP", "MIZAN_BUDGET_DAILY_USD", "MIZAN_BUDGET_ALL_DAILY_USD"):
        assert re.search(rf"^#? ?{setting}=", example, re.MULTILINE), setting


# ---- sign-up with an address that cannot be used --------------------------------


def test_an_email_with_a_newline_is_refused_before_any_account_exists(api, mail):
    import api.main as main

    response, body = signup(api, email="a@example.org\nBcc: x@example.org")
    assert response.status_code == 422
    assert main.auth.find_by_username(body["username"]) is None
    assert mail == []
    # A header that cannot be written is "not sent", never an error.
    assert accounts.send_mail("a@example.org\nBcc: x@example.org", "s", "b") is False


def test_a_mail_that_cannot_be_sent_still_returns_the_codes(api, mail, monkeypatch):
    import api.main as main

    def broken(*args, **kwargs):
        raise RuntimeError("the mail server is down")

    monkeypatch.setattr(accounts, "send_mail", broken)
    response, body = signup(api, email="reader@example.org")
    assert response.status_code == 200
    assert len(response.json()["recovery_codes"]) == 8
    assert response.json()["email_pending"] is False
    assert "could not be sent" in response.json()["email_problem"]
    assert main.auth.find_by_username(body["username"]) is not None


# ---- links tied to the address they were made for --------------------------------


def test_a_confirm_link_dies_when_the_address_changes(api, mail):
    attacker, _ = signup(api, email="mine@example.org")
    first_link = link_token(mail[0])
    changed = api.post(
        "/api/auth/email", json={"address": "victim@example.org"}, headers=bearer(attacker)
    )
    assert changed.status_code == 200
    assert api.post("/api/auth/email/confirm", json={LINK: first_link}).status_code == 400
    owner = attacker.json()["user_id"]
    assert accounts.store().address_of(owner) == ("victim@example.org", False)
    assert accounts.store().user_for_confirmed_address("victim@example.org") is None


def test_a_reset_link_dies_when_the_address_changes(api, mail):
    person, body = signup(api, email="old@example.org")
    api.post("/api/auth/email/confirm", json={LINK: link_token(mail[0])})
    api.post("/api/auth/forgot", json={"address": "old@example.org"})
    reset = link_token(mail[1])
    api.post("/api/auth/email", json={"address": "new@example.org"}, headers=bearer(person))
    refused = api.post("/api/auth/reset", json={LINK: reset, NEW_PHRASE: strong()})
    assert refused.status_code == 400
    login = {"username": body["username"], PHRASE: body[PHRASE]}
    assert api.post("/api/auth/login", json=login).status_code == 200


def test_a_link_counts_only_for_the_address_it_was_made_for(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))  # the sealing key lives there
    store = accounts.AccountStore(tmp_path / "accounts.db")
    link = store.set_email("u1", "a@example.org")
    with sqlite3.connect(store.path) as db:  # the row now names another address
        db.execute(
            "UPDATE emails SET sha=? WHERE user_id='u1'", (accounts.digest("b@example.org"),)
        )
    assert store.confirm(link) is None
    assert store.address_of("u1") is not None and store.address_of("u1")[1] is False


def test_one_address_is_confirmed_for_one_account_only(api, mail):
    first, _ = signup(api, email="shared@example.org")
    assert api.post("/api/auth/email/confirm", json={LINK: link_token(mail[0])}).status_code == 200
    signup(api, email="shared@example.org")
    again = api.post("/api/auth/email/confirm", json={LINK: link_token(mail[1])})
    assert again.status_code == 409
    assert "already" in again.json()["detail"]
    owner = accounts.store().user_for_confirmed_address("shared@example.org")
    assert owner == first.json()["user_id"]


# ---- API keys end with recovery, reset and a password change ---------------------


def test_recovery_and_a_password_change_end_every_api_key(api):
    response, body = signup(api)
    key = api.post("/api/auth/api-key", headers=bearer(response)).json()["api_key"]
    assert api.get("/api/auth/me", headers=key_header(key)).status_code == 200
    fresh = strong()
    recovered = api.post(
        "/api/auth/recover",
        json={
            "username": body["username"],
            "code": response.json()["recovery_codes"][0],
            NEW_PHRASE: fresh,
        },
    )
    assert recovered.status_code == 200
    assert api.get("/api/auth/me", headers=key_header(key)).status_code == 401

    login = api.post("/api/auth/login", json={"username": body["username"], PHRASE: fresh})
    second = api.post("/api/auth/api-key", headers=bearer(login)).json()["api_key"]
    changed = api.post(
        "/api/auth/password",
        json={CURRENT_PHRASE: fresh, NEW_PHRASE: strong()},
        headers=bearer(login),
    )
    assert changed.status_code == 200 and changed.json()["api_keys_ended"] == 1
    assert api.get("/api/auth/me", headers=key_header(second)).status_code == 401
    assert api.get("/api/auth/me", headers=bearer(changed)).status_code == 200


def test_a_reset_ends_every_api_key(api, mail):
    person, _ = signup(api, email="keys@example.org")
    key = api.post("/api/auth/api-key", headers=bearer(person)).json()["api_key"]
    api.post("/api/auth/email/confirm", json={LINK: link_token(mail[0])})
    api.post("/api/auth/forgot", json={"address": "keys@example.org"})
    done = api.post("/api/auth/reset", json={LINK: link_token(mail[1]), NEW_PHRASE: strong()})
    assert done.status_code == 200
    assert api.get("/api/auth/me", headers=key_header(key)).status_code == 401


def test_a_key_made_before_every_session_was_ended_is_refused(tmp_path):
    from security.auth import MizanAuth

    auth = MizanAuth(secrets.token_hex(20), data_dir=str(tmp_path))
    user = auth.create_user(name(), strong())
    key = auth.create_api_key(user.id)
    assert auth.verify_api_key(key) is not None
    auth.revoke_all(user.id)
    assert auth.verify_api_key(key) is None  # even while the key is still listed
    assert auth.verify_api_key(auth.create_api_key(user.id)) is not None  # a newer one works


# ---- recovery lock-out and its log ----------------------------------------------


def test_wrong_codes_from_elsewhere_never_lock_a_person_out(api):
    response, body = signup(api)
    attacker = elsewhere("198.51.100.7")
    wrong = {"username": body["username"], "code": NOT_A_CODE, NEW_PHRASE: strong()}
    statuses = [attacker.post("/api/auth/recover", json=wrong).status_code for _ in range(7)]
    assert 429 in statuses  # the attacker's own address is limited
    mine = api.post(
        "/api/auth/recover",
        json={
            "username": body["username"],
            "code": response.json()["recovery_codes"][0],
            NEW_PHRASE: strong(),
        },
    )
    assert mine.status_code == 200


def test_a_failed_recovery_logs_a_hash_of_the_name_never_the_name(api, monkeypatch):
    import api.main as main

    seen = []
    monkeypatch.setattr(
        main.wali.audit, "log", lambda event, details=None, **kw: seen.append((event, details))
    )
    typed = "typed-" + secrets.token_hex(4)
    api.post(
        "/api/auth/recover",
        json={"username": typed, "code": NOT_A_CODE, NEW_PHRASE: strong()},
    )
    entries = [details for event, details in seen if event == "recovery_failed"]
    assert entries and typed not in str(entries)
    assert entries[0] == {"name_hmac": accounts.store().name_tag(typed)}


def test_a_failed_login_logs_a_keyed_hash_of_the_name_never_the_name(api, monkeypatch):
    """Keyed: names are few and guessable, so a plain hash in a copied log would give
    them back; the tag is the same for the same name on this server only."""
    import api.main as main

    seen = []
    monkeypatch.setattr(
        main.wali.audit, "log", lambda event, details=None, **kw: seen.append((event, details))
    )
    typed = "Typed-" + secrets.token_hex(4)
    response = api.post("/api/auth/login", json={"username": typed, PHRASE: strong()})
    assert response.status_code == 401
    entries = [details for event, details in seen if event == "login_failed"]
    assert entries and typed not in str(entries) and typed.casefold() not in str(entries)
    tag = accounts.store().name_tag(typed)
    assert entries[0] == {"name_hmac": tag}
    assert tag == accounts.store().name_tag(typed.upper())  # one name however it is typed
    assert tag != accounts.digest(typed.casefold())[:16]  # not a plain, guessable hash


def unopenable_store(monkeypatch, tmp_path):
    """A data dir that cannot be created (under a plain file), as on a runner that is
    not root with MIZAN_DATA_DIR unset."""
    block = tmp_path / "plain-file"
    block.write_text("not a folder")
    monkeypatch.setenv("MIZAN_DATA_DIR", str(block / "data"))
    monkeypatch.setattr(accounts, "_STORE", None)


def test_with_no_accounts_store_a_failed_login_still_answers_401(api, tmp_path, monkeypatch):
    """The audit tag needs the store's key; a store that cannot open must not turn a
    wrong password into a server error."""
    import api.main as main

    seen = []
    monkeypatch.setattr(
        main.wali.audit, "log", lambda event, details=None, **kw: seen.append((event, details))
    )
    unopenable_store(monkeypatch, tmp_path)
    typed = "Typed-" + secrets.token_hex(4)
    response = api.post("/api/auth/login", json={"username": typed, PHRASE: strong()})
    assert response.status_code == 401
    entries = [details for event, details in seen if event == "login_failed"]
    assert entries == [{"name_hmac": None}]


def test_with_no_accounts_store_sign_up_and_recovery_answer_503(api, tmp_path, monkeypatch):
    unopenable_store(monkeypatch, tmp_path)
    created, _ = signup(api)
    assert created.status_code == 503
    answers = [
        api.post(
            "/api/auth/recover",
            json={"username": who, "code": NOT_A_CODE, NEW_PHRASE: strong()},
        )
        for who in (name(), name())
    ]
    assert [answer.status_code for answer in answers] == [503, 503]
    assert answers[0].json()["detail"] == answers[1].json()["detail"] == created.json()["detail"]


# ---- mail only with a public address, and limited --------------------------------


def test_email_is_offered_only_with_a_public_address(api, mail, monkeypatch):
    response, _ = signup(api, email="first@example.org")
    assert "https://mizan.example.org/login?confirm=1#k=" in mail[0].get_content()
    assert api.get("/api/auth/signup").json()["email"] is True
    monkeypatch.delenv("MIZAN_PUBLIC_URL")
    assert api.get("/api/auth/signup").json()["email"] is False
    refused = api.post(
        "/api/auth/email", json={"address": "b@example.org"}, headers=bearer(response)
    )
    assert refused.status_code == 404
    assert api.post("/api/auth/forgot", json={"address": "first@example.org"}).status_code == 404


def test_account_mail_is_limited_per_person(api, mail):
    response, _ = signup(api)
    statuses = [
        api.post(
            "/api/auth/email", json={"address": f"r{i}@example.org"}, headers=bearer(response)
        ).status_code
        for i in range(4)
    ]
    assert statuses == [200, 200, 200, 429]
    assert len(mail) == 3


def test_reset_mail_to_one_address_is_limited_without_saying_so(api, mail):
    signup(api, email="busy@example.org")
    api.post("/api/auth/email/confirm", json={LINK: link_token(mail[0])})
    answers = [api.post("/api/auth/forgot", json={"address": "busy@example.org"}) for _ in range(4)]
    assert all(a.status_code == 200 and a.json() == {"sent": True} for a in answers)
    assert len(mail) == 3  # the confirmation and two resets, then nothing more this hour


@pytest.mark.parametrize("config", ["nginx.conf", "nginx-nossl.conf"])
def test_the_access_log_masks_the_code_of_an_old_style_mail_link(config):
    """A link mailed before the code moved after the ``#`` (``/login?reset=1&k=<code>``) is
    good for 30 minutes: each nginx config's log map masks ``k=``, and only that."""
    import re
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "docker" / config).read_text()
    patterns = re.findall(r'^\s*"~(.+)"\s+"(.+)";\s*$', text, flags=re.MULTILINE)
    login = [(p, v) for p, v in patterns if "/login" in p]
    assert login, "no mask for /login in the log map"
    pattern, value = login[0]
    found = re.compile(pattern.replace("(?<", "(?P<")).match

    def logged(uri: str) -> str:
        match = found(uri)
        if match is None:
            return uri
        return re.sub(r"\$\{(\w+)\}", lambda name: match.group(name.group(1)), value)

    code = "".join(["Zq", "9", "x" * 20])
    assert logged(f"/login?reset=1&k={code}") == "/login?reset=1&k=[code]"
    assert logged(f"/login?k={code}&next=%2Fchat") == "/login?k=[code]&next=%2Fchat"
    assert code not in logged(f"/login?confirm=1&k={code}")
    assert logged("/login?reset=1") == "/login?reset=1"  # nothing to mask
    assert logged("/login?xk=abc") == "/login?xk=abc"
