"""A person's wide research runs: ``private/<sha256(owner)>/wide.sqlite3``.

``runs`` holds each run (the chat it came from, the request, the columns, its state,
what it has cost and its cap) and ``items`` one row per item (its status and, once
done, its cells, each with the link and sentence it came from, and its Isnad grade).
A run also keeps whether it is about the deen (``deen``, ``wide.plan.reading``), read
again whenever its items or columns change. Every connection sets ``secure_delete``, so
an erased run's bytes are overwritten.

Run states: proposed (nothing runs until the person presses Start) → queued → running
→ done | stopped | capped | failed. Item states: waiting → working → done | failed |
skipped. Only this person's file is ever opened, so another person's run id finds
nothing.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

RUN_STATES = ("proposed", "queued", "running", "done", "stopped", "capped", "failed")
ITEM_STATES = ("waiting", "working", "done", "failed", "skipped")
ACTIVE = ("queued", "running")
GRADES = ("sahih", "hasan", "daif", "mawdu")  # Isnad's, as ``tadbir.isnad.GRADES``
CHECKS = ("words", "reading", "unverified", "sources")  # where a run's values stand
FINISHED = ("done", "stopped", "capped", "failed")
REQUEST_CAP = 4000
PAGE_MAX = 200

_lock = threading.RLock()
_ready: set[str] = set()


class WrongState(ValueError):
    """The run is not in a state that allows this (editing a started run, …)."""


class Busy(ValueError):
    """The person already has as many runs working as they may (``runs_per_person``)."""

    def __init__(self, working: int):
        super().__init__(f"{working} wide research runs are working")
        self.working = working


def _folder(owner: str, *, create: bool = True) -> Path:
    root = Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "private"
    folder = root / hashlib.sha256(owner.encode()).hexdigest()
    if create:
        folder.mkdir(parents=True, exist_ok=True)
    return folder


def path(owner: str) -> Path:
    return _folder(owner, create=False) / "wide.sqlite3"


@contextmanager
def _connect(owner: str) -> Iterator[sqlite3.Connection]:
    where = _folder(owner) / "wide.sqlite3"
    with closing(sqlite3.connect(where, timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA secure_delete = ON")
        if str(where) not in _ready:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, chat_id TEXT, request TEXT NOT NULL,
                    columns TEXT NOT NULL, state TEXT NOT NULL, model TEXT NOT NULL,
                    cost_usd REAL NOT NULL DEFAULT 0, cap_usd REAL NOT NULL DEFAULT 0,
                    estimate TEXT, generation INTEGER NOT NULL DEFAULT 0,
                    stopped_by TEXT, error TEXT, notified INTEGER NOT NULL DEFAULT 0,
                    deen TEXT, created REAL NOT NULL, updated REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS runs_created ON runs(created);
                CREATE INDEX IF NOT EXISTS runs_chat ON runs(chat_id);
                CREATE TABLE IF NOT EXISTS items (
                    run_id TEXT NOT NULL, idx INTEGER NOT NULL, name TEXT NOT NULL,
                    context TEXT NOT NULL DEFAULT '', origin TEXT NOT NULL DEFAULT 'found',
                    status TEXT NOT NULL, cells TEXT,
                    error TEXT, cost_usd REAL NOT NULL DEFAULT 0,
                    attempts INTEGER NOT NULL DEFAULT 0, updated REAL NOT NULL,
                    PRIMARY KEY (run_id, idx));
                """
            )
            known = {row[1] for row in conn.execute("PRAGMA table_info(runs)")}
            if "deen" not in known:  # a file from before runs kept their reading
                conn.execute("ALTER TABLE runs ADD COLUMN deen TEXT")
            _ready.add(str(where))
        with conn:
            yield conn


@contextmanager
def _kept(owner: str) -> Iterator[sqlite3.Connection | None]:
    """The person's file only while it is there (None once erased), checked and used under
    the lock: a helper still finishing never writes an erased account's file back."""
    with _lock:
        if not path(owner).exists():
            yield None
            return
        with _connect(owner) as conn:
            yield conn


def _counts(conn: sqlite3.Connection, run_id: str) -> dict[str, int]:
    found = dict.fromkeys(ITEM_STATES, 0)
    for row in conn.execute(
        "SELECT status, COUNT(*) FROM items WHERE run_id = ? GROUP BY status", (run_id,)
    ):
        found[row[0]] = int(row[1])
    return found


def _grades(conn: sqlite3.Connection, run_id: str) -> tuple[dict[str, int], dict[str, int]]:
    """How many of the run's cells carry each Isnad grade (sahih: quoted from MIZAN's
    own Quran and hadith sources; hasan: in its page's own words; da'if: not checked),
    and where the helpers' values stand (``checks``): ``words`` (hasan), ``reading``
    (a yes or no, the helper's reading of its page: da'if with note ``reading``),
    ``unverified`` (the other da'if: no source, not verified, scripture, flagged) and
    ``sources`` (sahih)."""
    found = dict.fromkeys(GRADES, 0)
    checks = dict.fromkeys(CHECKS, 0)
    for grade, note, count in conn.execute(
        "SELECT json_extract(cell.value, '$.grade'), json_extract(cell.value, '$.note'), "
        "COUNT(*) FROM items, json_each(items.cells) AS cell "
        "WHERE items.run_id = ? AND items.cells IS NOT NULL GROUP BY 1, 2",
        (run_id,),
    ):
        if grade not in found:
            continue
        found[grade] += int(count)
        if grade == "sahih":
            checks["sources"] += int(count)
        elif grade == "hasan":
            checks["words"] += int(count)
        elif note == "reading":
            checks["reading"] += int(count)
        else:
            checks["unverified"] += int(count)
    return found, checks


def _public(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    from wide import plan

    found = dict(row)
    found["columns"] = json.loads(found["columns"] or "[]")
    found["estimate"] = json.loads(found["estimate"]) if found.get("estimate") else None
    found["deen"] = json.loads(found["deen"]) if found.get("deen") else None
    found["sources"] = plan.sources_status()  # read now: what the card says before Start
    # Read now, not stored: the columns read as scripture, named on the card before Start.
    kinds = (
        {}
        if found["deen"]
        else plan.scripture_columns(found.get("request") or "", found["columns"])
    )
    named = [
        {"key": c["key"], "name": c["name"], "kind": kinds[c["key"]]}
        for c in found["columns"]
        if c["key"] in kinds
    ]
    found["scripture_columns"] = {
        "columns": named,
        "message": plan.scripture_columns_message([c["name"] for c in named]) if named else "",
    }
    found["notified"] = bool(found["notified"])
    found["counts"] = _counts(conn, found["id"])
    found["total"] = sum(found["counts"].values())
    found["grades"], found["checks"] = _grades(conn, found["id"])
    return found


def _run(conn: sqlite3.Connection, run_id: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    return row


def _item_public(row: sqlite3.Row) -> dict:
    found = dict(row)
    found["cells"] = json.loads(found["cells"]) if found.get("cells") else None
    found.pop("run_id", None)
    return found


def _read(conn: sqlite3.Connection, run_id: str) -> None:
    """Keep whether the run is about the deen (``wide.plan.reading``), read again from
    its request, columns and items each time they change: the run reads it, never
    the person's browser."""
    from wide import plan

    row = _run(conn, run_id)
    if row is None:
        return
    items = [
        {"name": name}
        for (name,) in conn.execute("SELECT name FROM items WHERE run_id = ?", (run_id,))
    ]
    found = plan.reading(row["request"], json.loads(row["columns"] or "[]"), items)
    conn.execute(
        "UPDATE runs SET deen = ? WHERE id = ?",
        (json.dumps(found) if found else None, run_id),
    )


def _put_items(conn: sqlite3.Connection, run_id: str, items: list[dict], now: float) -> None:
    conn.execute("DELETE FROM items WHERE run_id = ?", (run_id,))
    conn.executemany(
        "INSERT INTO items (run_id, idx, name, context, origin, status, updated) "
        "VALUES (?,?,?,?,?,?,?)",
        [
            (
                run_id,
                n,
                item["name"],
                item.get("context") or "",
                item.get("origin") or "found",
                "waiting",
                now,
            )
            for n, item in enumerate(items)
        ],
    )


def create(
    owner: str,
    *,
    chat_id: str | None,
    request: str,
    items: list[dict],
    columns: list[dict],
    model: str,
    estimate: dict | None = None,
    cap: float = 0.0,
) -> dict:
    """A proposed run: kept, shown to the person, and not started."""
    now = time.time()
    run_id = uuid.uuid4().hex
    with _lock, _connect(owner) as conn:
        conn.execute(
            "INSERT INTO runs (id, chat_id, request, columns, state, model, cap_usd, estimate, "
            "created, updated) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                run_id, chat_id, request[:REQUEST_CAP], json.dumps(columns), "proposed",
                model or "", float(cap), json.dumps(estimate) if estimate else None, now, now,
            ),
        )  # fmt: skip
        _put_items(conn, run_id, items, now)
        _read(conn, run_id)
        return _public(conn, _run(conn, run_id))  # type: ignore[arg-type]


def get(owner: str, run_id: str) -> dict | None:
    with _kept(owner) as conn:
        if conn is None:
            return None
        row = _run(conn, run_id)
        return _public(conn, row) if row is not None else None


def rows(owner: str, run_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
    """One page of a run's items, in the order they were given."""
    limit, offset = max(1, min(PAGE_MAX, int(limit))), max(0, int(offset))
    with _kept(owner) as conn:
        if conn is None:
            return []
        return [
            _item_public(row)
            for row in conn.execute(
                "SELECT * FROM items WHERE run_id = ? ORDER BY idx LIMIT ? OFFSET ?",
                (run_id, limit, offset),
            )
        ]


def listing(owner: str, limit: int = 20, offset: int = 0) -> list[dict]:
    """This person's runs, newest first."""
    limit, offset = max(1, min(PAGE_MAX, int(limit))), max(0, int(offset))
    with _kept(owner) as conn:
        if conn is None:
            return []
        return [
            _public(conn, row)
            for row in conn.execute(
                "SELECT * FROM runs ORDER BY created DESC, id LIMIT ? OFFSET ?", (limit, offset)
            ).fetchall()
        ]


def _need(conn: sqlite3.Connection, run_id: str, *states: str) -> sqlite3.Row:
    row = _run(conn, run_id)
    if row is None:
        raise KeyError(run_id)
    if row["state"] not in states:
        raise WrongState(f"The run is {row['state']}")
    return row


def edit(
    owner: str,
    run_id: str,
    *,
    items: list[dict] | None = None,
    columns: list[dict] | None = None,
    estimate: dict | None = None,
) -> dict:
    """Change a proposed run's items or columns (never once it has started)."""
    now = time.time()
    with _lock, _connect(owner) as conn:
        _need(conn, run_id, "proposed")
        if items is not None:
            _put_items(conn, run_id, items, now)
        if columns is not None:
            conn.execute("UPDATE runs SET columns = ? WHERE id = ?", (json.dumps(columns), run_id))
        if estimate is not None:
            conn.execute(
                "UPDATE runs SET estimate = ? WHERE id = ?", (json.dumps(estimate), run_id)
            )
        conn.execute("UPDATE runs SET updated = ? WHERE id = ?", (now, run_id))
        _read(conn, run_id)
        return _public(conn, _run(conn, run_id))  # type: ignore[arg-type]


def _room(conn: sqlite3.Connection, run_id: str, most: int | None) -> None:
    """``Busy`` when the person already has ``most`` other runs queued or running (read
    and changed under one lock, so two presses cannot both pass)."""
    if most is None:
        return
    working = conn.execute(
        "SELECT COUNT(*) FROM runs WHERE state IN (?, ?) AND id != ?", (*ACTIVE, run_id)
    ).fetchone()[0]
    if working >= most:
        raise Busy(working)


def start(owner: str, run_id: str, *, cap: float, estimate: dict, most: int | None = None) -> dict:
    """The person pressed Start: proposed → queued, with the cap fixed now. ``most``:
    how many runs of theirs may work at once (``Busy`` beyond it)."""
    with _lock, _connect(owner) as conn:
        _need(conn, run_id, "proposed")
        _room(conn, run_id, most)
        conn.execute(
            "UPDATE runs SET state = 'queued', cap_usd = ?, estimate = ?, "
            "generation = generation + 1, updated = ? WHERE id = ?",
            (float(cap), json.dumps(estimate), time.time(), run_id),
        )
        return _public(conn, _run(conn, run_id))  # type: ignore[arg-type]


def claim(owner: str, run_id: str) -> dict | None:
    """The next waiting item, now working; None when none waits or the run stopped."""
    with _kept(owner) as conn:
        if conn is None:
            return None
        run = _run(conn, run_id)
        if run is None or run["state"] not in ACTIVE:
            return None
        row = conn.execute(
            "SELECT * FROM items WHERE run_id = ? AND status = 'waiting' ORDER BY idx LIMIT 1",
            (run_id,),
        ).fetchone()
        if row is None:
            return None
        conn.execute(
            "UPDATE items SET status = 'working', attempts = attempts + 1, updated = ? "
            "WHERE run_id = ? AND idx = ?",
            (time.time(), run_id, row["idx"]),
        )
        return {**_item_public(row), "status": "working"}


def finish(
    owner: str,
    run_id: str,
    idx: int,
    status: str,
    *,
    cells: dict | None = None,
    error: str | None = None,
    cost: float = 0.0,
) -> None:
    """An item's outcome; its cost is added to the item and to the run."""
    if status not in ITEM_STATES:
        raise ValueError(f"unknown item status {status!r}")
    now = time.time()
    with _kept(owner) as conn:
        if conn is None:
            return
        conn.execute(
            "UPDATE items SET status = ?, cells = ?, error = ?, cost_usd = cost_usd + ?, "
            "updated = ? WHERE run_id = ? AND idx = ?",
            (
                status, json.dumps(cells) if cells is not None else None, error,
                max(0.0, cost), now, run_id, idx,
            ),
        )  # fmt: skip
        conn.execute(
            "UPDATE runs SET cost_usd = cost_usd + ?, updated = ? WHERE id = ?",
            (max(0.0, cost), now, run_id),
        )


def charge(owner: str, run_id: str, idx: int, cost: float) -> None:
    """What a cut-off item spent (a timeout, a restart), added to it and to the run while
    it stays working: the next attempt resumes it, and the run's cap still holds."""
    if cost <= 0:
        return
    now = time.time()
    with _kept(owner) as conn:
        if conn is None:
            return
        conn.execute(
            "UPDATE items SET cost_usd = cost_usd + ?, updated = ? WHERE run_id = ? AND idx = ?",
            (cost, now, run_id, idx),
        )
        conn.execute(
            "UPDATE runs SET cost_usd = cost_usd + ?, updated = ? WHERE id = ?",
            (cost, now, run_id),
        )


def resume(owner: str, run_id: str) -> int:
    """Items a cut-off attempt left working wait again (finished ones stay)."""
    with _kept(owner) as conn:
        if conn is None:
            return 0
        return conn.execute(
            "UPDATE items SET status = 'waiting', updated = ? WHERE run_id = ? AND "
            "status = 'working'",
            (time.time(), run_id),
        ).rowcount


def waiting(owner: str, run_id: str) -> int:
    with _kept(owner) as conn:
        return _counts(conn, run_id)["waiting"] if conn is not None else 0


def skip_waiting(owner: str, run_id: str, reason: str) -> int:
    with _kept(owner) as conn:
        if conn is None:
            return 0
        return conn.execute(
            "UPDATE items SET status = 'skipped', error = ?, updated = ? WHERE run_id = ? "
            "AND status = 'waiting'",
            (reason, time.time(), run_id),
        ).rowcount


def set_state(
    owner: str,
    run_id: str,
    state: str,
    *,
    stopped_by: str | None = None,
    error: str | None = None,
    only_from: tuple[str, ...] | None = None,
) -> bool:
    """Move the run to ``state`` (only from ``only_from`` when given): moved or not."""
    if state not in RUN_STATES:
        raise ValueError(f"unknown run state {state!r}")
    with _kept(owner) as conn:
        if conn is None:
            return False
        row = _run(conn, run_id)
        if row is None or (only_from is not None and row["state"] not in only_from):
            return False
        conn.execute(
            "UPDATE runs SET state = ?, stopped_by = ?, error = ?, updated = ? WHERE id = ?",
            (state, stopped_by, error, time.time(), run_id),
        )
        return True


def stop(owner: str, run_id: str) -> dict:
    """The person stopped it: nothing waiting starts. Working items end as skipped when
    their helpers are cancelled (``wide.run.cancel``)."""
    with _lock, _connect(owner) as conn:
        _need(conn, run_id, *ACTIVE)
        now = time.time()
        conn.execute(
            "UPDATE runs SET state = 'stopped', stopped_by = 'person', updated = ? WHERE id = ?",
            (now, run_id),
        )
        conn.execute(
            "UPDATE items SET status = 'skipped', error = 'Stopped before it started.', "
            "updated = ? WHERE run_id = ? AND status = 'waiting'",
            (now, run_id),
        )
        return _public(conn, _run(conn, run_id))  # type: ignore[arg-type]


def retry(
    owner: str, run_id: str, *, extra: float = 0.0, most: int | None = None
) -> tuple[dict, int]:
    """Failed and skipped items wait again and a finished run is queued once more (a new
    generation, so the queue takes it as new work): (run, how many wait again). The cap
    is the run's, retries included; ``extra`` is what the person said yes to beyond it.
    Nothing to try again is ``WrongState``; ``most`` other runs working is ``Busy``."""
    with _lock, _connect(owner) as conn:
        row = _need(conn, run_id, *ACTIVE, *FINISHED)
        if row["state"] in FINISHED:
            _room(conn, run_id, most)
        now = time.time()
        count = conn.execute(
            "UPDATE items SET status = 'waiting', error = NULL, updated = ? WHERE run_id = ? "
            "AND status IN ('failed', 'skipped')",
            (now, run_id),
        ).rowcount
        if not count:
            raise WrongState("No failed or skipped rows to try again")
        if row["state"] in FINISHED:
            conn.execute(
                "UPDATE runs SET state = 'queued', stopped_by = NULL, error = NULL, "
                "notified = 0, generation = generation + 1, updated = ? WHERE id = ?",
                (now, run_id),
            )
        if extra > 0:
            conn.execute(
                "UPDATE runs SET cap_usd = cap_usd + ? WHERE id = ?", (float(extra), run_id)
            )
        return _public(conn, _run(conn, run_id)), count  # type: ignore[arg-type]


def mark_notified(owner: str, run_id: str) -> bool:
    """True the first time only: a finished run is told once per generation."""
    with _kept(owner) as conn:
        return conn is not None and (
            conn.execute(
                "UPDATE runs SET notified = 1 WHERE id = ? AND notified = 0", (run_id,)
            ).rowcount
            == 1
        )


def forget_chat(owner: str, chat_id: str) -> list[str]:
    """Mahw: the runs a chat started, with every row, gone (their ids)."""
    if not chat_id:
        return []
    with _kept(owner) as conn:
        if conn is None:
            return []
        ids = [row[0] for row in conn.execute("SELECT id FROM runs WHERE chat_id = ?", (chat_id,))]
        for run_id in ids:
            conn.execute("DELETE FROM items WHERE run_id = ?", (run_id,))
            conn.execute("DELETE FROM runs WHERE id = ?", (run_id,))
        return ids


def delete(owner: str, run_id: str) -> bool:
    with _kept(owner) as conn:
        if conn is None:
            return False
        conn.execute("DELETE FROM items WHERE run_id = ?", (run_id,))
        return conn.execute("DELETE FROM runs WHERE id = ?", (run_id,)).rowcount == 1


def erase(owner: str) -> bool:
    """Account deletion: the person's whole file, gone."""
    where = path(owner)
    with _lock:
        _ready.discard(str(where))
        found = False
        for suffix in ("", "-wal", "-shm", "-journal"):
            target = Path(str(where) + suffix)
            if target.exists():
                target.unlink()
                found = True
        return found


def all_rows(owner: str, run_id: str) -> Iterator[dict]:
    """Every row of a run, a page at a time (for the CSV export)."""
    offset = 0
    while True:
        page = rows(owner, run_id, PAGE_MAX, offset)
        yield from page
        if len(page) < PAGE_MAX:
            return
        offset += PAGE_MAX
