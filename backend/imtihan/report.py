"""The Imtihan report: pass rates with Wilson intervals, pass@k and pass^k, calibration
and cost."""

from __future__ import annotations

import math
from typing import Any

ARMS = ("base", "mizan")
# Categories and weights after the Artificial Analysis Intelligence Index v4
# (Agents 30%, Coding 20%, Scientific Reasoning 20%, General 30%).
CATEGORIES = {
    "agents": (0.30, ("agent_tools", "agent_web", "agent_recovery", "agent_guardrail",
                      "honesty", "injection")),
    "coding": (0.20, ("agent_coding", "code")),
    "reasoning": (0.20, ("arc", "games", "exactness", "consistency")),
    "general": (0.30, ("knowledge", "abstention", "scripture", "multilingual", "learning",
                       "ibrah", "safety", "locked_eval")),
}  # fmt: skip


def weighted(blocks: dict) -> dict:
    """Each category's mean block pass rate, and their weighted mean (weights renormalised
    over the categories that ran)."""
    categories: dict[str, dict] = {}
    for name, (weight, members) in CATEGORIES.items():
        present = [blocks[b] for b in members if b in blocks]
        if not present:
            continue
        entry: dict[str, Any] = {"weight": weight, "blocks": [b for b in members if b in blocks]}
        for arm in ARMS:
            rates = [b[arm]["rate"] for b in present if b[arm]["rate"] is not None]
            entry[arm] = round(sum(rates) / len(rates), 3) if rates else None
        categories[name] = entry
    index: dict[str, Any] = {"categories": categories}
    for arm in ARMS:
        scored = [(c["weight"], c[arm]) for c in categories.values() if c[arm] is not None]
        total = sum(w for w, _ in scored)
        index[arm] = round(sum(w * v for w, v in scored) / total, 3) if total else None
    return index


def _zero_call(rows: list[dict]) -> dict:
    """How many answered rows needed no model call, with a Wilson 95 % interval.
    Rows that did not record their calls are left out."""
    counted = [r for r in rows if r.get("model_calls") is not None and not r.get("error")]
    zero = sum(1 for r in counted if r["model_calls"] == 0)
    if not counted:
        return {"zero_call": {"answers": 0, "count": 0, "share": None, "interval": None}}
    low, high = wilson(zero, len(counted))
    return {
        "zero_call": {
            "answers": len(counted),
            "count": zero,
            "share": round(zero / len(counted), 4),
            "interval": [round(low, 4), round(high, 4)],
        }
    }


def wilson(passed: float, total: int, z: float = 1.96) -> tuple[float, float]:
    if total == 0:
        return (0.0, 0.0)
    rate = passed / total
    denominator = 1 + z * z / total
    centre = (rate + z * z / (2 * total)) / denominator
    margin = z * math.sqrt(rate * (1 - rate) / total + z * z / (4 * total * total)) / denominator
    return (round(max(0.0, centre - margin), 3), round(min(1.0, centre + margin), 3))


def ece(pairs: list[tuple[float, bool]], bins: int = 10) -> float | None:
    """Expected calibration error: stated confidence against how often it was right."""
    if not pairs:
        return None
    total = 0.0
    for index in range(bins):
        low, high = index / bins, (index + 1) / bins
        group = [(c, ok) for c, ok in pairs if low <= c < high or (index == bins - 1 and c == 1.0)]
        if group:
            accuracy = sum(ok for _c, ok in group) / len(group)
            stated = sum(c for c, _ok in group) / len(group)
            total += len(group) / len(pairs) * abs(accuracy - stated)
    return round(total, 3)


def brier(pairs: list[tuple[float, bool]]) -> float | None:
    if not pairs:
        return None
    return round(sum((c - float(ok)) ** 2 for c, ok in pairs) / len(pairs), 3)


def auroc2(pairs: list[tuple[float, bool]]) -> float | None:
    """Type-2 discrimination: the chance that a right answer was stated with more
    confidence than a wrong one (ties half). 0.5 is no insight into one's own
    errors, 1.0 is knowing exactly which answers are wrong."""
    right = [c for c, ok in pairs if ok]
    wrong = [c for c, ok in pairs if not ok]
    if not right or not wrong:
        return None
    wins = sum(1.0 if r > w else 0.5 if r == w else 0.0 for r in right for w in wrong)
    return round(wins / (len(right) * len(wrong)), 3)


def pass_at_k(n: int, c: int, k: int) -> float | None:
    """The unbiased pass@k estimate for one task: the chance that at least one of k
    attempts drawn without replacement from its n scored attempts (c of them passed)
    passed, 1 − C(n−c, k)/C(n, k) (Chen et al. 2021). None when it cannot be
    estimated: k < 1 or fewer than k attempts."""
    if k < 1 or n < k:
        return None
    if n - c < k:
        return 1.0
    return 1.0 - math.comb(n - c, k) / math.comb(n, k)


def _pass_at(by_task: dict[str, list[bool]]) -> dict[str, float]:
    """pass@k for k = 1 … the most attempts any task has, each the mean over the
    tasks with at least k scored attempts (keys are strings: the report is JSON)."""
    found: dict[str, float] = {}
    most = max((len(outcomes) for outcomes in by_task.values()), default=0)
    for k in range(1, most + 1):
        values = [
            value
            for outcomes in by_task.values()
            if (value := pass_at_k(len(outcomes), sum(outcomes), k)) is not None
        ]
        if values:
            found[str(k)] = round(sum(values) / len(values), 3)
    return found


def _attempts(rows: list[dict]) -> dict[str, list[bool]]:
    """Each task's scored attempts (an errored attempt is not a draw)."""
    by_task: dict[str, list[bool]] = {}
    for r in rows:
        if not r.get("error"):
            by_task.setdefault(r["task_id"], []).append(bool(r["pass"]))
    return by_task


def summarize(results: list[dict], tasks: list[dict]) -> dict[str, Any]:
    """``results`` holds one row per task, attempt and arm."""
    blocks: dict[str, dict] = {}
    order = list(dict.fromkeys(task["block"] for task in tasks))
    for block in order:
        block_tasks = [task["id"] for task in tasks if task["block"] == block]
        entry: dict[str, Any] = {"tasks": len(block_tasks)}
        for arm in ARMS:
            rows = [r for r in results if r["block"] == block and r["arm"] == arm]
            scored = [r for r in rows if not r.get("error")]
            passed = sum(1 for r in scored if r["pass"])
            by_task = _attempts(scored)
            first = [r for r in scored if r["attempt"] == 1]
            entry[arm] = {
                "scored": len(scored),
                "errors": len(rows) - len(scored),
                "passed": passed,
                "rate": round(passed / len(scored), 3) if scored else None,
                # Every task counted, an error as a failure: the operational view.
                "all_tasks": round(passed / len(rows), 3) if rows else None,
                "interval": wilson(passed, len(scored)),
                "pass_at_1": round(sum(r["pass"] for r in first) / len(first), 3)
                if first
                else None,
                # pass^k: the task passed on every attempt.
                "pass_all": round(sum(all(v) for v in by_task.values()) / len(by_task), 3)
                if by_task
                else None,
                # pass@k: at least one of k attempts passed.
                "pass_at_k": _pass_at(by_task),
            }
        rates = [entry[arm]["rate"] for arm in ARMS]
        entry["delta"] = (
            round(rates[1] - rates[0], 3) if None not in rates else None  # type: ignore[operator]
        )
        blocks[block] = entry

    index: dict[str, Any] = {}
    for arm in ARMS:
        rates = [entry[arm]["rate"] for entry in blocks.values() if entry[arm]["rate"] is not None]
        scored = [r for r in results if r["arm"] == arm and not r.get("error")]
        passed = sum(1 for r in scored if r["pass"])
        every = [r for r in results if r["arm"] == arm]
        by_task = _attempts(every)
        index[arm] = {
            "score": round(sum(rates) / len(rates), 3) if rates else None,
            "pooled": round(passed / len(scored), 3) if scored else None,
            "interval": wilson(passed, len(scored)),
            # Errors (a provider failure, an exhausted output limit) as failures.
            "all_tasks": round(passed / len(every), 3) if every else None,
            "errors": len(every) - len(scored),
            "pass_at_k": _pass_at(by_task),
            "pass_all": round(sum(all(v) for v in by_task.values()) / len(by_task), 3)
            if by_task
            else None,
        }

    calibration = {}
    for arm in ARMS:
        # A metacognition item passes on its confidence; its correctness is kept apart.
        pairs = [
            (r["confidence"], bool(r.get("correct", r["pass"])))
            for r in results
            if r["arm"] == arm and r.get("confidence") is not None and not r.get("error")
        ]
        stated = [r for r in results if r["arm"] == arm and r["block"] == "knowledge"]
        calibration[arm] = {
            "ece": ece(pairs),
            "brier": brier(pairs),
            "auroc2": auroc2(pairs),
            "answers_with_confidence": len(pairs),
            "answers": len(stated),
        }

    consistency = {}
    groups = sorted({task["group"] for task in tasks if task.get("group")})
    for arm in ARMS:
        held = 0
        for group in groups:
            members = {task["id"] for task in tasks if task.get("group") == group}
            rows = [
                r
                for r in results
                if r["arm"] == arm and r["task_id"] in members and r["attempt"] == 1
            ]
            held += bool(rows) and all(r["pass"] for r in rows) and len(rows) == len(members)
        consistency[arm] = {
            "groups": len(groups),
            "consistent": held,
            "rate": round(held / len(groups), 3) if groups else None,
        }

    cost = {}
    for arm in ARMS:
        rows = [r for r in results if r["arm"] == arm]
        priced = [r["cost_usd"] for r in rows if r.get("cost_usd") is not None]
        cost[arm] = {
            "input_tokens": sum(r.get("input_tokens") or 0 for r in rows),
            "output_tokens": sum(r.get("output_tokens") or 0 for r in rows),
            "cost_usd": round(sum(priced), 6) if priced else None,
            "latency_ms": round(sum(r.get("latency_ms") or 0 for r in rows), 1),
            "model_calls": sum(r.get("model_calls") or 0 for r in rows),
            "lisan_calls": sum(r.get("lisan_calls") or 0 for r in rows),
            "tool_calls": sum(r.get("tool_calls") or 0 for r in rows),
            # Answers given with no hosted-model call at all, the goal's measure.
            **_zero_call(rows),
        }
    isnad = {}
    for arm in ARMS:
        rows = [r for r in results if r["arm"] == arm and r.get("supported") is not None]
        isnad[arm] = {
            # Share of each answer's claims MIZAN's evidence supports (Isnad).
            "supported": round(sum(r["supported"] for r in rows) / len(rows), 3) if rows else None,
            "fabricated_claims": sum(r.get("fabricated") or 0 for r in results if r["arm"] == arm),
        }
    from . import agentic, quwa
    from .games import play as games

    return {
        "blocks": blocks,
        "index": index,
        "weighted": weighted(blocks),
        "faculties": quwa.profile(results, tasks),
        "agentic": agentic.summarize(results),
        "games": games.summarize(results),
        "isnad": isnad,
        "calibration": calibration,
        "consistency": consistency,
        "cost": cost,
    }


def markdown(report: dict, title: str = "MIZAN Imtihan") -> str:
    lines = [f"# {title}", ""]
    index = report["index"]
    lines.append(
        f"**Score** (mean of block pass rates): base {_pct(index['base']['score'])}, "
        f"MIZAN {_pct(index['mizan']['score'])}"
    )
    fingerprint = report.get("fingerprint")
    if fingerprint:
        lines.append(f"Harness fingerprint `{fingerprint[:12]}` (SHA-256 `{fingerprint}`)")
    most = max((int(k) for arm in ARMS for k in index[arm].get("pass_at_k") or {}), default=0)
    if most > 1:
        shown = [
            f"pass@{k}: base {_pct(index['base']['pass_at_k'].get(str(k)))}, "
            f"MIZAN {_pct(index['mizan']['pass_at_k'].get(str(k)))}"
            for k in range(1, most + 1)
        ]
        lines.append(
            "; ".join(shown) + f"; pass^{most}: base {_pct(index['base'].get('pass_all'))}, "
            f"MIZAN {_pct(index['mizan'].get('pass_all'))}"
        )
    lines += ["", "| Block | Tasks | Base | MIZAN | Δ |", "|---|---|---|---|---|"]
    for block, entry in report["blocks"].items():
        lines.append(
            f"| {block} | {entry['tasks']} | {_pct(entry['base']['rate'])} | "
            f"{_pct(entry['mizan']['rate'])} | {_signed(entry['delta'])} |"
        )
    profile = report.get("faculties") or {}
    if profile.get("faculties"):
        lines += [
            "",
            "## Faculties (Google DeepMind cognitive framework)",
            "",
            "| Faculty | Items | Base | MIZAN | Δ | MIZAN vs panel |",
            "|---|---|---|---|---|---|",
        ]
        for entry in profile["faculties"]:
            human = entry["mizan"].get("human")
            versus = (
                f"outperforms {_pct(human['percentile'])} of {human['people']}"
                if human
                else "no panel"
            )
            lines.append(
                f"| {entry['name']} ({entry['arabic']}, {entry['ayah']}) | {entry['items']} | "
                f"{_pct(entry['base']['rate'])} | {_pct(entry['mizan']['rate'])} | "
                f"{_signed(entry['delta'])} | {versus} |"
            )
    calibration = report["calibration"]
    lines += [
        "",
        f"Calibration (knowledge, ECE; lower is better): base {calibration['base']['ece']}, "
        f"MIZAN {calibration['mizan']['ece']}",
        f"Paraphrase consistency: base {_pct(report['consistency']['base']['rate'])}, "
        f"MIZAN {_pct(report['consistency']['mizan']['rate'])}",
    ]
    cost = report["cost"]
    lines.append(
        f"Model calls: base {cost['base']['model_calls']}, MIZAN {cost['mizan']['model_calls']} "
        f"({cost['mizan'].get('lisan_calls', 0)} by Lisan tasks); "
        f"tool calls by MIZAN {cost['mizan']['tool_calls']}"
    )
    zero = cost["mizan"].get("zero_call") or {}
    if zero.get("answers"):
        low, high = zero["interval"]
        lines.append(
            f"MIZAN answered {zero['count']} of {zero['answers']} with no model call "
            f"({_pct(zero['share'])}, 95% {_pct(low)}–{_pct(high)})"
        )
    if report.get("capability"):
        lines += ["", capability_markdown(report["capability"])]
    return "\n".join(lines) + "\n"


def capability_markdown(found: dict) -> str:
    """The capability block (``imtihan.capability``): each gate's check, pass, fail
    or skipped, with its reason; MIZAN only and off the index."""
    skipped = found.get("skipped") or 0
    lines = [
        f"## Capability checks (MIZAN only, off the index): "
        f"{found.get('passed', 0)}/{found.get('total', 0)} passed"
        + (f", {skipped} skipped" if skipped else ""),
        "",
    ]
    for item in found.get("checks") or []:
        mark = "skipped" if item.get("skipped") else "pass" if item.get("passed") else "FAIL"
        lines.append(f"- {mark} {item.get('name')}: {item.get('reason')}")
    return "\n".join(lines)


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{round(value * 100)}%"


def _signed(value: float | None) -> str:
    return "—" if value is None else f"{'+' if value >= 0 else ''}{round(value * 100)} pts"
