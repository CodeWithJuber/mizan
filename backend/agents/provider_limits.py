"""Wall-clock provider budgets, independent of SDK socket inactivity timers."""

import math
import os
import time
from contextvars import ContextVar, Token
from dataclasses import dataclass


def bounded_seconds(name: str, default: float, *, minimum: float, maximum: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
        if not math.isfinite(value):
            raise ValueError("non-finite duration")
    except ValueError:
        value = default
    return max(minimum, min(value, maximum))


@dataclass(frozen=True)
class ProviderLimits:
    first_progress: float
    progress: float
    total: float
    # Silence allowed while a thinking block is open: the model is thinking, and
    # with hidden thinking nothing streams until the block closes.
    thinking: float = 300.0


def buffered_first_progress() -> float:
    """First-progress wait for providers without native deltas.

    They report nothing until the whole answer exists (a cold GPU worker or a
    long local generation), so they get a longer, separately bounded wait.
    """
    return bounded_seconds("MIZAN_LLM_BUFFERED_FIRST_PROGRESS_SECONDS", 180, minimum=1, maximum=900)


def provider_limits() -> ProviderLimits:
    # Sixty seconds of silence matches the default SDK I/O budget. Streamed
    # reasoning is progress (the model is working); comments and keepalives
    # are not, and the total budget bounds every call. Inside an open thinking
    # block silence is the model thinking, allowed longer, never past the total.
    return ProviderLimits(
        bounded_seconds("MIZAN_LLM_FIRST_PROGRESS_SECONDS", 60, minimum=1, maximum=180),
        bounded_seconds("MIZAN_LLM_PROGRESS_SECONDS", 60, minimum=1, maximum=180),
        bounded_seconds("MIZAN_LLM_MAX_CALL_SECONDS", 600, minimum=1, maximum=1800),
        bounded_seconds("MIZAN_LLM_THINKING_SECONDS", 300, minimum=1, maximum=1800),
    )


class ProviderDeadlineExceeded(TimeoutError):
    def __init__(self, phase: str):
        self.phase = phase
        super().__init__("The response model exceeded its configured wait limit")


def chat_run_seconds() -> float:
    return bounded_seconds("MIZAN_CHAT_RUN_SECONDS", 1800, minimum=30, maximum=7200)


# When the run that is executing started and must end (``time.monotonic()``), bound where
# the chat route sets its ``asyncio.timeout``: the agent loop's budget warnings read it.
_RUN_WINDOW: ContextVar[tuple[float, float] | None] = ContextVar("mizan_run_window", default=None)


def run_window() -> tuple[float, float] | None:
    """(start, deadline) of the executing run on the monotonic clock, None when unbound."""
    return _RUN_WINDOW.get()


def run_deadline() -> float | None:
    """The executing run's deadline on the monotonic clock, or None when unbound."""
    window = _RUN_WINDOW.get()
    return window[1] if window else None


class run_clock:  # noqa: N801 - used like a function: ``with run_clock(seconds):``
    """Bind the run's deadline, ``seconds`` from now, for ``with`` or ``async with``."""

    def __init__(self, seconds: float):
        self.seconds = float(seconds)
        self._token: Token[tuple[float, float] | None] | None = None

    def __enter__(self) -> "run_clock":
        start = time.monotonic()
        self._token = _RUN_WINDOW.set((start, start + self.seconds))
        return self

    def __exit__(self, *exc: object) -> None:
        if self._token is not None:
            _RUN_WINDOW.reset(self._token)
            self._token = None

    async def __aenter__(self) -> "run_clock":
        return self.__enter__()

    async def __aexit__(self, *exc: object) -> None:
        self.__exit__(*exc)
