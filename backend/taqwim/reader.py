"""A calendar read in a process of its own, bounded in CPU time, memory and wall time.

A feed is outside text, and expanding its recurrences can cost far more than its
size says: a rule no day satisfies (``FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30``) sends the
expansion library on to the year 9999 looking for one, about 3 s of CPU per event, and
no estimate made before expanding catches every such rule. So the server never expands
a feed itself. :func:`read_one` (an ICS feed) and :func:`read_many` (a CalDAV answer,
one calendar per event) hand the bytes to a fresh interpreter (``python -m
taqwim.reader``) that limits its own CPU time and address space before it reads
anything and is killed when the wall clock runs out. The event loop only waits on a
pipe. At most :data:`PARALLEL` readers run at once and one of them per person, so one
person's feeds can never take every slot; waiting for a slot is bounded too.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import os
import re
import sys
import weakref
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from . import ics

CPU_SECONDS = 10
WALL_SECONDS = 20.0
MEMORY_BYTES = 1024 * 1024 * 1024
MAX_EVENTS = 10_000  # of one read, all its calendars together
PARALLEL = 2  # readers at once, per event loop; one of them per person
QUEUE_SECONDS = 30.0  # the longest a read waits for its slot
TOO_COSTLY = "This calendar is too large or too complex for MIZAN to read"
BUSY = "MIZAN is reading other calendars just now; try again in a minute"

_BACKEND = Path(__file__).resolve().parents[1]
# Line ends as icalendar reads them (CRLF, LF or a lone CR), trailing blanks allowed.
_EVENT = re.compile(rb"(?:^|[\r\n])BEGIN:VEVENT[ \t]*(?=[\r\n]|$)", re.IGNORECASE)
_FOLD = re.compile(rb"(?:\r\n|\r|\n)[ \t]")
_FIELDS = {"uid": str, "start": str, "end": str, "all_day": bool, "title": str,
           "location": str, "notes": str}  # fmt: skip


@dataclass
class _Gates:
    total: asyncio.Semaphore
    people: dict[str, list] = field(default_factory=dict)  # owner -> [lock, users]


_gates: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _Gates] = weakref.WeakKeyDictionary()


def event_count(data: bytes) -> int:
    """How many events a calendar holds, counted on its unfolded lines."""
    return len(_EVENT.findall(_FOLD.sub(b"", data)))


def _gate() -> _Gates:
    loop = asyncio.get_running_loop()
    gates = _gates.get(loop)
    if gates is None:
        gates = _gates[loop] = _Gates(asyncio.Semaphore(PARALLEL))
    return gates


@contextlib.asynccontextmanager
async def _slot(owner: str) -> AsyncIterator[None]:
    """Hold one of the PARALLEL slots, and the person's own one, waiting at most
    QUEUE_SECONDS for both."""
    gates = _gate()
    person = gates.people.setdefault(owner, [asyncio.Lock(), 0])
    person[1] += 1
    try:
        async with contextlib.AsyncExitStack() as held:
            try:
                async with asyncio.timeout(QUEUE_SECONDS):
                    await held.enter_async_context(person[0])
                    await held.enter_async_context(gates.total)
            except TimeoutError:
                raise ics.IcsError(BUSY) from None
            yield
    finally:
        person[1] -= 1
        if person[1] == 0:
            gates.people.pop(owner, None)


def _occurrence(row: object) -> ics.Occurrence:
    if not isinstance(row, dict) or set(row) != set(_FIELDS):
        raise ValueError("not an occurrence")
    if any(type(row[name]) is not kind for name, kind in _FIELDS.items()):
        raise ValueError("not an occurrence")
    return ics.Occurrence(**row)


def _answer(output: bytes, count: int) -> tuple[list[ics.Occurrence], int, list[str]]:
    try:
        answer = json.loads(output)
        rows, skipped, errors = answer["occurrences"], answer["skipped"], answer["errors"]
        if not (
            isinstance(rows, list)
            and type(skipped) is int
            and isinstance(errors, list)
            and len(errors) == count
        ):
            raise ValueError("not an answer")
        found = [_occurrence(row) for row in rows[: ics.MAX_OCCURRENCES]]
    except (ValueError, KeyError, TypeError):
        raise ics.IcsError(TOO_COSTLY) from None
    return found, skipped, [str(error) if error else "" for error in errors]


async def _run(
    calendars: list[bytes], start: date, end: date, zone: ZoneInfo, owner: str
) -> tuple[list[ics.Occurrence], int, list[str]]:
    """(the occurrences of every calendar in time order, at most ``ics.MAX_OCCURRENCES``;
    events left out; for each calendar, why it is not an iCalendar, or "")."""
    if not calendars:
        return [], 0, []
    if sum(event_count(data) for data in calendars) > MAX_EVENTS:
        raise ics.IcsError(
            f"This calendar has more than {MAX_EVENTS:,} events; MIZAN reads calendars up to "
            "that size"
        )
    async with _slot(owner):
        request = json.dumps(  # built only once a slot is held: no queue of copies
            {
                "start": start.isoformat(),
                "end": end.isoformat(),
                "zone": zone.key or "UTC",
                "calendars": [base64.b64encode(data).decode() for data in calendars],
            }
        ).encode()
        # -E: no PYTHON* variable reaches it; the environment holds no secret either.
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-E", "-B", "-m", "taqwim.reader", str(CPU_SECONDS),
            str(MEMORY_BYTES), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, cwd=str(_BACKEND), env={"PATH": os.defpath},
        )  # fmt: skip
        try:
            # What the reader writes is bounded by what it reads: at most
            # MAX_OCCURRENCES occurrences, each of bounded text (ics.clean).
            output, _ = await asyncio.wait_for(process.communicate(request), WALL_SECONDS)
        except TimeoutError:
            raise ics.IcsError(
                f"This calendar took longer than {WALL_SECONDS:g} s to read"
            ) from None
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
    if process.returncode != 0:  # past its CPU or memory bound, or failed
        raise ics.IcsError(TOO_COSTLY)
    return _answer(output, len(calendars))


async def read_one(
    data: bytes, start: date, end: date, zone: ZoneInfo, *, owner: str = ""
) -> tuple[list[ics.Occurrence], int]:
    """One ICS feed, as :func:`ics.read` reads it; IcsError when it cannot be read."""
    found, skipped, errors = await _run([data], start, end, zone, owner)
    if errors[0]:
        raise ics.IcsError(errors[0])
    return found, skipped


async def read_many(
    calendars: list[bytes], start: date, end: date, zone: ZoneInfo, *, owner: str = ""
) -> tuple[list[ics.Occurrence], int]:
    """Several calendars as one (a CalDAV answer): one that is not an iCalendar is
    counted with the events left out."""
    found, skipped, errors = await _run(calendars, start, end, zone, owner)
    return found, skipped + sum(1 for error in errors if error)


# ── The reader process ──────────────────────────────────────────────────


def _limit(cpu_seconds: int, memory_bytes: int) -> None:
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if sys.platform.startswith("linux"):  # macOS does not enforce an address-space limit
        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))


def main(argv: list[str]) -> int:
    _limit(int(argv[0]), int(argv[1]))
    request = json.loads(sys.stdin.buffer.read())
    start, end = date.fromisoformat(request["start"]), date.fromisoformat(request["end"])
    zone = ZoneInfo(request["zone"])
    found: list = []
    skipped = 0
    errors: list[str | None] = []
    for encoded in request["calendars"]:
        try:
            occurrences, left_out = ics.timed(base64.b64decode(encoded), start, end, zone)
        except ics.IcsError as exc:
            errors.append(str(exc))
            continue
        found.extend(occurrences)
        skipped += left_out
        errors.append(None)
    found.sort(key=lambda pair: pair[0])
    answer = {
        "occurrences": [item.to_dict() for _when, item in found[: ics.MAX_OCCURRENCES]],
        "skipped": skipped,
        "errors": errors,
    }
    sys.stdout.buffer.write(json.dumps(answer).encode())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
