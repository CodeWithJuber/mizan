"""Inbox mail: read-only fetching, bounds, what is kept of a message, and sending."""

import time
from email.message import EmailMessage

import pytest

from inbox import mail
from inbox.errors import InboxError
from tests.inbox_servers import HOST, FakeIMAP, FakeSMTP
from tests.test_inbox_net import PUBLIC, wire

# Commands that change a mailbox (RFC 3501, RFC 6851, RFC 4315): never sent.
CHANGING = ("STORE", "COPY", "MOVE", "EXPUNGE", "APPEND", "UID STORE", "UID COPY", "UID MOVE",
            "UID EXPUNGE", "DELETE", "RENAME", "CREATE", "SELECT")  # fmt: skip


def raw_mail(uid: int, *, subject: str = "", body: str = "", headers: str = "") -> bytes:
    subject = subject or f"Message number {uid}"
    body = body or f"Hello, this is message {uid}.\n\nOn Mon, X wrote:\n> quoted text {uid}\n"
    return (
        f"From: Sender {uid} <sender{uid}@example.org>\r\n"
        f"To: amina@test.example\r\n"
        f"Subject: {subject}\r\n"
        f"Date: Tue, 01 Dec 2026 10:{uid % 60:02d}:00 +0000\r\n"
        f"Message-ID: <m{uid}@example.org>\r\n"
        f"{headers}"
        f"Content-Type: text/plain; charset=utf-8\r\n\r\n{body}"
    ).encode()


def server_for(word, uids, **kwargs):
    return FakeIMAP({uid: raw_mail(uid) for uid in uids}, word=word, **kwargs)


def account():
    return mail.Server(
        address="amina@test.example",
        username="amina@test.example",
        imap_host=HOST,
        imap_port=993,
        smtp_host=HOST,
        smtp_port=465,
    )


def secret_word():
    return "pw-" + str(time.time_ns())


def test_fetching_only_examines_and_peeks(monkeypatch):
    word = secret_word()
    server = server_for(word, range(1, 6))
    wire(monkeypatch, imap=server)
    try:
        found = mail.fetch_new(account(), word, uidvalidity="", last_uid=0)
        again = mail.fetch_new(
            account(), word, uidvalidity=found.uidvalidity, last_uid=found.last_uid
        )
    finally:
        server.close()
    assert [m["uid"] for m in found.messages] == [1, 2, 3, 4, 5] and found.last_uid == 5
    assert again.messages == [] and again.last_uid == 5
    names = [command.split(" (")[0] for command in server.commands]
    assert "EXAMINE INBOX" in names
    for command in server.commands:
        verb = (
            command.split(" ")[0]
            if not command.startswith("UID")
            else " ".join(command.split()[:2])
        )
        assert verb not in CHANGING, command
        if command.startswith("UID FETCH") and "BODY" in command:
            assert "BODY.PEEK[" in command, command


def test_only_the_fifty_newest_are_fetched(monkeypatch):
    word = secret_word()
    server = server_for(word, range(1, 81))
    wire(monkeypatch, imap=server)
    try:
        found = mail.fetch_new(account(), word, uidvalidity="", last_uid=0)
    finally:
        server.close()
    assert [m["uid"] for m in found.messages] == list(range(31, 81))
    assert found.last_uid == 80


def test_a_message_over_one_megabyte_is_skipped_and_noted(monkeypatch):
    word = secret_word()
    big = raw_mail(2, body="x" * (mail.MAX_MESSAGE_BYTES + 10))
    server = FakeIMAP({1: raw_mail(1), 2: big, 3: raw_mail(3)}, word=word)
    wire(monkeypatch, imap=server)
    try:
        found = mail.fetch_new(account(), word, uidvalidity="", last_uid=0)
    finally:
        server.close()
    by_uid = {m["uid"]: m for m in found.messages}
    assert by_uid[2]["skipped"] == "too_large" and by_uid[2]["snippet"] == ""
    assert by_uid[2]["subject"] == "Message number 2"  # its headers alone were read
    assert by_uid[1]["skipped"] is None and by_uid[3]["skipped"] is None
    assert not any("BODY.PEEK[]" in c and c.startswith("UID FETCH 2 ") for c in server.commands)


def test_a_server_that_lies_about_size_is_stopped_at_the_limit(monkeypatch):
    word = secret_word()
    big = raw_mail(2, body="y" * (mail.MAX_MESSAGE_BYTES + 200_000))
    server = FakeIMAP({1: raw_mail(1), 2: big}, word=word, sizes={2: 100})
    wire(monkeypatch, imap=server)
    try:
        found = mail.fetch_new(account(), word, uidvalidity="", last_uid=0)
    finally:
        server.close()
    assert [m["uid"] for m in found.messages if not m["skipped"]] == [1]
    assert {m["uid"]: m["skipped"] for m in found.messages}[2] == "too_large"
    assert found.last_uid == 2


def test_what_is_kept_is_the_writers_own_words_cut_to_500(monkeypatch):
    word = secret_word()
    long_body = ("Please send the signed form by Friday. " * 30) + "\n> old quoted line\n"
    server = FakeIMAP({7: raw_mail(7, subject="S" * 400, body=long_body)}, word=word)
    wire(monkeypatch, imap=server)
    try:
        [kept] = mail.fetch_new(account(), word, uidvalidity="", last_uid=0).messages
    finally:
        server.close()
    assert len(kept["snippet"]) <= 500 and "quoted" not in kept["snippet"]
    assert len(kept["subject"]) == 300
    assert (
        kept["message_id"] == "<m7@example.org>" and kept["sender_address"] == "sender7@example.org"
    )
    assert kept["size"] > 0 and "body" not in kept


def test_a_changed_uidvalidity_starts_again(monkeypatch):
    word = secret_word()
    server = server_for(word, [1, 2], uidvalidity="99")
    wire(monkeypatch, imap=server)
    try:
        found = mail.fetch_new(account(), word, uidvalidity="41", last_uid=2)
    finally:
        server.close()
    assert found.uidvalidity == "99" and [m["uid"] for m in found.messages] == [1, 2]


def test_the_body_is_read_on_open_and_checked_against_the_mailbox(monkeypatch):
    word = secret_word()
    server = server_for(word, [3])
    wire(monkeypatch, imap=server)
    try:
        text = mail.fetch_text(
            account(), word, uidvalidity="41", uid=3, message_id="<m3@example.org>"
        )
        with pytest.raises(InboxError) as changed:
            mail.fetch_text(account(), word, uidvalidity="7", uid=3, message_id="<m3@example.org>")
        with pytest.raises(InboxError) as other:
            mail.fetch_text(account(), word, uidvalidity="41", uid=3, message_id="<else@x>")
    finally:
        server.close()
    assert "Hello, this is message 3." in text
    assert changed.value.code == other.value.code == "mailbox_changed"


def test_a_wrong_password_is_auth_failed(monkeypatch):
    server = server_for(secret_word(), [1])
    wire(monkeypatch, imap=server)
    try:
        with pytest.raises(InboxError) as failed:
            mail.check_imap(account(), "not-it")
    finally:
        server.close()
    assert failed.value.code == "auth_failed"


def test_html_only_mail_becomes_text_without_scripts():
    raw = (
        b"From: a@example.org\r\nSubject: h\r\nContent-Type: text/html\r\n\r\n"
        b"<p>Hi <b>there</b></p><script>alert(1)</script><style>p{}</style>"
    )
    kept = mail.summary_of(9, raw)
    assert kept["snippet"] == "Hi there" and "alert" not in kept["snippet"]


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"\xff\xfe\x00garbage",
        b"Subject: =?utf-8?b?////?=\r\nDate: not a date\r\nFrom: <<<@>>>\r\n\r\nbody",
        b"Content-Type: multipart/mixed; boundary=a\r\n\r\n"
        + b"--a\r\nContent-Type: multipart/mixed; boundary=a\r\n\r\n" * 2000,
    ],
)
def test_hostile_mail_is_read_without_error(raw):
    kept = mail.summary_of(1, raw)
    assert set(kept) >= {"uid", "subject", "snippet", "sender", "date"}


@pytest.mark.parametrize("mode,port", [("tls", 465), ("starttls", 587)])
def test_a_reply_is_sent_with_its_thread_headers(monkeypatch, mode, port):
    word = secret_word()
    server = FakeSMTP(mode=mode, word=word)
    wiring = wire(monkeypatch, smtp=server)
    reply = EmailMessage()
    reply["From"], reply["To"], reply["Subject"] = "amina@test.example", "bob@example.org", "Re: hi"
    reply["In-Reply-To"], reply["References"] = (
        "<m1@example.org>",
        "<m0@example.org> <m1@example.org>",
    )
    reply.set_content("Thank you, I will.")
    server_account = account()
    server_account = mail.Server(**{**server_account.__dict__, "smtp_port": port})
    try:
        mail.send(server_account, word, reply)
    finally:
        server.close()
    [sent] = server.data
    assert b"In-Reply-To: <m1@example.org>" in sent and b"References:" in sent
    assert wiring.dialed == [(PUBLIC, port)]


def test_a_send_cut_off_after_data_is_uncertain(monkeypatch):
    word = secret_word()
    server = FakeSMTP(mode="tls", word=word, hostile="drop_after_data")
    wire(monkeypatch, smtp=server)
    reply = EmailMessage()
    reply["From"], reply["To"], reply["Subject"] = "amina@test.example", "bob@example.org", "Re: x"
    reply.set_content("text")
    try:
        with pytest.raises(InboxError) as caught:
            mail.send(account(), word, reply)
    finally:
        server.close()
    assert caught.value.code == "send_uncertain"
