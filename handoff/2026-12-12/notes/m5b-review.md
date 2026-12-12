VERDICT: BLOCK

## Findings

1. BLOCKING - backend/compare/rank.py:144-163 (`_fit`) and :198-200 (bootstrap loop). The ranking is slow for small, ordinary vote sets. The bootstrap is capped (201 fits x 10,000 iterations), but that cap is too high to count as bounded.
   Reproduced with `rank.leaderboard()` on synthetic rounds (wall time, one thread, numpy):
   - 30 rounds "a beat b" plus 30 tie rounds, two models: **24.2 s**.
   - 50 tie rounds, two models: 1.8 s. 50 tie rounds, four models: 5.2 s.
   - 40 rounds in a chain a>b, b>c: 2.7 s.
   - 3,000 tie rounds over 60 models: **66 s**.
   Cause: when a model never loses or the data is all ties, the MLE does not exist (ν grew to ~150 and ~600 in my runs). The MM iteration then crawls to the 10,000-iteration cap in most of the 201 fits, and each iteration builds n x n matrices.
   Impact: `GET /api/compare/leaderboard` (modes.py ~388-410) runs this in `asyncio.to_thread`, so the event loop stays free. But one person with about 60 votes between two models gets a ~24 s request every time the tab opens. Repeated opens tie up the default thread pool, and `scope=all` does the same over everyone's rounds. Brief item 5 requires that it cannot hang.
   Fix (any of these):
   - Cap total work: bootstrap iterations at about 500-1,000, and bound ν (for example ν <= 1e3).
   - Stop the bootstrap early for a degenerate fit.
   - Cap the rounds ranked (for example the latest 2,000).
   - Cache the board per (scope, vote count).
   - Add a test with a hard time bound on the "30 wins + 30 ties" and "all ties" inputs.

2. NOT BLOCKING - rank.py output stays finite on every input I tried: no NaN or inf, no divide-by-zero, no warnings (run with warnings as errors). Inputs: one model, a single tie, all ties, only wins, chains, duplicate model ids in a round, empty set, 5,000 random rounds (0.24 s).
   The only problem is time (finding 1).

## Checked and sound
- Item 1, owner only: `reveal` (modes.py:346) compares `entry["owner_id"]` with `current_user_id()`; an unknown id or another owner gets 404.
  - A vote with an already-revealed round gets 409 `already_revealed` (modes.py ~351-360). The check and `entry["revealed"] = True` have no `await` between them, so two concurrent reveals cannot both vote under asyncio.
  - `compare(judge=true)` goes through `reveal` with `choice=None`, so the round is marked revealed and no vote is possible.
  - Votes are recorded under `current_user_id()` and read under `user.user_id`, which is the same principal.
  - A failed store write after `revealed=True` loses the vote, and the response says so (`vote_recorded: false`, `store_unavailable`).
  - `choice` is capped at 8 characters and checked against the labels plus `tie`.
- Item 2, no text stored: the `votes` table holds only id, SHA-256 owner, models JSON, winner, tie and created_at (votes.py). Log lines carry only the exception. `entry["prompt"]` stays in the in-memory store, as before.
- Item 3: `scope=all` returns 403 unless `user.has_role("admin")`. `/votes` GET and DELETE filter on `owner_hash(user.user_id)`. `limit` is 1-200 and `offset` >= 0. SQL is parameterised; the only f-string builds `ALTER TABLE` from a constant tuple.
- Item 4: a missing, unwritable or corrupt store raises OSError or sqlite3.Error, which `_keep_vote` catches. On the read routes it becomes 503 `store_unavailable`. `mine` / `rounds` / `erase` create nothing when the file is absent.
- Item 6: grep finds no other caller of `POST /api/compare` outside `ComparePanel`. The `judge=true` response now includes the mapping and the judge result (`CompareResponse | RevealResponse`), so it only adds fields.
- Item 7: the vote buttons render only while `!revealed` (ComparePanel.tsx:194) and are disabled while busy. A 409 falls back to a vote-less reveal and shows "not counted". There is no `dangerouslySetInnerHTML` in ComparePanel or features/compare. Model output is rendered as text (`whitespace-pre-wrap`).
- Tests: `tests/test_compare_votes.py`, `test_compare_rank.py` and `test_api_reference.py` pass (28 passed). I did not re-run the frontend, ruff or mypy.

## What flips this to ALLOW
Bound the cost of `rank.leaderboard()` as in finding 1, with a test that fails if "30 wins + 30 ties" or "all ties" takes more than a few seconds.

## Re-review of 57b768f

VERDICT: ALLOW

Finding 1 is resolved. Evidence, from my own runs (scripts `fz2.py` and `fz3.py` in the scratchpad), with the diff read in full.

(a) Speed, full `leaderboard()` with 200 resamples, before -> after:
- 30 wins + 30 ties, two models: 24.2 s -> 0.13 s.
- 3,000 tie rounds over 60 models: 66 s -> 1.6 s.
- 50 ties, two models: 1.8 s -> 0.19 s. 50 ties, four models: 5.2 s -> 0.21 s.
- Chain 40 rounds: 0.09 s. 5,000 random rounds, four models: 0.31 s. 2,000 rounds over 60 models, half ties: 0.95 s. 3,000 rounds, 99% ties: 0.27 s.
- 15 random boards of 1-300 rounds, 2-6 models, 0-90% ties: none over 2 s. The slowest single fit in my fuzz was 3 ms.
- Bound: at most 100 Newton steps x 60 halvings per fit, 201 fits.

(b) Same maximum-likelihood fit:
- The old MM fit (from `57b768f~1`, run to 300,000 iterations and tolerance 1e-13) agrees with the new fit on 100 random boards, 40 + 60 (2-5 models, 0-70% ties, with and without the pseudo-count). The worst difference in score or ν is 0 at the reported 6 decimals. For example ν 1.646797 / 0.443246 / 1.095599 matches on both sides.
- The pseudo-count flag agreed on every board.
- The earlier "mixed" case gives the same ν, 5.840549, as the old code.
- The all-ties board gives ν = T (50 for two models, 150 for four), as the closed form says.

(c) No hang, raise or NaN/inf:
- No exception, and no warning with warnings raised as errors, on: one model, a single tie, all ties, only wins, chains, duplicate ids in a round, an empty set, 60 models, and 99% ties.
- All outputs are finite.
- Every loop is bounded: 100 steps, 60 halvings. A non-finite step or a failed line search breaks out at the current point.
- `np.linalg.solve` failing falls back to `lstsq`, so a singular Hessian does not raise.

(d) Nothing else weakened:
- The diff touches `rank.py`, the docs, `CHANGELOG.md`, `CLAUDE.md`, `.forge/decisions.md` and `tests/test_compare_rank.py`. `modes.py` and `votes.py` are unchanged, so every check from the first review (items 1-4, 6, 7) is untouched.
- The tests diff removes only a docstring line (the MM reference) and adds three tests. No assertion was loosened.
- `tests/test_compare_rank.py` and `test_compare_votes.py`: 28 passed.
- I did not re-run the frontend, ruff or mypy.

Non-blocking note: with only ties (or a never-losing model) the maximum is at infinity. ν = T is a pseudo-count artefact rather than a real estimate, and the board reports it as such via `pseudo_count`. That was already the case before this change.
