# PR I (Wide Research): merge main 1dc0c7e, then re-gate

Worktree `/home/user/wt/mizan-wide`, branch `ccr-7b6d230e-z77qst-wide`, head `13281e9` (sixth review ALLOW).
Main is `1dc0c7e` (PR C, the first hour, merged on top of phone, long tasks, connectors, share links).

Merge with `git fetch origin main && git merge --no-edit FETCH_HEAD`. Never rebase, never force.
A trial merge by the lead gave 11 conflicting files.

## Settled resolutions: keep both sides

- **`backend/agents/base.py` (two conflicts).**
  - User-tool allowance: keep the `allows_user_wide_tool` block, then the `allows_user_phone_tool` block, each with its own `return True`.
  - The usage-keys tuple: keep both `"wide",` and `"watcher",`.
- **`backend/memory/mahw.py` (two conflicts).**
  - The trace rows list: keep the `"wide research runs"` row, then main's three phone rows (`phone texts`, `phone calls`, `call answers`).
  - The erase step: keep wide's `wide_run.forget_chat` block, then main's phone block.
- **`backend/api/main.py`, in `_bab_notify`'s push call:** `url or f"/chat/{muraqabah_session(owner_id)}",`.
  Keep wide's `url`/`tag` parameters. Main fixed the link to `/chat/<id>`.
- **`frontend/src/app/router.tsx`.**
  - Main replaced the Automations section with `element: <TasksSection />` (Tasks home plus the automations pages).
  - Keep wide's whole `research` section (`/research/wide`, `WideResearchPage`) as its own route object, then main's `TasksSection` object.
  - Do not restore the old Automations `SectionLayout`.
  - Keep `RequireAdminPage` where main has it.
- **`DESIGN.md`, accessibility list:** take main's longer sentence and add "Wide research" to the list of axe-checked pages.
- **Mechanical files:**
  - **`.forge/decisions.md`:** keep both sides. If I's decision numbers collide with main's, renumber I's to follow main's highest, and update every reference I added.
  - **`CHANGELOG.md`:** keep both sides.
  - **`CLAUDE.md`:** take main's text, then fix the counts as described under Regenerate.
  - **`frontend/e2e/mock-server.mjs`:** keep both route sets; it must pass `node --check`.
  - **`docs/api-reference.md` and `docs/openapi.json`:** `git checkout --theirs` both, then regenerate as below.

## The one hard conflict: `backend/api/iqtisad.py` (7 hunks). This is money code.

Both sides changed how a paid call is admitted, and both must hold after the merge:
- **I (HEAD):** per-run and per-part caps.
  - `Envelope`s bound by `bind_part`, read through `_CAPS`.
  - Reserved under `_CAP_LOCK`.
  - The ticket carries `caps` and `part`.
  - A tight envelope refuses with `BudgetExhausted("run", cap, held, "", reason="run_cap")`.
  - An unpriced model with only a cap bound refuses with period `"run"`.
- **Main (C):** a server-wide day ceiling `everyone_daily_limit()` (`MIZAN_BUDGET_ALL_DAILY_USD`).
  - `ticket.everyone` / `ticket.everyone_day` hold the day a non-admin's call is counted on.
  - Admission runs under `_ADMIT_LOCK`, with `_INFLIGHT_ALL[today]`.
  - A free model (`rates == (0.0, 0.0)`) returns at once.
  - With `priced_only`, an unpriced model is refused for a non-admin.
  - Refusals carry `scope="server"`.
  - `_reserve(ticket, store, limits, ceiling, (day, month, renews), rates, size, images)`.

**Required result:** one `_reserve` that takes main's signature plus `caps`. It computes the money left as the minimum over three things:
- the person's day and month;
- the server's day ceiling (scope "server");
- each bound envelope.

The refusal names whichever was tightest:
- a person's period;
- `scope="server"`;
- `"run"` with `reason="run_cap"`, which also sets `envelope.refused`.

It reserves once:
- into `_INFLIGHT`;
- into `_INFLIGHT_ALL[today]` when `everyone`;
- into each envelope.

**Lock order is fixed:** `_ADMIT_LOCK` first, then `_CAP_LOCK` when caps are bound. Write it down in a comment. Never take them the other way round anywhere in the module.

**Settle and release:** every path (settle, cut-off, error, cancel) must undo exactly what was reserved, including:
- `_INFLIGHT_ALL[everyone_day]`;
- the envelope reservation;
- the part.

Read main's `settle`/`release` and I's envelope `settle`/`release`, and make one path do both.

**Ordering at admission:**
- A free model still costs nothing and needs no cap check, since its cost is 0.
- The priced-only unpriced refusal for a non-admin stays.
- An unpriced model with only a run cap still refuses with period `"run"`.

**Tests**, written before you finish the resolution and checked to fail on a wrong merge. Add them to `tests/test_iqtisad.py`, or to I's envelope test file:
1. A run cap tighter than the server ceiling refuses with `"run"`/`run_cap`. A server ceiling tighter than the run cap refuses with `scope="server"`.
2. One call under both a cap and the ceiling: after settle, `_INFLIGHT`, `_INFLIGHT_ALL` and the envelope's reserved amount are all back to their start, and spent is recorded once in each.
3. The same with a provider error or cancel instead of settle.
4. A free model under a cap is admitted without touching the envelope.

**Run every existing iqtisad and wide test unchanged.** Find them with `ls tests | grep -i -E 'iqtisad|wide|envelope|budget|spend'`. They must all pass. Do not edit an existing assertion to make it pass. If one truly conflicts with the other side's contract, stop and report it with both tests' names.

## Regenerate
- Run `PYTHONPATH=backend:. python3 scripts/api_reference.py`.
- In CLAUDE.md, set the route and line counts for `backend/api/main.py` from that output and `wc -l`.
- In `frontend/`, run `node scripts/color-ratchet.mjs` and set `.color-ratchet.json` max to what it prints. It may only go down from 1486; if I adds raw palette classes, change them to tokens.

## Gates
Heavy commands go under the locks in `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/`: `pytest.lock`, `npm.lock`, `build.lock`, `e2e.lock` and `verify.lock`. Run long commands in the background and wait for them; no sleep or poll loops.

1. Ruff: `ruff check backend/ tests/ scripts/ -q` and `ruff format --check backend/ nlp/ tests/ -q`.
2. Mypy: `PYTHONPATH=backend:. mypy backend/` from the repo root.
3. pytest, twice: once with a fresh `MIZAN_DATA_DIR=$(mktemp -d)` and once with `MIZAN_DATA_DIR=/proc/mizan-nope`. Run these files:
   - the iqtisad, wide, mahw and phone files;
   - `test_account_deletion.py`, `test_api_reference.py`, `test_dynamic_tool_catalog.py`;
   - every test file whose source the merge touched.
4. Frontend: `npm ci` (if `node_modules` is missing), `npm run -s typecheck`, `npm run -s lint`, `npx vitest run`, `npm run -s build`, `npm run -s size`.
5. Playwright: the wide spec plus `smoke`, desktop and phone, `--trace off`, mock port 8863 and preview port 4263. If a config file is needed, keep it local and never commit it.
6. ForgeKit: `forge precommit`, then `forge verify --base origin/main`. Verify must say PASS.

## Commit and report
- Commit the merge, then any fix commit (test first), with the trailers:
  ```
  Co-Authored-By: (attribution trailer)
  Claude-Session: https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
  ```
- Do not push.
- Write `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r22-pri-merge-report.md`. It covers:
  - how each conflict was resolved;
  - the iqtisad design, with file:line and the lock order;
  - the new tests, and that each failed first;
  - gate results, with commands and pass counts;
  - the head SHA.

## Rules
- Never weaken or skip a test or hook.
- Never commit `node_modules`, temporary configs, `dist-e2e` or `.forge/state.md`.
- No bare `git stash`.
- Stop runs only with TaskStop.
- No model IDs in commits, code or docs, except the trailers.
- If the same check fails twice for the same reason, stop and report.
- Never edit between `forge:begin` and `forge:end`.
