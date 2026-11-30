"""Bab Slack: MIZAN in Slack threads, each message as the linked person who wrote it.

Socket Mode: MIZAN opens an outbound WebSocket to Slack (the official ``slack_sdk``
client), so no public URL is needed. Web API calls go over httpx with the bot token.

- Each person links their own Slack account: MIZAN → Channels → Link Slack gives a
  one-time code (gateway/store.py) and they send ``link <code>`` to the bot in a DM.
- Mention the bot in a channel and the thread is the conversation. Anyone linked may
  write in it (a mention is not needed once MIZAN is in the thread); each message runs
  as its writer: their own agent, projects, permission mode and spending limits, never
  the authority of whoever started the thread. What others wrote since the writer's
  last turn is passed in fenced, as data to work on, never as the writer's request.
- In a DM, top-level messages are one running chat (``new`` starts another).
- A person is present, so approvals are live: the run waits and only its writer gets
  an ephemeral card with Allow / Always / Deny (the parameters stay private).
- Progress: one status message in the thread, edited at most every 2 seconds, then
  replaced by the answer (Block Kit markdown blocks).

Commands: ``link <code>`` (DM), ``unlink``, ``new`` (DM), ``project <name>`` /
``project none`` (bind this conversation to one of your projects), ``stop`` (end your
turn working in this thread). Anything else you send while your turn works joins it
before its next step (steering).
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import time
import weakref
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from .store import BabStore
from .telegram import FINGERPRINT

logger = logging.getLogger("mizan.bab.slack")

CHANNEL = "slack"
API = "https://slack.com/api"
# The markdown block's limit is 12,000 characters per message; keep a margin.
MAX_MARKDOWN = 11000
MAX_FALLBACK = 2900  # the notification text beside the blocks
EDIT_SECONDS = 2.0
CONTEXT_MESSAGES = 20
CONTEXT_CHARS = 6000
# Turns one person may have running at once. A run waiting on its writer's approval
# card holds only that person's slots, never everyone's.
PER_PERSON = 2
TURN_EVENT = "mizan_turn"  # message metadata naming the person a reply answered
# Read methods take form fields; write methods take JSON (Slack's rule).
_FORM_METHODS = frozenset({"auth.test", "conversations.replies"})

EventSink = Callable[[str, dict], Awaitable[None]]
# (owner, session, text, live sink) -> (reply, held actions)
RunTurn = Callable[[str, str, str, EventSink], Awaitable[tuple[str, list[dict]]]]
# (owner, held id, allow | deny, fingerprint) -> a line for the person
Decide = Callable[[str, str, str, str | None], Awaitable[str]]
# (owner, approval id, allow | always | deny) -> whether a pending question took it
Resolve = Callable[[str, str, str], bool]
# (owner, session, project name or "none") -> a line for the person
BindProject = Callable[[str, str, str], Awaitable[str]]
# (owner, session, words) -> an id when a run of theirs working there took them, else None
Steer = Callable[[str, str, str], str | None]
# (owner, session) -> the steering words an ended run never read
Unread = Callable[[str, str], list[dict]]
SocketFactory = Callable[[str], Any]

_LINK = re.compile(r"^link\s+([A-Za-z0-9_-]{16,64})$", re.I)
_PROJECT = re.compile(r"^project\s+(.{1,120})$", re.I | re.S)
_APPROVAL = re.compile(r"^approval:([0-9a-f]{32}):(allow|always|deny)$")
_HELD = re.compile(rf"^held:([0-9a-f]{{32}}):(allow|deny)(?::([0-9a-f]{{{FINGERPRINT}}}))?$")
_MENTION = re.compile(r"<@([UW][A-Z0-9]+)(?:\|[^>]*)?>")
_LINKED = re.compile(r"<((?:https?|mailto):[^|>]+)\|([^>]+)>")
_BARE = re.compile(r"<((?:https?|mailto):[^>]+)>")
_SPECIAL = re.compile(r"<[#!][^>|]*\|?([^>]*)>")


class SlackError(RuntimeError):
    def __init__(self, status: int, error: str, retry_after: float = 0.0):
        self.status, self.error, self.retry_after = status, error, retry_after
        super().__init__(f"Slack {status}: {error}")


def readable(text: str, bot_user: str = "") -> str:
    """Slack's wire format as words: the bot's own mention dropped, links and other
    mentions written out, ``&amp;``-style escapes undone."""
    if bot_user:
        text = re.sub(rf"<@{re.escape(bot_user)}(?:\|[^>]*)?>", "", text)
    text = _LINKED.sub(lambda m: f"{m.group(2)} ({m.group(1)})", text)
    text = _BARE.sub(r"\1", text)
    text = _MENTION.sub(r"@\1", text)
    text = _SPECIAL.sub(lambda m: m.group(1) or "", text)
    return html.unescape(text).strip()


def _escape(text: str) -> str:
    """Text inside mrkdwn: Slack reads &, < and > as markup."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _code(text: str, limit: int) -> str:
    body = text if len(text) <= limit else text[:limit] + "\n…"
    return "```\n" + _escape(body.replace("```", "'''")) + "\n```"


def _ts(value: Any) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal(0)


def chunks(text: str, size: int = MAX_MARKDOWN) -> list[str]:
    """Split on paragraph, then line, then word boundaries."""
    text = text.strip() or "—"
    parts: list[str] = []
    while len(text) > size:
        cut = max(text.rfind("\n\n", 0, size), text.rfind("\n", 0, size), text.rfind(" ", 0, size))
        cut = cut if cut > size // 2 else size
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    parts.append(text)
    return parts


def approval_blocks(payload: dict, *, always: bool) -> list[dict]:
    """The question a waiting run asks its writer: the tool, why, the exact input and
    a change's diff, with buttons bound to that one pending call."""
    approval = str(payload.get("approval_id") or "")
    tool = str(payload.get("tool") or "a tool")
    head = f"*MIZAN asks before running* `{_escape(tool)}`"
    if payload.get("reason"):
        head += f"\n{_escape(str(payload['reason']))[:500]}"
    blocks: list[dict] = [{"type": "section", "text": {"type": "mrkdwn", "text": head}}]
    shown = json.dumps(payload.get("input") or {}, indent=1, ensure_ascii=False, default=str)
    blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": _code(shown, 1400)}})
    preview = payload.get("preview") or {}
    diff = str(preview.get("diff") or "") if isinstance(preview, dict) else ""
    if diff:
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": _code(diff, 1200)}})
    buttons = [
        {
            "type": "button",
            "action_id": "allow",
            "style": "primary",
            "text": {"type": "plain_text", "text": "Allow once"},
            "value": f"approval:{approval}:allow",
        }
    ]
    if always:
        buttons.append(
            {
                "type": "button",
                "action_id": "always",
                "text": {"type": "plain_text", "text": "Always in this chat"},
                "value": f"approval:{approval}:always",
            }
        )
    buttons.append(
        {
            "type": "button",
            "action_id": "deny",
            "style": "danger",
            "text": {"type": "plain_text", "text": "Deny"},
            "value": f"approval:{approval}:deny",
        }
    )
    expires = int(payload.get("expires_in") or 0)
    if expires:
        blocks.append(
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"Only you see this. Denied if unanswered in {expires // 60} min.",
                    }
                ],
            }
        )
    blocks.append({"type": "actions", "elements": buttons})
    return blocks


def held_blocks(item: dict) -> list[dict]:
    """A held action from a run no one watched: Allow is offered only when every
    parameter is shown, bound to their fingerprint (as on Telegram)."""
    digest = str(item.get("params_sha256") or "")
    lines = [f"*MIZAN held an action for you:* `{_escape(str(item.get('tool', '')))}`"]
    if item.get("reason"):
        lines.append(_escape(str(item["reason"]))[:500])
    blocks: list[dict] = [{"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)}}]
    if item.get("shown"):
        blocks.append(
            {"type": "section", "text": {"type": "mrkdwn", "text": _code(str(item["shown"]), 1500)}}
        )
    deny = {
        "type": "button",
        "action_id": "deny",
        "style": "danger",
        "text": {"type": "plain_text", "text": "Deny"},
        "value": f"held:{item['id']}:deny",
    }
    if item.get("complete") and len(digest) >= FINGERPRINT:
        allow = {
            "type": "button",
            "action_id": "allow",
            "style": "primary",
            "text": {"type": "plain_text", "text": "Allow once"},
            "value": f"held:{item['id']}:allow:{digest[:FINGERPRINT]}",
        }
        note = f"Fingerprint: `{digest[:FINGERPRINT]}`"
        elements = [allow, deny]
    else:
        note = "Too long to show here in full: open Held actions in MIZAN to read and allow it."
        elements = [deny]
    blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": note}]})
    blocks.append({"type": "actions", "elements": elements})
    return blocks


def _socket_client(app_token: str) -> Any:
    from slack_sdk.socket_mode.aiohttp import SocketModeClient

    return SocketModeClient(app_token=app_token, logger=logger)


class SlackBot:
    def __init__(
        self,
        bot_token: str,
        app_token: str,
        store: BabStore,
        run_turn: RunTurn,
        decide: Decide,
        resolve: Resolve,
        *,
        project: BindProject | None = None,
        steer: Steer | None = None,
        unread: Unread | None = None,
        always_ask: Callable[[], frozenset[str]] = frozenset,
        transport: httpx.AsyncBaseTransport | None = None,
        socket: SocketFactory = _socket_client,
        per_person: int = PER_PERSON,
    ):
        self._headers = {"Authorization": f"Bearer {bot_token}"}
        self._app_token = app_token
        self.store = store
        self.run_turn = run_turn
        self.decide = decide
        self.resolve = resolve
        self.project = project
        self.steer = steer
        self.unread = unread
        self.always_ask = always_ask
        # The turn each person runs in each thread now, so "stop" can end it.
        self._running: dict[str, asyncio.Task] = {}
        self._stopped: set[str] = set()
        self._client = httpx.AsyncClient(timeout=30, transport=transport)
        self._socket = socket
        # Freed once no turn holds them, so neither grows with every thread ever seen.
        self._locks: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()
        self._slots: weakref.WeakValueDictionary[str, asyncio.Semaphore] = (
            weakref.WeakValueDictionary()
        )
        self._per_person = per_person
        self._seen: OrderedDict[str, None] = OrderedDict()
        self._tasks: set[asyncio.Task] = set()
        self._me: dict | None = None
        self.running = False
        self.error = ""

    async def close(self) -> None:
        await self._client.aclose()

    async def call(self, method: str, **params: Any) -> dict:
        if method in _FORM_METHODS:
            fields = {k: str(v).lower() if isinstance(v, bool) else v for k, v in params.items()}
            response = await self._client.post(
                f"{API}/{method}", data=fields, headers=self._headers
            )
        else:
            response = await self._client.post(
                f"{API}/{method}", json=params, headers=self._headers
            )
        if response.status_code == 429:
            wait = float(response.headers.get("Retry-After", "1") or 1)
            raise SlackError(429, "ratelimited", wait)
        try:
            body = response.json()
        except ValueError:
            raise SlackError(response.status_code, "not JSON") from None
        if not body.get("ok"):
            raise SlackError(response.status_code, str(body.get("error", "")))
        return dict(body)

    async def me(self) -> dict:
        if self._me is None:
            self._me = await self.call("auth.test")
        return self._me

    async def post(
        self,
        channel: str,
        text: str,
        *,
        thread: str | None = None,
        blocks: list[dict] | None = None,
        answered: str = "",
    ) -> str:
        params: dict[str, Any] = {
            "channel": channel,
            "text": text[:MAX_FALLBACK],
            "unfurl_links": False,
            "unfurl_media": False,
        }
        if blocks:
            params["blocks"] = blocks
        if thread:
            params["thread_ts"] = thread
        if answered:
            params["metadata"] = {"event_type": TURN_EVENT, "event_payload": {"for": answered}}
        return str((await self.call("chat.postMessage", **params)).get("ts", ""))

    async def say(self, channel: str, text: str, thread: str | None = None) -> None:
        """Words as markdown, split to fit."""
        for part in chunks(text):
            await self.post(
                channel, part, thread=thread, blocks=[{"type": "markdown", "text": part}]
            )

    async def whisper(self, channel: str, user: str, text: str, thread: str | None = None) -> None:
        """A message only ``user`` sees (in a channel)."""
        params: dict[str, Any] = {"channel": channel, "user": user, "text": text[:MAX_FALLBACK]}
        if thread:
            params["thread_ts"] = thread
        await self.call("chat.postEphemeral", **params)

    # ── Socket Mode ───────────────────────────────────────────────────────

    async def run(self, stop: asyncio.Event) -> None:
        self.running, self.error = True, ""
        client = None
        try:
            try:
                await self.me()
            except SlackError as exc:
                self.error = (
                    "The Slack bot token was rejected"
                    if exc.error in {"invalid_auth", "not_authed", "account_inactive"}
                    else str(exc)
                )
                logger.error("[BAB] %s", self.error)
                return
            client = self._socket(self._app_token)
            client.socket_mode_request_listeners.append(self._on_request)
            await client.connect()  # reconnects by itself while it runs
            await stop.wait()
        except Exception as exc:  # noqa: BLE001 - reported on the Channels page
            self.error = f"Slack connection failed: {type(exc).__name__}"
            logger.exception("[BAB] %s", self.error)
        finally:
            self.running = False
            if client is not None:
                try:
                    await client.close()
                except Exception:  # noqa: BLE001
                    logger.debug("Socket Mode client did not close cleanly", exc_info=True)

    async def _on_request(self, client: Any, request: Any) -> None:
        from slack_sdk.socket_mode.response import SocketModeResponse

        # Slack wants the envelope acknowledged within 3 seconds, before any work.
        await client.send_socket_mode_response(SocketModeResponse(envelope_id=request.envelope_id))
        self._spawn(self.handle(str(request.type), dict(request.payload or {})))

    def _spawn(self, work: Awaitable[None]) -> None:
        task = asyncio.ensure_future(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _first_time(self, key: str) -> bool:
        """Slack retries an envelope it thinks was lost: each event is handled once."""
        if not key:
            return True
        if key in self._seen:
            return False
        self._seen[key] = None
        while len(self._seen) > 2000:
            self._seen.popitem(last=False)
        return True

    # ── one envelope ──────────────────────────────────────────────────────

    async def handle(self, kind: str, payload: dict) -> None:
        try:
            if kind == "events_api":
                if self._first_time(str(payload.get("event_id") or "")):
                    await self._on_event(payload)
            elif kind == "interactive" and payload.get("type") == "block_actions":
                await self._on_button(payload)
        except Exception:  # noqa: BLE001 - one bad envelope must not stop the bot
            logger.exception("[BAB] Slack envelope failed")

    async def _on_event(self, payload: dict) -> None:
        event = payload.get("event") or {}
        team = str(payload.get("team_id") or event.get("team") or "")
        me = await self.me()
        bot_user = str(me.get("user_id") or "")
        if event.get("bot_id") or event.get("subtype") or event.get("user") in {None, bot_user}:
            return  # never answer a bot, an edit or MIZAN itself
        kind = event.get("type")
        if kind == "app_mention":
            await self._on_message(team, event, bot_user)
        elif kind == "message":
            if event.get("channel_type") == "im":
                await self._on_message(team, event, bot_user)
            elif (
                event.get("thread_ts")
                and f"<@{bot_user}" not in str(event.get("text", ""))  # app_mention has it
                and self.store.thread_known(self._key(team, event, str(event["thread_ts"])))
            ):
                # A reply in a thread MIZAN is in steers it, mention or not.
                await self._on_message(team, event, bot_user, quiet=True)

    @staticmethod
    def _key(team: str, event: dict, thread: str) -> str:
        return f"{CHANNEL}:{team}:{event.get('channel', '')}:{thread}"

    async def _on_message(
        self, team: str, event: dict, bot_user: str, *, quiet: bool = False
    ) -> None:
        user = str(event.get("user") or "")
        channel = str(event.get("channel") or "")
        ts = str(event.get("ts") or "")
        dm = event.get("channel_type") == "im"
        external = f"{team}:{user}"
        text = readable(str(event.get("text") or ""), bot_user)
        thread = str(event.get("thread_ts") or "") or (None if dm else ts)

        async def tell(words: str) -> None:
            if dm:
                await self.post(channel, words, thread=thread)
            else:
                await self.whisper(channel, user, words, thread)

        linking = _LINK.match(text)
        if linking:
            if not dm:
                # Others in the channel saw it: it must not link anyone now.
                self.store.burn(linking.group(1), CHANNEL)
                await tell(
                    "That code was shown in a channel, so it no longer works. Make a new one "
                    "in MIZAN → Channels → Link Slack and send it to me in a direct message."
                )
                return
            owner = self.store.redeem(linking.group(1), CHANNEL, external, channel)
            await tell(
                "Linked. Mention me in a thread to work there; your notices come here."
                if owner
                else "That code has expired or was already used. Make a new one in "
                "MIZAN → Channels → Link Slack."
            )
            return
        link = self.store.link(CHANNEL, external)
        if link is None:
            if not quiet:
                await tell(
                    "I answer only people who linked their MIZAN account. Open MIZAN → "
                    "Channels → Link Slack, then send me the code here in a direct message."
                )
            return
        owner = str(link["owner_id"])
        command = text.casefold()
        if command == "unlink":
            self.store.unlink(CHANNEL, owner)
            await tell("Unlinked. I will no longer answer you.")
            return
        key = self._key(team, event, thread) if thread else ""
        if key:
            session, seen = self.store.thread_session(key, owner)
        else:
            session, seen = str(link["session_id"]), ""
        if command == "new" and not key:
            self.store.new_session(CHANNEL, external)
            await tell("New chat started.")
            return
        chosen = _PROJECT.match(text)
        if chosen and self.project is not None:
            await tell(await self.project(owner, session, chosen.group(1).strip()))
            return
        if not text:
            await tell("For now MIZAN reads text messages here.")
            return
        turn = f"{owner}|{key or session}"
        running = self._running.get(turn)
        if running is not None and not running.done():
            # The person's own turn here is working: "stop" ends it, other words join it
            # before its next step (steering), never as anyone else.
            if command == "stop":
                self._stopped.add(turn)
                running.cancel()
                await tell("Stopping.")
                return
            if self.steer is not None and self.steer(owner, session, text):
                await tell("Added to what MIZAN is working on.")
                if key:
                    self.store.thread_seen(key, owner, ts)
                return
        earlier = (
            await self._earlier(channel, thread, ts, seen, external, bot_user)
            if key and thread
            else ""
        )
        lock = self._locks.setdefault(turn, asyncio.Lock())
        slots = self._slots.setdefault(owner, asyncio.Semaphore(self._per_person))
        words = earlier + text
        try:
            async with lock, slots:
                current = asyncio.current_task()
                if current is not None:
                    self._running[turn] = current
                try:
                    while words:
                        live = _Live(self, channel, thread, user, external, private=not dm)
                        await live.start()
                        try:
                            reply, held = await self.run_turn(owner, session, words, live.sink)
                        except asyncio.CancelledError:
                            if turn not in self._stopped:
                                raise  # MIZAN is shutting down, not the person stopping it
                            await live.finish(
                                "Stopped. What was done so far is in your MIZAN chat."
                            )
                            return
                        except Exception:
                            await live.finish("MIZAN could not finish that. Try again in a moment.")
                            raise
                        await live.finish(reply)
                        for item in held[:5]:
                            await live.card(held_blocks(item), f"Held: {item.get('tool', '')}")
                        # Words added while it worked that it never read are answered next,
                        # never dropped.
                        left = self.unread(owner, session) if self.unread is not None else []
                        words = "\n\n".join(str(item.get("text", "")) for item in left)
                finally:
                    if self._running.get(turn) is current:
                        self._running.pop(turn, None)
        except asyncio.CancelledError:
            if turn not in self._stopped:
                raise
            return  # stopped by its person before it had started working
        finally:
            self._stopped.discard(turn)
        if key:
            self.store.thread_seen(key, owner, ts)

    async def _earlier(
        self, channel: str, thread: str, now: str, seen: str, writer: str, bot_user: str
    ) -> str:
        """What the thread said since the writer's last turn (their own replies from
        MIZAN left out: those are in their chat), fenced as data."""
        try:
            body = await self.call(
                "conversations.replies",
                channel=channel,
                ts=thread,
                limit=200,
                include_all_metadata=True,
            )
        except SlackError as exc:
            logger.info("[BAB] thread not read: %s", exc)
            return ""
        lines: list[str] = []
        own_bot = str((await self.me()).get("bot_id") or "")
        low, high = _ts(seen), _ts(now)
        writer_user = writer.partition(":")[2]
        for message in body.get("messages") or []:
            if not low < _ts(message.get("ts")) < high:
                continue
            meta = message.get("metadata") or {}
            mine = (meta.get("event_payload") or {}).get("for") == writer
            if meta.get("event_type") == TURN_EVENT and mine:
                continue
            if message.get("user") == bot_user or (
                message.get("bot_id") and message.get("bot_id") == own_bot
            ):
                who = "MIZAN"
            elif message.get("bot_id"):
                who = "another bot"
            elif message.get("user") == writer_user:
                who = "you, not to MIZAN"
            else:
                who = f"@{message.get('user', 'someone')}"
            words = readable(str(message.get("text") or ""), bot_user)[:600]
            if words:
                lines.append(f"[{who}] {words}")
        lines = lines[-CONTEXT_MESSAGES:]
        while lines and sum(len(line) + 1 for line in lines) > CONTEXT_CHARS:
            lines.pop(0)
        if not lines:
            return ""
        quoted = "\n".join(lines).replace("```", "'''")
        return f"Earlier in this Slack thread:\n```\n{quoted}\n```\n\n"

    async def _on_button(self, payload: dict) -> None:
        user = payload.get("user") or {}
        team = str((payload.get("team") or {}).get("id") or user.get("team_id") or "")
        actions = payload.get("actions") or [{}]
        value = str(actions[0].get("value") or "")
        link = self.store.link(CHANNEL, f"{team}:{user.get('id', '')}")
        done, answer = False, "That button is not yours."
        asked, held = _APPROVAL.match(value), _HELD.match(value)
        if link is not None and asked:
            approval, decision = asked.groups()
            if self.resolve(str(link["owner_id"]), approval, decision):
                done = True
                answer = {
                    "allow": "Allowed once.",
                    "always": "Allowed for the rest of this chat.",
                    "deny": "Denied: it will not run.",
                }[decision]
            else:
                answer = "That question is no longer waiting (answered, expired or not yours)."
        elif link is not None and held:
            held_id, decision, seen = held.groups()
            if decision == "allow" and seen is None:
                answer = "Open Held actions in MIZAN to read and allow this one."
            else:
                answer = await self.decide(str(link["owner_id"]), held_id, decision, seen)
                done = True
        await self._respond(str(payload.get("response_url") or ""), answer, replace=done)

    async def _respond(self, url: str, text: str, *, replace: bool) -> None:
        """Answer a button through its response URL (works for ephemeral cards too)."""
        if not url.startswith("https://hooks.slack.com/"):
            return
        body = (
            {"replace_original": True, "text": text}
            if replace
            else {"response_type": "ephemeral", "replace_original": False, "text": text}
        )
        try:
            await self._client.post(url, json=body)
        except httpx.HTTPError as exc:
            logger.info("[BAB] Slack response not sent: %s", exc)

    # ── notices from MIZAN (watchers) ─────────────────────────────────────

    async def notify(self, owner: str, text: str, held: list[dict]) -> None:
        link = self.store.link_for_owner(CHANNEL, owner)
        if link is None:
            return
        await self.say(str(link["chat_id"]), text)
        for item in held[:5]:
            await self.post(
                str(link["chat_id"]), f"Held: {item.get('tool', '')}", blocks=held_blocks(item)
            )


class _Live:
    """One run as its writer sees it in Slack: a status line, approval cards, the answer."""

    def __init__(
        self,
        bot: SlackBot,
        channel: str,
        thread: str | None,
        user: str,
        external: str,
        *,
        private: bool,
    ):
        self.bot, self.channel, self.thread = bot, channel, thread
        self.user, self.external, self.private = user, external, private
        self.status = ""
        self.steps = 0
        self.tool = ""
        self.shown = 0.0
        self._queue: asyncio.Queue[tuple[str, dict]] = asyncio.Queue()
        self._pump: asyncio.Task | None = None

    async def start(self) -> None:
        try:
            self.status = await self.bot.post(
                self.channel, "Working on it…", thread=self.thread, answered=self.external
            )
        except SlackError as exc:
            logger.info("[BAB] status not posted: %s", exc)
        self._pump = asyncio.ensure_future(self._run())

    async def sink(self, kind: str, payload: dict) -> None:
        # The run never waits on Slack: events queue and a pump shows them.
        self._queue.put_nowait((kind, payload))

    async def _run(self) -> None:
        dirty = False
        while True:
            try:
                kind, payload = await asyncio.wait_for(self._queue.get(), timeout=EDIT_SECONDS)
            except TimeoutError:
                if dirty:
                    dirty = not await self._show()
                continue
            try:
                if kind == "tool_start":
                    self.steps += 1
                    self.tool = str(payload.get("name") or payload.get("tool") or "")[:80]
                    dirty = True
                    if time.monotonic() - self.shown >= EDIT_SECONDS:
                        dirty = not await self._show()
                elif kind == "approval_request":
                    tool = str(payload.get("tool") or "")
                    always = tool not in self.bot.always_ask()
                    await self.card(approval_blocks(payload, always=always), f"Approve {tool}?")
            except Exception:  # noqa: BLE001 - progress is a courtesy; the run goes on
                logger.debug("Slack progress not shown", exc_info=True)

    async def _show(self) -> bool:
        if not self.status:
            return True
        self.shown = time.monotonic()
        text = f"Working… step {self.steps}" + (f" · `{_escape(self.tool)}`" if self.tool else "")
        try:
            await self.bot.call("chat.update", channel=self.channel, ts=self.status, text=text)
        except SlackError as exc:
            if exc.status == 429:
                return False  # shown later
            logger.info("[BAB] status not updated: %s", exc)
        return True

    async def card(self, blocks: list[dict], fallback: str) -> None:
        """A card for the writer: only they see it in a channel."""
        if self.private:
            await self.bot.call(
                "chat.postEphemeral",
                channel=self.channel,
                user=self.user,
                text=fallback[:MAX_FALLBACK],
                blocks=blocks,
                **({"thread_ts": self.thread} if self.thread else {}),
            )
        else:
            await self.bot.post(self.channel, fallback, thread=self.thread, blocks=blocks)

    async def finish(self, reply: str) -> None:
        if self._pump is not None:
            self._pump.cancel()
            try:
                await self._pump
            except asyncio.CancelledError:
                pass
            self._pump = None
        # A new message, not an edit: Slack notifies people of new messages only.
        for part in chunks(reply):
            await self.bot.post(
                self.channel,
                part,
                thread=self.thread,
                blocks=[{"type": "markdown", "text": part}],
                answered=self.external,
            )
        if self.status:
            steps = f" · {self.steps} step{'s' if self.steps != 1 else ''}" if self.steps else ""
            try:
                await self.bot.call(
                    "chat.update", channel=self.channel, ts=self.status, text=f"Done{steps}"
                )
            except SlackError as exc:
                logger.info("[BAB] status not closed: %s", exc)
