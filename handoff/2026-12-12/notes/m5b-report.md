# M5b report: blind Compare votes and a leaderboard (MIZAN)

Worktree `/home/user/wt/mizan-leaderboard`, branch `ccr-7b6d230e-z77qst-leaderboard`, based on origin/main `d4e4a3d`. Not pushed; no PR.

## Commits

| Commit | Subject |
|---|---|
| `e07a2f3` | feat(compare): rank blind votes by Bradley-Terry with Davidson ties |
| `0f336b8` | feat(compare): count a blind vote only with the first reveal |
| `ff33a69` | feat(compare): vote buttons and a leaderboard tab on the Compare page |
| `deba27b` | docs(compare): changelog entry and key-files line for Compare votes |

Each ends with the two required trailer lines. `forge precommit` ran before each: "staged changes pass (warn)". The first and third also printed a completeness warning (code with no doc in the same commit), and I fixed both by staging `.forge/decisions.md` and `docs/compare.md` with them.

## What was built

### 1. Vote integrity (`backend/api/modes.py`)

- Each round now has `revealed` (bool) and `voted` (str or None), plus `unavailable`, a flag from `_one_completion` saying whether every model answered.
- A vote (a label or `"tie"`) counts only when it comes with the first reveal.
- After the models were shown, a reveal with a `choice` returns 409 `{code: "already_revealed", message}`. A reveal without a choice still returns the mapping.
- A choice that is not a label is a 400 and reveals nothing.
- `revealed` is set before any `await`, so two racing reveals cannot both vote.
- `compare(judge=true)` marks the round revealed and keeps no vote.
- A round with an unavailable model keeps no vote (`vote_recorded: false`, `reason: "model_unavailable"`). This is detected by the flag, not the text, so a model that writes "[model unavailable" itself does not void the round.
- `RevealResponse` gains `vote_recorded` and `reason`. Possible reasons are `no_choice`, `model_unavailable`, `store_unavailable` and `no_owner`.
- Existing bug fixed: `POST /api/compare` had `response_model=CompareResponse`, which stripped the mapping and judge result from a `judge: true` call. It is now `CompareResponse | RevealResponse`.

### 2. Vote store (`backend/compare/votes.py`)

- SQLite at `$MIZAN_DATA_DIR/compare_votes.db`, created with CREATE TABLE IF NOT EXISTS plus a PRAGMA table_info / ALTER ADD COLUMN migration, the same pattern as `held_actions.db`.
- Row columns: `id`, `owner` (sha256 hex of the user id), `models` (JSON, in label order), `winner` (model id, or null for a tie), `tie`, `created_at` (UTC ISO).
- No prompt or answer text is stored. A test checks the raw bytes of the db file for this.
- Reads and erase on a store that was never written return empty or 0 and create nothing.
- A failed write raises; the reveal still returns 200 with `store_unavailable`.

### 3. Ranking (`backend/compare/rank.py`, numpy only)

- Model: Bradley–Terry with Davidson (1970) ties, fitted by Hunter (2004) MM updates.
- Pairing: k−1 wins per round with a winner; a tie for every pair in a tied round.
- π is normalised to geometric mean 1. Fitting stops at 1e-9 relative change or 10,000 iterations.
- A model with no win and no tie is listed as unrated, with its counts.
- Pseudo-count: 0.5 W / 0.5 L against a virtual model with π = 1. It is applied only when the decisive-wins graph is not strongly connected, and `pseudo_count: true` is reported.
- Intervals: 200 bootstrap resamples of rounds, seed 1952, 2.5–97.5 percentiles of log π, warm-started from the main fit.
- Tests:
  - 3–1 gives ratio 3 and ν = 0.
  - Davidson's closed form holds (ν = t/√(wl)).
  - Swapping labels gives the same result; renaming swaps rows.
  - A model that only wins stays finite.
  - The unrated list is correct; an empty set returns the empty board.
  - A given seed always gives the same intervals and a different seed gives different ones.
  - A board with only ties stays finite.

### 4. Routes

- `GET /api/compare/leaderboard?scope=me|all`:
  - `all` returns 403 for non-admins (tested with two users and an admin); an invalid scope returns 422.
  - Returns `{models, tie_param, rounds, unrated, pseudo_count, scope}`.
- `GET /api/compare/votes`: limit 1–200 (201 returns 422), offset ≥ 0, `{votes, total, limit, offset}`, no text.
- `DELETE /api/compare/votes`: returns `{deleted: n}`. Tested to remove only the caller's rows, with two users.
- A store that cannot be opened returns 503 `store_unavailable`.
- No Sakk receipt (D-0033). Mahw does not apply; the docs say so.
- `docs/api-reference.md` and `docs/openapi.json` were regenerated (393 → 396 routes).

### 5. Frontend

- `components/ComparePanel.tsx` was rewritten. It now:
  - takes `api` through `WithApi` (`app/router.tsx`);
  - uses Tabs with Compare and Leaderboard;
  - shows vote buttons A–D, Tie, "Reveal without voting" and Judge + merge;
  - after a reveal, replaces the buttons with "Your vote: B (model-b)", "Your vote: tie" or "Not counted: <reason>";
  - on a 409 `already_revealed`, fetches the mapping and shows the server's message.
- The old raw `fetch`, raw palette classes and the hard-coded example model id were removed.
- `features/compare/Leaderboard.tsx` shows:
  - a table (model, score, 95 % interval, rounds, W / L / T);
  - the scope switch (`ChoiceSelect`) for admins only;
  - "Delete my votes" through `confirmDialog({destructive: true})`;
  - loading, error-with-retry and empty states (the empty state reads "Compare two models and vote to start the leaderboard" and has a "Start a comparison" button);
  - the pseudo-count note and the unrated list.
- `features/compare/IntervalChart.tsx` is the recharts whisker-and-dot plot. It is lazy-loaded with `React.lazy` into its own chunk (IntervalChart 2.61 kB gzip).
- `features/compare/logic.ts` holds the pure helpers, with `logic.spec.ts` (15 tests) and `ComparePanel.spec.tsx` (10 tests).
- The colour ratchet went from 1530 to 1529.

### 6. Docs

- `docs/compare.md` covers:
  - why a vote counts only before the reveal, and the reasons table;
  - what is stored and what never is;
  - that Mahw does not apply;
  - the model, citing Bradley & Terry 1952, Davidson 1970 (JASA 65:317) and Hunter 2004 (Ann. Stat. 32:384);
  - that the intervals are bootstrap percentiles, not exact;
  - deleting votes.
- `CHANGELOG.md` has one bullet under [Unreleased] / ### Added.
- `CLAUDE.md` has one Key Files line, inserted after the Documents line; no other line was changed.

## Gates

All gates were run on the final tree (HEAD `deba27b`). Output pasted:

```
$ ruff check backend/ tests/ && ruff format --check backend/ tests/
All checks passed!
587 files already formatted

$ PYTHONPATH=backend:. mypy backend/
Success: no issues found in 344 source files

$ PYTHONPATH=backend:. python3 -m pytest -q tests/test_compare_rank.py tests/test_compare_votes.py \
    tests/test_api_reference.py tests/test_chat_upgrade_modes.py tests/test_container_imports.py \
    tests/test_provider_capabilities.py tests/test_review_repairs.py
============================= 74 passed in 25.31s ==============================

$ MIZAN_DATA_DIR=/proc/mizan-nope PYTHONPATH=backend:. python3 -m pytest -q <same files>
============================= 74 passed in 23.98s ==============================

$ cd frontend && npm run typecheck && npm run lint && npm test && npm run build && npm run size
> tsc --noEmit                                      (no errors)
> oxlint --max-warnings 162 src e2e && node scripts/color-ratchet.mjs
Raw palette colour classes: 1529 (allowed 1529).     (155 warnings total, none in the new files)
 Test Files  31 passed (31)
      Tests  222 passed (222)
✓ built in 1.60s                                     (IntervalChart its own chunk, 2.61 kB gzip)
  App shell (entry JS)  Size limit: 190 kB  Size: 172.03 kB gzipped
  Chat page             Size limit: 70 kB   Size: 60.26 kB gzipped
  Code page             Size limit: 35 kB   Size: 34.76 kB gzipped
  Merge review          Size limit: 12 kB   Size: 8.93 kB gzipped
  Styles                Size limit: 40 kB   Size: 33.52 kB gzipped

$ MIZAN_DATA_DIR=$(mktemp -d) FORGE_VERIFY_TIMEOUT_MS=3600000 forge verify --base origin/main
  changed files:    20
  tests:            ✓ pass (pytest -q, npm test (frontend), npm test (vscode-extension))
  suites ran:       pytest -q=PASS, npm test (frontend)=PASS, npm test (vscode-extension)=PASS
  packages:         3/3 covered (1 excluded)
  symbols checked:  163
  ! not in codebase (possible hallucination): zip, except, in, or, ties, winner, Terry, Davidson, P, Hunter, n_ij, so
  provenance:       .forge/provenance.json (run bb761ad9-c616-469c-9937-850a7ce568d1)

  PASS
```

- **forge verify verdict: PASS.** The "not in codebase" line is a list of words from rank.py's docstring and the citations (author names, maths symbols, Python keywords). They are not calls, so the warning can be ignored.
- **Tests first.**
  - Bug fix: `test_a_judged_round_is_revealed_and_takes_no_vote` failed with KeyError 'mapping' before the response-model fix and passes now. The other vote-integrity tests target behaviour that did not exist on origin/main (no `vote_recorded`, `revealed`, 409 or store).
  - New code: the rank and logic tests were written with it.
  - Proof the spec checks something: removing `keepMounted` did not fail the keep-the-round spec, because the round's state lives above the tabs, so I removed the unneeded `keepMounted`.
- **`forge docs sync`**: all ~40 STALE matches were on generic identifiers; see open question 4.
- **`forge handoff "M5b done" --next "review + PR"`**: written to `.forge/state.md`, which is gitignored.

## Decisions recorded (`.forge/decisions.md`, via `forge decide`)

- D-0028: a new package `backend/compare/` (votes.py and rank.py), with the routes left in `api/modes.py`.
- D-0029: the Davidson tie model, not Rao–Kupper.
- D-0030: k−1 wins per round with a winner, and ties for every pair in a tied round.
- D-0031: the bootstrap uses 200 resamples with seed 1952, a fixed model set and a warm start.
- D-0032: the pseudo-count is used only when the wins graph is not strongly connected; it gives 0.5 W / 0.5 L against a virtual model with π = 1.
- D-0033: DELETE /api/compare/votes writes no Sakk receipt, matching the other erase-my-own-data routes.
- D-0034: an unavailable model is detected by a flag, not by the text.

## Open questions

1. **Unavailable rounds.** A round where any model failed keeps no vote at all, even a vote for a model that did answer. That follows the brief. The alternative, keeping the vote among the models that answered, is not built.
2. **No Sakk receipt on DELETE.** Votes are not actions taken for the person, and the other delete-my-data routes write no receipt either. Say if you want one.
3. **Votes are not tied to rounds.** Rounds are in memory with a one-hour TTL and are lost on restart. A vote row does not record which round it came from, so the same prompt voted on twice counts twice. That is by design (one round, one vote).
4. **`forge docs sync` false positives.** It listed about 40 files as STALE, but only on generic identifiers (`text`, `model`, `choice`, `Compare`, `CLAUDE.md`, `.color-ratchet.json`). I read each match and none describes this feature. No other doc described the Compare page, so `docs/compare.md` is new.
5. **Merge with other branches.** When this merges with other branches that change routes, `docs/api-reference.md` and `docs/openapi.json` must be regenerated; the forge brain fact `api-reference-merge` covers this. The colour ratchet must be set to the count of the merged tree.
