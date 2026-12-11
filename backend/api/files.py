"""Files (docs/tasks-and-files.md): one list of what a person's agents made (chat
artifacts, with their versions) and the documents they saved (Writing), newest first.

Pure merging only: the route in ``api/main.py`` reads each store for its owner (both
stores filter by owner on every read) and checks which chats can still be opened.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

MAX_OFFSET = 5000  # deeper pages read too many rows of each store to merge


def _when(value: Any) -> datetime:
    """An ISO time as an aware datetime; an unreadable one sorts last."""
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _artifact(row: dict) -> dict:
    return {
        "kind": "artifact",
        "id": row["id"],
        "title": row["title"],
        "type": row["kind"],
        "language": row.get("language"),
        "version": row.get("version"),
        "chat_id": row.get("session_id") or None,
        "updated": row["updated_at"],
    }


def _document(row: dict) -> dict:
    found = row.get("source")
    source = found if isinstance(found, dict) else {}
    return {
        "kind": "document",
        "id": row["id"],
        "title": row["title"],
        "type": "markdown",
        "language": None,
        "version": None,
        "chat_id": str(source.get("chat_id") or "") or None,
        "updated": row["updated"],
    }


def merge(
    artifacts: list[dict], documents: list[dict], *, limit: int, offset: int
) -> tuple[list[dict], int | None]:
    """One page of both lists, newest first by time (artifacts are dated to the
    second and Writing to the microsecond, so their strings do not sort together),
    and where the next page starts (None at the end). Each list must hold at least
    its first ``offset + limit + 1`` rows."""
    items = [_artifact(row) for row in artifacts] + [_document(row) for row in documents]
    items.sort(key=lambda item: _when(item["updated"]), reverse=True)
    page = items[offset : offset + limit]
    return page, (offset + limit if len(items) > offset + limit else None)
