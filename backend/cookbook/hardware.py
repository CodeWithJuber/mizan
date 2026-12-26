"""What this server has to run a local model on: memory, cores, CPU and GPUs.

Memory comes from psutil; GPUs from ``nvidia-smi``, ``rocm-smi`` and, on macOS,
``sysctl``. Every probe runs an installed program by its full path with fixed
arguments (no shell, nothing a person typed), with no secrets in its environment, for
at most 2 s and 64 KB of output. A probe that fails is reported as unavailable with its
reason, never as zero memory. Each value says where it came from: ``probe`` or
``override`` (MIZAN_COOKBOOK_RAM_GB, MIZAN_COOKBOOK_VRAM_GB). Measurements are kept for
5 minutes. Memory is in GiB (1024³ bytes), as llmfit reports it.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
import platform
import shutil
import signal
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROBE_SECONDS = 2.0
PROBE_BYTES = 64 * 1024
REAP_SECONDS = 2.0  # to read away what a stopped program left in its pipe
CACHE_SECONDS = 300.0
GIB = 1024**3
MIB_PER_GIB = 1024
# What a probed program may see of MIZAN's environment: never its keys or tokens.
PROBE_ENVIRONMENT = ("PATH", "HOME", "LD_LIBRARY_PATH", "TMPDIR")

_cache: tuple[float, dict[str, Any]] | None = None


@dataclass(frozen=True)
class Ran:
    ok: bool
    output: str = ""
    reason: str = ""


class _TooLong(Exception):
    pass


def probe_environment() -> dict[str, str]:
    kept = {name: os.environ[name] for name in PROBE_ENVIRONMENT if os.environ.get(name)}
    return {**kept, "LANG": "C", "LC_ALL": "C"}


async def _read_bounded(stream: asyncio.StreamReader, limit: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while chunk := await stream.read(65536):
        size += len(chunk)
        if size > limit:
            raise _TooLong
        chunks.append(chunk)
    return b"".join(chunks)


def _stop(process: asyncio.subprocess.Process) -> None:
    """Kill the program and everything it started: it runs in a session of its own, so
    its process group is its own (called before it is reaped, so the group id is still
    its own)."""
    killpg = getattr(os, "killpg", None)
    with contextlib.suppress(ProcessLookupError, PermissionError):
        if killpg is not None:
            killpg(process.pid, signal.SIGKILL)
            return
    with contextlib.suppress(ProcessLookupError):
        process.kill()


async def _reap(process: asyncio.subprocess.Process, stdout: asyncio.StreamReader) -> None:
    """Stop the program and wait for it. ``wait()`` also waits for its output pipe to
    close; output left unread past the reader's buffer pauses that pipe, so its end is
    never read and Python 3.11 waited forever. What is left is read away first."""
    _stop(process)
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(_discard(stdout), REAP_SECONDS)
    await process.wait()


async def _discard(stream: asyncio.StreamReader) -> None:
    while await stream.read(65536):
        pass


async def _finish(
    stdout: asyncio.StreamReader, process: asyncio.subprocess.Process, limit: int
) -> tuple[bytes, int]:
    output = await _read_bounded(stdout, limit)
    return output, await process.wait()


async def run_program(
    argv: Sequence[str], *, seconds: float = PROBE_SECONDS, limit: int = PROBE_BYTES
) -> Ran:
    """Run ``argv`` (its first item a full path) without a shell, bounded in time and
    output. One deadline covers writing and exiting. ``ok`` only for exit status 0 with
    the whole output read."""
    name = Path(argv[0]).name
    try:
        process = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=probe_environment(),
            start_new_session=True,
        )
    except OSError as exc:
        return Ran(False, reason=f"{name} could not start ({type(exc).__name__})")
    assert process.stdout is not None  # stdout=PIPE
    try:
        output, code = await asyncio.wait_for(_finish(process.stdout, process, limit), seconds)
    except TimeoutError:
        await _reap(process, process.stdout)
        return Ran(False, reason=f"{name} gave no answer within {seconds:g} s")
    except _TooLong:
        await _reap(process, process.stdout)
        return Ran(False, reason=f"{name} wrote more than {limit // 1024} KB")
    if code != 0:
        return Ran(False, reason=f"{name} exited with status {code}")
    return Ran(True, output.decode("utf-8", "replace"))


async def probe(program: str, *args: str) -> Ran:
    """Run an installed program by its full path; not installed is a reason, not a failure
    to hide."""
    path = shutil.which(program)
    if not path:
        return Ran(False, reason=f"{program} is not installed")
    return await run_program([path, *args])


def _number(text: str) -> float | None:
    try:
        value = float(text.strip())
    except ValueError:
        return None
    return value if math.isfinite(value) and value >= 0 else None


def parse_nvidia(output: str) -> list[dict[str, Any]]:
    """``name, memory.total, memory.free`` in MiB, one GPU a line (csv, noheader, nounits)."""
    gpus = []
    for line in output.splitlines():
        parts = [part.strip() for part in line.rsplit(",", 2)]
        if len(parts) != 3 or not parts[0]:
            continue
        total, free = _number(parts[1]), _number(parts[2])
        if not total:
            continue
        gpus.append(
            {
                "name": parts[0][:120],
                "vendor": "nvidia",
                "vram_gb": round(total / MIB_PER_GIB, 2),
                "free_vram_gb": round(free / MIB_PER_GIB, 2) if free is not None else None,
            }
        )
    return gpus


def parse_rocm(output: str) -> list[dict[str, Any]]:
    """rocm-smi's JSON: one object per card, VRAM totals in bytes."""
    try:
        cards = json.loads(output)
    except (ValueError, RecursionError):  # nested past the parser's depth: not rocm-smi
        return []
    gpus = []
    for card in cards.values() if isinstance(cards, dict) else []:
        if not isinstance(card, dict):
            continue
        total = _number(str(card.get("VRAM Total Memory (B)", "")))
        used = _number(str(card.get("VRAM Total Used Memory (B)", "")))
        if not total:
            continue
        name = next(
            (
                str(card[key])
                for key in ("Card Series", "Card series", "Card SKU", "Card model", "Card Model")
                if card.get(key)
            ),
            "AMD GPU",
        )
        # More used than the card has is not a reading of free memory.
        free = total - used if used is not None and used <= total else None
        gpus.append(
            {
                "name": name[:120],
                "vendor": "amd",
                "vram_gb": round(total / GIB, 2),
                "free_vram_gb": round(free / GIB, 2) if free is not None else None,
            }
        )
    return gpus


def _cpu_name() -> str:
    try:
        with open("/proc/cpuinfo", "rb") as handle:
            text = handle.read(PROBE_BYTES).decode("utf-8", "replace")
    except OSError:
        text = ""
    for line in text.splitlines():
        if line.lower().startswith("model name") and ":" in line:
            return line.split(":", 1)[1].strip()[:120]
    return platform.processor()[:120]


async def _measure() -> dict[str, Any]:
    """Probe the machine (no overrides applied)."""
    measured: dict[str, Any] = {"probes": [], "gpus": []}
    try:
        import psutil

        memory = psutil.virtual_memory()
        measured["ram_gb"] = round(memory.total / GIB, 2)
        measured["available_ram_gb"] = round(memory.available / GIB, 2)
        measured["cpu_cores"] = psutil.cpu_count(logical=True)
        measured["cpu_physical_cores"] = psutil.cpu_count(logical=False)
    except Exception as exc:  # noqa: BLE001 - reported as unavailable, never as zero
        measured["memory_reason"] = f"psutil could not read memory ({type(exc).__name__})"
    measured["cpu_name"] = _cpu_name()
    apple = platform.system() == "Darwin" and platform.machine() == "arm64"
    if platform.system() == "Darwin":
        ran = await probe("sysctl", "-n", "hw.memsize")
        measured["probes"].append({"name": "sysctl", "ok": ran.ok, "reason": ran.reason})
        size = _number(ran.output) if ran.ok else None
        if apple and size:
            # Apple Silicon: the GPU uses the system's memory (unified).
            measured["gpus"].append(
                {
                    "name": "Apple Silicon",
                    "vendor": "apple",
                    "vram_gb": round(size / GIB, 2),
                    "free_vram_gb": None,
                }
            )
            measured["unified_memory"] = True
    for program, args, parse in (
        (
            "nvidia-smi",
            ("--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"),
            parse_nvidia,
        ),
        ("rocm-smi", ("--showproductname", "--showmeminfo", "vram", "--json"), parse_rocm),
    ):
        ran = await probe(program, *args)
        found = parse(ran.output) if ran.ok else []
        reason = ran.reason or ("" if found else f"{program} reported no GPU")
        measured["probes"].append({"name": program, "ok": bool(found), "reason": reason})
        measured["gpus"].extend(found)
    return measured


def _float_setting(name: str) -> float | None:
    text = os.getenv(name, "").strip()
    return _number(text) if text else None


def _field(value: Any, source: str = "probe", reason: str = "") -> dict[str, Any]:
    if value is None:
        return {"value": None, "source": source, "available": False, "reason": reason}
    return {"value": value, "source": source, "available": True, "reason": None}


def describe(measured: dict[str, Any], measured_at: float) -> dict[str, Any]:
    """The measurement with the administrator's overrides applied, each value with its
    source."""
    ram_override = _float_setting("MIZAN_COOKBOOK_RAM_GB")
    vram_override = _float_setting("MIZAN_COOKBOOK_VRAM_GB")
    memory_reason = str(measured.get("memory_reason") or "")
    if ram_override is not None:
        ram = _field(ram_override, "override")
        available = _field(ram_override, "override")
    else:
        ram = _field(measured.get("ram_gb"), reason=memory_reason)
        available = _field(measured.get("available_ram_gb"), reason=memory_reason)
    gpus = list(measured.get("gpus") or [])
    unified = bool(measured.get("unified_memory"))
    if vram_override is not None:
        vram = _field(vram_override, "override")
    elif gpus:
        # The largest card: MIZAN does not assume a model is split across GPUs.
        vram = _field(max(float(gpu["vram_gb"]) for gpu in gpus))
    else:
        reasons = "; ".join(p["reason"] for p in measured.get("probes", []) if p.get("reason"))
        vram = _field(None, reason=f"no GPU found ({reasons})" if reasons else "no GPU found")
    vendor = str(gpus[0]["vendor"]) if gpus else ""
    backend = {"nvidia": "cuda", "amd": "rocm", "apple": "metal"}.get(vendor, "cpu")
    if vram_override is not None:
        # Planning for another machine: a GPU of unknown kind, or none at 0.
        backend = "cpu" if vram_override == 0 else (backend if gpus else "gpu")
    cores = measured.get("cpu_cores")
    return {
        "ram_gb": ram,
        "available_ram_gb": available,
        "vram_gb": vram,
        "cpu_cores": _field(cores, reason="psutil could not count the cores"),
        "cpu_physical_cores": _field(
            measured.get("cpu_physical_cores"), reason="psutil could not count the cores"
        ),
        "cpu_name": _field(measured.get("cpu_name") or None, reason="the CPU gave no name"),
        "gpus": gpus,
        "unified_memory": unified and vram_override is None,
        "backend": backend,
        "probes": list(measured.get("probes") or []),
        "measured_at": measured_at,
    }


async def detect(fresh: bool = False) -> dict[str, Any]:
    """This machine, measured at most every 5 minutes (``fresh`` measures now)."""
    global _cache
    if fresh or _cache is None or time.time() - _cache[0] > CACHE_SECONDS:
        _cache = (time.time(), await _measure())
    measured_at, measured = _cache
    return describe(measured, measured_at)


def budget(hardware: dict[str, Any]) -> tuple[float | None, float | None, bool]:
    """(available RAM, GPU memory or None for no GPU, unified) for the fit estimate."""
    ram = hardware["available_ram_gb"]["value"]
    vram = hardware["vram_gb"]["value"]
    return (
        float(ram) if ram is not None else None,
        float(vram) if vram else None,
        bool(hardware.get("unified_memory")),
    )
