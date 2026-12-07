"""I'ada (إعادة, sending again): one of a person's recorded runs (Katib) sent again
through the current harness, with no side effects (``docs/oversight.md``, Rerun).

The run's request goes to the agent as it is now. Its model calls are real and charged
through Iqtisad like any other, but no tool runs: every tool call is answered from the
run's record by (tool, SHA-256 of the parameters), each recorded result once, and a call
the record does not hold is refused and never reaches the tool (``siyaq.bind_rerun``;
the gate in ``BaseAgent._execute_tool_safe`` is the one every path takes: Tadbir's
recipes, the model's loop, sub-agents and connectors). The rerun is an evaluation
(``stateless.evaluation()``): no Sakk receipt, no learning write, no Katib record of its
own and no Standup entry.

A rerun sees each result as the record kept it: Satr-covered and cut at Katib's
``FIELD_CHARS``, so a long result the record cut can change what the harness does next.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from agents import siyaq

logger = logging.getLogger("mizan.iada")

HISTORY = 50  # the chat messages before the run that the rerun is given


def sequence(steps: list[dict]) -> list[dict]:
    """A run's own tool calls in order: the top level only (a sub-agent's calls belong to
    its report) and no ``read_result`` (it reads kept results, not the world)."""
    return [
        {
            "tool": str(step.get("tool") or ""),
            "params_sha256": str(step.get("params_sha256") or ""),
            "ok": bool(step.get("ok")),
        }
        for step in steps
        if step.get("kind", "tool") == "tool"
        and not step.get("nested")
        and step.get("tool") != siyaq.TOOL
    ]


def diverged(before: list[dict], after: list[dict]) -> int | None:
    """The first call (0-based) where the rerun did something other than the run did,
    or stopped sooner or went on longer; None when the two did the same calls."""
    for index, (was, now) in enumerate(zip(before, after, strict=False)):
        if (was.get("tool"), was.get("params_sha256")) != (now.get("tool"), now.get("params_sha256")):  # fmt: skip
            return index
    return None if len(before) == len(after) else min(len(before), len(after))


def _when(value: Any) -> float | None:
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except (TypeError, ValueError):
        return None


def history(messages: list[dict], started: float, request: str = "") -> list[dict]:
    """The chat as it stood when the run started: the messages before it, without the
    run's own request (saved just before the run began), the latest ``HISTORY``. Only
    a last message that is the request is dropped: an earlier unanswered one is part
    of the chat."""
    earlier = [
        message
        for message in messages
        if message.get("role") in {"user", "assistant"}
        and str(message.get("content") or "").strip()
        and (_when(message.get("created_at")) or float("inf")) < started
    ]
    # The record keeps the request Satr-covered and cut, so the message is compared as
    # the record would keep it.
    from security import katib

    if (
        earlier
        and earlier[-1].get("role") == "user"
        and katib.as_recorded(earlier[-1].get("content")).strip() == (request or "").strip()
    ):
        earlier = earlier[:-1]
    return [{"role": m["role"], "content": m["content"]} for m in earlier[-HISTORY:]]


def _usage(result: dict) -> dict:
    found = result.get("usage")
    usage: dict = found if isinstance(found, dict) else {}
    lisan: dict = usage["lisan"] if isinstance(usage.get("lisan"), dict) else {}
    return {
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "cost_usd": usage.get("cost_usd"),
        "model_calls": len(usage.get("calls") or []),
        "family": lisan.get("family"),
    }


async def rerun(agent: Any, record: dict, context: dict, seconds: float) -> dict:
    """Send ``record`` (``katib.rerunnable``) again through ``agent`` within ``seconds``
    and compare: the run as recorded, the rerun with each call served or refused, the
    first call where they part, and how many calls were served and refused."""
    from agents.provider_limits import run_clock
    from memory import stateless

    result: dict = {}
    status, error = "complete", ""
    with stateless.evaluation(), siyaq.bind_rerun(record.get("steps") or []) as log:
        try:
            async with asyncio.timeout(seconds), run_clock(seconds):
                result = await agent.execute(record["request"], context)
        except TimeoutError:
            status = "timed_out"
        except Exception as exc:  # noqa: BLE001 - the rerun reports it, the route answers
            logger.warning("Rerun of %s raised", record.get("run"), exc_info=True)
            status, error = "raised", type(exc).__name__
    if status == "complete" and isinstance(result, dict) and not result.get("success", True):
        status, error = "failed", str(result.get("error") or result.get("error_code") or "")
    answer = str(result.get("result") or "") if status == "complete" else ""
    before = sequence(record.get("steps") or [])
    calls = [call for call in log if not call.get("nested")]
    after = [
        {
            "tool": call["tool"],
            "params_sha256": call["params_sha256"],
            "ok": call["ok"],
            "served": call["served"],
        }
        for call in calls
    ]
    return {
        "run": record.get("run"),
        "request": record.get("request"),
        "before": {
            "status": record.get("status"),
            "answer": record.get("answer", ""),
            "tools": before,
        },
        "after": {
            "status": status,
            "answer": answer,
            **({"error": error[:500]} if error else {}),
            "tools": after,
            "usage": _usage(result if isinstance(result, dict) else {}),
        },
        "diverged_at": diverged(before, after),
        "served": sum(1 for call in log if call["served"]),
        "unrecorded": sum(1 for call in log if not call["served"]),
    }
