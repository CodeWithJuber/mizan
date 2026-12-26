"""Wazn (وزن): the cheapest model that is ready for the work, and a stronger one when it fails.

Cost-aware readiness, measured on MIZAN's own verified outcomes: an admin
lists candidate models for Lisan, cheapest first (``MIZAN_LISAN_MODELS``).
For each kind of work and model, MIZAN keeps a Beta posterior of how often
the work verified. A call goes to the cheapest model whose sampled success
reaches the readiness level (``MIZAN_LISAN_READINESS``, default 0.7); each
failed attempt at the same work moves one step to a stronger model instead
of asking the same model again. With no list, Lisan uses the agent's model.
When the user attached an image to the turn (Basar), only models that read
images are candidates, as far as the provider's catalog says.

An agent's own work on a project starts the same way (``student``): the cheapest
ready model does what MIZAN then checks itself, and the agent's own model, the
teacher, repairs what failed the checks.
"""

from __future__ import annotations

import os
import random
from typing import Any

from core.adaptive import BetaEstimator

from .tajdid import CONTRACTS, store

_PRIOR = {"alpha": 2.0, "beta": 1.0, "prior_alpha": 2.0, "prior_beta": 1.0, "forgetting": 0.99}
_RNG = random.Random()
# An agent's work on a project, which MIZAN checks file by file and with its tests.
PROJECT_WORK = "agent:project"


def models() -> list[str]:
    raw = os.getenv("MIZAN_LISAN_MODELS", "")
    return [name.strip() for name in raw.split(",") if name.strip()][:6]


def _candidates() -> list[str]:
    listed = models()
    from perception import basar

    if not basar.current():
        return listed
    from providers import accepts_images

    seeing = [model for model in listed if accepts_images(model) is not False]
    return seeing or listed


def readiness() -> float:
    try:
        return min(0.99, max(0.05, float(os.getenv("MIZAN_LISAN_READINESS", "0.7"))))
    except ValueError:
        return 0.7


def _key(task: str, model: str) -> str:
    return f"wazn:{task}:{model}"


def _posterior(task: str, model: str) -> BetaEstimator:
    try:
        return BetaEstimator.from_dict(store().get(_key(task, model)), **_PRIOR)
    except Exception:  # noqa: BLE001
        return BetaEstimator(**_PRIOR)


def estimate(task: str, model: str) -> float:
    """How often this model's work of this kind has verified, so far."""
    return float(_posterior(task, model).mean)


def _ready(task: str, candidates: list[str], rng: random.Random | None) -> int | None:
    """The index of the cheapest candidate whose sampled success reaches the level."""
    generator = rng or _RNG
    level = readiness()
    for index, model in enumerate(candidates):
        posterior = _posterior(task, model)
        sample = generator.betavariate(max(posterior.alpha, 1e-6), max(posterior.beta, 1e-6))
        if sample >= level:
            return index
    return None


def student(task: str, own: str | None, rng: random.Random | None = None) -> str | None:
    """The cheapest ready model listed before the agent's ``own``, or None: then the
    agent's own model does the work itself."""
    candidates = _candidates()
    if own in candidates:
        candidates = candidates[: candidates.index(own)]
    index = _ready(task, candidates, rng)
    return None if index is None else candidates[index]


def choose(task: str, attempt: int, default: str | None, rng: random.Random | None = None) -> Any:
    """The model for this call: cheapest ready one, one step stronger per failed attempt."""
    candidates = _candidates()
    if not candidates or not task:
        return default
    ready = _ready(task, candidates, rng)
    start = len(candidates) - 1 if ready is None else ready
    return candidates[min(start + max(0, attempt), len(candidates) - 1)]


def stronger(model: str | None) -> str | None:
    """The next stronger listed model after this one, or None when Wazn does not
    route it (no list, a model not on it) or it is already the strongest."""
    candidates = _candidates()
    if not model or model not in candidates:
        return None
    index = candidates.index(model)
    return candidates[index + 1] if index + 1 < len(candidates) else None


def record(task: str, model: str | None, worked: bool) -> None:
    if not model or model not in models():
        return
    try:
        store().put(_key(task, model), _posterior(task, model).update(worked).to_dict())
    except Exception:  # noqa: BLE001
        pass


def report() -> list[dict]:
    rows = []
    for task in (PROJECT_WORK, *CONTRACTS):
        for model in models():
            posterior = _posterior(task, model)
            rows.append(
                {
                    "task": task,
                    "model": model,
                    "success": round(float(posterior.mean), 3),
                    "evidence": round(float(posterior.evidence), 2),
                }  # fmt: skip
            )
    return rows
