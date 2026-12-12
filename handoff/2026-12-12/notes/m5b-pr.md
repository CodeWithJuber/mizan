## What and why

This PR is M5b of the work inspired by Odysseus (the concepts are rebuilt the MIZAN way; no code is copied). Blind Compare rounds were kept in memory for an hour and the vote was never stored. Now a vote counts, is kept without any text, and ranks the models (`docs/compare.md`).

- **A vote counts only with the first reveal** (`backend/api/modes.py`).
  - Each round tracks `revealed` and `voted`.
  - Once the models were shown, a vote is refused with 409 `already_revealed`. A judged round (`judge: true`) counts as shown.
  - `revealed` is set with no `await` before it, so two racing reveals cannot both vote.
  - A round where a model did not answer keeps no vote. That is read from a flag the completion call returns, not from the answer's text (D-0034).
  - The reveal says whether the vote was kept (`vote_recorded`, `reason`: `no_choice`, `model_unavailable`, `store_unavailable`, `no_owner`).
- **The store** (`backend/compare/votes.py`, `$MIZAN_DATA_DIR/compare_votes.db`).
  - Each row holds the voter as a SHA-256 hash, the models in label order, the winner or a tie, and the UTC time. Never the prompt or the answers; a test reads the database file's raw bytes to check this.
  - An unwritable store still reveals, and says the vote was not recorded.
- **The ranking** (`backend/compare/rank.py`, numpy only).
  - Bradley–Terry strengths with Davidson's (1970) ties. A round with a winner gives k−1 wins, and a tied round gives a tie for every pair (D-0029, D-0030).
  - Unrated models are listed with their counts. A pseudo-count is used when the wins graph is not strongly connected (D-0032).
  - Intervals are 200 seeded bootstrap percentile intervals (D-0031).
  - The fit is damped Newton in (log π, log ν); see the review below and D-0035.
- **Routes.**
  - `GET /api/compare/leaderboard?scope=me|all` (`all` is for administrators).
  - `GET /api/compare/votes` and `DELETE /api/compare/votes`, which read and delete only the caller's own votes, a page at a time (limit 1–200). No Sakk receipt (D-0033).
  - A store that cannot be opened answers 503 `store_unavailable`.
- **Page** (`components/ComparePanel.tsx`, `features/compare/`).
  - Vote buttons (A–D, Tie, Reveal without voting) that are replaced by the vote once the mapping shows.
  - A Leaderboard tab with a table and an interval plot (recharts, lazy-loaded in its own 2.61 kB chunk), with loading, error and empty states.
  - **Delete my votes**, after a confirmation.
  - The scope switch for administrators.
- **A fix to existing behaviour.** `POST /api/compare` with `judge: true` lost its mapping and judge result, because the response model stripped them. It now returns them (`CompareResponse | RevealResponse`); no other caller of the route was affected.

**Open questions, not built:**
1. A round where one model failed keeps no vote, even a vote for a model that answered.
2. Deleting your votes writes no Sakk receipt, like the other routes that erase your own data.
3. A vote is not tied to its round (rounds live in memory for an hour), so voting on the same prompt twice counts twice.

## How it was checked

- `ruff check` and `ruff format --check` are clean. `PYTHONPATH=backend:. mypy backend/` finds no issues in 344 source files.
- Targeted tests pass, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`:
  - the builder's 74 (compare rank and votes, the API reference, chat upgrade modes, container imports, provider capabilities, review repairs);
  - after the fix below, 43 over compare rank and votes, chat upgrade modes and the API reference.
- Frontend: `npm run typecheck`, `npm run lint`, `npm test` (222 Vitest tests), `npm run build` and `npm run size` all pass.
  - Colour ratchet: 1530 → 1529.
  - Entry bundle: 172.03 of 190 kB.
- `forge verify --base origin/main` on the final head: **PASS**. It ran `pytest -q`, the frontend's `npm test` and the VS Code extension's `npm test`, covering 20 changed files and 3/3 packages (`packages/bayan` excluded). Its "not in codebase" advisory names only words from docstrings and the citations.
- `forge precommit` passed before every commit. The generic secret-rule scan over `origin/main..HEAD` found nothing.
- **Independent review:** it read the diff, the spec and the test results, and first said **BLOCK** for one reason: the ranking was slow on ordinary votes. The other six points held:
  - owner-only rounds, and an atomic first reveal;
  - no text stored;
  - `scope=all` for administrators only, and votes read and deleted only by their owner;
  - an unwritable store never fails a reveal;
  - the `judge: true` change breaks no caller;
  - no vote can be sent after the mapping shows.
- **The finding and the fix** (`57b768f`):
  - **Slow boards.** 30 wins plus 30 ties between two models took 24 s, and 3,000 tie rounds over 60 models took 66 s.
  - **Cause.** Hunter's MM step for the tie parameter closes only about 2/(T + 2) of the gap when most comparisons are ties. Stopping on a small step also left the fit short of the maximum, so the result depended on where the fit started.
  - **The fix.** The log-likelihood is concave in (log π, log ν), so the fit is now damped Newton there. Each step is capped at 2 in log units, the gradient stands in where Newton's direction does not rise, and the step length is halved until it raises the likelihood enough (Armijo). The board is fitted to the same model as before (D-0035).
  - **Tests, failing first:**
    - with only ties, ν reaches its closed form T within 50 steps (MM got 43.1 for T = 50);
    - the fit is the same from any start, including a board found by fuzzing where an uncapped Newton step leapt to where the likelihood is flat;
    - the review's two slow boards rank in under 10 s (0.5 s here).
  - **Also checked.** The fit matches MM run to convergence to 3e-10 in log π on 60 random boards. On 300 fuzzed boards with starts as wide as e^±24, the gradient is zero at every fit and every start gives the same fit. No board took more than 0.4 s.
  - **Re-review:** **ALLOW**. The 24 s board now takes 0.13 s and the 66 s board 1.6 s, and the fit matches converged MM on 100 boards to the 6 decimals reported.

## Checklist

- [x] The tests, lint and typecheck pass locally (targeted suites, ruff, mypy, the frontend gates; the full suite through `forge verify`).
- [x] A change in behaviour updates its document under `docs/` (`docs/compare.md`, new; the API reference regenerated).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (none added: numpy and recharts were already dependencies).
- [ ] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which: written by Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
