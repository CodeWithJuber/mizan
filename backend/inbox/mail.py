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
import email.feedparser
import email.policy
import functools
import imaplib
import re
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import getaddresses, parsedate_to_datetime

from gateway.mail import MAX_MESSAGE_BYTES, MAX_TEXT, automatic, content, own_words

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


# ── a parse whose cost is bounded ───────────────────────────────────────────
#
# Python's email package is quadratic on some header shapes (a From of `"a" "a" …`, a
# run of `<`, a long References, a nested Reply-To, a Content-Type of many parameters)
# and slow on many or deeply nested parts: inside the 1 MB cap one message took from
# seconds to many minutes, and the Deadline cannot stop a pure-Python parse (it only
# closes sockets). So what the parser reads is bounded as it reads it: a field is cut as
# it is collected, before any header grammar runs (``header_source_parse``); a header
# block keeps a bounded number of fields; a part past the nesting or part limits is
# read as an opaque attachment, and feeding stops soon after. It is the parser's own
# reading of the MIME structure that is bounded, so no second reading of it (boundaries,
# RFC 2231 parameters, message/* and delivery-status parts) can disagree with it.
# Every limit keeps real mail whole (tests/test_inbox_mail.py: a thread of 300
# References ids, 300 named recipients and 30 attachments); the parse costs measured
# under these limits are in docs/inbox.md.

FIELD_CHARS = 32 * 1024  # one field, folded lines included: a References of ~500 ids stays whole
ADDRESS_CHARS = 16 * 1024  # To, Cc, Bcc (a slower grammar): ~300 named recipients stay whole
MAILBOX_CHARS = 4 * 1024  # From, Sender, Reply-To: one person, or a list's ~80 addresses
MIME_FIELD_CHARS = 4 * 1024  # Content-Type/-Disposition/-Transfer-Encoding: long RFC 2231 names fit
MIME_CHARS = 32 * 1024  # those three, all parts together: each is parsed ~10 times a read
HEADER_FIELDS = 200  # fields in one header block: real mail has under 100
HEADER_CHARS = 128 * 1024  # one header block: long Received/ARC chains are ~30 KB
MAX_DEPTH = 16  # nesting of multipart and message/* parts: real mail stays under 10
MAX_PARTS = 256  # parts read in one message; what follows is cut off
FEED_CHARS = 4096  # read between checks of MAX_PARTS, so a cut comes at most this late

# Fields a message (RFC 5322 3.6) or a part (RFC 2045) holds once: a later copy is
# dropped, as the first is the one read (and From, Sender, Reply-To are read in full).
_ONCE = frozenset(
    {"from", "sender", "reply-to", "to", "cc", "bcc", "date", "message-id", "in-reply-to",
     "references", "subject", "mime-version", "content-type", "content-disposition",
     "content-transfer-encoding"}
)  # fmt: skip
_MAILBOX = frozenset({"from", "sender", "reply-to"})
_ADDRESSES = frozenset({"to", "cc", "bcc"})
_MIME = frozenset({"content-type", "content-disposition", "content-transfer-encoding"})
_OPAQUE = "application/octet-stream"


def _cut(text: str, cap: int) -> str:
    """The first ``cap`` characters of a field, back to its last separator, so what is
    left is whole addresses, ids or parameters; just its name when nothing is whole."""
    head = text[:cap]
    colon = head.find(":")
    end = max(head.rfind(mark) for mark in ",; \t")
    return head[: max(end, colon + 1)]


class _Policy(email.policy.EmailPolicy):
    def header_source_parse(self, sourcelines: list[str]) -> tuple[str, str]:
        text = "".join(sourcelines)
        name = text.split(":", 1)[0].lower()
        cap = (
            MAILBOX_CHARS if name in _MAILBOX
            else ADDRESS_CHARS if name in _ADDRESSES
            else MIME_FIELD_CHARS if name in _MIME
            else FIELD_CHARS
        )  # fmt: skip
        if len(text) <= cap:
            return super().header_source_parse(sourcelines)
        text = _cut(text, cap)
        if ":" not in text:  # a name longer than any field may be: nothing of it is kept
            return text[:cap], ""
        return super().header_source_parse([text])


_POLICY = _Policy()


class _Budget:
    """What one parse has used so far, shared by all its parts."""

    def __init__(self) -> None:
        self.parts = 0
        self.mime = 0
        self.full = False


class _Part(EmailMessage):
    def __init__(self, policy: email.policy.Policy | None = None, budget: _Budget | None = None):
        super().__init__(policy)
        self._budget = budget or _Budget()
        self._depth = 0
        self._names: set[str] = set()
        self._fields = 0
        self._chars = 0
        self._budget.parts += 1
        if self._budget.parts > MAX_PARTS:
            self._budget.full = True
        self._opaque = self._budget.full

    def set_raw(self, name: str, value: str) -> None:
        key, size = name.lower(), len(name) + len(value)
        if key in _ONCE:
            if key in self._names:
                return
        elif self._fields >= HEADER_FIELDS or self._chars + size > HEADER_CHARS:
            return  # the first copy of a field read above is kept past these, so junk
            # put before it cannot hide it
        if key in _MIME:
            if self._budget.mime + size > MIME_CHARS:
                self._budget.full = self._opaque = True
                return
            self._budget.mime += size
        self._names.add(key)
        self._fields += 1
        self._chars += size
        super().set_raw(name, value)

    def attach(self, payload: object) -> None:  # type: ignore[override]
        if isinstance(payload, _Part):
            payload._depth = self._depth + 1
            payload._opaque = payload._opaque or payload._depth > MAX_DEPTH
        super().attach(payload)  # type: ignore[arg-type]

    def get_content_type(self) -> str:
        # Past a limit a part is an attachment of no known kind: never read as the
        # body and never opened, so nothing below it is parsed.
        return _OPAQUE if self._opaque else super().get_content_type()


def parse(raw: bytes) -> EmailMessage:
    """``raw`` read by the email package within the limits above. What a limit cut is
    simply absent: an emptied field, a dropped copy, an opaque part, a shorter message."""
    budget = _Budget()
    parser = email.feedparser.BytesFeedParser(
        functools.partial(_Part, budget=budget), policy=_POLICY
    )
    budget.parts = 0  # the parser made one part to try the factory
    for start in range(0, len(raw), FEED_CHARS):
        parser.feed(raw[start : start + FEED_CHARS])
        if budget.full:
            break
    message = parser.close()
    if not isinstance(message, EmailMessage):
        raise email.errors.MessageError("not a message")
    return message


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
