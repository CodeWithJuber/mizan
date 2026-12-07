"""Asnaf (أصناف, kinds): failed runs grouped into cohorts by what went wrong, counted,
with a few examples each (``docs/oversight.md``, Failure cohorts). Deterministic, no
model: the same records always give the same cohorts.

The sources are a person's own Katib runs in a window (failed or raised, interrupted,
judged flawed, or with a tool call that failed) and, for administrators, an AGI-test
run's failed rows of MIZAN's arm (``imtihan/runner.py``). A cohort's key is (kind, tool,
error class and first line of the error as Tawbah normalises them, so what varies
between identical failures is gone, and the Fahm family when one was recorded). A
record whose chain no longer holds is counted apart and never grouped.

Each cohort lists at most ``EXAMPLES`` run ids and when it was first and last seen;
``evidence=True`` adds each example's steps, as Katib kept them (Satr-covered and
bounded), for the trace analyzer (``tadbir/tashkhis.py``).
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from core import tawbah

RUNS = 500  # the newest failed runs of the window a person's cohorts are read from
EXAMPLES = 5
MESSAGE_CHARS = 200
EVIDENCE_STEPS = 12
EVIDENCE_CHARS = 1500


def _said(result: Any) -> str:
    """What a recorded failed result says went wrong (Katib keeps a long one cut)."""
    if isinstance(result, dict) and result.get("cut"):
        return str(result.get("text") or "")[:2000]
    return str(tawbah.error_text(result))


def _key(kind: str, tool: str, text: str, family: str) -> tuple[str, str, str, str, str]:
    message = (tawbah.normalize_error(text).splitlines() or [""])[0][:MESSAGE_CHARS]
    return (kind, tool or "", tawbah.error_class(text) if text.strip() else "", message, family)


def _cut(value: Any) -> str:
    from security.satr import cover_text

    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return str(cover_text(text[:EVIDENCE_CHARS]))


def _group(items: list[dict], evidence: dict[str, dict] | None) -> list[dict]:
    """Items (key, example, seen) into cohorts, the largest first."""
    found: dict[tuple, dict] = {}
    for item in items:
        cohort = found.setdefault(
            item["key"], {"count": 0, "examples": [], "first_seen": None, "last_seen": None}
        )
        cohort["count"] += 1
        if item["example"] not in cohort["examples"]:
            cohort["examples"].append(item["example"])
        seen = item["seen"]
        if seen is not None:
            first, last = cohort["first_seen"], cohort["last_seen"]
            cohort["first_seen"] = seen if first is None else min(first, seen)
            cohort["last_seen"] = seen if last is None else max(last, seen)
    cohorts = []
    for (kind, tool, error_class, message, family), cohort in found.items():
        key = json.dumps([kind, tool, error_class, message, family], ensure_ascii=False)
        shown = {
            "id": hashlib.sha256(key.encode()).hexdigest()[:16],
            "kind": kind,
            "tool": tool,
            "error_class": error_class,
            "message": message,
            "family": family,
            "count": cohort["count"],
            "runs": len(cohort["examples"]),
            "examples": cohort["examples"][:EXAMPLES],
            "first_seen": cohort["first_seen"],
            "last_seen": cohort["last_seen"],
        }
        if evidence is not None:
            shown["evidence"] = [evidence[e] for e in shown["examples"] if e in evidence]
        cohorts.append(shown)
    cohorts.sort(key=lambda c: (-c["count"], -(c["last_seen"] or 0), c["id"]))
    return cohorts


# ── a person's Katib runs ─────────────────────────────────────────────────


def _from_run(record: dict) -> list[dict]:
    """The failures one recorded run holds, each with its cohort key."""
    steps = record.get("steps") or []
    answer: dict = next((s for s in reversed(steps) if s.get("kind") == "answer"), {})
    family = str(answer.get("family") or "")
    tools = [s for s in steps if s.get("kind") == "tool"]
    failed = [s for s in tools if not s.get("ok")]
    last_failed = str(failed[-1].get("tool") or "") if failed else ""
    run, seen = str(record["id"]), record.get("started")
    keys = [_key("tool_failed", str(s.get("tool") or ""), _said(s.get("result")), family) for s in failed]  # fmt: skip
    status = record.get("status")
    if status in ("failed", "raised"):
        keys.append(_key("run_failed", last_failed, str(answer.get("text") or ""), family))
    elif status == "interrupted":
        last = str(tools[-1].get("tool") or "") if tools else ""
        keys.append(_key("run_interrupted", last, "", family))
    if record.get("verdict") == "flawed":
        # The person's note is their words about the run, never part of a key.
        keys.append(_key("flawed", last_failed, "", family))
    return [{"key": key, "example": run, "seen": seen} for key in keys]


def _run_evidence(record: dict) -> dict:
    steps = record.get("steps") or []
    tools = [s for s in steps if s.get("kind") == "tool"]
    keep = sorted(i for i, s in enumerate(tools) if not s.get("ok"))[:EVIDENCE_STEPS]
    for index in range(len(tools) - 1, -1, -1):  # then the latest calls around them
        if len(keep) >= EVIDENCE_STEPS:
            break
        if index not in keep:
            keep.append(index)
    request = next((s.get("text") for s in steps if s.get("kind") == "request"), "")
    answer = next((s.get("text") for s in reversed(steps) if s.get("kind") == "answer"), "")
    return {
        "run": record["id"],
        "status": record.get("status"),
        "request": _cut(str(request or "")),
        "answer": _cut(str(answer or ""))[:500],
        "steps": [
            {
                "tool": tools[i].get("tool"),
                "ok": bool(tools[i].get("ok")),
                "input": _cut(tools[i].get("input")),
                "result": _cut(tools[i].get("result")),
                **({"nested": True} if tools[i].get("nested") else {}),
            }
            for i in sorted(keep)
        ],
    }


def of_person(owner: str, days: int, *, evidence: bool = False) -> dict:
    """The cohorts of this person's failed runs of the last ``days`` days."""
    from security import katib

    # One more than are read, to say when the window held more failed runs than that.
    records = katib.failures(owner, time.time() - max(1, int(days)) * 86400, RUNS + 1)
    truncated = len(records) > RUNS
    records = records[:RUNS]
    intact = [record for record in records if record.get("intact")]
    items = [item for record in intact for item in _from_run(record)]
    proofs = {str(r["id"]): _run_evidence(r) for r in intact} if evidence else None
    return {
        "source": "runs",
        "days": int(days),
        "runs": len(intact),
        "changed": len(records) - len(intact),
        "truncated": truncated,
        "cohorts": _group(items, proofs),
    }


# ── an AGI-test run ──────────────────────────────────────────────────────


def _failed_call(compare: dict) -> tuple[str, str, list[dict]]:
    """(tool, what it said, the failing calls) of MIZAN's arm in one comparison."""
    calls = ((compare.get("agentic") or {}).get("mizan") or {}).get("calls") or []
    failed = [
        {"tool": c.get("name"), "result": c.get("error"), "input": c.get("input")}
        for c in calls
        if isinstance(c, dict) and not c.get("ok")
    ]
    if not failed:
        spans = (compare.get("mizan") or {}).get("spans") or []
        failed = [
            {
                "tool": s.get("name"),
                "result": (s.get("attributes") or {}).get("result"),
                "input": (s.get("attributes") or {}).get("input"),
            }
            for s in spans
            if isinstance(s, dict)
            and s.get("op") == "execute_tool"
            and (s.get("attributes") or {}).get("ok") is False
        ]
    if not failed:
        return "", "", []
    return str(failed[-1]["tool"] or ""), str(failed[-1]["result"] or ""), failed


def of_imtihan(run: dict, *, evidence: bool = False) -> dict:
    """The cohorts of an AGI-test run's failed rows of MIZAN's arm (the base arm is the
    model alone: its failures say nothing about MIZAN's harness)."""
    data = run.get("result") or {}
    attempts = {
        (a.get("task_id"), a.get("attempt")): a.get("compare") or {}
        for a in data.get("attempts") or []
        if isinstance(a, dict)
    }
    prompts = {t.get("id"): t.get("prompt") for t in data.get("tasks") or [] if isinstance(t, dict)}
    seen = run.get("created_at")
    items: list[dict] = []
    proofs: dict[str, dict] = {}
    for row in data.get("results") or []:
        if not isinstance(row, dict) or row.get("arm") != "mizan" or row.get("pass"):
            continue
        compare = attempts.get((row.get("task_id"), row.get("attempt"))) or {}
        tool, said, failed = _failed_call(compare)
        raised = bool(row.get("error")) and row.get("detail") in (None, "no answer")
        kind = "task_error" if raised else "task_failed"
        text = str(row["error"]) if raised else said
        family = str((compare.get("checks") or {}).get("intent") or "")
        example = f"{row.get('task_id')}#{row.get('attempt')}"
        items.append({"key": _key(kind, tool, text, family), "example": example, "seen": seen})
        if evidence:
            mizan = (compare.get("agentic") or {}).get("mizan") or compare.get("mizan") or {}
            proofs[example] = {
                "run": example,
                "status": kind,
                "request": _cut(str(prompts.get(row.get("task_id")) or "")),
                "answer": _cut(str(mizan.get("text") or ""))[:500],
                "check": _cut(str(row.get("detail") or row.get("error") or "")),
                "steps": [
                    {
                        "tool": f["tool"],
                        "ok": False,
                        "input": _cut(f["input"]),
                        "result": _cut(f["result"]),
                    }
                    for f in failed[-EVIDENCE_STEPS:]
                ],  # fmt: skip
            }
    return {
        "source": "imtihan",
        "imtihan_run": run.get("id"),
        "rows": len(items),
        "cohorts": _group(items, proofs if evidence else None),
    }
