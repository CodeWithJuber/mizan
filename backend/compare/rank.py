"""The Compare leaderboard: Bradley–Terry strengths with ties (docs/compare.md).

Each blind round a person voted on becomes pairwise results. A round of k models with a
winner gives the winner a win over each of the other k − 1 models; the others are not
compared with each other (the vote says nothing about their order). A tie gives a tie
between every pair in the round.

The model is Bradley & Terry (1952) with ties after Davidson (1970, JASA 65:317): for
models i and j with strengths π_i, π_j and a tie parameter ν ≥ 0,

    P(i beats j) = π_i / D,   P(tie) = ν √(π_i π_j) / D,   D = π_i + π_j + ν √(π_i π_j).

It is fitted by maximum likelihood with minorisation–maximisation updates in the manner
of Hunter (2004, Ann. Stat. 32:384): −log D is minorised by its tangent and √(π_i π_j)
bounded by the arithmetic mean, which separates the strengths:

    π_i ← W_i / Σ_j n_ij (1 + ν/2 · √(π_j / π_i)) / D_ij
    ν   ← T / Σ_{i<j} n_ij √(π_i π_j) / D_ij

where W_i is i's wins plus half its ties, n_ij the comparisons of i and j, and T all
ties. No step lowers the likelihood. It stops when no value moves by more than 1e-9 of
itself, or after 10,000 iterations. Strengths are reported as log π, with the geometric
mean of π at 1 (the log scores sum to zero).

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
MAX_ITERATIONS = 10_000
TOLERANCE = 1e-9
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
    games = wins + wins.T + ties
    scores = wins.sum(axis=1) + ties.sum(axis=1) / 2
    all_ties = float(np.triu(ties, 1).sum())
    strengths = np.ones(len(wins))
    if start is not None:
        strengths[:size] = start
    tie_param = 1.0 if all_ties > 0 else 0.0
    for _ in range(MAX_ITERATIONS):
        spread = np.sqrt(np.outer(strengths, strengths))
        joint = strengths[:, None] + strengths[None, :] + tie_param * spread
        lean = np.sqrt(strengths[None, :] / strengths[:, None])
        updated = scores / (games * (1 + tie_param / 2 * lean) / joint).sum(axis=1)
        if pseudo:
            updated[size] = 1.0  # the virtual average model keeps its strength
        else:
            updated /= np.exp(np.log(updated).mean())
        next_tie = 0.0
        if all_ties > 0:
            spread = np.sqrt(np.outer(updated, updated))
            joint = updated[:, None] + updated[None, :] + tie_param * spread
            next_tie = all_ties / float(np.triu(games * spread / joint, 1).sum())
        change = float(np.max(np.abs(updated - strengths) / strengths))
        if tie_param > 0:
            change = max(change, abs(next_tie - tie_param) / tie_param)
        strengths, tie_param = updated, next_tie
        if change < TOLERANCE:
            break
    logs = np.log(strengths[:size])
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
