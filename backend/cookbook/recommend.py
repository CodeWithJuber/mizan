"""The Cookbook's answer: this machine, the engine that judged it, and the models that fit.

llmfit answers when it is installed (it knows more than MIZAN's estimate); otherwise
MIZAN's own estimate (cookbook.fit) reads the pinned catalogue. Both give the same
shape. Commands are display strings for the administrator to copy: built only from
values that match strict patterns, never run by MIZAN.
"""

from __future__ import annotations

import re
from typing import Any

from cookbook import catalog, hardware, llmfit_cli
from cookbook.fit import fit

# An Ollama model tag, as POST /api/cookbook/pull accepts it.
OLLAMA_TAG = re.compile(r"^[a-z0-9][a-z0-9._/-]{0,120}(:[A-Za-z0-9._-]{1,60})?$")
HF_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}/[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
GGUF_QUANT = re.compile(r"(?:UD-)?(?:Q\d\w*|IQ\d\w*|F16|BF16|F32)")
LICENCE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+_ ,-]{0,79}")
RUN_RANK = {"gpu": 0, "cpu_offload": 1, "cpu": 2}
LIMIT = 50
MOST = 200


def commands(ollama_tag: str | None, gguf_repo: str | None, quant: str) -> list[dict[str, str]]:
    shown = []
    if ollama_tag and OLLAMA_TAG.fullmatch(ollama_tag):
        shown.append({"runtime": "ollama", "command": f"ollama pull {ollama_tag}"})
    if gguf_repo and HF_REPO.fullmatch(gguf_repo) and GGUF_QUANT.fullmatch(quant):
        shown.append({"runtime": "llamacpp", "command": f"llama-server -hf {gguf_repo}:{quant}"})
    return shown


def _row(
    *,
    name: str,
    params_b: float,
    quant: str,
    run_mode: str,
    required: float,
    available: float | None,
    context: int,
    licence: str | None,
    ollama_tag: str | None,
    gguf_repo: str | None,
    category: str,
) -> dict[str, Any]:
    tag = ollama_tag if ollama_tag and OLLAMA_TAG.fullmatch(ollama_tag) else None
    repo = gguf_repo if gguf_repo and HF_REPO.fullmatch(gguf_repo) else None
    return {
        "name": name,
        "params_b": round(params_b, 2),
        "quant": quant,
        "run_mode": run_mode,
        "memory_required_gb": round(required, 2),
        "memory_available_gb": round(available, 2) if available is not None else None,
        "context": context,
        "license": licence if licence and LICENCE.fullmatch(licence) else None,
        "ollama_tag": tag,
        "gguf_repo": repo,
        "category": category,
        "commands": commands(tag, repo, quant),
    }


def from_catalog(hw: dict[str, Any], use_case: str | None) -> tuple[list[dict[str, Any]], str]:
    """MIZAN's own estimate for every catalogue model; ("", reason) when it cannot judge."""
    ram, vram, unified = hardware.budget(hw)
    if ram is None:
        return [], "the server's memory could not be read: set MIZAN_COOKBOOK_RAM_GB"
    rows = []
    for model in catalog.models():
        if use_case and model["category"] != use_case:
            continue
        judged = fit(catalog.architecture(model), ram, vram, unified)
        if judged.run_mode == "too_tight":
            continue
        rows.append(
            _row(
                name=model["name"],
                params_b=model["parameters_raw"] / 1e9,
                quant=judged.quant,
                run_mode=judged.run_mode,
                required=judged.memory_required_gb,
                available=judged.memory_available_gb,
                context=judged.context,
                licence=model.get("license"),
                ollama_tag=None,  # only llmfit knows Ollama's names; never guessed
                gguf_repo=model.get("gguf_repo"),
                category=model["category"],
            )
        )
    # The catalogue is most downloaded first, and the sort is stable.
    rows.sort(key=lambda row: RUN_RANK[row["run_mode"]])
    return rows, ""


def from_llmfit(models: list[llmfit_cli.LlmfitModel], use_case: str | None) -> list[dict[str, Any]]:
    rows = []
    for model in models:
        run_mode = llmfit_cli.RUN_MODES.get(model.run_mode)
        category = model.category.strip().lower()
        if run_mode is None or model.fit_level == "too_tight":
            continue
        if use_case and category != use_case:
            continue
        repo = next((s.repo for s in model.gguf_sources if HF_REPO.fullmatch(s.repo)), None)
        rows.append(
            _row(
                name=model.name[:200],
                params_b=model.params_b,
                quant=(model.best_quant or model.quantization)[:40],
                run_mode=run_mode,
                required=model.memory_required_gb,
                available=model.memory_available_gb,
                context=model.effective_context_length or model.context_length,
                licence=model.license,
                ollama_tag=model.ollama_name,
                gguf_repo=repo,
                category=category if category in catalog.USE_CASES else "general",
            )
        )
    # llmfit's own ranking stands within each run mode.
    rows.sort(key=lambda row: RUN_RANK[row["run_mode"]])
    return rows


async def cookbook(
    use_case: str | None = None, fresh: bool = False, limit: int = LIMIT
) -> dict[str, Any]:
    hw = await hardware.detect(fresh=fresh)
    overrides = (
        hw["available_ram_gb"]["value"] if hw["available_ram_gb"]["source"] == "override" else None,
        hw["vram_gb"]["value"] if hw["vram_gb"]["source"] == "override" else None,
    )
    asked = await llmfit_cli.recommend(*overrides)
    limit = max(1, min(limit, MOST))
    if asked.available:
        rows, engine, version, reason = (
            from_llmfit(asked.models, use_case),
            "llmfit",
            asked.version,
            "",
        )
    else:
        rows, reason = from_catalog(hw, use_case)
        engine, version = "mizan", f"catalogue {catalog.source()['commit'][:12]}"
    source = catalog.source()
    return {
        "hardware": hw,
        "engine": engine,
        "engine_version": version,
        "engine_reason": reason,
        "llmfit": {"available": asked.available, "reason": asked.reason},
        "catalogue": {
            "source": source["repository"],
            "commit": source["commit"],
            "sha256": source["sha256"],
            "licence": source["licence"],
            "count": catalog.load()["count"],
        },
        "models": rows[:limit],
    }
