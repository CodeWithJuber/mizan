## What & why

This is the evaluation half of the harness-engineering work: Decoding AI's "Harness Engineering Roadmap" (step 8, replay failed runs) and LangChain's trace-analyzer pattern from "Improving Deep Agents with harness engineering". F2a (#342) did the loop: budget notes, effort per step and model profiles. This PR adds two commands; a survey of master (8a9cec24) found neither.

1. **`forge traces analyze [--min N] [--no-transcripts] [--json]`** (Labs).
   - **What is kept.** At Stop, and on a stop-gate block, the hooks append one compact per-session summary to `.forge/trace/sessions.jsonl`. Before this, the session log was deleted at Stop with no failure signals kept.
     - The file is private, gitignored and redacted.
     - Each line is bounded (20 failures, 50 files, 10 corrections), and the log is trimmed past 1 MB.
   - **What is read.** `analyze` reads those summaries, the harness runs and the project's Claude Code transcripts.
     - It counts each session once.
     - It clusters five failure signals deterministically: tool errors, repeated edits of one file, Stop-gate blocks, verification failures and human corrections.
     - It reads the 50 most recent transcripts, the last 5 MB of each, and skips symlinks.
   - **What it proposes.** Rules and lessons go to `.forge/trace/proposals.json`, each with a `forge remember …` command to accept it. **Nothing is applied by itself.**
2. **`forge harness replay --rerun <run>`.**
   - **How it replays.** It plays back a recorded run's model turns under the *current* harness (policy, gate, validators, budget, model profile). Every tool output, verdict and approval is served from the trace.
   - **What it never does:** write a file, run a command, open the network or call a model.
   - **Output:** both outcomes, the `differences`, and `notReplayed` (what the trace cannot supply: arguments cut at 4,000 characters, failed drafts, advisor calls, extensions and elapsed time).
   - **Untrusted config.** It reads `harness/` without requiring trust, so an edit can be tried before `forge harness trust`. Extensions are not loaded, and approved-skill executors are replaced.
   - **Exit code:** 1 when the outcomes differ.

`harness` and `traces` moved from `src/commands.js`, which is at its line ratchet, into `src/commands_harness.js`, following the `commands_certify.js` precedent. No command, alias or flag is lost; the reviewer compared `--help` on master and the branch.

Still to come in a follow-up PR: the rollout eval runner (repeats with pass@k/pass^k, a frozen `lite` set, `forge eval add-failure`, harness A/B through `ladder.js`) and `forge harness jobs work --parallel N` with a worktree per job.

## Checklist
- [x] `npm test` passes: 4890 tests, 4873 pass. 4 fail, and the same 4 fail identically on clean master in this container: a crawl proxy, a mail_audit proxy, standup CLI and serve loopback, which depend on its proxy and loopback. I ran them on a clean master checkout to confirm.
- [x] `npm run check` / Biome: no errors.
- [x] New public functions have a test: `test/traces.test.js` and `test/harness_rerun.test.js`, 13 tests, each failing before its change.
- [x] Conventional commit messages.
- [x] Release note in `changelog.d/ccr-7b6d230e-z77qst-evals.md`.
- [x] No new runtime dependency.
- [ ] Substrate/docs updated if this changes `forge substrate`, `forge impact`, router/gate, or MCP substrate tools: not applicable. The docs that do apply are updated: `docs/HARNESS.md`, `docs/GUIDE.md`, the Mintlify labs and supervised-runs pages, and `docs render`.

## Risk & rollback
- **Risk level:** medium. The Stop and stop-gate hooks now write a trace line. Both calls are in `try/catch` behind a dynamic import, and the gate decision is written before the trace, so a trace failure can't block a session or change the gate. The replay is read-only by construction.
- **Rollback plan:** revert this PR. `.forge/trace/` can be deleted at any time; nothing reads it except `forge traces analyze`.

## Extra checks (tick if applicable)
- [x] `npm run typecheck` passes
- [x] Input validated at boundaries; errors handled (fallback helpers, no empty catches: the ratchet stays at 236)
- [ ] Authorization/ownership checked (not applicable)
- [x] Logs contain no secrets/PII. Every cluster key, example, proposal text and accept command passes through `redactSecrets()`. The test feeds credential-shaped values, built at run time, through a failed command, a file path, a transcript tool error and a harness tool output, and checks that neither the value nor its letters appear anywhere written or printed.
- [x] If AI-assisted: I understand it, verified the package APIs, and it has tests
  - **An independent review** of the diff, spec and tests first said BLOCK on one reproduced leak: cluster keys were stored unredacted, so a token in a failed command reached `sessions.jsonl`, the proposals and the `forge remember` accept command. Fixed in `e20f43a0`, with tests that failed first.
  - **The rest of the review held:**
    - the replay wrote nothing and ran nothing, including with a tampered trace pointing at `../../escape.txt` (denied) and with a missing step file;
    - untrusted `harness/` config can't run project code;
    - the hooks fail safe;
    - proposals are never applied.
  - **Not done:** session ids (Claude Code UUIDs) and file paths that match no known credential format are kept as they are.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
