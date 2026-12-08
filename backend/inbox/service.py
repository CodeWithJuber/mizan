"""The Inbox's use cases, called only by the ``/api/inbox/*`` routes in ``api/main.py``.

Every function takes the owner (or, to send, the principal) first and reads only that
owner's own store, so another person's ids are simply not found. Network and SQLite
work runs off the event loop (``asyncio.to_thread``); every failure is an
:class:`InboxError` with a code, never a server's words or a line of mail.

Sending is the one action that leaves MIZAN, and only a person's own click reaches it:
``send_draft`` refuses any principal that is not a signed-in session (an API key, a
watcher or a queued task) and any call from inside a watcher's run.
"""

from __future__ import annotations

import asyncio
import email.utils
import logging
import re
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any

from . import accounts, assist, mail, net, triage
from .errors import InboxError

__all__ = ["InboxError"]

logger = logging.getLogger("mizan.inbox")

LOGIN_SECONDS = mail.LOGIN_SECONDS
POLL_SECONDS = 600.0  # every 10 minutes while the person's setting is on
BACKOFF_STEPS = 5  # after failures: 20 min, 40 min, … at most 2^5 × 10 min
STALE_SENDING = 600.0  # a send that never finished (a crash) reads as maybe sent
REFERENCES_CHARS = 2000
SUBJECT_CHARS = 300
BODY_CHARS = 20_000

_ADDRESS = re.compile(r"[^\s@<>()\[\]\\,;:\"]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_RE = re.compile(r"^\s*re\s*:", re.I)
_busy: set[tuple[str, str]] = set()
_busy_lock = threading.Lock()

Ask = assist.Ask


def _plain(value: str) -> bool:
    return bool(value) and all(32 <= ord(ch) < 127 for ch in value)


def _address(value: str) -> str:
    value = value.strip()
    if len(value) > 254 or not _ADDRESS.fullmatch(value):
        raise InboxError("invalid_request", "That email address is not valid")
    return value.lower()


async def _run(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    return await asyncio.to_thread(fn, *args, **kwargs)


# ── accounts ────────────────────────────────────────────────────────────────


def account_fields(request: dict) -> tuple[dict, str]:
    """A new account's fields, checked, and its password (kept apart from the fields)."""
    address = _address(str(request.get("address") or ""))
    username = str(request.get("username") or "").strip() or address
    word = str(request.get("app_password") or "")
    if len(username) > 254 or not _plain(username):
        raise InboxError("invalid_request", "The user name must be plain text on one line")
    if len(word) > 256 or not _plain(word):
        raise InboxError("invalid_request", "The app password must be plain text on one line")
    fields: dict[str, Any] = {"address": address, "username": username}
    for kind, ports in (("imap", net.IMAP_PORTS), ("smtp", net.SMTP_PORTS)):
        port = request.get(f"{kind}_port")
        if not isinstance(port, int) or isinstance(port, bool) or port not in ports:
            raise InboxError("tls_required")
        fields[f"{kind}_host"] = net.hostname(str(request.get(f"{kind}_host") or ""))
        fields[f"{kind}_port"] = port
    return fields, word


def _server(found: dict) -> mail.Server:
    return mail.Server(
        address=found["address"],
        username=found["username"],
        imap_host=found["imap_host"],
        imap_port=int(found["imap_port"]),
        smtp_host=found["smtp_host"],
        smtp_port=int(found["smtp_port"]),
    )


def _seal(word: str) -> str:
    from connectors import secrets

    try:
        return str(secrets.seal(word))
    except (OSError, RuntimeError, ValueError):
        raise InboxError("store_unavailable") from None


def _word(owner: str, account_id: str) -> str:
    from connectors import secrets

    sealed = accounts.sealed_secret(owner, account_id)
    try:
        word = secrets.unseal(sealed, strict=True)
    except secrets.SecretsUnreadable:
        raise InboxError("secrets_unreadable") from None
    except (OSError, RuntimeError, ValueError):
        raise InboxError("store_unavailable") from None
    if not isinstance(word, str) or not word:
        raise InboxError("secrets_unreadable")
    return word


def _add_account(owner: str, request: dict) -> dict:
    fields, word = account_fields(request)
    accounts.room_for(owner, fields["address"])  # before any connection is made
    mail.check_login(_server(fields), word, seconds=LOGIN_SECONDS)
    return accounts.add_account(owner, fields, _seal(word))


async def add_account(owner: str, request: dict) -> dict:
    """Save an account only after both servers accepted its login (≤ 20 s together)."""
    return dict(await _run(_add_account, owner, request))


async def list_accounts(owner: str) -> list[dict]:
    return list(await _run(accounts.accounts, owner))


def _release(owner: str, watchers: list[str]) -> None:
    """Remove the reminders' watchers, the notices they left and the messages those
    posted to the person's Muraqabah chat, before the account's rows: if one cannot be
    removed, the erase fails as a whole and can be tried again."""
    if not watchers:
        return
    from automation import muraqabah

    try:
        store = muraqabah.default_store()
        for watcher_id in watchers:
            store.erase(owner, watcher_id)
    except (OSError, sqlite3.Error, ValueError, RuntimeError) as exc:
        logger.warning("[INBOX] reminders not removed: %s", type(exc).__name__)
        raise InboxError("erase_incomplete") from None


def _remove_account(owner: str, account_id: str) -> dict:
    return accounts.remove_account(owner, account_id, lambda watchers: _release(owner, watchers))


async def remove_account(owner: str, account_id: str) -> dict:
    """Delete an account with its messages, drafts, labels and reminders."""
    return dict(await _run(_remove_account, owner, account_id))


# ── fetching ────────────────────────────────────────────────────────────────


def _backoff(failures: int) -> float:
    return POLL_SECONDS * (1 << min(max(failures, 1), BACKOFF_STEPS))


def _gone(job: str) -> None:
    """A job whose account the person removed while it ran ends here: nothing it read
    is kept (``accounts.AccountGone``), and no one is shown an error for it."""
    logger.info("[INBOX] the account was removed during a %s; nothing was kept", job)


def _refresh(owner: str, found: dict) -> dict:
    try:
        return _read_new(owner, found)
    except accounts.AccountGone:
        _gone("refresh")
        return {"added": 0, "skipped": 0, "account": None}


def _read_new(owner: str, found: dict) -> dict:
    account_id = found["id"]
    try:
        word = _word(owner, account_id)
        uidvalidity, last_uid = accounts.folder_state(owner, account_id)
        fetched = mail.fetch_new(_server(found), word, uidvalidity=uidvalidity, last_uid=last_uid)
    except accounts.AccountGone:
        raise
    except InboxError as exc:
        failures = int(found.get("failures") or 0) + 1
        accounts.polled(
            owner, account_id, error=exc.code, next_poll=time.time() + _backoff(failures)
        )
        raise
    learned = triage.overlay(accounts.relabels(owner))
    kept = []
    for item in fetched.messages:
        label, p, _unsure = triage.classify(triage.text_of(item), learned)
        kept.append(dict(item, triage=label, triage_p=round(p, 4)))
    added = accounts.store_fetched(owner, account_id, fetched.uidvalidity, fetched.last_uid, kept)
    now = accounts.polled(owner, account_id, error=None, next_poll=time.time() + POLL_SECONDS)
    return {
        "added": added,
        "skipped": sum(1 for item in kept if item.get("skipped")),
        "account": now,
    }


async def refresh(owner: str, account_id: str) -> dict:
    """Read the account's newest mail now (one refresh per account at a time)."""
    found = await _run(accounts.account, owner, account_id)
    key = (owner, account_id)
    with _busy_lock:
        if key in _busy:
            raise InboxError("refresh_running")
        _busy.add(key)
    try:
        return dict(await _run(_refresh, owner, found))
    finally:
        with _busy_lock:
            _busy.discard(key)


async def poll_due(active: Callable[[str], bool] | None = None) -> int:
    """One pass of the background loop: every account due a poll whose owner turned
    polling on (and, when given, whose account is still active). Returns how many."""
    polled = 0
    now = time.time()
    for path in await _run(accounts.owners_with_files):
        owner = await _run(accounts.owner_of, path)
        if not owner or (active is not None and not active(owner)):
            continue
        try:
            due = await _run(accounts.due_accounts, owner, now)
        except InboxError:
            continue
        for found in due:
            try:
                await refresh(owner, found["id"])
            except InboxError as exc:
                logger.info("[INBOX] a poll failed: %s", exc.code)
            polled += 1
    return polled


# ── messages ────────────────────────────────────────────────────────────────


async def list_messages(
    owner: str, *, account_id: str = "", label: str = "", limit: int = 50, offset: int = 0
) -> dict:
    if label and label not in triage.LABELS:
        raise InboxError("invalid_request", "Unknown triage label")
    if account_id and not accounts.valid_id(account_id):
        return {"messages": [], "total": 0}
    found, total = await _run(
        accounts.messages, owner, account_id=account_id, triage=label, limit=limit, offset=offset
    )
    return {"messages": found, "total": total}


async def get_message(owner: str, message_id: str) -> dict:
    return dict(await _run(accounts.message, owner, message_id))


def _body(owner: str, message_id: str) -> tuple[dict, str]:
    found = accounts.message(owner, message_id)
    if found.get("skipped"):
        raise InboxError("too_large", "This message is over 1 MB, so MIZAN does not read it")
    account = accounts.account(owner, found["account"])
    text = mail.fetch_text(
        _server(account),
        _word(owner, account["id"]),
        uidvalidity=found["uidvalidity"],
        uid=int(found["uid"]),
        message_id=found["message_id"],
    )
    return found, text


def _open(owner: str, message_id: str) -> dict:
    found, text = _body(owner, message_id)
    try:
        return {"text": text, "message": accounts.update_message(owner, message_id, seen=1)}
    except accounts.AccountGone:
        _gone("read")
        return {"text": text, "message": found}


async def open_message(owner: str, message_id: str) -> dict:
    """The message's text, read from the server now and kept nowhere."""
    return dict(await _run(_open, owner, message_id))


def _relabel(owner: str, message_id: str, label: str, learn: bool) -> dict:
    found = accounts.message(owner, message_id)
    vector = triage.vector(triage.text_of(found)) if learn else None
    return accounts.relabel(owner, found, label, vector)


async def relabel(owner: str, message_id: str, label: str, *, learn: bool) -> dict:
    """The person's own label; MIZAN learns from it (for them only) when they let it."""
    if label not in triage.LABELS:
        raise InboxError("invalid_request", "Unknown triage label")
    return dict(await _run(_relabel, owner, message_id, label, learn))


def _model_error(exc: Exception) -> InboxError:
    from api.iqtisad import BudgetExhausted

    if isinstance(exc.__cause__, BudgetExhausted) or isinstance(exc, BudgetExhausted):
        return InboxError("budget_exhausted")
    return InboxError("model_unavailable")


async def summarize(owner: str, message_id: str, ask: Ask) -> dict:
    """One model call, the mail fenced as data; the summary is kept on the message."""
    from tadbir.lisan import LisanUnavailable

    found, body = await _run(_body, owner, message_id)
    try:
        result = await assist.summarize(ask, found, body)
    except LisanUnavailable as exc:
        raise _model_error(exc) from None
    try:
        await _run(accounts.update_message, owner, message_id, summary=result["summary"])
    except accounts.AccountGone:
        _gone("summary")
    return {"summary": result["summary"], "amanah": result["amanah"], "removed": result["removed"]}


def _references(found: dict) -> str:
    ids = (found.get("references") or "").split() + [found.get("message_id") or ""]
    kept: list[str] = []
    for item in reversed([i for i in ids if i]):
        if sum(len(i) + 1 for i in kept) + len(item) > REFERENCES_CHARS:
            break
        kept.insert(0, item)
    return " ".join(dict.fromkeys(kept))


def reply_subject(subject: str) -> str:
    subject = " ".join(subject.split())[:SUBJECT_CHARS]
    return subject if _RE.match(subject) else f"Re: {subject}".strip()


async def draft(owner: str, message_id: str, instructions: str, ask: Ask) -> dict:
    """One model call for a reply the person edits and sends themselves."""
    from tadbir.lisan import LisanUnavailable

    found, body = await _run(_body, owner, message_id)
    recipient = _address(found.get("reply_to") or found.get("sender_address") or "")
    try:
        result = await assist.draft(ask, found, body, instructions, recipient)
    except LisanUnavailable as exc:
        raise _model_error(exc) from None
    try:
        made = await _run(
            accounts.add_draft,
            owner,
            found,
            recipient,
            reply_subject(found.get("subject") or ""),
            result["body"],
            _references(found),
        )
    except accounts.AccountGone:
        _gone("draft")
        made = None
    return {"draft": made, "removed": result["removed"], "amanah": result["amanah"]}


# ── drafts ──────────────────────────────────────────────────────────────────


async def list_drafts(owner: str, *, limit: int = 50, offset: int = 0) -> dict:
    found, total = await _run(accounts.drafts, owner, limit=limit, offset=offset)
    return {"drafts": found, "total": total}


async def get_draft(owner: str, draft_id: str) -> dict:
    return dict(await _run(accounts.draft, owner, draft_id))


async def edit_draft(owner: str, draft_id: str, *, subject: str | None, body: str | None) -> dict:
    if subject is not None:
        if "\r" in subject or "\n" in subject or len(subject) > SUBJECT_CHARS:
            raise InboxError("invalid_request", "The subject must be one line of 300 characters")
    if body is not None and len(body) > BODY_CHARS:
        raise InboxError("invalid_request", "The reply may be 20,000 characters at most")
    return dict(await _run(accounts.edit_draft, owner, draft_id, subject=subject, body=body))


async def delete_draft(owner: str, draft_id: str) -> None:
    await _run(accounts.delete_draft, owner, draft_id)


# ── sending: only a person's own click ──────────────────────────────────────


def clicked(principal: Any) -> bool:
    """A signed-in session (a JWT whose id is a UUID), not an API key, a watcher, a
    queued task or a channel, and not a call made from inside a watcher's run."""
    from automation import muraqabah

    if principal is None or muraqabah.inside_watcher():
        return False
    try:
        uuid.UUID(str(getattr(principal, "jti", "") or ""))
    except ValueError:
        return False
    return bool(getattr(principal, "user_id", ""))


def _message(account: dict, found: dict) -> EmailMessage:
    message = EmailMessage()
    try:
        message["From"] = account["address"]
        message["To"] = found["to"]
        message["Subject"] = found["subject"]
        message["Date"] = email.utils.formatdate(usegmt=True)
        domain = account["address"].rpartition("@")[2]
        message["Message-ID"] = email.utils.make_msgid(domain=domain)
        if found.get("in_reply_to"):
            message["In-Reply-To"] = found["in_reply_to"]
        if found.get("references"):
            message["References"] = found["references"]
        message.set_content(found["body"])
    except (ValueError, TypeError):
        raise InboxError("invalid_request", "This draft cannot be written as an email") from None
    return message


def _receipt(owner: str, found: dict, message: EmailMessage, outcome: str) -> None:
    """A Sakk receipt with digests only: never the recipient, subject or words. A send
    writes two: ``attempt`` before SMTP is reached (so a crash after the server took
    the mail still leaves one), then its outcome, with the same digests."""
    from security import sakk

    try:
        keyed = sakk.store()
        fields = {
            "draft": found["id"],
            "account": found["account"],
            "outcome": outcome,
            "to": keyed.mac(owner, found["to"].lower()),
            "message": keyed.mac(owner, message.as_string()),
            "in_reply_to": keyed.mac(owner, found.get("in_reply_to") or ""),
        }
    except Exception as exc:  # noqa: BLE001 - a receipt failure must not undo a send
        logger.warning("[INBOX] send receipt not written: %s", type(exc).__name__)
        return
    sakk.record(owner, "inbox_send", fields, f"inbox_send · {outcome}")


def _finish(owner: str, claimed: dict, status: str, error: str | None = None) -> dict:
    """Note how a send ended; when the account went meanwhile, the draft as claimed."""
    try:
        return accounts.finish_draft(owner, claimed["id"], status, error)
    except accounts.AccountGone:
        _gone("send")
        return dict(claimed, status=status, error=error)


def _send(owner: str, draft_id: str, confirm_to: str, again: bool) -> dict:
    found = accounts.draft(owner, draft_id)
    if confirm_to.strip().lower() != str(found["to"]).lower():
        raise InboxError("confirm_mismatch")
    account = accounts.account(owner, found["account"])
    word = _word(owner, account["id"])
    accounts.settle_stale(owner, draft_id, STALE_SENDING)
    claimed = accounts.claim_draft(owner, draft_id, again=again)
    try:
        message = _message(account, claimed)
    except InboxError:
        _finish(owner, claimed, "failed", "invalid_request")
        raise
    _receipt(owner, claimed, message, "attempt")
    try:
        mail.send(_server(account), word, message)
    except InboxError as exc:
        outcome = "uncertain" if exc.code == "send_uncertain" else "failed"
        _finish(owner, claimed, outcome, exc.code)
        _receipt(owner, claimed, message, outcome)
        raise
    except BaseException:
        _finish(owner, claimed, "failed", "server_error")
        raise
    _receipt(owner, claimed, message, "sent")
    return _finish(owner, claimed, "sent")


async def send_draft(
    principal: Any, draft_id: str, confirm_to: str, *, again: bool = False
) -> dict:
    """Send one draft, once, to the recipient the person confirmed. ``again`` sends a
    draft whose last attempt may have gone out (the person checked their Sent folder)."""
    if not clicked(principal):
        raise InboxError("click_required")
    return dict(await _run(_send, str(principal.user_id), draft_id, confirm_to, again))


# ── remind me ───────────────────────────────────────────────────────────────


def _remind(owner: str, message_id: str, when: str) -> dict:
    from automation import muraqabah
    from tadbir import amanah

    found = accounts.message(owner, message_id)
    # The subject alone, with anything in it that instructs an AI taken out: the
    # notice is posted to the person's Muraqabah chat, which a model may read later.
    subject, _findings = amanah.neutralize(" ".join(str(found.get("subject") or "").split()))
    subject = subject[:100] or "(no subject)"
    try:
        store = muraqabah.default_store()
    except OSError:
        raise InboxError("store_unavailable") from None

    def make() -> dict:
        try:
            return dict(
                store.add(
                    owner,
                    f"Email: {subject}",
                    {"kind": "once", "at": when},
                    f"{muraqabah.REMIND}The email “{subject}” in your Inbox.",
                    priority="always",
                )
            )
        except ValueError as exc:
            raise InboxError("invalid_request", str(exc)) from None

    # Made while the account is held, so a removal cannot miss the new watcher.
    return accounts.add_reminder(owner, found, make)


async def remind(owner: str, message_id: str, when: str) -> dict:
    """A one-time Muraqabah reminder that names the message's subject and nothing else."""
    try:
        moment = datetime.fromisoformat(when.strip())
    except ValueError:
        raise InboxError("invalid_request", "The time must be ISO 8601") from None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    if moment <= datetime.now(UTC):
        raise InboxError("invalid_request", "That time has passed")
    return dict(await _run(_remind, owner, message_id, moment.isoformat()))


# ── settings ────────────────────────────────────────────────────────────────


async def get_settings(owner: str) -> dict:
    return dict(await _run(accounts.settings, owner))


async def put_settings(owner: str, *, poll: bool) -> dict:
    return dict(await _run(accounts.set_poll, owner, poll))
