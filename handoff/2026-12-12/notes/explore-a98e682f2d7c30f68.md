I mapped all 15 features against origin/master (daed939, v1.27.0), and line numbers are from `git show origin/master:<path>`. ForgeKit has two separate harness layers, and most gaps come from that split:

- **(A) Host hooks.** These are the guards that run inside Claude Code, Codex, Gemini, Cursor, Copilot, Kimi and OpenCode.
- **(B) ForgeKit's own supervised loop.** This is `forge harness run`, MCP `forge_harness_run` and the job worker, built on `src/harness_loop.js`. It talks to OpenAI-compatible routes; the default is local Ollama with `qwen2.5-coder:7b`.

Several of the features you listed (budget warning, stuck detection, checkpoints, compaction, step routing) exist only in (B).

## Feature table

| # | Feature | Status | Where | Gap |
|---|---|---|---|---|
| 1 | PreCompletionChecklist | Partial | `/home/user/forgekit/src/gate.js:290` (gateDecision), `:402` (repairReason), `:532-727` (stopGate); `/home/user/forgekit/src/cortex_hook_main.js:134-149`; `/home/user/forgekit/global/guards/completion-gate.sh:15`; (B) `/home/user/forgekit/src/harness_loop.js:405-438, 546-609` | It checks artifacts, not the task. It never compares the result to the task, the goal or the acceptance criteria. The only spec-related signal is a goal-drift step, added only when the drift monitor fires (≥3 scores, `gate.js:702-709`). It blocks once per session and never makes the model run a self-check pass. |
| 2 | LocalContext | Partial | SessionStart block: `/home/user/forgekit/src/cortex_hook_main.js:150-189`; `/home/user/forgekit/src/orient.js:151-165`; `/home/user/forgekit/src/session.js:152-174`; `detectStack` at `/home/user/forgekit/src/stack.js:1613` (not used at SessionStart) | No cwd, parent or child directory map. No interpreter or tool versions are injected. `detectStack` (languages, frameworks, package managers, test runners, workspaces) is never injected at session start. It reaches the model only inside the UserPromptSubmit advisory's "Verify with:" line, and only when that advisory decides it is worth printing (`/home/user/forgekit/src/substrate.js:76-89, 743-800`). `hasBin` (`/home/user/forgekit/src/util.js:67`) only checks that a binary exists. |
| 3 | LoopDetection | Partial, and the per-file part is effectively broken | `/home/user/forgekit/global/guards/doom-loop.sh:14,34,39-43`; `/home/user/forgekit/src/cortex_hook.js:181-185, 233-272`; `/home/user/forgekit/src/diagnose.js:19,23,114`; (B) `/home/user/forgekit/src/harness_loop.js:677-680, 826-829, 854-859` | See note 3. The one per-file counter writes its warning to stderr with exit 0, so the model never sees it. The visible loop check counts identical test failures, not edits. Per-file edit counts are computed, but only at Stop, to create lessons. |
| 4 | Time budgeting | (B) present; (A) cost-only | (B) `/home/user/forgekit/src/harness_loop.js:22-30, 540-544, 729-731`; `/home/user/forgekit/src/harness_config.js:45-74`; `/home/user/forgekit/src/harness_memory.js:326`. (A) `/home/user/forgekit/global/guards/cost-budget.sh:56-59, 75-83`; `/home/user/forgekit/src/budget.js:26` | Host sessions have no wall-clock or turn/step budget: only tool-call count nudges and a spend check every 100th call. (B) has a single warning at 70% usage and no graduated escalation. |
| 5 | Reasoning sandwich | Missing (closest is step routing in B) | `/home/user/forgekit/src/harness_router.js:10, 409-423`; `/home/user/forgekit/src/route.js:383`; `/home/user/forgekit/global/crew/*.md` | No reasoning-effort setting exists anywhere in `src`. `forge route` picks one model tier per task. (B) routes by step and "strength", not effort, and has no planning step. Final verification is a deterministic command, not a model pass. |
| 6 | Build-verify guidance | Partial | `/home/user/forgekit/source/rules.json` (workflow, testing, end-to-end); `/home/user/forgekit/source/method.json` (proof-of-done, confirm-effect, isolate); `/home/user/forgekit/src/orient.js:156-158`; `/home/user/forgekit/src/development_prompt_library.js:3-11` | No single Plan & Discover → Build (write tests if none) → Verify → Fix section. "Read the full output" is not said anywhere. "Compare to the spec, not your own code" lives only in the independent-reviewer crew and in the master prompt, which is off by default (`/home/user/forgekit/src/development_profile.js:93-106`). |
| 7 | Harness profiles | Partial | `/home/user/forgekit/src/harness_config.js:22, 77-106`; `/home/user/forgekit/src/harness_policy.js:22, 37-53`; `/home/user/forgekit/src/harness_extensions.js:31, 138-141`; `/home/user/forgekit/src/harness_hooks.js:5-19` | Profiles are roles (coder, reviewer, researcher, analyst, browser), not models. No per-model override of prompt, tools or middleware. A route entry holds only endpoint, model, steps, strength and prices. The `harness/` directory is versioned and digest-trusted as a whole, but there is no named profile bundle. |
| 8 | Trace analyzer | Mostly missing (data only) | `/home/user/forgekit/src/harness_trace.js:97, 285, 329, 394-438`; `/home/user/forgekit/src/dash_harness.js:108`; `/home/user/forgekit/src/team_generations.js:1-20, 75`; `/home/user/forgekit/global/guards/session-learner.sh` | No fetching of past host transcripts. The only reader is the opt-in session-learner, one the small model call on sessions with ≥25 user messages. No parallel error-analysis agents, no clustering of failure modes, no proposed harness changes. `forge evidence` is code and source retrieval, not trace analysis. The session event log is deleted at Stop (`cortex_hook_main.js:122`). |
| 9 | Replay failed runs | Mostly missing | `/home/user/forgekit/src/harness_trace.js:329` (replayHarnessRun); `/home/user/forgekit/src/cli/harness.js:223`; `/home/user/forgekit/src/replay/engine.js:1-10, 23, 272` | `forge harness replay` only re-verifies the stored event hash chain; it does not re-execute. `ReplayEngine` reuses verified runs instead of a model call. It is wired to no CLI command; only `test/replay.test.js` and `docs/MATH-CORE.md` reference it. No cohorts and no side-effect-free re-run after a harness change. Finished runs are pruned after 30 days (`harness_trace.js:443-470`). |
| 10 | Custom benchmarks and evals | Partial | `/home/user/forgekit/src/rollout_eval.js:8, 33-67, 102-190, 226-246`; `/home/user/forgekit/src/ladder.js` (α=0.025); `/home/user/forgekit/src/team_generations.js` (release gate d ≥ 1.645·SE); `/home/user/forgekit/src/eval.js`; `/home/user/forgekit/src/guard_eval.js`; `/home/user/forgekit/bench/bench.mjs` | No runner: results are filled in by hand per task (`source: observed\|simulation`). One measurement per arm per task, so no multiple runs. No regression suite grown from real failures, no lite subset. The suite purpose must be `parallel`, `routing` or `context`, so there is no harness or prompt variant. |
| 11 | Compaction | Partial | SessionStart matcher `startup\|resume\|clear\|compact` in `/home/user/forgekit/hooks/hooks.json` and `/home/user/forgekit/global/settings.template.json`; `/home/user/forgekit/src/handoff.js:26, 228-254`; (B) `/home/user/forgekit/src/harness_memory.js:266-353` | No PreCompact hook in any manifest or host table. Nothing is snapshotted before compaction: `.forge/state.md` is written only by an explicit `forge handoff`. The current plan, last failing test and recent session events are not summarized into what is re-injected. |
| 12 | Steering queue | Missing | Closest mechanism: `/home/user/forgekit/src/hook_evidence.js:33, 58` (queueQuery/takeQuery); (B) abort, resume and approvals at `harness_loop.js:266-269, 734-753` | No way to redirect a running agent mid-turn. The deferred-query queue already carries text from prompt time to the next PostToolUse for Cursor and Copilot, so it could be reused for this. |
| 13 | LSP diagnostics | Missing (thin syntax check only) | `/home/user/forgekit/src/edit_review.js:65-124`; `/home/user/forgekit/global/guards/format-on-edit.sh` | The post-edit review only scans for secrets and merge markers, parses `.json`, and runs `node --check` on `.mjs`/`.cjs`. No `.js`/`.ts`/`.py` check and no type or lint output. format-on-edit runs `ruff check --fix` and the formatters but throws their output away (`run()` sends it to /dev/null). `tsc --noEmit` is recommended in text, never run (`substrate.js:70`). |
| 14 | Subagents | Present (read-only) | `/home/user/forgekit/global/crew/*.md`; `/home/user/forgekit/.claude-plugin/plugin.json`; `/home/user/forgekit/source/orchestration.json` (parallelCap 2); `/home/user/forgekit/src/evidence_team.js:236-310, 372-460`; `/home/user/forgekit/src/harness_council.js:543, 658` | Workers are read-only (`Read,Grep,Glob`, the small model). No scoped writing children in their own worktree. No SubagentStop hook. The parallel cap is enforced only inside `forge team`; for the host's own subagents it is just a rule in text. |
| 15 | Headless runs | Partial | `/home/user/forgekit/src/harness_gateway.js:6, 55`; `/home/user/forgekit/src/harness_jobs.js:125, 161, 198`; `/home/user/forgekit/src/harness_jobs_cli.js:98-144`; `/home/user/forgekit/src/harness_jobs_store.py:128-130`; `/home/user/forgekit/src/emit/hooks.js:53-66` | `jobs work` runs one job per call, in the same checkout. No branch or worktree per job and no parallel worker pool. No daemon: something outside must call `tick`/`work`. The only worktree use in the codebase is `forge imagine --run` (detached HEAD, tests only). |

## Notes with numbers

**1. Stop gate.**
- **What fires, and the numbers.**
  - It blocks only when code changed and test evidence or docs/state evidence is missing (`gate.js:339-342`).
  - Test evidence means one of:
    - a fresh, signed `forge verify` PASS bound to the current tree hash;
    - a signed e2e run;
    - a non-empty test file with added code lines.
  - Docs/state evidence means a doc changed, or `.forge/state.md` or `decisions.md` was modified after session start.
- **Exemptions.**
  - UI-only and config-only changes have lighter rows.
  - Test-only changes pass.
- **Bypasses.**
  - It blocks once per session, enforced by a signed marker (`:544-546, 693-701`).
  - It is skipped when `stop_hook_active` is set or there is no `session_id`.
  - Kill switch: `FORGE_STOPGATE=0`.
- **What the block says.** The reason is a repair checklist: verify, `docs sync`, handoff, decide, plus co-change and hazard lines.
- **Other Stop guards are invisible.** `lean-guard.sh` (default 400 lines) and `session-learner.sh` also run at Stop. lean-guard prints to stderr with exit 0, so the model never sees it.
- **(B) loop.**
  - A final answer triggers `verify()`, with up to 3 repairs.
  - Model checkpoints are given the task and acceptance criteria and return continue / correct / stop. They run every 5 turns (3 for high-risk tasks), after 2 consecutive errors from the same tool, and after a failed verification.

**2. SessionStart injection.** It sends, in order: the native-harness instruction, orientation (≤900 bytes), the master development prompt only if a profile was chosen, up to 8 lessons, the goal, state.md (≤8192 bytes), and the last 10 commits plus up to 20 status lines. It also runs `recall-load.sh` (the memory index). The SessionStart byte cap is 12000 (`/home/user/forgekit/hooks/budget.json`).

**3. LoopDetection diagnosis.**
- **(a) doom-loop.sh is a per-file counter in practice.**
  - Signature: `cksum(tool_name|command|file_path)` (line 14). For Edit and Write the command is empty, so the signature is effectively (tool, file).
  - Window: the last 8 matched PreToolUse calls (`tail -n 7` plus the new one).
  - Threshold: 4 (`FORGE_LOOP_THRESHOLD`).
  - Edit, MultiEdit and Write on the same file count separately, and Bash calls dilute the window.
  - **Why it never reaches the model.** The warning goes to stderr with exit 0 (lines 41-43). Claude Code does not show that to the model. Through `forge hooks run`, `interpret()` ignores stderr on exit 0 (`/home/user/forgekit/src/hosts.js:642-658`). `cost-budget.sh:6-8` documents this exact bug class as "B8". `test/doomloop.test.js` only checks the stderr text, so tests pass.
- **(b) cortex pre-edit check.** `detectDoomLoop` (`cortex_hook.js:233`, threshold 3) fires when the same failing-Bash output signature repeats. It is emitted as visible PreToolUse context before Edit/Write/MultiEdit (`cortex_hook_main.js:190-205`). This counts identical failures, not edits.
- **(c) `forge diagnose`.** It is manual (CLI or MCP `forge_diagnose`). K=3 over a ring of the last 50 failures; it records a diagnosis and an escalation directive.
- **(d) Stop-time episodes.** `detectEpisodes` does count edits per file: 2 edits = self-correction signal, 3 = thrash (`cortex_hook.js:181-185`). It only runs at Stop.
- **(e) (B) stuck detection.** The run stops as `stuck_repeat` after more than 3 identical (name, args) calls.
- **Easiest fix.** Edit events are already recorded per session at PostToolUse capture (`cortex_hook_main.js:87-104`, in `.forge/sessions/<sid>.jsonl`). So pre-edit can read per-file counts directly, or doom-loop.sh can emit `additionalContext` JSON the way `cost-budget.sh emit()` does.

**4. Budget numbers.**
- **(B) defaults.** 12 turns, 24000 tokens, 180000 ms, 24 tool calls, 3 repairs.
- **(B) priority classes.**

  | Class | Turns | Tokens | Minutes | Tool calls |
  |---|---|---|---|---|
  | P0 | 25 | 400k | 60 | 120 |
  | P1 | 25 | 200k | 30 | 80 |
  | P2 | 15 | 120k | 20 | 50 |
  | P3 | 8 | 60k | 10 | 25 |

- **(B) thresholds.**
  - At ≥70% usage it injects: "Budget warning: finish the required work and head for verification." It also stops loading recalled memory at that point.
  - At ≥90% it denies optional tools.
- **(A) host nudges.** Tool-call nudges at 250, 500, 1000 and 2000 calls. A spend check every 100th call: alert at 80%, ask when over budget, deny only with `--hard`.

**5. Routing.** Tier cutoffs are haiku 0.25, sonnet 0.55, opus 0.8. In (B), "strong" steps are `security`, `approval`, `decide` and `review`; they pick the highest-strength route, and the review route must use a different model from the author. The loop only ever calls the `code`, `checkpoint` and `review` steps.

**14. `forge team` caps.**
- Worker count: `min(maxWorkers ?? 6, parallelCap, scoped ? 3 : 6)`, with `maxWorkers` limited to 1–6.
- Execution: `claude -p --bare --restricted --strict-mcp-config --no-session-persistence --tools Read,Grep,Glob --model haiku --max-budget-usd <budget/n>`, all workers started at once (`Promise.all`).

## Hook events installed per host

The canonical event list is `/home/user/forgekit/src/hosts.js:65-66`, and the host rows are `:82-253`. **No host gets PreCompact or SubagentStop**; there are no references to either anywhere in src, global, hooks or templates.

| Host (file written) | SessionStart | UserPromptSubmit | PreToolUse | PostToolUse | PostToolUseFailure | Stop |
|---|---|---|---|---|---|---|
| Claude Code (`.claude/settings.json`; also the plugin's `hooks/hooks.json` and user-level `settings.template.json`) | yes | yes | yes | yes | yes | yes |
| Codex (`.codex/hooks.json`; plugin `hooks/codex.json`) | yes | yes | yes, no "ask" | yes | – | yes (must print `{}`) |
| Gemini (`.gemini/settings.json`) | SessionStart | BeforeAgent | BeforeTool (no context) | AfterTool | – | AfterAgent |
| Cursor (`.cursor/hooks.json`) | sessionStart | beforeSubmitPrompt (block only) | beforeShellExecution, beforeMCPExecution (fail-closed), preToolUse | postToolUse | postToolUseFailure | stop (follow-up message) |
| Copilot (`.github/hooks/forge.json`) | sessionStart | userPromptSubmitted (no context) | preToolUse | postToolUse | postToolUseFailure | agentStop |
| Kimi (`kimi.plugin.json`, per user) | yes (no context) | yes | yes | yes | yes | yes |
| OpenCode (`.opencode/plugins/forgekit.js`) | yes | yes | yes | yes | – | yes (advisory only, per docs) |
| Devin | uses Claude's file | | | | | |

**Guard chain**, the one list of what runs when (`/home/user/forgekit/hooks/hooks.json`):
- **SessionStart:** `recall-load.sh`, `cortex.sh session-start`.
- **UserPromptSubmit:** `cortex.sh prompt`, `cortex.sh preflight`.
- **PreToolUse:**
  - `protect-paths.sh` (all tools);
  - `cost-budget.sh` and `doom-loop.sh` (Edit, Write, MultiEdit, NotebookEdit, Bash);
  - `dep-gate.sh` (Bash, Edit, Write, MultiEdit);
  - `cortex.sh pre-edit` (Edit, Write, MultiEdit).
- **PostToolUse:**
  - `format-on-edit.sh` and `cortex.sh capture` after edits;
  - `secret-redact.sh` and `cortex.sh capture` after Bash, Read, Grep, WebFetch, NotebookEdit and MCP tools.
- **PostToolUseFailure:** `cortex.sh failure`.
- **Stop:** `completion-gate.sh`, `lean-guard.sh`, `session-learner.sh`, `cortex.sh stop` (runs detached).

**Generation and dispatch:**
- **Where each wiring comes from.**
  - User level: `forge init` merges the template (`/home/user/forgekit/src/init.js:203`).
  - Project level: `forge hooks on` calls `applyHooks` (`/home/user/forgekit/src/emit/hooks.js:161`); `forge sync` keeps it current via `emitProjectHooks` (`:217`).
  - Hook timeouts: 60s for SessionStart and Stop, 30s otherwise, 180s when bootstrapping (`emit/hooks.js:27-36`).
- **What happens on each event.**
  - The host calls `forge hooks run <host> <event>`, handled at `/home/user/forgekit/src/cli.js:1086-1103`.
  - `runHook` (`hosts.js:955`) normalizes the payload (`:413`) and builds the guard chain from `hooks/hooks.json` (`:521, :533`).
  - Each guard is spawned through `/home/user/forgekit/global/guards/run.mjs` (fail-closed policy at `:134`, byte budgets at `:159`). The results are interpreted (`:628`), merged, and rendered in the host's dialect (`:706+`).
  - Each guard has a 25s timeout; a patch is checked for at most 8 files.

## Test layout and the pattern to follow

- **Running tests.** `npm test` runs `node --test --import ./test/_setup.js test/*.test.js`. There are about 230 flat `test/<module>.test.js` files, one per module (e.g. `hosts`, `gate`, `stop_gate`, `cortex_hook`, `cortex_hook_main`, `cortex_preedit`, `doomloop`, `harness_loop`, `harness_memory`, `rollout_eval`, `replay`, `settings_template`, `hook_manifests`).
- **Pattern to copy for a new hook advisory: the cortex pre-edit doom-loop check.**
  1. **Pure detector** in `/home/user/forgekit/src/cortex_hook.js` (like `detectDoomLoop`/`doomLoopAdvisory` at `:233-272`), with unit tests.
  2. **Wiring** as a mode in `/home/user/forgekit/src/cortex_hook_main.js` (pre-edit at `:190-205`), emitting `hookSpecificOutput.additionalContext` through `emit()` (`:328-334`). Never use stderr with exit 0.
  3. **Manifest entry** in `/home/user/forgekit/hooks/hooks.json`, `/home/user/forgekit/global/settings.template.json` and the repo's own `/home/user/forgekit/.claude/settings.json`. Two tests enforce that these agree: `test/settings_template.test.js` and `test/hook_manifests.test.js`. Doctor also derives the required guards from the template (`/home/user/forgekit/src/doctor.js:69-89`).
  4. **Spawn-level test** like `/home/user/forgekit/test/cortex_preedit.test.js`, plus a cross-host case in `test/hosts.test.js`.
- **Pattern for a blocking Stop feature.** `gate.js` plus `completion-gate.sh`, tested in `test/stop_gate.test.js` and `test/gate.test.js`.
- **Adding a new event (for example PreCompact).** Touch all of these:
  - the event list in `hosts.js:65` and the host rows;
  - `HOOK_TIMEOUT_S`;
  - `DEFAULT_HOOK_BUDGET` and `hooks/budget.json`;
  - `hooks/hooks.json`, `settings.template.json`, `hooks/codex.json` and `kimi.plugin.json`;
  - then regenerate the host-hooks table with docs render.

## Docs, changelog and the docs gate

- **Changelog.** Add a new file `changelog.d/<branch>.md` with Keep a Changelog sections (`/home/user/forgekit/changelog.d/README.md`). Leave `[Unreleased]` empty, because `docs check` refuses entries there. `scripts/bump.mjs` folds the files into the changelog at release.
- **`node src/cli.js docs render`** regenerates the machine-owned `forge:render` blocks: command and MCP tool tables, the host-hooks table in `docs/HARNESS.md`, and `mintlify/changelog/overview.mdx`.
- **`node src/cli.js docs check`** compares commands, environment variables, MCP tools, the changelog and prices against `README.md`, `docs/OVERVIEW.md`, `docs/EVIDENCE.md`, `docs/GUIDE.md`, `ARCHITECTURE.md` and `ROADMAP.md` (`/home/user/forgekit/src/docs_check.js:22-29`).
  - Every environment variable a source file or guard reads must appear in the table around `/home/user/forgekit/docs/GUIDE.md:2878-2885` (`envVarsRead`, `docs_check.js:70`).
  - The guard table to update is `/home/user/forgekit/docs/INTEGRATIONS.md:103-117`.
- **Pre-commit sequence** (from `/home/user/forgekit/CLAUDE.md`): `npm test && npx biome check && npm run typecheck && node src/cli.js docs check`.

I used no memory notes for this.