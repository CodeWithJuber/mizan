"""llmfit's own recommendations, used instead of MIZAN's estimate when llmfit is installed.

llmfit (https://github.com/AlexsJones/llmfit, MIT License) measures the machine itself
and knows more than MIZAN's estimate does: tensor parallelism, MoE expert offload,
runtime-specific budgets, Ollama's names for its models. It is used only when
``MIZAN_LLMFIT`` (set by the server's operator, not in the app) names the program's full
path or ``llmfit`` is on the PATH. It runs without a shell, with fixed arguments (the
memory overrides are numbers MIZAN formats), for at most 20 s and 4 MB of output; its
JSON (docs/json-output.md in llmfit) is read by a model that ignores keys it does not
know. A failure is reported with its reason and MIZAN's own estimate answers instead.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from cookbook.hardware import PROBE_SECONDS, run_program

LLMFIT_SECONDS = 20.0
LLMFIT_BYTES = 4 * 1024 * 1024
LIMIT = 50
# llmfit's machine codes (--codes) for run_mode, read as MIZAN's three run modes.
RUN_MODES = {
    "gpu": "gpu",
    "tensor_parallel": "gpu",
    "moe_offload": "cpu_offload",
    "cpu_offload": "cpu_offload",
    "cpu_only": "cpu",
}


class GgufSource(BaseModel):
    model_config = ConfigDict(extra="ignore")
    repo: str = ""


class LlmfitModel(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    params_b: float = 0.0
    context_length: int = 0
    effective_context_length: int = 0
    category: str = "General"
    fit_level: str = ""
    run_mode: str = ""
    best_quant: str | None = None
    quantization: str = ""
    memory_required_gb: float = 0.0
    memory_available_gb: float = 0.0
    license: str | None = None
    ollama_name: str | None = None
    gguf_sources: list[GgufSource] = []


class LlmfitDocument(BaseModel):
    model_config = ConfigDict(extra="ignore")
    models: list[LlmfitModel]


@dataclass
class Recommendation:
    available: bool
    reason: str = ""
    version: str = ""
    models: list[LlmfitModel] = field(default_factory=list)


def program() -> tuple[str | None, str]:
    """The llmfit program's full path, or None and why."""
    configured = os.getenv("MIZAN_LLMFIT", "").strip()
    if configured:
        path = Path(configured)
        if path.is_absolute() and path.is_file() and os.access(path, os.X_OK):
            return str(path), ""
        return None, "MIZAN_LLMFIT is not the full path of a program this server can run"
    found = shutil.which("llmfit")
    return (found, "") if found else (None, "llmfit is not installed")


def size_argument(gigabytes: float) -> str:
    """A size llmfit's parse_memory_size reads: a plain decimal and a unit."""
    return f"{max(gigabytes, 0.0):.2f}G"


async def recommend(ram_gb: float | None = None, vram_gb: float | None = None) -> Recommendation:
    """llmfit's top models for this machine, or why it gave none.

    ``ram_gb``/``vram_gb`` are the administrator's overrides, passed as --ram/--memory.
    """
    path, reason = program()
    if path is None:
        return Recommendation(False, reason)
    version = await run_program([path, "--version"], seconds=PROBE_SECONDS, limit=4096)
    argv = [path, "recommend", "--json", "--codes", "--limit", str(LIMIT)]
    if vram_gb is not None:
        argv += ["--memory", size_argument(vram_gb)]
    if ram_gb is not None:
        argv += ["--ram", size_argument(ram_gb)]
    ran = await run_program(argv, seconds=LLMFIT_SECONDS, limit=LLMFIT_BYTES)
    named = (version.output.strip().splitlines() or [""])[0][:80] if version.ok else ""
    if not ran.ok:
        return Recommendation(False, ran.reason, named)
    try:
        document = LlmfitDocument.model_validate(json.loads(ran.output))
    except (ValueError, RecursionError, ValidationError) as exc:
        return Recommendation(
            False, f"llmfit's answer was not the JSON expected ({type(exc).__name__})", named
        )
    return Recommendation(True, "", named, document.models)
