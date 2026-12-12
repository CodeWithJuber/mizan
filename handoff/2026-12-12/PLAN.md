# Plan: ForgeKit for every session, fully autonomous Mizan agents, production-ready connectors

## R22 (9 Dec): everything in parallel again, plus Manus- and Perplexity-class agent features

### Status on 12 Dec, 02:15 UTC: restarted again; #90 is green

**Context.** The container restarted at about 02:05 UTC, and the session came back in plan mode. I checked everything read-only. Every worktree is committed and clean.

**Merged since the last status:** #87 (connectors), E (long tasks) and #89 (phone, `3ab0a47`). Main is `3ab0a47`.

**Open: #90, C (the first hour).**
- Draft, head `4a19591`, `mergeable_state: clean`.
- **CI on `4a19591`: every check passes.** The skipped ones (lint, images, provenance, Ruh) run on main after the merge.
- Its full release checks passed before the push: mypy, e2e 211 passed, `forge verify` PASS, secret scan 0, ruff, and the frontend typecheck and lint.

**Lost in the restart:** the composed branch's `forge verify` run. Its mypy (clean) and e2e (199 passed) had finished before the restart.

**Reviews:**
- **J, sixth look:** finished before the restart, but plan mode stopped it from writing its report. Provisional ALLOW.
  - The cap, the cache, and the parse fixes all work, with probes for each.
  - ruff and mypy are clean. Its pytest run was cut at 45%.
  - Four non-blocking notes:
    1. texts under 2,000 characters bypass the cap (1,000 distinct ones delayed other thread work up to 8.7 s);
    2. a cancelled request frees its slot while its thread runs on (not reachable over plain HTTP today);
    3. the shared cache shows whether a given text was checked lately;
    4. the docs overstate how much the cap bounds the pause.
- **Q:** the independent review agent is still running.

**Steps on approval:**
1. **#90.**
   - Mark it ready, which starts Codex's security review.
   - Try auto-merge. If it is refused, merge pinned to `4a19591` once Codex is clean with no open threads.
   - Then unsubscribe, delete check-in `trig_01CWT3h9EChTkw39HSVvK1oC`, move `refs/ship/main`, and confirm main's CI on the merge commit.
2. **Composed.**
   - Rerun the release checks (`lead-ship-checks.sh … composed2`) in the background.
   - If #90 merges first, merge the new main in first, keeping both sides, then run the checks once.
   - Fill in the PR body, push, open a draft PR, subscribe, and mark it ready when green.
3. **J.**
   - The sixth-look agent reruns its pytest gate, and the two timing tests three times each, then writes its report.
   - On ALLOW, J's builder fixes notes 3 and 4 test-first: the cache is keyed by person, and the docs give the measured pause. Notes 1 and 2 go in the PR body as known limits.
   - Then the ship checks and the PR. J ships after I, with pictures off.
4. **Q.** Wait for its review. After C merges, Q's builder merges main and wires the four pieces:
   - Settings nav;
   - the composer's `/` list;
   - Try, History and Knowledge in the agent dialog;
   - the two erasure hooks.
   Then a short look, the ship checks and the PR. Q ships last.
5. **Then the order continues:** C2, I, J, composed (as soon as its checks allow), M (decisions renumbered to D-0340+), N, Q.
   - Each PR: ready when green, auto-merge or a merge pinned to the head once Codex is clean.
   - Agents run on the mid-size model. The router says the largest model, but the largest model is out until 18 Dec 09:00 UTC.
   - If the same check fails twice for the same reason, I stop and report.

**Verification:** `merged: true` for each PR; main's CI green on each merge commit; every fix has a test that failed before it.

### Status on 11 Dec, 20:55 UTC: the container restarted again; what is left to ship

**Context.** The container restarted at about 20:51 UTC, and the session came back in plan mode. I checked everything read-only, and nothing committed was lost.

**Merged since 16:15:**
- share links (#85, 19:52);
- the link fix (#86, 20:08, merge `bf67abd`). Main's CI on `bf67abd` is green on every job.

**Open:** #87, connectors (L), draft, head `2accd3d`.
- The first CI run failed one test. CI's newer PyYAML (6.0.4) refuses deep nesting before MIZAN's own check, so the answer was "invalid" instead of "too deep". I reproduced it and fixed it, test first.
- On `2accd3d`, every check passes except the Python tests, which were still running.

**Lost in the restart:**
- E's full release-check run;
- the composed-address builder's failing-first run.

**Paused, not lost.** The P and I builders are alive and stopped when plan mode came on. Their work in the worktrees is intact, and each wrote its remaining steps down.
- **P:** the accent-mark fix is edited and tested (12 of 20 new cases failed first, 223 now pass, the fuzz shows 0 differences). It is not committed yet.
- **I:** item 3's tests are written and failing. Its item 2 reports misses ("Sunnat", तफसीर, سنت) and some over-refusals ("Prayer room", "Fasting", "Quote of the CEO"), which go to the re-review.

**Where each branch stands:**

| Branch | Tip | State |
|---|---|---|
| E long tasks | `4ae49d1` | Main merged in. The 5 browser failures were the tests, not the app (shared mock state, a loose "Save" match), and are fixed. Needs the release checks rerun. A leftover `playwright.cloud.config.ts` from my run must be deleted, not committed. |
| P phone | `7888a25` | Review ALLOW. The accent-mark fix is half done (uncommitted `inbound.py` + test), then main merges in. |
| C first hour | `2382196` | Review ALLOW. The late-receipt fix is in, decisions renumbered to D-0410+. Needs main merged in and the release checks. |
| I Wide Research | `b18a0c2` | Third review: the "sources not loaded" and one-word column fixes are committed. Items 3–6 remain, with an uncommitted test. |
| J finished files | `7b13f0a` | Pictures are off by default; the guard missed its bars 3 times. **Re-review: BLOCK, narrow** (four items below). |
| Composed-address rule | `bcd767b` | **Re-review: BLOCK.** The address scan is quadratic, and several exits leave unasked. The item-1 tests are written, untracked. Items 1–6 remain. |
| M own browser | `1c6b3e5` | Review done; waits for C. |
| C2, N, Q, research | | Wait for C, or not resumed yet. |

**J's four re-review items:**
1. **Sacred guard.** A quoted name next to "text", "title" or "caption" is skipped. For example, `Portrait of "Prophet Muhammad" with a caption` is not refused. **Fix:** the sacred check reads the full text, with the reviewer's probes as tests.
2. **The admin setting** must state the measured numbers: 62% of forbidden requests refused against a 95% bar; 8.6% of allowed requests wrongly refused against 5%; animals 2 of 18; and the returned picture is not checked.
3. **Long prompts.** The reader only sees the first 512 tokens, so a long harbour description ending in "a smiling woman portrait" passes. **Fix:** read every window, and refuse if any window reads as a living being.
4. **Sites and Writing exports get no scripture check.** My recommended defaults, which approving this plan accepts:
   - a published site is checked at publish: an altered Quran or hadith quote refuses the publish and names the page;
   - a Writing export keeps the person's own words, but marks any passage given under a reference that differs from the source and offers the source text. Nothing is changed silently.

**Steps on approval:**
1. **#87.** When its Python tests pass, mark it ready and turn on auto-merge, or merge pinned to the head. The 21:12 check-in stays.
2. **E.**
   - Delete the leftover config and rerun the full release checks on `4ae49d1`.
   - Correct two claims in its PR description: `forge precommit` did not run on the three test-fix commits, and `make check` was not run as one command.
   - Then push, open a draft PR, subscribe, and mark it ready when green.
3. **Resume the builders** on the mid-size model. The router picks the largest model for these risky changes, but the largest model is out until 18 Dec 09:00 UTC. If a resume fails, a new agent starts from the report and the worktree.
   - P: the accent-mark fix, then merge main.
   - I: items 3–6.
   - Composed: items 1–6, the quadratic scan first.
   - J: the four items above.
4. **After each:** a fresh independent re-review, then my release checks (mypy, every browser test, `forge verify`, the secret scan), a draft PR and auto-merge.
5. **Ship order:** #87, E, P, C, C2, I, J, composed, M, N, Q. Composed's base, the link fix, is merged, so it ships as soon as its review allows.
6. **Unchanged:**
   - pictures stay off until a guard meets its bars; checking the finished picture itself needs a plan of its own;
   - I tell you at once if a limit stops the agents or one waits on a permission prompt.

**Follow-ups noted, not in these PRs:**
- A run that slips past both deletion guards could still write a message, a note or learned state after an account is deleted. Closing it needs a "deleted" mark that every writer checks.
- The receipt test `test_a_new_checkpoint_is_signed_when_a_chain_moves` fails with an unwritable data folder, on main too.
- `test_sakk` and `test_account_deletion` depend on the order they run in.

### Status on 11 Dec, 16:15 UTC: restarted once more; four PRs merged today; the next round is ready to send

**Context.** The container restarted at 16:10 UTC and the session came back in plan mode. I checked everything read-only. Every worktree is committed and clean, and no agent was running: the last round had all reported. Nothing was lost.

**Merged today:** personal agents (#80), agentic UX (#81), Skill Recorder (#82) and agents that work alone (#83). You merged #82 and #83 at 16:03, on the heads I had checked. Main is `b668a10`. Its CI has passed every job except the Python test job, which is still running.

**Where each open PR stands:**

| PR | Head | State |
|---|---|---|
| K share links | `998b248` | **One bug blocks it.** "Share this answer" fails on every real answer: the app sends one id and the server matches another. The browser test passed only because the mock server was more lenient than the real one. A small fix |
| E long tasks | `14e538c` | Review: ALLOW. Three small items left; the main one: a late "not found" can move you to `/chat` after you have left the chat page |
| L connectors | `a492b1d` | Review: ALLOW. Its menus still need wiring into the composer |
| P phone and SMS | `072c48a` | The second blocking finding is fixed: a faked text could leak data through the answer's link check. Needs its re-review. I looked up the two open Twilio facts |
| C first hour | `b8e4dd9` | Fix commit 5 landed: RunPod jobs now pass the spending limits. The builder also found that audio transcription was open to anyone on the server's key; it is now administrators only. Needs its re-review |
| I Wide Research | `2c125db` | **First review: BLOCK**, for three reasons: a quote is never checked against the page it cites; Quran, hadith and rulings are not handled; a web page can make a helper start a run. Five smaller items |
| M own browser | `fd435ff` | Built (device layer, Settings → Devices, the tool, the extension for Chromium, Firefox and Safari). Not reviewed |
| J finished files | `80d877c` | Built (slides, spreadsheets, Word and PDF, images, hosted sites). Not reviewed |
| N computer use | `8b43800` | Built. Not reviewed; it ships after M |
| C2 pages for everyone | `872c93f` | Waits for C |
| Q own context, research | | Not resumed yet |

**Steps on approval:**
1. **Main.** Confirm the Python test job on `b668a10` is green. If it is red, I read its log and fix the cause on a new branch.
2. **Start eight agents at once** (the largest model; resumed by id, or a new agent from the report and worktree if a resume fails):
   - K's builder: share an answer by the id the app sends, test first, with the mock server following the real rule; a retry when the dialog fails to load.
   - E's builder: the three small items, then merge K's branch in.
   - L's builder: the connector menu and the model picker in the composer, two small hardening notes, then merge K's branch in.
   - I's builder: the three blocking findings and the five smaller ones, each test first. Quran and hadith text in a table comes only from the source, and a ruling ends with a referral to a scholar.
   - C's reviewer: re-review of commit 5.
   - P's reviewer: re-review of `072c48a`.
   - Two new independent reviewers: M and J.
   - As slots free: P's builder (accept Twilio ids in either letter case; the phone approval preview and the Settings entry), N's review, Q's builder, the two research agents.
3. **Ship in this order**, each branch built on the one before it: K, E, L, P, then C (with the account screens, and account deletion erasing what K, O, L, P, I and J keep), C2, I, J, M, N, Q. For each one: the reviewer's last look says ALLOW; I run the type check, every browser test, `forge verify` and the secret scan; then draft PR, ready when green, auto-merge (or a merge pinned to the checked head).
4. **One fix of its own, to check first.** P's review showed that the answer's link check requests a link the model wrote, query string included. On main the same check runs in ordinary chats. If it also runs after a web page with a planted instruction was read, a page could leak data that way. I check this on main first; if it is real, it becomes a small PR, test first: no link check once a run has an Amanah finding.
5. **Unchanged:** I tell you at once if the weekly limit stops the agents or one waits on a permission prompt. Dependabot PRs stay out unless you ask.

**New steps that are yours** (from M, J and C; none blocks the merges):
- store listings and signing for the extension;
- the new `/sites/` nginx location on the server;
- a `runpod/…` price in `MIZAN_PRICE_OVERRIDES`, without which non-administrators cannot use the RunPod models.

**Verification:** for each PR, CI green on its head, `merged: true`, and main's CI green on the merge commit; each fix has a test that failed before it.

### Earlier status on 11 Dec, 14:05 UTC: the container restarted again; nothing was lost. Ship what is ready

**Context.** The container restarted at 13:58 UTC, and the session came back in plan mode. I checked everything read-only. Every builder and reviewer had finished and committed before the restart. No worktree has uncommitted work except the four that were never resumed (N, I, J, Q).

**Where each PR stands:**

| PR | Head | State |
|---|---|---|
| D personal agents (#80) | `898e4e5` | **CI all green, no review threads, mergeable.** Still a draft |
| B agentic UX | `6811735` | Review ALLOW (4 passes). `forge verify`: every suite passes; SUSPECT only for two renamed tests in `RunTimeline.spec.tsx`, which I mapped: both keep their case with stronger assertions. Not pushed |
| K share links | `fb48e9b` | ALLOW twice; the last fix commit needs a short look. It also changes the app-wide error envelope (a dict detail's own message is shown) |
| O Skill Recorder | `0a4984f` | ALLOW; the last fix commit needs a short look |
| F agents alone | `03cf5f2` | Fix commit for the queue fairness and leap-day findings landed; needs its re-review |
| E long tasks | `29624b2` | Fix commit for the four must-fix findings landed; needs its re-review |
| C first hour | `720601e` | Preferences leak fixed (plus two more leaks the builder found: another person's private agent, and the server's provider addresses). **Re-review still blocks on one finding:** a caller-chosen Qwen3 model name is priced as free, so the call skips every limit (live only with `QWEN3_ENABLED`) |
| L connectors | `0f9f4fb` | **Review: BLOCK.** Reading an OpenAPI document runs on the event loop, so any person could stall every chat. Two should-fix items: a deeply nested schema gives a 500, and the model can send its own value for the sealed key header |
| P phone and SMS | `4b5ea1f` | **Built** (9 commits: link a phone, send a text, inbound texts, a scripted call, Settings → Phone). Not reviewed yet |
| C2 pages for everyone | `872c93f` | Waits for C |
| N, I, J, Q, M, research | | Not resumed yet |

**Found along the way (not from these PRs):** a race in `ChatPage.tsx` on main. Opening a chat link from another page can leave the address at `/chat`; a reload then opens a new chat. It makes main's browser tests fail now and then.

**Steps on approval:**
1. **PR #80.** Mark it ready and turn on auto-merge (method `merge`). If branch protection blocks only for want of a review, merge pinned to `898e4e5`. Then confirm main's CI, move `refs/ship/main`, unsubscribe, and cancel the check-in.
2. **Start eight agents at once** (the largest model, resumed by id so they keep their context; if a resume fails after the restart, a new agent starts from the report and the worktree):
   - re-review of E (`29624b2`), above all that a document's text can never choose an action;
   - re-review of F (`03cf5f2`);
   - a short look at K (`fb48e9b`), including the error-envelope change;
   - a short look at O (`0a4984f`);
   - C's builder: price every Qwen3 call by the server's own model and stop any `<provider>/<local name>` from being free, test first. Also the cheap should-fix items: account deletion answers 503, not 500, when the store is down; the spending and sign-up settings passed through in the production compose file. Then a re-review of `720601e` and that commit;
   - L's builder: the three findings above, test first, then a re-review;
   - an independent review of P (money, outside text reaching actions, quiet hours, the auth token);
   - N's builder (computer use). I, J, Q, M and the two research agents follow as slots free.
3. **PR B, right after #80 merges.** Merge main in (it overlaps D in the chat files), renumber decisions, regenerate the API reference and the colour ratchet, rerun the targeted tests and `forge verify`, run the secret scan, push, open a draft PR, subscribe, mark ready when green, auto-merge.
4. **Then one PR at a time, in this order:** K, O, F, E, C (with the account screens merged in), C2, L, P, then N, I, J, Q, M. For each: its builder merges the new main and adds the hooks other PRs left for it; I run `forge verify` (PASS, or SUSPECT only for renames I have mapped) and the secret scan, then draft PR, ready when green, auto-merge. At most two verify runs at a time.
5. **Hooks the later PRs pick up:** share and "Save as skill" buttons in the chat; ConnectorMenu, ModelPicker and saved prompts in the composer; the phone approval preview and "Phone" in the settings menu; account deletion erasing share links, skill drafts, chat connectors and phone data; Fahm reading only the person's own words (E and P both need it).
6. **The `ChatPage` race:** its own small PR after B merges, test first.
7. **Unchanged:** I tell you at once if the weekly limit stops the agents or one waits on a permission prompt. Dependabot PRs #70–#79 stay out unless you ask.

**Verification:** for each PR, CI green on its head, `merged: true`, and main's CI green on the merge commit; each fix has a test that failed before it.

### Earlier status on 11 Dec, 10:40 UTC: the weekly usage limit stopped every agent; resume now

**What happened.** On 9 Dec at about 00:50 UTC every agent stopped at once: the account's weekly limit for the agents' model ran out. It reset today at 09:00 UTC. The container restarted too. Checked read-only: no work was lost, though much of it is still uncommitted in the worktrees. You then switched this session's model and said to continue.

**Where each piece stands:**

| Work | State |
|---|---|
| PR E long tasks | Built (`6d17a80`). `forge verify` PASS, secret scan 0. Its independent review was cut off |
| PR C2 pages for everyone | Built (`872c93f`). Waits for PR C |
| PR C account screens | Built (`e103d0a`) |
| PR C fixes | `386c3d3` plus 25 uncommitted files: the second commit with the re-review's findings, stopped at the commit gate |
| PR B agentic UX | `29cae5c` plus 38 uncommitted files |
| PR D personal agents | `060b962` plus 29 uncommitted files |
| PR F agents alone | No commit yet, 42 uncommitted files; its report is written, its last test runs were cut off |
| K share links | `82d92f4`, docs in progress |
| L connectors | `415ec59` (per-chat switches); the rest in progress |
| O Skill Recorder | `a8bc79f`, in progress |
| P phone | 2 commits (setup, link your number); sending texts in progress |
| N computer use | `c108eca` (server side); the desktop helper not built yet |
| I Wide Research, J files, Q own context | No commit yet; 13, 27 and 13 uncommitted files |
| M own browser | Not started: it spent its time waiting on tool permission prompts |
| Research | Manus 7 KB and Perplexity 14 KB written so far, both unfinished |

**Also new:** main moved to `6d09845` (Dependabot #69, merged 10 Dec). Ten Dependabot PRs are open (#70 to #79). They are not part of this plan unless you say so.

**Steps on approval:**
1. **Resume the saved agents** with a message each: the container restarted, keep the uncommitted work, check `node_modules`, use the same locks and ports. Resumed agents keep their context and the model they started on (the largest model, your instruction of 8 Dec).
2. **At most 8 agents at a time**, the nearest to shipping first; the next starts as one finishes.
   - **Order:** C fixes, B, D, F, E's review, K, L, O; then P, N, I, J, Q, M; then the two research agents.
   - **Why not all 16 at once:** the total work is the same, but if the limit cuts in again, the PRs nearest to shipping are already merged instead of 16 left half-done. I cannot see how much of the weekly allowance is left, so I cannot promise it will last.
3. **Ship PR E first.** Finish its review and fix what it confirms, test-first. Merge the new main in, rerun the checks and `forge verify`, then push, open a draft PR and subscribe. Mark it ready when CI is green, with auto-merge.
4. **PR C next.** Its second commit lands and gets a short re-review of that commit. Then the account screens merge in, with decisions renumbered, and it ships the same way. PR C2 follows on top of it.
5. **Every other PR** takes the same path as its builder finishes: its report, the checks, `forge verify` PASS, the secret scan, an independent review, a draft PR, then auto-merge. Whichever merges second takes main in and gets the hooks other PRs left for it.
6. **If the limit is hit again:** I tell you at once. With your approval of this plan, I then restart the stopped builders as new agents on this session's model, from their reports and worktrees, rather than wait a week. Say so if you would rather wait.
7. **Permission prompts.** The research agents and PR M's builder stop whenever a tool asks for your permission, and wait until you answer. I tell you each time one is waiting.

**If you want the agents on this session's model from the start** (not the largest model), say so when you answer: I then start them fresh from their reports, which costs each one its saved context.

### Earlier status (9 Dec, 00:10 UTC), carried out since: the session's worker restarted mid-step
You approved R22. This is what I had done (checked read-only after the restart):

**Done:**
- 27 finished worktrees removed. All were clean and fully merged, so disk free went from 29 GB to 38 GB.
- The seven stopped agents resumed: B, D, C2, E, F, the C-fix builder and the C re-reviewer. Their files kept changing until 00:10.
- The two research agents, Manus and Perplexity, started. `scratchpad/research-manus.md` was begun.
- The nine new worktrees for PRs I to Q were created from `origin/main` `cc0f68b`. All are clean.

**Not done yet:**
- The nine briefs for PRs I to Q.
- Starting their builders.

**Lost in the restart, probably:** the background agents themselves. No test or build process is left running.

**Next, on approval, in one go:**
1. Resume the seven agents again. Each gets the same resume message: keep the uncommitted work, reinstall `node_modules` under `npm.lock`, take the shared locks, keep its ports.
2. Resume the two research agents. If they cannot be resumed, start them again; they write their findings to their files as they go.
3. Write one shared rules file, `scratchpad/r22-common.md`. It holds:
   - the rules that are not negotiable, from `r21-prc-brief.md`;
   - the locks, and the ports from 8777/4187 upward;
   - the trailers, the checks, and the report format.
4. Write nine short briefs, `scratchpad/r22-pr{i..q}-brief.md`, one per PR below, each with its file ownership.
5. Start the nine builders on the largest model, in parallel.
6. Write progress into the briefs and reports as work goes on, so a later restart loses little.

**Context.** The container restarted at about 00:00 UTC and stopped seven agents mid-work. Nothing committed was lost (checked read-only).

| Work | State after the restart |
|---|---|
| PR C backend fixes (`mizan-firsthour`) | Committed at `386c3d3`, clean. The second fix (Qwen3 money, a forgeable client address, the username in the audit log) had not started editing |
| PR C account screens (`mizan-firsthour-ui`) | Committed at `e103d0a`, clean, finished |
| PR C re-review | Stopped before writing its report |
| PR B (`mizan-agentux`) | Uncommitted work in 14 files |
| PR D (`mizan-myagents`) | Uncommitted work in 3 files |
| PR C2 (`mizan-firsthour-c2`) | Uncommitted work in 5 files |
| PR E (`mizan-longtasks`) | Uncommitted work in 5 files |
| PR F (`mizan-alone`) | Uncommitted work in 4 files |

You then asked for two things:
1. Research Manus (the full agent: "spawn agents", the connectors in your screenshots) and Perplexity. You said these are only examples of the bar, and that the result must be production-ready.
2. "All in parallel".

The three research reports were lost in the restart, so I am running them again, read-only (Manus, Perplexity, and MIZAN's capabilities on main). Their findings and the releases built from them go below.

### Step 1: resume all seven stopped agents at once (on approval)
- **Builders and reviewer.** Each resumes from its saved transcript with one message: B, D, C2, E, F, the C-fix builder and the C re-reviewer.
- **What each resume message says:**
  - the container restarted, so background processes (npm ci, servers, Playwright) are gone;
  - check `git status`, and keep the uncommitted work;
  - run `npm ci` again if `node_modules` is incomplete;
  - use your own ports and the shared `e2e.lock` as before.
- **The C-fix builder** goes on with its second commit.
- **The re-reviewer** reviews `386c3d3`, then the second commit.
- **The two e2e timing failures** found by the account-screens builder are fixed in PR C before it ships:
  - `automation.spec.ts:21`: wait for the dialog button's opacity;
  - `calendar.spec.ts:72`: wait for the server's answer.
  The C-fix builder does this in its second commit.
- **Order of merging (unchanged).** PR C merges `firsthour-ui` into `firsthour` once the re-review allows. Then the gates, `forge verify`, push, a draft PR and auto-merge. Each other PR follows the same path as its builder finishes.

### What the MIZAN survey found (two read-only surveys of main `cc0f68b`, 9 Dec)
**Already usable by anyone:**
- the connectors page: catalogue of 12 presets, MCP Registry search, add, on/off, a custom MCP connector;
- email: MIZAN's mailbox you forward to, your Inbox with triage, drafts, and send on your click;
- Writing documents, charts in the sandbox, replay of your own runs, the installable app, voice in, push.

The gaps, ranked by what an ordinary person would notice:
1. **Finished files.** No slides, no xlsx, no docx/pdf, no image generation. A website exists only while its project's sandbox runs, and has no lasting link.
2. **No public share link** for a chat, a result or a file.
3. **Long tasks and schedules are not really for ordinary users, and nothing says when a task is done.** PR C2 and PR F cover this.
4. **Your own context.**
   - Knowledge upload is admin-only and not per agent or project.
   - There are no account-wide custom instructions and no saved prompts.
   - The composer has no per-chat connector switches, and the model is a text box.
5. **Nothing acts where you are logged in.** There is no browser extension and no computer use on your own machine.
6. **Next:**
   - Wide Research at scale: today at most 5 angles, 3 at once, a $0.50 cap, and no list-to-table.
   - A Skill Recorder.
   - Phone and SMS.

Your answers: "All" (resume, research and plan, all in parallel) and "All browsers" (the extension works in every browser that can run one).

### Step 2: research and the new releases, started together with Step 1
**Research.** Two agents rerun the Manus and Perplexity inventories. Each claim carries a source and its date, written to `scratchpad/research-manus.md` and `research-perplexity.md`. Each builder below reads them before building its part, and the parity table goes into the final report to you.

Each release is one PR. Each builder verifies its libraries live (two alternatives named, repo health, licence) before adding one, as the repo's rules require. The libraries named below are candidates, not decisions.

**PR I: Wide Research (spawned agents at scale).**
- **How it starts.** "Do this for each of these items" (a list, a pasted table, a CSV, or items found first) becomes one worker sub-agent per item.
- **How many at once.** A new `MIZAN_WIDE_PARALLEL`, up to 8 at once and up to 100 items. It runs on the task queue, so it continues after the app closes.
- **The table.** Each worker returns one row against a shared schema the lead proposes and the person can edit before the run. The rows merge into a table, shown in the chat and saved as a spreadsheet (PR J).
- **Cost.** The cost is estimated and shown before it starts, with a per-run cap. Per-item progress shows in the timeline, failed items can be retried, and each cell cites its source.
- **Builds on:**
  - `research.gather`: brief, check, Amanah fence;
  - the sub-agent pool in `agents/subagents.py`;
  - the task queue.

**PR J: Finished files (was PR E run 2).**
- **Slides.** A deck from an outline: pptx, plus an HTML deck for the share link.
- **Spreadsheets.** xlsx with formulas and charts. pandas and openpyxl are added to the sandbox image for analysis.
- **Documents.** Writing exports docx and pdf.
- **Images.** Image generation through a provider charged by Iqtisad. Quran and hadith text is never put into an image.
- **Websites.** Hosting with a lasting link: a project's built `dist/` is served from a separate origin path under a strict CSP. It is published by the person, is revocable, and is never a live sandbox.
- **Candidates:** python-pptx, openpyxl, python-docx, a PDF renderer, and the image model.

**PR K: Share links.**
- **What can be shared.** A chat, one answer, a file, a deck or a site, each by a public read-only link.
- **What the link holds.** Satr-covered, with no hidden tool parameters. Sources and Isnad grades stay visible. Quran and hadith text stays verbatim from the source.
- **Control.** Revocable, with an optional expiry. Mahw erases a chat's share links with it, and every share and revoke is a Sakk receipt.
- **Builds on:** the public prefix and the invite-link pattern (`/api/public/panel/{code}`).

**PR L: Connectors like Manus.**
- **The composer's "+".** Per-chat connector switches, with "Add connectors" and "Manage connectors" shortcuts.
- **The connectors page.** Search over your own connectors and the catalogue.
- **More connectors.** A larger catalogue of official remote MCP servers (Gmail, Google Calendar, Outlook, Notion, Slack, Instagram where official, and others; each URL verified).
- **REST connectors.** A "Create → API (OpenAPI)" connector through `net_guard`, its actions asking first.
- **Model picker.** A real model picker replaces the composer's text box.
- **Timing.** Its composer part goes in after PR B merges, because PR B owns `Composer.tsx`. Its backend and components start now.

**PR M: MIZAN in your own browser, all browsers.**
- **The extension.** One WebExtension built for Chrome, Edge, Brave, Opera, Firefox (desktop and Android) and Safari (macOS and iOS through Apple's converter). The candidate framework is WXT, checked live.
- **Pairing.** It pairs with your account by a one-time code (Bab's link-code pattern) and keeps a revocable device token.
- **How it acts.** It acts only in tabs and sites you allow: optional host permissions, asked per site. It works from Shahid's typed steps (goto, click, fill, press, read, screenshot), and MIZAN checks every step.
- **Always asked first:** a form submit, a payment, sending, or deleting.
- **While it works.** A visible "MIZAN is working" bar with Stop, and a take-over by simply using the tab.
- **Safety.** Page text is fenced by Amanah, against prompt injection, the known Comet weakness. Cookies and passwords never leave the browser. Every step is a Sakk receipt.
- **Unattended.** A watcher may use it only for reading.
- **Store listings are your step:** Chrome Web Store, Firefox Add-ons, Edge Add-ons, and Apple's App Store for Safari. CI builds the packages for every browser.

**PR N: Computer use on your own computer.**
- **The helper.** A small desktop helper for Windows, macOS and Linux (candidate Tauri 2, checked live). It pairs like the extension.
- **What it does.** Gives screenshots, click, type, keys and scroll to the model's computer-use tool (its current API version checked in the Claude docs).
- **Control.**
  - An overlay shows each action, with Stop and a hot key.
  - The first action in each app is asked.
  - It never reads password fields.
  - Each action is a receipt.
- **Signing and notarisation are your step:** an Apple developer account, and Windows code signing.

**PR O: Skill Recorder.**
- **Two ways to make a skill:**
  - "Save this run as a skill", from a finished run's Katib record;
  - "Record" in the extension, which captures your clicks and typing on allowed sites.
- **Both** become a SKILL.md draft with its inputs as parameters. You review it before saving, and it is held until trusted (Itqan's rule). It is replayed through Athar, with changes asked first.

**PR P: Phone and SMS.**
- **How it works.** Through Twilio with your account (its API checked live).
- **Asked first.** Each call or text is shown before it goes out: number, script, cost.
- **Honesty.** The voice says at the start that it is an AI assistant calling for you.
- **Records.** Consent to recording follows the callee's jurisdiction, and transcripts are kept per person (Mahw erases them).
- **Cost.** Charged through Iqtisad's `charge_fee`.
- **Inbound SMS** to your number becomes a Bab channel.
- **Your step:** a Twilio key, which you save in the environment's secure form when it is needed.

**PR Q: Your own context (absorbs PR D2).**
- knowledge files per person, agent and project: knowledge ingest opened to owners, scoped and erasable;
- account-wide custom instructions in Settings;
- saved prompts (shortcuts), shown under "/";
- for an agent: a try-before-saving chat and edit history with undo.

**Not in this round: paid plans.** Billing is your business step. Until you choose otherwise, each person sees their credits and limits clearly (PR C/C2).

### How everything runs at once on this machine
The machine has 4 CPUs and 15 GB RAM, with 29 GB of disk free. That is 7 resumed agents, 9 new builders and 2 research agents.
- **Shared locks.** Every heavy command takes a shared lock in the scratchpad, so they queue instead of exhausting memory, which may be what restarted the container:
  - `npm.lock` for `npm ci`;
  - `build.lock` for vite builds;
  - `e2e.lock` for Playwright;
  - `pytest.lock` for full-suite runs.
- **Ports.** Each builder has its own Playwright ports (8776/4186 upward).
- **Disk.** Before starting, remove about 15 finished worktrees whose branches are merged and clean (calendar, inbox, writing, jobgaps, leftovers, nostop, deps, and the older ones), with `git worktree remove`, never `rm -rf`. That frees about 8 GB.
- **Worktrees.** New builders get worktrees from `origin/main`, named `mizan-wide`, `-files`, `-share`, `-connect`, `-browser`, `-computer`, `-recorder`, `-phone` and `-context`.
- **Who owns which files.** Ownership is written in each brief:
  - `Composer.tsx` stays with PR B;
  - the chat header with PR D;
  - the account screens with PR C;
  - `api/main.py` route additions are allowed to all, and the second merger regenerates the API reference.
- **Model.** Every agent runs on the largest model.

### Shipping (each PR, as before)
1. The builder's report is read.
2. The gates and `forge verify --base origin/main` run again (PASS), with the secret scan at 0.
3. An independent review for anything touching money, accounts, ownership, devices or outside text. That means every one of I–P.
4. A draft PR from the template, subscribed.
5. Marked ready when green, then auto-merge with method `merge`, pinned to the head SHA.
6. The second merger takes main in, renumbers decisions, and regenerates the API reference and the colour ratchet.

If the same check fails twice for the same reason, I stop and report.

### Verification
- **Each PR:**
  - ruff, the format check, mypy as CI runs it;
  - targeted pytest in both data-dir modes;
  - the frontend typecheck, lint, Vitest, build and size;
  - Playwright on desktop and phone with axe;
  - `forge precommit` and `verify`.
- **PR M:**
  - the extension's own unit tests;
  - a Playwright run that loads the unpacked extension in Chromium against the mock server: pair, allow one site, fill a form, and confirm the submit is asked;
  - Firefox through `web-ext lint`.
- **PR N:** run headless where possible. Real-desktop checks are listed for you to run on your machine.
- **PR P:** Twilio's test credentials and mocked webhooks. No real call without your key.
- **After each merge:** main's CI green on the merge commit.

**Still yours:**
- the store listings and signing accounts (PR M, PR N);
- a Twilio key (PR P);
- approve Deploy Production;
- the cloud environment's `FORGE_LLM=1`, `FORGE_JEV_MEMORY=all` and setup script;
- the runner upgrade.

## R21 (8 Dec, evening): from developer-ready to a product anyone can use

**Context.** You said MIZAN "is still purely dev ready" and asked for advanced agents, the harness and personal agents with production-ready UX. Your answers:
- **Who:** anyone who signs up.
- **Agent work:** all four kinds: long tasks with a result, coding on a project, agents you build yourself, agents that work alone.
- **The bar:** Muse, Dot, Duet, Grok Bot, OpenClaw, Hermes, Pi, Claude Code, ChatGPT and Kimi, "all features plus own flavour, best harness".
- **How:** parallel agents.
- **Money:** a new person may spend $1 a day from your key.
- **Recovery:** both: recovery codes for everyone, plus an optional email for a reset link.

**Where things stand.**
- **R19 is done.** PR #66 merged as `61873f6`; main's CI is green on it (lint, typecheck, tests, frontend, images). I unsubscribed and deleted its check-in.
- **R20 PR A (answers never stop), item 1 of 5** is committed locally as `3c02c01` on `ccr-7b6d230e-z77qst-nostop`, not pushed: thinking counts as a sign of life, and progress notes show in the run timeline. Its 19 backend tests and 3 new frontend tests pass. Items 2 to 5 remain, as R20 describes them.
- **R20 PR B (agentic run UX)** is approved and not started.

### What four read-only investigations found today

Two agents read the code; two researched the named products on the web. I checked the main code claims myself.

**1. A new person's first hour is a developer's** (`frontend/src`, `backend/api/main.py`):
- **Setup wizard for everyone.** Every new browser is sent to a wizard asking for provider API keys (`app/AppShell.tsx:28`, `pages/WelcomePage.tsx`). A non-admin cannot complete it.
- **About seven pages fail for non-admins**, because their routes are admin-only (`main.py:675-707`): Schedules, Queue, Knowledge, part of Memory, Notebooks, Majlis, Channels. The errors blame the connection or the server.
- **Settings → Account is a security console** (`pages/SecurityPage.tsx`): tokens and an audit log. There is no password change, no reset and no account deletion, in the app or the backend.
- **Open sign-up is unsafe today:**
  - a one-character password is accepted (`main.py:1138`);
  - sign-up has no rate limit;
  - no spending limit applies unless an administrator sets one (`runtime_settings.py:302`), so every new account could spend from your model key without limit.
- **No help anywhere**, and the chat's four suggestions show none of: reminders, research, files, connectors.
- **Developer concepts on ordinary screens:** a hand-typed model id, raw cron, a fake terminal, Arabic names with no plain word beside them.

**2. Personal agents need inside knowledge** (`pages/AgentsPage.tsx`, `components/AgentModal.tsx`):
- The starter list cannot be scrolled on a phone (`ui/dialog.tsx:56`).
- "Create agent" fails until a raw model id is picked (`utils/agentSettings.ts:293`).
- The agent that answers is one browser-wide setting, not kept per chat (`agents/agents.ts:9-30`).
- Answers never show the agent's avatar, and the new-chat screen ignores the chosen agent.
- Missing next to a custom GPT or Claude Project: knowledge files per agent, a try-before-saving chat, edit history, an agent picker for watchers and channels.

**3. Abilities exist that people cannot reach:**
- A run keeps going after the tab closes, but nothing tells the person it finished. The one push link that exists opens the wrong chat (`main.py:6038` → `router.tsx:122`).
- Files a run made show only inside their chat. There is no "what my agents made" page.
- Schedules are admin-only, though each job already has an owner.

**4. What the named products have in common** (web research, 8 Dec, sources in the reports). Reported, not verified by me: "Dot" most likely means OpenAI's dots and "Duet" Anthropic's Claude Duet, both always-on personal agents from autumn 2026.

| Expected in December 2026 | MIZAN today |
|---|---|
| Works after the app is closed, and tells you | Runs continue; no notice |
| Approval before sensitive actions, with rules | Built; the card and the mode are unclear (R20 PR B) |
| Schedules with a history of runs | Watchers for everyone; schedules admin-only |
| Memory you can see, correct, delete | Built (Daftar); named in Arabic only |
| Live activity view, and a way to step in | Built (timeline, Standup); folded away |
| Files, slides, sites, reports you can edit | Documents, projects, artifacts; no slides or office files, no share link |
| Reachable from messaging apps | Telegram, Slack, WhatsApp, email built; setup is admin-only |
| Connector catalogue with per-app access | Built; described as "MCP" |
| Reusable skills, shared agents | Built; sharing admin-only |
| Agent payments | Not built, and not planned here |

So most of the engine exists. What is missing is the product around it, plus a few real features.

### The releases

Each is one PR: tests first, an independent review where it touches accounts, money or ownership, then merged when CI is green and Codex is clean (your standing instruction). Two lanes run in parallel, each in its own worktree; the repo's own rule caps parallel agents at two.

| | Lane 1: runs and results | Lane 2: the product around them |
|---|---|---|
| Wave 1 | **PR A** answers never stop (I finish it) | **PR C** the first hour, safe for open sign-up |
| Wave 2 | **PR B** agentic run UX (approved) | **PR D** personal agents anyone can build |
| Wave 3 | **PR E** long tasks with a result | **PR F** agents that work alone |
| Wave 4 | **PR G** coding and harness parity | **PR H** what the parity list still lacks |

**PR C: the first hour, safe for open sign-up** (branch `ccr-7b6d230e-z77qst-firsthour`).
- **Accounts** (`backend/security/auth.py`, the `/api/auth/*` routes):
  - passwords of at least 10 characters, refused when on a bundled common-password list;
  - sign-up limited per address, reusing `RateLimiter` as `_login_failures` does;
  - `POST /api/auth/password` (current and new password; other sessions end);
  - **recovery codes:** eight one-time codes shown once at sign-up, kept only as hashes, and replaceable from the Account page;
  - **optional email:** kept sealed with the connectors key (`connectors/secrets.py`), confirmed by a link before it counts, and used only for a reset link. The link is a one-time 128-bit code kept as SHA-256 for 30 minutes, as Bab's link codes are (`gateway/store.py`). Mail goes out through the sender Bab already has (`gateway/mail.py`, standard-library `smtplib`); with no mail settings, the email option is not shown;
  - a reset answer never says whether the name or address exists, and resets are rate-limited as logins are;
  - `DELETE /api/auth/account`: erases every chat through Mahw, the person's private stores, agents, connectors, links and devices, then the account.
- **Sign-up mode and money.** A new admin setting `MIZAN_SIGNUP` (open, invite, closed). The daily limit for a non-admin becomes $1 when none is set (today: none, `iqtisad._money`). An administrator can still raise it, per person or for everyone, or remove it on purpose.
- **No wizard for non-admins.** The wizard stays for the administrator's first run. Everyone else lands in the chat.
- **Pages that work or are not shown:**
  - Schedules open to their owner (jobs already carry `owner_id`; each route checks it);
  - Queue, Notebooks, Majlis, the terminal and the channel bot cards become admin-only in the router, with the guard the Developer pages use;
  - a 403 reads "Only an administrator can open this".
- **Account page** in place of the security console (which moves under Developer): name, password, sign out everywhere, recovery, delete my account.
- **Help.** A "What MIZAN can do" page with examples of all four kinds of work, linked from the sidebar.
- **Plain words.** Page headings say what the page does; the Arabic name sits beside it. A model picker lists the configured models by name. Schedules are written "every day at 09:00", not cron.
- **Told when it is done.** A push when a run finishes with no one watching (`api/chat_stream.py:337`), the link fixed to `/chat/<id>`, and the push switch offered in the chat after a long run.
- **Friendly failure.** The error boundary offers Reload; an offline banner; the spending-limit message links to Spending.

**PR D: personal agents anyone can build** (branch `ccr-7b6d230e-z77qst-myagents`).
- **Fix the three blockers:** dialogs scroll on a phone; Majlis hidden from non-admins; the default model pre-selected.
- **A builder in plain words:** name, what it should do, picture, starter prompts. Everything else sits under Advanced. Tools are groups you switch on or off, not raw names.
- **The agent belongs to the chat:** a new `chat_sessions.agent_id`, added as `workspace_id` was (`memory/dhikr.py:1241`), set by `PATCH /api/chat/{id}` and restored when the chat opens. The browser pattern is `utils/chatWorkspaces.ts`.
- **You can see who answers:** the agent's picture and name on its answers; its starters on the new-chat screen; "Chat with this agent" on its card; "A deleted agent" for old answers.
- **One clear control** for "use in this chat" and "my default", with a way back to MIZAN's own agent.
- **Honest messages:** why an import was refused; that a copy of a shared agent has no instructions.
- **Then, as PR D2:** knowledge files per agent, a try-before-saving chat, and edit history with undo.

**PR E: long tasks with a result.**
- A **Tasks** home: give a task and leave. One list of all your runs: needs you, working, done. It reuses Standup and the sessions list, as `/code` does.
- A **Files** page: everything your agents made (`api/artifacts.py:431`), with preview, download and the chat it came from.
- Attach PDFs and documents in the chat.
- Results beyond text: a report as a Writing document, a site with a share link, slides and spreadsheets. The libraries are checked live before any is chosen.

**PR F: agents that work alone.**
- Ask in the chat ("every morning, send me…") and see the schedule made, with its run history.
- Choose which agent a watcher, a schedule or a channel uses.
- Linking Telegram, WhatsApp or Slack from an ordinary Settings page.
- A morning brief built from Muraqabah's digest.

**PR G: coding and harness parity.** The harness research (Claude Code 2.1.340, OpenClaw 2026.11.12, Hermes 1.0.0, Pi 1.8.0; reported, not verified by me) names ten expected features. MIZAN already has eight: compaction, memory files, skills, MCP, sub-agents, hooks and plugins, permission modes with a sandbox, and channels. PR G adds what is missing or hidden:
- **Work until it is true.** A goal with a check (tests pass, a file exists), kept going within the run's step and money caps. It reuses PreCompletion and `workspace_verify`.
- **Go back and branch.** Edit an earlier message and continue from there, with the project rewound to that turn's checkpoint.
- **Runs survive a restart.** An interrupted run offers to continue, and an unattended one continues from its record, with finished calls answered from the record (`siyaq.recorded`) and never repeated.
- **Sub-agents you can watch** in the chat, each with its own short timeline.
- **A menu of commands and skills** in plain words when you type "/", and usage broken down by skill, sub-agent and connector.
- **"Ask before important changes"** as a fourth mode beside the existing ones. The default stays Full auto unless you say otherwise.

**PR H: the always-on agent.** What dots, Duet, Muse and Grok Bot have that the earlier releases do not cover:
- name your assistant on first run, and pick a starter;
- start a run when something happens: an email arrives, a page changes, a webhook fires;
- watch the agent's browser as it works (Shahid's screenshots, live in the timeline);
- speak and listen in one conversation. Quran text is still never read aloud by a synthetic voice;
- share an agent with one person by link;
- bring your memory from another assistant into Daftar;
- install as an app, with an offline page.

PR G and PR H are lists, not designs yet. When wave 3 merges, I bring each one back to you as a short plan before building it.

**Left out on purpose:** agent payments and wallets, and native phone apps (the installable web app covers phones).

### How the work runs
- **Wave 1 starts now.** I finish PR A myself: merge main in, then items 2 to 5, the gates, the review and the PR. A builder agent builds PR C in its own worktree `/home/user/wt/mizan-firsthour` (its own `npm ci`), from a written brief with the findings above and file pointers, tests first.
- **Each later wave** starts when its lane's PR merges. In wave 2, PR D owns `ChatHeader.tsx` and `EmptyState.tsx`, so PR B leaves those two files alone.
- **Every builder** follows ForgeKit's loop (substrate, decide, precommit, verify PASS, docs sync, handoff) and writes a report. I read the diff, run the gates again, and start the independent review.
- **Whichever PR merges second** merges main in, keeps both sides, and regenerates the API reference and the colour ratchet.
- If the same check fails twice for the same reason, I stop and report.

**MIZAN's own flavour stays in front:** answers checked against sources, Quran and hadith only from the source, signed receipts, true forget, and notices held during salah. These get plain names on screen ("Checked", "Sources", "Receipts") with the Arabic name beside them.

### Verification (every PR)
- Backend: ruff, mypy as CI runs it, pytest on the touched suites in both data-dir modes.
- Frontend: typecheck, lint, Vitest, build, size, and Playwright on desktop and phone with axe, against the mock server.
- `forge precommit`, `forge verify --base origin/main` PASS, the secret scan at 0.
- PR C adds an independent review of sign-up, password change, recovery, account deletion and schedule ownership.
- After each merge: main's CI green on the merge commit.

**Still yours:** approve Deploy Production (nothing above reaches people until then); the cloud environment's `FORGE_LLM=1`, `FORGE_JEV_MEMORY=all` and setup script; the runner upgrade.

## R20 (8 Dec): answers that stop midway, and an agentic UX that is clear

**R19 status.** PR #66 is open as a draft (head `32ad496`), and I'm subscribed.
- **Independent review:** ALLOW. Its two should-fix items are fixed test-first in `32ad496`:
  - a claim is freed even when it ends outside the context it began in;
  - a debug comparison in a held project now waits, and counts itself in while it runs.
- **Checks:** `forge verify --base origin/main` says PASS (the full pytest suite and both frontend suites), and the secret scan finds 0.
- **Next, as R19 already says:** when CI is green, mark it ready, then merge pinned to the head SHA once Codex is clean. R20 starts from main after that merge.

**Your report.** "Response beech me ruk jaata", many times. All four symptoms happen: text stops with no message, text disappears, it keeps spinning, an error shows. They happen everywhere: the web app on a phone and on a computer, the Code page, Telegram.

**What I found.** Two investigations, plus my own read of the code on `21a05cc` and the Claude API docs. Ranked by how many of your symptoms each one explains.

1. **A long silent think is cut off as a timeout.** This explains all four symptoms, everywhere, because the web chat, the Code page and Telegram share one agent loop.
   - The model thinks by default, and `thinking.display` defaults to `"omitted"`. In that mode a thinking block streams no text. The API docs say this "looks like a long pause".
   - The watchdog ends a call after 60 s without a text, tool-argument or thinking delta (`agents/provider_limits.py:41-42`, `agents/base.py:2951-2967`).
   - The SDK drops SSE pings (`anthropic/_streaming.py:93`), so nothing else counts as a sign of life.
   - So a think longer than 60 s, at the start or between tool calls, ends the call with `provider_timeout` (`api/main.py:2600`).
   - The PreCompletion check turn raises effort (`base.py:2508`), which makes a long think likelier just as the answer is almost done.
2. **When a draft is held, all the visible text is withdrawn.** This explains "text disappears".
   - The loop withdraws only its last draft: a capability nudge, or the final answer held for PreCompletion (`base.py:2489`, `:2509`).
   - But `_execute` sends the whole run's text to be removed (`full_response`, `base.py:5112-5117`), so narration from earlier steps vanishes too.
   - If the checklist turn then times out (cause 1), the reply is empty, followed by an error.
3. **An overload in the middle of a stream fails the run.** This explains "text stops, an error shows".
   - The SDK raises a mid-stream `error` event (for example `overloaded_error`) with the stream's status, 200 (`_streaming.py:98-110`).
   - So `provider_retry_delay` never retries it (`providers.py:2169-2171`).
   - The client treats `agent_failed` and `provider_unavailable` as final (`frontend/src/utils/chatRecovery.ts:89-98`).
4. **A cut-off answer is continued without its tools.**
   - `request_tools = []` on a continuation or wrap-up (`base.py:2075`).
   - Under preserved thinking, removing a tool is a `tool_set_changed` break (API docs).
   - The provider then resends without thinking (`providers.py:635-638`): one extra request, with the reasoning lost.
5. **The phone stops watching a run it lost.** This explains "keeps spinning" and "stops" on the phone.
   - The frontend has no `visibilitychange`, `online` or `pageshow` handler.
   - A phone that locks or switches apps mid-stream loses the stream.
   - The run goes on and saves on the server, but the reply looks stopped until a reload.

**The UX audit** (`/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/ux-audit/report.md`, desktop and phone, with screenshots):
- The work is folded away while it happens (B1).
- Every ending reads "✓ Worked" (B2).
- Full auto is the hidden default (M1), and approving a plan quietly raises autonomy (M8).
- Waiting for approval looks the same as being busy (M2), and the approval card is incomplete (M3).
- Raw tool names and Arabic terms appear on the main path (M4, M5).
- A project is created silently (M6), and runs off screen are invisible (M7).
- Minor items: contrast, tap targets, text under 12 px, and an unlabelled Stop button.

### PR A: answers never stop silently (branch `ccr-7b6d230e-z77qst-nostop`, from main after R19 merges)

Tests first, each failing on main. I build it myself.

1. **Thinking that shows it is alive** (`providers.py`, `agents/base.py`, `agents/events.py`).
   - **The request.** Claude requests send `thinking: {type: "adaptive", display: …}`, fixed per model so the cache and preserved thinking stay valid:
     - `"updates"` (beta `thinking-display-updates-2026-08-18`) on the models the docs say write notes between tool calls: the largest model, another model, another model and another model;
     - `"summarized"` on the other adaptive models, used only as a sign of life.
   - **Progress notes.** Each non-empty note becomes a plain-text status line in the run timeline (a `note` event). It is scrubbed by Amanah like an answer (`amanah.scrub`). It is never answer text and never kept as the answer.
     - Reasoning summaries are never shown or kept.
     - The interrupted-work sentinel is not shown. The turn continues, as it does after a `max_tokens` cut.
   - **Silence while thinking.** While a thinking block is open (from `content_block_start` to `content_block_stop`), silence may last up to `MIZAN_LLM_THINKING_SECONDS`.
     - This is a new runtime setting: default 300, at most the 600 s per-call cap.
     - Outside a thinking block, the 60 s rule stays.
   - **Tests:**
     - the request carries the display mode and the beta for those models, and nothing for other providers;
     - a scripted stream (fake clock) with a thinking block open for 90 s is not cut, while 90 s of silence outside thinking still is;
     - a note reaches the timeline and not the answer;
     - the sentinel is hidden and the turn continued.
2. **Withdraw only the draft.**
   - `_execute` records where the withdrawn turn's text began and retracts only that part.
   - The frontend's retract drops only that text.
   - **Tests** (pytest and Vitest): earlier steps' narration stays after a PreCompletion or nudge retract.
3. **A mid-stream overload.**
   - An `APIStatusError` whose body type is `overloaded_error` or `api_error` is classed as `provider_unavailable`.
   - **What happens next:**
     - Before any text or tool call: retried as a 529 is (full jitter, same attempt cap).
     - After text: the text is kept as history and the answer continued once, by the `max_tokens` path (`base.py:2133`).
     - After a tool call has started: never retried.
   - **The client.** `provider_unavailable` becomes recoverable (the run-state check decides), and the message says plainly what happened.
   - **Tests:** a scripted provider raises a status-200 overload before text and after text.
4. **Continuations keep their tools.**
   - Anthropic requests send the same tools with `tool_choice: {"type": "none"}` (accepted on the largest model, per the docs) instead of `tools=[]`. Other providers are unchanged.
   - **Test:** the continuation request carries the same tools with `none`, and a tool call in a continuation is still never run.
5. **The client keeps watching** (`ChatProvider.tsx`, `chatRecovery.ts`).
   - On `visibilitychange` (to visible), `online` and `pageshow`, a chat whose run was streaming re-checks `run-state` and the history, then shows the saved answer.
   - An `unknown` state is polled with backoff (2, 4, 8 … 30 s, up to the run cap) instead of giving up.
   - A lost connection reads: "Connection lost. MIZAN is still working; the answer appears here when it is saved."
   - **Tests:**
     - Vitest for the recovery states;
     - Playwright on the mock server, desktop and phone: the stream drops mid-answer, `visibilitychange` fires, and the saved answer appears.

Telegram and the other channels get items 1 to 4 through the same loop.

### PR B: the agentic UX (branch `ccr-7b6d230e-z77qst-agentux`, after PR A)

- **B1 Live progress.**
  - The timeline is open while the run is live, and folds when it ends.
  - The to-do list sits outside the fold.
  - It shows the last 5 steps, with "Show all", plus PR A's progress notes.
- **M2 Waiting for you.** A static icon and "Waiting for your approval" (aria-live), not the busy spinner.
- **B2 Honest endings.**
  - The end label comes from `completion_status`: Done, Stopped by you, Interrupted, Failed, Needs your review, Incomplete. The ✓ appears only for Done.
  - Stop lists the changes already made, with Rewind.
  - There is no "No active run was found" box after a confirmed Stop.
- **M1 and M8: autonomy shown.**
  - The mode chip is always visible, including Full auto.
  - Approving a plan offers three choices: approve and auto-accept edits, approve each change, keep planning. Each says which mode it sets, and they appear for any Plan answer.
  - The default mode stays Full auto, your decision of 28 Nov.
- **M3 Approval card.**
  - A headline in words: what, and where (project, file or host).
  - Whether the change can be undone.
  - Allow and Deny one click each, plus Stop the run.
  - An "Exact parameters" fold.
  - Contrast fixed on the New file badge and Deny.
- **M4 and M5: plain words.**
  - Plain verbs for every built-in tool ("Searching the Quran for 'sabr'"), and humanised MCP names.
  - Ordinary screens use plain words, with the Arabic term as a tooltip: ChatHeader, EmptyState, SourcesAndChecks, RunTimeline, StatusBar.
  - Names in the code and docs are unchanged.
- **M6.** A "Created project X · Open" line in the chat, and a suffix on a duplicate name.
- **M7.**
  - The sidebar marks "working" and "needs you" for every chat with a live run.
  - On a phone, a project opens on its Chat tab while a run is active.
- **Minor:**
  - the Stop button gets a label, and Esc stops the run;
  - the steering hint shows on phones, and queued messages are listed and removable;
  - no text under 12 px;
  - contrast fixes, with axe's colour-contrast rule turned back on in the smoke, coding and Code-home specs;
  - tap targets of at least 24 px;
  - no shimmer and no uppercase labels (DESIGN.md).
- **Tests:**
  - Vitest for the end-state mapping, the tool verbs and the approval headline;
  - Playwright, desktop and phone, with axe (contrast on), for a live run, an approval, a stop and a failed run.

### Gates, then ship (each PR, as in R19)
1. **Backend:**
   - ruff, and the format check;
   - `PYTHONPATH=backend:. mypy backend/`;
   - pytest on the touched suites (`test_chat_sse`, `test_chat_reliability`, `test_reasoning_budget`, provider tests, Bab, `test_dynamic_tool_catalog`), normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`.
2. **Frontend:** typecheck, lint (colour ratchet), Vitest, `test:utils`, build, size, and e2e on desktop and phone (`--trace off`).
3. **API reference** regenerated if any route changes.
4. **ForgeKit and the secret scan:**
   - `forge precommit`;
   - `forge verify --base origin/main` must say PASS;
   - the generic-rule secret scan must find 0.
5. **Independent review** of PR A: liveness can't hang a call past the 600 s cap, no action is ever repeated, and notes never leak reasoning summaries or injected text.
6. **Ship:** draft PR, subscribe, ready when green, and merge pinned to the head SHA once Codex is clean.

If the same check fails twice for the same reason, I stop and report.

**What I can't measure here.** Production. After the deploy, the share of chat runs ending in `provider_timeout` or `provider_unavailable` (the `error_code` in saved receipts, no content) can be compared over 7 days before and after. Production access is yours.

## R19 (8 Dec, 17:20 UTC): background-job gaps (your choice)

**Context.** R18 is done. #65 merged as `21a05cc`, and main's CI passed on it, the frontend job included (it finished at 17:01). Deploy Production on `21a05cc` waits for its required reviewer, which is your step.

You picked the background-job gaps the M3 review left documented. Code read today on `21a05cc`:

**1. A chat can start in a project a background job is working in, and both then edit the same files at once.**
- The job takes the project exclusively. `claimed` (`backend/workspace/context.py:50`) refuses when any run is already in it.
- A chat turn only counts itself in, with `running_in` (`context.py:22`), which never refuses. That happens at `api/main.py:2981` for a web or WebSocket chat and `:5858` for a Bab or Slack turn.
- So a chat is let in while a job holds the project.

**2. A job's project cannot be changed.**
- `JobUpdateRequest` (`api/main.py:1166`) has no `workspace_id` or `fresh_copy`.
- `Qadr.update_job` (`automation/qadr.py:182`) sets only name, cron, task, agent, owner and enabled.
- The Schedules tab offers only Pause and Remove (`pages/AutomationPage.tsx:415`), so changing a project means deleting the job and making it again.

**3. The queue route lets `metadata` replace checked fields** (admins only: `/api/queue` is in `_ADMIN_PREFIXES`).
- `payload = {"task", "agent_id", **metadata, …}` (`api/main.py:11169`), so a `task` or `agent_id` in `metadata` replaces the sent ones.
- `agent_id` is never checked at submit. An unknown one fails only later, in the worker, as "No agent available" (`:296`).

### Changes

Branch `ccr-7b6d230e-z77qst-jobgaps` from `21a05cc`, in a new worktree `/home/user/wt/mizan-jobgaps` with its own `npm ci`. I do it myself, tests first.

**1. A chat waits its turn behind a job** (`workspace/context.py`, `api/main.py`).
- **Claims are tracked.** `claimed()` also records the claim in a second counter, and marks it in a `ContextVar` as held by the job's own run. The `ContextVar` carries into the run's tasks and threads.
- **`running_in` refuses** with a typed `ProjectClaimed` (HTTP 409, `{"code": "project_claimed", "message": "A background job is working in this project; send it when the job finishes, or open the job's copy"}`). It refuses only when the project is claimed and the claim is not this context's own.
  - So the job's own nested binding (Tadbir's hand-off, `tadbir/engine.py:2017`/`:2049`) and its sub-agents still work.
  - A second chat in the same project still works as today, because chats don't claim.
- **Web chat.** The route checks before the stream starts, beside `authorize_owned_workspace`, so the person gets a clean 409 and nothing is saved.
  - The rare race (a job claims between that check and the stream) ends as the normal failed result with `error_code: project_claimed`, never a broken stream. `running_in` is entered inside the stream's handled section.
  - The composer shows the server's words. `researchRefusal` in `features/chat/ChatProvider.tsx` (`:79`) already passes a typed 409 through, and is widened to `project_claimed`.
- **Bab and Slack turns** answer the same words in the thread and run nothing.
- **A fresh-copy job** never claims its source, so chats there are unaffected (unchanged).

**2. Change a job's project** (`api/main.py` `update_job`, `automation/qadr.py`, frontend).
- **The request.** `JobUpdateRequest` gains `workspace_id` (same pattern; `null` takes the project off) and `fresh_copy`. The fields the request carries are read with `model_fields_set`, so `null` is a real change, not "left out".
- **The checks.** Only the job's owner may change its project. Anyone else, administrators included, gets 403, because projects are in the owner's own space (as for the copies routes).
  - The new choice goes through `jobs.check_saved(owner, workspace_id, fresh_copy)`: 404 for a project that is not theirs, 422 for a fresh copy with no project, 413 at the project quota.
  - If a check fails, the job is unchanged.
- **The scheduler.** `Qadr.update_job` sets both fields (`fresh_copy` only with a project) and persists them through the existing store columns.
- **The audit log** names the change.
- **Old copies.** Copies made before the change still name the job, so **Delete old copies** keeps finding them. The docs say so.
- **The job card.** The owner gets **Change project**. It opens a shadcn `Dialog` that reuses `JobProjectFields` and `jobProjectBody` (`features/code/JobProject.tsx`), prefilled with the job's current choice. The confirm button is the primary button, and the result is a toast. A failed save shows the server's words, and the dialog stays open.

**3. The queue route** (`api/main.py:11135`).
- The payload is built from the filtered `metadata` first, then the checked fields, so `task`, `agent_id`, `owner_id`, `workspace_id` and `fresh_copy` always win.
- A named `agent_id` is checked at submit with `_visible_agent`: 404 "Agent not found", and nothing is queued.

**Tests (written first, each failing on `21a05cc`)**, mostly in `tests/test_background_jobs.py`:
- **Chats and jobs.**
  - While a job holds a project, a web chat to it gets 409 `project_claimed` and saves no message.
  - A Bab turn there answers the refusal and runs nothing.
  - Inside the job's own claim, the nested `running_in` and a thread still work.
  - After the job, the chat goes through.
  - A fresh-copy job leaves its source free.
  - Two chats in one project still both run.
- **Changing a job's project:**
  - to another of the owner's projects;
  - to a fresh copy;
  - `null`, which takes the project off and clears `fresh_copy`;
  - another person's project id gives 404, and the job is unchanged;
  - a fresh copy at the quota gives 413;
  - an administrator on someone else's job gives 403;
  - the change survives a scheduler reload from `automation.db`;
  - name and cron changes still work.
- **Queue route:** `metadata` with `task` or `agent_id` cannot replace the sent ones, and an unknown `agent_id` gives 404 with nothing queued.
- **Frontend:**
  - a Vitest case for the change-project body (`null` when no project is chosen);
  - mock-server routes plus a Playwright check of the dialog on desktop and phone with axe, in `e2e/automation.spec.ts`;
  - a Vitest case for the `project_claimed` 409 passing through.

**Docs, in the same change:**
- `docs/automation.md`: changing a job's project, and that a chat waits while a job is in the project.
- `docs/task-queue.md`: how the payload is built, and the agent check.
- `docs/agentic-coding.md`, or `docs/coding-workspaces.md`, wherever busy projects are described: a chat refused while a job is in the project.
- CHANGELOG `[Unreleased]` (Fixed, Changed).
- The automation and task-queue lines in CLAUDE.md.
- The API reference, regenerated with `PYTHONPATH=backend:. python3 scripts/api_reference.py`. No new routes are expected, only the changed PATCH body.
- `forge decide` for "a job's claim is exclusive: chats refuse while it holds the project".

**Not changed, and said in the PR:**
- Debug comparisons that bind a project.
- The Code page's own file edits while a job runs. Delete, restore and import already wait.

### Gates, then ship
1. **Backend:**
   - `ruff check backend/ tests/ scripts/` and `ruff format --check backend/ nlp/ tests/`;
   - `PYTHONPATH=backend:. mypy backend/`;
   - pytest on `test_background_jobs`, `test_chat_sse`, the Bab/Slack tests, `test_coding_workspace`, `test_automation*`, `test_task_queue*`, `test_api_reference` and `test_dynamic_tool_catalog`, both normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`.
2. **Frontend:** `npm run typecheck`, `lint` (the colour ratchet), `test`, `build`, `size`, and `e2e/automation.spec.ts` plus the smoke spec with `--trace off`, using the local-only browser config, never committed.
3. **ForgeKit and the secret scan:**
   - `forge precommit`;
   - `forge verify --base origin/main`, which must say PASS;
   - the generic-rule secret scan over the range, which must find 0.
4. **Independent review** of the claim logic and the ownership checks. It answers three questions:
   - Can a chat and a job still both be in one project?
   - Can a job lock itself out?
   - Can PATCH point a job at another person's project?
   I fix what it confirms, test first.
5. **Ship:** push, open a draft PR from the template, and subscribe. When CI is green, mark it ready, which starts Codex. Merge with `merge_method=merge`, pinned to the head SHA, once Codex is clean with no open threads. Then confirm main's CI on the merge commit.

If the same check fails twice for the same reason, I stop and report.

**Verification:** each new test failed on `21a05cc` and passes; every gate above is green; `merged: true`, and main's CI is green on the merge commit.

**Still yours:**
- approve Deploy Production for `21a05cc`, which waits for its reviewer;
- in the cloud environment, add `FORGE_LLM=1`, `FORGE_JEV_MEMORY=all` and the setup script, from a computer;
- upgrade the runner after the deploy;
- optionally, add `timeout-minutes` to CI's Test job;
- publish the next ForgeKit release.

## R18 status (8 Dec, 16:55 UTC): merged; main's CI almost done

- **#65 merged** at 16:42 (merge commit `21a05cc`), pinned to head `45e276f`. Codex was clean and no review threads were open. I unsubscribed and deleted the check-in.
- **Main's CI on `21a05cc`:**
  - passed: lint, typecheck, Test (Python 3.13), bayan, Docker provenance, the secret scan, REUSE, docs, Scorecard, CodeQL, and the sandbox isolation workflow;
  - still running at 16:54: the frontend job (build, size, Playwright on desktop and phone).

**Remaining steps:**
1. Read the frontend job's result once it finishes. If it is red, read its log, fix the root cause on a new branch `ccr-7b6d230e-z77qst-<topic>` with a test, and ship it as a draft PR that merges when green. If the same check fails twice for the same reason, I stop and report.
2. Mark task #24 complete, and report R18 to you with the steps that are yours (unchanged, listed below).
3. Remove the finished worktree `/home/user/wt/mizan-mailbound` with `git worktree remove` (its branch is merged, `git status` is clean). `/home/user/wt/mizan-leftovers` stays: this session now runs in it.
4. Next development: what you pick in the question that follows this plan.

## R18 (8 Dec): close the review leftovers (your choice: "Close review leftovers")

**Context.** R17 is done: #64 merged as `760c254` (you merged it at 13:56), main's CI is green on it, Codex found nothing, and no PR is open. You chose the small fixes the reviews left documented, in one PR, tests first. Code read today on `origin/main` `760c254`:

- **Watchers DB.** `muraqabah.Store._connect` (`backend/automation/muraqabah.py:422`) sets no PRAGMA. The calendar and Inbox stores already set `PRAGMA secure_delete = ON` (`taqwim/store.py:92`, `inbox/accounts.py:96`).
- **A fired `once` reminder stays forever.** `fired()` (`:543`) only clears `next_due`, so the row keeps its title, which is the to-do's title or the email's subject. It also keeps counting against `MAX_WATCHERS` = 30 (`add`, `:463`).
  - `deliver_waiting` (`:741`) reads the priority from the watcher row, so a removed watcher's notice would fall back to "judge".
- **A deleted to-do's reminder stays.**
  - `taqwim/service.py` `_unwatch` (`:517`) calls `remove`, which leaves the watcher's notices: a held one is still delivered after salah, even for a to-do that is done.
  - `update_todo` sets the to-do's `watcher_id` to None on cancel.
  - `remove_todo` deletes the row first and the reminder after.
  - The posted chat message (`_watcher_deliver`, `api/main.py:5774`, metadata `notice_id`) has no delete path at all: chat messages leave `agent_messages` only through Mahw's whole-chat erase.
  - Telegram and push copies cannot be recalled.
- **Fresh-copy jobs fill the project quota.** `jobs.bound` (`workspace/jobs.py:83`) makes "<source> (job <UTC>)" copies, and `copy_project` (`workspace/store.py:655`) records only `copied_from`, not the job. The only way to delete a copy is one at a time on the Code page (`DELETE /api/workspaces/{id}`, `api/coding_workspace.py:333`).

### Changes (branch `ccr-7b6d230e-z77qst-leftovers` from `760c254`, new worktree `/home/user/wt/mizan-leftovers` with its own `npm ci`; I build it myself, tests first)

**1. `secure_delete` on `muraqabah.db`.**
- `_connect` runs `PRAGMA secure_delete = ON`, as the two other stores do.
- Test: the PRAGMA reads 1, and after `erase` the database file no longer holds the watcher's distinctive title bytes.

**2. A fired `once` reminder frees its slot and its title.**
- **Notices carry their own priority.** `notices` gets a `priority` column (an `ALTER TABLE` migration, like `meta`). `notice()` records the watcher's priority, and `deliver_waiting` reads the notice's own priority first, then the watcher's.
- **The fired watcher is deleted.** `fired()` deletes a `once` watcher instead of updating it, in the same transaction that inserts its notice: `fire` hands the notice to `fired`. Recurring watchers are unchanged, and so is the failure path in `tick`.
- **Older spent rows.** At startup, `once` rows already spent (`last_fired` set, `next_due` NULL) are deleted after their notices take the watcher's priority.
- **The chat message names its watcher.** `deliver_waiting` adds `watcher_id` to the delivered message's metadata.
- **Tests:**
  - with 30 watchers, one of them spent, `add` succeeds;
  - a fired reminder's row is gone, while its held notice is still delivered as "always" after salah;
  - the older-row cleanup.
- **One changed test.** `test_a_one_time_reminder_fires_once_and_waits_out_salah` asserts that the spent row stays. It now asserts that the row is gone and the notice is delivered once. The PR says why.

**3. A deleted to-do's reminder goes, including its posted message.**
- **The retract hook.** `muraqabah.set_retract(fn)`: `Store.erase` first calls `fn(owner, watcher_id, notice_ids)`, then removes the notices and the watcher. Both steps are keyed by `watcher_id`, so a retry after a failure finishes the job. If `fn` raises, `erase` raises and nothing in the store changes.
- **Registered in `api/main.py`,** beside the deliver callback. It calls a new synchronous `Dhikr.forget_notice_messages(session_id, watcher_id, notice_ids)`. Here `session_id` is the owner's own `muraqabah_session` id, so only that person's Muraqabah chat is touched. It deletes the `agent_messages` rows whose metadata names that `watcher_id`, or one of those notice ids (which covers messages posted before this change), and drops that chat's saved running summary so it is rebuilt from what is left.
- **Cancelling a reminder.** New `Store.cancel(owner, watcher_id)` removes the watcher and its waiting notices (pending, held, digest) and keeps those already delivered. `_unwatch` uses it when a to-do is done, its reminder is turned off, or its due time passes.
- **A stable key per to-do.** A to-do keeps one `watcher_id` for life:
  - `update_todo` no longer clears it on cancel;
  - `_watch` re-adds a missing watcher under the same id (`Store.add(..., watcher_id=)`, used only when no row has it).
- **Deleting a to-do.** `remove_todo` erases the reminder first (watcher, notices and posted messages), then deletes the to-do. If the erase fails, the to-do stays and the delete can be tried again, as the Inbox's `_release` already works.
- **Inbox.** Removing an Inbox account calls the same `erase`, so its posted "Email: …" reminders go too.
- **Tests:**
  - deleting a to-do whose reminder fired removes the notice and the Muraqabah message (through the API);
  - marking a to-do done drops its held notice but keeps a message already posted, and deleting the to-do later removes that message;
  - moving the due date after the reminder fired keeps the same watcher id;
  - a failing erase leaves the to-do in place;
  - another chat's message carrying the same metadata is untouched;
  - removing an Inbox account removes its reminder message.

**4. "Delete this job's old copies".**
- **Copies name their job.** The job's id goes from Qadr's executor kwargs to `_scheduled_run`, `_automation_run`, `_run_unattended`, `jobs.bound(job_id=)` and `copy_project(..., job=)`, which records `metadata.job`. A copy of a copy does not inherit it.
- **Two new routes**, each for the job's owner only (another person, administrators included, gets 403):
  - `GET /api/automation/jobs/{id}/copies` lists that job's copies, newest first, and names the one kept.
  - `DELETE /api/automation/jobs/{id}/copies` (`require_editor`) deletes all but the newest. It skips any copy a run is working in and reports `{deleted, kept, busy, failed}`. Running it twice deletes nothing more.
- **Copies made before this change** carry no job name. They are counted only when this job is the owner's only fresh-copy job on that project and the name has the `(job YYYY-MM-DD HH:MM UTC)` shape.
- **Shared delete path.** Each copy is deleted by the Code page's own steps (busy check, stop the session, remove), moved into one helper that both routes use.
- **Job card.** When a job runs on fresh copies, its card gets **Delete old copies**. The button opens a dialog (shadcn `Dialog`) that lists what goes and what is kept, with a plain empty state ("Only the newest copy is left"). The confirm button is the destructive variant, and the result is a toast with the counts.
- **Tests:**
  - backend: a copy records its job; the owner check; the newest copy is kept; busy copies are skipped; the rule for older untagged copies; sessions are stopped; a second call deletes nothing;
  - a Vitest for the summary text;
  - the mock-server routes, plus a Playwright check of the dialog on desktop and phone with axe.

**Docs, in the same change:**
- `docs/muraqabah.md`: a reminder is removed when it fires, `secure_delete`, and erase removes the posted message (Telegram and push copies stay).
- `docs/calendar.md`, `docs/inbox.md`, `docs/automation.md`, `docs/task-queue.md`.
- CHANGELOG `[Unreleased]`, and the Muraqabah, Calendar and automation lines in CLAUDE.md.
- `PYTHONPATH=backend:. python3 scripts/api_reference.py` (2 new routes), with the route count in CLAUDE.md.
- `forge decide` for the stable reminder key and the rule for older copies.

### Gates, then ship
1. **Backend:**
   - `ruff check backend/ tests/ scripts/` and `ruff format --check backend/ nlp/ tests/`;
   - `PYTHONPATH=backend:. mypy backend/`;
   - pytest on `test_muraqabah`, `test_taqwim_*`, `test_inbox*`, `test_background_jobs`, `test_coding_workspace`, `test_api_reference`, `test_bab_mail` and `test_dynamic_tool_catalog`, both normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`.
2. **Frontend:** `npm run typecheck`, `lint` (colour ratchet), `test`, `build`, `size`, and the new e2e spec (`--trace off`).
3. **ForgeKit and the secret scan:**
   - `forge precommit` (in a throwaway worktree with the diff applied);
   - `forge verify --base origin/main`, which must say PASS;
   - the generic-rule secret scan over the range, which must find 0.
4. **Independent review** of the diff for the parts touching ownership and erasure:
   - the retract hook can reach only the owner's Muraqabah chat;
   - copies are deleted only for the job's owner, and a busy copy is never deleted;
   - nothing can be deleted twice in a harmful way.
   I fix what it confirms, test-first.
5. **Ship:** push, open a draft PR following the template, and subscribe. When CI is green, mark it ready, which starts Codex. Merge with `merge_method=merge`, pinned to the head SHA, once Codex is clean with no open threads. Then confirm main's CI on the merge commit.

If the same check fails twice for the same reason, I stop and report.

**Verification:**
- each new test failed before its fix;
- every gate above is green;
- `merged: true`, and main's CI is green on the merge commit (lint, typecheck, Test, frontend, images).

**Still yours (unchanged):**
- in the cloud environment, add `FORGE_LLM=1`, `FORGE_JEV_MEMORY=all` and the setup script, from a computer;
- deploy production and upgrade the runner;
- optionally, add `timeout-minutes` to CI's Test job;
- publish the next ForgeKit release.

The two M6a defaults in `docs/writing.md` still stand:
- a document saved from a chat survives erasing the chat;
- "Find sources" asks your `ilm` and Wikipedia, with no web search.

## R17 (8 Dec, 13:25 UTC): finish #64, the mailbox's bounded parse

**Context.** R16 is carried out except for its last merge. Everything below was checked read-only at 13:25.

**M6c (Calendar) is done.**
- It merged as #63 (`01a9146`) at 12:49, pinned to `98f9fe7`. Codex's security review completed with no findings and no review threads.
- Main's full CI on `01a9146` is green: lint, typecheck, Test (3.13), frontend (build, size, e2e), Docker images and the browser sandbox, provenance, the secret scan, docs, Scorecard.
- I unsubscribed from #63 and removed `/home/user/wt/review-m6c`.

**Task #22 is PR #64**, a draft: `ccr-7b6d230e-z77qst-mailbound`, head `0aa3cd6`, `mergeable_state: clean`. It has no review threads or comments yet.
- **The change** (`88cda3c`, with main merged in by `0aa3cd6`):
  - The Inbox's bounded parse moves unchanged to `backend/gateway/mime.py`. `inbox/mail.py` imports it, so there is one copy. It cannot live in `inbox`, because `inbox` already imports from `gateway.mail`.
  - The gateway's `parse` now uses it.
  - `mime.unread()` names the header fields the parse did not read whole: a repeated once-only field, or one cut at its limit.
  - `authenticated_sender` refuses a `From` that came twice or was cut.
  - Docs updated: `docs/bab.md`, `docs/inbox.md`, CHANGELOG (Security) and CLAUDE.md.
- **Tests first:**
  - 6 hostile shapes: all failed before the fix (5 took over 2 s, 1 RecursionError), and all are handled within 2 s after it.
  - At most 256 parts are opened.
  - A repeated or cut `From` proves no one. This test fails without the `unread` check.
- **Gates on the merged tree:**
  - ruff and format (648 files);
  - mypy, no issues in 372 files;
  - 317 targeted tests (Bab, Inbox, Calendar, Muraqabah, API reference) passed in both data-dir modes;
  - `forge precommit` (9 files), and `forge verify --base origin/main` PASS;
  - the secret scan finds 0.
- **CI on `0aa3cd6`:** every check the plan runs for a PR is green. Lint, images and provenance are skipped; they run on main after the merge.
- **Fixed along the way:** the first verify said FAIL only because the new worktree had no `frontend/node_modules`. The worktree's own `npm ci` fixed it, and nothing was committed from it.

**Housekeeping:**
- The check-in `trig_011ZnWSPWKdin1WeBD1bzqx2` just fired. It still names #63 because the update to its prompt was cut off by the worker restart. It has ended (one-shot).
- Earlier I stopped a verify run with `pkill -f "forge verify --base origin/main"`. That pattern matched only my own run, but from now on I stop runs only with TaskStop.

### Steps
1. Mark #64 ready (`POST repos/CodeWithJuber/mizan/pulls/64/ccr/ready_for_review`). This starts Codex's security review.
2. If Codex raises a real finding:
   - fix it test-first on the branch;
   - rerun ruff, mypy, the Bab and Inbox tests, `forge precommit`, `forge verify` and the secret scan;
   - push.
   A security finding stays open for you to decide. If the same check fails twice for the same reason, I stop and report.
3. Once Codex completes with no open threads and the head is unchanged, merge with `merge_method=merge`, pinned to the head SHA.
4. Then:
   - unsubscribe from #64;
   - confirm main's CI on the merge commit;
   - mark task #22 complete;
   - arm one check-in about 50 minutes out while #64 waits on Codex, and cancel it once #64 has merged.

**Verification:** `merged: true` from the merge call, and main's CI green on the merge commit (lint, typecheck, Test, frontend, images).

**Still yours (unchanged):**
- in the cloud environment, add `FORGE_LLM=1`, `FORGE_JEV_MEMORY=all` and the setup script, from a computer;
- deploy production and upgrade the runner;
- optionally, add `timeout-minutes` to CI's Test job;
- publish the next ForgeKit release.

Two M6a defaults stay in `docs/writing.md` until you decide otherwise:
- a document saved from a chat survives erasing the chat;
- "Find sources" asks your `ilm` and Wikipedia, with no web search.

## R16 (8 Dec): ship M6c (Calendar) on today's main, then task #22

**Context.** This continues R15, which you approved.
- **Done since R15:**
  - #62 (`AdaptiveStateStore` copies) merged as `0647a5a`.
  - #61 (M6b Inbox) merged pinned to `a7e0533` (merge commit `0edc22e`), after Codex's security review came back clean.
  - Main's CI passed on both merge commits: lint, typecheck, Test (3.13), frontend, Docker images and the browser sandbox, the secret scan, and the rest.
  - I unsubscribed from #61 and deleted its check-in.
- **M6c:** `/home/user/wt/mizan-calendar`, branch `ccr-7b6d230e-z77qst-calendar`, is clean at `0f31bef`. It holds every review fix: feeds are read in a bounded process of their own; a DTD is refused in any encoding; NAT64 and the other IPv6 ranges carrying an IPv4 are blocked. The re-review said ALLOW.
  - It was built on `a18b97f`. Main has since changed 17 of the same files.
  - It is not pushed.
- **Overlap found (read-only):**
  - **Decisions.** Main's decisions run to D-0070, and the Calendar branch adds D-0047…D-0054. Those numbers are already taken on main, by M6a's decisions.
  - **The one-time reminder.** Inbox and Calendar both add a Muraqabah `once` trigger, with contradictory tests:

    | | Main (Inbox, shipped) | Calendar |
    |---|---|---|
    | A time with no zone | read as UTC (tested) | refused (tested) |
    | Description | "once at 2026-10-30 09:15 UTC" | "once on 30 Oct 2026 …" |
    | In `TRIGGERS` | no; a test asserts it is not offered as a watcher kind | yes |
    | After it fires | never fires again (`last` guard) | no such guard |
    | A past time at add | refused, "That time has passed" | not refused |

  - **`net_guard.py`.** Main adds `public_address = _public` for the Inbox's mail hosts. The Calendar branch's NAT64 fix changes `_public` itself, so after the merge the Inbox's mail hosts get the stricter rule too.

### Steps

1. **Merge main into the Calendar branch:** `git fetch origin main && git merge --no-edit FETCH_HEAD` (never a rebase). Resolve as follows:
   - **Decisions.**
     - Keep main's D-0047…D-0070 as they are.
     - Renumber the Calendar branch's eight decisions to D-0071…D-0078 (D-0047 becomes D-0071, through D-0054 becoming D-0078).
     - Update each reference the branch itself added. Find them with `git diff a18b97f 0f31bef | grep -n 'D-00'`: the CLAUDE.md taqwim entry, `docs/calendar.md`, the `remote.py` docstring, CHANGELOG and code comments. Each is edited by hand, so main's own D-0047…D-0054 references are never touched.
   - **One `once` trigger, keeping main's shipped contract,** because the Inbox's Remind me relies on it.
     - Main's rules stay: not in `TRIGGERS`, a time with no zone read as UTC, "once at … UTC", the `last` guard, and a past time refused at add.
     - From Calendar, keep only `astimezone(UTC)` in `next_due`.
     - Calendar's own caller always sends a UTC time (`ics.utc_text`).
     - `test_a_one_time_reminder_fires_once_and_waits_out_salah` keeps its salah check. Its two assertions that contradict the shipped contract (zone-less time refused; "once on") change to the merged rules. The PR body says so.
     - **A to-do whose reminder time has passed.** Main refuses a past `once`, so `_watch` would now fail with a CalendarError. Test first: such a to-do is saved, with no reminder made (`_watch` is not called for a past moment), instead of the whole save failing.
   - **`frontend/src/utils/muraqabah.ts`:** both sides made the same change, so keep it once, with a comment naming both the Inbox and the Calendar.
   - **`net_guard.py`:** keep main's alias and the branch's `_global`. A test shows that `public_address` refuses `64:ff9b::a00:7`, so the Inbox's mail hosts are covered too. The Security entry in the CHANGELOG says so.
   - **Keep both sides** of `main.py`, `router.tsx`, `e2e/mock-server.mjs`, `.size-limit.json`, the README, CLAUDE.md (route count from the regenerated reference), CHANGELOG, `docs/muraqabah.md`, `requirements.txt`, `pyproject.toml` and `tests/test_muraqabah.py`.
   - **Regenerate:**
     - `docs/api-reference.md` and `docs/openapi.json` with `PYTHONPATH=backend:. python3 scripts/api_reference.py`;
     - the colour ratchet, set to the merged count from `node scripts/color-ratchet.mjs`.
2. **Gates on the merged tree:**
   - `ruff check backend/ tests/ scripts/` and `ruff format --check backend/ nlp/ tests/`;
   - `PYTHONPATH=backend:. mypy backend/`;
   - pytest, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`, on `test_taqwim_*`, `test_muraqabah`, `test_inbox*`, `test_mcp_connectors`, `test_api_reference`, `test_dynamic_tool_catalog`, and the approvals tests;
   - frontend `npm run typecheck`, `lint`, `test`, `build`, `size`, with this worktree's own `npm ci` (never a committed `node_modules`);
   - `forge precommit`, and `forge verify --base origin/main` must say PASS;
   - the generic-rule secret scan over `origin/main..HEAD`, which must find 0.
   - If the same check fails twice for the same reason, I stop and report.
3. **Ship M6c.**
   - Push `ccr-7b6d230e-z77qst-calendar` and open a draft PR following the template. The body covers:
     - what it adds;
     - the libraries: icalendar 7.3.3, recurring-ical-events (LGPL, in NOTICE), and MIZAN's own CalDAV client;
     - the review history: BLOCK, then six findings with five fixed, then the re-review's ALLOW;
     - finding 6 (reminders), left documented: a spent reminder keeps its title; there is no `secure_delete` on the watchers DB; a notice that already went out stays;
     - the `once` reconciliation, and the NAT64 fix now covering the Inbox.
   - Subscribe. When CI is green, mark it ready, which starts Codex.
   - Fix any real finding test-first. Merge pinned to the head SHA once Codex is clean with no open threads.
   - Then unsubscribe, confirm main's CI on the merge commit, and remove `/home/user/wt/review-m6c`.
4. **Task #22: bound the parse in MIZAN's own mailbox gateway**, on a new branch `ccr-7b6d230e-z77qst-mailbound` from main after M6c merges.
   - **The gap.** `backend/gateway/mail.py:94` `parse` calls `email.message_from_bytes` with no bounds. `backend/inbox/mail.py:202` already has `parse`, with `MAX_DEPTH` 16, `MAX_PARTS` 256, `_Budget`, and `_Part` recording `_ONCE` headers.
   - **Tests first:**
     - deeply nested mail and a flood of parts are cut off within those bounds;
     - `authenticated_sender` still refuses a message with a repeated From or `Authentication-Results`.
   - **The fix:** the gateway reuses `inbox.mail.parse` rather than a copy.
   - Same gates as above, then a draft PR, merged when green and Codex is clean.

**Verification.**
- **M6c:** every gate in step 2, CI green, and Codex clean.
- **Task #22:** the same, and the new tests fail before the fix.
- **Done** means `merged: true`, with main's CI green on each merge commit.

**Still yours (unchanged):**
- in the cloud environment, add `FORGE_LLM=1`, `FORGE_JEV_MEMORY=all` and the setup script, from a computer;
- deploy production and upgrade the runner;
- optionally, add `timeout-minutes` to CI's Test job;
- publish the next ForgeKit release.

Two M6a defaults stay in `docs/writing.md` until you decide otherwise:
- a document saved from a chat survives erasing the chat;
- "Find sources" asks your `ilm` and Wikipedia, with no web search.

## R15 (8 Dec): merge every open PR, then ship M6a, M6b and M6c

**Context.** You asked to merge all open PRs, and to keep developing MIZAN.
- **#57 (M5a) is done.** You merged it at 08:21 UTC (`f55708a`).
  - main's full CI on that commit is green, including lint, the Docker images and the browser sandbox.
  - Codex's security review completed at 08:23 with no findings.
- **17 PRs are open, all from Dependabot:** #34–#49 and #58 (react-router 7.18.4 → 7.18.7).
  - **Stale CI.** Their PR checks passed, but most ran on 3 Dec against a much older main.
  - **Checks a Dependabot PR never gets.** Lint, e2e and the images job run only on a push to main (`scripts/ci/plan.py`), so a merge can turn main red.
  - **Newer packages.** The widened ranges let CI install versions never tested with today's code: httpx 0.29.0, FastAPI up to 0.165, uvicorn 0.55.
  - **Lint risk.** oxlint 1.95 may add warnings over the cap.
- **The container restarted.** Both builders had finished first:
  - **M6a (Writing):** `/home/user/wt/mizan-writing` at `efda8f0`. Reviewed (ALLOW), every fix in, all gates pass including size. Not pushed, main not merged in.
  - **M6b (Inbox):** `/home/user/wt/mizan-inbox` at `bf43324`. main merged in, and `forge verify` passes. Not reviewed yet, not pushed.
- **Scratch check, started before the restart.** `/home/user/wt/deps-check` (detached) has 14 of the 16 older Dependabot branches merged onto `f55708a`.
  - #39 (httpx) and #47 (uvicorn) conflict on adjacent lines of `backend/requirements.txt` and `pyproject.toml`.
  - #58 is not in it yet.

### Steps (at most 2 agents at once; every merge uses method `merge`, pinned to the head SHA)

1. **Test all 17 updates together before merging any**, in `/home/user/wt/deps-check`, apart from the builders' worktrees. I do this myself, with long runs in the background.
   - **Merge the rest.** Bring in #39, #47 (keep both ranges, a two-line resolution) and #58.
   - **Python.** In a venv under the scratchpad (`--system-site-packages`, so the system install the others use is untouched), install the newest versions the new ranges allow. Then run:
     - `ruff check`, and `ruff format --check backend/ nlp/ tests/`;
     - `PYTHONPATH=backend:. mypy backend/`;
     - the full `pytest -q` with a temp `MIZAN_DATA_DIR`.
   - **Frontend.** Its own `npm ci` there (no link to another checkout's `node_modules`), then:
     - `npm run typecheck`, `lint` (oxlint 1.95 and the colour ratchet), `test`, `build`, `size`;
     - `npm run e2e -- --trace off`, desktop and phone, because of the router bump.
   - **Workflows and image pins.**
     - #48 (actions group): run `scripts/ci/public-repo-guard.sh` and the plan guard locally.
     - #42 and #49 change only the workspace image's pins, which main's images job checks after the merge.
   - **If an update fails here:** find the cause.
     - If our code is incompatible with the new version, fix it on `ccr-7b6d230e-z77qst-deps` with a test (draft PR, merged when green and Codex is clean), then merge the Dependabot PR.
     - Nothing that fails here is merged.
2. **Merge the Dependabot PRs one at a time**, each only when GitHub says it is mergeable and its checks pass.
   - **Order:** Python ranges, then the actions group, then the image pins, then the frontend.
   - **Conflicts.** A PR that conflicts after an earlier merge (#39, #47, likely lockfile neighbours) waits for Dependabot's own rebase. It rebased #35 within two minutes of main moving. Then I wait for that rebase's CI.
     - I don't push to Dependabot's branches.
     - I post no `@dependabot` commands.
     - If one isn't rebased within about 30 minutes, I tell you and ask.
   - **Afterwards:** main's full CI on the last merge must be green. If it goes red, I fix the root cause on a new branch with a PR.
3. **M6b: independent review of its security parts**, run as an agent while steps 1–2 run. It gets the diff `f55708a..c560346`, the spec in `m6b-brief.md`, and the test map in `m6b-report.md`.
   - **What it checks:**
     - sealed credentials, and TLS only;
     - `net_guard` pinning against DNS rebinding;
     - read-only IMAP (EXAMINE, `BODY.PEEK`, size bounds);
     - mail fenced by Amanah, unable to start a tool, and never training data;
     - Send only on a signed-in person's click, with a Sakk receipt;
     - erasing an account erases everything kept for it;
     - owner checks on all 18 routes.
   - **The builder's judgement calls it rules on:**
     - a 500-character preview is stored; the plan's "snippet", where the brief says the body is never stored;
     - app passwords must be ASCII;
     - API keys, watchers and channels cannot send.
   - **Then:** fix findings test-first, and finish as in step 4.
4. **Ship M6a, then M6b, then start M6c.**
   - **M6a goes first, because it has already been reviewed.**
     - Merge main in after the Dependabot merges. Regenerate the frontend lockfile with `npm install`.
     - Renumber its decisions after main's last (D-0047 onwards).
     - Regenerate the API reference with `PYTHONPATH=backend:. python3 scripts/api_reference.py`, and set the colour ratchet to the merged count.
     - Run the gates and `forge verify --base origin/main` (PASS), plus the secret scan. Fill in `m6a-pr.md`, push, open a draft PR, mark it ready when green, and merge once Codex is clean.
   - **M6b next.**
     - Merge main in. Its decisions move after M6a's, and the API reference and ratchet are regenerated again.
     - The same gates and verify, then PR and merge.
   - **M6c.** Its builder starts when an agent slot frees, from the latest main, with `m6c-brief.md` and `m6c-libraries.md`. Then an independent review, PR and merge.
5. **Small fix found by M6a's builder** (its own PR after M6c, test first, unless you'd rather skip it).
   - **The bug:** `AdaptiveStateStore.get` (`backend/core/adaptive.py:510–520`) returns its cached dict by reference. So a run with learning off, or an evaluation, can still change a store that has no database file, in memory.
   - **The fix:** return a copy, then run the full suite.

**Two M6a questions, with these defaults in `docs/writing.md` until you decide:**
1. **A document saved from a chat** is the person's own copy: erasing the chat doesn't erase it.
2. **"Find sources"** asks your `ilm`, then Wikipedia, but not a web search, and keeps nothing it learns.

**Verification.**
- **Each merge:** the merge call returns `merged: true`.
- **After the last Dependabot merge:** main's full CI is green.
- **M6a, M6b and M6c, each PR:**
  - ruff;
  - mypy, run as CI runs it;
  - the targeted pytest, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`;
  - the frontend typecheck, lint, Vitest, build and size;
  - `forge precommit`, and `forge verify` PASS;
  - the secret scan;
  - an independent review;
  - CI green;
  - Codex clean.

**Your steps, unchanged:**
- add `FORGE_LLM=1`, `FORGE_JEV_MEMORY=all` and the setup script to the cloud environment, from a computer;
- deploy production and upgrade the runner;
- optionally, add `timeout-minutes` to CI's Test job;
- publish the next ForgeKit release.

## R14 (8 Dec): ship M2c and M3, teach ForgeKit's scan a reviewed rename, then M5 and M6

**Context.** You asked to continue MIZAN's development with ForgeKit's loop throughout.

**What happened since R13:**
- ForgeKit #391 (the brain index rebuilt on every read): merged pinned to `ea52ad09` (merge `be0ffcee`) with CI green and Codex clean.
- MIZAN #53 (ForgeKit 2.6 plan gate): you merged it as `e6d4405`, which is now `main`.
- The container restarted after both builders finished. Their worktrees and reports survived.

**M2c** (`/home/user/wt/mizan-profiles`, branch `…-profiles`, head `333f338`, not pushed):
- The review's six findings are fixed test-first (`2a46dad`, `a4557bc`, `44cff8b`, `3f56596`):
  - a PUT over an unreadable file returns 409, and replacing it keeps a dated backup;
  - saves are atomic;
  - denials are enforced in `_execute_tool_checked` for every caller and inherited by sub-agents;
  - allow lists only narrow;
  - the Wara' check is skipped while Wara' is off.
- Gates passed: ruff; mypy clean on 339 files; 377 targeted tests in both data-dir modes; the frontend gates.
- `forge verify` says **SUSPECT**. Every suite passed; the only finding is the intended rename `test_tools_the_agent_allows_win_and_denials_add_up` → `test_a_profile_only_narrows_the_tools_and_denials_add_up` (D-0020).
- **Your choice:** ship with a note, and fix ForgeKit's scan.

**M3** (`/home/user/wt/mizan-subagents`, branch `…-subagents`, head `ee24913`, not pushed):
- `forge verify` **PASS**. ruff, mypy and 302 tests pass in both modes, and the frontend gates pass.
- My own read of the diff found the needed checks in place:
  - the owner is checked at save and at run;
  - `claimed` is atomic under one lock;
  - a copy keeps protected paths, rules and the cap, and counts against the quota;
  - `files` come only from tool calls that really ran;
  - one pool per run, and no sub-agent starts another.

**Overlap.** Both branches add D-0016…D-0020 to `.forge/decisions.md`, with different decisions, and both touch CHANGELOG, CLAUDE.md, the API reference and `base.py` (different regions). Whichever merges second renumbers.

### Steps

**1. M2c: re-review, then ship (first).**
- **Independent re-review** (independent-reviewer agent, given the diff `9652683..333f338`, the six findings and the test results only). It checks:
  - each finding is fixed;
  - each assertion of the old test maps to the renamed one, or to its parametrised sibling;
  - denials hold for the model loop, Tadbir, Majlis and sub-agents;
  - nothing in the A/B applies a profile.
- **Merge `origin/main` in.** Only CHANGELOG is expected to conflict.
- **Gates:**
  - `forge precommit`;
  - `forge verify --base origin/main`. SUSPECT is accepted only for that one rename; any other finding blocks;
  - the generic-rule secret scan;
  - ruff, and mypy run as CI runs it;
  - the targeted pytest in both modes.
- **Ship.** Push and open a draft PR from the template; its body explains the verdict, cites D-0020 and gives the reviewer's assertion mapping. When CI is green, mark it ready; when Codex is clean, merge pinned to the head SHA.

**2. M3: review, two small fixes, then ship.** The review runs alongside step 1's, so two agents at once.
- **Independent review** of the diff `7b5e931..ee24913`, against the spec and the test results. It checks:
  - no access to another person's project, at save or at run;
  - a copy's protected paths, rules, cap and quota;
  - `claimed` cannot race;
  - mixing the two tools cannot exceed `MIZAN_SUBAGENTS_MAX`;
  - a delegated agent cannot delegate.
- **Fixes, test-first, before the PR.**
  - **Sub-agent reports are outside text** (the builder's open question 1). The reports of `subtask` and `delegate_task` join Amanah's untrusted set, so they are scanned and fenced as data. A finding taints the run as any outside text does: since PR 3, a taint asks only after a real finding.
  - **What the review confirms.**
- **Documented, not built:**
  - **Old copies are never deleted.** A daily fresh-copy job fills the quota, then fails with the reason. A possible follow-up, built only if you ask: a "Delete this job's old copies" action on the job card that you press yourself.
  - **A chat may start in a project a job is working in.**
  - **PATCH cannot change a job's project.**
  - **The queue route** (admins only) does not check `agent_id`, and its `metadata` can override `task`. Both were already on `main`.
- **After M2c merges, merge `main` in:**
  - renumber M3's decisions to D-0021…D-0025 (the log is append-only: both sets are kept);
  - keep both sides of CHANGELOG, CLAUDE.md and `base.py`;
  - regenerate the API reference with `PYTHONPATH=backend:. python3 scripts/api_reference.py`;
  - set the colour ratchet to the merged tree's count.
- **Ship.** Re-run the gates, then `forge verify --base origin/main` PASS. Push, draft PR, ready, Codex, then merge pinned.

**3. ForgeKit: pair a reviewed rename in the test-integrity scan.** I do this myself, on branch `ccr-7b6d230e-z77qst-rename-scan` from master.
- **The change.** `src/test_integrity.js` `compare()` gets a fifth pairing pass. A pair counts as a rename when:
  - the old and the new case are in the same file;
  - both are named and still unpaired;
  - the new case keeps at least as many strong and as many weak assertions;
  - its body keeps most of the old body's lines (the line-overlap threshold is set by the tests).
- **What it reports.** A paired rename makes no finding, so the verdict can be PASS. It is listed as `renamed: old → new` in the scan's output, so a person still sees it.
- **Tests, failing first:**
  - M2c's exact case gives a clear result;
  - a rename with fewer assertions is still flagged;
  - a rename with an unrelated body is still flagged;
  - one test deleted and an unrelated one added in the same file is still flagged.
- **Finish.** Add `changelog.d/<branch>.md`, then run `npm test && npx @biomejs/biome check && npm run typecheck && node src/cli.js docs check`. Draft PR, ready, Codex, then merge pinned.
- **When it takes effect:** sessions get it with the next npm release, through your release workflow.

**4. Then the Odysseus features: M5a → M5b → M6a → M6b → M6c.**
- **Builders** start from the briefs already written: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/m5a-brief.md` to `m6c-brief.md`. Each starts from the latest `main` and follows ForgeKit's loop (substrate → decide → precommit → verify PASS → docs sync → handoff).
- **Two agents at most at once.** M5a starts when step 1's reviewer frees its slot.
- **Each one:** an independent review of its security parts, a draft PR, and a merge when CI is green and Codex is clean.

**Left as they are:** `.forge/state.md` stays untracked in both worktrees; no branch has ever committed it.

**Verification.**
- **Each MIZAN PR:**
  - ruff, and mypy as CI runs it;
  - targeted pytest, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`;
  - the frontend typecheck, lint, Vitest, build and size;
  - `forge precommit` and `forge verify`;
  - the secret scan;
  - an independent review.
- **ForgeKit:** its full gate, with CI green on every OS.
- **Done** means `merged: true` and `main`'s CI green on the merge commit.

**Your steps, unchanged:**
- add `FORGE_LLM=1`, `FORGE_JEV_MEMORY=all` and the setup script to the cloud environment, from a computer;
- deploy production and upgrade the runner;
- optionally, add `timeout-minutes` to CI's Test job;
- publish the next ForgeKit release.

## R13 (7 Dec, evening): continue the MIZAN work, plus ForgeKit's macOS flake

**Context.** You uploaded the runner's archive (`claude-runner-repo-wise-2026-12-07.zip`) and asked me to take up the mizan session, carry on with what remains, and include what I was working on.
- **The archive holds no mizan code.** Its README says the mizan snapshot had only `.forge` session files, and there is no mizan folder. Nothing needs recovering.
- **So "what remains" is this plan's open work:** M2c, M3's gaps, and the Odysseus features (M5 and M6). Plus one thing I was working on: ForgeKit's macOS `kill EPERM` failure, which reached master unfixed.
- **Done since R12:**
  - ForgeKit #374 and #376 both merged (08:42 and 08:52 UTC), which finishes F2.
  - mizan main (`7b5e931`) is green (14 pass, 5 skipped).
  - The 16 Dependabot PRs (#34–#49) stay out of scope unless you ask.
- **Odysseus owner, settled.** `pewdiepie-archdaemon/odysseus` redirects to `odysseus-dev/odysseus`: the same project, moved to an organisation.
  - AGPL-3.0-or-later (the same licence as MIZAN), about 96k stars, last push 2 Dec 2026, default branch `dev`.
  - Its features: chat and agents, Cookbook (hardware fit, built on llmfit), Deep Research, blind Compare, a Documents editor, an IMAP/SMTP inbox, notes, tasks and a CalDAV calendar.
  - D5 stands: concepts are rebuilt the MIZAN way; code may be adapted with attribution in NOTICE. I attach the repository read-only (`add_repo`) when M5 starts.

**What already exists** (two read-only surveys of `origin/main`):
- **M2c** (worktree `/home/user/wt/mizan-profiles`, branch `ccr-7b6d230e-z77qst-profiles`):
  - Committed: profiles per model (`38e621f`) and the capability block (`39b42d8`).
  - Written but uncommitted: the harness A/B. That is `backend/imtihan/ab.py`, its 5 admin routes under `/api/imtihan/ab*`, and the command line.
  - All 72 tests in the three M2c suites pass.
  - **Missing:**
    - any screen for profiles or the A/B;
    - the docs and CHANGELOG;
    - the regenerated API reference;
    - main merged in (#51 and #52 landed since the branch began).
- **M3:**
  - `subtask` already caps at 3 at once (`SUBTASK_PARALLEL`, `agents/base.py:471`). It returns free text, cut at 8,000 characters.
  - `delegate_task` (`base.py:6737`) has no cap and no depth guard, and still cuts its result at 2,000 characters.
  - The queue (`TaskWorker(max_concurrent=3)`, `main.py:308`) and Qadr jobs (`automation/qadr.py:44`) have no `workspace_id`. Nothing copies a project.
- **Odysseus-like features:**
  - Only Ollama exists among local runtimes. `COMPATIBLE_ENDPOINTS` needs a key, so a keyless local server lists no models.
  - No hardware detection.
  - `/api/compare` (`api/modes.py:268`) keeps rounds in memory for an hour and **never stores the vote**.
  - Deep research is saved only as a chat.
  - `backend/documents/` is invoice reading, at `/library/documents`. `/library/notebooks` is a Jupyter-like code notebook.
  - The frontend has CodeMirror only: no rich-text editor, calendar component, date library or sanitizer.
  - Mail: Bab is one server mailbox. There is no per-user inbox; the pattern for sealing secrets to reuse is `connectors/secrets.py` `seal`/`unseal`.
  - No CalDAV, ICS or personal to-dos.
  - Muraqabah (watchers, prayer times via `adhanpy`) and Daftar exist.

**Libraries checked today** (licence, latest release):
- psutil 7.2.2 (BSD-3, Jan 2026);
- caldav 3.7.0 (Apache-2.0 or GPL-3.0, Oct 2026);
- icalendar 7.3.2 (BSD-2, Nov 2026);
- nh3 0.3.8 (MIT, Nov 2026);
- TipTap `@tiptap/react` / `starter-kit` / `markdown` 3.35.2 (MIT, released today);
- llmfit 1.1.22 (MIT, Rust CLI on crates.io and PyPI, 2 Dec 2026).

Rejected: aioimaplib (GPL-3.0-only); html2text (GPL).

### Steps (one builder at a time, at most 2 agents at once; each PR merged when CI is green and Codex is clean, method `merge`, pinned to the head SHA)

0. **ForgeKit: the macOS `kill EPERM` flake** (I do this myself, alongside step 1's builder).
   - New worktree from master, branch `ccr-7b6d230e-z77qst-bench-eperm`.
   - **Cause:** in `bench/hooks.mjs`, `groupAlive` rethrows everything but ESRCH. Darwin answers `kill(-pgid, 0)` with EPERM for a group that still exists, for example one holding only a zombie that is not yet reaped.
   - **Fix, test first:**
     - `groupAlive` treats EPERM as "still there", so it keeps waiting within `DETACHED_DRAIN_MS`;
     - the SIGKILL in `drainRun` tolerates EPERM as it does ESRCH;
     - a unit test injects a kill that throws EPERM.
   - Add `changelog.d/<branch>.md`, then run `npm test && npx biome check && npm run typecheck && node src/cli.js docs check`.
   - **Proof:** it can't be reproduced on Linux, so CI's macOS install smoke is the check.
   - Draft PR, ready, merge.
1. **Finish M2c** (branch `ccr-7b6d230e-z77qst-profiles`).
   - Commit the A/B as it stands, so nothing is lost. Then `git fetch origin main && git merge --no-edit FETCH_HEAD`, keeping both sides of `main.py`, CHANGELOG and the docs.
   - Resume builder `a717031504c4b645e` with SendMessage. If it can't be resumed, start a new builder with the same brief.
   - **Frontend**, with existing `components/ui/` parts only (Select, Dialog, Table) and Base UI's Select learned from `ui/select.tsx` and its uses, not Context7:
     - Settings → Developer → **Harness profiles**: list, add, edit and remove, each shown with its digest; admin-only routes already exist.
     - AGI test → **Harness A/B**:
       - pick A and B (a profile or `current`), the lite set or chosen blocks, and repeats 1–5;
       - the estimate before starting;
       - start and cancel;
       - progress and history;
       - the report: decision, e-values against 2/α = 40, both arms' pass rates with intervals, cost, and the fingerprint.
     - Vitest for the new utils.
   - **Docs:** `docs/imtihan.md` (A/B), `docs/harness.md` (the editor), CHANGELOG, and the API reference regenerated with `scripts/api_reference.py`. Then write `m2c-report.md`.
   - **Independent review** from the diff and spec only:
     - a profile only narrows what Izn, approvals and Amanah allow;
     - the capability block has no model calls and no side effects;
     - the A/B never applies a profile, runs inside `stateless.evaluation()`, and is admin-only.
   - **Gates:**
     - ruff;
     - `PYTHONPATH=backend:. mypy backend/`;
     - targeted pytest, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`;
     - frontend typecheck, lint (colour ratchet), vitest and size;
     - `forge verify` PASS, `forge precommit`, and the generic-rule secret scan.
   - Push, draft PR, ready, merge.
2. **M3's gaps** (branch `ccr-7b6d230e-z77qst-subagents`, from main after M2c merges):
   - **`MIZAN_SUBAGENTS_MAX`** (runtime setting, default 3, range 1–8). It replaces the constant `SUBTASK_PARALLEL` and is read per run; `research.py` uses it too. `subtask` and `delegate_task` share one pool of sub-agent slots per run.
   - **Structured returns.**
     - `subtask` returns `{summary, findings[], files[], report}`.
     - `summary` and `findings` come from a JSON block the child is asked to end with, checked with jsonschema. If the block is unreadable, they come from the free text.
     - `files` are only the paths the child's own tool calls read or changed, taken from its trace, never the model's claim.
     - `report` stays, so research and the rerun tests keep working.
   - **`delegate_task`:** the same shape, a result up to 8,000 characters, and a depth guard (a delegated agent cannot delegate again).
   - **Background coding jobs.**
     - `POST /api/queue/tasks` and Qadr jobs take `workspace_id` and `fresh_copy`.
     - The owner is checked when the job is saved and again when it runs (`authorize_owned_workspace`).
     - `fresh_copy` makes a new project from the source's latest checkpoint (content-addressed, so cheap). It is counted against `MIZAN_WORKSPACE_MAX_PROJECTS`, and its protected paths and rules come with it.
     - The job runs bound to that project, and the result names the copy for the person to review.
     - Without `fresh_copy`, a busy project refuses as today.
     - `MIZAN_QUEUE_CONCURRENCY` (default 3) replaces the fixed 3, so several jobs run in parallel, each in its own project.
     - Frontend: a project picker and a "fresh copy" option on Automations → Tasks and Schedules.
   - **Tests** for each, and docs: `agentic-coding.md`, `task-queue.md`, `automation.md`, `research.md`.
   - **Independent review:** a job never touches another person's project, and a copy keeps its protected paths and quotas.
3. **M5a: local runtimes and the Cookbook** (branch `…-local-models`).
   - **Runtimes.** `llamacpp`, `vllm` and `lmstudio` join `COMPATIBLE_ENDPOINTS`.
     - Each has a base-URL setting: `LLAMACPP_URL`, `VLLM_URL`, `LMSTUDIO_URL`.
     - A `keyless` flag lets a local endpoint be configured and list models without a key.
     - Live `/v1/models`, priced as free like Ollama.
   - **Cookbook.** `GET /api/cookbook` (admins) reads the hardware:
     - psutil for RAM and CPU;
     - `nvidia-smi --query-gpu … --format=csv`, `rocm-smi --json` and `sysctl hw.memsize`, each bounded to 2 s and skipped when missing;
     - in Docker, the overrides `MIZAN_COOKBOOK_RAM_GB` and `_VRAM_GB`.
   - **Fit engine:** llmfit's CLI when it is installed and gives JSON (the builder checks its flags). Otherwise MIZAN's own estimate:
     - weights = parameters × bits per quantisation;
     - plus a KV cache of 2 × layers × KV heads × head dimension × context × 2 bytes;
     - plus 10% headroom.
     - Over a pinned catalogue (llmfit's if its MIT data fits, credited in NOTICE).
   - **Output:** for each model, fits in VRAM, fits in RAM, or doesn't fit, with the `ollama pull` or `llama-server -hf` command shown. An admin's "Pull to Ollama" uses Ollama's own `/api/pull`, with progress. MIZAN starts no model servers itself.
   - **Frontend:** Settings → Developer → Models → Cookbook, and the three runtimes on the providers page.
   - **Tests:** canned `nvidia-smi` output, psutil patched, and fit-maths tables.
4. **M5b: Compare votes and a leaderboard** (branch `…-leaderboard`).
   - **Votes.** The blind vote sent with `POST /api/compare/{id}/reveal` (A–D or tie, before any label is shown) is stored in `compare_votes.db`: the owner's hash, the models, the winner and the time. No prompt or answer text.
   - **Ranking.** Bradley–Terry with ties (Davidson), fitted by MM with numpy, with bootstrap intervals. Per person, and server-wide for admins.
   - People can delete their own votes.
   - **Frontend:** vote buttons and a Leaderboard tab in `ComparePanel` (recharts interval plot).
5. **M6a: Writing (the Documents editor, under its own name)** (branch `…-writing`).
   - **Where it lives:** `/library/writing`, `backend/writing/`, `/api/writing*`, so nothing collides with invoice Documents.
   - **Storage.** Per owner in `private/<sha256(owner)>/writing.sqlite3`: title, TipTap JSON and Markdown, and versions (the last 50 kept).
   - **Editor.** TipTap 3.35 with `@tiptap/markdown`, lazy-loaded on its route, within the size budget.
   - **AI actions on a selection** (continue, rewrite, shorten, explain, cite):
     - each is one Lisan call, charged through Iqtisad, with the selection fenced as data;
     - the result is shown as a suggestion to accept or reject, never applied by the server;
     - Sidq runs on it, so a Quran or hadith quote is replaced by the source text;
     - "cite" asks Ahl al-Dhikr's sources, and the person's own `ilm` only for questions about the deen.
   - **Exports:** Markdown, and HTML sanitised with nh3.
   - **Deep research → document:** "Save as document" on a research answer, with its sources and Isnad grades.
   - **Docs:** `docs/writing.md`.
6. **M6b: Inbox** (branch `…-inbox`).
   - **Accounts.** Each person may add their own IMAP/SMTP accounts.
     - Credentials are sealed with `connectors.secrets.seal`.
     - TLS is required (993, or STARTTLS), and `net_guard` pins the host.
     - Reading uses stdlib `imaplib`, as Bab's `gateway/mail.py` does, read-only with `BODY.PEEK` and size bounds.
   - **Storage.** Per owner `inbox.sqlite3`, holding headers, a snippet, a triage label and a summary.
   - **Triage.** MIZAN's own Tamyiz classifier (act, reply, read later, ignore), learned from the person's moves; a summary is a Lisan call on request.
   - **Mail is outside data.** It is fenced by Amanah, can never start a tool, and never becomes training data.
   - **Replies.** A draft is written by Lisan and edited by the person. It is sent by SMTP only when they press Send, with a Sakk receipt, never automatically.
   - "Remind me" makes a Muraqabah reminder.
   - Deleting an account erases everything stored for it.
   - Gmail and Outlook go through their connector presets, or IMAP with an app password.
   - **Independent review** of the security parts.
7. **M6c: Calendar and personal tasks** (branch `…-calendar`).
   - **Sources.** A CalDAV account (caldav 3.7, credentials sealed) or an ICS URL (read-only, through `net_guard`), parsed with icalendar 7.3. Events are cached per owner.
   - **Personal to-dos.** Title, due date, notes and done, at `/automations/calendar`; `/automations/tasks` stays the agents' queue. A due reminder is a Muraqabah reminder.
   - **Agent tools:**
     - `calendar_read` (a read);
     - `calendar_add_event` and `todo_add`, which ask the person, as writes do;
     - a CalDAV write happens only after the person confirms.
   - **Display.** Prayer-time holds and Hijri dates (from `hijridate`) appear on the calendar.
   - **Calendar view:** chosen by the tech-selector rule when it is built. Candidates: FullCalendar (MIT core), Schedule-X, or a plain week/agenda view with date-fns. The pick is recorded with `forge decide`.

**Verification (every PR):**
- **MIZAN:**
  - ruff, and mypy run exactly as CI runs it;
  - targeted pytest in both data-dir modes;
  - frontend typecheck, lint, vitest, build and size;
  - `scripts/api_reference.py` for new routes;
  - `forge verify` PASS and `forge precommit`;
  - the generic-rule secret scan over the range;
  - an independent review of every part touching secrets, ownership, mail, copies of projects or outside text.
- **ForgeKit:** its full gate, plus macOS green on CI.
- **Done** means `merged: true` and main's CI green on the merge commit.

**Your steps, unchanged:**
- add `FORGE_LLM=1`, `FORGE_JEV_MEMORY=all` and the setup script to the cloud environment, from a computer;
- deploy production and upgrade the runner;
- optionally, add `timeout-minutes` to CI's Test job.

## R12 (7 Dec): M2a and M2b merged; finish M2c, then M3's gaps, then Odysseus

**Context.** Your standing instruction is "merge them when tests pass" (method `merge`, pinned to the head SHA, once CI is green and Codex is clean). Since the last plan:

- **mizan #50 (M2a)** merged as `f722683`: evaluations act for no one, the lite set, the harness fingerprint, Ibrah from use.
- **mizan #51** merged as `8cc8ea38`. It fixes a bug on main: a run's own `subtask` call was refused as a delegation cycle, so every sub-agent a run started failed, and so did every Deep research angle. The fix is `_SUBTASK_ENTRY` in `agents/base.py`.
- **mizan #52 (M2b)** merged as `7b5e931a`: rerunning a recorded run with no side effects (`agents/iada.py`), failure cohorts (`security/asnaf.py`) and the trace analyzer (`tadbir/tashkhis.py`).
  - All five findings of the independent review are fixed or documented.
  - CI's typecheck caught two type errors, which `659b779` fixed.
  - Main's full CI on the merge is green, including the Docker images and the browser sandbox.
- **M2c builder (agent `a717031504c4b645e`)** was stopped by the container restart, after waiting on a Context7 permission prompt about Base UI's Select. Its worktree is `/home/user/wt/mizan-profiles`, branch `ccr-7b6d230e-z77qst-profiles`, on top of main's M2a:
  - committed: `38e621f` harness profiles per model, and `39b42d8` a capability block of model-free gate checks;
  - uncommitted: the harness A/B (`backend/imtihan/ab.py`, `tests/test_imtihan_ab.py`, plus edits to `api/main.py`, `imtihan/__main__.py`, `agentic.py`, `games/play.py`, `runner.py`);
  - not yet written: its report, `scratchpad/m2c-report.md`.
- **ForgeKit #374 and #376 are unblocked (7 Dec, 07:47).**
  - #382 landed on master with a narrow gitleaks allowance for the tokenizer's pinned SHA-256 (`e8a3d13b`, "and nothing like it") and the standup test fix. #375 was closed as already on master.
  - Both PRs are now `dirty`: they conflict with master.
  - #374 (`forge traces analyze`, `harness replay --rerun`) is in worktree `/home/user/wt/forgekit-evals`.
  - #376 (rollout evals: pass@k/pass^k, a frozen lite set, `eval add-failure`, harness A/B through `ladder.js`, `jobs work --parallel`) is in `/home/user/wt/forgekit-rollouts`.
- **mizan Dependabot PRs #34–#49** (16) are open. They are not part of this plan unless you ask.

**Lesson (recorded for the next PRs).** Run mypy from the repo root exactly as CI does: `PYTHONPATH=backend:. mypy backend/`. Run from inside `backend/`, it reports a different, noisier list, and two real errors slipped past that way.

**Found 7 Dec, 08:28 (read-only, not fixed):** #374's head `9ced18b0` fails one check, "Install smoke (macos-latest)" (18 pass). Test 194 (`test/bench.test.js:236`, "bench hooks: work a chain detaches without a busy marker has ended when runHookBench returns") throws `kill EPERM` from `groupAlive` (`bench/hooks.mjs:186`). `groupAlive` treats only ESRCH as "gone" and rethrows anything else. On macOS, `kill(-pgid, 0)` can return EPERM for a group that still exists, for example one holding only a zombie. Likely fix, test-first: treat EPERM as "still there" and let the drain deadline end it, as POSIX intends; the SIGKILL path in `drainRun` needs the same handling. Auto-merge on #374 waits on this check.

**Steps:**
0. **ForgeKit #374, then #376** (yours to finish first, "ForgeKit first").
   - In each worktree: `git fetch origin master && git merge --no-edit FETCH_HEAD`, never a rebase. Expect conflicts in the `commands.js` imports, `layers.json`, `HARNESS.md` and the generated docs. Keep both sides, then run `node src/cli.js docs render`, and never edit between `forge:render` markers by hand.
   - Run `npm test && npx biome check && npm run typecheck && node src/cli.js docs check`, plus the generic-rule stand-in over the new commits. Push.
   - When green on every OS, mark it ready (this starts Codex). Fix any real finding test-first, then merge pinned to the head SHA.
   - Then merge master into #376 again after #374 lands, and finish it the same way.
   - After #374 merges, add `--parallel` to `harness --help` if #376 has not.
   - I resolve these merges myself while the M2c builder works: at most 2 agents at once.
1. **Finish M2c.**
   - Resume agent `a717031504c4b645e` with SendMessage. Tell it to learn Base UI's Select from the repo's own `frontend/src/components/ui/select.tsx` and its existing uses, not Context7, so no new permission prompt is needed.
   - It must finish the A/B: the same model under two harness profiles, paired with `core.adaptive.paired_e_value`, recorded with each run's harness fingerprint.
   - Tests first. It also runs the gates: ruff, mypy as CI runs it, targeted pytest (normal and `MIZAN_DATA_DIR=/proc/mizan-nope`), and the frontend typecheck, lint, vitest and size.
   - It commits, regenerates the API reference for new routes, and writes `m2c-report.md`.
2. **Review M2c independently**, from the diff and the spec only. The security parts:
   - profiles are admin-editable, digest-versioned, and recorded on runs;
   - a profile's tool allow or deny can only narrow what Izn, approvals and Amanah already allow, never widen it;
   - the capability block runs with no model and no side effects (an evaluation);
   - the A/B report never applies a profile by itself.
3. **Ship M2c.**
   - Fix what the review confirms, test-first.
   - Run `forge verify` (PASS, with `frontend/node_modules` linked to the main checkout's, excluded from git) and `forge precommit`, plus the gitleaks generic-rule stand-in over the range.
   - Push, open a draft PR from the template and subscribe. When green, mark it ready; when Codex is clean, merge it pinned.
4. **Then M3's gaps.**
   - Survey main first: steering (`agents/steering.py`), `mizan run` (`headless.py`) and per-model profiles (M2c) already exist.
   - Build only what is missing:
     - `subtask` structured returns (`{summary, findings, files}`), at most `MIZAN_SUBAGENTS_MAX` (3) running at once;
     - the same cap for `delegate_task`;
     - background coding jobs that may name a project and run on a fresh copy of it.
   - The same flow as M2c: builder, independent review, draft PR, merge.
5. **Then M5 and M6 (Odysseus)**, once the owner question below is answered.

**Verification:** `merged: true` from each merge call; main's CI green on each merge commit; and, for each PR, `forge verify` PASS, the targeted suites in both data-dir modes, mypy as CI runs it, and the frontend gates.

## R11 status at 07:54 UTC: F2a merged; F2b next

- **forgekit #342 (F2a) merged by auto-merge at 07:53 UTC.** CI was green on its final head, Codex was clean, and the subscription ended with the merge.

**Next steps:**
1. **Start F2b** in a new worktree from the latest master (ForgeKit v2.0.0 and later), on branch `ccr-7b6d230e-z77qst-evals`. The builder surveys master first, item by item with file:line, and builds only what is missing, tests first:
   - `forge traces analyze`: keep compact per-session summaries; cluster failure signals (tool errors, repeated edits, Stop-gate blocks, corrections); optionally fan out read-only workers; propose rules and lessons for a person to accept, never applied by itself;
   - `forge harness replay --rerun`: serve a run's recorded tool outputs to the current harness with no side effects, and compare the outcomes;
   - the rollout eval runner: repeats, a frozen `lite` set, `forge eval add-failure <run>`, and a harness A/B compared through `ladder.js`;
   - `forge jobs work --parallel N`, each job in its own git worktree and branch.

   If one PR would be too large, split it into F2b (traces and replay) and F2c (evals and parallel jobs).
2. **Then:** an independent review of the security parts (replay must have no side effects; worktree jobs must stay inside the repo), a draft PR, and a merge when CI is green and Codex is clean.
3. **Mizan #26** is still open; the M2/M3 gaps wait for it. Then the Odysseus features (M5, M6).

## R11 status at 07:46 UTC: #342 waits only on CI for its new head

- **Codex's security review of `c66b082` completed at 07:44 with no findings.**
- **At 07:44 you merged master again, now with ForgeKit v2.0.0 (#340); the head is `50b68cff`.**
  - The release folded the other `changelog.d` fragments into CHANGELOG.md. This PR's own fragment stays and goes into the next release.
  - On `c66b082`, 18 checks passed and Windows was still running. CI is re-running on `50b68cff`.
  - Auto-merge (method `merge`) is on, so GitHub merges once the required checks pass. Nothing for me to do unless a check fails.
- GitHub's built-in MCP tools are retired for this session, so I use `gh api` REST from here on. PR events still arrive through the subscription.

## R11 status at 07:38 UTC: you marked #342 ready and turned on auto-merge

- **At 07:36 you merged master into #342** (head `c66b082`), marked it ready and turned on auto-merge (method `merge`). GitHub merges it once the required checks pass.
- **Codex's security review is running on `c66b082`.**

**Next steps:**
1. **Watch #342 only.** No manual merge, since auto-merge does it.
   - A red check on `c66b082` gets a root-cause fix pushed to the branch.
   - A real Codex finding gets a fix with a test first; a security finding stays open for you to decide.
   - When it merges: unsubscribe and cancel any pending check-in.
2. **Then F2b**, in a new worktree from the latest master (`ccr-7b6d230e-z77qst-evals`):
   - `forge traces analyze`;
   - `forge harness replay --rerun`;
   - the rollout eval runner: repeats, a `lite` set, `forge eval add-failure`, harness A/B through `ladder.js`;
   - `forge jobs work --parallel N`.

   It goes the same way as F2a: a builder that surveys master first (it has moved: #341, #343), tests first, an independent review, a draft PR, and a merge when green with Codex clean.
3. #26 is still open; the M2/M3 gaps wait for it.

## R11 status at 06:07 UTC: forgekit #342 is green; mark ready

- The Windows fix is pushed as `9a2e27c9`: the test now imports the matcher by `file://` URL. **All 19 checks on #342 pass on `9a2e27c9`**, including Test (Windows / Git Bash), Node 22, Node 24, both install smokes and the secret scan.

**Next steps:**
1. Mark #342 ready, which starts Codex's security review. When Codex is complete with no unresolved findings and no open threads, merge with method `merge`, pinned to the head SHA. Then unsubscribe and cancel the 06:34 check-in (`trig_016RjwXyCNp1eQh4xuMm88DH`).
2. Then F2b in a new worktree from the latest master (`ccr-7b6d230e-z77qst-evals`):
   - `forge traces analyze`: per-session summaries are kept, failure signals are clustered, and it proposes rules and lessons for a person to accept;
   - `forge harness replay --rerun`: recorded tool outputs are served to the current harness, with no side effects;
   - the rollout eval runner: repeats, a `lite` set, `forge eval add-failure`, and a harness A/B through `ladder.js`;
   - `forge jobs work --parallel N`, each job in its own git worktree.

   As with F2a: a builder that surveys first, tests first, an independent review, a draft PR, and a merge when green with Codex clean.
3. #26 is still open; the M2/M3 gaps wait for it.

## R11 (30 Nov, 05:52 UTC): forgekit #342 (F2a) fails on Windows; fix the test

**State.**
- **Mizan #27, #28 and #29 are merged**, and main's CI is green on each merge (#29's: run 46357171299).
- **Your choice (05:05):** ForgeKit first, then the gaps #26 leaves, then Odysseus.
- **F2a is pushed as forgekit #342** (draft, head `eaf6e4b8`): budget notes for every budget, effort per step, and per-model profiles.
  - The independent review's ReDoS is fixed.
  - Locally: 3593 pass / 0 fail.

**The failure.** "Test (Windows / Git Bash)" fails one test: my new `test/harness_profiles.test.js:569` "a model-id pattern matches in linear time".
- The test passes `fileURLToPath(new URL("../src/harness_config.js", import.meta.url))`, an OS path, into `import()` in a child process.
- On Windows that path is `D:\…`, and Node refuses it with `ERR_UNSUPPORTED_ESM_URL_SCHEME` ("absolute paths must be valid file:// URLs").
- It is the test's own bug. The matcher is not involved; the other 3,490 tests pass there.

**Fix.**
1. In `/home/user/wt/forgekit-loop/test/harness_profiles.test.js`, use `new URL("../src/harness_config.js", import.meta.url).href` (a `file://` URL, valid on every OS) and drop the now-unused `fileURLToPath` import.
2. Run that test file, biome on it and typecheck. Commit `test(harness): import the matcher by file URL so the child process loads it on Windows` with the trailers, and push.
3. When CI is green on every OS, mark #342 ready (this starts Codex), fix any real finding, and merge pinned to the head SHA. Then start F2b (traces analyze, replay `--rerun`, the eval runner, parallel jobs) with a builder and an independent review.
4. #26 is still open (checked 05:40), so the M2/M3 gaps wait.

## R10 status at 19:12 UTC: #29 can be merged

- **#29 is ready to merge.**
  - CI is green on head `be1f7a5`.
  - Codex's security review completed at 19:11 with no findings.
  - There are no review threads, and the head has not moved.
- **Main's full CI on the #28 merge (`8ad02c5`, run 46297498591) passed.**

**Next steps:**
1. Merge #29 with method `merge`, pinned to `be1f7a5bc822d23a5578321baebc1ab86f81b918`.
   - Unsubscribe.
   - Cancel the 19:57 check-in (`trig_01GZLMBY5HwMs7TBqr7DRUH7`), because nothing else waits on it.
2. Confirm main's CI on the #29 merge commit. If it goes red, fix the root cause on a new branch with a PR.
3. **Then R9's remaining PRs, one builder at a time:** M2, M3, F2, M5, M6.
   - Check other-session PR #26 for overlap first.
   - Each PR: a builder, an independent review of the security parts, a draft PR, and a merge when green with Codex clean.

## R10 status at 19:00 UTC: #28 merged; #29 green, ready to mark

**Done:**
- **#28 merged at 18:51** (`8ad02c5`).
- **Main's CI:** passed on the #27 merge (`cd7c4ca`). On `8ad02c5`, Docs, Security and Scorecard pass and the CI run is still going.
- **#29:** main merged in as `be1f7a5`.
  - The only conflict was CHANGELOG, and both sides were kept. The API reference is unchanged (335 routes).
  - Ruff is clean, and `sync_gemini_skills.py --check` matches all 10 files.
  - 863 targeted tests from all three PRs pass, normally and with `/proc/mizan-nope`.
  - No secret-rule hits.
  - **CI on `be1f7a5`: every check passes or is skipped by the plan.**

**Next steps:**
1. Mark #29 ready, which starts Codex's security review. When Codex is clean with no open threads, merge with method `merge`, pinned to the head SHA, then unsubscribe.
2. Confirm main's CI run on `8ad02c5` (run 46297498591) and on #29's merge finish green. If one goes red, find the root cause and fix it on a new branch with a PR.
3. **Then R9's remaining PRs, one builder at a time:** M2 (evals and traces), M3 (steering, subagents, background jobs, profiles), F2 (ForgeKit's own loop and evals), M5, M6.
   - Check other-session PR #26 for overlap before M3.
   - Each PR: a builder, an independent review of the security parts, a draft PR, and a merge when green with Codex clean.
4. **Safety net:** re-arm one check-in while #29 waits on Codex.

## R10 status at 18:50 UTC: #28 can be merged; #29 next

**Done since 17:55:**
- **#27 merged at 18:28** (`cd7c4ca`). The rewritten branch `159ccd3` passed every check, the secret scan included. Codex's security review was clean, with no review threads.
- **#28:** main merged in as `c9cb2d5`.
  - The only conflict was CHANGELOG, and both sides were kept. The regenerated API reference did not change (335 routes).
  - Ruff is clean. The 582 targeted tests from both PRs pass, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`.
  - **mypy in this container:** since the restart it reports the same 43 errors on main's own tree, and CI's typecheck passes there. The merged tree's error list is identical, so the merge adds none.
  - CI is green on `c9cb2d5`, including CodeQL's "Analyze (actions)", which had been stuck. Marked ready at 18:37.
  - **Codex's security review completed at 18:48 with no findings, and there are no review threads.** The head is still `c9cb2d5`.
- **#29 (M4)** is pushed as a draft (`9697741` + `6fad200`), and CI is green on `6fad200`.
  - The independent review said ALLOW. The gaps it reproduced in the downloaded-script check are closed in `6fad200`.
  - 3791 passed / 119 skipped. A fuzz of 20,000 random command strings raised nothing. Both commits pass the secret scan.

**Next steps:**
1. **Merge #28:** method `merge`, pinned to `c9cb2d5476fed54f215ac92004b2ed11e6b3fcf5`, then unsubscribe.
2. **#29.**
   - Merge the new main into `ccr-7b6d230e-z77qst-gemini`. Expect conflicts in CHANGELOG, CLAUDE.md, `runtime_settings.py`, `providers.py`, `agents/base.py` and the docs; keep both sides, and regenerate the API reference.
   - Run ruff and the targeted suites (Wara', agent skills, runtime settings, personal agents, the tool catalog, approvals, harness, automation), normally and with `/proc/mizan-nope`, plus `scripts/sync_gemini_skills.py --check`.
   - Push. When green, mark ready (this starts Codex), fix any real finding, and merge pinned to the head SHA.
3. **Main's CI** after each merge: confirm the push run on main is green. If it goes red, fix the root cause on a new branch with a PR.
4. **Then R9's remaining PRs, one builder at a time:** M2, M3, F2, M5, M6. Before M3, check other-session PR #26 for overlap.
5. **Safety net:** the 19:02 check-in stays; re-arm while anything waits on CI or Codex.

## R10 status at 17:55 UTC, and the next steps

**Done:**
- **ForgeKit #323 and #324:** both merged (#323 at 17:00 as `723d49f`, #324 at 17:11), and I unsubscribed from both. My redundant ESLint change was dropped.
- **Mizan #28:** the re-run is green. The one exception is CodeQL's "Analyze (actions)", a stale failure from the runner block that GitHub refuses to re-run (403 "cannot be retried"). It runs again on #28's next push.
- **Mizan #27:** the re-run's secret scan failed for real. Gitleaks' generic key rule matched two lines in `tests/test_automation_security.py`:
  - a fake signing value assigned to a name ending in "secret";
  - a constant named SECRET passed with an owner id.

  Both are fake test values.
  - Fixed locally in `159ccd3`, an amend of `2c86d51`: the constants are now `SIGNING`, `OTHER_SIGNING` and `GITHUB_SIGNING`, with no key word in them.
  - 38/38 tests pass, and ruff is clean.
  - A copy of the rule, which first reproduced CI's two hits, finds 0 in the new range.
  - **You approved the force push (17:55).**
- **M4:** committed locally as `9697741`.
  - 36 files: the four Gemini skills at `c4d0c62`, byte-identical, with the lock and `scripts/sync_gemini_skills.py`; plus the `gemini` provider and the sealed `GEMINI_API_KEY`.
  - Wara' asks about `curl … | bash` in every mode and holds it when unattended. The brief asked for this. It adds 163 lines and removes 0, so it can only turn an allow into an ask.
  - Builder's checks: full suite 3739 passed / 119 skipped; mypy clean over 304 backend files; REUSE compliant; frontend typecheck, lint and 96 tests pass.
  - My scans of the commit: no generic-rule hit, no token pattern.

**Next steps:**
1. **#27.**
   - Run `git push --force-with-lease=ccr-7b6d230e-z77qst-webhooks:2c86d51 origin ccr-7b6d230e-z77qst-webhooks` (pushes `159ccd3`).
   - Add one line under my earlier #27 comment saying the branch was rewritten so no commit holds the fake values.
   - When CI is green, mark it ready (this starts Codex's security review). Fix any real finding, then merge with method `merge`, pinned to the head SHA.
2. **#28.** After #27 merges, merge main into #28.
   - Keep both sides of each conflict: CHANGELOG, CLAUDE.md, `runtime_settings.py`, `main.py`, and the API reference regenerated with `scripts/api_reference.py`.
   - Rerun the targeted tests, also with `MIZAN_DATA_DIR=/proc/mizan-nope`. Push; this re-runs CodeQL.
   - Mark it ready, wait for green and Codex clean, then merge pinned.
3. **M4.**
   - Start an independent review of `9697741`'s security parts:
     - the sync script's fetch (no checkout, links refused);
     - the Wara' `fetched_script` parser and the `_doubt` wiring in `agents/base.py`;
     - the Gemini key handling;
     - the provider default-model rule;
     - Amanah's pinned findings.
   - Fix what it confirms. Push `ccr-7b6d230e-z77qst-gemini` (Mizan), open a draft PR from the template and subscribe.
   - It merges after #28, with main merged in.
4. **Then R9's remaining PRs, one builder at a time:** M2, M3, F2, M5, M6. Before M3, check #26 for overlap.
5. **Safety net:** the 17:58 check-in (`trig_0181Gv57mAcrs5EHJYyPpv39`) stays. After it fires, re-arm one about 50 minutes after the last activity while anything waits on CI.

## R10 (29 Nov, 17:00 UTC): Actions works again; finish and merge what is open

**What changed while I was paused (all checked read-only):**
- **GitHub Actions runs jobs again.** Real runs started around 15:54 UTC.
- **ForgeKit #323 (hooks) and #324 (skill packs) can be merged.** For each: ready for review, `mergeable_state: clean`, and all 18 checks pass on the current head.
  - #323 is at `3ff34da`, #324 at `9ab7976`.
  - You merged master into both at 16:03 and 16:18 (ForgeKit v1.30.0 was released in between).
- **Another Claude session pushed the fixes:**
  - `3ff34da` on #323 trusts only strict-JSON ESLint configs, which answers Codex's P1 finding; that thread is resolved. It also compares real paths, for macOS.
  - `9ab7976` on #324 builds the case-collision test fixture in git's index, for macOS and Windows.
  - Codex's security review of #324 finished with no findings.
- **My uncommitted ESLint fix in `/home/user/wt/forgekit-hooks` is redundant.** I checked the one gap I thought `3ff34da` left (a `"<<"` key in a legacy `.eslintrc`) against the real js-yaml. Quoted keys are never merge keys, so the gap is not real. I will drop my change rather than push it.
- **Mizan #27 (webhooks) and #28 (loop harness)** are still drafts. Their failed checks are from the time no runner was available and have not been re-run.
- **Mizan #26**, another session's port of the "Harness Engineering" security layer (141 files), is open and unmerged. It overlaps #27, #28 and the planned M3. I won't touch it.
- **M4 (Gemini skills and provider in Mizan):** the builder hit the 5-hour limit, which reset at 16:50. Its work in `/home/user/wt/mizan-gemini` is uncommitted and unreviewed, and touches 11 files plus the vendored skills.
  - It also changed `backend/security/wara.py` and `tests/test_wara.py`, which the brief did not ask for. These get a close review.

**Steps** (your standing instruction: merge when the tests pass and Codex is clean):
1. **Clean the ForgeKit worktrees.**
   - In `/home/user/wt/forgekit-hooks`, discard my uncommitted change (5 files) and the `node_modules` link.
   - Fast-forward both worktrees to their remote heads (`git fetch origin <branch> && git merge --ff-only FETCH_HEAD`).
2. **Merge ForgeKit #323, then #324.**
   - Fetch each PR again first. If another session has pushed since, check CI and Codex on the new head before merging.
   - Merge with method `merge`, pinned to the head SHA.
   - If #324 is no longer clean after #323 merges, merge master into it (never a rebase), wait for green, then merge.
   - Confirm master's CI, then unsubscribe from both.
3. **Mizan #27, then #28.**
   - Re-run the failed jobs once each.
   - A real failure gets a root-cause fix with a test.
   - When green: mark ready (this starts Codex's security review), fix any real finding, and merge pinned to the head SHA.
   - After #27 merges, merge main into #28. Keep both sides of each conflict, regenerate the API reference with `scripts/api_reference.py`, and rerun the targeted tests, also with `MIZAN_DATA_DIR=/proc/mizan-nope`. Push, wait for green, merge.
   - If #26 merges first, both get main merged in the same way.
4. **Finish M4.**
   - Resume the builder (agent `a65e9e2cf909f6d12`) and ask it to say why it changed Wara'.
   - Then an independent review of the security parts:
     - the vendored skills' pinned SHAs and hashes;
     - `curl | bash` asking in every mode;
     - `GEMINI_API_KEY` sealed and never logged;
     - the Wara' change must not loosen any check.
   - Fix what it confirms, scan for secret literals, commit, push `ccr-7b6d230e-z77qst-gemini` (Mizan), open a draft PR and subscribe.
5. **Then the rest of R9, one builder at a time, at most 2 agents at once:** M2, M3, F2, M5, M6.
   - Before M3, I check #26 for overlap (steering, the shell floor) so nothing is built twice.
   - M3 drops `mizan run` if #26 or another PR already adds it.
6. **Safety net:** one check-in about 50 minutes after the last activity while PRs wait on CI.

**Verification:** `merged: true` from each merge call; the base branch's CI green on each merge commit; for M4, ruff, mypy, the targeted pytest (both data-dir modes), the frontend gates and `scripts/sync_gemini_skills.py --check`.

## R9 (29 Nov): harness engineering, Gemini skills and Odysseus concepts

**Context.** You asked for three things (29 Nov):

1. **Harness engineering in both repos.** The two sources:
   - Decoding AI, "Harness Engineering Roadmap: Claude Code From First Principles" (Paul Iusztin, 3 Nov 2026; 8 steps: design the harness, loop and tools, sandbox, 4 context techniques, subagents, headless, custom benchmarks, replaying failed runs).
   - LangChain, "Improving Deep Agents with harness engineering" (Vivek Trivedy, 17 Feb 2026). With the model fixed at gpt-5.2-codex, harness changes alone moved Terminal Bench 2.0 from 52.8% to 66.5% ("outside the top 30 → top 5"). The changes:
     - a trace analyzer skill;
     - build/verify guidance in the system prompt;
     - `PreCompletionChecklistMiddleware`, `LocalContextMiddleware` and `LoopDetectionMiddleware` (per-file edit counts → "consider reconsidering your approach");
     - time-budget warnings;
     - the reasoning sandwich (xhigh → high → xhigh). On its own this scored 66.5%, against 63.6% for high only and 53.9% for xhigh only.
   - Also from LangChain: per-model harness profiles (Deep Agents 0.6), and eval practice of several runs per task, a frozen lite set and a capability suite ("How we benchmark", 23 Jul 2026).
2. **Google's gemini-skills in both repos.** github.com/google-gemini/gemini-skills: Apache-2.0, 4.9k stars, last commit 18 Nov 2026 (`c4d0c62`), **no release tags**, so it is pinned by commit SHA.
   - Four SKILL.md skills: `gemini-api-dev`, `gemini-api-cli`, `gemini-live-api-dev`, `gemini-omni-flash-api`. Only the last has scripts: Python, needing `GEMINI_API_KEY`, calling Google, plus ffmpeg.
   - `gemini-api-cli` installs by `curl … | bash` from another repo on an unpinned branch, which MIZAN will not run.
3. **Odysseus concepts in MIZAN.** The page that came back was github.com/**odysseus-dev**/odysseus (AGPL-3.0-or-later, the same licence as MIZAN; 2,913 commits, active today), not the `pewdiepie-archdaemon` link from the post. I treat odysseus-dev as the real repo and will confirm the owner before reading any code.

**What the code already has** (three read-only surveys; pointers are in the PRs below).
- **MIZAN has most building blocks:**
  - Tawbah loop detection (3 identical *failures*, not edits);
  - Tadbir's checks after the hand-off, plus one repair turn;
  - step budget 100 and run timeout 1800 s, as hard stops;
  - `REASONING_EFFORT` per call (only ever `low`);
  - compaction (history at 50% of the window; in-run excerpts at 60%; Anthropic server compaction);
  - `delegate_task` (no cap, `result[:2000]`) and Majlis;
  - Imtihan: binary verdicts, `repeats` ≤ 3, 10 agentic tasks judged on final state, one injected fault;
  - Ibrah regression tasks, written by hand only;
  - debug-mode spans;
  - from Odysseus's list: deep research (`api/modes.py`: planner → workers → aggregator → verifier, $0.50 cap), blind compare of up to 4 models (`/api/compare`, A–D labels, a judge), notebooks, Daftar notes, watchers and schedules, Ollama, Bab mail (MIZAN's own mailbox).
- **ForgeKit splits in two:** (A) hooks inside the host agents and (B) its own `forge harness run` loop. (B) has budget warnings (one, at 70%), stuck detection, checkpoints and step routing. (A) lacks most of them.

**Bugs the surveys found, fixed in these PRs:**
- **ForgeKit:** `doom-loop.sh` warns on stderr with exit 0, so the model never sees it. Its test checks only the stderr text.
- **MIZAN:**
  - a webhook's `secret` is stored but never verified;
  - Qadr jobs and triggers are memory-only, store no owner, and run as the first admin;
  - `providers.py:513` lets a per-call effort skip the per-model clamp;
  - Imtihan writes Sakk receipts under the admin;
  - the games' memory ignores the stateless binding, which biases pass^k.

**Decisions, with my recommendation as the default.** Change any of them when you approve.
- **D1. Gemini skills in MIZAN: bundled.** Vendored at pinned `c4d0c62` with the Apache-2.0 licence and a REUSE entry, refreshed by a script after review. `gemini-api-cli`'s `curl | bash` line is rewritten to a pinned install note.
- **D2. Gemini as a MIZAN provider: yes.** OpenAI-compatible endpoint, sealed `GEMINI_API_KEY`, live model list.
- **D3. Full run traces:** only for AGI-test runs and admins' own chats with debug mode on. Everyone else keeps Sakk digests only, as today.
- **D4. The new loop checks: on, nudges only.** Each can be switched off. The only thing that blocks is ForgeKit's existing once-per-session Stop gate. Each is measured on the AGI test or ForgeKit's bench.
- **D5. Odysseus: concepts rebuilt the MIZAN way.** It uses its own patterns, Amanah, consent, Sakk and Mahw. Its code may be adapted where that helps (AGPL to AGPL, with attribution in NOTICE).
- **D6. Inbox: your own mailbox over IMAP/SMTP.** Read-only triage; a reply is only drafted and is sent only when you press Send (Sakk receipt, never automatic). Gmail and Outlook go through their MCP connector presets, not new API code.
- **D7. Editor: TipTap 3.**
  - TipTap: MIT, 3.35.1, 27 Nov 2026.
  - Rejected: Lexical (MIT, still 0.53 and pre-1.0) and BlockNote (MPL-2.0, 0.57).
  - It is lazy-loaded on its route, within the size budget.
- **D8. Calendar:** `caldav` 3.7.0 + `icalendar` 7.3.2. Hardware detection: `psutil` 7.2.2 + `nvidia-smi`/`rocm-smi`/`sysctl`. Licences and health are re-checked when each is added.
- **Merging:** each PR as in R8: a builder agent, independent review of the security parts, a draft PR, merged when CI is green and Codex is clean (merge method `merge`).

### MIZAN PRs (in order)

**M0. Security fixes first** (small; branch `…-webhooks`).
- `automation/triggers.py`/`webhooks.py`: verify HMAC-SHA256 of the raw body against the stored secret, in constant time, with a timestamp tolerance. A trigger with a secret refuses an unsigned call.
- Qadr jobs and triggers are stored per owner in `automation.db` and survive a restart. They run as their owner (`_unattended_principal(owner)`), never as the first admin.
- First tests for qadr, triggers and webhooks.

**M1. The harness in the loop** (LangChain's changes; `agents/base.py` `_agentic_loop` 1537-1938). Each item has a runtime setting, default on.
1. **PreCompletion** (`MIZAN_PRECOMPLETION`).
   - In the final-answer slot (1872-1897, beside the capability nudge), once per run, when the run used a write or execute tool: retract the draft (`_RETRACT_MARKER`).
   - Then ask one question: "Before finishing: re-read the request, list each requirement, check each against what the tools actually returned (run the project's tests with `workspace_verify` if you changed code, and read the full output), fix what falls short, then answer."
   - A read-only or conversational run is never asked.
2. **Per-file loop nudge** (`MIZAN_EDIT_LOOP`, N=4, matching ForgeKit).
   - Extend `core/tawbah.py` with successful `workspace_edit`/`workspace_write` counts per path.
   - The 4th edit's result carries "You have edited `<path>` 4 times … consider reconsidering your approach: re-read the error and the spec before editing again."
3. **Budget warnings.** Before the model call (1593-1600), add user-message notes at 50%, 75% and 90% of the step budget and of `MIZAN_CHAT_RUN_SECONDS` ("N steps / M min left: finish the required work and verify"). The run now learns its deadline.
4. **Reasoning sandwich** (`MIZAN_EFFORT_SANDWICH`).
   - First call and the PreCompletion call: `high`, one step above the base effort, clamped per model. Middle tool turns: the base effort.
   - Set through `REASONING_EFFORT`. Fix the clamp bypass at `providers.py:513`.
5. **Build-verify guidance** for runs bound to a workspace or `_workspace_only`: Plan & Discover → Build (write tests if none) → Verify (run tests, read the full output, compare to the request, not your own code) → Fix. Also: "your work is checked by tests; use the paths named exactly; cover edge cases."
6. **LocalContext.** At the start of a workspace run, one fenced data block holds:
   - the tree to depth 2 (capped);
   - manifests;
   - the detected test command (`workspace/forgekit.py` MANIFESTS);
   - the sandbox's installed tools (probed once per session, cached).

   Add `activate_skill` to `WORKSPACE_AGENT_TOOLS`.
7. **Diagnostics after an edit** (`MIZAN_EDIT_DIAGNOSTICS`). `workspace_edit`/`write` return `diagnostics`, the LSP-like step: in the sandbox, `ruff check` for `.py`, `tsc --noEmit` when a tsconfig exists, `node --check` for `.js`. Bounded to 10 s, and skipped when the tool is missing.
8. **Tool-result offload.** Compaction keeps the full result, run-scoped, with a `ref`. A new read-only `read_result(ref)` tool brings it back. Not pinned into ordinary chats.

Tests:
- extend `test_chat_reliability.py`, `test_tawbah_loop.py`, `test_reasoning_budget.py`, `test_context_engine.py`, `test_tadbir.py` (hand-off) and `test_workspace_coding_tools.py`;
- `test_dynamic_tool_catalog.py` must still pass: an ordinary chat sends only `mizan_discover_tools`.

**M2. Evaluation and traces** (Decoding AI steps 7-8, LangChain's trace analyzer).
1. **Traces** (D3). For AGI-test runs and admins' debug chats, keep the request, every tool call with params and results (bounded, Satr-covered), the model responses and the answer, plus an outcome label. Stored per owner in `private/<sha>/traces.db`, the last 200 and 30 days, erased by Mahw.
   - Every agent-loop tool call gets an `execute_tool` span, which fixes Muqabala undercounting.
2. **Replay a failed run without side effects.** `POST /api/imtihan/replay`: serve each recorded tool result from the trace through the fixture hook in `_execute_tool_checked` (no real call; no Sakk receipt or Athar note while replaying), using the current harness. Report the new outcome next to the old one.
3. **Failure cohorts and the trace analyzer.**
   - Cluster failed rows deterministically, by failure kind, tool, error class and Fahm family.
   - An admin may run the analyzer: parallel error-analysis workers, cap 2, one per cohort, read the traces and return proposed harness changes. Report only; nothing is applied by itself.
4. **Benchmarks.**
   - a frozen `lite` set (task ids + hash, about 30 tasks);
   - a `capability` block of model-free checks of the harness (gates, faults, approvals);
   - `repeats` up to 5, with pass@k;
   - each run records its harness fingerprint: settings, orchestration mode, commit and task-file hash;
   - **harness A/B:** the same model under two harness profiles, compared with `paired_e_value`;
   - new fault types: slow, partial, corrupt.
5. **Ibrah from use.** A failed answer (Islah complaint, Sidq correction or failed check) offers "Add to regression suite" to admins, written to the gitignored `ibrah.jsonl`.
6. **Fixes:** no Sakk receipts during Imtihan; the games' memory honours the stateless binding.

**M3. Steering, subagents, headless, profiles.**
1. **Steering queue.** `POST /api/chat/{id}/steer`, owner- and chat-checked. It is used while a run is active, instead of the 409.
   - The loop adds "[You added while MIZAN worked]: …" before its next model call, never between a `tool_use` and its result.
   - The composer sends a steer while streaming.
2. **`spawn_agent`.** A child with its own model loop and fresh context. The tools are scoped (read-only by default, or the parent's project), at most 3 run at once (`MIZAN_SUBAGENTS_MAX`), and each returns `{summary, findings, files}`.
   - `delegate_task` gets the same cap.
3. **Background coding jobs.** A queued or scheduled job may name a project; with "fresh copy" it runs on a new copy of it. Several jobs run in parallel, each in its own project.
   - `mizan run "<task>" [--project]` gives a headless CLI.
4. **Harness profiles per model.** A registry keyed by model id (pattern match), with a prompt addendum, tool allow/deny, M1 toggles and sandwich levels. Admin-editable, digest-versioned, recorded on runs.

**M4. Gemini (D1 + D2).**
- Vendor the 4 skills into `agent_skills/library/gemini-*` at `c4d0c62`, with `scripts/sync_gemini_skills.py --check` (pinned SHA + SHA-256 per file).
- Add NOTICE/REUSE/LICENSES entries.
- Amanah-scan them in a test.
- The omni scripts run only in the sandbox; the egress allowlist needs `generativelanguage.googleapis.com`.
- Add the `gemini` provider to `providers.COMPATIBLE_ENDPOINTS`, with a live model list, the picker and Iqtisad prices via OpenRouter.

**M5. Odysseus I: models and research.**
1. **Local runtimes** as named OpenAI-compatible providers: `llamacpp`, `vllm`, `lmstudio`, each with a base-URL setting and live `/v1/models`.
2. **Cookbook.** `GET /api/cookbook` detects RAM, VRAM and GPU (psutil + vendor tools; inside Docker, through settings) and recommends which models fit: parameters × quantisation bytes + KV cache + headroom. It shows an Ollama pull or llama.cpp command per fit.
3. **Compare → leaderboard.** Store the person's blind vote per `/api/compare` round (A/B/tie, revealed only after the vote). A Bradley–Terry ranking with intervals, per person and server-wide for admins.
4. **Deep research → report.** The run's report is saved as a Document (M6) with its sources and Isnad grades.

**M6. Odysseus II: writing and the day.**
1. **Documents.** A writing-first TipTap editor (D7) at `/library/documents`, stored per owner, with versions.
   - AI actions on the selection: continue, rewrite, shorten, explain, cite. Each is a Lisan call, shown as a diff to accept.
   - Quran and hadith text is always inserted from the source, never written by the model.
2. **Inbox** (D6).
   - Connect your own IMAP/SMTP; the credentials are sealed like connector secrets.
   - Each message is triaged by MIZAN's own Tamyiz/Qasd (action, reply, read later, ignore; learned from your moves), with summaries.
   - "Remind me" becomes a watcher.
   - Reply **drafts** are sent only by you.
   - Mail text is outside data (Amanah-fenced); Mahw and consent apply.
3. **Calendar and tasks.** A CalDAV account or ICS URL (read, plus writes you confirm), and personal tasks with due dates, under `/automations`.
   - Agents read your day through tools; a change asks you.
   - Prayer-time holds (Muraqabah) appear on the calendar.

### ForgeKit PRs (in order)

**F1. Hooks: LangChain's changes for every host.**
1. **Loop.** Fix `doom-loop.sh` to emit `additionalContext` JSON, as `cost-budget.sh emit()` does.
   - Count edits per file from `.forge/sessions/<sid>.jsonl` and nudge on the 4th, with the LangChain text.
   - The test checks that the model can see the nudge.
2. **Stop gate: spec check.** When code changed, the once-per-session block adds the session's first request and goal, and asks for a check against them (list the requirements, run the tests, read the full output).
3. **LocalContext at SessionStart.** Inject `detectStack` (languages, package managers, test runner, verify command), a 2-level directory map and tool versions (`--version`, 2 s each), within the 12 KB SessionStart cap.
4. **PreCompact.** A new event for Claude Code (and Gemini's PreCompress) writes a snapshot to `.forge/state.md` before compaction: goal, edited files, last failing check, decisions. SessionStart (`compact`) already re-injects it.
5. **Diagnostics after an edit.** `format-on-edit.sh` keeps the output of ruff, biome/eslint and `tsc --noEmit` for the edited file and returns it as context.
6. **Rules.** In `source/rules.json`: Plan & Discover → Build → Verify → Fix, "read the full output", "compare to the spec, not your own code".
7. **Budget.** Optional `FORGE_SESSION_MINUTES` and turn budget, with warnings at 50%, 75% and 90% (PostToolUse).
8. **Steering.** `forge steer "<text>"` queues text, which the next PreToolUse/PostToolUse injects (reusing `hook_evidence.js` queueQuery/takeQuery).

**F2. Own loop and evals.**
- `harness_loop.js`: warnings at 50/75/90%; effort per step (plan, checkpoint and verify `high`, code at the base; `reasoning_effort` for OpenAI-compatible routes); per-model profiles in `harness_config.js`.
- **`forge traces analyze`.** Compact per-session summaries are kept, not deleted at Stop. It reads Claude Code transcripts plus those summaries, clusters failure signals (tool errors, repeated edits, Stop-gate blocks, corrections), and can fan out read-only `forge team` workers. It proposes rules and lessons for a human to accept.
- **`forge harness replay --rerun`** serves the recorded tool outputs to the current harness, with no side effects, and compares the outcomes.
- **`rollout_eval`** runner: repeats, a `lite` set, `forge eval add-failure <run>`, and a `harness` purpose compared with `ladder.js`.
- **`forge jobs work --parallel N`**, each job in its own git worktree and branch.

**F3. Skill packs.**
- `forge skills add <owner/repo>[@sha] [--skill name]` fetches with git, at a pinned commit.
- It runs the existing skill-gate (`forge scan`) on each skill and installs into each host's skills folder (`.claude/skills`, `.agents/skills`).
- It writes `.forge/skills.lock.json` (repo, sha, SHA-256 per file, licence); `update` and `remove` go with it.
- A curated `gemini` entry points at `google-gemini/gemini-skills@c4d0c62`.
- Docs name `npx skills add` (Vercel) and `ctx7 skills install` as alternatives. The ForgeKit way adds the pin, the scan and installing for every host.
- Zero runtime dependencies.

### Verification (every PR)
- **MIZAN:**
  - ruff, mypy, targeted pytest, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`;
  - frontend typecheck, lint, the colour ratchet, vitest, build and size;
  - `scripts/api_reference.py` for new routes;
  - an independent review of the security parts (M0, M2 traces, M3 steering and subagents, M6 inbox).
- **ForgeKit:** `npm test && npx biome check && npm run typecheck && node src/cli.js docs check`, `node src/cli.js docs render`, and `changelog.d/<branch>.md`.
- **Measured, not assumed:**
  - M1 and F1 are run on the AGI test's lite set and agentic block, and on ForgeKit's bench, before and after.
  - The report says which change helped, with paired e-values.
  - A check that does not help stays on only as a nudge (D4), and the report says so.

## R8 done (21:00 UTC): all four PRs merged, main green

- #25 was merged at 20:46 (`5fd3ccc`). Main's CI run 46188178142 on that commit passed every job:
  - plan and workflow guard;
  - lint;
  - typecheck;
  - Test (Python 3.13);
  - frontend: typecheck, lint, vitest, build, size, and the browser tests on desktop and phone;
  - bayan;
  - Docker provenance;
  - Docker images and the browser sandbox, including the workspace runtime image with ForgeKit 1.26.0.
- Main's CI on #23 and #24 passed too.
- I unsubscribed from #25 and cancelled its check-in. Nothing else remains for me to execute.

**Your steps** (unchanged):
- **Cloud environment:** add `FORGE_LLM=1`, `FORGE_JEV_MEMORY=all` and the setup script, from a computer.
- **Production:** deploy, then upgrade the runner.
- **Optional:** `timeout-minutes` on CI's Test job.
- **Optional:** the Majlis `forward` shape, if you want it built.

## R8 status at 20:46 UTC: one merge left (superseded above)

**Context.** You asked for: "merge them when tests pass" and "continue with PR C and D". Status of the four R8 PRs:

| PR | What | State |
|---|---|---|
| #22 | Guards (Wara', Satr, protected paths, Tawbah loops) | Merged (`216f0ff`) |
| #23 | ForgeKit in the sandbox | Merged (`146c8c0`) |
| #24 | Learning and teams (Islah, Itqan, Athar, Sullam, Martaba) | Merged (`5255509`). CI green, Codex clean. The independent review's two blocking points were fixed first: an earned skill is now held before it is written, and Sullam is a real equal-budget ladder ported from ForgeKit's `ladder.js` |
| #25 | Planning and memory (Tabayyun, 'Azm, Niyyah) | **Ready, not merged.** Head `a743316`. All 16 checks pass or are skipped by the plan. Codex's security review is completed with no findings and no review threads. #24 and main are merged in. The independent review's blocking finding (hand-off injection) and its four smaller ones were fixed in `cc82eca`, with tests first. Locally on the merged head: 984 passed / 10 skipped, 207 passed with an unwritable data dir, mypy clean, vitest 96/96 |

**Steps, once you approve:**
1. Merge #25 with merge method `merge` (your auto-merge choice on #24), pinned to `expectedHeadSha: a743316c95c83c6c8b2b2f1e0ed3249ede9b218d`. Branch protection's "review required" is the only block. You can't approve your own PR, so I merge directly, as with #18–#24.
2. Unsubscribe from #25. Cancel the 21:29 UTC safety-net check-in (`trig_019DBb2EhmKkfSHt5wCr79Nu`).
3. Confirm main's CI on the merge commit; the push to main runs the full suite, the e2e tests and the images job. If it goes red, find the root cause and fix it on a new branch with a PR.
4. Tell you the steps that are yours:
   - Add `FORGE_LLM=1`, `FORGE_JEV_MEMORY=all` and the setup script to the cloud environment "new", from a computer. The approval card can't be approved on mobile.
   - Deploy to production and upgrade the runner. The runner upgrade is what delivers the sandbox image with ForgeKit 1.26.0.
   - Optional: `timeout-minutes` on CI's Test job, so a hang can't take 6 hours.
   - Optional follow-ups I noted but did not build: Majlis does not run the `forward` shape yet (only its building blocks exist), and replay stays on by default (`MIZAN_REPLAY=on`) while every gate is evidence-based.

**Verification:** `merged: true` from the merge call; main's CI run on the merge commit green; `git log origin/main --oneline -3` shows the merge.

## R8 (28 Nov): ForgeKit's ideas inside Mizan — ForgeKit itself in the sandbox, plus native Mizan features

**Context.** You asked for Mizan to take full inspiration from ForgeKit and implement all of its features, so it becomes a unique agentic system for anyone. Your choice: **both** — ForgeKit itself runs inside the coding sandboxes, and its ideas are rebuilt natively for every Mizan agent, coders or not.

Two read-only surveys (28 Nov) decide what to build:
- **ForgeKit inventory.** About 45 features in six groups: guards, memory, planning and routing, verification, teams, supply chain.
- **Mizan already has about half of it, under its own names.** Wazn (cheapest model, one step stronger per failure), Tathabbut and Sidq (verification), Isnad (evidence grades), Hifz and Talaqqi (replay and verified facts), Tajriba (lessons), Majlis (teams, Thompson routing), Iqtisad (hard spending limits), Amanah (tool pinning and poisoning), Hudud (write limits), Sakk (receipts), FSRS forgetting. These are kept, not duplicated.
- **The real gaps.** In order of harm to users:
  1. Nothing checks a package before an agent or the sandbox installs it.
  2. Secrets in tool output reach the model, chat history and memory unscrubbed.
  3. A vague request that changes something is acted on by guesswork.
  4. The coding workspace checks only that files parse; it never runs the project's own tests, and records nothing tied to the tree.
  5. There is no decisions log and no hand-off across chats.
  6. A failure that repeats is not caught as a loop.
  7. Skills are learned when the model chooses, not earned from repeated verified work.
  8. There is no replay of verified multi-step runs for automations.
  9. Majlis has no equal-budget test against a plain vote.

**Principle carried over from ForgeKit**, which already names it "MIZAN (evidence-proportional judgment)" in `depgate.js`:
- A gate blocks only on evidence of harm, such as a malicious package or a leaked secret. Missing evidence never blocks.
- The model proposes and a deterministic check decides; a failed model call never moves a verdict.

This keeps your "fully autonomous for all" setting intact: nothing new asks or blocks without evidence.

**Your choices (28 Nov):**
- **Tabayyun:** on by default (`MIZAN_TABAYYUN=ask`).
- **Protected files:** an edit in Full auto asks the person; in unattended runs it is held.
- **Trust ladder:** report only.
  - It goes in PR D (`tadbir/martaba.py`): each agent's earned stage (promoted after 20 consecutive verified runs at a ≥0.9 pass rate; demoted after 3 failures or a Satr leak), following ForgeKit's `harness_policy.js`.
  - It is shown on the agent card and in `/api/agents/{id}`, and never restricts anything.

### Status at 19:15 UTC, and the next steps (you: "merge them when tests pass")
- **#22 (PR A).**
  - 52abe65 plus the review fixes; the independent review said ALLOW and all 8 fixes are in.
  - The secret scan flagged a fake value at `tests/test_satr.py:91`.
  - You chose to rewrite the branch. `5d4f62d` replaces `81cdc9c`: only that line differs, now assembled at run time; `git log -p 52abe65^..HEAD` no longer holds the literal; 71 Satr tests pass.
- **#23 (PR B).** 16407b4 had CI green and the independent review said ALLOW. The 4 fixes are committed as `5eacfe6` and not pushed yet:
  - verified only when the tests PASS;
  - git never reads the project's config or hooks;
  - `workspace_verify` is a sandboxed tool;
  - each record is keyed to the tested tree.

**Steps:**
1. **#22.**
   - In `/home/user/wt/mizan-guards`: `git checkout ccr-7b6d230e-z77qst-guards && git reset --hard ccr-7b6d230e-z77qst-guards-clean`, then `git push --force-with-lease=ccr-7b6d230e-z77qst-guards:81cdc9c origin ccr-7b6d230e-z77qst-guards`. Delete the local `-clean` branch.
   - Wait for CI, including the secret scan, then merge #22 (squash).
2. **#23.**
   - In `/home/user/wt/mizan-sandbox-forge`, run the targeted suites on 5eacfe6 (`tests/test_workspace_forgekit.py`, `test_tadbir`, `test_coding_workspace`, `test_dynamic_tool_catalog`, `test_api_reference` and the approvals tests), then push.
   - After #22 merges, merge `origin/main` into #23. Both change `agents/base.py`, `security/approvals.py`, `coding_workspace.py`, CHANGELOG, CLAUDE.md and the API reference: keep both sides, and regenerate the API reference with `scripts/api_reference.py`.
   - Rerun the targeted tests, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`. Push, wait for green, merge (squash).
3. Then PR C and PR D as planned below: a builder agent each, an independent review of security-relevant parts, and a merge when CI is green.

### PR A — Guards (native, for every agent; branch `ccr-7b6d230e-z77qst-guards`)
1. **Wara'** (`backend/security/wara.py`). Named for "leave what gives you doubt for what does not", Tirmidhi 2518 (sahih).
   - **What it checks**, before any install:
     - the package exists on PyPI or npm (their JSON APIs);
     - OSV lists no `MAL-` advisory for it;
     - its age and download counts;
     - its edit distance to popular names, to catch typosquats.
   - **How it combines them:** the risk is a noisy-OR over those signals, ported from `forgekit/src/depgate.js`.
   - **What it does:**
     - a missing or malicious package is refused, with the reason;
     - a doubtful one asks the person (in unattended runs the action is held);
     - otherwise it allows the install.
   - Results are cached per name and version.
   - **Wired into:**
     - `install_package` (`agents/specialized.py:619`);
     - every `workspace_run` / bash command that installs packages: `pip`, `uv`, `npm`, `pnpm`, `yarn`, parsed with `shlex` the way ForgeKit's guard parses commands.
2. **Satr** (`backend/security/satr.py`). Named for covering, Muslim 2699.
   - Scrubs secret-shaped values from every tool result before it reaches the model, the history, Daftar, Talaqqi or the learner. It catches known token formats plus a Shannon-entropy gate, ported from `forgekit/src/secrets.js`.
   - It runs in one place, `_execute_tool_safe` in `agents/base.py`. It reuses `connectors.manager.redact` and `agents.events.bounded`, unified into one function.
   - It also refuses to save a secret in any memory write (`dhikr`, `daftar`, `talaqqi`).
3. **Protected paths.**
   - A per-project list: defaults `.env*`, `*.pem`, `*key*`, `.git/`, `.github/workflows/`; the person can edit it (`PATCH /api/workspaces/{id}`).
   - An edit or write to one asks the person, even in `auto`; unattended runs hold it.
   - The check goes in the workspace store and tools, next to the existing `.git` and traversal checks (`workspace/store.py:112`).
4. **Tawbah: loop detection** (extends `core/tawbah.py`). The third identical failure signature in a run stops that path, records a diagnosis, and asks Wazn for one tier stronger with the diagnosis attached. Ported from `forgekit/src/diagnose.js` and `doom-loop.sh`.

### PR B — ForgeKit itself in the sandbox (branch `ccr-7b6d230e-z77qst-sandbox-forge`)
1. **The image.** `docker/Dockerfile.workspace-runtime` installs `@codewithjuber/forgekit` at an exact version (no `@latest`), the same way as `esbuild@0.28.2`. It runs `forge --version` at build time. CI's `images` job builds it; `setup_workspace_runner.py --upgrade` deploys it.
2. **New workspace tools** in `skills/builtin/coding_workspace.py`, found through `mizan_discover_tools`, never pinned into every request. Each runs `forge … --json` in the session container through `session_client`:
   - `workspace_verify`: `forge verify`. It runs the project's real tests, and the PASS/FAIL/INCOMPLETE verdict is bound to the tree hash.
   - `workspace_impact <symbol>`: the files an edit will probably touch.
   - `workspace_docs_check`: the docs a change made stale.
3. **Tree-bound verification.**
   - Tadbir's workspace hand-off check (`tadbir/engine.py` `_check_edit`, ~1983–2100) also runs `forge verify` when the project has tests.
   - A "verified" answer then means those tests passed on this checkpoint's hash. The record is stored with the content-addressed checkpoint, and it goes stale when the files change.
4. **Connector preset.** forge-cortex as a sandbox stdio connector preset (`connectors/presets.py`), for anyone who wants all of ForgeKit's MCP tools in a project.

### PR C — Planning and memory (native; branch `ccr-7b6d230e-z77qst-planning`)
1. **Tabayyun, asking before guessing** (`tadbir/tabayyun.py`). From 49:6, the reading beside Tathabbut's: verify the request before acting, as Tathabbut verifies the result.
   - **When it asks:** Fahm finds no decisive family (P ≤ ½), the request would change something (a write, a send, a connector action with side effects), and a required argument cannot be grounded in the user's own words. This is ForgeKit `preflight.js`'s completeness score, rebuilt on Fahm's posteriors.
   - **What it does then:**
     - interactive chats get one clarifying-question card, using the existing approval-card UI;
     - unattended runs hold the action;
     - a read-only request is never asked about.
   - `MIZAN_TABAYYUN=ask|off`.
2. **'Azm, decisions and hand-off** (`memory/azm.py`). Named for "when you have decided, rely on Allah", 3:159.
   - **Decisions:** per chat or project, an append-only log of the person's decisions: what they chose and why, with the source message id.
   - **Hand-off:** an 8 KB state snapshot rewritten at the end of each run. A new chat on the same project or agent starts with it.
   - **Where it shows:** in Daftar, with forget and export. Mahw erases it with its chat.
3. **Niyyah, the goal anchor.** Named for "actions are by intentions", Bukhari 1.
   - A project or watcher keeps its stated goal. A noisy-OR on-goal score with a CUSUM drift alarm, ported from `forgekit/src/anchor.js`, flags work drifting off it.
   - The alarm is a note under the answer; it never blocks.

### PR D — Learning and teams (native; branch `ccr-7b6d230e-z77qst-learning`)
1. **Lessons for all work, not only code.**
   - Tajriba widens to any correction: a person's complaint, a revert, a failed-then-passing check.
   - A lesson needs signals from two independent families (noisy-OR, ForgeKit `lessons.js`). It moves candidate → active → quarantined → retired.
2. **Earned skills.**
   - `skill_write` keeps working when the model chooses. In addition, a skill is proposed only from work verified at least 3 times (Hifz/Sakk receipts), at most one a day.
   - Earning one never makes it trusted: it waits for the person in Library, as today after an Amanah finding.
3. **Replay of verified runs** (extends Hifz).
   - A watcher's or repeated request's verified multi-step tool trace is replayed with no model call. This applies only when every argument has a known source and the anytime-valid bound clears a threshold set from costs, ForgeKit `mathcore/sequential.js`; it reuses `core.adaptive.BettingEProcess`.
   - An irreversible step (send, pay, delete) never replays.
4. **Majlis equal-budget check.**
   - A multi-agent answer is kept as the default for an intent only while it beats a plain vote of independent single answers at the same token budget. This is a paired e-value with `core.adaptive.paired_e_value`, following He et al. 2026 as forgekit #308 does.
   - Majlis also gains a `forward` shape: workers get disjoint evidence slices, and the lead aggregates.

### Every PR
- **Tests:** failing ones first.
- **Fixtures:** recorded PyPI, npm and OSV responses for Wara'. One live smoke test runs behind a network marker.
- **Docs:** a doc per feature (`docs/wara.md`, `docs/satr.md`, `docs/tabayyun.md`, `docs/azm.md`, plus updates to `docs/coding-workspaces.md` and `docs/automatic-learning.md`), the CLAUDE.md Key Files entries, the changelog, and the API reference regenerated for new routes.
- **Checks:** ruff, mypy, targeted pytest, plus `MIZAN_DATA_DIR=/proc/mizan-nope` for anything touching stores; frontend gates for any UI (the question card, the protected-paths editor, Daftar decisions).
- **Review:** an independent review of the security parts of A and B.
- **Merge:** a draft PR, then merge when CI is green and Codex has no real finding.
- **Order:** A, B, C, D, merged in sequence; each merges main in before it merges.

**Can't be checked here.** This container has no Docker daemon, so PR B's image is built and smoke-tested by CI's `images` job on main, and deployed by the runner upgrade. Production deploy stays your step.

## R7 (28 Nov, 13:50 UTC): merge forgekit #304 and #308 when tests pass (your choice: both)

**Context.**
- Mizan #21 is already merged (`ec69960`), and no Mizan PR is open.
- ForgeKit has two open PRs, and every check on each passes.

**The two PRs:**
- **#304 `docs: refresh generated documentation`.**
  - Opened by the github-actions bot; not a draft.
  - Changes only `docs/assets/media-receipts.json`: four input hashes.
  - Regenerated from the current `master` (`bc493d8`); `mergeable_state: clean`.
- **#308 `feat(team): equal-budget ladder and information-aware teams`.**
  - A draft on `ccr-e5f442c9-dq591z`, written by another session.
  - 16 files; it does not touch `media-receipts.json`. `mergeable_state: clean`, 19/19 checks green.
  - Codex's security review has not run yet: Codex runs it when a draft is marked ready.

**Steps:**
1. Merge #304 with a merge commit, matching ForgeKit's recent history, and pinned to head `28dadcf`.
2. **#308:**
   - Mark it ready for review, which starts Codex's security review, and subscribe to it.
   - Wait for Codex and for CI on its head.
   - If #304's merge leaves #308 behind and a check or the merge requires it to be current, update the branch with GitHub's merge-from-base, never a rebase. Then wait for CI again.
3. Merge #308 when CI is green and Codex has no real finding, with a merge commit pinned to its head SHA.
   - A real security finding stays open, and I bring it to you; I don't fix code on another session's branch unasked.
   - The merge goes through directly if branch protection blocks it only for want of a review you can't give your own PR.
4. Unsubscribe and cancel the check-in, then confirm `master`'s CI after both merges.

**Not part of this:** publishing a new ForgeKit release. That stays your step, through the release workflow.

**Status at 14:04 UTC:**
- #304 is merged (`9dea4a0`).
- #308 is ready for review, and its branch was updated from `master` (head `0951d69`, `mergeable_state: clean`). All 19 checks on that head pass, and it has no review threads.
- Only Codex's security review is left. It started at 13:57 on `0f9ca2d`; the update since then only brought in #304's docs file.
- Next: once Codex completes with no real finding, merge #308 with a merge commit pinned to `0951d69` (or to a newer head, if its CI is green). Then unsubscribe, cancel the 14:48 check-in, and confirm `master`'s CI.

## R6 (28 Nov, 13:00 UTC): ForgeKit 1.26.0 and Jev memory for Mizan's development

**Context.** Everything earlier is merged and verified:
- mizan #18, #19 and #20, and forgekit #305.
- On a fresh `main`: pytest 3,302 passed / 91 skipped; frontend `npm ci`, build and 86 vitest tests pass; main's CI passed for #19.

You asked to use ForgeKit's new release, and above all Jev memory, for Mizan's development. 1.26.0 went to npm at 12:48 UTC.

**What 1.26.0 adds, and what it needs:**
- **Hermes and Pi targets.** `forge init --tools all` now writes `.pi/mcp.json`. Hermes reads `AGENTS.md`; its MCP is per profile, added by hand with `hermes mcp add forge-cortex --command forge --args cortex-mcp`.
- **Jev memory (`forge memory`).** A typed TypeSafe decision in each of the five memory layers:
  - working: what enters the context;
  - episodic: which earlier session to replay;
  - semantic: is a fact durable, a duplicate or a contradiction;
  - procedural (opt-in): learned skills under `.claude/skills/forge-learned-*`;
  - forgetting (opt-in): archiving what has gone idle.
- **Its safety rules.** A change to stored memory needs p ≥ 0.8, is reversible, and is journaled in `.forge/jev-memory.jsonl`.
- **It needs two things.**
  - `TYPESAFE_API_KEY`: already set in this environment ("new"). The network is unrestricted, and `api.typesafe.ai` answered.
  - The decisions opt-in: `FORGE_LLM=1` or a personal setting. By design ForgeKit never reads it from repo config, so a repository can't switch paid calls on for contributors.
- **Persistence.** Cloud sessions are fresh clones, so memory survives only if committed. ForgeKit's answer is `"portableMemory": true`: decisions, lessons and facts are written as reviewable Markdown under `.forge/decisions.md`, `.forge/lessons/`, `.forge/brain/facts/`. Mizan is a public repo, so whatever is committed is public, which is why it goes through PR review.
- **Already done here:** CLI upgraded to 1.26.0; `forge init --tools all` and `forge hooks on` re-run on branch `ccr-7b6d230e-z77qst`, restarted from main. The resulting diff is only `.pi/mcp.json` plus `.forge/.gitignore`, which now ignores Jev's two journals. `AGENTS.md` and the hooks are unchanged.

**Your choices (28 Nov):**
- **Layers:** all five Jev layers, `FORGE_JEV_MEMORY=all`.
- **Memory:** carries over as Markdown through PRs, `portableMemory: true`. No `forge-memory` branch.

**Steps:**
1. **Repo (branch `ccr-7b6d230e-z77qst`):**
   - Commit `.pi/mcp.json` and `.forge/.gitignore`.
   - Set `"portableMemory": true` in `.forge/forge.config.json`.
   - `scripts/ci/agent-config-guard.sh`: also watch `.claude/skills/*` and `.agents/skills/*`, since learned skills now appear by themselves and agents load them. Add a test case to `tests/test_agent_config_guard.py`.
   - Docs:
     - `docs/forgekit.md`: Pi and Hermes rows, with the Hermes manual step; a "Memory (Jev)" section covering the layers, how they're switched on, the journal, what is committed and reviewed, and how to undo (`forge memory skills --remove`, the attic).
     - The CLAUDE.md ForgeKit gotcha.
     - A changelog line.
2. **This session:** run Jev with `FORGE_LLM=1` and the chosen `FORGE_JEV_MEMORY`, and measure it on Mizan: `forge memory`, `forge memory admit "<a real Mizan task>"` (full vs admitted tokens), `forge memory replay`, `forge memory verify "<fact>"`. Each is one billed call to your TypeSafe key, so only a few. Seed the project memory with 3–5 durable, checked facts from this session through `forge remember`, which Jev's semantic layer now checks first. Candidates:
   - the `MIZAN_DATA_DIR` lesson behind the hung CI;
   - the merge order of the two PRs;
   - `forge doctor --fix` must not be run in cloud sessions.

   Review the Markdown it writes and commit it.
3. **Every future cloud session:** one `update_environment` call on "new", personal, for both attached repos (mizan, forgekit). The approval card must be approved from a computer; it can't be approved on mobile. If it is declined or can't be approved, I'll give you the exact values to paste.
   - **Environment variables:** `FORGE_LLM=1`, plus `FORGE_JEV_MEMORY` as you choose.
   - **Setup script:** `npm i -g @codewithjuber/forgekit@latest` and `bash "$(npm root -g)/@codewithjuber/forgekit/install.sh" --no-settings`. Both ran here today, and the environment has no setup script yet.
4. **Check:** `forge doctor`, `forge hooks`, `bash scripts/ci/agent-config-guard.sh` plus `pytest tests/test_agent_config_guard.py`, `ruff check`, and `forge memory` showing the layers on. Then push, open a draft PR, mark it ready when CI is green, and merge it (squash) once Codex has no real finding.

## Status on 28 Nov at 12:15 UTC: what is left

**Merged:**
- mizan #18 (ForgeKit, plus the agent-config guard)
- forgekit #305 (Hermes and Pi)
- all 17 Dependabot PRs

**Open:**
- **#19 (agents).** CI's Test job hangs. That is a real bug in the PR, not flakiness, and the root cause is below.
- **#20 (connectors).** Green, and its Codex review is clean. It waits for #19 to merge.

### R5. Fix #19's CI hang (worktree `/home/user/wt/mizan-agents`, branch `ccr-7b6d230e-z77qst-agents`)

**What happened.**
- The cancelled run's log shows 29 tests in `tests/test_chat_sse.py` and `test_memory_learning_api.py` *failed*. The worker then blocked on `test_failed_chat_retains_safe_code_final_usage_and_receipt[output_budget_exhausted--websocket]`. The other worker was only idle, waiting for it.
- Cause, in two steps:
  1. The PR now binds an approval context on every SSE and WebSocket chat. Main bound one only when the client sent a mode.
  2. `approvals.chat_context` reads `chat_always_store()`, which is `$MIZAN_DATA_DIR/held_actions.db` with the default `/data/mizan`.
- On a non-root runner, `ChatAlways.__init__` fails on `mkdir`, so every chat fails. Any server without a writable `MIZAN_DATA_DIR` fails the same way, a dev `make dev` included.
- Reproduced: `MIZAN_DATA_DIR=/proc/mizan-nope pytest tests/test_chat_sse.py::test_cross_user_session_denied_before_agent_call` fails on the branch with `FileNotFoundError` at `approvals.py:297`, and passes on main. Locally it only passed because this container is root and had already created `/data/mizan`.
- The WebSocket handler (`api/main.py` ~8628) creates the context outside its `try`. On an exception the outer `except Exception` only logs and calls `manager.disconnect`. It never sends a frame and never closes the socket, so the client waits forever: the hang.

**Fix (smallest root-cause change):**
1. `backend/security/approvals.py` `chat_context`: when the "always" store cannot be opened or read (`OSError`, `sqlite3.Error`), log a warning and continue with no remembered grants. That is the safe direction: the person is asked again, and the chat is never refused. The default path stays as it is, since production sets `MIZAN_DATA_DIR`.
2. `backend/api/main.py` WebSocket chat:
   - Create `ws_approvals` inside the existing `try`, so a failure becomes the normal failed result with an `error` frame.
   - In the outer `except Exception`, also `await websocket.close(code=1011)`, suppressing errors, so a client is never left waiting.
3. Tests, failing first:
   - In `tests/test_chat_always.py`, `chat_context` with an uncreatable `MIZAN_DATA_DIR` gives an empty `always` and does not raise.
   - In `tests/test_chat_sse.py`, with `MIZAN_DATA_DIR` uncreatable, an SSE chat and a WebSocket chat each still end with their normal final frame. The WebSocket test runs the client in a thread joined with a timeout, so it fails rather than hangs before the fix.
4. Check:
   - With `MIZAN_DATA_DIR=/proc/mizan-nope`: `test_chat_sse.py`, `test_memory_learning_api.py`, `test_chat_always.py`, `test_personal_agents.py`, `test_agent_approvals*.py`, `test_amanah.py`.
   - Then the same files normally, `ruff check`, and `mypy` on the touched files.
   - Then a CI-shaped run: `pytest tests/ -n 2 --dist loadscope --cov=backend` with the learning-cycle files ignored, in the background, with `-o faulthandler_timeout=120` so any hang dumps its stack.
5. Cancel the hung run 46138613030 (attempt 2 sits at the 6-hour job timeout otherwise). Commit `fix(agents): a chat never fails or hangs when the approval store is unavailable`, push, and wait for CI and Codex.
6. Merge #19 when green (squash). Then go on with R3's step 3 for #20:
   - merge main and keep both sides;
   - regenerate `docs/api-reference.md` and `docs/openapi.json` with `scripts/api_reference.py`;
   - run the targeted tests, also with `MIZAN_DATA_DIR=/proc/mizan-nope`;
   - push, wait for green, merge.
7. Then run the final verification on `origin/main`, unsubscribe from the PRs, and report your two steps:
   - paste the cloud setup script from a computer;
   - publish ForgeKit's npm release.
   - Also mention: CI's Test job has no `timeout-minutes`, so a hang burns up to 6 hours. That is a workflow change, so I'd only suggest it, not make it.

## Earlier status (28 Nov at 10:40 UTC), kept for history

**Done**
- **mizan #18 (ForgeKit wiring).** Open; you turned auto-merge on. CI is green. Codex raised one High finding: committed hooks run code from the checked-out branch.
- **forgekit #305 (Hermes and Pi targets).** Open as a draft; CI green. All 2,540 tests pass.
- **All 17 Dependabot PRs in mizan.** Merged after checks; conflicts in #11 and #13 resolved.
- **The two worktrees.** The agents PR (`/home/user/wt/mizan-agents`, 54 files) and the connectors PR (`/home/user/wt/mizan-connectors`, 33 files) are built and not committed. Each one's agents report:
  - pytest: 3,290 and 3,296 passed;
  - ruff: clean;
  - mypy: no new errors;
  - frontend: every gate passes, e2e included.

**Your decisions (28 Nov)**
- **#18:** take the scripts out, add a CI check, then merge.
- **The agents PR, the connectors PR and forgekit #305:** merge each once CI is green.

### R1. Fix the security finding on #18 (branch `ccr-7b6d230e-z77qst`)
1. Delete `scripts/dev/forgekit-session.sh` and its SessionStart entry in `.claude/settings.json`. The `forge hooks run …` entries stay: they call the installed `forge` program, not a file from the repo.
2. Delete `.opencode/plugins/forgekit.js`. Run `forge hooks on --hosts claude,codex,gemini,cursor,copilot` so `.forge/forge.config.json` leaves out OpenCode. Check that `forge sync` does not write the plugin back.
3. Add `scripts/ci/agent-config-guard.sh`:
   - It lists files a PR changes under `.claude/settings.json`, `.codex/`, `.gemini/`, `.cursor/`, `.github/hooks/`, `.opencode/`, `.mcp.json`, `*/mcp.json`, `opencode.json`, `.forge/` and `AGENTS.md`.
   - It fails unless the PR author is the repository owner, or the PR carries the label `agent-config-reviewed`.
   - It runs in the same job as `public-repo-guard`. Wire it into `scripts/ci/plan.py`'s first job, following how `public-repo-guard.sh` is called in `.github/workflows/ci.yml`. Keep the workflow rules: actions pinned to SHAs, no `pull_request_target` checkout.
4. Docs:
   - `docs/forgekit.md`: what runs at session start (only the installed CLI) and the guard.
   - CLAUDE.md gotcha: auto-update now comes only from the environment's setup script, pasted from a computer.
   - The changelog line.
5. Run the checks: the guard against a test diff, `public-repo-guard.sh`, `forge hooks` and `forge doctor`.
6. Commit and push. Reply once on the Codex thread with what changed (the footer is required), resolve the thread, and merge #18 once CI is green. Auto-merge stays on, but it can't fire: you can't approve a PR opened from your own account, so I merge it directly.

### R2. Finish the agents PR (`/home/user/wt/mizan-agents`, branch `ccr-7b6d230e-z77qst-agents`)
1. Close the gaps the agents found:
   - `GET /api/settings` hard-codes 4 providers (`main.py:5865`). Add `xai` and `meta`.
   - Add `XAI_API_KEY` and `META_API_KEY` (with a comment on Meta's `MODEL_API_KEY`) to `.env.example`.
   - The agents worktree's CLAUDE.md still says `.claude/` is gitignored. When main is merged in after #18 lands, take #18's wording.
2. Leave the `frontend/node_modules` symlink out of the commit. Run the fast gates:
   - `ruff check backend/ tests/`;
   - the targeted pytest files `tests/test_personal_agents.py`, `test_runtime_agent_settings.py`, `test_dynamic_tool_catalog.py`, `test_tadbir.py`, `test_amanah.py` and `test_api_reference.py`;
   - in `frontend/`: `npm run typecheck`, `npm run lint`, `npm test`.
3. Review the diff with the `independent-reviewer` agent before pushing. The diff touches auth, approvals and sandbox execution, so it must:
   - check that non-admin `bash`/file tools never run on the host;
   - check the ownership checks on `/api/agents/*`;
   - check that import is scanned by Amanah.
   Fix what it confirms.
4. Commit the backend and frontend halves together, then merge `origin/main` (Dependabot updates, and #18 if merged), then push.
5. Open a draft PR from the template, subscribe to it, mark it ready once CI is green, and merge it. Before merging, handle any Codex security finding the same way as R1: fix it, or ask you.

### R3. Finish the connectors PR (`/home/user/wt/mizan-connectors`, branch `ccr-7b6d230e-z77qst-connectors`)
1. Gap: the frontend does not handle the callback page's fallback message `{type:"mizan:connector-oauth-code", state, code, iss}`.
   - Add a `message` listener in `src/features/connectors/oauth.ts`. It checks `event.origin === location.origin` and the expected `state`, then POSTs `/api/connectors/oauth/complete`.
   - Add a Vitest case.
   - Listen for the success message `mizan:connector-oauth` the same way.
2. Run the same fast gates as R2 (`tests/test_mcp_connectors*.py`, `test_amanah.py`, `test_tadbir.py`, `test_api_reference.py`, and the frontend gates), then the independent review: secrets, OAuth, SSRF, host stdio.
3. Commit, merge `origin/main`, and push.
   - The agents PR and the connectors PR both edit `backend/agents/base.py`, `api/main.py`, `tadbir/engine.py`, `tadbir/lisan.py`, CHANGELOG, CLAUDE.md and the API reference.
   - Whichever merges second gets main merged in: keep both sides, and regenerate `docs/api-reference.md` and `openapi.json` with `scripts/api_reference.py` rather than hand-merging them.
   - Re-run the targeted tests.
4. Draft PR, subscribe, ready when green, merge.

### R3b. Clear #20's secret-scan failure by rewriting the PR branch (your decision, 28 Nov)

- **The problem.** Gitleaks flags a fake AWS-key-shaped value assigned to api_key, which only commit b589ab3 in the PR range holds (`git log -S` confirms b589ab3 adds it and 228965a removes it). No `.gitleaksignore` and no allowlist edit: the secret scan stays unsilenced.
- **The current branch** is b599801 (feat), then b589ab3 (log redaction, with the literal), then a86d1e3 (merge of main), then 228965a (test rewrite).

1. In `/home/user/wt/mizan-connectors`:
   - `git checkout -B ccr-7b6d230e-z77qst-connectors-clean b599801`;
   - `git cherry-pick b589ab3 --no-commit`;
   - replace `test_connector_logs_never_show_a_credential` with the run-time-built version from 228965a;
   - commit with b589ab3's message;
   - `git merge --no-edit origin/main`, which is the same main as a86d1e3, so no conflicts are expected.
2. Verify:
   - searching the history of `origin/main..HEAD` for the fake value (`git log -p | grep -c` and `git log -S`) finds nothing;
   - `git diff ccr-7b6d230e-z77qst-connectors HEAD` is empty, so the final tree is byte-identical to the pushed one;
   - ruff passes, and `tests/test_mcp_connectors.py` passes.
3. Point the PR branch at the clean history:
   - `git checkout ccr-7b6d230e-z77qst-connectors && git reset --hard ccr-7b6d230e-z77qst-connectors-clean`;
   - `git push --force-with-lease=ccr-7b6d230e-z77qst-connectors:228965a origin ccr-7b6d230e-z77qst-connectors`. This is my own PR branch, and no one else pushes to it.
   - Delete the local `-clean` branch.
4. Edit or add one line under my earlier PR comment saying the branch was rewritten so no commit holds the fake value. Then let CI re-run the secret scan.

### R4. forgekit #305
Mark it ready and merge once CI is green. Then say that publishing a new npm version through the release workflow is your step.

### Order and verification
- **Order:** R1, then R2 and R3. R2 and R3 can be done one after the other in this session; the merges go in this order: #18, the agents PR, the connectors PR, #305.
- **Each PR:** CI green on the current head, the Codex review read, merged.
- **After all the merges, on a clean checkout of `origin/main`:**
  - `pip install -e ".[dev,nlp]"`, then the full `python3 -m pytest -q -p no:cacheprovider tests/`;
  - in `frontend/`: `npm ci && npm run build && npm test`;
  - `forge verify`.

---

## Context

The owner wants three things:

1. Every development session on Mizan should use all of ForgeKit, on the latest version, updating itself.
2. Mizan's agents should be fully autonomous, for every user. Personal agents should actually work, users should be able to build their own, and they should match what OpenClaw, Hermes and Pi offer. Grok and Muse should be available as models.
3. MCP connectors should be professional and ready for production.

Choices the owner made:
- Freedom: **fully autonomous for all users**.
- Personal agents: **fix the existing settings, add a custom agent builder, set up the Claude Code dev agents, and cover OpenClaw, Hermes, Pi, Muse and Grok**.
- ForgeKit: **committed repo config and a cloud-environment setup script**.
- Delivery: **phased draft PRs**.

What the audits found (reading the code only):

- **ForgeKit is not wired into Mizan at all.** Mizan's `.gitignore:48,53` ignores `.claude/` and `.mcp.json`. npm `latest` is 1.24.0. `forge update` never upgrades on its own, and the `--bootstrap` hook pins one version.
- **Agents.** The default `MIZAN_ORCHESTRATION=mizan` (`backend/tadbir/engine.py:95`) gives the model no tools. Anything Fahm does not recognise is answered in words only (`_language_only`, `backend/agents/base.py:3598-3602`).
  - The agent's persona and name never reach Lisan, whose prompt is fixed (`tadbir/lisan.py:45-49`).
  - Non-admins cannot save agents, because of the admin gate at `api/main.py:638-650`. The UI still shows them the buttons.
  - Changing the global provider wipes every agent's own model (`_switch_all_agents`, `main.py:4821`).
  - Deleting an agent does not persist.
  - New agents and per-user copies are missing their wiring (registry, context_manager, planner, Nafs level).
  - Saving an edit resets the agent's statistics.
  - Telegram, email and WhatsApp ignore the chosen agent.
- **Constraints.**
  - The Fitrah substring block (`base.py:2409`) catches ordinary code.
  - Non-admins have no bash, python or file tools (`_chat_tool_allowed`, `base.py:1012`).
  - Tools are hidden by Nafs level.
  - `auto_edits` is the default permission mode.
  - Amanah forces approval after any outside text is read, even in Full auto.
  - The chat limit of 30 messages a minute is hard-coded.
  - WebSocket chats have no approval context.
- **Connectors.**
  - OAuth refresh breaks after any reconnect, because the stored token has no absolute expiry (`connectors/manager.py:102-134`).
  - SSE remotes are offered but never built.
  - Dead sessions are never reconnected.
  - A `TimeoutError` during connect escapes and is silently turned into a words-only answer.
  - The HTTP client leaks on every reconnect.
  - In mizan mode a connector call happens only if BM25 matches the tool (`tadbir/amal.py:54`), and it is a single call.
  - Status is misreported.
  - The connector file is re-read for every tool.
  - Security: the server's `readOnlyHint` is trusted and not included in the fingerprint. Host stdio policy is checked only when the connector is added. DNS rebinding is possible. OAuth over plain http is allowed.
  - Missing: pre-registered OAuth clients, presets, resources, prompts, elicitation, a health check, an edit route, and a complete UI.

What stays in every mode: Quran and hadith text keeps coming from the source, never from the model. Sidq, Isnad and the Quran/hadith recipes stay. "Fully autonomous" removes blocks on action, not the checks that keep scripture correct.

## Delivery: 4 draft PRs

The owner asked for phased PRs, so each phase gets its own branch. Plan approval covers creating these branches:

| # | Repo | Branch | Scope |
|---|---|---|---|
| 1 | mizan | `ccr-7b6d230e-z77qst` | ForgeKit wiring, plus the cloud setup script |
| 2 | forgekit | `ccr-7b6d230e-z77qst` | Hermes and Pi emit targets |
| 3 | mizan | `ccr-7b6d230e-z77qst-agents` | Autonomy, settings fixes, agent builder, Grok and Muse providers |
| 4 | mizan | `ccr-7b6d230e-z77qst-connectors` | Connector fixes and features |

PRs 3 and 4 both branch from `master`. The `CHANGELOG.md` entries go under `[Unreleased]`, which is Mizan's convention. ForgeKit uses a `changelog.d/<branch>.md` file instead, per its CLAUDE.md.

---

## PR 1: ForgeKit in Mizan (mizan)

1. Install the latest ForgeKit: `npm i -g @codewithjuber/forgekit@latest`.
2. In `/home/user/mizan`, run:
   - `forge init --tools claude,codex,openclaw,opencode,kimi,cursor,gemini,vscode --no-settings`. `--no-settings` matters: writing `~/.claude` would switch the project hooks off.
   - `forge hooks on --hosts claude,codex,gemini,cursor,copilot`. Do not pass `--bootstrap`, so the hook text stays the same across versions.
3. This writes `AGENTS.md` (the ForgeKit block), `@AGENTS.md` at the top of `CLAUDE.md`, `.mcp.json` (`forge-cortex`), `.forge/forge.config.json` and `.gitattributes`.
4. Pi and Hermes read `AGENTS.md` natively. Confirm this against their docs during implementation.
5. In `.forge/forge.config.json`, add `"verify": {"exclude": ["packages/bayan"]}`, since bayan has no runnable suite and would make the verdict INCOMPLETE.
6. `.gitignore`: change `.claude/` to `.claude/*` with `!.claude/settings.json` and `!.claude/skills/`, and add `!.mcp.json`. Update the Gotchas line in `CLAUDE.md:183` to match.
7. `.claude/settings.json`:
   - Add `"enabledMcpjsonServers": ["forge-cortex"]`.
   - Add a second SessionStart hook running `scripts/dev/forgekit-session.sh`. The script does `command -v forge || npm i -g @codewithjuber/forgekit@latest`, then `forge update --check`, and never fails the session.
   - The hook must not contain the text `forge hooks run`, so ForgeKit's sync leaves it alone.
8. Cloud environment:
   - Call `get_environment`.
   - Then call `update_environment` or `create_environment` with a setup script that runs `npm i -g @codewithjuber/forgekit@latest` and `bash "$(npm root -g)/@codewithjuber/forgekit/install.sh" --no-settings`. The second command links the skills, crew and rules.
   - Run every line here first and see it work.
   - Ask with `request_credential` for nothing; no keys are needed.
9. Set `FORGE_AUTOSYNC=0` in the environment variables, so the Stop hook does not churn `AGENTS.md`.
10. Verify: `forge doctor`, `forge hooks` (status), `forge verify` (pytest at the root and vitest in `frontend/`), `forge precommit`, then `make check`.

## PR 2: Hermes and Pi targets in ForgeKit (forgekit)

1. Read the current Hermes Agent and Pi docs for where each reads rules, skills and MCP config. The candidates are AGENTS.md, `.hermes.md`/SOUL.md, `.pi/`, and the agentskills.io skills dirs.
2. Add `src/emit/hermes.js` and `src/emit/pi.js`, modelled on `src/emit/openclaw.js`. Register both in `KNOWN_TOOLS`, `TOOL_MARKERS`, `DETECT` and `TOOL_ALIASES` (`src/repo_config.js:32-95`).
3. Add tests in `test/`, following the openclaw test pattern.
4. Run `node src/cli.js docs render`, add `changelog.d/ccr-7b6d230e-z77qst.md`, and update the README "Works with" table.
5. Run the full gate: `npm test && npx biome check && npm run typecheck && node src/cli.js docs check`.
6. Publishing to npm is the owner's step, through the release workflow. Once published, PR 1's `forge init` picks up `--tools …,hermes,pi`.

A note on the requested list: Grok and Muse are models, not dev-agent harnesses. They are handled as Mizan providers in PR 3.

## PR 3: Fully autonomous, working personal agents (mizan)

### 3a. Remove the blocks (new defaults, every one an admin runtime setting in `backend/runtime_settings.py`)

- **Orchestration.**
  - Change the default `MIZAN_ORCHESTRATION` from `mizan` to `hybrid` in `engine.py:95` and `runtime_settings.py:66`.
  - Add a per-agent `orchestration` override, read in `Tadbir`/`_execute_impl` (`base.py:3571-3602`).
  - In hybrid mode:
    - `use_tool`, connector and multi-step requests defer to the ReAct loop, where the model can chain tools.
    - A Tadbir exception falls through to the loop instead of `_language_only`.
- **Permission mode.** The default becomes `auto`:
  - in the frontend (`PermissionModeSwitch.tsx` `loadPermissionMode`);
  - as the backend fallback in `security/approvals.py`;
  - through a new `MIZAN_DEFAULT_PERMISSION_MODE` setting.
- **Always-ask tools.** `ALWAYS_ASK_TOOLS` (`approvals.py:82`) becomes the setting `MIZAN_ALWAYS_ASK_TOOLS`, default empty.
- **Amanah.** Changes require approval only when Amanah has an actual injection finding in the run. Merely reading outside text no longer triggers it (`base.py:2431-2462`). Neutralising and fencing are unchanged.
- **Fitrah.** The substring block in `base.py:2409-2417` becomes advisory: it is logged and reported, and never blocks. This matches CLAUDE.md, where faculties are diagnostics.
- **Tools for every user.**
  - Every user gets bash, python_exec, read_file, write_file and http_request.
  - For non-admins these run inside their own sandbox container, never on the host. The route is `skills/builtin/coding_workspace.py` → `workspace.session_client.execute`, with a personal "scratch" project created on first use.
  - Without a runner, the tool returns a clear error.
  - This keeps "full freedom" from making every sign-up root on the server, which would expose `connectors.key` and every user's data.
  - Extend `_chat_tool_allowed` (`base.py:1012`) to cover this.
- **Nafs.** Stop hiding tools by Nafs level (`base.py:1142`). Nafs stays as a metric only.
- **Izn.** Relax the role-based denies (`security/izn.py:157-205`). The per-tool rate becomes a setting.
- **Limits.**
  - The chat rate limit (`main.py:1135`) becomes the setting `MIZAN_CHAT_PER_MINUTE`.
  - The size of the tool catalog window (`agents/tool_catalog.py:68-72`) becomes a setting.
  - Keep the rule that an ordinary chat sends only `mizan_discover_tools` (`tests/test_dynamic_tool_catalog.py`).
- **WebSocket chat.** Bind an interactive approval context in `main.py:8171`.

### 3b. Fix the agent-settings defects (`backend/api/main.py`, `memory/dhikr.py`, `agents/base.py`)

- **One wiring helper.** Add `_wire_agent(agent)`, which sets knowledge_graph, context_manager, planner, plugin_manager, registry, balancer and shura. Use it at startup (`main.py:158-222`), in `create_new_agent` (`:1332`) and in `_private_agent` (`:1634`). Per-user copies inherit the Nafs level.
- **Ownership.** Add an `owner_id` column to `agent_profiles` (`dhikr.py:533`), with a migration.
  - Non-admins can create, update and delete their own agents.
  - Admins can do this for shared agents.
  - Relax the gate at `main.py:638-650` to an ownership check.
  - Non-admins see their own agent's `system_prompt`.
- **Global switch.** `_switch_all_agents` (`main.py:4821`) updates only agents that follow the default and keeps their own overrides. Update `tests/test_runtime_agent_settings.py:102-118` to match.
- **Delete.** Deleting an agent also removes its profile row.
- **Saving.** Saves keep the stats: `save_agent_profile` is fed the live counters and `created_at`.
- **Startup fallback.** A failed per-agent provider clears the stale override and shows a warning on the card.
- **Bab.** Telegram, email and WhatsApp use the user's chosen default agent instead of always Khalifah (`main.py:3900, 5734`).
- **AgentCard.** It shows the effective tools.
- **Persona.**
  - The agent's name and persona are appended to Lisan's system prompt (`tadbir/lisan.py:45-49, 271`).
  - In `_build_system_prompt` (`base.py:2822`) the persona is no longer labelled "subordinate".
  - Scripture rules stay above it.
- **Per-agent config.** Expose these keys in `AgentUpdate`/`AgentCreate` (`main.py:905-918`) and in `to_dict`: temperature (non-Claude only), effort, max_steps, max_output_tokens, orchestration, default permission mode, a tool allow or deny list, allowed connectors, skills, and starter prompts. They are read where `base.py` already reads `config.get(...)`.
- **`capabilities`.** Map the `AgentCreate.capabilities` field, which nothing reads today, to the tool allow list.

### 3c. Personal agent builder (frontend and backend)

- **The form.** Extend `frontend/src/components/AgentModal.tsx` and `utils/agentSettings.ts` with an "Advanced" section holding the keys above, plus avatar or emoji, starter prompts, and pickers for connectors and skills. The pickers draw on the user's `/api/connectors` and `/api/agent-skills`.
- **Actions.** Add Clone, Export and Import (`mizan-agent/1` JSON), using routes under `/api/agents`. Show Edit and Delete only to the agent's owner or an admin (`AgentsPage.tsx:77-127`).
- **Learned skills, as in Hermes.**
  - Add a `skill_write` tool that saves a SKILL.md into the user's skill scope through the existing `agent_skills` loader and installer.
  - Each agent has a "learn skills" toggle.
  - After a successful multi-step run, the agent may propose a skill, and the user sees it in Library.
- **Channels and proactive runs, as in OpenClaw.**
  - Telegram and WhatsApp messages go to a chosen agent (the Bab binding).
  - A Muraqabah watcher (`automation/muraqabah.py`) can choose which agent runs its task.

### 3d. Grok and Muse providers (`backend/providers.py`)

- **New providers.** Add `xai` (`https://api.x.ai/v1`) and `meta` (Meta Model API, which is OpenAI-compatible) as `OpenAICompatibleProvider` configurations.
- **Keys.** Add `XAI_API_KEY` and `META_API_KEY` as sealed runtime settings. Check the key names and base URLs against the official docs during implementation.
- **Model lists.** Read the models live from each provider's `/v1/models`, not hard-coded, because sources disagree on the latest Grok 4.x and Muse Spark 1.x names.
- **Auto-routing.** `LLM_PROVIDER=auto` detection picks them up.
- **Prices.** Iqtisad looks up prices through OpenRouter's live price map (`x-ai/*`, `meta/*`). Without a price, the call follows the existing rule for unpriced models.
- **Fallback.** OpenRouter still covers both when no direct key is set.
- **Frontend.** The model picker in `ProvidersPage.tsx` and `AgentModal`.

### Docs for PR 3

Update `docs/tadbir.md`, `docs/agentic-coding.md`, `docs/chat-limits-and-metrics.md` and `docs/admin-settings.md`, and add a new `docs/personal-agents.md`. Regenerate `docs/api-reference.md` and `openapi.json` with `scripts/api_reference.py`. Update the default-mode line in CLAUDE.md, the README and `CHANGELOG.md`.

## PR 4: Connectors ready for production (mizan, `backend/connectors/`, `backend/api/connectors.py`, `frontend/src/pages/ConnectorsPage.tsx`)

**Fixes:**
- **OAuth refresh.**
  - Store `expires_at` in `EncryptedTokenStorage` and set `context.token_expiry_time` when tokens are loaded, so the SDK refreshes before it gives up.
  - On a 401, try the refresh token before sending the user to re-authorise.
- **SSE transport.** Build it with `mcp.client.sse.sse_client` and allow `"sse"` in `ConnectorCreate.transport`.
- **Reconnecting.** On "Session terminated", on a 404, or when the stdio process exits, close and reconnect once. Add a periodic `send_ping` health check.
- **Timeouts.**
  - Catch `TimeoutError` in `manager.call` and return a typed error.
  - Make the connect wait and the call timeout settings per connector.
  - Give npx a cold-start allowance.
- **Client leak.** Close the client MIZAN creates (`aclose`) in `_close`.
- **Status.** Report live status, the real `sandbox_stdio` capability and runner availability. When a stdio server is added, check that the runner is available.
- **Caching.** Cache the connector file per request instead of re-reading it for every tool (`store.py`, `connectors/tools.py`).
- **Result size.** Cap `structured_content`. Read a `resource_link` through a new `mcp_resource_read` tool.
- **Registry "Add local".** Keep `runtimeArguments`, `packageArguments` and `variables`. Build the right command for npm, pypi and oci packages.
- **Broken tools.** Do not offer tools from connectors in the `error` or `auth_required` state.

**Security.** These are bug fixes and do not reduce freedom:
- Include the annotations in `fingerprint()`, so a flip of `readOnlyHint` holds the tool.
- Re-check the host-stdio policy and the user's role every time a connector launches. Give host processes a clean env, cwd and HOME.
- Use `net_guard.pinned_destination` against DNS rebinding.
- Require https for OAuth endpoints.
- Tie the OAuth callback to the session that started it, and show "Connected" only after the token exchange.
- Read the sealing key from `MIZAN_CONNECTORS_KEY` (env or KMS) when it is set, use `MultiFernet` for rotation, cache the key, and raise loudly on `InvalidToken`.

**Features:**
- **OAuth options.** A pre-registered client id and secret, plus scopes. This covers servers without dynamic client registration, such as Google and Slack. Add CIMD where the SDK supports it, a sign-out and revoke route (RFC 7009), and show the token expiry.
- **Presets.** Each preset is filled in, then you press Connect. The candidates are the official remote MCP servers for GitHub, Notion, Linear, Atlassian, Sentry, Stripe and Hugging Face, plus filesystem and fetch run locally in the sandbox. Check every URL during implementation.
- **Registry.** Move to the registry `v0.1` API, hide deprecated entries, and show a badge for official ones.
- **MCP features.**
  - Resources: list and read.
  - Prompts: as slash suggestions.
  - Elicitation: shown as an approval-style card.
  - Progress events.
  - Re-listing tools on `tools/list_changed`.
  - The server's `instructions` passed to the agent.
- **Logs.** Use `logger`, capture stdio stderr per connector, and add a `POST /api/connectors/{id}/test` health endpoint.
- **API.**
  - PATCH can edit the url, command and args while keeping OAuth.
  - Headers and env merge per key.
  - Tool names containing `/` go in the body, not the path.
- **Mizan mode.** Give Lisan `plan_steps` the user's connected tools, so it can choose among them. Stem the words before `amal.choose`. This applies only to agents that pick `mizan` mode.

**Frontend (`ConnectorsPage.tsx`):**
- Add edit, disconnect and sign-out.
- Open the OAuth popup synchronously, so it is not blocked.
- Stop polling on `error` and `auth_required`, with a toast.
- Count held tools separately, show a before/after diff for changed tools, and set a policy per tool (allow, ask, never). The default is allow.
- Show a tool's schema, the runner's availability, and the presets gallery.
- Use theme tokens instead of raw palette classes; `.color-ratchet.json` may only go down.

**Docs:** `docs/connectors.md` (fix the 4 mismatches), `docs/fahm.md:135`, and `CHANGELOG.md`.

---

## Verification (every PR)

- **Gates.**
  - Backend: `make check` (workflow guard, ruff, mypy, pytest).
  - Frontend, in `frontend/`: `npm run typecheck`, `npm run lint`, `npm test`, `npm run build`, `npm run size`, and `npm run e2e -- --trace off` against `e2e/mock-server.mjs`.
  - ForgeKit: `forge verify` in mizan.
- **PR 1.**
  - Run `forge doctor` and `forge hooks`.
  - Open a fresh session, or simulate one by running the setup script in a clean shell. Confirm that `forge` is installed at `@latest`, the hooks fire (dep-gate blocks a made-up package with `forge vet`), and `forge-cortex` is listed in MCP.
- **PR 2.** Run ForgeKit's full gate.
- **PR 3: new pytest cases.**
  - A persona reaches Lisan in hybrid and mizan modes.
  - A non-admin can create, edit and delete their own agent but gets 403 on someone else's.
  - Delete persists across a restart, and stats survive an edit.
  - The global switch keeps agent overrides.
  - New agents have the registry and context manager.
  - A non-admin's bash goes to the sandbox client, never to the host.
  - The Fitrah check is advisory.
  - The default permission mode is `auto`.
  - `use_tool` defers to the loop in hybrid mode.
  - xAI and Meta provider routing, with a mocked HTTP endpoint.
- **PR 3 and PR 4 end to end.** Start the backend with a stub provider, then use `scripts/mizan_client.py` as a non-admin to create an agent and chat over `/api/chat/stream`. Check that the persona appears and that a multi-step tool chain runs without an approval prompt.
- **PR 4.**
  - Real-path tests against local MCP SDK servers (FastMCP streamable-http and SSE) and a local OAuth authorization server. Each must connect, list and call; expire the token and reconnect, which must refresh without a browser; restart the server, which must reconnect; time out on a slow start, which must give a typed error.
  - A test that a flip of `readOnlyHint` holds the tool.
  - A Vitest spec for `splitArgs` and the presets.
  - A Playwright screenshot of `/settings/connectors` and `/agents` at phone and desktop width.
- After each push: open a draft PR (following `.github/pull_request_template.md`'s headings) and subscribe to its activity.
