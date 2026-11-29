"""EGGROLL: evolution strategies with low-rank perturbations, no backpropagation.

After Sarkar, Fellows, Duque et al., "Evolution Strategies at the Hyperscale"
(arXiv:2511.16652): Algorithm 1 (rank-r search matrices E = A·Bᵀ/√r, the update
M ← M + α·mean(E·f)) and appendix H.2 (antithetic pairs, fitness shaped to
sign(f⁺ − f⁻)).

Why MIZAN has it: its own models are judged by things backpropagation cannot follow —
whether the reader's decision is right, whether a gate's e-value grows. ES optimises
any score of the model, differentiable or not. Here it tunes the Ruh reader's linear
layers directly for decision accuracy on labelled reads.

How it runs here (a CPU, a model of a few million parameters):

- A population of N members is N/2 antithetic pairs: member 2k is M + σE_k, member
  2k+1 is M − σE_k. A_k (out × r) and B_k (in × r) are drawn N(0, 1) from a generator
  seeded by (seed, step, pair, layer), so nothing is stored: every E is rebuilt from its
  seed for the update, and the same seed gives the same weights bit for bit.
- A member is applied as a forward hook on each chosen ``nn.Linear``
  (y += ±σ/√r · (x·B)·Aᵀ), so no full perturbed matrix is ever formed: the paper's
  batched-LoRA idea. The paper's speed comes from running many members in one GPU
  batch; here members run one after another, and the low rank keeps each cheap.
- Each pair's fitness is shaped to sign(f⁺ − f⁻) (or the centred difference), and each
  layer moves by α/(N/2) · Σ_k s_k E_k: a rank-N/2·r update from rank-r samples.

Nothing here installs a model. A tuned reader serves only after the reader's own
pre-registered gate passes, like any other version (docs/ruh-reader.md).
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import torch
from torch import nn

Fitness = Callable[[nn.Module], float]


@dataclass(frozen=True)
class Settings:
    population: int = 32  # members per step (antithetic pairs: even)
    sigma: float = 0.01  # perturbation scale
    rank: int = 4  # r of each E = A·Bᵀ/√r
    lr: float = 0.01  # α
    shaping: str = "sign"  # "sign" (H.2) or "centred" (pair differences / their spread)

    def __post_init__(self) -> None:
        if self.population < 2 or self.population % 2:
            raise ValueError("population is an even number of at least 2 (antithetic pairs)")
        if self.rank < 1 or self.sigma <= 0 or self.lr <= 0:
            raise ValueError("rank ≥ 1, sigma > 0 and lr > 0")
        if self.shaping not in {"sign", "centred"}:
            raise ValueError('shaping is "sign" or "centred"')


def targets(model: nn.Module, skip: Sequence[str] = ()) -> list[tuple[str, nn.Linear]]:
    """The linear layers ES moves (named ones in ``skip`` stay as they are)."""
    return [
        (name, module)
        for name, module in model.named_modules()
        if isinstance(module, nn.Linear) and not any(name.startswith(s) for s in skip)
    ]


def _shape_of(layer: nn.Linear) -> tuple[int, int]:
    return int(layer.weight.shape[0]), int(layer.weight.shape[1])


def _generator(seed: int, step: int, pair: int, layer: int) -> torch.Generator:
    key = hashlib.sha256(f"eggroll:{seed}:{step}:{pair}:{layer}".encode()).digest()
    return torch.Generator().manual_seed(int.from_bytes(key[:8], "big") >> 1)


def factors(
    seed: int, step: int, pair: int, layer: int, shape: tuple[int, int], rank: int
) -> tuple[torch.Tensor, torch.Tensor]:
    """A (out × r) and B (in × r) of one pair's perturbation of one layer."""
    out, inn = shape
    generator = _generator(seed, step, pair, layer)
    a = torch.randn(out, rank, generator=generator)
    b = torch.randn(inn, rank, generator=generator)
    return a, b


@contextmanager
def perturbed(
    layers: Sequence[tuple[str, nn.Linear]],
    seed: int,
    step: int,
    pair: int,
    sign: int,
    settings: Settings,
) -> Iterator[None]:
    """The model as member (pair, sign): each layer's output gets ±σ/√r·(x·B)·Aᵀ."""
    scale = sign * settings.sigma / math.sqrt(settings.rank)
    handles = []
    for index, (_name, layer) in enumerate(layers):
        a, b = factors(seed, step, pair, index, _shape_of(layer), settings.rank)
        a = a.to(layer.weight.dtype)
        b = b.to(layer.weight.dtype)

        def hook(_module: nn.Module, inputs: tuple, output: torch.Tensor, a=a, b=b) -> Any:
            return output + scale * ((inputs[0] @ b) @ a.T)

        handles.append(layer.register_forward_hook(hook))
    try:
        yield
    finally:
        for handle in handles:
            handle.remove()


def _shape(diffs: list[float], how: str) -> list[float]:
    if how == "sign":
        return [float((d > 0) - (d < 0)) for d in diffs]
    spread = math.sqrt(sum(d * d for d in diffs) / len(diffs)) or 1.0
    return [d / spread for d in diffs]


def step(
    model: nn.Module,
    fitness: Fitness,
    settings: Settings,
    *,
    seed: int,
    index: int,
    skip: Sequence[str] = (),
) -> dict:
    """One EGGROLL update of ``model`` in place; returns what the population saw."""
    layers = targets(model, skip)
    pairs = settings.population // 2
    plus: list[float] = []
    minus: list[float] = []
    with torch.no_grad():
        for pair in range(pairs):
            with perturbed(layers, seed, index, pair, +1, settings):
                plus.append(float(fitness(model)))
            with perturbed(layers, seed, index, pair, -1, settings):
                minus.append(float(fitness(model)))
        shaped = _shape([p - m for p, m in zip(plus, minus, strict=True)], settings.shaping)
        for layer_index, (_name, layer) in enumerate(layers):
            shape = _shape_of(layer)
            update = torch.zeros(shape, dtype=torch.float32)
            for pair, weight in enumerate(shaped):
                if weight:
                    a, b = factors(seed, index, pair, layer_index, shape, settings.rank)
                    update += weight * (a @ b.T)
            update /= math.sqrt(settings.rank) * pairs
            layer.weight += (settings.lr * update).to(layer.weight.dtype)
    return {
        "step": index,
        "mean_fitness": (sum(plus) + sum(minus)) / (2 * pairs),
        "best": max(plus + minus),
        "moved": sum(1 for s in shaped if s),
        "pairs": pairs,
    }


def tune(
    model: nn.Module,
    fitness: Fitness,
    settings: Settings,
    steps: int,
    *,
    seed: int = 0,
    skip: Sequence[str] = (),
    report: Callable[[dict], None] | None = None,
) -> list[dict]:
    """``steps`` EGGROLL updates; each step's population summary, and the model's own
    fitness after it (``fitness``)."""
    history = []
    for index in range(steps):
        seen = step(model, fitness, settings, seed=seed, index=index, skip=skip)
        with torch.no_grad():
            seen["fitness"] = float(fitness(model))
        history.append(seen)
        if report is not None:
            report(seen)
    return history


def decision_accuracy(reads: Sequence[Any], languages: Sequence[str], fit: Any) -> Fitness:
    """The share of labelled reads whose combined posterior (Lughah × the reader) picks
    the true language: the reader's gate measures this, and no gradient reaches it."""
    from . import score_reads

    def accuracy(model: nn.Module) -> float:
        score_reads(model, reads, languages)
        right = 0
        for read in reads:
            row = read.combined(fit)
            right += int(max(range(len(row)), key=row.__getitem__) == read.truth)
        return right / max(1, len(reads))

    return accuracy
