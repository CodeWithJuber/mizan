"""A parse of an email message whose cost is bounded, for any mail anyone can send.

The Inbox (``inbox/mail.py``) reads each person's own mail with it, and MIZAN's own
mailbox (``gateway/mail.py``) the mail sent to it. Both read at most 1 MB a message.
"""

from __future__ import annotations

import email.errors
import email.feedparser
import email.policy
import functools
from email.message import EmailMessage

__all__ = ["MAX_DEPTH", "MAX_PARTS", "parse", "unread"]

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
    budget: _Budget | None = None  # one parse's, set by ``clone`` in ``parse``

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
        if self.budget is not None:  # told to the part this field is set on next
            self.budget.cut = name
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
        self.cut = ""  # the field the policy just cut, for the part it is set on


class _Part(EmailMessage):
    def __init__(self, policy: email.policy.Policy | None = None, budget: _Budget | None = None):
        super().__init__(policy)
        self._budget = budget or _Budget()
        self._depth = 0
        self._names: set[str] = set()
        self._unread: set[str] = set()
        self._fields = 0
        self._chars = 0
        self._budget.parts += 1
        if self._budget.parts > MAX_PARTS:
            self._budget.full = True
        self._opaque = self._budget.full

    def set_raw(self, name: str, value: str) -> None:
        key, size = name.lower(), len(name) + len(value)
        cut, self._budget.cut = self._budget.cut, ""
        if cut == key:
            self._unread.add(key)
        if key in _ONCE:
            if key in self._names:
                self._unread.add(key)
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
    simply absent: an emptied field, a dropped copy, an opaque part, a shorter message;
    ``unread`` names the header fields not read whole."""
    budget = _Budget()
    parser = email.feedparser.BytesFeedParser(
        functools.partial(_Part, budget=budget),
        # ``clone`` takes any attribute the policy has; the stubs list only the stock ones.
        policy=_POLICY.clone(budget=budget),  # type: ignore[call-arg]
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


def unread(message: EmailMessage) -> frozenset[str]:
    """The fields of ``message``'s own header (lower case) that ``parse`` did not read
    whole: a later copy of a field held once, or the end of a field past its limit."""
    return frozenset(getattr(message, "_unread", ()))
