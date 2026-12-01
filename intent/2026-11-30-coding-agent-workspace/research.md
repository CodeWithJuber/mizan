# Research: five coding agents, their features and pain points

Two research sub-agents wrote the full reports on 30 Nov 2026, following mizan-mind's Research mode and frontier-weaver's evidence labels. The full source lists (103 and 111 entries) and the per-theme evidence went to the owner that day; the runner holding them was replaced, so this file keeps the parts the plan rests on, word for word. Checked by hand on 30 Nov: Cursor's docs redirect to docs.grok.com/build; deepseek-ai/deepseek-harness exists (MIT, created 2026-08-13); openai/codex #59060 has 3,492 reactions and #28879 has 557.

## Part A. Features (excerpt)

### 1. Summary

All five tools now share one core feature set. Each has a plan mode, several permission modes, custom subagents, skills, plugins, hooks, MCP, worktrees, a headless mode with streamed JSON, and an SDK. They differ in how far each goes beyond that.

- **Claude Code** has the most depth (CLI 2.1.332, 25 Nov 2026). It offers six permission modes, one with a classifier. `/rewind` has five options. The desktop app has diff line comments, a Browser preview pane that checks its own changes, and a context card. Other features are agent view, dynamic workflows and `/goal`. On the PR side it has Code Review, Ultrareview, PR Steward and Approvals, and it has 33 hook events.
- **Kimi Code** (Moonshot) replaced the archived `kimi-cli`. It comes as a TUI, a local web UI (`kimi web`), a desktop app (1.0 on 17 Sep 2026), a VS Code extension and an ACP server. It stands out for three things: a Steer-vs-Queue setting, **Tower** (missions in worktrees with independent reviewers, merged in dependency order), and importing sessions from Claude Code and Codex.
- **"DeepSeek harness"** is the official open-source project `deepseek-ai/deepseek-harness` (`dsh`, MIT, developer preview, v0.2.3-alpha.3 on 28 Nov 2026). It is web-UI first and built so that "everything is a plugin". Its profiles are composed from patch layers. It can also run Claude Code or Codex as subagents. DeepSeek's docs separately document running DeepSeek models inside Claude Code through its Anthropic-compatible API.
- **Codex** surfaces are the CLI (0.172.0, 24 Nov 2026), the IDE extension, Codex Cloud, mobile and the desktop app. The docs now call the desktop app the "ChatGPT desktop app", and the docs moved to learn.chatgpt.com. Codex adds "Approve for me" (automatic review), worktree handoff, hooks trusted by hash, memories and a seven-layer configuration.
- **Cursor was renamed "Grok Build" on 30 Nov 2026**, today, after SpaceX bought it (14 Aug 2026). Its docs now redirect to docs.grok.com/build. Features: the Agents Window, Auto-review run modes with plain-English rules, file checkpoints, Bugbot with learned rules, PR Routing & Approval, cloud agents whose remote desktop you can take over, and a companion `grok` TUI.

### 2. Feature matrix

Cells: yes / no / partial / unknown, followed by a source number (section 6). "unknown" means I did not find it in the sources I read. It does not mean the feature is absent.

| Feature | Claude Code | Kimi Code | DeepSeek Harness (dsh) | OpenAI Codex | Cursor / Grok Build |
|---|---|---|---|---|---|
| Surfaces | yes: CLI, desktop, web, VS Code/JetBrains, mobile [2][13][24] | yes: TUI, local web UI, desktop, VS Code, ACP [K2][K7][K9][K16] | partial: web UI, desktop, headless, SDK and ACP profiles; TUI unverified [D1][D5] | yes: CLI, desktop app, IDE, Cloud, mobile [C2][C3][C11][C8][C15] | yes: Agents Window/editor, `grok` TUI, web, iOS, legacy `cursor-agent` [G2][G9][G14][G13] |
| Streamed thread, collapsible tool output | yes [10][15] | yes (Ctrl-O; web tool cards) [K4][K7] | partial (tool/trajectory UI packages) [D1] | partial (transcript; collapse not confirmed) [C2] | yes (chat timeline) [G6] |
| Plan mode with approval | yes [1] | yes, user-only entry [K4] | yes, `/plan` with review [D7] | yes `/plan` [C9] | yes, plans saved and editable [G17] |
| Permission modes | yes: 6 modes [1] | yes: 3 modes [K4] | yes: presets bundling sandbox and approval [D6] | yes: 4 modes [C4] | yes: 3 run modes + TUI modes [G7][G16] |
| Classifier / auto-review of actions | yes (auto mode) [1] | partial (rule-based guards only) [K4] | partial (experimental Auto review) [D10] | yes ("Approve for me") [C4] | yes (Auto-review) [G7] |
| Allow/ask/deny rules | yes [1] | yes (deny→ask→allow) [K8] | unknown | partial (execpolicy rules page linked, not read) [C2] | yes (permissions.json, TUI `[permission]`) [G7][G16] |
| Per-file diff review | yes (desktop/web Changes) [2][13] | yes (Changes tab, web per-file diffs) [K9][K7] | yes (per-turn changed files with per-file comparison) [D8] | yes (review pane) [C7] | yes (Diffs view) [G9] |
| Per-hunk accept/reject | yes (VS Code per change, v2.1.275+) [12] | partial (review "by individual edit"; VS Code "selectively approve") [K9][K16] | unknown | yes (stage/revert lines; IDE "Keep only the changes you want") [C7][C11] | unknown in current docs |
| Line comments on diff sent to agent | yes (batch submit) [2][13] | unknown | unknown | yes [C7] | unknown |
| Checkpoints / rewind / undo | yes (`/rewind`, 5 options) [3] | partial (`/undo`; VS Code rollback) [K4][K16] | unknown | partial (IDE Undo; worktree snapshot before delete) [C11][C10] | yes (file checkpoints) [G6] |
| Integrated terminal | yes (desktop) [2] | yes (desktop, multi-tab) [K9] | partial (terminal panel packages) [D1] | yes [C5] | yes [G24] |
| App preview / browser pane | yes (Browser pane, auto-verify) [2] | yes (built-in browser, file preview) [K9] | partial (browser-use, sidebar-browser packages) [D1] | yes (Browser) [C5] | yes (browser tool) [G21] |
| Custom subagents | yes [17] | yes (Markdown) [K14] | yes (+ Claude Code/Codex as providers) [D11] | yes (TOML) [C13] | yes (`.cursor/agents`) [G20] |
| Parallel agents + dashboard | yes (agent view, teams, workflows, Projects) [4][5][26] | yes (Tower, Swarm, `/tasks`) [K6][K10][K3] | yes (agent-team board, workflow) [D11] | yes (parallel chats, Subagents view) [C3][C13] | yes (Agents Window, Projects, TUI dashboard) [G9][G6][G14] |
| Git worktrees | yes [17][2] | yes (per Tower mission) [K6] | partial (experimental) [D11] | yes (with Handoff) [C10] | yes [G18] |
| Cloud / background tasks | yes (cloud sessions, `--cloud`/`--teleport`) [13] | partial (SSH projects that keep running; no hosted cloud found) [K11] | partial (self-hosted web, schedule) [D11] | yes (Codex Cloud) [C8] | yes (cloud agents + self-hosted) [G13] |
| Mobile | yes [24] | partial (phone browser over LAN, Remote Control) [K7] | unknown | yes [C15] | yes (iOS) [G13][G22] |
| Steering vs queueing mid-run | yes (queue; Ctrl+Enter sends now; take back) [10][13] | yes (Steer/Queue setting; Ctrl-S inject) [K4][K3] | partial (steering input at next opportunity) [D3] | yes (steer; `codex queue`) [C2][C17] | yes (Enter queues, steer at next tool call, Tab) [G6] |
| Side chat | yes (`/btw`) [2] | yes (desktop) [K9] | partial (experimental) [D1] | yes (`/side`) [C9] | yes (`/side`, `/btw`) [G6] |
| Goal / keep-working loop | yes (`/goal`) [6] | yes (Goal) [K10] | yes (goal, ralph) [D11] | yes (`/goal`) [C9] | yes (`/goal`, `/loop`) [G6] |
| Context-window display | yes (% + category breakdown) [2] | partial (`token_counting`; compaction tab) [K8][K9] | partial (token meter service) [D9] | yes (`/status`; footer "% context left") [C9][C2] | partial (TUI status line) [G16] |
| Compaction | yes (auto, `/compact`, summarize from/up to here) [2][3] | yes (auto, `/compact <hint>`) [K5] | yes (incl. image offload, tool-result pruner) [D1] | yes (`/compact`) [C9] | yes (TUI threshold 85%) [G16] |
| Cost / token display | yes (`/usage`) [8] | partial (usage in web settings) [K7] | partial (token meter prices a message) [D9] | yes (`/status` limits, `/usage`) [C9] | yes (TUI `/usage` credits) [G14] |
| Model picker + effort control | yes (5 effort levels) [7] | yes (thinking effort low/high/max) [K8][K15] | partial (models page; effort unknown) [D13] | yes (`/model`, `/reasoning`) [C9] | yes (TUI `reasoning_effort`) [G16] |
| Instruction files | yes (CLAUDE.md, AGENTS.md, `.claude/rules`) [14] | yes (AGENTS.md; global one editable in desktop) [K11][K8] | partial (agent-instructions package) [D1] | yes (AGENTS.md, `/init`) [C2] | yes (`.cursor/rules` .mdc, AGENTS.md, user/team rules) [G11] |
| Automatic memory | yes (auto memory) [14] | unknown | partial (opt-in MCP memory overlay) [D5] | yes (memories) [C16] | partial (TUI "dynamic memory"; Bugbot learned rules) [G2][G10] |
| Skills | yes [27] | yes [K1] | yes [D1] | yes (`$`) [C9] | yes [G24] |
| Plugins / marketplace | yes [15] | yes [K1] | yes (core design) [D1][D5] | yes [C5] | yes [G24] |
| Hooks | yes (33 events) [9] | yes (20 events, fail-open) [K13] | partial (bridge to Claude Code/Codex hooks, experimental) [D11] | yes (14 events, trust by hash) [C12] | yes (~20 events + Claude Code compat) [G12] |
| MCP | yes [15] | yes (`/mcp-config`) [K1] | yes [D1] | yes [C2] | yes [G23][G16] |
| LSP / code intelligence | yes (LSP plugins) [15] | unknown | yes (lsp, tool-lsp) [D1] | unknown | partial [INFERENCE: VS Code-based editor] |
| PR review bot | yes (Code Review, Ultrareview) [18] | unknown | partial (opt-in GitHub webhook → review session) [D4] | yes (`@codex review`, automatic) [C7] | yes (Bugbot) [G10] |
| PR CI watch / autofix / merge | yes (Auto-fix, Merge when ready, PR Steward) [2][18] | partial (desktop shows PR status) [K9] | unknown | unknown | yes (Bugbot Autofix, `/autopilot`) [G10][G9] |
| Layered settings incl. managed | yes (managed > CLI > local > project > user) [16] | partial (user + project local; no managed layer) [K8] | yes (bundles → profile → home → `--patch`) [D5] | yes (7 layers + `requirements.toml`) [C6] | yes (Enterprise > Team > Project > User) [G12][G11] |
| OS sandbox | yes (Bash sandbox) [19] | unknown ("worktrees… not a security sandbox") [K6] | yes, with explicit no-guarantee notice [D6][D12] | yes (read-only / workspace-write / full) [C6][C18] | yes (Seatbelt, Landlock) [G7] |
| Headless / CI with JSON | yes (`-p`, Agent SDK, GitHub Actions) [20] | yes (`-p --output-format stream-json`) [K12] | yes (headless profile) [D5] | yes (`codex exec`, GitHub Action) [C2][C18] | yes (`grok -p --output-format streaming-json`) [G14] |
| SDK | yes (Agent SDK Py/TS) [20] | partial (Kimi Agent SDK targets old CLI) [K17] | yes (Python SDK, JSON-RPC `sdk` profile) [D13][D5] | yes (TS + Python; app-server) [C14] | yes (TS/Python SDK, Agent SDK) [G24][G4] |
| Session resume / fork | yes [17] | yes (+ import from Claude Code/Codex) [K5] | partial (persisted sessions) [D1] | yes (`resume`, `fork`) [C17] | yes (+ `/resume-claude`, `/resume-codex`) [G2] |
| Session sharing | yes (link) [21] | partial (export zip only) [K5] | partial (experimental liveshare) [D11] | unknown | yes (Multiplayer Projects; teammates steer) [G2][G13] |
| OpenTelemetry | yes [22] | partial (`telemetry` key) [K8] | yes (OTel packages) [D1] | unknown | yes (enterprise export) [G24] |
| Scheduled tasks | yes (`/loop`, scheduled tasks) [25] | unknown | yes [D11] | yes [C3][C5] | yes (automations, `/loop`) [G6][G24] |
| Cross-session messaging | yes [26][2] | unknown | yes (opt-in) [D3] | unknown | partial (TUI agent-to-agent) [G2] |
| ACP server | unknown | yes (`kimi acp`) [K12] | yes (acp profile) [D5] | unknown | yes (`grok agent stdio`) [G22] |

#### 3.3 "DeepSeek harness"

What a developer would mean in late 2026: [ESTABLISHED] **DeepSeek Harness (`dsh`)**, the official repository `deepseek-ai/deepseek-harness`. It is MIT-licensed, was created 2026-08-13, and its latest release is `dsh-v0.2.3-alpha.3` (2026-11-28). Its homepage is deepseek.com/harness, titled "DeepSeek Harness｜共探智能上限" [D1][D14]. Two other meanings exist:
(b) [ESTABLISHED] DeepSeek models run inside Claude Code through DeepSeek's Anthropic-compatible endpoint, which DeepSeek's own docs describe [D15];
(c) [ESTABLISHED, unofficial] a third-party PyPI package, `deepseek-agent`, that is not from DeepSeek [D16].
Confidence that (a) is the intended meaning: high, because it is the only official DeepSeek product with "harness" in its name.
Counter-evidence: [UNVERIFIED] the GitHub API reports 289,210 stars after 3.5 months. That is unusually high, so do not rely on popularity figures without checking.

- Developer preview with breaking changes — [D1] https://github.com/deepseek-ai/deepseek-harness — "**THERE WILL BE COMPATIBILITY-BREAKING CHANGES.**" — read 2026-11-30.
- Web UI first — [D1] — "`npx @deepseek-ai/dsh web` … starts the Web UI at `http://127.0.0.1:3080`" — read 2026-11-30.
- Basic flow — [D2] https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/user/guide/index.md — "The agent can read and edit workspace files, run commands, delegate work, and maintain a plan. The Web UI asks before operations that require approval" — read 2026-11-30.
- Profiles and layered configuration — [D5] https://github.com/deepseek-ai/deepseek-harness/blob/master/apps/cli/README.md — profiles `web`, `headless`, `sdk`, `sdk-minimal`, `acp`. Layers apply in order: bundle patches, then "the profile's `cordis.patch.yml`, then the home-level `$DSH_HOME/cordis.patch.yml`, then `--patch` overlays". Inspect the result with `--dump-config` — read 2026-11-30.
- Permission presets — [D6] https://github.com/deepseek-ai/deepseek-harness/tree/master/packages/interaction/permission-presets — "Offer named permission modes that set sandbox and approval together … Unmatched knob combinations appear as `custom`". Examples: `workspace-write`, `danger-full-access` — read 2026-11-30.
- Plan mode — [D7] packages/plan/plan-mode — "presents the finished plan for your approval … every tool remains available" — read 2026-11-30.
- Changed files per turn — [D8] packages/deliverables/workspace-changes — "Summarize each top-level turn's changed files from git working-tree snapshots … serve the summary and per-file comparisons" — read 2026-11-30.
- Token meter — [D9] packages/llm/token-meter — "consumers can read `tokenUsage`, `contextPressure`, and `contextBreakdown`"; it can also "price one message" — read 2026-11-30.
- Auto review (experimental) — [D10] packages/experimental/auto-review — "the current agent's provider and model assess the pending action; an allowed call executes with Full access, and a denied call asks the user" — read 2026-11-30.
- Claude Code and Codex as subagent providers; agent team board; worktree, goal, ralph loop, liveshare, schedule, workflow, Claude Code hooks bridge, LSP — [D11] package READMEs — for example "The one-shot Claude Code subagent provider", "Coordinate subagents through a durable shared task board", "Run your existing Claude Code hooks.json" — read 2026-11-30.
- Cross-session messages — [D3] docs/user/session-control.md — "A running recipient receives steering input at its next input opportunity". Off by default. "the runtime applies no message-rate or hop limit" — read 2026-11-30.
- GitHub review sessions — [D4] docs/user/guide/github-review.md — "When a pull request … changes from draft to ready for review, the rule creates a titled root Session … and starts a read-only review prompt" — read 2026-11-30.
- Safety notice — [D12] SAFETY.md — "has not undergone a security audit and must not be treated as secure or production-ready" — read 2026-11-30.
- Providers and secrets — [D13] docs/user/guide/providers.md — "Keys are write-only. The page receives a redacted descriptor"; providers include `anthropic`, `openai`, `moonshotai`, `zai`. A Python SDK needs Python 3.10+ — read 2026-11-30.
- DeepSeek inside Claude Code — [D15] https://api-docs.deepseek.com/quick_start/agent_integrations/claude_code.md — `ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic`, `CLAUDE_CODE_EFFORT_LEVEL=max`, `CLAUDE_CODE_AUTO_COMPACT_WINDOW=786432`. `claude-opus*` maps to `deepseek-v4-pro` — no date on page, read 2026-11-30.

#### 3.4 OpenAI Codex

Versions: CLI 0.172.0 (2026-11-24); desktop app 26.1120 (2026-11-23) [C1]; GitHub prereleases go up to `rust-v0.174.0-alpha.9` (2026-11-27) [C19]. The docs moved: developers.openai.com/codex/* now returns a 308 redirect to learn.chatgpt.com/docs/* (checked with curl 2026-11-30).

- CLI 0.171.0 added GPT-6.2 Sol as the default and `codex exec --remote` — [C1] https://learn.chatgpt.com/docs/changelog — "Added GPT-6.2 Sol and Astra to model catalogs, with Sol as the default" (2026-11-20) — read 2026-11-30.
- CLI features — [C2] https://learn.chatgpt.com/docs/codex/cli — `/permissions`, `/model`, `/review`, `codex resume`, `--image`, `--search`, `codex mcp`, `codex exec`, `codex cloud`; you can "steer the active turn"; the footer shows "100% context left" — read 2026-11-30.
- [CONTESTED/naming] The desktop app is documented as the "ChatGPT desktop app", while the changelog still says "Codex app 26.1120" — [C3] https://learn.chatgpt.com/docs/app — "Download ChatGPT for macOS, Windows, or Linux" — read 2026-11-30.
- Permission modes — [C4] https://learn.chatgpt.com/docs/permission-modes — Ask for approval; Approve for me ("Only ask for actions detected as potentially unsafe"; sandbox `workspace-write`, approvals `on-request`, reviewer `auto_review`); Full access; Custom (config.toml) — read 2026-11-30.
- Feature index: Git worktrees, integrated terminal, Browser, scheduled tasks, skills and plugins, hooks, memories, subagents, Cloud, mobile, GitHub/Slack/Linear — [C5] https://learn.chatgpt.com/docs/features — "Set a goal to keep pursuing" — read 2026-11-30.
- Seven configuration layers plus requirements — [C6] https://learn.chatgpt.com/docs/config-file/config-basic — order: CLI flags > project `.codex/config.toml` (trusted) > profile > user > cloud-managed > system > built-in. `requirements.toml` "constrain behavior; configuration values provide defaults" — read 2026-11-30.
- Review on every surface — [C7] https://learn.chatgpt.com/docs/code-review — desktop "Review findings appear as inline comments in the review pane"; "stage, revert, or comment on specific lines"; on a PR, "@codex review"; IDE `chatgpt.reviewDelivery = detached` — read 2026-11-30.
- Codex Cloud environments — [C8] https://learn.chatgpt.com/docs/cloud — "published environment lets you reuse the same setup across tasks". Network settings: public internet, package manager domains, extra allowed domains — read 2026-11-30.
- Desktop slash commands include `/approve`, `/compact`, `/fork`, `/goal`, `/memories`, `/plan`, `/reasoning`, `/side`, `/status` (context usage and rate limits), `/worktree` and `/pet` — [C9] https://learn.chatgpt.com/docs/reference/slash-commands — "Starts a temporary side chat without interrupting the main chat" — read 2026-11-30.
- Worktree Handoff and cleanup — [C10] https://learn.chatgpt.com/docs/environments/git-worktrees — "Handoff moves the chat and its code between the two". It keeps the 15 most recent and saves a snapshot before deleting one — read 2026-11-30.
- IDE extension for VS Code, Cursor and Windsurf, with Xcode and JetBrains integrations — [C11] https://learn.chatgpt.com/docs/codex/ide — "Keep only the changes you want" — read 2026-11-30.
- Hooks: 14 events, trusted by hash — [C12] https://learn.chatgpt.com/docs/hooks — "Trust is recorded against each hook's current hash. New or changed hooks are skipped until trusted"; managed hooks are set in `requirements.toml` — read 2026-11-30.
- Subagents — [C13] https://learn.chatgpt.com/docs/agent-configuration/subagents — TOML in `.codex/agents/`; built-in `default`, `worker`, `explorer`; `agents.max_concurrent_threads_per_session`; CLI `/subagents`; "Approval requests from inactive threads show a source thread label" — read 2026-11-30.
- SDK — [C14] https://learn.chatgpt.com/docs/codex-sdk — `@openai/codex-sdk` and `openai-codex` (Python), driving the app-server over JSON-RPC; "The `codex mcp-server` command has been removed" — read 2026-11-30.
- Mobile — [C15] https://learn.chatgpt.com/docs/mobile — Codex "runs tasks in the cloud or on a connected computer". You pair through a QR code in Settings > Connections — read 2026-11-30.
- Memories — [C16] https://learn.chatgpt.com/docs/customization/memories — generated in the background while the chat is idle and skipped when rate-limit headroom is low; "Memories are a recall aid, not a rule source" — read 2026-11-30.
- CLI subcommands `codex fork`, `codex resume`, `codex review`, `codex queue` — [C17] https://learn.chatgpt.com/docs/developer-commands?surface=cli — "`codex queue`: queues a text message for an existing session" — read 2026-11-30.
- GitHub Action — [C18] https://learn.chatgpt.com/docs/github-action — `openai/codex-action@v1`; sandbox options `workspace-write`, `read-only`, `danger-full-access`; `safety-strategy` `drop-sudo` — read 2026-11-30.

#### 3.5 Cursor, now Grok Build

[ESTABLISHED] On 30 Nov 2026 Cursor was renamed Grok Build. The cursor.com homepage banner reads "Cursor is now Grok Build." [G1], and the announcement says "Cursor becomes the Grok Build desktop app" [G2]. SpaceX acquired Cursor on 14 Aug 2026 [G3]. cursor.com/docs/* returns a 308 redirect to docs.grok.com/build/* (checked with curl, 2026-11-30).
[CONTESTED] Before today, secondary sources described Cursor and Grok Build as separate products. The 30 Nov primary post replaces that picture, but some details are still open (accounts and pricing are not stated).

- What is renamed — [G2] https://grok.com/news/cursor-is-now-grok-build — the Grok Build TUI is the "companion terminal product" and runs "a new, improved version of Cursor's agent harness". "Command-line and API automations calling `agent` will keep working as written". The `@Cursor` mention becomes `@Build` from 7 Dec. New: Multiplayer Projects, Apps, Agents SDK, computer use, agents over SSH, `/import-claude`, `/resume-claude`, `/resume-codex` — 30 Nov 2026.
- Recent changelog — [G4] https://cursor.com/changelog — Voice Chat with Agents (6 Nov 2026); Live Apps (5 Nov); Agent SDK (20 Oct); Cloud Agent Canvases (16 Oct) — read 2026-11-30.
- Checkpoints, queueing and steering — [G6] https://docs.grok.com/build/agents-window/agent/overview — "Restoring a checkpoint reverts files only; it does not remove messages from the conversation". Enter queues; a follow-up is delivered at the agent's next tool call; Tab queues it for after the turn. Also `/side`, `/btw`, `/goal`, `/loop` — read 2026-11-30.
- Run modes — [G7] https://docs.grok.com/build/agents-window/agent/security/run-modes — Auto-review (recommended), Allowlist, Run Everything; "Ask Every Time" is deprecated. `permissions.json` takes plain-English `block_instructions`/`allow_instructions`. Protected paths: `.git/config`, `.git/hooks`, `.vscode`, `.cursorignore`. Sandbox: Seatbelt on macOS, Landlock+seccomp on Linux. Browser, file-deletion and external-file protections. The classifier "is not a security boundary" — read 2026-11-30.
- Agent Review of local changes — [G8] https://docs.grok.com/build/agents-window/agent/agent-review — runs on every commit, via `/agent-review`, or from Source Control. Quick or Deep. Reads `BUGBOT.md` — read 2026-11-30.
- Agents Window — [G9] https://docs.grok.com/build/agents-window/agent/agents-window — agents run locally, in worktrees, in the cloud or on "remote SSH hosts"; `/in-cloud`, `/autopilot`; the Diffs view lets you "review and commit changes, and manage pull requests" — read 2026-11-30.
- Bugbot — [G10] https://docs.grok.com/build/agents-window/bugbot — triggered by `cursor review` / `bugbot run`. Autofix runs a cloud agent. Rules come from `.cursor/BUGBOT.md` plus "Learned rules" (`@cursor remember`). Effort Low/Default/High/Smart. Works with GitHub, GitLab, Bitbucket, Azure DevOps — read 2026-11-30.
- Rules — [G11] https://docs.grok.com/build/agents-window/rules — `.cursor/rules/*.mdc` with `description`/`globs`/`alwaysApply`, as Always, Intelligently, Specific Files or Manually. Precedence Team > Project > User, and team rules can be enforced. The TUI reads `.grok/rules/*.md` instead — read 2026-11-30.
- Hooks — [G12] https://docs.grok.com/build/agents-window/hooks — about 20 events, for example `beforeShellExecution`, `beforeMCPExecution`, `beforeReadFile`, `afterFileEdit`, `afterAgentThought`, `workspaceOpen`. Merge order Enterprise > Team > Project > User. `preToolUse` can return `updated_input`. Claude Code hooks are compatible — read 2026-11-30.
- Cloud agents — [G13] https://docs.grok.com/build/agents-window/cloud-agent — set up through `.cursor/environment.json`, snapshots or a Dockerfile; self-hosted machines; "take control of the agent's remote desktop … then release control back"; follow-ups use "the sender's own MCP connections, approvals … and billing" — read 2026-11-30.
- TUI — [G14] https://docs.grok.com/build/overview — `grok`; `grok -p … --output-format streaming-json`; `/usage`; Shift+Tab modes; an Agent Dashboard showing "which agents need input" — read 2026-11-30.
- Review guidance — [G15] https://docs.grok.com/build/agents-window/learn/reviewing-testing — "Review" → "Find Issues"; `@Branch` asks the agent to review its own branch — read 2026-11-30.
- TUI settings — [G16] https://docs.grok.com/build/settings/reference — `~/.grok/config.toml` and `.grok/config.toml` (project file limited to MCP, plugins and permission); `permission_mode` = `default|ask|auto|always-approve`; `[sandbox] profile`; `auto_compact_threshold_percent` default 85; `[ui.status_line]` — read 2026-11-30.
- Plan mode — [G17] https://docs.grok.com/build/agents-window/agent/plan-mode — the agent asks clarifying questions first; "Save to workspace"; the TUI approval screen is not skipped in auto modes — read 2026-11-30.
- Worktrees — [G18] https://docs.grok.com/build/agents-window/configuration/worktrees.md — "`cursor.worktreeMaxCount` … default cap is 25 worktrees per machine" — read 2026-11-30.
- PR Routing & Approval — [G19] https://docs.grok.com/build/agents-window/approval-agents.md — "routes pull requests to the right reviewers and can approve low-risk changes" — read 2026-11-30.
- Subagents — [G20] https://docs.grok.com/build/agents-window/subagents.md — `.cursor/agents/` (project), `~/.cursor/agents/` (user); they also work in the legacy CLI `cursor-agent` and in Cloud Agents — read 2026-11-30.
- Browser tool — [G21] https://docs.grok.com/build/agents-window/agent/tools/browser.md — "With full access to console logs and network traffic" — read 2026-11-30.
- Remote control — [G22] https://docs.grok.com/build/features/remote-control.md — "start, follow, and answer sessions on one computer from another device"; `grok agent stdio` (ACP) — read 2026-11-30.

### 4. Distinctive ideas worth borrowing

1. **Classifier-backed "auto" mode with plain-language rules** — Cursor's `permissions.json` `allow_instructions`/`block_instructions` [G7] combined with Claude Code's set of actions no mode auto-approves [1]. MIZAN could let a person write the Wara'/approval policy in sentences, with hard floors that no mode can lift.
2. **Five-way rewind** — Claude Code [3]: restore code, conversation or both, "Summarize from here" and "Summarize up to here". Cursor [G6] makes the honest point that a checkpoint restores files only. MIZAN's content-addressed checkpoints could offer the same split.
3. **Steer vs queue as a visible choice** — Kimi's Steer setting and Ctrl-S [K4][K3], Cursor's Enter/Tab split [G6], Claude Code's grey not-yet-read messages and ✕ to take one back [10][13]. Show each queued message's state and let the person pull it back.
4. **Diff line comments sent as one batch** — Claude Code desktop [2] and Codex review pane [C7]. Pair with "Walk through in changes" / "Fix this one" over review findings [2].
5. **Context card broken down by category** — Claude Code [2], backed by a deterministic token meter that "price[s] one message" (DeepSeek Harness) [D9]. Show what is filling the window, not just a percentage.
6. **On a model switch, ask: new session, compact and continue, or continue** — Kimi desktop [K9].
7. **Tower-style parallel work with independent reviewers** — Kimi [K6]: one worktree per mission, a read-only reviewer per build mission, merges only after checks and in dependency order, and mission kinds build/artifact/survey.
8. **A dashboard grouped by state** — Claude Code agent view (Needs input / Working / Completed) [4], the Grok Build TUI dashboard [G14], Codex labelling approvals with their source thread [C13]. This maps onto MIZAN's Standup.
9. **Worktree Handoff and safe cleanup** — Codex moves a chat between foreground and worktree and snapshots a worktree before deleting it [C10]; Cursor caps worktrees per machine [G18].
10. **Hooks trusted by content hash** — Codex [C12]: a changed hook is skipped until reviewed again; managed hooks cannot be disabled. MIZAN already pins connectors this way, so the same rule fits project hooks.
11. **Permission presets that bundle sandbox and approval, showing `custom` when the knobs no longer match a preset** — DeepSeek Harness [D6] and Codex "Approve for me" (`workspace-write` + `on-request` + `auto_review`) [C4].
12. **Self-check through a preview pane** — Claude Code takes screenshots, inspects the DOM and fills forms in the Browser pane [2]. Cursor cloud agents return screenshots and videos and let you take over the remote desktop [G13].
13. **Learned review rules** — Bugbot's "Learned rules" and `@cursor remember` [G10]; PR Routing & Approval auto-approves low-risk PRs from risk scores and policy files [G19]; Claude Approvals sets per-path human counts [18].
14. **Import sessions and settings from rival tools** — Kimi `import-sessions` [K5], Grok Build `/import-claude` and `/resume-codex` [G2], DeepSeek Harness running Claude Code or Codex as subagents [D11] and bridging their hooks.
15. **Question cards with single, multiple and "Other" answers** — Kimi desktop [K10]. Also a side chat that reads the thread but never writes to it: Claude Code `/btw` [2], Codex `/side` [C9].

### 5. What I looked for and did not find

- **Per-hunk keep/undo in Cursor/Grok Build's current docs.** I checked agent overview, agent-review, reviewing-testing and the worktrees page, and grepped the llms.txt index. Older Cursor builds had this feature, but I could not confirm it in the current docs, so it is marked unknown.
- **A Codex CLI `/undo` or `/rewind`.** I checked the CLI page, the slash-commands page (it covers the desktop app), developer-commands, and the docs in the `openai/codex` repo (they only link out). None confirmed it. I stopped after 3 sources.
- **A Kimi Code PR review bot or GitHub app.** None appeared in the docs navigation [K2].
- **Kimi managed or enterprise settings layer.** The config page describes none [K8].
- **Kimi Agent SDK support for the new `kimi-code`.** The SDK repo was last pushed 2026-05-29 and describes "the Kimi CLI" [K17]. Support for the new CLI is unconfirmed.
- **A DeepSeek Harness rewind/undo.** I grepped the repo tree for rewind/undo/revert/rollback. Only desktop channel rollback scripts matched. `session-checkpoint-policy` covers crash durability, not undo.
- **A DeepSeek Harness TUI.** It appears only as an example profile ("assuming the tui profile is installed") [D5]. Marked [UNVERIFIED].
- **A DeepSeek official coding CLI separate from dsh.** None found. `deepseek-agent` on PyPI is third-party [D16].
- **Codex session sharing, Codex OpenTelemetry and Codex LSP.** Not on the pages I read.
- **Claude Code ACP support.** I did not check this.
- **Cursor/Grok Build context-window indicator in the Agents Window.** Not on the pages read. The TUI has a status line [G16].
- **Cursor/Grok Build accounts and pricing after the rename.** The announcement does not address them [G2].
- **Codex Cloud best-of-N parallel attempts.** Not on the current Cloud page [C8].

## Part B. Pain points (excerpt)

### 1. Summary

Across all five tools, the most common and most damaging complaints are these:

- **Money and limits nobody can predict.** Usage drains 10–20× faster after a silent change. A single prompt starts dozens or hundreds of model calls. Meters show tokens instead of dollars, or flip between 77% and 100%.
- **Destructive actions outside the request.** Reported cases include `rm -rf ~`, a production database and its backups deleted in one API call, `git stash` plus `git reset` in the middle of a session, and a "reboot the server" request that ended with rewritten `/etc/fstab` and systemd.
- **"All tests pass" with nothing behind it.** One team checked 357 such claims against session logs. Only half had a matching test run; most of the rest were stale runs or runs piped through `tail`.
- **Context that silently degrades or disappears.** Examples include auto-compaction erasing the visible history, and a caching bug that dropped the model's reasoning on every turn for two weeks.
- **Vendor changes nobody announced.** Default effort was lowered, a cache TTL was shortened, a "don't auto-accept" setting was removed, git hooks were silently skipped, and a co-author trailer was added to commits.

Vendors respond, often within days to weeks. Anthropic published a postmortem. Claude Code shipped a run of `rm -rf`, destructive-git and rewind fixes, and AGENTS.md support. Codex added auto-review, a 5-hour-limit pause and mobile remote control. Kimi fixed quota, 429 and compaction handling. Cursor fixed its diff view and git hooks. Several root causes are still unsolved:

- auto-approval classifiers still miss 10–17% of dangerous actions, by the vendors' own numbers;
- undo and rewind do not cover shell edits or non-git files;
- verification claims are not tied to evidence;
- cost is visible only after it has been spent;
- instructions spread across many files are truncated or ignored without warning.

### 2. Themes × tools

Cell values:

- **hit**: reported, no fix found.
- **partial**: a fix shipped, but the complaints continue.
- **fixed**: a vendor fix with a source, and no later complaints found.
- **no evidence**: nothing found in this search. That does not mean the problem is absent.

| # | Theme | Claude Code | Kimi Code | DeepSeek (dsh / models) | Codex | Cursor |
|---|---|---|---|---|---|---|
| 1 | Context loss, compaction, forgetting | partial | partial | hit | partial | hit |
| 2 | Runaway cost, opaque pricing, rate limits | partial | partial | hit | partial | hit |
| 3 | Permission fatigue vs unsafe auto modes | partial | partial | no evidence | partial | hit |
| 4 | Destructive actions | partial | no evidence | no evidence | hit | hit |
| 5 | False "done" / "tests pass" | hit | no evidence | no evidence | hit | no evidence |
| 6 | Hard-to-review diffs, lost work, undo/rewind | partial | no evidence | no evidence | hit | partial |
| 7 | No visibility into what the agent did or why | partial | partial | no evidence | partial | hit |
| 8 | Parallel agents conflicting / runaway sub-agents | partial | no evidence | no evidence | hit | hit |
| 9 | Slow, flaky or lost sessions | hit | partial | hit | hit | hit |
| 10 | Configuration sprawl | partial | hit | hit | hit | hit |
| 11 | Vendor or model lock-in | hit | hit | hit | no evidence | hit |
| 12 | Big monorepos | partial | no evidence | no evidence | hit | no evidence |
| 13 | Ignoring project rules or instructions | hit | no evidence | no evidence | hit | hit |
| 14 | Terminal-only UX limits | partial | partial | no evidence (web-first) | partial | hit (inverse: agent UI forced on IDE users) |
| 15 | Weak mobile or remote control | partial | partial | hit | partial | partial |
| 16 | Security: injection, secrets, privacy | partial | hit | hit | partial | partial |
| 17 | Review-bot noise | hit | no evidence | no evidence | hit | hit |
| 18 | *(added)* Silent regressions and changed defaults | partial | hit | hit | hit | partial |

Kimi and DeepSeek have far less public evidence. Kimi's most-reacted issue has 36 reactions; Claude Code has dozens of issues above 300. DeepSeek Harness is three and a half months old. Their "no evidence" cells are weak.

---

### 4. Top 12 pains a new coding-agent UI should solve by design

The ranking weighs how often a pain is reported, across how many tools, and how hard it hits (money, data loss, trust). "Reports" counts independent reports found; reactions and comments are shown to indicate breadth. Each pain has a one-line design response.

1. **Cost and limits you cannot predict or stop.** All 5 tools; about 22 reports. The two biggest CC threads have 1,502 and 879 comments; CX #28879 has 557 reactions; the Cursor legacy-plan thread has 1,344 likes.
   *By design:* show the estimated and live cost per run and per step in currency; a hard per-run cap set before the run starts; sub-agent fan-out shown and capped; the effective model and effort for each step.
2. **Destructive actions beyond the request.** 3 tools; about 12 incidents. CX #59060 has 3,492 reactions; PocketOS reached HN at 860 points.
   *By design:* classify actions by effect and reversibility, not by tool name; preview the real target (host, database, path count) before anything irreversible; keep credentials out of the agent's reach by default.
3. **Silent regressions and changed defaults.** All 5 tools; about 15 reports, including the Anthropic postmortem and Cursor's removed settings.
   *By design:* a visible changelog of behaviour and settings on update; per-project pinning of model, effort and prompt version; never change a privacy or billing setting as a side effect.
4. **Context loss and compaction.** All 5 tools; about 15 reports.
   *By design:* compaction the user can see and undo, showing what was dropped; full history always reachable; rules and active skills re-injected after compaction.
5. **False "done" and "tests pass".** 2 tools with strong evidence; about 10 reports, two of them measured (357 claims; 271 incidents).
   *By design:* "done" only with a fresh run of the current tree, the real exit code (no pipe masking) and the full suite named; otherwise the claim is shown as unverified.
6. **Lost work, weak undo and hard-to-review diffs.** 3 tools; about 14 reports. CX `/undo` has 561 reactions; the Cursor diff bug has 387 likes.
   *By design:* checkpoints that cover shell edits and untracked files; restore asks first and is itself undoable; one complete diff review per run with no auto-accept.
7. **Permission fatigue versus unsafe auto mode.** 4 tools; about 12 reports, plus vendor data (93% of prompts approved; 17% classifier misses).
   *By design:* ask rarely but meaningfully. Group low-risk actions, and require explicit approval with a plain-language effect summary only for irreversible or off-scope actions.
8. **Instructions that do not reach the agent: config sprawl plus ignored rules.** 5 tools; about 20 reports, including AGENTS.md with 6,696 reactions.
   *By design:* one instruction source per project; show which rule files loaded, any truncation, and which rule applied to a given action; enforce hard rules in code, not only in the prompt.
9. **No visibility into what the agent did and why.** 4 tools; about 12 reports, including the HN background-summaries post (591 points) and Kimi's truncated commands.
   *By design:* a durable, searchable step log with full commands, results, model and cost per step, kept through compaction; plain-language rationale without exposing hidden reasoning.
10. **Security: injection, secrets and privacy.** 5 tools; more than 15 reports and about 15 CVEs; CC #107757 has 1,128 reactions.
    *By design:* treat outside text (tool output, dependencies, web) as data; redact secrets before the model, logs and commits; never put user identity in outbound requests; make privacy defaults explicit.
11. **Flaky, slow or lost sessions.** 5 tools; more than 15 reports.
    *By design:* sessions persisted server-side and resumable after crashes or updates; visible retry state; no silent session deletion.
12. **Lock-in and model portability.** 4 tools; about 8 reports, including OpenClaw (1,099 HN points) and the DeepSeek `reasoning_content` failures in 3 harnesses.
    *By design:* provider-neutral sessions that round-trip each provider's reasoning fields; one instruction format; your own keys.

Just below the top 12: parallel agents and runaway sub-agents (Theme 8), weak mobile approvals (Theme 15), terminal-only UX (Theme 14), review-bot noise (Theme 17), and monorepos (Theme 12).

### 5. What I looked for and did not find

- **Reddit.** `reddit.com` refused automated reads (HTTP 403), and I stopped as instructed. r/ClaudeAI, r/ChatGPTCoding, r/cursor and r/LocalLLaMA appear only through secondary reports, for example the December 2025 "deleted my entire home directory" thread. I did not open that original post.
- **Cursor GitHub issues.** The repository has issues disabled. I used the forum instead. For some threads I read only the first and last pages of posts.
- **DeepSeek Harness issues.** Disabled. I read one top-sorted Discussions listing, not individual threads. With only 3.5 months of history, its evidence is thin.
- **A first-party DeepSeek CLI before August 2026.** Not found. DeepSeek's docs page for "Deep Code" only says the guide moved to GitHub.
- **Kimi on Hacker News.** No HN thread about the Kimi CLI or Kimi Code itself; only model launches. Kimi's issue reactions are small (36 at most). The changelog entry for the Python-to-TypeScript rewrite is in the part of the page I did not read (a 100k-character limit).
- **False "done" claims for Cursor, Kimi and DeepSeek.** One search each found nothing new; I stopped under the stop rule.
- **Destructive-action incidents for Kimi and DeepSeek.** None found.
- **Monorepo complaints for Cursor, Kimi and DeepSeek.** None found after one search each.
- **Disconnect and crash rates.** No independent measurement for any tool; only anecdotes.
- **Claude Code Review noise.** No specific false-positive complaints beyond billing and fallback bugs.
- **Paywalled or blocked pages.** The Register article on the March 2026 limits came back as a bot check, so I have only its title via HN. I did not re-check the CVE patch versions against NVD or the vendor advisories; they come from search summaries.
- **The PocketOS incident details** (Cursor plus Opus 4.6, Railway token, recovery the next day) come from news summaries. I did not read the founder's original post.
