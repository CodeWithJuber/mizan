# Compare: blind votes and a leaderboard

**Settings → Developer → Compare models** (`/settings/developer/compare`) sends one prompt to two to four models at once and shows their answers labelled A to D, without the models' names. You pick the better answer, or a tie, and then the models are shown. The votes you cast this way rank the models on the **Leaderboard** tab.

The code is `backend/api/modes.py` (the routes), `backend/compare/votes.py` (the vote store) and `backend/compare/rank.py` (the model); the page is `frontend/src/components/ComparePanel.tsx` with `frontend/src/features/compare/`.

Each model's call is a paid call admitted by [Iqtisad](iqtisad.md) like a chat's. When one is refused (your money is used up, or a paid model such as a RunPod job has no price), `POST /api/compare` answers **402** with `detail.code` `budget_exhausted` and `detail.budget`, and no round is kept; answers the other models already gave are charged.

The judge (`judge: true` on the round or on a reveal) is one more paid call. Refused, it is the same **402**. The round stays revealed and a vote sent with that reveal still counts; reveal it again without the judge to see the mapping.

Known limit: the models are asked at the same time, so when one is refused the answers the others already gave are charged and thrown away. Nothing is spent past your limit (each call was admitted), but it is your money for answers you do not see. Leave out a model you have no money or price for, or start with two models.

## A vote counts only before the reveal

A blind vote is worth something only while you do not know which model wrote which answer. Once the names are shown, a vote can follow a liking for a model rather than for the answer. So:

- The vote is sent **with the first reveal** of a round: `POST /api/compare/{id}/reveal` with `choice` set to a label (`A`…`D`) or `tie`. The answer is the mapping, plus `vote_recorded` and, when it was not kept, a `reason`.
- After the models were shown (a reveal without a vote, a vote, or **Judge + merge**, which reveals with the judge's rubric), a reveal that carries a `choice` is refused with **409** and `detail.code` `already_revealed`. A reveal without a choice still shows its owner the mapping.
- A choice that is not one of the round's labels or `tie` is a **400** and reveals nothing, so the vote can still be cast.
- Only the person who started a round can reveal it or vote on it (anyone else gets 404, administrators too).
- A round is held in the server's memory for an hour; a restart ends it.

When `vote_recorded` is false, `reason` says why:

| `reason` | Meaning |
|---|---|
| `no_choice` | The reveal carried no vote. |
| `model_unavailable` | A model in the round did not answer (its answer reads `[model unavailable: …]`), so the round compares nothing. This is known from the call itself, not from the text: a model that writes that text does not void the vote. |
| `store_unavailable` | The vote store could not be written (an unwritable data directory). The reveal still answers. |
| `no_owner` | No signed-in person to keep the vote for. |

The page shows the vote in place of the buttons: "Your vote: B (model-b)", "Your vote: tie", or "Not counted: …" with the reason.

## What is kept, and what never is

Each vote is one row in `$MIZAN_DATA_DIR/compare_votes.db`:

| Column | Holds |
|---|---|
| `id` | A random id |
| `owner` | The SHA-256 (hex) of the voter's user id, never the id itself |
| `models` | The round's model ids in label order (A first), as JSON |
| `winner` | The model id voted for, or null for a tie |
| `tie` | 1 for a tie, else 0 |
| `created_at` | When, in UTC (ISO 8601) |

The prompt and the answers are **never stored**, here or anywhere for a vote; neither is the voter's name. A store written by an older version gains any missing column when it is opened.

Mahw (erasing a chat) does not apply: a compare round is not a chat and its votes hold no words of one. Votes are removed with **Delete my votes** (below).

## The leaderboard

`GET /api/compare/leaderboard?scope=me` ranks the models by your own votes; `scope=all` (administrators only, 403 for anyone else) by everyone's. It returns:

```json
{
  "models": [{"model": "model-a", "score": 0.55, "low": 0.1, "high": 1.2,
              "rounds": 4, "wins": 3, "losses": 1, "ties": 0}],
  "tie_param": 0.0, "rounds": 4, "unrated": [], "pseudo_count": false, "scope": "me"
}
```

`models` is sorted by `score`, best first. No prompt or answer text is in it.

### From votes to pairs

A round of k models with a winner gives the winner a win over each of the other k − 1 models; the models not picked are not compared with each other, since one pick says nothing about their order. A tie gives a tie between every pair in the round. A round of three or four models therefore weighs more than a round of two.

### The model

The strengths are those of Bradley and Terry (1952) with ties as Davidson (1970, *Journal of the American Statistical Association* 65:317) added them. For models i and j with strengths π_i and π_j and a tie parameter ν ≥ 0:

- P(i beats j) = π_i / D
- P(tie) = ν √(π_i π_j) / D
- D = π_i + π_j + ν √(π_i π_j)

So between two models the odds of a win stay π_i / π_j whatever ν is, and ν says how often two equal models tie.

They are fitted by maximum likelihood with Newton's method in log π and log ν, where the log-likelihood is concave, so the maximum is unique and a fit reaches it in a few dozen steps whatever the votes. No step moves a value by more than a factor e², and each is halved until it raises the likelihood enough, so the fit converges from any start; it stops when no value moves by more than 1e-10 of itself, or after 100 steps. (Minorisation–maximisation updates in the manner of Hunter (2004, *The Annals of Statistics* 32:384) were used first: when most rounds are ties they close only about 2/(T + 2) of the gap to ν per step, so a board of ties took seconds to rank and stopped short of the maximum.) `score` is log π, with the geometric mean of π at 1 (the scores sum to zero): a score 0.69 higher means a model beats the other about twice as often as it loses to it.

- A model with no win and no tie has no finite strength. It is left out of `models` and listed in `unrated` with its rounds, wins, losses and ties.
- A finite fit needs every model to have beaten every other through some chain of wins (Hunter 2004, Assumption 1; ties do not count). When that fails, as with a model that only wins, one model alone, or only ties, every fitted model is given half a win and half a loss against a virtual model of strength 1, and `pseudo_count` is true. The page then says that the scores are pulled a little toward the average.

### The intervals

`low` and `high` are the 2.5th and 97.5th percentiles of each model's score over 200 bootstrap resamples of the rounds (whole rounds are drawn with replacement, with a fixed seed, so the same votes always give the same intervals). They are an approximation, not an exact confidence interval: with few votes they are wide and can be lopsided, and a percentile interval need not contain the fitted score.

### On the page

The **Leaderboard** tab shows a table (model, score, 95 % interval, rounds, wins / losses / ties), a plot of each score on its interval (recharts, loaded only when there is something to plot), the number of rounds and ν, and the unrated models. Administrators get a switch between their own votes and everyone's. With no votes yet it says "Compare two models and vote to start the leaderboard" and leads back to the compare form.

## Your votes

- `GET /api/compare/votes?limit=50&offset=0` lists your own votes, newest first (limit 1 to 200): each vote's id, models, winner, tie and time, with `total`. No text.
- `DELETE /api/compare/votes` deletes every vote of yours and returns `{"deleted": n}`. Nobody else's votes change. On the page it is **Delete my votes**, after a confirmation. Like the other routes that erase your own data, it writes no Sakk receipt; the vote store records no action taken for you.

When the store cannot be opened, the leaderboard and the vote list answer **503** with `detail.code` `store_unavailable`, except where it was never written (then they are empty and nothing is created).
