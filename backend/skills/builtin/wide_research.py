"""The ``wide_research`` tool: the lead proposes a table, the person starts it.

For a request that wants the same few facts about many items ("the founders, funding
and pricing of these 40 companies"), the lead calls ``wide_research`` with the
request, the items and the columns. MIZAN checks them (``wide/plan.py``), prices the
run and keeps it as *proposed* in the person's own store, bound to this chat. Nothing
runs: the person sees the items, the columns and the estimate on the card or at
``/research/wide`` and presses Start. Found through ``mizan_discover_tools``; open to
every signed-in person (it acts only on their own store). It is not a read: it writes
to that store and leads to paid work, so it asks per the chat's permission mode, is
held when no one is there, and asks after an Amanah finding; a helper never calls it.
"""

from __future__ import annotations

import asyncio
from typing import Any

from security.auth import current_user_id, request_has_role
from wide.plan import TYPES

from ..base import SkillBase, SkillManifest

_METHODS = {"wide_research": "wide_research"}


def allows_user_wide_tool(tool_name: str, registry, *, native_tools: dict | None = None) -> bool:
    """The shipped tool is open to every signed-in person (their own runs)."""
    method_name = _METHODS.get(tool_name)
    if registry is None or method_name is None or tool_name in (native_tools or {}):
        return False
    skill = registry.get_skill("wide_research")
    if type(skill) is not WideResearchSkill:
        return False
    actual = registry.get_all_tools().get(tool_name)
    return (
        actual is not None
        and getattr(actual, "__self__", None) is skill
        and getattr(actual, "__func__", None) is getattr(WideResearchSkill, method_name)
    )


def _own(text: str) -> str:
    """The person's own words of a message: outside text Amanah fenced into it (a page,
    a payload, an item a search found) is not theirs."""
    from tadbir import amanah

    for region in amanah.pasted(text):
        if region.startswith("<<untrusted "):
            text = text.replace(region, " ")
    return text


def _persons_words() -> tuple[str, str]:
    """(this request's message, every word the person wrote in this chat): their own
    messages and answers to MIZAN's questions, never MIZAN's, a tool's or a page's
    words. Empty when no request of the person's is bound, and inside a helper, whose
    task is another agent's brief."""
    from agents.base import in_sub_agent
    from tadbir import tabayyun

    inquiry = tabayyun.current()
    if inquiry is None or in_sub_agent():
        return "", ""
    said = [
        _own(str(turn.get("content") or ""))
        for turn in inquiry.history
        if isinstance(turn, dict) and turn.get("role") == "user"
    ]
    task = _own(inquiry.task)
    return task, "\n".join([*said, task, *map(_own, inquiry.answers)])


class WideResearchSkill(SkillBase):
    manifest = SkillManifest(
        name="wide_research",
        version="1.0.0",
        description="Propose a table researched one item at a time; the person starts it.",
        permissions=["research:propose"],
        tags=["research", "table", "wide"],
    )

    def __init__(self, config: dict | None = None):
        super().__init__(config)
        self._tools = {name: getattr(self, method) for name, method in _METHODS.items()}

    async def execute(self, params: dict, context: dict | None = None) -> dict:
        data = dict(params)
        tool = self._tools.get(str(data.pop("tool", "wide_research")))
        if tool is None:
            return {"error": "Unknown wide research tool"}
        result: dict = await tool(data)
        return result

    async def wide_research(self, params: dict) -> dict:
        """Check, price and keep the proposal; it runs only when the person presses Start."""
        from agents.base import in_sub_agent
        from wide import plan, store
        from wide import run as wide_run
        from workspace.context import current_chat_session

        owner = current_user_id() or ""
        if not owner:
            return {"error": "Authentication required"}
        if in_sub_agent():
            # A helper reads pages: a run started from one would be a page's choice.
            return {"error": "A helper cannot propose a wide research run: only the "
                    "person's own chat can"}  # fmt: skip
        request = str(params.get("request") or "").strip()[: store.REQUEST_CAP]
        if not request:
            return {"error": "Give the person's request in request"}
        asked, words = _persons_words()
        given = params.get("items")
        if isinstance(given, list) and given:
            raw = [
                {"name": str(name), "context": ""} for name in given if isinstance(name, str | int)
            ]
        else:
            raw = plan.items_from_text(asked or request)
        # An item is the person's only where their own words name it; any other (one a
        # search found, one the lead added) is outside text, and the card says so.
        for entry in raw:
            entry["origin"] = "person" if plan.named_in(entry["name"], words) else "found"
        items, dropped = plan.clean_items(raw)
        if not items:
            return {
                "error": f"Name the items (up to {plan.max_items()}) in items, or search for "
                "them first and pass what you found"
            }
        try:
            columns = plan.check_columns(params.get("columns"))
        except plan.Invalid as exc:
            return {"error": str(exc)}
        # The model a queued run will use is not known here: the cost of one row is
        # the average over every model this server has learned it for.
        model = ""
        try:
            estimate = await asyncio.to_thread(
                wide_run.price, owner, admin=request_has_role("admin"), count=len(items),
                model=model,
            )  # fmt: skip
        except wide_run.Unavailable:
            return {"error": "MIZAN cannot read its spending ledger now: try again later"}
        made = await asyncio.to_thread(
            lambda: store.create(
                owner, chat_id=current_chat_session(), request=request, items=items,
                columns=columns, model=model, estimate=estimate, cap=estimate["cap_usd"],
            )
        )  # fmt: skip
        said = (
            f"Proposed: {len(items)} items × {len(columns)} columns, about "
            f"${estimate['estimate_usd']:.2f}."
        )
        if estimate["refused"]:
            said += " That is more than the money left, so it cannot start as it is."
        found = sum(1 for item in items if item["origin"] == "found")
        if found:
            said += (
                f" {found} of the items {'was' if found == 1 else 'were'} not named by the "
                "person: the card marks them, to check before Start."
            )
        return {
            "run_id": made["id"],
            "state": made["state"],
            "items": len(items),
            "found": found,
            "dropped": dropped,
            "columns": columns,
            "estimate": estimate,
            "page": f"/research/wide?run={made['id']}",
            "message": said + " Nothing runs until the person checks the items and "
            "columns and presses Start on the card or the Wide research page.",
        }

    def get_tool_schemas(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "wide_research",
                "description": (
                    "Propose a table: the same few facts about each of many items (up to "
                    "100), each item researched on the web by its own read-only helper, "
                    "every cell with its link and quoted sentence. Use it when the person "
                    "asks for the same facts about a list of things (companies, products, "
                    "papers). It only proposes: the person confirms the items, columns and "
                    "cost and presses Start."
                ),
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "request": {
                            "type": "string",
                            "description": "The person's request, in their words.",
                        },
                        "items": {
                            "type": "array",
                            "items": {"type": "string"},
                            "maxItems": 100,
                            "description": "The items, one row each (read from the request "
                            "when left out).",
                        },
                        "columns": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 12,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "name": {"type": "string", "maxLength": 60},
                                    "type": {"type": "string", "enum": list(TYPES)},
                                    "description": {"type": "string", "maxLength": 200},
                                },
                                "required": ["name", "type"],
                            },
                            "description": "What to find for each item.",
                        },
                    },
                    "required": ["request", "columns"],
                },
            }
        ]
