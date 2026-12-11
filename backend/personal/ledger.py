"""Daftar's view of the person's own context: each file of My knowledge, their custom
instructions and each saved prompt, with where it came from, forgettable one by one
(``memory/daftar.py``)."""

from __future__ import annotations

from datetime import UTC, datetime

from personal import instructions, knowledge, prompts, store

_WHERE = {"me": "every chat", "agent": "chats with one of your agents", "project": "a project"}


def _when(stamp: float | None) -> str:
    return datetime.fromtimestamp(stamp, UTC).isoformat() if stamp else ""


def entries(owner: str) -> list[dict]:
    if not store.exists(owner):
        return []
    found: list[dict] = []
    files, _total = knowledge.listing(owner, limit=200)
    for item in files:
        kind = item["scope"].partition(":")[0]
        found.append(
            {
                "id": f"knowledge:{item['id']}",
                "kind": "knowledge",
                "content": f"{item['name']} ({item['chunks']} passages, used in "
                f"{_WHERE.get(kind, 'your chats')})",
                "source": {
                    "kind": "upload",
                    "label": "a file you uploaded",
                    "scope": item["scope"],
                },
                "created": _when(item["created"]),
                "last_used": "",
                "expires": "",
                "editable": False,
                "forgettable": True,
            }
        )
    mine = instructions.get(owner)
    if mine["about"] or mine["style"]:
        found.append(
            {
                "id": "instructions:mine",
                "kind": "instructions",
                "content": "\n".join(part for part in (mine["about"], mine["style"]) if part)
                + ("" if mine["enabled"] else " (off)"),
                "source": {"kind": "manual", "label": "your custom instructions"},
                "created": _when(mine["updated"]),
                "last_used": "",
                "expires": "",
                "editable": False,
                "forgettable": True,
            }
        )
    saved, _count = prompts.listing(owner, limit=200)
    for item in saved:
        found.append(
            {
                "id": f"prompt:{item['id']}",
                "kind": "prompt",
                "content": f"/{item['name']}: {item['text'][:300]}",
                "source": {"kind": "manual", "label": "a prompt you saved"},
                "created": _when(item["created"]),
                "last_used": "",
                "expires": "",
                "editable": False,
                "forgettable": True,
            }
        )
    return found


def forget(owner: str, ids: list[str]) -> tuple[dict[str, int], list[dict]]:
    """Forget the chosen entries: (how many of each kind, Mahw's receipts for files)."""
    counts = {"knowledge": 0, "instructions": 0, "prompt": 0}
    receipts: list[dict] = []
    for entry in ids:
        kind, _, key = entry.partition(":")
        if kind == "knowledge":
            receipt = knowledge.remove(owner, key)
            if receipt is not None:
                counts["knowledge"] += 1
                receipts.append(receipt)
        elif kind == "instructions" and instructions.clear(owner):
            counts["instructions"] += 1
        elif kind == "prompt" and prompts.remove(owner, key):
            counts["prompt"] += 1
    return counts, receipts
