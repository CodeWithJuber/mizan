# Oversight: people in the loop

Autonomy is earned, not granted. These controls keep a person in charge of what MIZAN
does; Settings → **Oversight** shows them. They sit beside the gates described elsewhere:
approvals and permission modes ([agentic coding](agentic-coding.md)), Amanah, Wara',
protected paths, Satr, Sakk receipts and Iqtisad's spending limits.

| Control | Where | What it does |
|---|---|---|
| Approval gate | `security/approvals.py` | The agent proposes; a person allows, allows always in the chat, or denies **with a reason** |
| Confidence routing | Fahm, Tabayyun | A request MIZAN does not read decisively, or an action whose reference no one gave, asks a question instead of guessing ([fahm](fahm.md), [tabayyun](tabayyun.md)) |
| Sampled review | Tadqiq | A random 2–5% of zero-call answers is re-asked of a teacher and watched by an e-CUSUM ([tadqiq](tadqiq.md)) |
| Exception queue | held actions | What an unattended run could not do alone waits for its owner, then expires visibly |
| Dual control | `MIZAN_DUAL_CONTROL_TOOLS` | Two different people (the owner and an administrator) allow one action |
| Audit | Sakk | Every tool call, decision, pause and resume is a signed receipt ([sakk](sakk.md)) |
| Audit replay | Katib, `security/katib.py` | Every step of a run, kept for its person to replay and judge sound or flawed |
| Kill switch | Waqf, `security/waqf.py` | Pause everything, a person, an agent or unattended runs; a circuit breaker pulls it |
| Standup | `agents/standup.py` | Every run of a person's agents live: needs you, blocked, waiting, working, stalled, done, sub-agents under their callers |
| Escalation | `security/escalation.py` | A person hands one held action, run or chat to an administrator, who answers once and may deny, never allow |

## Waqf: the kill switch

*Waqf* (وقف) is the pause in recitation. A pause stops runs and hands the work back to
people.

- **Who pauses what.** Administrators: everything (`all`), one person's runs (`user`, by
  user id), one agent (`agent`: every person's copy of it) or every unattended run
  (`unattended`: watchers, schedules, triggers, the queue). Any person: their own
  unattended runs (`own_unattended`).
- **What stops.** A paused run is refused before it starts (`error_code: paused`, the
  pause's reason shown). A run already working stops before its next step: no further
  model call, every tool call refused, and the answer ends with what was done and that a
  person must resume it. Tadbir's recipes go through the same tool path, so they stop too.
- **Resume.** Only a person: an administrator lifts any pause; a person lifts their own
  pause of their unattended runs and the breaker's pause of their own copy of an agent.
  Each pause, resume and repair is a Sakk receipt (kind `waqf`).
- **Circuit breaker.** Counted per person and agent: when 10 or more of the last 20
  top-level runs of one person's copy of an agent failed (an error; a spending limit, a
  pause, a cancel or a person's refusal is not a failure), that copy alone is paused
  (scope `user_agent`, `auto: true`), so one person's failing runs never stop anyone
  else's. The person and the administrators get a note in Sijill. Counts live in memory,
  restart from nothing on resume, and AGI-test runs never count. An unattended run is
  matched to its owner through its approval context.
- **Storage.** `$MIZAN_DATA_DIR/waqf.json`. Anything but a readable list of pauses (bad
  JSON, another shape, an unknown scope, a permission error) pauses everything; it never
  reads as "nothing is paused". While it is unreadable no new pause is written over it:
  an administrator repairs it (`POST /api/admin/pause/repair`), which replaces it with one
  pause of everything to resume once checked.

| Route | Who | Purpose |
|---|---|---|
| `GET /api/admin/pause` | admins | Every pause in force |
| `POST /api/admin/pause` | admins | `{scope, target?, reason}` |
| `DELETE /api/admin/pause/{id}` | admins | Resume |
| `POST /api/admin/pause/repair` | admins | Replace an unreadable list with one pause of everything |
| `GET /api/me/pause` | everyone | The pauses that stop your runs |
| `POST /api/me/pause` | everyone | Pause your own unattended runs |
| `DELETE /api/me/pause/{id}` | everyone | Resume your own pause |

## A Deny with a reason

`POST /api/chat/approvals/{id}` and `POST /api/chat/held/{id}` take `reason` (≤ 500
characters) with a Deny. In a live run the agent reads "The user declined this action.
Their reason: …" and changes course; for a held action the reason is kept with it. The
web chat's **Deny…** opens a box for it.

**Approval fatigue.** When a person has allowed 10 questions in a row, each within 3
seconds of being asked, the next question says so and suggests **Always in this chat**
or a project rule ([rules](coding-workspaces.md#rules)). Nothing is blocked; it is a hint.

## Held actions: an exception queue that never loses a case

- An action past its 24 hours is marked `expired`: it is kept and listed, never run.
- At half its time, its owner gets one reminder (Web Push, Telegram, Slack, WhatsApp);
  an action is marked reminded only once the notice went out.
- `GET /api/chat/held` gives `held` (pending), `expired` (recent) and `backlog`
  (`pending`, `oldest`).

## Dual control

Tools named in `MIZAN_DUAL_CONTROL_TOOLS` (System settings; none by default) run only
after **two different people** allow them: the owner and an administrator, in either
order.

- They never run inside the live run: the call is held with `needs: 2`, even in `auto`
  mode, and refused when no one can be asked.
- The owner decides in the chat or on Telegram/Slack ("Allowed by you. It runs once an
  administrator allows it too"). Administrators see other people's waiting actions,
  with their exact parameters and fingerprint, in Settings → Oversight
  (`GET /api/admin/held/checks`, `POST /api/admin/held/{id}`). No one checks their own.
- A Deny by either ends it. When both allowed, it runs once, **as its owner**, never as
  the administrator.
- Each decision is a Sakk receipt in the owner's chain naming its role (`owner`,
  `checker`) and, for a checker, who it was.

Keep dual control for the top risk tier: it is slow by design.

## Katib: every step of a run, replayed and judged

*Katib* (كاتب) is the scribe: "noble recorders, they know what you do" (82:10-12). Each
top-level run of an agent is kept per person in
`$MIZAN_DATA_DIR/private/<sha256(owner)>/runs.sqlite3`:

- the request, every tool call (its input and result, the hash of its Sakk receipt),
  every model call (model and usage, never the prompt), and the answer or the error;
  every text is cut at 4,000 characters and has its secrets covered by Satr;
- steps are hash-chained (each step's SHA-256 covers the one before) and written as the
  run works: the run's row first (`running`), then each tool call as it finishes, by one
  writer thread in order, so a run never waits on the disk and a run cut off by a crash
  or restart keeps every step it took. A `running` record no live run of this server
  owns reads as **interrupted**. A changed, removed or unreadable step shows as "Record
  changed" when the run is opened;
- delegated agents and sub-agents add their steps to the run that called them.

Settings → Oversight → **Your recent runs** (and Agents → Standup) opens a run step by
step. **Play** shows its steps at their recorded pace, 1x to 8x (a pause longer than 3 s
is cut short), and a bar lists the moments worth a look: each failed tool call, the same
tool failing three times in a row, a denied or held action, and a wait of 30 s or more
between two steps; choosing one jumps to its step (`frontend/src/utils/replay.ts`). A run
is marked **sound** or **flawed** with a note (`GET /api/runs`, `GET /api/runs/{id}`,
`POST /api/runs/{id}/verdict`). A flawed run is an Islah correction signal and stays
listed (`GET /api/runs?verdict=flawed`) as a candidate for an Ibrah regression task;
turning one into a task needs a scoring rule a person writes, so none is made by itself.

**From an answer to its run.** A top-level run returns its record's id as
`usage.run_record` (none for a stateless run or a sub-agent). **Sources and checks**
under the answer links to Settings → Oversight `?run=<id>`, which opens that run first,
under **This run**, whether or not it is among the recent ones.

**Continuing an interrupted run.** An interrupted run of yours shows **Continue in its
chat**; the chat then offers **Continue the run**, which sends the run's request again
with `continue_run` (a button, never words). The new run is told which tool calls
finished. A finished call that may have changed something (any tool that is not a read)
is answered once from the record when the new run asks for exactly it again (same tool,
same parameters' SHA-256), so a payment or a message is never repeated; asked for a
second time, it is a new action. Reads (a file, a page, a test run) run again, since
what they read may have changed, and a call that failed or never finished may run again
(`agents/siyaq.py`). Only your own interrupted run in that chat can be continued, and
not one whose record was changed after it was written (404 otherwise).

**Sampled review.** With `MIZAN_REVIEW_RATE` (0 to 1; 0, off, by default), that share of
runs is picked when it starts, but only people who chose `review: on`
([consent](consent.md)) are ever reviewed: administrators see their picked runs not yet
judged and a scorecard of verdicts per agent (`GET /api/admin/reviews`), open one
(`GET /api/admin/reviews/{owner}/{id}`) and judge it (`POST …/verdict`). Anyone else's
runs answer 404 to an administrator.

Only the person's own **flawed** verdict is an Islah signal on their account; an
administrator's verdict is kept on the run and counted in the scorecard.

Nothing is kept for stateless runs (evaluations, `stateless: true` chats) or with
`MIZAN_RUN_RECORD=off`. A record is the person's own account of what was done, like the
chat's messages, so `learning: off` does not stop it. Runs older than
`MIZAN_RUN_RECORD_DAYS` (30) are pruned every day for everyone, and erasing a chat (Mahw)
erases its runs; a run with no chat (an API task) goes only at its days' end.

## Escalation: ask an administrator

A person may hand one case up with a note: **Ask an admin** on an action MIZAN held for
them (in the chat's held-action card) or on one of their runs (Settings → Oversight →
Your recent runs), or a chat of theirs (`POST /api/escalations` with `kind` `held`, `run`
or `chat` and the id; only the person's own held action, run or chat is accepted, else
404; one open case per subject, at most 20 open at once). Opening it is their consent
for administrators to see that one case while it waits for an answer, and nothing else:

- a held action: its tool, reason, status and parameters, with secrets covered by Satr;
- a run: its Katib record, step by step;
- a chat: its 30 latest messages (secrets covered, each cut at 2,000 characters) and its
  runs.

Once the case is answered or closed, administrators no longer see its context (404).

Administrators are told (Bab notices and the live learning record) and see the waiting
cases oldest first under **Questions from people** (`GET /api/admin/escalations`,
`GET /api/admin/escalations/{id}`). They answer once (`POST …/{id}/answer`; the case is
claimed before anything else, so two administrators never both answer); for a held
action still waiting they may also deny it for its person, which is claimed like the
person's own Deny
(the reason reads "An administrator: …") and written as a Sakk `held_decision` receipt
with `via: escalation` and the administrator's id. If the person decided it in the
meantime, the answer is kept without the deny (`note` says so). An administrator can
never allow an action on someone's behalf; a tool two people must allow goes through dual
control.

The person is told the answer (Bab, live record), reads it under **Asked of an
administrator** (`GET /api/escalations`) and closes it (`POST /api/escalations/{id}/close`).
Cases live in `$MIZAN_DATA_DIR/escalations.db`, each with the chat it is about, so erasing
the chat (Mahw) erases them, including cases about its runs and held actions. Answered and
closed cases are pruned after 90 days, every day.

## Standup: every agent live

Agents → **Standup** shows each run of your agents while it works, like a team's
standup: what it is doing now (the tool in progress and what it is about: a file's name,
a command's first word, a site's host), for how long, how many tools it ran and how many
failed, the tokens it used, and the sub-agents it called under it (`GET /api/standup`,
`agents/standup.py`). Its status comes from rules over what MIZAN already knows, never
from a model, so watching costs no tokens:

| Status | When |
|---|---|
| needs you | An approval or a question waits in its chat |
| blocked | Paused (Waqf), or the same failure came back three times in the last minute (Tawbah) |
| waiting | It called a sub-agent (`subtask`, `delegate_task`) that still works |
| working | A tool is in progress, or it made progress in the last two minutes |
| stalled | Running, but no progress for two minutes or more |
| done | Ended (complete, failed, stopped); kept on the page for five minutes |

**On your computer.** `scripts/standup_reporter.py` (standard library only) runs on the
computer where you use Claude Code or the Codex CLI. It reads their session files, read
only, works out each session's status by the same kind of rules, and sends it every 5 s
to `POST /api/standup/external` with your `MIZAN_API_KEY`; the Standup shows each computer
that reported in the last two minutes. What leaves the computer by default: the source, a
digest of the session id, its folder's name, its status, the tool in progress, timings
and sub-agent counts; never a prompt, an answer, a file or a command. `--details` adds
the session's title and what the tool is about (a file's name, a command's first word);
`--hide-names` sends folder names as digests; `--once` prints a report and sends nothing.

| Source | Where | How the status is read |
|---|---|---|
| Claude Code | `$CLAUDE_CONFIG_DIR` or `~/.claude`: `projects/<folder>/<id>.jsonl`, `sessions/<pid>.json`, `<id>/subagents/*.meta.json` | A tool call with no result yet: AskUserQuestion or ExitPlanMode = needs you, Task/Agent = waiting, any other = working (stalled after two quiet minutes); a limit, login or API error as the last word = blocked; the turn ended = idle; a running session's own status file when it says busy or waiting |
| Codex | `$CODEX_HOME` or `~/.codex`: `sessions/**/rollout-*.jsonl` | A turn is open between `task_started` and `task_complete`/`turn_aborted`; a call without its output is the tool in progress; sub-agents by `parent_thread_id`. Codex writes no approval request to this file, so a call waiting for your approval shows as stalled after two quiet minutes, never as needs you |

The session formats are not published by either vendor; the reporter reads what their
files hold today and leaves out what it cannot read. Every text a report carries is
covered by Satr on the server, and reports live only in memory.

**In VS Code.** `vscode-extension/` is a small extension (plain JavaScript, no
dependencies) that shows the same Standup in a VS Code sidebar, with a status bar count
of what needs you ("MIZAN: 1 needs you · 2 working"). Set the server (**MIZAN: Set server
address**; https, http only for localhost) and the key (**MIZAN: Set API key**, kept in
VS Code's secret storage); it reads `GET /api/standup` every 5 s, refuses redirects, and
"Answer in the chat" opens that chat in the browser. Build it with `npm run package`
(`@vscode/vsce`, a `.vsix` to install with **Extensions: Install from VSIX…**); it is not
published to the Marketplace. `npm test` runs its tests with Node's own runner.

Below the live runs are your runs of the last 12 hours from their records (Katib), each
replayable. Nothing is written to disk by the standup; evaluation runs are not shown.
Administrators see everyone's live runs (`GET /api/admin/standup`) as status, agent,
tool name, timings and counts, with the person's name, never their words: no request,
no chat, nothing a tool call was about.

