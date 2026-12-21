# Agentic coding, approvals and preview

A chat can work on a coding project the way a coding agent does. It reads files,
searches them, edits them in place, keeps a plan, and asks before it changes
anything you did not allow. Every tool call passes Fitrah, Izn, Amanah and
approvals, and leaves a Sakk receipt.

Who does the work depends on the request ([Tadbir](tadbir.md)). MIZAN's own
recipes build and edit small projects themselves (`build_project`,
`edit_project`). A request beyond them is given to the model with the
project's tools only (see [Coding beyond MIZAN's recipes](#coding-beyond-mizans-recipes)).
In `hybrid` and `llm` modes the model-driven ReAct loop
(`BaseAgent._agentic_loop`) also takes what Tadbir does not recognise.

## Tools

When a chat is bound to a project (`workspace_id`), the agent gets these tools:

| Tool | What it does |
|------|--------------|
| `workspace_read` | Read a file. `offset`/`limit` return numbered lines for large files. |
| `workspace_edit` | Replace an exact snippet. It must match once unless `replace_all` is set. A hash lock refuses an edit if the file changed in between. Returns the diff. A file with CRLF line endings keeps them; text not found says which lines come closest. For a local (weak-tier) model, served by Ollama or MIZAN's own model, text not found exactly may still land on the one block it clearly means (whitespace squashed, or similarity ≥ 0.8 and 0.05 ahead of the next block, re-indented to fit); two candidates are refused, never guessed. |
| `workspace_write` | Create or overwrite a whole file. |
| `workspace_glob` | Find files by pattern (`src/**/*.tsx`). |
| `workspace_grep` | Regex search across the project. Bounded: 300 matches, no nested quantifiers, binary files skipped. Like `workspace_glob` it never follows a symlink or reads a special file (skipped, not an error) and skips `node_modules`, `__pycache__`, `.venv`, `venv`, `dist`, `build`, `.next` and `.cache` unless the pattern names that folder. |
| `workspace_run` | Run a command in the isolated runner (see `coding-workspaces.md`). Without a selected project it runs in the user's private Scratch project. |
| `workspace_sandbox` | Start, stop or inspect the project's server sandbox session; run a dev server and get its preview URL (see below). |
| `workspace_checkpoint`, `workspace_diff` | Keep a checkpoint (the 30 latest are kept; see `coding-workspaces.md`) and review changes against one. |
| `workspace_git` | `status`, `diff`, `log`, `init` or a local `commit`; no remote operations. The three reads lock nothing and write nothing back. |
| `workspace_artifact` | Publish a project file (code, HTML, Markdown or a raster image) as a saved artifact in the chat. |
| `workspace_verify` | Run the project's own tests with ForgeKit (`forge verify`) in its sandbox: the verdict (`PASS`, `FAIL`, `INCOMPLETE`, `NOT_CONFIGURED`, `SUSPECT`), each test command with pass/fail counts, and the digest of the files it tested; the verdict is kept with those files and goes stale on the next edit (see `coding-workspaces.md`). Asks like `workspace_run`: it runs the project's code. |
| `workspace_impact` | The files an edit to a `symbol` or `path` will probably touch, from ForgeKit's code graph (`forge impact`). A read: it runs none of the project's code, and git never reads the project's config (see `coding-workspaces.md`). |
| `workspace_docs_check` | The docs the uncommitted changes made stale (`forge docs sync` against the project's git `HEAD`). A read, like impact; needs the project's git history. |
| `workspace_lsp` | Ask the language server about a Python, TypeScript or JavaScript file: `diagnostics` (type errors and warnings), or `definition`, `references`, `hover` at a 1-based `line` and `character`. pyright and TypeScript 7's `tsc --lsp` in the sandbox; a read: static analysis that runs none of the project's code (see `coding-workspaces.md`). |
| `workspace_list`, `workspace_tree`, `workspace_create` | List projects, show a project's files, create one. `workspace_hardware` (administrators) reports the backend's CPU, memory and disk. |
| `todo_write` | Keep a short plan. It is saved per chat and shown live in the UI. |
| `web_search`, `web_browse` | Search the web and read a page. Fetches resolve DNS and refuse private, loopback and metadata addresses on every redirect. |

Three rules hold for every tool call the model chooses (Harness Engineering port):

- **Arguments are checked against the tool's own schema** before it runs
  (`agents/tool_args.py`): harmless drift is repaired (`"42"` to 42, `"true"` to
  true, 7 to `"7"`); a missing or unknown argument, a wrong type or a value outside
  an `enum` goes back to the model as an error result and nothing runs.
- **A file is read before it is changed.** `workspace_edit` or `workspace_write` of
  an existing project file needs a `workspace_read` of it in the same run (its own
  earlier write or edit counts), and the file must not have changed since (SHA-256);
  otherwise the model is told to read it first (`read_first`). A new file needs no
  read, and MIZAN's own recipes are not held to it.
- **Reads run together, changes one at a time.** Consecutive calls that only observe
  (and never ask anyone) run at once in every mode; each call that may change
  something, discovery, a connector tool and a read that carries data out
  (`http_get`) runs alone. Results keep the order the model asked.

The tool window grows while a project is bound, to every project tool plus
discovery and one more (at least 16 tools) within 32 KB. An ordinary chat still
sends only `mizan_discover_tools`.

Project limits can be raised with `MIZAN_WORKSPACE_MAX_FILE_BYTES` (max 8 MiB),
`MIZAN_WORKSPACE_MAX_PROJECT_BYTES` (max 100 MiB) and
`MIZAN_WORKSPACE_MAX_FILES` (max 5000).

## Permission modes (Izn approvals)

The chat request carries `permission_mode`. The UI's **Mode** selector sets it. A chat
that sends none (an older client, the WebSocket chat) gets its agent's own
`settings.permission_mode`, else the server's default, `MIZAN_DEFAULT_PERMISSION_MODE`
(`ask` unless an administrator changes it; a value that is not a mode is a 503
`config_invalid` naming the setting, never a quiet `auto`; `GET /api/auth/me` returns it as
`default_permission_mode`, so the UI starts there). Every web and WebSocket chat now
binds an interactive approval context, so a tool that asks is asked, not refused.
The selector remembers its last pick in this browser for the next chat, except Full auto
(`auto`): it is for the chat it was picked in, and a new chat starts from the default again
(`frontend/src/utils/permissionMode.ts`).

| Mode | Behaviour |
|------|-----------|
| `auto` | Every permitted tool runs without prompts. |
| `auto_edits` | Project edits run. Commands, external writes and unknown tools wait for you. |
| `ask` (default) | Every tool that changes something waits for you. |
| `plan` | Read-only tools only. The agent proposes changes instead of making them. |

These actions ask in every mode, `auto` included, even after an `always`, and
are held for the owner when no one is watching the run:

- `workspace_pull_request`, which opens a pull request on GitHub for you
  (`approvals.ALWAYS_ASK`, [coding workspaces](coding-workspaces.md#github));
- `calendar_add_event` and `todo_add`, which add to your calendar or to-do list
  (`approvals.ALWAYS_ASK`, [calendar](calendar.md#writes-are-asked-first));
- `send_sms` and `place_call`, which text or call someone for you through Twilio,
  the card showing the number, every word and the cost (`approvals.ALWAYS_ASK`,
  [phone](phone.md));
- a tool an administrator named in `MIZAN_ALWAYS_ASK_TOOLS` (empty by default;
  `shahid_submit`, which sends something to a site on your behalf, is the
  usual one to name: [Shahid](shahid.md));
- a change the model chooses after Amanah **found** instructions aimed at the AI in
  outside content the run read (a page, a file, a tool result, pasted text):
  [Amanah](amanah.md). Reading outside content, or attaching an image, with no
  finding asks nothing extra;
- an install of a package Wara' doubts: new, with few versions, its name one slip
  from a popular package ([Wara'](wara.md)). A package no registry has, or one OSV
  lists as malicious, is refused outright; a registry that cannot be reached never
  blocks;
- a `workspace_write` or `workspace_edit` to one of the project's protected paths
  (`.env`, `.env.*` but not `.env.example`/`.sample`/`.template`, `*.pem`, `*.key`,
  `id_rsa*`, `.git/**` at any depth, `.github/workflows/**` by default;
  each project keeps its own list: [coding-workspaces.md](coding-workspaces.md)).
- every change a saved recorded skill makes while MIZAN replays it
  (`approvals.asking_first()`, a project's allow rule included; a step's category is
  read from its filled arguments, never only from the saved draft; with no approval
  context no changing step runs and the agent answers instead:
  [skill-recorder.md](skill-recorder.md#running-a-saved-recorded-skill)).

With no approval context (an internal caller that binds none), each is refused
instead of asked. The prompt's `reason` says which of them asked. For the tools of
the first four (`approvals.always_ask_tools()`: `ALWAYS_ASK` and
`MIZAN_ALWAYS_ASK_TOOLS`), `approval_request` carries `always_asks: true` and the
card offers no **Always in this chat**, since it would never be used; it says that
MIZAN asks every time instead. An "always" sent for one anyway is an Allow of that
one call and keeps nothing, and a grant kept for such a tool (from before an
administrator named it) is never used and is removed when a chat meets it, so the
tool does not run on it once it is taken off the list.

Two more guards act on every tool call, whatever the mode:

- **Satr** covers secrets in a tool's output (keys, tokens, passwords, private keys)
  as `[redacted:<kind>]` before the model, the history, the live events or the
  receipt see it ([Satr](satr.md)). A write that would put such a placeholder where
  the file holds a secret is refused, so a covered secret is never overwritten.
- **Tawbah** counts failed tool calls by signature within one run (the tool, the
  error's class, the message with numbers, paths and ids taken out). The third
  identical failure closes that path: the model is told it failed three times the
  same way and must change approach, the diagnosis is kept (`result.tawbah_loops`),
  and where `MIZAN_LISAN_MODELS` lists the run's model, the rest of the run uses the
  next stronger one (Wazn). Tawbah also counts **repeats**: the same batch of tool
  calls with the same inputs asked for again in a row, whatever its result. The third
  gets a note that repeating it will not change the result; the eighth is not run,
  the run takes no more steps (one tool-less turn reports what it found) and
  `result.tawbah_loops` records `{"kind": "repeat"}`. Reading a file again after
  changing it is not a repeat.
  Successful edits are counted per file too: the 4th, 8th, …
  edit of one file carries an `edit_loop` note to reconsider the approach
  (`MIZAN_EDIT_LOOP`).

The model-driven loop also gets a few notes that never block anything
([harness.md](harness.md)): a coding request on a project starts with one fenced block
on the project (its files, manifests, test command and sandbox tools), and a run on a
project has build/verify guidance in its system prompt; each successful edit of a
Python, JavaScript or TypeScript file gets fast diagnostics from the project's live
sandbox session (`diagnostics` on the result); budget warnings at 50/75/90% of the steps
or the run's time; one checklist turn (PreCompletion) before the final answer of a run
that changed something it has not checked (a passing `workspace_verify` or test run
after the last change is the check), its withdrawn draft taken off the screen too
(`chat_retract`); one effort step more for planning and verification on Claude models;
and long tool results shortened to excerpts keep a `ref` that `read_result` reads whole,
middle included.

A project's own **rules** can allow, ask or refuse a tool for matching commands or
paths (`deny` holds in every mode, `auto` included):
[coding-workspaces.md](coding-workspaces.md#rules).

**The hard floor.** A command line that would wreck a machine is refused in every
mode, under any rule and after any "Always", for every tool that runs one (`bash`,
`workspace_run`, `workspace_sandbox serve`, `run_tests`, `lint_code`,
`git_operation`): a recursive delete of `/`, `~`, `$HOME` or a system folder, a fork
bomb, `dd` or `mkfs` on a disk, shutdown and reboot, `chmod -R` of `/`, and
overwriting the system's account files. A download run by a shell (`curl … | bash`) is
not on the floor: Wara' asks the person on every call ([wara.md](wara.md)). It reads the program a
command really runs, whatever path names it (`/sbin/reboot`) and past `sudo -n`,
`env FOO=1`, `timeout 5` and similar wrappers, and also the scripts a command runs
(`sh -c '…'`, `eval`, `$(…)`, backticks). Cheap disguises are undone first (`r\m`,
`r''m`, `${IFS}`, `$'…'`, `{rm,-rf,/}`). It is a seatbelt, not a sandbox
(`backend/security/shell.py`, ported from the Harness Engineering reference harness and
hardened after review).

**Commands that only read.** `workspace_run`, and `bash` for everyone but an
administrator (both run in the person's own sandbox), treat a command made only of
known read-only commands as a read: it asks no one and plan mode allows it. That is
`ls`, `cat`, `head`, `tail`, `wc`, `grep`, `diff`, `tree` and the like, and
`git status`, `diff`, `log`, `show`, `blame`, joined by `&&`, `;` or `|`, with every
path inside the project. A path outside it (absolute, `~`, `..`), anything the shell
computes (`$(…)`, backticks, `eval`, `$VAR`) or output written to a file makes it a
command that may change something. An administrator's host shell is never read this
way: relative paths there are the server's own files.

### Host tools for everyone, in their own sandbox

`bash`, `python_exec`, `read_file`, `write_file`, `list_files`, `http_get` and
`http_post` are offered to every signed-in user, not only administrators. For an
administrator they act on the backend host as before; an administrator's `bash`
runs with no credential-named variable (`*KEY*`, `*TOKEN*`, `*SECRET*`, `*PASSWORD*`,
`*AUTH*` …) in its environment, in its own process group that is killed whole when its
timeout (at most 60 s) passes, and keeps the start and the end of long output. For
everyone else they never touch the host:

- `bash` and `python_exec` run in the user's own sandbox session
  (`workspace.session_client`): the chat's project, or their private Scratch project
  when the chat has none, started when it is not running. A runner without
  sessions runs them as one-shot isolated jobs. With no runner the tool says
  "Sandbox runner is not available on this server; ask the admin to set it up
  (docs/runner-setup.md)".
- `read_file`, `write_file` and `list_files` work on that project's files (synced with
  a running session before and after).
- `http_get` and `http_post` go through the connectors' `net_guard`: public
  addresses only, every redirect checked again, so no one reaches this server's own
  network (other containers, metadata services, `connectors.key`).

A tool that waits for you emits an `approval_request` event. Answer it with
`POST /api/chat/approvals/{id}` and `{"decision": "allow" | "deny" | "always"}`.
No answer within 10 minutes counts as deny. `GET /api/chat/approvals` lists
pending requests. Izn rules that return `APPROVAL_REQUIRED` now prompt you the
same way instead of failing.

- **Reads never ask.** `workspace_git` `status`/`diff`/`log` and
  `workspace_sandbox` `status`/`logs` only observe, so they run without a
  prompt, in plan mode too. The other actions of those tools still ask.
- **"Always" lasts the chat.** It is kept for the chat's later messages
  (`chat_always` in `held_actions.db`) and allows one action of an action tool
  (`workspace_git:commit`), not the whole tool. For a tool that runs a command line
  (`bash`, `workspace_run`, `workspace_sandbox`) it allows the kind of command you
  approved: "Always" on `npm test -- --watch=false` allows `npm test …`
  (`workspace_run:^npm test`) but not `npm publish`; for `git`, `npm`, `pip`,
  `cargo`, `docker`, `make` and similar tools the first two words are the kind
  (three for `gh`). Shells and interpreters (`python`, `node`, `awk`, `sed` …),
  wrappers that run another command (`sudo`, `env`, `timeout`, `nice`, `xargs` …),
  `rm`, `mv`, `curl` and the like, a command that starts with `VAR=value`, and one
  with an option among the words that name its kind (`git -c …`, `make -C dir`) are
  allowed only as the exact text approved (`workspace_run:=rm *.pyc`), and a command
  the shell computes, expands (`$VAR`) or redirects is allowed once and granted
  nothing. A grant of the
  whole shell tool made before this change no longer covers commands, so you are
  asked again. `GET /api/chat/{id}/always`
  lists what you allowed; `DELETE /api/chat/{id}/always/{key}` takes it back,
  also for a run going on now. Erasing the chat erases them. When the store
  cannot be opened (`MIZAN_DATA_DIR` not writable), the chat still runs with no
  remembered grants, so you are asked again; it is never refused for this.
- **The prompt shows the change.** For `workspace_edit` and `workspace_write`
  the request carries `preview {path, diff, truncated, new_file}`, the diff the
  change would make, worked out without writing anything.

Requests without `permission_mode` from an interactive caller get the default mode
described above.

### Runs no one is watching

Watchers, schedules, triggers, queued tasks and messages from the outside
channels (Telegram, email, WhatsApp: [Bab](bab.md)) run while no one can
answer a prompt in the middle of the run. They act as their owner (the
watcher's owner, the queued task's sender, the linked account's user, or the
schedule's or trigger's owner) through that owner's own gates. A queued task
or a scheduled job may work on one of its owner's coding projects, or on a
fresh copy of it, bound as a chat turn binds one
([automation.md](automation.md#on-a-coding-project)). Every action that needs
a person is **held** instead of run:

- What goes ahead: reading, private project edits, and programs in MIZAN's
  isolated sandbox (`workspace_run`, and ForgeKit's `workspace_verify`, which
  runs the project's tests there).
- What is held: host commands, outside writes, connector actions, anything
  Izn asks about, and anything Amanah marked tainted.
- Each held action is stored with its exact parameters and their SHA-256
  (`$MIZAN_DATA_DIR/held_actions.db`) and expires after 24 hours. One past its time is
  marked `expired` (kept and listed, never run), and its owner is reminded once at
  half its time ([oversight](oversight.md)).
- A watcher's notice says what waits and shows **Allow once / Deny** under the
  message, with **what it will do**: the exact parameters and the first 12
  characters of their SHA-256 (the fingerprint). Allow is offered only once
  every parameter can be read there. `GET /api/chat/held` lists your held
  actions with their parameters.
- `POST /api/chat/held/{id}` with `{"decision": "allow" | "deny", "reason"?}` decides one.
  Add `"params_sha256"` (the fingerprint or the full digest) and the decision
  holds only for exactly the parameters you were shown; the web app and
  Telegram always send it. The Sakk receipt of the decision names the digest.
  It is accepted once, only from the owner, only before it expires, and only
  if the stored parameters still match their digest. An allowed action runs
  exactly as it was held, through your own agent, and its result is posted
  to the chat. Your decision approves that one call (tool plus parameter
  digest) and nothing else, so Izn does not ask again for it.

Pending approvals are held in process memory, so the backend must run a single
worker. The production image already does (`uvicorn --workers 1`).

## Live activity events

The chat stream (SSE and WebSocket) carries these extra events:

| Event | Payload |
|-------|---------|
| `tool_start` | `call_id`, `name`, bounded `input` |
| `tool_result` | `call_id`, `ok`, `summary`, `duration_ms`, `diff` |
| `todo` | the plan items |
| `approval_request` / `approval_resolved` | the approval and its decision (with `preview` for edits, `fatigue` after many fast allows, and `scope`: where it acts and whether it can be undone, below) |
| `steer_applied` | `id`, `text`: the run read words the person sent while it worked |
| `skill` | an activated Agent Skill |
| `workspace` | `workspace_id`, `name`, `created`: MIZAN made a project and the chat is bound to it (a name the person already has gets a number: "todo-app 2") |
| `checkpoint` | `workspace_id`, `checkpoint_id`, `checkpoint_kind`, `reused`, `created_at` (or `error`): the project as it was before this message |
| `preview` | `workspace_id`, `port`, `preview_url`: a dev server started in the project's sandbox |

Inputs and outputs are redacted: keys that look like tokens, passwords or
cookies are replaced. Text is trimmed to 32 KB per value. Events go only to
transports that asked for them; REST callers and broadcasts never see them.

### What the person sees

The chat folds these into one block above the answer (`features/chat/RunTimeline.tsx`):

- **While the run works** the block is open: its status line names the step in plain
  words ("Reading src/App.jsx", "Running npm test", "Researching: …"), or the newest
  note the run wrote, with the time so far. When the run waits for the person the
  line says **Waiting for your approval** (or answer) beside a still hand icon,
  never a spinner. A project the run made is a line of its own, **Created project
  todo-app · Open**, whose link opens the project beside this chat.
- **An approval card** says what, whole, with nothing to open: the command, address
  or path the person allows is never cut short ("Run npm test"; a longer or
  multi-line one sits in a wrapped, scrollable block under **Run this command**);
  Python code whole; an HTTP POST as it goes out (`POST` *address*, its headers, then
  its body); a connector's or any other tool's arguments, and a Git action's, as
  `key: value` lines; a file's new text as the diff of an edit with **New file** (as
  lines when no diff came). A value longer than one event carries is cut by the server
  (`agents/events.fit`: text over 32K characters, and an event over 96 KB keeps its
  shape with its text halved, never its ids; past that a long value is summarised and
  a short one, the scope included, arrives as it is), and `approval_request` names each
  cut (`cut`: `[{at: "input.code", more: N}]`, counted inside the event's 96 KB: cuts
  in many places are merged to their argument, `input.children`, and past 50 places
  the rest is one count at `""`), so the card says **Cut here: N more characters not
  shown.** where it is (the change's own cut under the diff, any other under the
  title); the folded exact parameters say the same past 4,000 characters.
  It says where (`scope.where`: in the project *name* (the chat's bound project, or
  with none bound the one a project tool's `workspace_id` names; until the card names
  the project, that id is one of its lines), on *host*,
  through the connector *name*, **On the server itself** for an administrator's
  `bash`, `python_exec` or `write_file`, which run on the server and not in the bound
  project, or **In your Scratch project** for everyone else's `bash`, `python_exec` or
  file tools and a `workspace_run` naming no project, which with no project bound run
  in the person's own Scratch project, `agents/base.py` `_sandbox_project`) and whether
  it can be undone (`scope.undo`: `checkpoint` = Rewind puts it back (a project edit,
  a person's `write_file`); `files_only` = Rewind puts files back but not what a
  command or program did elsewhere;
  `none` = MIZAN cannot take it back, e.g. the server itself, a connector, a pull
  request, an HTTP POST), with the exact parameters folded. **Allow**, **Always in
  this chat**, **Deny** (one click; **Say why, with a Deny** folds a reason MIZAN
  reads) and **Stop the run**. `scope` comes from `security/approvals.approval_scope`:
  the bound project's name, and an undo only when this message's own checkpoint was
  made (`workspace.context.turn_checkpoint`, bound by the chat turn and a background
  job; an older checkpoint promises nothing). The host is read by `approvals.web_host`
  as httpx, the client that sends the request, reads it, in ASCII
  (`https://good.example@evil.example/` is `evil.example`; a name in other letters
  shows as its `xn--` form).
- **When the run ends** the block folds to one line that says how it ended:
  **Done**, **Stopped by you**, **Interrupted**, **Failed**, **Needs your review**,
  **Incomplete**, or **Ended** for a status the page does not know or none
  (`features/chat/runOutcome.ts`), never a check mark for a run that did not finish.
  A step still running when the run ended shows as not finished, not spinning. A run
  stopped by the person says what it had already done (`features/chat/StopNote.tsx`):
  the files it changed and commands it ran, sandbox commands included ("It had
  already changed notes.md and run 1 command."); what it did outside the project's
  files, which Rewind cannot undo (a request sent, a connector's tool, a pull
  request, a project made); a command still running at the Stop ("A command was
  still running when you stopped; it may have partly run."); a step that failed after
  it started. **Nothing was changed** only when every step only read. **Rewind these
  changes** goes back to the turn's checkpoint when files or commands were touched.
- **The mode** is always shown as a chip by the composer, the default included. After
  a plan (mode `plan`) the person chooses how to carry it out: **Approve and
  auto-accept edits** (`auto_edits`), **Approve and ask before each change**
  (`ask`), or **Keep planning**; the chosen mode is sent with `plan_approved` and
  shown on the chip.
- **The sidebar** marks every chat with a live run **Working** or **Needs you**, from
  Standup (`GET /api/standup`, polled every 5 s while the page is visible). On a
  phone a project opens on its Chat tab while a run works.

## Steering a run that is working

A message sent while a run works is not refused (`agents/steering.py`):

- **Next** (Enter, the default): `POST /api/chat/{id}/steer {"content"}` puts the words
  in the running chat's inbox, and the agent loop reads them before its next model call,
  as the person's own words after the tool results they arrived during. Each one read
  is a `steer_applied` event and is saved in the chat as a user message. 409 when no
  run of yours works in that chat.
- **Now**: the run is stopped, then the words are sent as a new message.
- **Later**: the words are sent as a new message when the run ends.

What a run never read (it finished first, or it was one of MIZAN's own recipes with no
model loop) is sent as the next message when it ends, so nothing is lost. The composer
lists what waits ("1 message waits for this run") and each can be removed before it is
sent; a hint under it says what Enter does while a run works, on a phone too. **Stop**
(or Esc in the message box, unless an input method is composing a word) stops the run. An inbox
exists only while its chat's run is bound, per owner and chat: words never reach
another person's run or another chat. At most 10 wait, 8,000 characters each, and
each counts against the chat's message limit. In Slack, a person's words sent while
their own turn works in that thread join it the same way, and `stop` ends it
([bab](bab.md#slack)).

## A long run keeps a flat window (Siyaq)

A run that appended every step to the model's window would drag its whole history
through every model call. Siyaq (`agents/siyaq.py`) keeps it flat for every provider:

- **Results by ref.** A tool result longer than 4,000 characters is kept whole for the
  run in the same store the harness's excerpts use (`agents/harness.py` `ResultStore`:
  Satr-covered, the oldest dropped past 16 million characters); the window holds its ref
  (`r1`, `r2`, …) and its first 1,500 characters, and the `read_result` tool (offered
  once a run has kept one, a read that never asks) reads the rest in slices. Outside
  text stays fenced as data (Amanah) in the window and when read back. In the coding
  hand-off nothing is kept by ref: the agent reads project files whole and writes them
  back byte for byte.
- **Checkpoints.** Every `MIZAN_COMPACT_EVERY` tool turns (10; `0` turns it off), once
  the turns since the last checkpoint hold more than about 6,000 tokens, the turns before
  the last two are replaced by a summary added to the request: a ledger of every step
  (tool, arguments, done or failed, result ref; the latest 60, with a count of the
  earlier) written by MIZAN, and notes on what was found written by the cheapest ready
  model (Lisan task `recap`, Wazn) and fenced as data, since they come from outside
  text. With no model, or when outside text in the run tried to instruct (Amanah), the
  ledger stands alone. History before the run and the request are never changed, every
  `tool_use` stays next to its `tool_result`, and words the person sent during the run
  (steering) are carried over word for word.
- **Resume.** See [oversight](oversight.md#katib-every-step-of-a-run-replayed-and-judged):
  a run continued from an interrupted one repeats no finished call.

Measured on one 50-step run of ~3,400-character results (`tests/test_siyaq.py`), the
window at step 50 is 13,817 estimated tokens without checkpoints and 3,406 with them,
and it never passes about 6,000.

## A chat and its project

A chat is bound to at most one project (`chat_sessions.workspace_id`).

- Sending a message with `workspace_id` binds the chat; later messages need no
  id. `PATCH /api/chat/{id}` with `{"workspace_id": "<id>" | null}` binds or
  unbinds (with `title` too, if sent). `GET /api/chat/{id}` and
  `GET /api/chat/sessions/list` return it; `?workspace_id=` lists a project's
  chats.
- A project MIZAN makes in a chat that had none becomes the chat's project, so
  "add dark mode" in the next message works on it. `chat_complete` carries
  `workspace_id`.
- Before each message of a bound chat MIZAN saves a `turn` checkpoint
  ("Before a chat message", never the chat's words). Its id is kept in the user
  message's metadata as `checkpoint {workspace_id, id}` and sent in
  `chat_complete`, so the code can be put back to before that message. When
  nothing changed since the last one, the same checkpoint is reused.
- While a message runs the project is busy: deleting or restoring it answers 409.
  A deleted project unbinds the chat on its next message; naming a deleted
  project is a 404. While a background job works in the project itself, a message
  to it answers 409 `project_claimed` and is put back in the composer
  ([automation.md](automation.md#on-a-coding-project)).

## Edits never lose code

MIZAN's own edit recipe shows Lisan each file whole up to 12,000 characters and
up to 48,000 characters for a long one. A long file may change only by
`SEARCH`/`REPLACE` blocks, each applied when its search text matches the file
exactly once; a whole-file reply for a long file is dropped, and edits that do
not apply are listed in the answer. A reply the model cut at its output limit
saves nothing. Changed TypeScript, TSX and JSX files are parsed by esbuild in
the sandbox (the project's own copy, else the one in the runtime image); where
there is none the check says "not run".

## Sub-agents and hooks

**`subtask`** (offered through `mizan_discover_tools`, never in every request) starts a
sub-agent: a fresh MIZAN run with no chat history for one self-contained part of the
work. Only its final report comes back, so what it read does not fill the conversation.
`profile: "explore"` (the default) runs in plan mode: it can only read, so it is a read
itself (no prompt, allowed in plan mode, run beside other reads). `"worker"` keeps the
chat's permission mode, rules and grants, and asks like any change. Each gets 25 steps,
shares the run's Iqtisad count (and the agent's `max_run_tokens`/`max_run_usd`) and is
cancelled with it. Ported from the Harness Engineering reference harness; Majlis still
routes whole parts to other agents.

**`delegate_task`** hands a task to another agent of the team (by role: code, browser,
research, communication, general). It never picks the agent itself, and a delegation
cycle is still refused.

What both share:

- **One pool per run.** `MIZAN_SUBAGENTS_MAX` (Settings → Developer → System settings,
  Chat limits; 1–8, default 3) is read when a run starts. Sub-agents and delegations of
  that run take a slot from the same pool, so mixing the two never runs more than the
  setting at once. Deep research's angles are `subtask`s and count too.
- **Depth 1.** No sub-agent starts another: a `subtask` child cannot start sub-agents or
  delegate, and a delegated agent cannot delegate again or start sub-agents ("A
  delegated agent cannot delegate again; do this part yourself"). Its own run would
  otherwise take slots from a fresh pool of its own.
- **A structured return.** A `subtask` child is asked to end its report with a fenced JSON
  block `{"summary": "…", "findings": ["…"]}`. A delegated agent gets the task exactly as
  given, so its own Fahm reads those words and nothing of MIZAN's in front of them; its
  reply is read the same way when it ends with such a block. MIZAN reads the last block
  (at most 16,000 characters, never parsed raw beyond that) against a schema: a summary
  of at most 1,000 characters, at most 20 findings of at most 500 characters each. A
  block that is missing, too large, too deeply nested or does not meet it gives the first
  600 characters of the report as the summary and no findings.
- **Outside text.** Both reports relay what the child read, so Amanah scans and fences
  them as data before the parent sees them, as it does a web page.
- **`files` from what it did.** The paths the child run's own tool calls read or changed
  (`workspace_read/edit/write`, the paths `workspace_glob`/`workspace_grep` returned,
  `read_file`/`write_file`), noted as each call finishes in `_execute_tool_safe`. A
  failed call adds nothing; a path the report names but no call touched is never listed.
  At most 50, each once, in the order first touched.

| Tool | Returns |
|---|---|
| `subtask` | `{status, profile, summary, findings, files, report}` (`report` the whole text, ≤ 8,000 characters; `stopped`/`error_code` when a budget stopped it) |
| `delegate_task` | `{delegated_to, success, summary, findings, files, result}` (`result` ≤ 8,000 characters) |

**Plugin hooks** (`core/hooks.py`, registered by plugins) now act in every run:

| Hook | Data | What a handler may return |
|---|---|---|
| `chat.input` | `{prompt, agent}` | `deny` (the run is refused, `error_code: hook_denied`) or `context` (added after the person's words) |
| `agent.tool.before` | `{tool, params, agent}` | `deny` (the call is refused, `hook_denied`) or new `params`; rewritten arguments meet every later check (the floor, rules, approvals) |
| `agent.tool.after` | `{tool, params, result, agent}` | a new `result`, or `context` (a `hook_note` on the result for the model) |
| `agent.stop` | `{answer, agent}` | `again`: the model is sent back to work with that message, at most 3 times a run |

A hook cannot grant what MIZAN refuses. There are no shell-command hooks: a hook is a
plugin's code, installed by an administrator.

## Coding beyond MIZAN's recipes

A React or Next.js app, a server, or a change to a project that installs and
builds (`package.json`, `pyproject.toml`, `requirements.txt`), or one with more
than eight text files or 60 KB, is more than MIZAN's own recipes can see and
check. In `hybrid` (the default) and `mizan` modes such a request is given to the
model, with the project's tools only (Tadbir `_workspace_agent`):

1. **Only when someone answers.** The chat must be read by a person who answers
   approval prompts (the web chat with a `permission_mode`), and
   `MIZAN_WORKSPACE_AGENT` must be `on` (System settings). AGI tests,
   comparisons, watchers, schedules and channels never hand off; there the
   request is answered in words.
2. **Understood by evidence.** Fahm reads the request as one to make
   something, but no blueprint fits; Lisan reads the wording (a question about
   how to build is conversation) and MIZAN checks the mapping
   (`kind: "stack"`).
3. **MIZAN makes the project** when the chat has none and binds the chat to it
   (`workspace` event).
4. **The model works with the project's tools only**: tree, read, glob, grep,
   edit, write, run, sandbox, git, diff, checkpoint, ForgeKit's verify, impact
   and docs check, `todo_write`, `activate_skill` (a skill's steps for the work)
   and `read_result` (a long tool result of the run, whole). They are
   sent directly (no `mizan_discover_tools`); any other tool, or another
   project, is refused. What the tools read from the project reaches the model
   fenced as data, and an instruction found in it makes later changes ask. Each
   change goes through the chat's permission mode as usual.
5. **MIZAN checks what changed.** It compares the project's files before and
   after, checks each changed file (references, CSS, JSON, `node --check`,
   `py_compile`, esbuild, unit tests), and checks that a dev server the model
   started still runs. When the project has a manifest ForgeKit plans tests
   from (`package.json`, `pyproject.toml`, `pytest.ini`, `go.mod`, …) and
   something changed (a deleted file too), it also runs the project's own
   tests with `workspace_verify`: `PASS` is a passed check, `FAIL` and
   `SUSPECT` (the change weakened the tests) are failures the repair turn gets,
   and anything else is "not checked": `INCOMPLETE`, a verdict not bound to
   the files, a declined run, a chat without `workspace_verify`, or a sandbox
   image without ForgeKit. A project ForgeKit could test is therefore never
   verified on the file checks alone. Only `NOT_CONFIGURED` (no test command)
   adds no check. MIZAN's own edit recipe runs the same check. When a check fails, the model gets one
   turn to repair it, with the failure fenced as data.
6. **The answer says what was checked.** The model's words, then MIZAN's check
   section: the files changed or removed and each check. It is verified only
   when checks ran and all passed (with tests, only when they pass); the model's words still go through Sidq. A
   checkpoint is saved when files changed.

In plan mode the model reads the project and writes a plan; nothing changes
and nothing is checked. This holds for any request to make or change the
chat's project, small or large: plan mode offers no tool that writes, so
MIZAN's own edit recipe cannot run there. A plan for a project that does not
exist yet is answered in words.

**A question about the chat's project.** A request no recipe takes ("find
unused code in my project", "explain this project's structure") in a chat
already bound to a project goes to the model with the project's tools, not to
words with no tools. In `hybrid` mode the agent loop takes it, with the web and the
person's connectors as well as the project's tools, and no check step of MIZAN's after
it; in `mizan` mode it gets the project's tools only, under the same conditions as
above (someone answers, `MIZAN_WORKSPACE_AGENT` on), and the rest of this paragraph
applies. No project is ever made for it: a chat with no project
still gets words. The timeline shows one step ("Read the project with its tools
and answer"); if the model changed files, MIZAN checks them and reports as in
step 6, and when nothing changed the answer is the model's words alone.

Two fields stand for buttons, never words (Fahm reads "go ahead" as
conversation). They need a `permission_mode` other than `plan`:

- `plan_approved: true` ("Approve plan and run") carries out the plan of the
  previous answer.
- `fix: {"source": "preview" | "server" | "terminal", "error": "..."}` ("Fix
  with MIZAN") asks for an error the project showed to be fixed; it needs the
  chat's project. The error reaches the model fenced as data.

## The coding workspace (IDE)

**Code** in the sidebar (`/code`) is the coding home (the intent, spec and plan are
in `intent/2026-11-30-coding-agent-workspace/`):

- **What should MIZAN build?** A task box with a project picker. **Start** opens the
  project (or first creates a new one, named as typed or after the task's first
  words) in a new chat and sends the task as its first message. The task travels in
  the router's state, never the URL, and is sent once: the project view takes
  `?new=1` out of the address after it starts the chat, so a reload starts nothing.
- **Your coding sessions:** your chats bound to a project
  (`GET /api/chat/sessions/list?projects_only=true`, your own only), grouped **Needs
  you** (a live run waits on an approval or a question), **Working** and **Recent**,
  from Standup's own view (`GET /api/standup`, polled every 5 s while the page is
  visible). Each opens `/code/<project>?chat=<id>`.
- **Projects:** create one, open it, rename it, export it as a zip, or delete it (a
  project a chat is working in answers "busy").

Opening a project (`/code/<id>`) shows it beside its chat:

- **The chat** on the left is the project's chat: `?chat=<id>` when given, `?new=1`
  for a new one, else its newest chat, else a new chat bound to it. The header's
  **Sessions** menu lists the project's chats with their live status and starts a
  **New session**. The browser remembers each
  chat's project (`mizan_chat_workspaces`, at most 200 chats); the server's
  binding wins whenever a chat loads or a reply names its project. A new chat
  starts with no project.
- **The status bar** over the message box shows what the next message runs with
  and what the session has cost:
  - the agent; the model, the effort and the permission mode, each changed for the
    next message from its menu (a chosen model or effort applies to one message,
    then the agent's own comes back). The model is picked from the models this
    server's providers serve (`GET /api/models`: searchable, grouped by provider,
    with the price per million tokens), and a model the server cannot run is
    refused before the message is saved (`model_unknown`, `model_not_configured`;
    see [connectors.md](connectors.md#api));
  - **Context**: how full the model's window got in the last answer's run (its fullest call)
    (`usage.context = {used, window}`: input tokens plus cache reads and writes,
    against `providers.model_limits`);
  - **This chat** (the answers' summed `usage.cost_usd`, "~" when estimated) and
    **Today … left** (`GET /api/iqtisad`);
  - the project's ForgeKit verification: **Verified · N passed** only for a passing
    check of the files as they are now, else **Changed since verified**, **Verify
    failed** or **Not verified yet** (read-only; the agent runs `workspace_verify`).
  - The project's defaults stand in for the agent's own, and its cost cap per run is shown
    as **Cap $… a run**.
- **Project settings** (the gear in the header, `/code/<id>/settings`) set:
  - the name and goal;
  - the defaults a message on the project runs with (model, effort, permission mode). The
    project's mode applies unless the chat chose one;
  - the cost cap per run;
  - the rules, with a box that tries a command or path against them before they are saved;
  - the protected paths;
  - which connectors runs on the project may use;
  - the project's instructions file (AGENTS.md, CLAUDE.md or GEMINI.md), with a meter
    against the 8 KB that reaches the agent.

  The page also lists each change from your receipts. See
  [coding-workspaces.md#settings](coding-workspaces.md#settings) for the API.

  A message sends the chosen effort as `effort` (`low` to `max`); the run uses it
  instead of the agent's own (`providers.requested_effort`, read first by
  `BaseAgent.execute`). A provider that has no effort setting ignores it.
- **The project** on the right has four tabs:
  - **Preview**: web projects (an `index.html`, or a React/Vite
    `package.json`) run in Sandpack in the browser, and Python files run with
    Pyodide in a sandboxed frame with its own origin and a strict CSP. When a
    reply starts a dev server (the `preview` event), the preview switches to
    that server.
  - **Code**: a file tree (new file, new folder, rename, delete) and editor
    tabs (CodeMirror 6, Ctrl/Cmd+S saves). Files a reply changed reload when it
    finishes, unless they have unsaved edits; leaving with unsaved edits asks
    first.
  - **Changes**: what changed since a checkpoint, by default the one saved
    before your last message. Each file can be undone, and all of them at once;
    each undo saves the current files first and offers **Undo** in its notice.
    Opening a file shows its changes hunk by hunk (CodeMirror's merge view,
    loaded only here) with **Accept** and **Reject** on each; **Save** writes
    what is kept, and a file changed meanwhile is reloaded instead of
    overwritten. Binary files are listed but not merged.
  - **Terminal**: run a command in the isolated runner, or in the project's
    server sandbox when it runs.
- On a phone a **Chat | Project** switch shows one side at a time; on a wider
  screen the divider can be dragged, and its position is remembered.

The chat has the coding controls:

- **Rewind code to before this message**, on each of your messages that has a
  checkpoint: it lists the files that go back, restores them, and offers
  **Undo**. The chat itself is unchanged.
- An edit prompt shows its diff, marked **New file** for a file that does not
  exist yet and with a note when the diff is shortened.
- What you allowed with **Always in this chat** is listed under the message box
  (`Always: Edit files`, `Always: Git commit`); the ✕ takes it back, so MIZAN
  asks again.
- After a plan-mode answer about the chat's project, **Approve plan and run**
  sends `plan_approved` and leaves plan mode (edits allowed, everything else
  still asks).
- **Fix with MIZAN** appears on a preview error, a failed Python run and a
  failed terminal command; it sends the error as `fix` (leaving plan mode for
  that message).
- **Open project** in the chat's header opens the chat's project beside it; a
  dot shows that its server is running.
- **Sources and checks** under an answer lists each model call of the run (model,
  tokens, cost) when there was more than one, and **Open this run's record** opens
  the run's Katib record on Settings → Oversight (`?run=<id>`; the answer's
  `usage.run_record`, absent for stateless runs and sub-agents).

The preview loads the whole project in one request:
`GET /api/workspaces/{id}/files`. It returns text files only, up to 3 MB, and
skips `node_modules`, build output and binaries.

## Server sandbox sessions

A session is a private Linux container for one project. It runs on the existing
workspace runner, on the runner's own rootless Docker daemon, never on the
backend host. It has:

- the project files on a disk volume at `/workspace`
- Python 3.13, Node 24, npm, git, curl and bash
- npm 11 runs a dependency's install script (esbuild, `@swc/core`, sharp…) and
  only warns when `allowScripts` in `package.json` does not list it; the image
  sets no global allow list, because npm passes one on to every nested
  `npm install` (scaffolders such as `create-next-app`) and refuses it there
- caches and user installs live on the session volume and are never synced:
  `XDG_CACHE_HOME` and npm's cache under `/workspace/.cache`, pip user installs
  under `/workspace/.cache/python-user` (its `bin` is on `PATH`). `/tmp` is not
  executable, so nothing that must run (npx binaries, native addons, console
  scripts) is placed there, in commands, the terminal and stdio servers alike
- an unprivileged user, no capabilities, a read-only root filesystem and
  resource limits
- **no route to the internet except the egress proxy**, which allows HTTPS only
  to package and code hosts:
  - npm (and the Yarn registry), PyPI, GitHub, nodejs.org, `esm.sh`, jsDelivr
    and unpkg
  - it refuses every non-public address

Start one from the **Sandbox** tab of the Coding workspace, or let the agent call
`workspace_sandbox action=start`. Then:

- **Command** tab and `workspace_run`: commands run in the session. Installed
  packages persist, and the timeout goes up to 900 s.
- **Open shell**: an interactive terminal (xterm.js) over
  `/ws/workspaces/{id}/terminal`. The browser sends its token as a WebSocket
  subprotocol, so it never appears in URLs or logs.
- **Dev server**: starts a long-running process on a port. Two modes:
  - **base**: the server is told its public path, `$MIZAN_PREVIEW_PREFIX/$PORT/`
    (Vite: `--base`). Use it for frameworks that support a base path.
  - **root**: MIZAN strips that prefix. Use it for simple servers such as
    `python3 -m http.server $PORT --bind 127.0.0.1`.
- **Preview → Server** shows the running server in the side panel.

**Preview URLs.** The address is
`/api/workspaces/preview/<capability>/<port>/`. The capability binds the session
and its start nonce with an HMAC derived from the runner token, so the URL works
without a login and stops working when the session stops. Every preview
response is served with `Content-Security-Policy: sandbox …` and no
`allow-same-origin`. The previewed page therefore always has an opaque origin,
even when opened in its own tab. It cannot read MIZAN's storage or cookies.
Cookies and `Clear-Site-Data` from the dev server are dropped. Hot reload
WebSockets are not proxied: use the reload button.

**File sync.** Sync is a three-way merge against the last synced state:

- Editor saves go to the session.
- Files created in the session (by commands, the shell or `npm run build`)
  come back to the project.
- When both sides changed a file, the editor's version wins.

Dependency and build folders are never synced:

- `node_modules`, `.venv` and `__pycache__`
- `dist`, `build` and `.cache`
- similar framework folders

Commands sync automatically. After using the shell, press **Sync**.

**Lifetime.** A session stops after 30 idle minutes, which removes its volume
and installed packages. Project files are already saved in the project.

Runner settings (environment of the `workspace-runner` service):

| Variable | Default | Meaning |
|----------|---------|---------|
| `MIZAN_SESSION_MAX` | 2 | concurrent project sessions |
| `MIZAN_SESSION_MEMORY` / `_CPUS` / `_PIDS` | 768m / 1 / 256 | per-session limits |
| `MIZAN_SESSION_IDLE_SECONDS` | 1800 | idle stop |
| `MIZAN_SANDBOX_EGRESS` | `allowlist` | `off` keeps sessions fully offline |
| `MIZAN_SANDBOX_EGRESS_ALLOW` | built-in list | comma list; `.example.com` allows subdomains; a value replaces the built-in list (the bundled Gemini skills' scripts need `generativelanguage.googleapis.com`, [agent-skills.md](agent-skills.md#googles-gemini-skills-vendored-pinned)) |
| `MIZAN_MCP_SESSION_MAX` / `_MEMORY` / `_CPUS` / `_PIDS` | 4 / 384m / 0.5 / 128 | containers for users' stdio MCP servers |

**Rollout.** Deploys move the managed runner and runtime to the deployed
commit's images and prove a real session (npm and PyPI through the egress proxy,
confinement) before keeping them; a failed check restores the previous runner
([runner-setup.md](runner-setup.md#upgrades-during-deployment)). The runner
container gets 384 MiB and 512 processes. Until a runner serves sessions, the
session routes answer 503 "predates sandbox sessions" instead of 404. The worker
slice's 2 GiB budget is shared by jobs and sessions. Raise it before raising
`MIZAN_SESSION_MAX`.
