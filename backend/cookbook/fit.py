"""Will a model run here, and how: the memory a model needs at a quantization and context.

The estimate is ported from llmfit (https://github.com/AlexsJones/llmfit, MIT License,
Copyright (c) 2026 Alex Jones), ``llmfit-core/src/models.rs`` at commit
95bfc5abfa21944cce647339c0ad2d3494980473: ``quant_bpp``, ``estimate_memory_gb_with_kv``,
``kv_cache_gb`` (its plain-attention paths) and ``best_quant_for_budget_with``, and the
8,192-token estimation context of ``fit.rs``. The run modes are MIZAN's simpler reading
of llmfit's: no tensor parallelism, no MoE expert offload, no runtime-specific budgets
(docs/cookbook.md says what that leaves out). Everything here is a pure function.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

# Bytes per parameter (llmfit's quant_bpp); an unknown label counts as Q4_K_M, as there.
BYTES_PER_PARAMETER: dict[str, float] = {
    "F32": 4.0,
    "F16": 2.0,
    "BF16": 2.0,
    "Q8_0": 1.05,
    "Q6_K": 0.80,
    "Q5_K_M": 0.68,
    "Q4_K_M": 0.58,
    "Q4_0": 0.58,
    "Q3_K_M": 0.48,
    "Q2_K": 0.37,
    "MXFP4": 0.55,
    "mlx-4bit": 0.55,
    "mlx-8bit": 1.0,
    "AWQ-4bit": 0.5,
    "AWQ-8bit": 1.0,
    "GPTQ-Int4": 0.5,
    "GPTQ-Int8": 1.0,
    "AutoRound-4bit": 0.5,
    "AutoRound-8bit": 1.0,
}
DEFAULT_BYTES_PER_PARAMETER = 0.58
# Best quality first: llmfit's hierarchy without its last step (Q2_K), so MIZAN never
# recommends a quant below Q3_K_M.
QUANTS = ("Q8_0", "Q6_K", "Q5_K_M", "Q4_K_M", "Q3_K_M")
OVERHEAD_GB = 0.5  # runtime context and buffers (llmfit)
ESTIMATION_CONTEXT = 8192  # llmfit's DEFAULT_ESTIMATION_CTX: runtimes rarely use more
SHORTEST_CONTEXT = 1024  # llmfit halves the context once, never below this
GPU_SHARE = 0.9  # a model on the GPU leaves a tenth of its memory free
KV_BYTES = 2.0  # an fp16 KV cache
GIB = 1024**3
RUN_MODES = ("gpu", "cpu_offload", "cpu", "too_tight")


@dataclass(frozen=True)
class Memory:
    weights_gb: float
    kv_gb: float
    overhead_gb: float
    total_gb: float


@dataclass(frozen=True)
class Architecture:
    params_b: float
    context_length: int
    layers: int | None = None
    kv_heads: int | None = None
    head_dim: int | None = None
    # The weights' own quantization when they come quantized (AWQ, GPTQ, MLX…): they
    # run only as they are. Empty for GGUF, which is offered at every level of QUANTS.
    quantization: str = ""


@dataclass(frozen=True)
class Fit:
    run_mode: str
    quant: str
    context: int
    memory_required_gb: float
    memory_available_gb: float | None
    memory: Memory

    def as_dict(self) -> dict:
        return asdict(self)


def bytes_per_parameter(quant: str) -> float:
    return BYTES_PER_PARAMETER.get(quant, DEFAULT_BYTES_PER_PARAMETER)


def kv_cache_gb(
    params_b: float, ctx: int, layers: int | None, kv_heads: int | None, head_dim: int | None
) -> float:
    """The KV cache at ``ctx`` tokens: per layer when the shape is known, else llmfit's
    coarse fallback on the total parameter count (also for a mixture of experts)."""
    if layers and head_dim:
        heads = kv_heads or 8
        return 2.0 * heads * head_dim * ctx * KV_BYTES * layers / GIB
    return 0.000008 * params_b * ctx


def estimate(
    params_b: float,
    quant: str,
    ctx: int,
    layers: int | None = None,
    kv_heads: int | None = None,
    head_dim: int | None = None,
) -> Memory:
    """Weights + KV cache + runtime overhead, in GiB. Weights count every parameter:
    a mixture of experts keeps all its experts in memory."""
    weights = params_b * bytes_per_parameter(quant)
    kv = kv_cache_gb(params_b, ctx, layers, kv_heads, head_dim)
    return Memory(weights, kv, OVERHEAD_GB, weights + kv + OVERHEAD_GB)


def quants_for(model: Architecture) -> tuple[str, ...]:
    return (model.quantization,) if model.quantization else QUANTS


def contexts_for(model: Architecture) -> tuple[int, ...]:
    first = max(1, min(int(model.context_length or ESTIMATION_CONTEXT), ESTIMATION_CONTEXT))
    half = first // 2
    return (first, half) if half >= SHORTEST_CONTEXT else (first,)


def best_within(model: Architecture, budget_gb: float) -> tuple[str, int, Memory] | None:
    """The best quant within the budget at the estimation context, else at half of it
    (llmfit's best_quant_for_budget_with)."""
    for ctx in contexts_for(model):
        for quant in quants_for(model):
            memory = estimate(
                model.params_b, quant, ctx, model.layers, model.kv_heads, model.head_dim
            )
            if memory.total_gb <= budget_gb:
                return quant, ctx, memory
    return None


def fit(
    model: Architecture,
    ram_gb: float,
    vram_gb: float | None,
    unified: bool = False,
) -> Fit:
    """How ``model`` runs with ``ram_gb`` of available RAM and ``vram_gb`` of GPU memory
    (None or 0: no GPU). On unified memory (Apple Silicon) the GPU's memory is the
    system's, so nothing is offloaded to a second pool.

    gpu: the whole model in GPU memory, within 90% of it. cpu_offload: in GPU memory
    and RAM together. cpu: no GPU, in RAM. too_tight: none of these, reported at the
    smallest quant and context tried.
    """
    gpu = vram_gb if vram_gb and vram_gb > 0 else None
    if gpu is not None:
        found = best_within(model, gpu * GPU_SHARE)
        if found:
            return _fit("gpu", found, gpu)
        if not unified:
            pool = gpu + max(ram_gb, 0.0)
            found = best_within(model, pool)
            if found:
                return _fit("cpu_offload", found, pool)
        available = gpu if unified else gpu + max(ram_gb, 0.0)
    else:
        found = best_within(model, max(ram_gb, 0.0))
        if found:
            return _fit("cpu", found, ram_gb)
        available = ram_gb
    quant = quants_for(model)[-1]
    ctx = contexts_for(model)[-1]
    memory = estimate(model.params_b, quant, ctx, model.layers, model.kv_heads, model.head_dim)
    return Fit("too_tight", quant, ctx, round(memory.total_gb, 2), round(available, 2), memory)


def _fit(run_mode: str, found: tuple[str, int, Memory], available: float) -> Fit:
    quant, ctx, memory = found
    return Fit(run_mode, quant, ctx, round(memory.total_gb, 2), round(available, 2), memory)
