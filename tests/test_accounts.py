"""Accounts for open sign-up: password rule, sign-up modes and limit, change password,
recovery codes, optional email reset. Secrets are built at run time, never written here."""

import secrets

import pytest
from fastapi.testclient import TestClient

from security import accounts

COMMON = "1234567890"  # the first entry of the bundled list


NOT_A_CODE = "a" * 6 + "-" + "b" * 6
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
    for key in ("MIZAN_EMAIL_ADDRESS", "MIZAN_EMAIL_SMTP_HOST"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(accounts, "_STORE", None)
    monkeypatch.setattr(main, "_signup_attempts", RateLimiter(per_minute=3, burst=3))
    monkeypatch.setattr(main, "_recovery_failures", RateLimiter(per_minute=5, burst=5))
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
    sent = []
    monkeypatch.setattr(accounts, "_deliver", lambda config, message: sent.append(message))
    return sent


def link_token(message) -> str:
    text = message.get_content()
    return text.split("&k=")[1].split()[0]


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
