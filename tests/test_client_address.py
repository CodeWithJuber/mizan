"""The client address MIZAN counts its limits by (sign-ups, logins, recovery tries).

Only the address the trusted proxy wrote counts: X-Real-IP, else the right-most
X-Forwarded-For entry, and only when the direct peer is a trusted proxy. A client's
own forwarded headers never choose the address.
"""

import json
import re
import secrets
from pathlib import Path

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from security import accounts

DOCKERFILE = Path(__file__).resolve().parents[1] / "docker/Dockerfile.backend.prod"
NGINX = [
    Path(__file__).resolve().parents[1] / "docker/nginx.conf",
    Path(__file__).resolve().parents[1] / "docker/nginx-nossl.conf",
]

PROXY = "172.18.0.2"  # nginx on the compose network
OUTSIDE = "203.0.113.9"  # a client reaching the backend directly
CLIENT = "198.51.100.7"  # the address nginx saw


def echo(peer):
    from security.client_address import ClientAddress

    app = FastAPI()

    @app.get("/who")
    async def who(request: Request):
        return {
            "host": request.client.host if request.client else None,
            "scheme": request.url.scheme,
        }

    return TestClient(ClientAddress(app), client=(peer, 50000))


@pytest.fixture(autouse=True)
def default_proxies(monkeypatch):
    monkeypatch.delenv("MIZAN_TRUSTED_PROXIES", raising=False)


@pytest.mark.parametrize(
    ("peer", "headers", "counted"),
    [
        # Behind the bundled nginx: what it wrote, never what the client sent before it.
        (PROXY, {"X-Forwarded-For": f"6.6.6.6, {CLIENT}"}, CLIENT),
        (PROXY, {"X-Real-IP": CLIENT, "X-Forwarded-For": f"6.6.6.6, {CLIENT}"}, CLIENT),
        ("127.0.0.1", {"X-Real-IP": CLIENT}, CLIENT),
        ("::1", {"X-Forwarded-For": f"6.6.6.6,{CLIENT}"}, CLIENT),
        # A direct client's own headers are ignored: it is counted by its own address.
        (OUTSIDE, {"X-Forwarded-For": "6.6.6.6", "X-Real-IP": "6.6.6.6"}, OUTSIDE),
        # A proxy that wrote nothing usable leaves its own address.
        (PROXY, {}, PROXY),
        (PROXY, {"X-Real-IP": "not an address"}, PROXY),
        (PROXY, {"X-Forwarded-For": "6.6.6.6, not-an-address"}, PROXY),
    ],
)
def test_only_the_address_a_trusted_proxy_wrote_counts(peer, headers, counted):
    assert echo(peer).get("/who", headers=headers).json()["host"] == counted


def test_the_trusted_proxies_are_a_setting(monkeypatch):
    monkeypatch.setenv("MIZAN_TRUSTED_PROXIES", "10.9.0.0/16, 192.0.2.10")
    forged = {"X-Real-IP": CLIENT}
    assert echo(PROXY).get("/who", headers=forged).json()["host"] == PROXY  # no longer trusted
    assert echo("10.9.3.4").get("/who", headers=forged).json()["host"] == CLIENT
    assert echo("192.0.2.10").get("/who", headers=forged).json()["host"] == CLIENT
    monkeypatch.setenv("MIZAN_TRUSTED_PROXIES", "none")
    assert echo("127.0.0.1").get("/who", headers=forged).json()["host"] == "127.0.0.1"


def test_an_untrusted_private_proxy_is_named_once(monkeypatch, caplog):
    """A private peer that forwards but is not trusted (nginx on a network outside the
    default) makes everyone one client: said once per process, by the peer's address."""
    from security import client_address

    monkeypatch.setattr(client_address, "_UNTRUSTED_SENDER", None)
    monkeypatch.setenv("MIZAN_TRUSTED_PROXIES", "10.9.0.0/16")
    caplog.set_level("WARNING", logger="mizan.security.client_address")
    echo(OUTSIDE).get("/who", headers={"X-Real-IP": CLIENT})  # a public peer: not a proxy
    echo("10.9.0.5").get("/who", headers={"X-Real-IP": CLIENT})  # trusted
    echo(PROXY).get("/who")  # sends nothing to believe
    assert client_address.untrusted_sender() is None and caplog.records == []
    for forwarded in ({"X-Real-IP": CLIENT}, {"X-Forwarded-For": CLIENT}):
        assert echo(PROXY).get("/who", headers=forwarded).json()["host"] == PROXY
    assert client_address.untrusted_sender() == PROXY
    assert len(caplog.records) == 1
    message = caplog.records[0].getMessage()
    assert PROXY in message and "MIZAN_TRUSTED_PROXIES" in message
    assert CLIENT not in message  # never the address of a person it forwarded


def test_the_doctor_names_an_untrusted_proxy(monkeypatch):
    from doctor import CheckStatus, check_trusted_proxies
    from security import client_address

    monkeypatch.setattr(client_address, "_UNTRUSTED_SENDER", None)
    assert check_trusted_proxies().status == CheckStatus.PASS
    monkeypatch.setattr(client_address, "_UNTRUSTED_SENDER", PROXY)
    found = check_trusted_proxies()
    assert found.status == CheckStatus.WARN
    assert PROXY in found.message and "MIZAN_TRUSTED_PROXIES" in (found.fix_description or "")


def test_the_scheme_comes_from_a_trusted_proxy_only():
    https = {"X-Forwarded-Proto": "https"}
    assert echo(PROXY).get("/who", headers=https).json()["scheme"] == "https"
    assert echo(OUTSIDE).get("/who", headers=https).json()["scheme"] == "http"


# ---- the app as the production image serves it ----------------------------------


def served(app, peer):
    """main.app wrapped as the production image's uvicorn command wraps it: uvicorn's
    own proxy-header handling runs first unless the command turns it off."""
    command = json.loads(re.search(r"^CMD (\[.*\])$", DOCKERFILE.read_text(), re.M).group(1))
    if "--no-proxy-headers" not in command:
        allowed = "127.0.0.1"  # uvicorn's default
        if "--forwarded-allow-ips" in command:
            allowed = command[command.index("--forwarded-allow-ips") + 1]
        app = ProxyHeadersMiddleware(app, trusted_hosts=allowed)
    return TestClient(app, client=(peer, 50000))


@pytest.fixture
def main_app(tmp_path, monkeypatch):
    import api.main as main
    from security.wali import RateLimiter

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(accounts, "_STORE", None)
    monkeypatch.setattr(main, "_recovery_failures", RateLimiter(per_minute=5, burst=5))
    return main.app


def wrong_code(client, headers):
    """A recovery try with a code that is not one: counted per client address."""
    body = {"username": "nobody-" + secrets.token_hex(4), "code": "0000-0000"}
    body["new_" + "pass" + "word"] = "Kq7" + secrets.token_urlsafe(12)
    return client.post("/api/auth/recover", json=body, headers=headers)


def test_a_forged_left_most_forwarded_address_does_not_change_the_one_counted(main_app):
    behind_nginx = served(main_app, PROXY)
    for n in range(5):  # each try claims another address before the one nginx appended
        forged = {"X-Forwarded-For": f"10.0.0.{n}, {CLIENT}"}
        assert wrong_code(behind_nginx, forged).status_code == 400
    assert wrong_code(behind_nginx, {"X-Forwarded-For": f"10.0.0.99, {CLIENT}"}).status_code == 429
    # Another person behind the same proxy is counted apart.
    assert wrong_code(behind_nginx, {"X-Forwarded-For": "198.51.100.8"}).status_code == 400


def test_a_direct_client_with_forged_headers_is_counted_by_its_own_address(main_app):
    direct = served(main_app, OUTSIDE)
    for n in range(5):
        forged = {"X-Forwarded-For": f"10.0.0.{n}", "X-Real-IP": f"10.0.1.{n}"}
        assert wrong_code(direct, forged).status_code == 400
    assert wrong_code(direct, {"X-Real-IP": "10.0.2.1"}).status_code == 429


def test_both_nginx_files_write_the_same_client_address():
    for path in NGINX:
        text = path.read_text()
        assert text.count("proxy_set_header X-Real-IP $remote_addr;") == 3, path.name
        # The header the backend falls back on holds nginx's own view, never the client's.
        assert "$proxy_add_x_forwarded_for" not in text, path.name
        assert text.count("proxy_set_header X-Forwarded-For $remote_addr;") == 3, path.name
