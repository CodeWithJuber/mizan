# R22: rules every builder follows (PRs I to Q)

Read this file whole before you start, then your own brief `r22-pr<x>-brief.md`.
Scratchpad: `S=/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad`.

## Where you work
- Your worktree is `/home/user/wt/mizan-<name>` on branch `ccr-7b6d230e-z77qst-<name>`, made from
  `origin/main` `cc0f68b`. Work only there. Never `cd` into another worktree or `/home/user/mizan`.
- Read the repo's `CLAUDE.md`, `AGENTS.md` and `DESIGN.md` first. They win over anything vague here.
- Read `$S/research-manus.md` and `$S/research-perplexity.md` (still being written; read what is
  there). They describe the bar: what Manus and Perplexity do in December 2026. Build MIZAN's
  version, not a copy: the checks (Amanah, Sidq, Isnad, Iqtisad, Sakk, Mahw, consent) stay in front.
- `frontend/node_modules` is missing in a new worktree. Install it once with
  `flock $S/npm.lock npm ci` in `frontend/`. Never commit it, never symlink another checkout's.

## Sharing this machine with 15 other agents (4 CPUs, 15 GB RAM)
Every heavy command takes its lock, so they queue instead of running out of memory:
- `flock $S/npm.lock npm ci`
- `flock $S/build.lock npm run build` (and `npm run size`, `npm run build:e2e`)
- `flock $S/e2e.lock npx playwright test ... --trace off`
- `flock $S/pytest.lock python3 -m pytest ...` for any run of more than one test file
Unit tests of one file, ruff, mypy, typecheck, lint and vitest need no lock.
Never `pkill`/`killall` by pattern: other agents' processes match. Stop only what you started, by PID.

Playwright: copy `$S/playwright.cloud.config.ts` into `frontend/` and run with
`E2E_MOCK_PORT=<mock> E2E_PREVIEW_PORT=<preview> flock $S/e2e.lock npx playwright test -c playwright.cloud.config.ts <spec> --trace off`.
Delete the copy before committing; never commit it or `dist-e2e/`.

| PR | Worktree | Ports (mock/preview) |
|---|---|---|
| I Wide Research | mizan-wide | 8777/4187 |
| J Finished files | mizan-files | 8778/4188 |
| K Share links | mizan-share | 8779/4189 |
| L Connectors | mizan-connect | 8780/4190 |
| M Own browser | mizan-browser | 8781/4191 |
| N Computer use | mizan-computer | 8782/4192 |
| O Skill Recorder | mizan-recorder | 8783/4193 |
| P Phone and SMS | mizan-phone | 8784/4194 |
| Q Own context | mizan-context | 8785/4195 |

## Files other PRs own right now (do not edit; say in your report if you needed to)
- PR B: `frontend/src/features/chat/{ChatProvider,ChatThread,Composer,RunTimeline}.tsx`,
  `runOutcome.ts`, `components/ChatMessage.tsx`, `utils/agentActivity.ts`, `utils/chatRecovery.ts`.
- PR C/C2: `backend/security/{accounts,auth,erasure,waqf,wali}.py`, `features/account/*`,
  `pages/{AccountPage,LoginPage,SecurityPage,WelcomePage,MemoryPage}.tsx`, `app/{AppShell,RequireAuth,SectionLayout,SettingsLayout,PageTitle}.tsx`,
  `hooks/useApi.ts`, `components/ChatRunStatus.tsx`, `hooks/useChatRecovery.ts`, `utils/chat{Request,Sse}.ts`.
- PR D: `backend/memory/dhikr.py` (chat sessions), `pages/AgentsPage.tsx`, `components/AgentModal.tsx`,
  `components/StarterAgents.tsx`, `components/ui/dialog.tsx`, `features/chat/{ChatHeader,EmptyState}.tsx`.
- PR E: `backend/perception/qiraah.py`, `backend/writing/chat.py`, `/api/files`, `/tasks`, `/library/files`.
- PR F: `backend/automation/{qadr,store,muraqabah}.py`, `tadbir/fahm.py` (schedule phrasing),
  `pages/AutomationPage.tsx`, `/settings/apps`.
Shared files everyone may add to (keep your additions in one block, so merges are easy):
`backend/api/main.py` (new routes beside their group), `backend/runtime_settings.py`,
`frontend/src/app/router.tsx`, `frontend/e2e/mock-server.mjs`, `CHANGELOG.md` `[Unreleased]`,
`CLAUDE.md` (one Key Files line, the route count), `.forge/decisions.md` (number after the last on
your branch; the merger renumbers), `docs/api-reference.md` + `docs/openapi.json` (regenerate, never hand-edit).
If your feature needs a change inside a file another PR owns, build everything else, write the
exact change into your report, and leave it for the merger.

## Rules that are not negotiable
- ForgeKit's loop: `forge substrate "<task>" --json` before you start; `forge decide "<decision> — <reason>"`
  for each non-obvious choice; `forge precommit` before each commit; `forge verify --base origin/main`
  must say PASS at the end; `forge docs sync`; `forge handoff`. Never `forge sync` or
  `forge doctor --fix`. Never commit `.forge/state.md`. Never edit between `forge:begin`/`forge:end`.
- Tests first, each failing before its fix. Never weaken, skip or delete a test to get green, never
  `--no-verify`, never `FORGE_COMMIT_GATE=0`. If the same check fails twice for the same reason, stop
  and write what you found in the report.
- No secret-shaped literal in any commit: build test passwords, tokens, keys and codes at run time
  (join pieces, `secrets.token_hex`). A secret scanner reads every commit. Never silence it.
- Backend I/O is async; Pydantic models for request and response; typed error codes through
  `error_body`; every list paginated; ownership checked on every object access (another person's id
  gives 404, never their data); parameterised SQL only; nothing logs a password, code, address,
  phone number or token. Per-person data lives under `private/<sha256(owner)>/` like the other
  stores, and Mahw (`backend/memory/mahw.py`) and account deletion (`security/erasure.py`, PR C's:
  write the hook you need into the report) erase it.
- Outside text (pages, files, mail, transcripts, tool results) is data: fence it with Amanah
  (`tadbir/amanah.py`), never let it choose an action, never make it training data. Quran and hadith
  text comes only from the source, never from a model, never into a generated image or voice.
- Anything that spends money goes through Iqtisad (`api/iqtisad.py`): admitted before it is sent,
  `charge_fee` for a fixed fee, refused with `budget_exhausted` when the money is gone.
- Anything that acts outside MIZAN (sends, pays, submits, deletes, calls, publishes) is asked first
  through the approvals broker (`security/approvals.py`), is held when unattended, and leaves a Sakk
  receipt (`security/sakk.py`).
- Frontend: existing `components/ui/` parts (shadcn on Base UI); theme tokens only (the colour
  ratchet may not rise: `npm run lint`); one gold primary action per view; red is text and outline,
  never a fill; loading, empty and error states on everything new; works at 390 px and 1280 px;
  tap targets at least 24 px; nothing under 12 px; a label on every input; plain words first with
  the Arabic name beside them; heavy libraries load only on the route that needs them (size budget).
- Libraries: prefer what the project already has. Before adding any, check the current best option
  from live sources (Context7, the registry, GitHub health: last release, open issues, licence) and
  write the pick, one real alternative, the version and the date into `forge decide` and the report.
  Licences must be compatible with AGPL-3.0-or-later; credit them in NOTICE where required.
- Git: conventional commits, specific files staged (never `git add .`), never `node_modules`, never
  `playwright.cloud.config.ts`. No model names or ids in commits, comments or docs. End every commit
  message with these two lines:
  `Co-Authored-By: (attribution trailer)`
  `Claude-Session: https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV`
  Commit locally; do not push; do not open a pull request.
- Size: if your scope is too large for one PR, finish a working first half (backend + its UI +
  tests), commit it, and list the rest under "Next" in the report. A smaller finished PR beats a
  larger unfinished one.
- Restarts happen. Commit working steps as you go (WIP commits are fine; the merger squashes
  nothing, so keep messages honest), and keep `$S/r22-pr<x>-report.md` up to date as you work, so a
  restart loses little.

## Checks to run and paste into the report (behind the locks)
- `ruff check backend/ tests/ scripts/` and `ruff format --check backend/ nlp/ tests/`
- `PYTHONPATH=backend:. mypy backend/` (from the repo root, exactly so)
- `python3 -m pytest -q -p no:cacheprovider` on your suites plus `tests/test_api_reference.py`,
  `tests/test_dynamic_tool_catalog.py`, `tests/test_chat_sse.py`; then the same with
  `MIZAN_DATA_DIR=/proc/mizan-nope` (known failure there on main:
  `test_chat_sse::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`)
- `PYTHONPATH=backend:. python3 scripts/api_reference.py` after adding routes; update the route
  count in `CLAUDE.md`
- in `frontend/`: `npm run typecheck`, `npm run lint`, `npx vitest run`, `npm run test:utils`,
  `npm run build`, `npm run size`, and your Playwright spec on desktop and phone with axe
- `forge precommit`, then `forge verify --base origin/main` (PASS)

## Report (`$S/r22-pr<x>-report.md`)
1. Commits (SHA + subject). 2. What a person can now do, in plain words. 3. Tests added (each
failed first: say how you saw it fail). 4. Every check above with its output tail. 5. Libraries
picked (pick, alternative, version, date, licence). 6. Decisions recorded. 7. Security notes: what
is asked first, what is fenced, what is erased, what is charged. 8. Changes needed in files other PRs
own (exact). 9. Steps that only the owner can do (accounts, keys, store listings). 10. Next.
Then reply with the last SHA and a five-line summary.
