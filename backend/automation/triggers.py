"""
Event Triggers
===============

Webhook receivers and event-driven automation.

A trigger runs its task template for its owner, the person who made it. A
trigger with a secret accepts a call only when the raw body is signed with it
(``automation.webhooks``); :meth:`TriggerManager.accept` checks that before the
body is parsed, so there is no way to run a trigger that skips the check. A
trigger without a secret is refused on the public route and runs only for a
caller who already holds an administrator's credential, as before.
"""

import json
import logging
import re
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from automation import webhooks

if TYPE_CHECKING:
    from automation.store import AutomationStore

logger = logging.getLogger("mizan.triggers")

_PLACEHOLDER = re.compile(r"\{([^{}\n]+)\}")

NO_OWNER_NOTE = (
    "Switched off: this webhook was made before webhooks had owners, so MIZAN does not know "
    "whom it runs for. An administrator who saves it again becomes its owner."
)
UNREADABLE_NOTE = (
    "Switched off: its signing secret cannot be decrypted (connectors.key or "
    "MIZAN_CONNECTORS_KEY changed?). Restore the old key, or make the webhook again."
)


class WebhookRefused(Exception):
    """A call a trigger will not run, with the HTTP status to answer and a safe reason."""

    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


@dataclass
class WebhookTrigger:
    """A webhook trigger configuration"""

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = ""
    task_template: str = ""  # Task to execute when triggered
    agent_id: str | None = None
    owner_id: str | None = None  # whom it runs for; None only for rows older than owners
    enabled: bool = True
    note: str | None = None  # why it is switched off, when MIZAN switched it off
    signed: bool = False  # calls must carry an HMAC-SHA256 of the body
    secret: str | None = field(default=None, repr=False)  # never logged, listed or returned
    sealed: str = field(default="", repr=False)  # a stored secret no key opens, kept as read
    last_triggered: str | None = None
    trigger_count: int = 0
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    @property
    def path(self) -> str:
        """Where a caller sends this webhook: the public route when calls are signed,
        else the route that takes an administrator's credential."""
        if self.signed:
            return f"/api/public/webhooks/{self.id}"
        return f"/api/automation/webhooks/{self.id}/trigger"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "path": self.path,
            "task_template": self.task_template,
            "agent_id": self.agent_id,
            "owner_id": self.owner_id,
            "enabled": self.enabled,
            "note": self.note,
            "signed": self.signed,
            "secret": webhooks.MASK if self.signed else None,
            "last_triggered": self.last_triggered,
            "trigger_count": self.trigger_count,
            "created_at": self.created_at,
        }

    def row(self) -> dict:
        """What the store keeps, with the secret (the store seals it)."""
        data = self.to_dict()
        data.pop("path")
        data["secret"], data["sealed"] = self.secret, self.sealed
        return data


class TriggerManager:
    """Manages webhook and event triggers. The executor is called as
    ``executor(task, agent_id, owner_id)`` and binds the owner's gates."""

    def __init__(self):
        self.webhooks: dict[str, WebhookTrigger] = {}
        self._executor: Callable | None = None
        self.store: AutomationStore | None = None

    def set_executor(self, executor: Callable):
        self._executor = executor

    def load(self, store: "AutomationStore") -> int:
        """Keep triggers in ``store`` from now on, and take back the ones it holds.
        A trigger without an owner, or whose secret no key opens, comes back off."""
        self.store = store
        unsigned = 0
        for row in store.triggers():
            trigger = WebhookTrigger(
                id=row["id"],
                name=row["name"],
                task_template=row["task_template"],
                agent_id=row.get("agent_id"),
                owner_id=row.get("owner_id") or None,
                enabled=bool(row["enabled"]),
                note=row.get("note"),
                signed=bool(row["signed"]),
                secret=row.get("secret"),
                sealed=str(row.get("sealed") or ""),
                last_triggered=row.get("last_triggered"),
                trigger_count=int(row.get("trigger_count") or 0),
                created_at=row["created_at"],
            )
            note = None
            if trigger.owner_id is None:
                note = NO_OWNER_NOTE
            elif trigger.signed and not trigger.secret:
                note = UNREADABLE_NOTE
            if note is not None and (trigger.enabled or trigger.note != note):
                trigger.enabled, trigger.note = False, note
                logger.warning(
                    "[TRIGGER] Webhook %s (%s) loaded switched off: %s",
                    trigger.id,
                    trigger.name,
                    "no owner" if note == NO_OWNER_NOTE else "secret unreadable",
                )
                self._persist(trigger)
            unsigned += not trigger.signed
            self.webhooks[trigger.id] = trigger
        if unsigned:
            logger.warning(
                "[TRIGGER] %d webhooks have no secret: they run only with an "
                "administrator's credential; give them a secret to call them from outside",
                unsigned,
            )
        return len(self.webhooks)

    def _persist(self, trigger: WebhookTrigger) -> None:
        if self.store is not None:
            self.store.save_trigger(trigger.row())

    async def register_webhook(
        self,
        name: str,
        task_template: str,
        agent_id: str | None = None,
        secret: str | None = None,
        *,
        owner_id: str,
    ) -> WebhookTrigger:
        """Register a new webhook trigger, run for ``owner_id``"""
        if not owner_id:
            raise ValueError("A webhook trigger needs an owner")
        webhook = WebhookTrigger(
            name=name,
            task_template=task_template,
            agent_id=agent_id,
            owner_id=owner_id,
            signed=bool(secret),
            secret=secret or None,
        )
        self.webhooks[webhook.id] = webhook
        self._persist(webhook)
        if webhook.signed:
            logger.info(f"[TRIGGER] Webhook registered: {name} at {webhook.path} (signed)")
        else:
            logger.warning(
                "[TRIGGER] Webhook %s (%s) has no secret: it runs only with an "
                "administrator's credential and is refused on the public route",
                webhook.id,
                name,
            )
        return webhook

    def get(self, webhook_id: str) -> WebhookTrigger | None:
        return self.webhooks.get(webhook_id)

    def update(self, webhook_id: str, **changes) -> WebhookTrigger | None:
        """Change a trigger's name, template, agent, owner or enabled state."""
        trigger = self.webhooks.get(webhook_id)
        if trigger is None:
            return None
        for name in ("name", "task_template", "agent_id", "owner_id", "enabled"):
            if name in changes and changes[name] is not None:
                setattr(trigger, name, changes[name])
        if trigger.owner_id is None or (trigger.signed and not trigger.secret):
            trigger.enabled = False  # never runs for no one, nor unchecked
        elif trigger.note == NO_OWNER_NOTE:
            trigger.note = None
        self._persist(trigger)
        return trigger

    def remove(self, webhook_id: str) -> bool:
        if self.webhooks.pop(webhook_id, None) is None:
            return False
        if self.store is not None:
            self.store.delete_trigger(webhook_id)
        return True

    def accept(
        self, webhook_id: str, body: bytes, headers: Mapping[str, str], *, public: bool
    ) -> tuple[WebhookTrigger, dict]:
        """The trigger this call may run and its JSON payload, or :class:`WebhookRefused`.

        ``public`` is a call with no MIZAN credential: it is accepted only for a
        trigger with a secret. Every call to a trigger with a secret must be
        signed. The signature is checked on the raw bytes before they are parsed.
        """
        trigger = self.webhooks.get(webhook_id)
        if trigger is None or (public and not trigger.signed):
            # The same answer as a bad signature: a public caller cannot probe for ids.
            if public:
                raise WebhookRefused(401, "Unknown webhook, or not signed with its secret")
            raise WebhookRefused(404, "Webhook not found")
        if trigger.signed:
            reason = webhooks.check(trigger.secret, body, headers)
            if reason is not None:
                logger.warning(
                    "[TRIGGER] Refused a call to webhook %s (%s): %s",
                    trigger.id,
                    trigger.name,
                    reason,
                )
                raise WebhookRefused(401, "Unknown webhook, or not signed with its secret")
        if not trigger.enabled or not trigger.owner_id:
            raise WebhookRefused(409, trigger.note or "This webhook is paused")
        if not body.strip():
            return trigger, {}
        try:
            payload: Any = json.loads(body)
        except (UnicodeDecodeError, ValueError):
            raise WebhookRefused(400, "Send the payload as a JSON object") from None
        if not isinstance(payload, dict):
            raise WebhookRefused(400, "Send the payload as a JSON object")
        return trigger, payload

    def task_for(self, trigger: WebhookTrigger, payload: dict) -> str:
        """The trigger's template with ``{key}`` filled from the payload's top level.

        The template is the owner's request; every value put into it is someone
        else's text, so each goes in fenced as outside data (Amanah). The run then
        treats it as pasted material: an instruction in it taints the run (a change
        the model chooses is held for the owner) and never maps to an action. One
        pass, so a value cannot add a placeholder of its own."""
        from tadbir import amanah

        def value(match: re.Match[str]) -> str:
            key = match.group(1)
            if key not in payload:
                return match.group(0)
            return str(amanah.fence(str(payload[key]), "webhook payload"))

        return _PLACEHOLDER.sub(value, trigger.task_template)

    async def fire(self, trigger: WebhookTrigger, payload: dict) -> dict:
        """Run an accepted call for the trigger's owner."""
        task = self.task_for(trigger, payload)
        trigger.last_triggered = datetime.now(UTC).isoformat()
        trigger.trigger_count += 1
        self._persist(trigger)

        if self._executor:
            try:
                result = await self._executor(task, trigger.agent_id, trigger.owner_id)
                return {"success": True, "result": str(result)[:500]}
            except Exception as e:
                logger.error("[TRIGGER] Webhook %s run failed: %s", trigger.id, e)
                return {"error": str(e)}

        return {"error": "No executor configured"}

    def list_webhooks(self) -> list[dict]:
        return [w.to_dict() for w in self.webhooks.values()]
