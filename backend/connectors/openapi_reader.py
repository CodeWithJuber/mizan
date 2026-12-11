"""An OpenAPI document read in a process of its own, bounded in CPU time, memory and
wall time.

A document is outside text a person pastes or links, and reading it is CPU work: a
1.99 MB YAML file took 14.5 s to load, and 14.7 KB of nested ``allOf`` took 13 s to
inline, all on the event loop every chat shares. So the server never reads one
itself. :func:`read` hands the bytes to a fresh interpreter (``python -m
connectors.openapi_reader``) that limits its own CPU time and address space before it
reads anything, runs :func:`openapi.load` and :func:`openapi.read` (with their size,
depth and operation-count bounds), and is killed with its process group when the wall
clock runs out; the event loop only waits on a pipe. A process and not a thread: a
thread inside the YAML parser or a JSON-schema check cannot be stopped at its deadline
(it would keep the CPU and the GIL), has no memory bound, and a crash in libyaml would
take the server with it. The pattern is ``taqwim/reader.py``'s: at most :data:`PARALLEL` readers at once and
one of them per person, so one person's documents can never take every slot; waiting
for a slot is bounded too. What the reader answers is checked before it is believed.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import signal
import sys
import weakref
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path

from connectors import openapi

CPU_SECONDS = 5
WALL_SECONDS = 15.0
MEMORY_BYTES = 1024 * 1024 * 1024
MAX_ANSWER_BYTES = 4_000_000  # 100 tools of at most a few KB of schema each, and room
PARALLEL = 2  # readers at once, per event loop; one of them per person
QUEUE_SECONDS = 30.0  # the longest a read waits for its slot
TOO_COSTLY = "This document is too large or too complex for MIZAN to read"
BUSY = "MIZAN is reading other API documents just now; try again in a minute"

_BACKEND = Path(__file__).resolve().parents[1]
_CODE = re.compile(r"[a-z_]{1,40}")


@dataclass
class _Gates:
    total: asyncio.Semaphore
    people: dict[str, list] = field(default_factory=dict)  # owner -> [lock, users]


_gates: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _Gates] = weakref.WeakKeyDictionary()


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
                raise openapi.OpenApiError(BUSY, "reader_busy") from None
            yield
    finally:
        person[1] -= 1
        if person[1] == 0:
            gates.people.pop(owner, None)


def _stop(process: asyncio.subprocess.Process) -> None:
    """Kill the reader's whole process group (cookbook/hardware.py's way): called before
    it is reaped, so the group id is still its own."""
    killpg = getattr(os, "killpg", None)
    with contextlib.suppress(ProcessLookupError, PermissionError):
        if killpg is not None:
            killpg(process.pid, signal.SIGKILL)
            return
    with contextlib.suppress(ProcessLookupError):
        process.kill()


def _texts(value: object, limit: int) -> list[str]:
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError("not a list of text")
    if not all(isinstance(item, str) for item in value):
        raise ValueError("not a list of text")
    return list(value)


def _operation(row: object) -> openapi.Operation:
    found = openapi.Operation.model_validate(row)
    # The reader ran MIZAN's own code, but its answer is checked as if it had not.
    if found.method not in openapi.METHODS or openapi.path_problem(found.path):
        raise ValueError("not an operation")
    return found


def _answer(output: bytes) -> openapi.Document:
    try:
        if len(output) > MAX_ANSWER_BYTES:
            raise ValueError("too long")
        answer = json.loads(output)
        if not isinstance(answer, dict):
            raise ValueError("not an answer")
        if "error" in answer:
            message, code = answer["error"], answer["code"]
            if not (isinstance(message, str) and isinstance(code, str) and _CODE.fullmatch(code)):
                raise ValueError("not an answer")
            raise openapi.OpenApiError(message[:500], code)
        document = answer["document"]
        operations = document["operations"]
        if not isinstance(operations, list) or not 0 < len(operations) <= openapi.MAX_OPERATIONS:
            raise ValueError("not an answer")
        title, version = document["title"], document["version"]
        if not (isinstance(title, str) and isinstance(version, str)):
            raise ValueError("not an answer")
        return openapi.Document(
            title=title[:60],
            version=version[:40],
            operations=[_operation(row) for row in operations],
            skipped=_texts(document["skipped"], 50),
            servers=_texts(document["servers"], 20),
        )
    except openapi.OpenApiError:
        raise
    except (ValueError, KeyError, TypeError):  # a pydantic ValidationError is a ValueError
        raise openapi.OpenApiError(TOO_COSTLY, "too_costly") from None


async def read(raw: bytes, *, owner: str) -> openapi.Document:
    """The document as :func:`openapi.read` reads :func:`openapi.load`'s data, read in
    a bounded process. Raises OpenApiError: the reader's own refusal, ``too_slow``
    past WALL_SECONDS, ``too_costly`` past its CPU or memory bound, ``reader_busy``
    when no slot frees within QUEUE_SECONDS."""
    if len(raw) > openapi.MAX_SPEC_BYTES:
        raise openapi.OpenApiError(
            f"The document is larger than {openapi.MAX_SPEC_BYTES // 1_000_000} MB", "too_large"
        )
    async with _slot(owner):
        # -E: no PYTHON* variable reaches it; the environment holds no secret either. A
        # session of its own, so stopping its process group stops what it started too.
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-E", "-B", "-m", "connectors.openapi_reader", str(CPU_SECONDS),
            str(MEMORY_BYTES), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, cwd=str(_BACKEND), env={"PATH": os.defpath},
            start_new_session=True,
        )  # fmt: skip
        try:
            output, _ = await asyncio.wait_for(process.communicate(raw), WALL_SECONDS)
        except TimeoutError:
            raise openapi.OpenApiError(
                f"The document took longer than {WALL_SECONDS:g} s to read", "too_slow"
            ) from None
        finally:
            if process.returncode is None:
                _stop(process)
                await process.wait()
    if process.returncode != 0:  # past its CPU or memory bound, or failed
        raise openapi.OpenApiError(TOO_COSTLY, "too_costly")
    return _answer(output)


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
    raw = sys.stdin.buffer.read(openapi.MAX_SPEC_BYTES + 1)
    try:
        document = openapi.read(openapi.load(raw))
    except openapi.OpenApiError as exc:
        answer: dict = {"error": str(exc), "code": exc.code}
    else:
        answer = {
            "document": {
                "title": document.title,
                "version": document.version,
                "operations": [item.model_dump() for item in document.operations],
                "skipped": document.skipped,
                "servers": document.servers,
            }
        }
    sys.stdout.buffer.write(json.dumps(answer).encode())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
