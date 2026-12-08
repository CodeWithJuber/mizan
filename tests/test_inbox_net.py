"""Inbox connections: TLS always, to an address vetted once, every read bounded.

The fake servers run on 127.0.0.1 with real TLS; the account names
``mail.test.example`` on the standard ports. ``wire`` makes the resolver answer a
public address and sends the connection to the fake server, recording which
address MIZAN dialled.
"""

import socket
import ssl
import time

import pytest

from inbox import net
from inbox.errors import InboxError
from tests.inbox_servers import HOST, FakeIMAP, FakeSMTP

PUBLIC = "93.184.215.14"


class Wiring:
    def __init__(self):
        self.resolved: list[str] = []
        self.dialed: list[tuple[str, int]] = []


def wire(monkeypatch, *, imap=None, smtp=None, answers=None, trust=True):
    """Resolver answers ``answers`` (a list per call; the last repeats), dialling goes
    to the fake server for the port, and the fake servers' certificates are trusted."""
    wiring = Wiring()
    answers = answers or [[PUBLIC]]

    def resolve(host, port, *args, **kwargs):
        found = answers[min(len(wiring.resolved), len(answers) - 1)]
        wiring.resolved.append(host)
        return [
            (socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port))
            for a in found
        ]

    def dial(address, port, timeout):
        wiring.dialed.append((address, port))
        server = imap if port == 993 else smtp
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        sock.connect(("127.0.0.1", server.port))
        return sock

    monkeypatch.setattr(net, "resolve", resolve)
    monkeypatch.setattr(net, "dial", dial)
    if trust:
        pems = "".join(server.pem for server in (imap, smtp) if server)
        monkeypatch.setattr(net, "tls_context", lambda: ssl.create_default_context(cadata=pems))
    return wiring


def code_of(call):
    with pytest.raises(InboxError) as caught:
        call()
    return caught.value.code


# ── SSRF: every address must be public ─────────────────────────────────────


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "169.254.169.254",
        "::1",
        "100.64.0.1",  # CGNAT
        "192.168.1.10",
        "fc00::1",
        "fe80::1",
        "224.0.0.251",  # multicast
        "0.0.0.0",
        "::ffff:127.0.0.1",  # IPv4-mapped loopback
        "64:ff9b::a00:1",  # NAT64 of 10.0.0.1
        "::7f00:1",  # IPv4-compatible loopback
        "2002:7f00:1::1",  # 6to4 of 127.0.0.1
    ],
)
def test_a_host_that_resolves_to_an_internal_address_is_refused(monkeypatch, address):
    monkeypatch.delenv("MIZAN_DEV", raising=False)
    wiring = wire(monkeypatch, answers=[[address]])
    assert code_of(lambda: net.vet(HOST, 993, net.IMAP_PORTS)) == "host_refused"
    assert wiring.dialed == []


def test_one_internal_address_among_public_ones_is_refused(monkeypatch):
    monkeypatch.delenv("MIZAN_DEV", raising=False)
    wire(monkeypatch, answers=[[PUBLIC, "10.0.0.7"]])
    assert code_of(lambda: net.vet(HOST, 993, net.IMAP_PORTS)) == "host_refused"


@pytest.mark.parametrize("host", ["127.0.0.1", "[::1]", "169.254.169.254", "localhost"])
def test_internal_literals_and_localhost_are_refused(monkeypatch, host):
    monkeypatch.delenv("MIZAN_DEV", raising=False)
    wire(monkeypatch, answers=[["127.0.0.1"]])
    assert code_of(lambda: net.vet(host, 993, net.IMAP_PORTS)) in {"host_refused", "invalid_host"}


@pytest.mark.parametrize("host", ["", "mail..example", "-bad.example", "a b.example", "x" * 300])
def test_a_malformed_host_is_a_typed_error(monkeypatch, host):
    wire(monkeypatch)
    assert code_of(lambda: net.vet(host, 993, net.IMAP_PORTS)) == "invalid_host"


def test_dev_mode_allows_loopback_and_nothing_else(monkeypatch):
    monkeypatch.setenv("MIZAN_DEV", "1")
    wire(monkeypatch, answers=[["127.0.0.1"]])
    assert net.vet(HOST, 993, net.IMAP_PORTS).address == "127.0.0.1"
    wire(monkeypatch, answers=[["10.0.0.1"]])
    assert code_of(lambda: net.vet(HOST, 993, net.IMAP_PORTS)) == "host_refused"


def test_the_connection_goes_to_the_vetted_address_even_after_a_rebind(monkeypatch):
    """The resolver says public first and loopback afterwards (DNS rebinding): MIZAN
    resolves once, dials that address, and nothing else ever looks the name up."""
    monkeypatch.delenv("MIZAN_DEV", raising=False)
    word = "pw-" + str(time.time_ns())
    server = FakeIMAP({1: b"Subject: hi\r\n\r\nhello\r\n"}, word=word)
    wiring = wire(monkeypatch, imap=server, answers=[[PUBLIC], ["127.0.0.1"]])

    def no_second_lookup(*args, **kwargs):
        raise AssertionError("a second DNS lookup")

    monkeypatch.setattr(socket, "getaddrinfo", no_second_lookup)
    deadline = net.Deadline(20)
    try:
        client = net.imap(HOST, 993, deadline)
        client.login("amina@test.example", word)
        client.logout()
    finally:
        deadline.close()
        server.close()
    assert wiring.resolved == [HOST]
    assert wiring.dialed == [(PUBLIC, 993)]


# ── TLS: required, verified against the host name ─────────────────────────


@pytest.mark.parametrize("port", [143, 110, 25, 2525, 0, 70000])
def test_an_imap_port_without_implicit_tls_is_refused(monkeypatch, port):
    wiring = wire(monkeypatch)
    assert code_of(lambda: net.vet(HOST, port, net.IMAP_PORTS)) == "tls_required"
    assert wiring.resolved == []


@pytest.mark.parametrize("port", [25, 2525, 993, 143])
def test_an_smtp_port_other_than_465_or_587_is_refused(monkeypatch, port):
    wire(monkeypatch)
    assert code_of(lambda: net.vet(HOST, port, net.SMTP_PORTS)) == "tls_required"


def test_a_certificate_for_another_name_fails_tls(monkeypatch):
    server = FakeIMAP({}, name="other.example")
    wire(monkeypatch, imap=server)
    deadline = net.Deadline(20)
    try:
        assert code_of(lambda: net.call(lambda: net.imap(HOST, 993, deadline), deadline)) == (
            "tls_failed"
        )
    finally:
        deadline.close()
        server.close()


def test_an_untrusted_certificate_fails_tls(monkeypatch):
    server = FakeIMAP({})
    wire(monkeypatch, imap=server, trust=False)
    deadline = net.Deadline(20)
    try:
        assert code_of(lambda: net.call(lambda: net.imap(HOST, 993, deadline), deadline)) == (
            "tls_failed"
        )
    finally:
        deadline.close()
        server.close()


def test_the_default_tls_context_verifies():
    context = net.tls_context()
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2


def test_smtp_without_starttls_never_sends_credentials_in_plain(monkeypatch):
    word = "pw-" + str(time.time_ns())
    server = FakeSMTP(mode="starttls", word=word, hostile="no_starttls")
    wire(monkeypatch, smtp=server)
    deadline = net.Deadline(20)
    try:
        assert code_of(lambda: net.call(lambda: net.smtp(HOST, 587, deadline), deadline)) == (
            "tls_failed"
        )
    finally:
        deadline.close()
        server.close()
    assert "AUTH" not in server.plain_after_greeting
    assert all(not line.startswith(("AUTH", "MAIL")) for line in server.commands)


def test_a_reply_injected_before_starttls_is_refused(monkeypatch):
    word = "pw-" + str(time.time_ns())
    server = FakeSMTP(mode="starttls", word=word, hostile="inject")
    wire(monkeypatch, smtp=server)
    deadline = net.Deadline(20)
    try:
        assert code_of(lambda: net.call(lambda: net.smtp(HOST, 587, deadline), deadline)) == (
            "tls_failed"
        )
    finally:
        deadline.close()
        server.close()
    assert server.plain_after_greeting == ["EHLO", "STARTTLS"]  # nothing after it


@pytest.mark.parametrize("mode,port", [("tls", 465), ("starttls", 587)])
def test_smtp_logs_in_over_tls_on_both_ports(monkeypatch, mode, port):
    word = "pw-" + str(time.time_ns())
    server = FakeSMTP(mode=mode, word=word)
    wiring = wire(monkeypatch, smtp=server)
    deadline = net.Deadline(20)
    try:
        client = net.call(lambda: net.smtp(HOST, port, deadline), deadline)
        client.login("amina@test.example", word)
        client.quit()
    finally:
        deadline.close()
        server.close()
    assert wiring.dialed == [(PUBLIC, port)]
    if mode == "starttls":
        assert server.plain_after_greeting[:2] == ["EHLO", "STARTTLS"]
        assert "AUTH" not in server.plain_after_greeting


# ── Bounds: nothing is buffered beyond its limit, one deadline per operation ─


def test_a_huge_declared_literal_is_refused_before_it_is_read(monkeypatch):
    raw = b"Subject: x\r\n\r\nbody\r\n"
    server = FakeIMAP({1: raw}, hostile="huge_literal")
    wire(monkeypatch, imap=server)
    deadline = net.Deadline(20)
    started = time.monotonic()
    try:

        def fetch():
            client = net.imap(HOST, 993, deadline)
            client.login("amina@test.example", "")
            client.select("INBOX", readonly=True)
            client.uid("FETCH", "1", "(BODY.PEEK[])")

        assert code_of(lambda: net.call(fetch, deadline)) == "too_large"
    finally:
        deadline.close()
        server.close()
    assert time.monotonic() - started < 15


def test_a_line_longer_than_the_limit_is_refused(monkeypatch):
    server = FakeIMAP({}, hostile="long_line")
    wire(monkeypatch, imap=server)
    deadline = net.Deadline(20)
    try:
        assert code_of(lambda: net.call(lambda: net.imap(HOST, 993, deadline), deadline)) == (
            "too_large"
        )
    finally:
        deadline.close()
        server.close()


def test_an_smtp_reply_flood_is_refused(monkeypatch):
    server = FakeSMTP(mode="tls", hostile="flood")
    wire(monkeypatch, smtp=server)
    deadline = net.Deadline(20)
    try:
        assert code_of(lambda: net.call(lambda: net.smtp(HOST, 465, deadline), deadline)) in {
            "too_large"
        }
    finally:
        deadline.close()
        server.close()


@pytest.mark.parametrize("hostile", ["stall", "drip"])
def test_one_deadline_covers_the_whole_operation(monkeypatch, hostile):
    """A server that never answers, or answers one byte at a time, is cut off when
    the operation's deadline passes, not after each read's own timeout."""
    server = FakeIMAP({}, hostile=hostile)
    wire(monkeypatch, imap=server)
    deadline = net.Deadline(1.5)
    started = time.monotonic()
    try:
        assert code_of(lambda: net.call(lambda: net.imap(HOST, 993, deadline), deadline)) == (
            "timeout"
        )
    finally:
        deadline.close()
        server.close()
    assert time.monotonic() - started < 9


def test_an_expired_deadline_refuses_to_start():
    deadline = net.Deadline(0.01)
    time.sleep(0.05)
    with pytest.raises(net.Expired):
        deadline.remaining()
    deadline.close()
