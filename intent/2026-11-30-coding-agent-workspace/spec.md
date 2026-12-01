# Spec: Coding agent workspace

Five phases, each its own pull request (the owner's decision of 1 Dec 2026). The evidence
for each requirement is in `research.md`; the pain it answers is named after it.

## Requirements

### Phase 1. Coding home and live status

- **FR-001**: `/code` without a project is a coding home. Pains: lost sessions, no visibility.
  - **A task box:** "What should MIZAN build?", a project picker and a Start button (the view's one gold action).
    - The picker lists the person's projects, most recently changed first, plus "New project".
    - Start with an existing project opens `/code/<id>` in a new chat and sends the words as that chat's first message.
    - Start with "New project" first creates the project under the name typed, then does the same.
    - With no projects, "New project" is preselected.
  - **Sessions:** the person's chats bound to any project, newest first, up to 30, in three groups.
    - **Needs you:** a live run of the chat waits on an approval or a question (Standup status `needs_you`).
    - **Working:** a live run is working, waiting on a sub-agent, stalled or blocked.
    - **Recent:** everything else.
    - Each row shows the title or first message, the project's name, the last activity and the status in words. It opens `/code/<project>?chat=<id>`.
    - With no sessions the group area says so and points at the task box.
  - **Projects:** the existing project list stays below.
  - **Server:** `GET /api/chat/sessions/list` gains `projects_only=true`: only the caller's chats bound to a project, each with its `workspace_id`. Another person's chats never appear.

  Measured by:
  - an API test of `projects_only`: bound chats only, owner only;
  - a Vitest test of the pure grouping, one case per group plus the empty case;
  - Playwright on desktop and phone: the groups render from the mock, Start sends into a new chat on the chosen project, and axe finds nothing.
- **FR-002**: In a project, the header's Sessions menu lists that project's chats (up to 20, newest first), each with its live status, and marks the current one. "New session" starts a new chat bound to the project. Choosing a chat loads it and puts its id in the URL (`?chat=`). Pain: lost sessions. Measured by Playwright: the menu lists the mock project's chats, switching changes the thread and the URL, and New session clears the thread.
- **FR-003**: A status bar sits over the project's composer, on desktop and phone. It shows what the next message runs with and what the session has cost so far. Pains: unpredictable cost, lock-in, context loss.
  - **Agent, model, effort, mode:** the chat's agent name; the model (the chat's override, else the agent's); the effort; the permission mode.
    - Model, effort and mode each open a menu that changes them for the next message. Model and mode reuse the composer's existing controls.
    - Effort is new: `StreamChatMessage.effort` (`low|medium|high|xhigh|max`) replaces the agent's own effort for that run. A run without it keeps today's behaviour (the agent's effort, else `MIZAN_CHAT_EFFORT`).
  - **Context:** "Context 34% · 68k of 200k", from the latest answer's `usage.context = {used, window}`.
    - `used` is the run's fullest model call: its input tokens plus its cache reads and writes (the fullest, not the last, since a run's last calls are often a helper model's checks; the independent review's finding, 1 Dec).
    - `window` is `providers.model_limits(model)[0]`.
    - Before any answer it reads "Context –".
  - **Cost:** "This chat $0.04" sums the chat's answers' `usage.cost_usd`, prefixed "~" when any of them is estimated. "Today $4.20 left" comes from `GET /api/iqtisad` `remaining_usd.day`. With no daily limit it reads "No daily limit".
  - **Verified:** from `GET /api/workspaces/{id}/checkpoints` `verification`:
    - verdict PASS and not stale: "Verified · N passed";
    - stale: "Changed since verified";
    - a failing verdict: "Verify failed";
    - none: "Not verified yet".

    It refreshes after each answer. It is read-only in Phase 1; a Verify button comes in Phase 3.

  Measured by:
  - backend tests: `usage.context` from a recorded call (with and without cache counts); `effort` binds `AGENT_EFFORT` for the run, and its absence keeps the agent's;
  - Vitest of the pure labels (`contextLabel`, `costLabel`, `verifiedLabel`), one case per state;
  - Playwright: the bar shows the mock's values on desktop and phone, and choosing an effort sends it with the next message.
- **FR-004**: An answer's usage row expands to list its model calls (model, input and output tokens, cost) when the run made more than one (one call is the summary line itself), and links to the run's Katib record. Pain: no visibility.
  - Each top-level run's record id comes back as `usage.run_record`.
  - Settings → Oversight opens that record when the URL carries `?run=<id>`.
  - A stateless or evaluation run has no record and shows no link.

  Measured by:
  - a backend test that a top-level run's usage carries its record id, and that a nested run's does not;
  - Playwright: the link opens the record on the Oversight page.

### Phase 2. Full project configuration

- **FR-005**: `/code/<id>/settings` holds the project's whole configuration, each section saved on its own. Pains: changed defaults, permission fatigue, instructions that do not reach the agent.
  - **General:** name, goal, GitHub link.
  - **Defaults:** model, effort and permission mode, pinned for the project (no default agent: see Clarifications).
  - **Rules:** allow, ask or deny, by tool and glob. A test box answers "would this command ask?" using the server's own `rule_effect`.
  - **Protected paths.**
  - **Instructions:** edit the project's AGENTS.md, with a size meter against the 8 KB that reaches the agent.
  - **Budget:** a cap per run, in US dollars.
  - **Connectors:** on or off for this project, kept as project deny rules on `mcp__<slug>__*` (the slug its tools are named from). Skills per project are deferred.
  - **Network:** a note that the sandbox's allowed hosts are set by the server's administrator (global; no per-project list exists).
  - **History:** each change's receipt (FR-007).

  Measured by API tests for each new field (validation, owner only, 404 for another person's project) and Playwright for each section on desktop and phone.
- **FR-006**: A project's defaults apply to every run on it unless the message names its own: the server fills in the model, effort and mode a request leaves out, and the web app sends the project's mode when none was picked in the chat (never kept as the browser's choice for other chats). The per-run cap joins the agent's own per-run cost limit (`max_run_usd`, `_run_limit_reached`), the tighter one applying: once the run's spend reaches it, the run gets one short wrap-up turn that reports what was done, then stops, and the answer says the project's cap stopped it. There is no cap unless one is set. Measured by run tests: the defaults reach the provider call, and the cap stops a run before its next model call.
- **FR-007**: Every change to a project's settings is a Sakk receipt (`project_settings`, with the changed field names and no values), listed on the settings page with its time. Pain: changed defaults. Measured by an API test that a PATCH writes one receipt per change and the list shows it.

### Phase 3. "Done" you can trust, and context you can see

- **FR-008**: "Verified" appears only with a passing `workspace_verify` result whose tree digest equals the project's current tree. Pain: false "tests pass".
  - A Verify button in the status bar runs it.
  - An answer that says the tests pass, without such a result for the current tree, gets a Sidq finding `unverified_test_claim`. The finding is shown under the answer and never rewrites it.

  Measured by:
  - Sidq unit tests: a claim with no result, a claim with a stale result, and a claim with a fresh passing one;
  - Playwright: the badge in each state.
- **FR-009**: A context card shows the window's tokens by category: instructions, history, tool results held by reference, and images. Compaction steps in the timeline say what was summarised and link to the full turns. Pain: context loss. Measured by a backend test of the breakdown and Playwright of the card.
- **FR-010**: The run shows which project instruction file reached the agent (AGENTS.md, CLAUDE.md or GEMINI.md), its size, and a warning when it was cut at 8 KB. Pain: instructions not reaching the agent. Measured by a backend test with a 9 KB file and Playwright of the warning.
- **FR-011**: An approval card says:
  - what the action changes (files, a push, a pull request, a network write);
  - whether a checkpoint can undo it;
  - why a command was refused, when the command floor refuses it.

  Pain: destructive actions. Measured by unit tests of the effect summary per tool category and Playwright of the card.

### Phase 4. Review and rewind

- **FR-012**: Line comments on the Changes diff are collected and sent to the agent as one message that quotes each line. Pain: hard-to-review diffs. Measured by Playwright.
- **FR-013**: From any turn the person can restore the files, the conversation, or both. Each restore first takes a checkpoint, so the restore itself can be undone. Pain: lost work. Measured by API tests for each choice and the undo, and Playwright.
- **FR-014**: A Review button runs a read-only reviewer sub-agent in a fresh context. It sees the request, the diff and the latest test output, and nothing else. Its findings appear on the diff with their severity, and "Fix this" sends one finding to the agent. Pain: review noise and unreviewed changes. Measured by a run test (plan mode, the inputs given, no write tool called) and Playwright.

### Phase 5. Parallel missions

- **FR-015**: Several sessions can work on one project at once, each on its own copy forked from a checkpoint. A session's changes return through the Changes review, with conflicts shown per file against the project's current files. Nothing merges unreviewed. Pain: parallel agents conflicting. Measured by store tests (fork, a merge without conflict, a merge with conflict) and Playwright.
- **FR-016**: A cap limits how many sessions run at once, per person and per project. Standup shows each mission. Each mission gets an independent review (FR-014) before its merge is offered. Measured by API tests of the cap and Playwright of the board.

## Design

- **Frontend:**
  - `pages/code/CodeHome.tsx` (FR-001) replaces the bare `ProjectList` at `/code` and keeps it as a section.
  - `features/code/sessions.ts` holds the pure grouping and the queries.
  - `features/code/StatusBar.tsx` (FR-003) reads the chat state and three queries: Standup, Iqtisad, checkpoints.
  - `features/code/statusLabels.ts` holds the pure labels.
  - `pages/code/ProjectView.tsx` gets the Sessions menu (FR-002) and the status bar.
  - The usage row's call list and record link (FR-004) live where the answer's usage line renders today.
  - `pages/RunRecords.tsx` opens `?run=`.
- **Backend:**
  - `api/main.py`: the `projects_only` filter; `StreamChatMessage.effort` bound around the run.
  - `memory/dhikr.py`: the `projects_only` filter in `list_sessions`.
  - `api/usage.py`: `context` in the summary.
  - `agents/base.py`: the record id in the result.

  No new route, and no new dependency.
- **Data:** `usage.context`, `usage.run_record` and the `effort` request field are additive. Old answers simply show no context or no link.
- **Later phases** are designed in their own PRs, against this spec.

## Areas of concern

- **Hot files.** `ChatProvider.tsx` (1.7k lines) and `api/main.py` (10.9k lines) are shared hot spots.
  - New state stays out of `ChatProvider` where a query can hold it. The status bar reads what the provider already keeps.
  - The backend changes are a few lines each.
- **Polling.** The home's Standup query polls every 5 s only while the page is visible, and stops on a hidden tab.
- **Privacy.** Every list is the caller's own:
  - `projects_only` filters by owner;
  - Standup's own view;
  - Iqtisad's own summary.
- **Phone.** The status bar wraps to two lines at 390 px, and the menus open as sheets. Checked by Playwright's phone project.
- **Size budget.** The home and the status bar load with the `/code` route. The entry chunk stays inside `.size-limit.json`.
- **Effort on non-Claude models.** `AGENT_EFFORT` already maps to each provider's own field or is ignored. The bar shows the choice, and does not claim the provider honoured it.

## Clarifications

- 2026-12-01: Q: Which defaults can a project hold? → A: Model, effort and permission mode. A default agent is left out: the web app always sends the chat's chosen agent, so a project agent would never apply (a later phase can add it with a per-chat agent picker). A request's own value always wins.
- 2026-12-01: Q: How is the per-run cap enforced? → A: By the agent's existing per-run cost limit (`_run_limit_reached`), with the tighter of the agent's and the project's cap applying: one short wrap-up turn reports progress, then the run stops. No second mechanism.
- 2026-12-01: Q: Connectors and skills per project? → A: Connectors as project deny rules on `mcp__<slug>__*` (the existing rule engine). Skills are deferred: no per-project skill hook exists.
- 2026-12-01: Q: The network allowlist? → A: Deferred. It is global (`MIZAN_SANDBOX_EGRESS_ALLOW` on the runner), not per project, and no API exposes it; the page says so.

- 2026-12-01: Q: Phases and order? → A: All five, in order, each its own PR (the owner).
- 2026-12-01: Q: How do parallel sessions avoid overwriting each other? → A: A copy per session from a checkpoint, merged back through Changes (the owner).
- 2026-12-01: Q: Is the Phase 1 status bar's "verified" read-only? → A: Yes. No route runs ForgeKit verify outside the agent's tool today; the button belongs to FR-008.
