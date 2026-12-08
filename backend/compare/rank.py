"""The Compare leaderboard: Bradley–Terry strengths with ties (docs/compare.md).

Each blind round a person voted on becomes pairwise results. A round of k models with a
winner gives the winner a win over each of the other k − 1 models; the others are not
compared with each other (the vote says nothing about their order). A tie gives a tie
between every pair in the round.

The model is Bradley & Terry (1952) with ties after Davidson (1970, JASA 65:317): for
models i and j with strengths π_i, π_j and a tie parameter ν ≥ 0,

    P(i beats j) = π_i / D,   P(tie) = ν √(π_i π_j) / D,   D = π_i + π_j + ν √(π_i π_j).

It is fitted by maximum likelihood with Newton's method in θ = log π and λ = log ν. In
those coordinates the log-likelihood is concave: each log D is a log-sum-exp of three
affine terms (θ_i, θ_j, λ + (θ_i + θ_j)/2), so its Hessian is minus the sum over pairs of
n_ij times the covariance of those terms' gradients under (P(i wins), P(j wins), P(tie)).
One strength is held at its place (the virtual model's, or the first model's), so the
maximum is unique wherever it is finite. Far from the maximum log D is nearly linear and
its curvature says little, so no step moves any value by more than 2 (a factor e² in π
or ν; a simple trust region), the gradient's direction stands in where Newton's does not
rise (a numerically singular Hessian), and each step is halved until it raises the
likelihood enough (Armijo): the fit converges from any start. It stops when no value
moves by more than 1e-10 (in log, so of itself), or after 100 steps.

Minorisation–maximisation updates (Hunter 2004, Ann. Stat. 32:384) were used first and
were replaced: their step for ν closes only about 2/(T + 2) of the gap when most of the
T + 2 comparisons are ties, so a board of ties took thousands of steps per fit and
stopped short of the maximum. Strengths are reported as log π, with the geometric mean
of π at 1 (the log scores sum to zero).

A model with no win and no tie has no finite strength; it is left out and listed as
unrated with its counts. When the rest still has no finite fit (some model never beat,
through a chain of wins, a model that beat it: a model that only wins, one model alone,
or only ties), every fitted model gets 0.5 wins and 0.5 losses against a virtual
average model of strength 1, and the board says so (``pseudo_count``).

Intervals are the 2.5–97.5 percentiles of log π over 200 bootstrap resamples of the
rounds, drawn with a fixed seed: an approximation, not an exact interval.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from itertools import combinations
from typing import Any

import numpy as np

SEED = 1952
RESAMPLES = 200
MAX_ITERATIONS = 100
TOLERANCE = 1e-10
# Armijo's sufficient-increase fraction and the most halvings of one step.
ARMIJO = 1e-4
HALVINGS = 60
# The longest step in any of log π or log ν.
STEP_CAP = 2.0
# Wins and losses each model is given against the virtual average model when needed.
PSEUDO = 0.5

Round = Mapping[str, Any]


def _models_of(round_: Round) -> list[str]:
    """The round's distinct models, in label order."""
    return list(dict.fromkeys(str(model) for model in round_.get("models") or []))


def _tally(rounds: Sequence[Round]) -> dict[str, dict[str, int]]:
    """Rounds, wins, losses and ties of each model, counted per round."""
    tally: dict[str, dict[str, int]] = {}
    for round_ in rounds:
        models = _models_of(round_)
        winner = round_.get("winner")
        for model in models:
            row = tally.setdefault(model, {"rounds": 0, "wins": 0, "losses": 0, "ties": 0})
            row["rounds"] += 1
            if winner is None:
                row["ties"] += 1
            elif model == winner:
                row["wins"] += 1
            elif winner in models:
                row["losses"] += 1
    return tally


def _comparisons(rounds: Sequence[Round], index: dict[str, int]) -> np.ndarray:
    """One row per pairwise result between fitted models: (round, i, j, tie). For a win,
    i beat j."""
    rows: list[tuple[int, int, int, int]] = []
    for number, round_ in enumerate(rounds):
        models = [index[m] for m in _models_of(round_) if m in index]
        winner = round_.get("winner")
        if winner is None:
            rows += [(number, i, j, 1) for i, j in combinations(models, 2)]
        elif winner in index:
            best = index[str(winner)]
            rows += [(number, best, other, 0) for other in models if other != best]
    return np.array(rows, dtype=np.int64).reshape(-1, 4)


def _matrices(results: np.ndarray, size: int, weights: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Wins (row beat column) and ties (symmetric) of each pair, each result weighted by
    how often its round was drawn."""
    wins = np.zeros((size, size))
    ties = np.zeros((size, size))
    if len(results):
        weight = weights[results[:, 0]]
        decided = results[:, 3] == 0
        np.add.at(wins, (results[decided, 1], results[decided, 2]), weight[decided])
        np.add.at(ties, (results[~decided, 1], results[~decided, 2]), weight[~decided])
    return wins, ties + ties.T


def _reaches_all(edges: np.ndarray) -> bool:
    seen = {0}
    todo = [0]
    while todo:
        for nxt in np.flatnonzero(edges[todo.pop()]):
            if int(nxt) not in seen:
                seen.add(int(nxt))
                todo.append(int(nxt))
    return len(seen) == len(edges)


def _needs_pseudo_count(wins: np.ndarray) -> bool:
    """True unless every model beat every other through some chain of wins (Hunter 2004,
    Assumption 1), the condition for a finite fit. A tie does not count: with ν free,
    two models where one never beat the other fit best as their strength ratio and ν
    grow without bound together."""
    if len(wins) < 2:
        return True
    edges = wins > 0
    return not (_reaches_all(edges) and _reaches_all(edges.T))


class _Pairs:
    """The pairs that met, with each one's wins both ways and ties, and the Davidson
    log-likelihood with its gradient and Hessian in (θ, λ)."""

    def __init__(self, wins: np.ndarray, ties: np.ndarray) -> None:
        first, second = np.triu_indices(len(wins), 1)
        games = wins[first, second] + wins[second, first] + ties[first, second]
        met = games > 0
        self.size = len(wins)
        self.first, self.second, self.games = first[met], second[met], games[met]
        self.won = wins[first, second][met]
        self.lost = wins[second, first][met]
        self.tied = ties[first, second][met]
        self.free_tie = bool(self.tied.sum() > 0)

    def _terms(self, theta: np.ndarray, lam: float):
        a, b = theta[self.first], theta[self.second]
        if not self.free_tie:
            log_d = np.logaddexp(a, b)
            return a, b, None, log_d
        c = lam + (a + b) / 2
        return a, b, c, np.logaddexp(np.logaddexp(a, b), c)

    def loglik(self, theta: np.ndarray, lam: float) -> float:
        a, b, c, log_d = self._terms(theta, lam)
        value = self.won * a + self.lost * b - self.games * log_d
        if c is not None:
            value = value + self.tied * c
        return float(value.sum())

    def gradient_hessian(self, theta: np.ndarray, lam: float) -> tuple[np.ndarray, np.ndarray]:
        """Over θ_0…θ_{m−1} and λ (last). −log D's Hessian is the covariance of the three
        terms' gradients (e_i, e_j, (e_i + e_j)/2 + e_λ) under (p_i, p_j, q)."""
        a, b, c, log_d = self._terms(theta, lam)
        p_i, p_j = np.exp(a - log_d), np.exp(b - log_d)
        q = np.exp(c - log_d) if c is not None else np.zeros_like(p_i)
        mean_i, mean_j = p_i + q / 2, p_j + q / 2
        n, last = self.games, self.size
        first, second = self.first, self.second
        gradient = np.zeros(last + 1)
        np.add.at(gradient, first, self.won + self.tied / 2 - n * mean_i)
        np.add.at(gradient, second, self.lost + self.tied / 2 - n * mean_j)
        gradient[last] = float((self.tied - n * q).sum())
        hessian = np.zeros((last + 1, last + 1))
        tie_col = np.full_like(first, last)
        for rows, cols, cov in (
            (first, first, p_i + q / 4 - mean_i**2),
            (second, second, p_j + q / 4 - mean_j**2),
            (first, second, q / 4 - mean_i * mean_j),
            (second, first, q / 4 - mean_i * mean_j),
            (first, tie_col, q / 2 - mean_i * q),
            (tie_col, first, q / 2 - mean_i * q),
            (second, tie_col, q / 2 - mean_j * q),
            (tie_col, second, q / 2 - mean_j * q),
        ):
            np.add.at(hessian, (rows, cols), -n * cov)
        hessian[last, last] = -float((n * (q - q * q)).sum())
        return gradient, hessian


def _ascent_step(hessian: np.ndarray, gradient: np.ndarray) -> np.ndarray:
    """Newton's step −H⁻¹g, or the gradient where that does not rise (H numerically
    singular), shortened to STEP_CAP in its longest coordinate."""
    try:
        step = np.linalg.solve(-hessian, gradient)
    except np.linalg.LinAlgError:
        step = np.linalg.lstsq(-hessian, gradient, rcond=None)[0]
    if not (np.all(np.isfinite(step)) and float(gradient @ step) > 0):
        step = gradient
    longest = float(np.max(np.abs(step)))
    return step * (STEP_CAP / longest) if longest > STEP_CAP else step


def _fit(
    wins: np.ndarray, ties: np.ndarray, start: np.ndarray | None = None
) -> tuple[np.ndarray, float, bool]:
    """log π (geometric mean of π at 1), ν, and whether the pseudo-count was used."""
    size = len(wins)
    pseudo = _needs_pseudo_count(wins)
    if pseudo:
        wins = np.pad(wins, ((0, 1), (0, 1)))
        ties = np.pad(ties, ((0, 1), (0, 1)))
        wins[:size, size] = PSEUDO
        wins[size, :size] = PSEUDO
    pairs = _Pairs(wins, ties)
    # The held strength: the virtual average model at 1, or else the first model.
    held = size if pseudo else 0
    theta = np.zeros(len(wins))
    if start is not None:
        theta[:size] = np.log(start)
    theta -= theta[held]
    lam = 0.0
    free = [k for k in range(len(wins)) if k != held]
    if pairs.free_tie:
        free.append(len(wins))  # λ
    current = pairs.loglik(theta, lam)
    for _ in range(MAX_ITERATIONS):
        gradient, hessian = pairs.gradient_hessian(theta, lam)
        step = np.zeros(len(wins) + 1)
        step[free] = _ascent_step(hessian[np.ix_(free, free)], gradient[free])
        rise = float(gradient @ step)
        if not (np.all(np.isfinite(step)) and rise > 0):
            break  # the gradient is zero: at the maximum
        scale = 1.0
        for _ in range(HALVINGS):
            trial_theta, trial_lam = theta + scale * step[:-1], lam + scale * step[-1]
            trial = pairs.loglik(trial_theta, trial_lam)
            if np.isfinite(trial) and trial >= current + ARMIJO * scale * rise:
                break
            scale /= 2
        else:
            break  # no step raises the likelihood: at the maximum
        theta, lam, current = trial_theta, trial_lam, trial
        if scale * float(np.max(np.abs(step))) < TOLERANCE:
            break
    logs = theta[:size]
    tie_param = float(np.exp(lam)) if pairs.free_tie else 0.0
    return logs - logs.mean(), tie_param, pseudo


def leaderboard(
    rounds: Sequence[Round], *, seed: int = SEED, resamples: int = RESAMPLES
) -> dict[str, Any]:
    """``{models: [{model, score, low, high, rounds, wins, losses, ties}], tie_param,
    rounds, unrated, pseudo_count}``, models sorted by score (log π), best first."""
    tally = _tally(rounds)
    rated = sorted(m for m, row in tally.items() if row["wins"] or row["ties"])
    unrated = [
        {"model": model, **tally[model]}
        for model in sorted(tally)
        if not (tally[model]["wins"] or tally[model]["ties"])
    ]
    if not rated:
        return {
            "models": [],
            "tie_param": 0.0,
            "rounds": len(rounds),
            "unrated": unrated,
            "pseudo_count": False,
        }
    index = {model: number for number, model in enumerate(rated)}
    results = _comparisons(rounds, index)
    once = np.ones(len(rounds))
    logs, tie_param, pseudo = _fit(*_matrices(results, len(rated), once))

    # The fitted models stay the same in every resample; one whose wins were not drawn
    # gets the pseudo-count there, so each resample gives every model a finite value.
    rng = np.random.default_rng(seed)
    start = np.exp(logs)
    draws = np.empty((resamples, len(rated)))
    for number in range(resamples):
        drawn = np.bincount(rng.integers(0, len(rounds), len(rounds)), minlength=len(rounds))
        draws[number], _, _ = _fit(*_matrices(results, len(rated), drawn.astype(float)), start)
    low, high = np.percentile(draws, [2.5, 97.5], axis=0) if resamples else (logs, logs)

    models: list[dict[str, Any]] = [
        {
            "model": model,
            "score": round(float(logs[i]), 6),
            "low": round(float(low[i]), 6),
            "high": round(float(high[i]), 6),
            **tally[model],
        }
        for i, model in enumerate(rated)
    ]
    models.sort(key=lambda row: (-row["score"], row["model"]))
    return {
        "models": models,
        "tie_param": round(tie_param, 6),
        "rounds": len(rounds),
        "unrated": unrated,
        "pseudo_count": pseudo,
    }
