"""Model-transparency + cost helpers for the chat workstream.

Builds the per-assistant-message ``usage`` block that is:
  1. included in the ``chat_complete`` WS payload,
  2. persisted in ``agent_messages.metadata.usage`` via ``memory.save_message``,
  3. served back through ``GET /api/chat/{session_id}`` (metadata column),
  4. rendered by the frontend (``MessageMeta`` component).

Cost rule (highest priority first):
  provider-reported ``usage.cost`` (authoritative) ->
  estimate from ``backend/api/prices.py`` (flagged ``cost_estimated: True``,
  frontend MUST render with "~" prefix) ->
  no cost (cost display off, never a fabricated number).
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable
from typing import Any

from api.prices import estimate_cost

logger = logging.getLogger("mizan.usage")


def extract_llm_meta(llm_response: Any) -> dict:
    """Extract observed model + usage from a provider ``LLMResponse``.

    Uses the OBSERVED model string from the provider's response metadata —
    never the requested/configured model name. Missing values are simply
    absent from the returned dict (never invented).
    """
    if llm_response is None:
        return {}
    meta: dict[str, Any] = {}
    model = getattr(llm_response, "model", None)
    if model:
        meta["model"] = str(model)
    usage = getattr(llm_response, "usage", None) or {}
    if isinstance(usage, dict):
        # Normalized keys first ("input"/"output"), then provider-native
        # variants ("prompt_tokens"/"completion_tokens",
        # "input_tokens"/"output_tokens") — never invent, just read.
        inp = usage.get("input")
        if inp is None:
            inp = usage.get("prompt_tokens", usage.get("input_tokens"))
        out = usage.get("output")
        if out is None:
            out = usage.get("completion_tokens", usage.get("output_tokens"))
        if inp is not None:
            meta["input_tokens"] = inp
        if out is not None:
            meta["output_tokens"] = out
        # Preserve Mizan's bounded gate/advisory metadata for audit and UI display.
        if isinstance(usage.get("mizan"), dict):
            meta["mizan"] = usage["mizan"]
        for key in ("owned_status", "owned_reason", "proposal_id"):
            if isinstance(usage.get(key), (str, int)):
                meta[key] = usage[key]
        if isinstance(usage.get("owned_prompt"), dict):
            meta["owned_prompt"] = usage["owned_prompt"]
        checkpoint = usage.get("owned_checkpoint")
        if isinstance(checkpoint, dict) and checkpoint.get("source") in {"registry", "environment"}:
            digest = checkpoint.get("sha256")
            if isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest):
                meta["owned_checkpoint"] = {"source": checkpoint["source"], "sha256": digest}
                generation = checkpoint.get("generation")
                if type(generation) is int and generation >= 0:
                    meta["owned_checkpoint"]["generation"] = generation
        for key in ("reasoning_tokens", "visible_output_tokens", "cache_read", "cache_creation"):
            value = usage.get(key)
            if type(value) is int and value >= 0:
                meta[key] = value
        if usage.get("reasoning_observed") is True:
            meta["reasoning_observed"] = True
        # Authoritative provider-reported cost, if the provider sends one.
        if usage.get("cost") is not None:
            meta["provider_cost"] = usage.get("cost")
    stop_reason = getattr(llm_response, "stop_reason", None)
    if stop_reason:
        meta["finish_reason"] = str(stop_reason)
    return meta


def build_usage_block(
    llm_call: dict | None,
    *,
    provider_usage_chunk: dict | None = None,
) -> dict:
    """Build the persisted/rendered ``usage`` block for one assistant message.

    ``llm_call`` is the agent's recorded ``{"model", "usage", "latency_ms"}``
    dict (see ``BaseAgent._record_llm_call``); ``provider_usage_chunk`` is an
    optional byte-for-byte forwarded raw usage chunk from the stream.
    """
    block: dict[str, Any] = {}
    if llm_call:
        meta = extract_llm_meta(llm_call.get("response"))
        block.update(meta)
        latency = llm_call.get("latency_ms")
        if latency is not None:
            block["latency_ms"] = latency
    if provider_usage_chunk:
        block["raw"] = provider_usage_chunk

    # Cost: provider-reported first (authoritative), else estimate.
    if block.get("provider_cost") is not None:
        block["cost_usd"] = block.pop("provider_cost")
        block["cost_estimated"] = False
    elif block.get("model") and (
        block.get("input_tokens") is not None or block.get("output_tokens") is not None
    ):
        est = estimate_cost(
            block["model"],
            int(block.get("input_tokens") or 0),
            int(block.get("output_tokens") or 0),
        )
        if est is not None:
            block["cost_usd"] = est
            block["cost_estimated"] = True
    return block


def build_usage_summary(calls: list[dict]) -> dict:
    """Preserve every observed call, summing only reported values."""
    blocks = [build_usage_block(call) for call in calls]
    if not blocks:
        return {}
    summary = dict(blocks[-1])
    for field in (
        "input_tokens",
        "output_tokens",
        "reasoning_tokens",
        "visible_output_tokens",
        # Anthropic's input_tokens leaves the cached prompt out: its reads and writes are
        # summed too, so an answer's "in" count is every call's, not the last call's (#127).
        "cache_read",
        "cache_creation",
        "latency_ms",
        "cost_usd",
    ):
        reported = [block[field] for block in blocks if field in block]
        if reported:
            summary[field] = sum(reported)
    summary["calls"] = blocks
    context = context_of(blocks)
    if context:
        summary["context"] = context
    if any(block.get("reasoning_observed") for block in blocks):
        summary["reasoning_observed"] = True
    if any(block.get("cost_estimated") for block in blocks):
        summary["cost_estimated"] = True
    if any("cost_usd" not in block for block in blocks):
        summary.pop("cost_usd", None)
        summary.pop("cost_estimated", None)
    return summary


def verification_summary(usage: dict, tool_calls: int = 0) -> dict:
    """What checked this answer, read only from the run's own ``usage`` (never invented):
    ``checked`` with the names of the checks that ran, else ``skipped`` with the reason.

    ``isnad`` counts when it graded at least one claim, ``sidq`` and ``ahl`` when their report
    exists, ``nazm`` when it ran a check, ``task`` when MIZAN verified the work itself. Amanah's
    scan of outside text is reported apart (``usage.amanah``): it guards the run, it does not
    verify the answer."""

    def report(name: str) -> dict:
        value = usage.get(name)
        return value if isinstance(value, dict) else {}

    checks = []
    if report("isnad").get("claims"):
        checks.append("isnad")
    checks += [name for name in ("sidq", "ahl") if report(name)]
    if report("nazm").get("checks"):
        checks.append("nazm")
    if usage.get("task_verified") is True:
        checks.append("task")
    if checks:
        return {"status": "checked", "checks": checks}
    reason = (
        "No claim in the answer could be checked and no tools ran."
        if not tool_calls
        else "Tools ran, but no claim in the answer was checked."
    )
    return {"status": "skipped", "checks": [], "reason": reason}


def context_of(blocks: list[dict]) -> dict:
    """How full a model's window got in the run: its fullest call that reported its input
    (input tokens plus the cache reads and writes, which Anthropic counts apart), with that
    call's model window when the model is known. The fullest, not the last: a run's last
    calls are often a small helper model's checks, which say nothing about the agent's
    window. Empty when no call reported its input."""
    fullest: dict | None = None
    used = -1
    for block in blocks:
        if block.get("input_tokens") is None:
            continue
        filled = sum(
            int(block.get(key) or 0) for key in ("input_tokens", "cache_read", "cache_creation")
        )
        if filled >= used:
            fullest, used = block, filled
    if fullest is None:
        return {}
    context: dict[str, int] = {"used": used}
    model = fullest.get("model")
    if model:
        from providers import model_limits

        context["window"] = int(model_limits(str(model))[0])
    return context


def teacher_calls(
    result: dict,
    calls: int,
    tasks: dict[str, int] | None,
    understood: dict | None,
    student: dict | None = None,
) -> dict:
    """How much of one request the hosted model did, by MIZAN's own kinds of work.

    ``calls`` is every provider call the run recorded (``usage.calls``); ``tasks``
    the Lisan tasks among them, the rest being the model answering in words
    ("answer"). ``zero_call`` is the goal's measure: the answer needed no hosted
    model at all. ``family``/``language`` are what Fahm read ("unplaced" when MIZAN
    did not read the request: ``llm`` mode or an evaluation). ``student`` is there only
    when a cheaper listed model did project work: ``model``, whether MIZAN's checks
    ``passed`` it (None: nothing was checked) and the ``teacher`` that took over, if one
    did. docs/teacher-calls.md.
    """
    tally = {str(k): int(v) for k, v in (tasks or {}).items() if int(v) > 0}
    direct = calls - sum(tally.values())
    if direct > 0:
        tally["answer"] = tally.get("answer", 0) + direct
    read = understood or {}
    return {
        "calls": int(calls),
        "zero_call": calls == 0,
        "tasks": tally,
        "family": str(read.get("intent") or "unplaced"),
        "language": str(read.get("language") or "unknown"),
        "source": "mizan" if result.get("orchestrator") == "mizan" else "language_model",
        "verified": bool(result.get("task_verified")),
        **({"student": student} if student else {}),
    }


def _as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def teacher_share(rows: Iterable[tuple[str, str]]) -> dict:
    """The goal's measure over saved answers: the share answered with no hosted-model
    call, with a Wilson 95 % interval, overall, per day and per (family, language).

    ``rows`` are ``(created_at, metadata JSON)`` of assistant messages. Answers saved
    before ``usage.lisan`` existed count by their recorded calls under the family
    "unrecorded"; incomplete answers and evaluations (stateless) are left out.
    """
    from core.adaptive import wilson_bounds

    def cell() -> dict:
        return {"requests": 0, "zero_call": 0, "calls": 0, "verified": 0}

    total = cell()
    days: dict[str, dict] = {}
    groups: dict[tuple[str, str], dict] = {}
    tasks: dict[str, int] = {}
    for created_at, raw in rows:
        try:
            meta = json.loads(raw or "{}")
        except ValueError:
            continue
        if not isinstance(meta, dict) or meta.get("status") != "complete":
            continue
        usage: dict = _as_dict(meta.get("usage"))
        if meta.get("stateless") or _as_dict(usage.get("memory")).get("stateless"):
            continue
        lisan: dict = _as_dict(usage.get("lisan"))
        if not lisan:
            calls = len(usage.get("calls") or [])
            family, language, verified = "unrecorded", "unknown", bool(usage.get("task_verified"))
        else:
            calls = int(lisan.get("calls") or 0)
            family = str(lisan.get("family") or "unplaced")
            language = str(lisan.get("language") or "unknown")
            verified = bool(lisan.get("verified"))
            for name, count in (lisan.get("tasks") or {}).items():
                tasks[str(name)] = tasks.get(str(name), 0) + int(count or 0)
        for bucket in (
            total,
            days.setdefault(str(created_at)[:10], cell()),
            groups.setdefault((family, language), cell()),
        ):
            bucket["requests"] += 1
            bucket["zero_call"] += calls == 0
            bucket["calls"] += calls
            bucket["verified"] += verified

    def share(bucket: dict) -> dict:
        n, z = bucket["requests"], bucket["zero_call"]
        low, high = wilson_bounds(z, n)
        return {
            **bucket,
            "zero_call_share": round(z / n, 4) if n else None,
            "interval": [round(low, 4), round(high, 4)] if n else None,
        }

    return {
        **share(total),
        "by_day": [{"day": day, **share(days[day])} for day in sorted(days)],
        "by_family": [
            {"family": family, "language": language, **share(bucket)}
            for (family, language), bucket in sorted(
                groups.items(), key=lambda item: (-item[1]["requests"], item[0])
            )
        ],
        "lisan_tasks": dict(sorted(tasks.items(), key=lambda item: -item[1])),
    }
