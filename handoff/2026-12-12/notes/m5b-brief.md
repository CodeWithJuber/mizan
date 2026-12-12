# M5b brief: blind Compare votes and a leaderboard (MIZAN)

Worktree: create `/home/user/wt/mizan-leaderboard` on branch `ccr-7b6d230e-z77qst-leaderboard` from the latest `origin/main`. Link `frontend/node_modules` to `/home/user/mizan/frontend/node_modules`; it is already excluded through the shared `info/exclude`. Read `CLAUDE.md`, `AGENTS.md` and `DESIGN.md` first. Do not push.

## Use ForgeKit's loop for the whole change (CLI v2.6.0)
1. Run `forge substrate "<task>" --json` before editing, and read `impact.impactedFiles`.
2. Record non-obvious choices with `forge decide "<decision> — <reason>"`. Examples: the tie model, how a multi-way pick becomes pairs, the bootstrap seed.
3. Run `forge precommit` before each commit.
4. `forge verify` must PASS before you report done. Run it with `MIZAN_DATA_DIR` set to a fresh temporary directory, and paste its verdict line.
5. Run `forge docs sync` and update every doc it lists as stale.
6. Finish with `forge handoff "M5b done" --next "review + PR"`.

Never run `forge sync` or `forge doctor --fix`, and never edit inside the forge block of AGENTS.md.

## What exists (origin/main, `backend/api/modes.py` 164-315)
- **`POST /api/compare`** (any user) sends one prompt to 2–4 distinct models at once and returns blind labels A–D.
  - The mapping and the answers live in `_COMPARE_STORE`, in memory only, for 1 hour, keyed by `compare_id`, with the `owner_id`.
  - With `judge=true` it reveals immediately through the language-model judge.
- **`POST /api/compare/{id}/reveal {choice, judge}`** checks that the caller is the owner and returns the mapping. It validates `choice` against the labels but **never stores the vote**.
- **Frontend:** `frontend/src/components/ComparePanel.tsx`, at Settings → Developer → Compare (`/settings/developer/compare`).
- **Data:** numpy is already a dependency, and recharts 3 is already in the frontend; load it lazily on the route.

## Build (tests first: each test fails before its fix and passes after)
1. **Vote integrity in `modes.py`.**
   - A round's entry gains `revealed: bool` and `voted: str | None`. The first reveal sets `revealed`.
   - A vote counts only if it is sent with the FIRST reveal, before any label was shown.
   - A reveal with a `choice` on a round that is already revealed answers 409 `already_revealed`. The mapping is still returned if no choice is sent.
   - `compare(judge=true)` marks the round revealed (no vote is possible).
   - `choice` accepts a label or `"tie"`. A round where any model's answer is `[model unavailable: …]` stores no vote and says so in the response (`vote_recorded: false`, with a `reason`).
2. **Vote store, `backend/compare/votes.py`** (a new package; or `backend/api/compare_votes.py` if a package is overkill: decide and record it).
   - SQLite at `$MIZAN_DATA_DIR/compare_votes.db`. Each row holds:
     - `id`;
     - `owner` = SHA-256 hex of the owner id (never the raw id);
     - the `models` JSON list in label order;
     - `winner` (the model id) or null for a tie;
     - `tie` bool;
     - `created_at` UTC ISO.
   - **No prompt text and no answer text, ever.**
   - Use the same open/migrate pattern the repo's other small stores use (find one such as `escalations.db` or `held_actions.db` and match it).
   - An unwritable data dir means the vote is not recorded, the reveal still succeeds, `vote_recorded: false` with reason `store_unavailable`, and the reveal never fails because of it. Test this with `MIZAN_DATA_DIR=/proc/mizan-nope`.
3. **Ranking, `rank.py`: Bradley–Terry with ties (Davidson 1970), by the minorisation–maximisation updates of Hunter (2004), numpy only.**
   - A round with k models and a winner gives k−1 wins for the winner over each other model; the others are not compared with each other.
   - A tie gives a tie between every pair in the round.
   - Fit the strengths π_i (normalised so the geometric mean is 1) and the tie parameter ν ≥ 0.
   - Converge at a relative change below 1e-9 or 10,000 iterations.
   - A model with no win and no tie is left out of the fit, listed as `unrated` with its counts.
   - Intervals: 200 bootstrap resamples of rounds, seeded (a fixed seed, recorded with `forge decide`); report the 2.5–97.5 percentiles of log π. Also report, for each model: rounds, wins, losses and ties.
   - Tests:
     - hand-checked small cases (two models, 3–1, no ties: π ratio 3, ν 0);
     - symmetry (swapping the labels changes nothing);
     - a model that only wins (the MM must not diverge; keep it finite with a pseudo-count of 0.5 wins and 0.5 losses against a virtual average model, and record that choice with `forge decide`);
     - an empty set;
     - determinism under the seed.
4. **Routes** (in `modes.py`'s router, where compare lives).
   - `GET /api/compare/leaderboard?scope=me|all`: `all` is admins only (403 otherwise, tested); it defaults to `me`. It returns `{models: [{model, score, low, high, rounds, wins, losses, ties}], tie_param, rounds, unrated, scope}`, sorted by score.
   - `GET /api/compare/votes` returns your own votes, paginated (`limit` ≤ 200, `offset`), without text.
   - `DELETE /api/compare/votes` deletes all your own votes and returns the count. A Sakk receipt is optional: follow what similar "erase my data" routes do.
   - Mahw does not apply (no chat); say so in the docs.
   - Regenerate the API reference: `PYTHONPATH=backend:. python3 scripts/api_reference.py`.
5. **Frontend, `ComparePanel.tsx`.**
   - After the blind answers: buttons A–D, Tie, and "Reveal without voting".
   - The vote button sends the reveal with `choice`. After a reveal the buttons disappear and the mapping shows "Your vote: …" or "Not counted: <reason>".
   - A **Leaderboard** tab holds:
     - a table (model, score, interval, rounds, W/L/T);
     - a recharts interval plot, lazy-loaded;
     - the scope switch for admins;
     - "Delete my votes" with a confirm step;
     - an empty state with a next step ("Compare two models and vote to start the leaderboard").
   - Use theme tokens only (the colour ratchet may only go down) and `components/ui/*` parts.
   - Add Vitest specs for any new util, such as turning a response into chart rows.
6. **Docs.**
   - Write `docs/compare.md`, or the existing doc that covers compare (grep `docs/` for `/api/compare`), covering:
     - why a vote counts only before the reveal;
     - what is stored and what never is;
     - the model, with citations (Bradley & Terry 1952; Davidson 1970, JASA 65:317; Hunter 2004, Ann. Stat. 32:384);
     - intervals that are bootstrap percentiles, not exact;
     - deleting your votes.
   - Add a line to `CHANGELOG.md` under [Unreleased].
   - Add a Key Files line in `CLAUDE.md`, inserted by line, without rewriting others.

## Security requirements (an independent reviewer checks these)
- Only the owner can vote on, reveal or see a round, as today.
- A vote cannot be cast after the labels are seen: a reveal then a voting reveal is a 409, tested.
- No prompt or answer text is stored, and the owner is only a hash.
- `scope=all` is for admins only.
- DELETE removes only the caller's rows, tested with two users.

## Gates (paste the output)
- `ruff check backend/ tests/ && ruff format --check backend/ tests/`
- `PYTHONPATH=backend:. mypy backend/`, from the repo root
- Targeted pytest: your tests plus `tests/test_api_reference.py` and any existing compare or modes tests (grep for them), run both normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`
- In frontend/: `npm run typecheck && npm run lint && npm test && npm run build && npm run size`
- `forge verify` must PASS

## Commits
- Use small conventional commits, each ending with exactly:
  ```
  Co-Authored-By: (attribution trailer)
  Claude-Session: https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
  ```
- No model names or ids in code, docs or commits. Test fixtures use made-up names such as `model-a`.
- Stage specific files.

## Report
Write `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/m5b-report.md`, then reply with its path and a 10-line summary.
