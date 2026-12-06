"""Tashkhis (تشخيص, diagnosis): the trace analyzer, for administrators and report only
(``docs/oversight.md``, Failure cohorts).

The largest failure cohorts (``security/asnaf.py``, at most ``TOP``) are read one Lisan
call each (task ``analyze``: the cheapest ready model by Wazn, charged through Iqtisad),
at most ``AT_ONCE`` at a time. Each call is given the cohort's key and its example runs'
steps as Katib kept them (Satr-covered, bounded), fenced as data by Amanah, and must
answer JSON proposals (cause, change, where, runs) that pass ``SCHEMA``; any other
answer is reported ``unreadable``, and no model ``unavailable``. A cited run the cohort
does not hold is dropped.

Nothing is applied or written: not to settings, instructions, lessons or skills. The
proposals are returned for a person to read; the route keeps one audit event. Katib is
the trace: there is no store of its own.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from jsonschema import Draft202012Validator

logger = logging.getLogger("mizan.tashkhis")

TOP = 3
AT_ONCE = 2
EVIDENCE_CHARS = 24_000
SHOWN = (
    "id", "kind", "tool", "error_class", "message", "family", "count", "runs", "examples",
    "first_seen", "last_seen",
)  # fmt: skip

_TEXT = {"type": "string", "minLength": 1, "maxLength": 1000}
SCHEMA = {
    "type": "object",
    "required": ["proposals"],
    "properties": {
        "proposals": {
            "type": "array",
            "maxItems": 5,
            "items": {
                "type": "object",
                "required": ["cause", "change", "where", "runs"],
                "properties": {
                    "cause": _TEXT,
                    "change": _TEXT,
                    "where": {**_TEXT, "maxLength": 300},
                    "runs": {
                        "type": "array",
                        "maxItems": 20,
                        "items": {"type": "string", "maxLength": 100},
                    },
                },
            },
        }
    },
}
_VALIDATOR = Draft202012Validator(SCHEMA)


def evidence(cohort: dict) -> str:
    """What the model reads of one cohort: its key and examples, fenced as data."""
    from security.satr import cover_text

    from . import amanah

    body = json.dumps(
        {"cohort": {key: cohort.get(key) for key in SHOWN}, "examples": cohort.get("evidence")},
        ensure_ascii=False,
        indent=1,
        default=str,
    )
    fenced, _found = amanah.guard(str(cover_text(body[:EVIDENCE_CHARS])), "run records")
    return fenced


def proposals(answer: Any, examples: set[str]) -> list[dict] | None:
    """The answer's proposals when it passes the schema (cited runs kept only when the
    cohort holds them), else None: unreadable."""
    if not isinstance(answer, dict) or any(True for _ in _VALIDATOR.iter_errors(answer)):
        return None
    return [
        {
            "cause": item["cause"].strip(),
            "change": item["change"].strip(),
            "where": item["where"].strip(),
            "runs": [run for run in dict.fromkeys(item["runs"]) if run in examples],
        }
        for item in answer["proposals"]
    ]


async def _one(agent: Any, cohort: dict, gate: asyncio.Semaphore) -> dict:
    from .lisan import Lisan, LisanUnavailable
    from .tadqiq import _Teacher

    shown = {key: cohort.get(key) for key in SHOWN}
    async with gate:
        try:
            # A stand-in for the agent: its provider and model, the call kept out of its
            # own run's usage (as Tadqiq asks the teacher).
            teacher = _Teacher(getattr(agent, "ai_client", None), getattr(agent, "ai_model", None))
            answer = await Lisan(teacher).analyze(evidence(cohort))
        except LisanUnavailable:
            return {**shown, "status": "unavailable", "proposals": []}
        except Exception:  # noqa: BLE001 - one cohort's failure is reported, not raised
            logger.warning("Tashkhis: cohort %s not analysed", shown["id"], exc_info=True)
            return {**shown, "status": "unavailable", "proposals": []}
    found = proposals(answer, {str(run) for run in cohort.get("examples") or []})
    if found is None:
        return {**shown, "status": "unreadable", "proposals": []}
    return {**shown, "status": "proposed", "proposals": found}


async def analyse(agent: Any, cohorts: list[dict], top: int = TOP) -> dict:
    """Proposals for the ``top`` largest cohorts (as ``asnaf`` sorts them, with
    ``evidence=True``), at most ``AT_ONCE`` asked at a time. Writes nothing."""
    chosen = cohorts[: max(0, min(TOP, int(top)))]
    gate = asyncio.Semaphore(AT_ONCE)
    read = await asyncio.gather(*(_one(agent, cohort, gate) for cohort in chosen))
    return {
        "cohorts": list(read),
        "analysed": len(read),
        "proposed": sum(1 for cohort in read if cohort["status"] == "proposed"),
    }
