"""Read-only IMAP and SMTP submission for a person's own mailbox.

Reading sends only EXAMINE (the mailbox opened read-only), UID SEARCH and UID FETCH
with ``BODY.PEEK``, so nothing is marked read, moved or deleted on the server. A poll
takes the 50 newest messages after the last one seen; a message over 1 MB is not
read (its headers alone are, and it is noted as skipped). What is kept of a message is
its envelope and a 500-character snippet of the writer's own words; the body is read
again only when the person opens it, and never kept.

Every call runs under one deadline (``net.Deadline``) and ends in a typed
``InboxError`` when it fails.
"""

from __future__ import annotations

import contextlib
import datetime
import email.errors
import imaplib
import re
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import getaddresses, parsedate_to_datetime

from gateway.mail import MAX_MESSAGE_BYTES, MAX_TEXT, automatic, content, own_words
from gateway.mime import parse

from . import net
from .errors import InboxError

__all__ = ["MAX_MESSAGE_BYTES", "MAX_TEXT", "Fetched", "Server", "parse"]

POLL_LIMIT = 50
SEARCH_WINDOW = 500  # UIDs asked about per poll, so a large mailbox's SEARCH stays small
SUBJECT_CHARS = 300
SNIPPET_CHARS = 500
FETCH_SECONDS = 90.0
OPEN_SECONDS = 30.0
SEND_SECONDS = 45.0
LOGIN_SECONDS = 20.0

HEADERS = (
    "FROM TO SUBJECT DATE MESSAGE-ID REPLY-TO REFERENCES AUTO-SUBMITTED PRECEDENCE "
    "LIST-ID LIST-UNSUBSCRIBE"
)

# What a hostile message can raise while it is read: it is then kept with what could
# be read, never an error.
_UNREADABLE = (
    ValueError,
    LookupError,
    TypeError,
    AttributeError,
    AssertionError,
    RecursionError,
    email.errors.MessageError,
)


@dataclass(frozen=True)
class Server:
    address: str
    username: str
    imap_host: str
    imap_port: int
    smtp_host: str
    smtp_port: int


@dataclass
class Fetched:
    uidvalidity: str
    last_uid: int
    messages: list[dict]


# ── what is kept of one message ─────────────────────────────────────────────


def _one_line(value: object, cap: int) -> str:
    return " ".join(str(value or "").split())[:cap]


def _header(message: EmailMessage, name: str, cap: int) -> str:
    try:
        return _one_line(message.get(name, ""), cap)
    except _UNREADABLE:
        return ""


def _first_address(message: EmailMessage, name: str) -> tuple[str, str]:
    try:
        found = getaddresses([str(value) for value in message.get_all(name, [])])
    except _UNREADABLE:
        return "", ""
    for display, address in found:
        address = address.strip().lower()
        if "@" in address:
            return _one_line(display, 200), address[:320]
    return "", ""


def _date(message: EmailMessage) -> str:
    try:
        when = parsedate_to_datetime(str(message.get("Date", "")))
    except _UNREADABLE:
        return ""
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.UTC)
    return when.astimezone(datetime.UTC).isoformat(timespec="seconds")


def snippet_of(message: EmailMessage) -> str:
    """The first 500 characters of the writer's own words (quotes and signature left
    out), on one line."""
    try:
        body = message.get_body(preferencelist=("plain", "html"))
        text = own_words(content(body)) if isinstance(body, EmailMessage) else ""
    except _UNREADABLE:
        return ""
    return _one_line(text, SNIPPET_CHARS)


def text_of(raw: bytes) -> str:
    """The whole readable text of a message, for the person reading it (not kept)."""
    try:
        message = parse(raw)
        body = message.get_body(preferencelist=("plain", "html"))
        text = content(body) if isinstance(body, EmailMessage) else ""
    except _UNREADABLE:
        return ""
    return text.replace("\r\n", "\n").strip()[:MAX_TEXT]


def summary_of(
    uid: int, raw: bytes, *, size: int | None = None, skipped: str | None = None
) -> dict:
    """What MIZAN keeps of a message: its envelope and a snippet. Never the body."""
    kept: dict = {
        "uid": uid,
        "message_id": "",
        "sender": "",
        "sender_address": "",
        "reply_to": "",
        "to": "",
        "subject": "",
        "date": "",
        "snippet": "",
        "references": "",
        "size": size if size is not None else len(raw),
        "automatic": False,
        "listed": False,
        "skipped": skipped,
    }
    try:
        message = parse(raw)
    except _UNREADABLE:
        return kept
    name, address = _first_address(message, "From")
    kept["sender"], kept["sender_address"] = name or address, address
    kept["reply_to"] = _first_address(message, "Reply-To")[1]
    kept["to"] = _header(message, "To", 500)
    kept["subject"] = _header(message, "Subject", SUBJECT_CHARS)
    kept["message_id"] = _header(message, "Message-ID", 300)
    kept["references"] = _header(message, "References", 2000)
    kept["date"] = _date(message)
    try:
        kept["automatic"] = automatic(message)
        kept["listed"] = bool(message.get("List-Id") or message.get("List-Unsubscribe"))
    except _UNREADABLE:
        pass
    if skipped is None:
        kept["snippet"] = snippet_of(message)
    return kept


# ── IMAP, read-only ──────────────────────────────────────────────────────────


def _close(client: imaplib.IMAP4 | None, *, clean: bool = True) -> None:
    if client is None:
        return
    if clean:
        with contextlib.suppress(OSError, imaplib.IMAP4.error, net.TooLarge, InboxError):
            client.logout()
            return
    with contextlib.suppress(OSError, ValueError, AttributeError):
        client.shutdown()


def _examine(client: imaplib.IMAP4) -> tuple[str, int]:
    """Open INBOX read-only (EXAMINE): its UIDVALIDITY and UIDNEXT."""
    status, _ = client.select("INBOX", readonly=True)
    if status != "OK":
        raise InboxError("server_error")
    validity = client.response("UIDVALIDITY")[1]
    following = client.response("UIDNEXT")[1]
    uidvalidity = (
        (validity[0] or b"").decode("ascii", "replace") if validity and validity[0] else ""
    )
    try:
        uidnext = int(following[0]) if following and following[0] else 0
    except ValueError:
        uidnext = 0
    return uidvalidity[:40], uidnext


def _literal(data: list) -> bytes | None:
    for item in data or []:
        if isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], bytes):
            return item[1]
    return None


def _sizes(client: imaplib.IMAP4, uids: list[int]) -> dict[int, int]:
    status, data = client.uid("FETCH", ",".join(str(uid) for uid in uids), "(RFC822.SIZE)")
    if status != "OK":
        raise InboxError("server_error")
    sizes: dict[int, int] = {}
    for item in data or []:
        line = item[0] if isinstance(item, tuple) else item
        if not isinstance(line, bytes):
            continue
        uid = re.search(rb"UID (\d+)", line)
        size = re.search(rb"RFC822\.SIZE (\d+)", line)
        if uid and size:
            sizes[int(uid.group(1))] = int(size.group(1))
    return sizes


def _fetch_new(
    server: Server, word: str, uidvalidity: str, last_uid: int, limit: int, deadline: net.Deadline
) -> Fetched:
    client = net.imap(server.imap_host, server.imap_port, deadline)
    clean = True
    try:
        client.login(server.username, word)
        current, uidnext = _examine(client)
        if current != uidvalidity:
            last_uid = 0  # a new mailbox as far as UIDs go: start again
        low = max(last_uid + 1, uidnext - SEARCH_WINDOW, 1)
        status, found = client.uid("SEARCH", f"UID {low}:*")
        if status != "OK":
            raise InboxError("server_error")
        listed = (found[0] or b"") if found else b""
        uids = sorted({int(part) for part in listed.split() if part.isdigit()})
        chosen = [uid for uid in uids if uid > last_uid][-limit:]
        fetched = Fetched(uidvalidity=current, last_uid=last_uid, messages=[])
        if not chosen:
            return fetched
        sizes = _sizes(client, chosen)
        for uid in chosen:
            size = sizes.get(uid, 0)
            try:
                if size > MAX_MESSAGE_BYTES:
                    status, data = client.uid(
                        "FETCH", str(uid), f"(BODY.PEEK[HEADER.FIELDS ({HEADERS})])"
                    )
                    kept = summary_of(uid, _literal(data) or b"", size=size, skipped="too_large")
                else:
                    status, data = client.uid("FETCH", str(uid), "(BODY.PEEK[])")
                    raw = _literal(data)
                    if raw is None:
                        continue  # expunged since the search
                    if len(raw) > MAX_MESSAGE_BYTES:
                        head = raw.split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n"
                        kept = summary_of(uid, head, size=len(raw), skipped="too_large")
                    else:
                        kept = summary_of(uid, raw, size=len(raw))
            except net.TooLarge:
                # More than the limit came (or was declared) for this message: noted as
                # skipped and never asked for again; the connection is left unusable.
                fetched.messages.append(summary_of(uid, b"", size=size, skipped="too_large"))
                fetched.last_uid = uid
                clean = False
                return fetched
            except (OSError, imaplib.IMAP4.abort):
                if not fetched.messages:
                    raise
                clean = False
                return fetched  # what came before the failure is kept; the rest next time
            fetched.messages.append(kept)
            fetched.last_uid = uid
        return fetched
    except BaseException:
        clean = False
        raise
    finally:
        _close(client, clean=clean)


def fetch_new(
    server: Server,
    word: str,
    *,
    uidvalidity: str,
    last_uid: int,
    limit: int = POLL_LIMIT,
    seconds: float = FETCH_SECONDS,
) -> Fetched:
    """The newest messages after ``last_uid`` (all of them again when UIDVALIDITY
    changed), at most ``limit``, oldest first."""
    with net.Deadline(seconds) as deadline:
        return net.call(
            lambda: _fetch_new(server, word, uidvalidity, last_uid, limit, deadline), deadline
        )


def _fetch_text(
    server: Server, word: str, uidvalidity: str, uid: int, message_id: str, deadline: net.Deadline
) -> str:
    client = net.imap(server.imap_host, server.imap_port, deadline)
    clean = True
    try:
        client.login(server.username, word)
        current, _ = _examine(client)
        if current != uidvalidity:
            raise InboxError("mailbox_changed")
        status, data = client.uid("FETCH", str(uid), "(BODY.PEEK[])")
        raw = _literal(data) if status == "OK" else None
        if raw is None:
            raise InboxError("mailbox_changed")
        if len(raw) > MAX_MESSAGE_BYTES:
            raise InboxError("too_large")
        if message_id and _header(parse(raw), "Message-ID", 300) != message_id:
            raise InboxError("mailbox_changed")
        return text_of(raw)
    except BaseException:
        clean = False
        raise
    finally:
        _close(client, clean=clean)


def fetch_text(
    server: Server,
    word: str,
    *,
    uidvalidity: str,
    uid: int,
    message_id: str,
    seconds: float = OPEN_SECONDS,
) -> str:
    """One message's text, read when the person opens it and never kept. The mailbox
    and the message must be the ones listed (UIDVALIDITY and Message-ID agree)."""
    with net.Deadline(seconds) as deadline:
        return net.call(
            lambda: _fetch_text(server, word, uidvalidity, uid, message_id, deadline), deadline
        )


def _check_imap(server: Server, word: str, deadline: net.Deadline) -> None:
    client = net.imap(server.imap_host, server.imap_port, deadline)
    try:
        client.login(server.username, word)
        _examine(client)
    except BaseException:
        _close(client, clean=False)
        raise
    _close(client)


def _check_smtp(server: Server, word: str, deadline: net.Deadline) -> None:
    client = net.smtp(server.smtp_host, server.smtp_port, deadline)
    try:
        client.login(server.username, word)
    finally:
        client.close()


def check_imap(server: Server, word: str, *, seconds: float = LOGIN_SECONDS) -> None:
    with net.Deadline(seconds) as deadline:
        net.call(lambda: _check_imap(server, word, deadline), deadline)


def check_login(server: Server, word: str, *, seconds: float = LOGIN_SECONDS) -> None:
    """Log in to both servers under one deadline; a typed error when either refuses."""
    with net.Deadline(seconds) as deadline:
        net.call(lambda: _check_imap(server, word, deadline), deadline)
        net.call(lambda: _check_smtp(server, word, deadline), deadline)


# ── SMTP ─────────────────────────────────────────────────────────────────────


def _send(server: Server, word: str, message: EmailMessage, deadline: net.Deadline) -> None:
    client: net.PinnedSMTP | None = None
    try:
        client = net.smtp(server.smtp_host, server.smtp_port, deadline)
        client.login(server.username, word)
        client.send_message(message)
    except Exception as exc:  # noqa: BLE001 - every failure becomes one typed error
        answered = isinstance(exc, smtplib.SMTPResponseException)
        if client is not None and client.handed_over and not answered:
            # The message went out and no answer came: it may have been delivered.
            raise InboxError("send_uncertain") from None
        raise InboxError(net.code_of(exc, deadline)) from None
    try:
        client.quit()
    except Exception:  # noqa: BLE001 - delivered already; a failed goodbye changes nothing
        client.close()


def send(
    server: Server, word: str, message: EmailMessage, *, seconds: float = SEND_SECONDS
) -> None:
    """Hand one message to the person's own SMTP server."""
    with net.Deadline(seconds) as deadline:
        _send(server, word, message, deadline)
