"""The Compare leaderboard's model (backend/compare/rank.py, docs/compare.md): Bradley–Terry
with ties (Davidson 1970) fitted by minorisation–maximisation (Hunter 2004), with
bootstrap percentile intervals over rounds."""

import math

import pytest

from compare import rank


def won(winner, *others):
    return {"models": [winner, *others], "winner": winner, "tie": False}


def tied(*models):
    return {"models": list(models), "winner": None, "tie": True}


def by_model(board):
    return {row["model"]: row for row in board["models"]}


def test_two_models_three_to_one_without_ties_is_a_strength_ratio_of_three():
    board = rank.leaderboard([won("model-a", "model-b")] * 3 + [won("model-b", "model-a")])
    rows = by_model(board)
    assert math.exp(rows["model-a"]["score"] - rows["model-b"]["score"]) == pytest.approx(
        3, rel=1e-6
    )
    # The geometric mean of the strengths is 1: the log scores sum to zero.
    assert rows["model-a"]["score"] + rows["model-b"]["score"] == pytest.approx(0, abs=1e-9)
    assert board["tie_param"] == 0
    assert board["rounds"] == 4 and board["unrated"] == [] and board["pseudo_count"] is False
    assert [row["model"] for row in board["models"]] == ["model-a", "model-b"]
    assert (rows["model-a"]["wins"], rows["model-a"]["losses"], rows["model-a"]["ties"]) == (
        3,
        1,
        0,
    )
    assert rows["model-b"]["rounds"] == 4


def test_two_models_with_ties_match_davidsons_closed_form():
    # For two models the fit is saturated: pi_a/pi_b = w/l and nu = t / sqrt(w l).
    rounds = (
        [won("model-a", "model-b")] * 3
        + [won("model-b", "model-a")]
        + [tied("model-a", "model-b")] * 2
    )
    board = rank.leaderboard(rounds)
    rows = by_model(board)
    assert math.exp(rows["model-a"]["score"] - rows["model-b"]["score"]) == pytest.approx(
        3, rel=1e-6
    )
    assert board["tie_param"] == pytest.approx(2 / math.sqrt(3), rel=1e-6)
    assert rows["model-a"]["ties"] == 2 and rows["model-b"]["ties"] == 2


def test_swapping_the_labels_changes_nothing():
    rounds = [
        won("model-a", "model-b"),
        won("model-a", "model-c", "model-b"),
        won("model-b", "model-a"),
        won("model-c", "model-b"),
        tied("model-b", "model-c"),
        won("model-b", "model-c"),
        won("model-c", "model-a"),
    ]
    swapped = [{**r, "models": list(reversed(r["models"]))} for r in rounds]
    assert rank.leaderboard(swapped) == rank.leaderboard(rounds)


def test_renaming_two_models_swaps_their_rows():
    rounds = [won("model-a", "model-b")] * 3 + [
        won("model-b", "model-a"),
        tied("model-a", "model-b"),
    ]
    names = {"model-a": "model-b", "model-b": "model-a"}
    renamed = [
        {**r, "models": [names[m] for m in r["models"]], "winner": names.get(r["winner"])}
        for r in rounds
    ]
    first, second = by_model(rank.leaderboard(rounds)), by_model(rank.leaderboard(renamed))
    assert second["model-b"]["score"] == pytest.approx(first["model-a"]["score"], abs=1e-9)
    assert second["model-a"]["score"] == pytest.approx(first["model-b"]["score"], abs=1e-9)


def test_a_model_that_only_wins_stays_finite():
    rounds = [won("model-a", "model-b")] * 3 + [won("model-a", "model-c")] * 2
    rounds += [won("model-b", "model-c"), won("model-c", "model-b")]
    board = rank.leaderboard(rounds)
    rows = by_model(board)
    assert board["pseudo_count"] is True
    for row in rows.values():
        assert all(math.isfinite(row[key]) for key in ("score", "low", "high"))
        assert row["low"] <= row["high"]
    assert board["models"][0]["model"] == "model-a"
    assert rows["model-a"]["losses"] == 0


def test_a_model_with_no_win_and_no_tie_is_unrated_with_its_counts():
    rounds = [
        won("model-a", "model-b"),
        won("model-b", "model-a"),
        won("model-a", "model-z", "model-b"),
    ]
    board = rank.leaderboard(rounds)
    assert [row["model"] for row in board["models"]] == ["model-a", "model-b"]
    assert board["unrated"] == [
        {"model": "model-z", "rounds": 1, "wins": 0, "losses": 1, "ties": 0}
    ]


def test_a_multi_way_pick_beats_each_other_model_and_compares_no_others():
    # One round of three: model-a over model-b and over model-c, nothing between b and c,
    # so b and c stay level.
    rounds = [
        won("model-a", "model-b", "model-c"),
        won("model-b", "model-a"),
        won("model-c", "model-a"),
    ]
    rows = by_model(rank.leaderboard(rounds))
    assert rows["model-b"]["score"] == pytest.approx(rows["model-c"]["score"], abs=1e-9)
    assert rows["model-a"]["wins"] == 1 and rows["model-a"]["losses"] == 2


def test_an_empty_set_is_an_empty_board():
    assert rank.leaderboard([]) == {
        "models": [],
        "tie_param": 0.0,
        "rounds": 0,
        "unrated": [],
        "pseudo_count": False,
    }


def test_the_intervals_are_deterministic_under_the_seed():
    rounds = (
        [won("model-a", "model-b")] * 5
        + [won("model-b", "model-a")] * 2
        + [tied("model-a", "model-b")]
    )
    rounds += [won("model-c", "model-a"), won("model-b", "model-c"), won("model-a", "model-c")]
    first = rank.leaderboard(rounds)
    assert rank.leaderboard(rounds) == first
    other = rank.leaderboard(rounds, seed=rank.SEED + 1)
    assert [r["score"] for r in other["models"]] == [r["score"] for r in first["models"]]
    assert [(r["low"], r["high"]) for r in other["models"]] != [
        (r["low"], r["high"]) for r in first["models"]
    ]
    assert all(row["low"] <= row["high"] for row in first["models"])


def test_only_ties_keep_the_tie_parameter_finite():
    board = rank.leaderboard([tied("model-a", "model-b")] * 4)
    assert math.isfinite(board["tie_param"]) and board["tie_param"] > 0
    assert board["pseudo_count"] is True
    rows = by_model(board)
    assert rows["model-a"]["score"] == pytest.approx(0, abs=1e-9)
