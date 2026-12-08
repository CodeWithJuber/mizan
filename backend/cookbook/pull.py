"""Ollama's pull progress, read with a bound (docs/cookbook.md).

Ollama answers ``POST /api/pull`` with one small JSON object per line. MIZAN reads the
bytes itself rather than letting a client buffer whole lines, so a server that sends
a line with no end holds at most ``LINE_BYTES`` (plus one network read) in memory, and
every read must come before one deadline for the whole pull, so steady progress cannot
keep the request open for ever.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterable, AsyncIterator

LINE_BYTES = 8192
# The longest pull MIZAN waits for. A 70B model at Q4 is about 40 GB: roughly an hour
# at 100 Mbit/s, so four hours leaves room for a slow link without waiting for ever.
PULL_SECONDS = 4 * 3600.0


class LineTooLong(Exception):
    """A line longer than ``LINE_BYTES``: not Ollama's progress, so reading stops."""


async def lines(
    chunks: AsyncIterable[bytes], *, limit: int = LINE_BYTES, seconds: float = PULL_SECONDS
) -> AsyncIterator[bytes]:
    """The lines of a byte stream, without their newlines.

    Raises ``LineTooLong`` once one line passes ``limit`` bytes and ``TimeoutError``
    when a read would end after ``seconds`` from the first one. The deadline covers
    only the reads, never the time a caller spends between lines.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + seconds
    reader = aiter(chunks)
    pending = bytearray()
    while True:
        remaining = deadline - loop.time()
        if remaining <= 0:
            raise TimeoutError
        try:
            chunk = await asyncio.wait_for(anext(reader), remaining)
        except StopAsyncIteration:
            break
        *ended, rest = chunk.split(b"\n")
        for part in ended:
            pending += part
            if len(pending) > limit:
                raise LineTooLong
            yield bytes(pending)
            pending.clear()
        pending += rest
        if len(pending) > limit:
            raise LineTooLong
    if pending:
        yield bytes(pending)
