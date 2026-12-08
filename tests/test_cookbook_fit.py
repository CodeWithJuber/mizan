"""The Cookbook's fit estimate, with every expected value worked out by hand.

A 7B model with 32 layers, 8 KV heads of 128 dimensions holds exactly 1 GiB of fp16
KV cache at 8,192 tokens: 2 (K and V) x 32 x 8 x 128 x 8192 x 2 bytes = 2^30 bytes.
"""

import pytest

from cookbook import fit

SEVEN_B = fit.Architecture(params_b=7.0, context_length=32768, layers=32, kv_heads=8, head_dim=128)


@pytest.mark.parametrize(
    ("quant", "ctx", "weights", "kv", "total"),
    [
        ("Q8_0", 8192, 7.35, 1.0, 8.85),
        ("Q6_K", 8192, 5.6, 1.0, 7.1),
        ("Q5_K_M", 8192, 4.76, 1.0, 6.26),
        ("Q4_K_M", 8192, 4.06, 1.0, 5.56),
        ("Q3_K_M", 8192, 3.36, 1.0, 4.86),
        ("Q4_K_M", 4096, 4.06, 0.5, 5.06),
        ("F16", 8192, 14.0, 1.0, 15.5),
        ("unknown-label", 8192, 4.06, 1.0, 5.56),  # counts as Q4_K_M, as in llmfit
    ],
)
def test_the_memory_estimate_is_weights_plus_kv_plus_overhead(quant, ctx, weights, kv, total):
    memory = fit.estimate(7.0, quant, ctx, layers=32, kv_heads=8, head_dim=128)
    assert memory.weights_gb == pytest.approx(weights)
    assert memory.kv_gb == pytest.approx(kv)
    assert memory.overhead_gb == 0.5
    assert memory.total_gb == pytest.approx(total)


def test_without_the_attention_shape_the_kv_cache_uses_llmfits_fallback():
    # 0.000008 x 7 x 8192 = 0.458752
    assert fit.estimate(7.0, "Q4_K_M", 8192).kv_gb == pytest.approx(0.458752)
    # Missing KV heads count as 8, as llmfit does: the same 1 GiB as above.
    assert fit.estimate(7.0, "Q4_K_M", 8192, 32, None, 128).kv_gb == pytest.approx(1.0)


def test_a_mixture_of_experts_counts_every_parameter():
    # 30B total, 3B active: all experts stay in memory, and llmfit's KV fallback reads
    # the total too: 0.000008 x 30 x 8192 = 1.96608.
    memory = fit.estimate(30.0, "Q4_K_M", 8192)
    assert memory.weights_gb == pytest.approx(17.4)
    assert memory.kv_gb == pytest.approx(1.96608)
    assert memory.total_gb == pytest.approx(19.86608)


@pytest.mark.parametrize(
    ("ram", "vram", "unified", "mode", "quant", "ctx", "required", "available"),
    [
        # 24 GB GPU, budget 21.6: Q8_0 at 8.85.
        (16, 24, False, "gpu", "Q8_0", 8192, 8.85, 24),
        # 8 GB GPU, budget 7.2: Q8_0 (8.85) no, Q6_K (7.1) yes.
        (16, 8, False, "gpu", "Q6_K", 8192, 7.1, 8),
        # 6 GB GPU, budget 5.4: every quant at full context before halving: Q3_K_M 4.86.
        (16, 6, False, "gpu", "Q3_K_M", 8192, 4.86, 6),
        # 4 GB GPU, budget 3.6: nothing, even at 4,096 (Q3_K_M 4.36); GPU + RAM = 20.
        (16, 4, False, "cpu_offload", "Q8_0", 8192, 8.85, 20),
        # No GPU: RAM alone.
        (16, None, False, "cpu", "Q8_0", 8192, 8.85, 16),
        (16, 0, False, "cpu", "Q8_0", 8192, 8.85, 16),
        # 4.5 GB RAM: Q3_K_M at 8,192 is 4.86; halved to 4,096 it is 4.36.
        (4.5, None, False, "cpu", "Q3_K_M", 4096, 4.36, 4.5),
        # 4 GB RAM: not even that. Reported at the smallest quant and context.
        (4, None, False, "too_tight", "Q3_K_M", 4096, 4.36, 4),
        # Unified memory (Apple Silicon): 8 GB shared, budget 7.2, Q6_K 7.1 on the GPU.
        (8, 8, True, "gpu", "Q6_K", 8192, 7.1, 8),
        # Unified, 4 GB: no second pool to offload to, so too tight, scored against 4.
        (4, 4, True, "too_tight", "Q3_K_M", 4096, 4.36, 4),
        # Discrete 4 GB GPU with 1 GB RAM: GPU + RAM = 5, Q3_K_M at 8,192 is 4.86.
        (1, 4, False, "cpu_offload", "Q3_K_M", 8192, 4.86, 5),
    ],
)
def test_the_run_mode_and_quant_follow_the_memory(
    ram, vram, unified, mode, quant, ctx, required, available
):
    found = fit.fit(SEVEN_B, ram, vram, unified)
    assert (found.run_mode, found.quant, found.context) == (mode, quant, ctx)
    assert found.memory_required_gb == pytest.approx(required)
    assert found.memory_available_gb == pytest.approx(available)


def test_the_context_is_capped_at_8192_and_halved_once_never_below_1024():
    def contexts(n):
        return fit.contexts_for(fit.Architecture(params_b=1.0, context_length=n))

    assert contexts(131072) == (8192, 4096)
    assert contexts(4096) == (4096, 2048)
    assert contexts(2048) == (2048, 1024)
    assert contexts(2047) == (2047,)  # half (1023) is below 1024
    assert contexts(0) == (8192, 4096)  # unknown: the estimation context


def test_weights_that_come_quantized_run_only_as_they_are():
    awq = fit.Architecture(7.0, 8192, 32, 8, 128, quantization="AWQ-4bit")
    found = fit.fit(awq, 16, 24)
    # 7 x 0.5 + 1 + 0.5 = 5.0
    assert (found.run_mode, found.quant, found.memory_required_gb) == ("gpu", "AWQ-4bit", 5.0)
    assert fit.quants_for(awq) == ("AWQ-4bit",)
    assert fit.quants_for(SEVEN_B) == ("Q8_0", "Q6_K", "Q5_K_M", "Q4_K_M", "Q3_K_M")


def test_a_fit_is_a_plain_record():
    record = fit.fit(SEVEN_B, 16, 24).as_dict()
    assert record["memory"]["kv_gb"] == pytest.approx(1.0)
    assert set(record) == {
        "run_mode",
        "quant",
        "context",
        "memory_required_gb",
        "memory_available_gb",
        "memory",
    }
