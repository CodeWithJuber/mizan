"""The lite set: a frozen sample of about 30 AGI-test tasks for quick, comparable runs.

Which tasks: the repository's own tasks only (never one server's Ibrah tasks, in
``$MIZAN_DATA_DIR/imtihan/ibrah.jsonl`` or the gitignored local ``tasks/ibrah.jsonl``,
nor the downloaded locked evaluation), stratified by block.
Every block gets one task and the rest of :data:`SIZE` goes to the larger blocks
by largest remainder of their share; within a block the tasks are drawn by
``random.Random(f"{SEED}:{block}")`` from their ids in sorted order, so the same
pool always gives the same set.

Frozen like the locked evaluation (``locked_eval.py``): ``lite.json`` holds each
chosen task's id and the SHA-256 of its canonical JSON (RFC 8785, as Sakk hashes).
A lite run refuses, naming the task, when one has changed or gone, until the set
is frozen again (``python -m imtihan --freeze-lite``), which keeps the same ids and
hashes their new content; ``--reselect`` draws the set anew.
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

SIZE = 30
SEED = "mizan-lite-v1"
PATH = Path(__file__).parent / "lite.json"
# Tasks kept only on one server (gitignored) or downloaded (hash-locked elsewhere).
LOCAL_FILES = frozenset({"ibrah.jsonl"})
OUTSIDE_BLOCKS = frozenset({"locked_eval"})


class LiteChanged(RuntimeError):
    """A frozen lite task changed or is gone; the message names it."""


def digest(task: dict) -> str:
    from security.sakk import canonical

    return hashlib.sha256(canonical(task)).hexdigest()


def candidates() -> list[dict]:
    """Every task the repository itself holds, in the runner's order."""
    from . import runner

    return [task for task in runner.repository_tasks() if task["block"] not in OUTSIDE_BLOCKS]


def select(pool: list[dict], size: int = SIZE) -> list[dict]:
    """``size`` tasks, at least one per block, the rest by each block's share."""
    by_block: dict[str, list[dict]] = {}
    for task in sorted(pool, key=lambda task: task["id"]):
        by_block.setdefault(task["block"], []).append(task)
    blocks = sorted(by_block)
    quota = {block: 1 for block in blocks}
    left = max(0, size - len(blocks))
    total = sum(len(tasks) - 1 for tasks in by_block.values()) or 1
    shares = {block: left * (len(by_block[block]) - 1) / total for block in blocks}
    for block in blocks:
        quota[block] += int(shares[block])
    # Largest remainder, ties to the block named first.
    remainders = sorted(blocks, key=lambda block: (-(shares[block] % 1), block))
    for block in remainders[: max(0, size - sum(quota.values()))]:
        quota[block] += 1
    chosen: set[str] = set()
    for block in blocks:
        ids = [task["id"] for task in by_block[block]]
        count = min(quota[block], len(ids))
        chosen.update(random.Random(f"{SEED}:{block}").sample(ids, count))
    from .runner import ORDER

    def rank(task: dict) -> tuple[int, str]:
        block = task["block"]
        return (ORDER.index(block) if block in ORDER else len(ORDER), task["id"])

    return sorted((task for task in pool if task["id"] in chosen), key=rank)


def frozen() -> dict:
    found: dict = json.loads(PATH.read_text("utf-8"))
    return found


def check(tasks: list[dict]) -> list[dict]:
    """The frozen tasks out of ``tasks``, in the frozen order; raises
    :class:`LiteChanged` naming the first that changed or is missing."""
    by_id = {task["id"]: task for task in tasks}
    picked = []
    for entry in frozen()["tasks"]:
        task = by_id.get(entry["id"])
        if task is None:
            raise LiteChanged(
                f"Lite task {entry['id']} is missing; freeze the lite set again "
                "(python -m imtihan --freeze-lite --reselect)"
            )
        if digest(task) != entry["sha256"]:
            raise LiteChanged(
                f"Lite task {entry['id']} changed since the set was frozen; check it and "
                "freeze the lite set again (python -m imtihan --freeze-lite)"
            )
        picked.append(task)
    return picked


def freeze(tasks: list[dict], *, reselect: bool = False) -> dict:
    """Write ``lite.json``: the frozen ids (or a new selection) with their content's
    SHA-256 now."""
    pool = [task for task in tasks if task["block"] not in OUTSIDE_BLOCKS]
    by_id = {task["id"]: task for task in pool}
    if PATH.exists() and not reselect:
        ids = [entry["id"] for entry in frozen()["tasks"]]
        gone = [task_id for task_id in ids if task_id not in by_id]
        if gone:
            raise LiteChanged(f"Lite task {gone[0]} is missing; freeze with --reselect")
        chosen = [by_id[task_id] for task_id in ids]
    else:
        chosen = select(pool)
    manifest = {
        "version": 1,
        "seed": SEED,
        "size": SIZE,
        "tasks": [
            {"id": task["id"], "block": task["block"], "sha256": digest(task)} for task in chosen
        ],
    }
    PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", "utf-8")
    return manifest
