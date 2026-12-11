Mizan coding projects persist under `MIZAN_WORKSPACE_ROOT` (default
`MIZAN_DATA_DIR/workspaces`). Each principal has a separate namespace. The API
supports file trees, optimistic file edits, rename/delete of individual files,
checkpoints you can restore, actual diffs, and saved code/HTML/markdown/image
artifacts. Files survive chat and backend restarts.

**Projects.** `PATCH /api/workspaces/{id}` renames one (`{"name"}`), sets its
goal (`{"goal"}`, see Niyyah below), its protected paths
(`{"protected_paths": [...]}`, below), its rules (`{"rules": [...]}`, below) and its
GitHub repository (`{"github": {...}}`, [below](#github); `null` unlinks),
`DELETE /api/workspaces/{id}` deletes it
(its server session is stopped first) and `GET /api/workspaces/{id}/export.zip`
downloads its files without `.git`.
Delete and restore answer 409 while a chat is working in the project. While a background job works in the project itself (not a fresh copy), a chat message to it answers 409 `project_claimed` until the job ends ([automation.md](automation.md#on-a-coding-project)).

<a id="settings"></a>**Settings.** The same PATCH also takes the project's settings, which the
page `/code/<id>/settings` edits section by section:

- **Defaults:** `{"defaults": {"model", "effort", "permission_mode"}}` is what a chat turn on
  the project uses when its message names none. A message's own choice always wins, and a part
  left out is the agent's own again. There is no default agent, because the web app always sends
  the chat's own.
- **Cost cap per run:** `{"run_usd": 0.01–100}`, or `null` to clear it. It joins the agent's own
  per-run cost limit (`max_run_usd`), and the tighter one applies. Once a run's spend reaches it,
  the run gets one short wrap-up turn that reports what it did, then stops, and the answer says
  the project's cap stopped it.
- **Connectors switched off:** kept as deny rules on `mcp__<slug>__*` (the connector's slug, which its tools are named from), in the project's rules. The Rules section edits every other rule and the Connectors section only these, so saving one never undoes the other.

`POST /api/workspaces/{id}/rules/test` (`{tool, command | path, rules?}`) answers what the
server's `rule_effect` would decide: `allow`, `ask`, `deny`, or `null` when the permission mode
decides. It tries the rules sent with the question, saved or not; without them, the project's
saved rules answer.

Each PATCH is a Sakk receipt (`project_settings`) naming the fields it changed, never their
values. `GET /api/workspaces/{id}/settings/history` lists them, newest first.

The sandbox's allowed hosts are global (`MIZAN_SANDBOX_EGRESS_ALLOW` on the runner), not per
project, so the page only says so.

<a id="rules"></a>**Rules.** A project can allow, ask or refuse a tool by rule:
`{"rules": [{"effect": "allow" | "ask" | "deny", "tool": "<pattern>", "match": "<pattern>"}]}`
on the PATCH, at most 100, returned as `rules` (none by default). `tool` is matched
against the tool's name (`workspace_run`, `mcp__github__*`); `match` (default `*`)
against each simple command a tool runs (`git push*`), also those inside `sh -c`,
`eval`, `$(…)` and backticks, both as written and as the program past `sudo`/`env`/
`VAR=` (so `deny rm *` also refuses `sudo rm x`); for a tool that composes its command
(`lint_code`, `run_tests`, `git_operation`) that is the command it composes, never a
field; else the path of a file tool (`docs/*`), else `*`. `*` also crosses `/`. They apply to every tool call in a chat
bound to the project:

- the most restrictive matching rule wins (`deny` over `ask` over `allow`), and a
  command line is judged by each of its simple commands (`pytest -q && make deploy`
  is allowed only if both are);
- `deny` refuses the call in every mode, `auto` included;
- `ask` asks a person in every mode, is held when no one is watching and refused
  with no one to ask;
- `allow` stands in for the permission mode: the call needs no prompt in `ask` or
  `auto_edits` and runs in unattended runs. It never overrides plan mode, the hard
  floor, protected paths, Amanah, Wara', a connector set to ask or a tool the admin
  set to always ask, and outside `auto` mode it cannot vouch for a command the shell
  computes or redirects (`git status $(touch x)` still asks);
- no matching rule leaves the call to the permission mode.

Rules live in the project's record, not in its files, so the agent cannot grant
itself a permission by writing one. When the rules cannot be read, the call asks.

**Protected paths.** A `workspace_write` or `workspace_edit` the agent makes to a
protected path asks you in every permission mode, `auto` included and after an
"Always", shows the diff on the prompt, is held for you when no one is watching the
run (a watcher, a schedule), and is refused when there is no one to ask. Each project
keeps its own list in its record (`protected_paths`, returned by `GET /api/workspaces`
and the PATCH); a project with none uses the defaults `.env`, `.env.*` (but not
`.env.example`, `.env.sample` or `.env.template`, which are meant to be committed),
`*.pem`, `*.key`, `id_rsa*`, `.git/**` and `.github/workflows/**`. A pattern with no `/`
matches a file's name at any depth (`.env` is also `config/.env`); one with `/` matches
from the project's root (`**` spans folders), except `.git/…`, which also matches a
nested repository's own folder (`vendor/lib/.git/config`). A pattern starting with `!`
exempts what it matches (`!certs/public.pem`). Send `[]` to protect nothing; at most 100
relative patterns, no `..`. `.git` at the root stays refused outright (below), never
asked. When the project's list cannot be read, the change asks rather than going ahead.
Your own edits in the project editor are not asked: the list guards what the agent
changes. Only `workspace_write` and `workspace_edit` are guarded: a command a run
executes (`echo x > .env`) or the sandbox `write_file` tool is not, so this is a
check in front of the project tools, not a sandbox boundary. A write that would put a
`[redacted:…]` placeholder where the file holds a secret Satr covered is refused
([Satr](satr.md)).

**Checkpoints.** A checkpoint is a manifest of `{path: sha256}`; each file's
bytes are stored once under `checkpoints/objects/<sha[:2]>/<sha>`, so ten
checkpoints of a project that changed one file cost one copy of the rest. A
checkpoint whose files are the same as the newest one is not saved again
(`reused: true`). The 30 newest are kept (`MIZAN_WORKSPACE_MAX_CHECKPOINTS`, at
most 200) within 50 MiB of stored files; objects no checkpoint uses are
deleted. Kinds: `manual` (you), `agent` (the model or MIZAN), `turn` (before a
chat message) and `restore` (before a restore).
`POST /api/workspaces/{id}/checkpoints/{cid}/restore` puts the project back as
it was (`{"paths": [...]}` restores only those files). It saves a "Before
restore" checkpoint first, so a restore can itself be undone, and brings a
running server session up to date. `GET .../checkpoints/{cid}/file?path=` reads
one file as it was. Checkpoints written by older versions (whole files in
base64) are converted the first time they are read.

**`.git` is not part of the project's files.** Glob, grep, checkpoints, diffs,
restore and export skip it, and the file API refuses writes under it (422).
Programs still see it, so `git` works in a run; the runner's 500-entry and
10 MiB caps still count it. Project files have a 1 MiB
limit and projects a 10 MiB/500-entry limit (see `agentic-coding.md` for raising
them). Each user may keep `MIZAN_WORKSPACE_MAX_PROJECTS` projects (default 10,
at most 200; System settings, applied on the next create). The private Scratch
project that plain-chat code runs in and the AGI test's projects do not count; the
fresh copies a background job makes do
([automation.md](automation.md#on-a-coding-project)).

The `coding_workspace` built-in skill exposes actual `workspace_*` tools to the
agent registry. Authenticated chat binds its selected `workspace_id`; tools
cannot switch that scope or impersonate another user. Coding quality depends on
a model that actually supports tool calls. The current small Ruh model cannot
be described as a coding or vision model merely because these tools exist.

Execution runs in a separate private service. The public backend never executes
project commands locally and receives no Docker socket. It sends a bounded file
snapshot to the runner, which runs Python 3.13, Node 24, shell and git in a new
container with no network, no host mounts or keys, a read-only root filesystem,
1 CPU, 384 MiB, 64 PIDs and a 120-second wall-clock maximum. Both streams are
drained continuously with bounded retention. Job containers are removed before
the service returns. Generated regular files are exported back to the project;
symlinks, device files and oversized exports are rejected. A concurrent editor
change prevents generated files from overwriting the editor's work.

The isolated runtime image includes Matplotlib 3.11.2, NumPy 2.5.4, Pillow
13.0.0, pandas 3.1.2 and openpyxl 3.1.5 (tables and `.xlsx` files in a person's own
code; MIZAN's own spreadsheets are made on the server, `docs/files.md`), with their
resolved dependencies pinned in
`docker/workspace-runtime-requirements.txt`. These packages are installed while
building the image; a job has no network and does not install packages. Plotting
uses the noninteractive Agg backend, a writable cache in `/tmp`, and one BLAS
thread so it fits the job's process limit. Save a chart as a small PNG, JPEG or
WebP and publish that saved file with `workspace_artifact`. Image artifacts are
limited to 500000 encoded characters (roughly 375 kB of image bytes), which is
smaller than the project file limit.

**ForgeKit in the sandbox.** The runtime image also carries ForgeKit
(`@codewithjuber/forgekit`, the exact version pinned in the Dockerfile and in
`backend/workspace/forgekit.py`, checked by `tests/test_workspace_forgekit.py`).
Three tools run it on the project, in its live session when one runs (installed
packages are there), otherwise in a one-shot job that copies nothing back:

| Tool | Runs | Returns |
|---|---|---|
| `workspace_verify` | `forge verify --json`: the project's own test commands (`npm test`, `pytest -q`, …) | `verdict` (`PASS`, `FAIL`, `INCOMPLETE`, `NOT_CONFIGURED` when ForgeKit finds no test command, `SUSPECT` when a change weakened the tests), `commands` (each with `status`, `exit_code`, `duration_ms`, `counts`), `counts` (total/pass/fail/skipped, when the runner reports them), `detail` (the failing output), `tree` (the files tested), `tree_after`, `bound`, `forge` (version, git `head`, ForgeKit's `dirty_hash`) |
| `workspace_impact` | `forge impact <symbol\|path> --json`: ForgeKit's code graph | `found`, `defined_in`, `direct` (files that use it), `files` (every predicted file), `hops` |
| `workspace_docs_check` | `forge docs sync --base HEAD --json` | `stale` (each doc with the lines that mention a changed name), `changed_files`, `updated` |

The command MIZAN sends calls ForgeKit, node, python, git and `timeout` by their
paths in the image (never a project's own `node_modules/.bin`), puts ForgeKit's
state (`.forge/`: atlas cache, provenance, verifier events) back exactly as it
was so a check changes no project file, stops ForgeKit 20 s before the run's own limit so that cleanup
always runs, and reads the answer after a marker with a fresh random mark.

Git never reads the project's own git configuration. ForgeKit works through a
git directory MIZAN makes under `.cache/` for each run: it borrows the
project's objects (an alternate, read only), its HEAD, index, shallow list and
ignore patterns, and nothing that names a program: not `.git/config`
(`core.fsmonitor`, `diff.external`, filter and textconv drivers), not its hooks,
not `.git/info/attributes`. The project's `.gitattributes` then name drivers
that are defined nowhere, so they run nothing. No system or global git
configuration is read (`GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL=/dev/null`),
and `core.fsmonitor=false`, `core.hooksPath=/dev/null`, `core.pager=cat` and no
attributes or excludes file are set over any file. `diff.external` cannot be
switched off by setting it empty (git then fails to run `""`), which is why the
project's config is never read at all. A test in `tests/test_workspace_forgekit.py`
builds a repository whose config, attributes and `~/.gitconfig` name programs
and checks that none runs. Apart from git, `forge impact` and `forge docs sync`
start nothing (ForgeKit's model adjudication is off: `FORGE_LLM=0`), so they run
none of the project's code and are reads in approval terms. `forge verify` runs
the project's test commands (and `jscpd` from the image's PATH when the
project's `.forge` config asks for its duplicate check), so `workspace_verify`
asks like `workspace_run` and, like it, may run unattended in the sandbox.
MIZAN's own state under `.cache/` is ignored there, so ForgeKit never counts it
as a change.

A project without git history is verified against a throwaway snapshot commit
in that directory: its tests run and the verdict is bound, though ForgeKit's
test-integrity check then has nothing earlier to compare with.
`workspace_docs_check` compares with the project's own git `HEAD` and answers
`code: no_git` without one. An image older than this change answers
`code: forgekit_missing` ("ForgeKit is not installed in this sandbox image; the
runner needs upgrading"); the next deploy's runner upgrade brings it.
A verdict is what the project's own tests report in its sandbox: evidence, not
a proof against a test suite written to lie, since tests are the project's code.

**Verifications are bound to the files they tested.** `workspace_verify` keeps
its verdict in `verifications.json` beside the project's files, keyed by the
digest of the files as they were when the tests started (`tree`, the same
digest a checkpoint of them records), with the digest after the run beside it
(`tree_after`). A verification is current only while the project's files are
the tested ones: any later edit, and any file the run itself wrote (a test
report, a snapshot), makes a new digest, so it reads `stale: true`; restoring
the tested checkpoint brings it back. A verdict is kept only when ForgeKit saw
no change to the code while the tests ran and every file that changed in the
project is one the run wrote; otherwise the answer says `bound: false` and
nothing is kept.
`GET /api/workspaces/{id}/checkpoints` returns `verification` (the record for the
current files, else the newest, with `stale`, `current_tree` and the
`checkpoint_id` holding the tested files) and each checkpoint whose files were
verified carries `verification: {verdict, passed, checked_at}`. Records follow
the checkpoint limit (the newest 30 trees). A verification is bound to the
project's files, not to its installed dependencies.

**Language servers in the sandbox.** The runtime image also carries pyright
(Python) and TypeScript 7, whose own `tsc --lsp` answers for TypeScript and
JavaScript (exact versions in `docker/Dockerfile.workspace-runtime`, which runs
`pyright --version` and `tsc --version`), and `/lsp_client.py`
(`backend/workspace/lsp_client.py`, standard library only). `workspace_lsp` runs
that client by the image's paths, like ForgeKit: in the live session when one runs
(TypeScript then reads the project's installed packages), otherwise in a one-shot
job that copies nothing back. The client starts the server for the file's
language over stdio, opens the one file, asks one question and prints the answer
after a fresh random mark:

| `action` | Returns |
|---|---|
| `diagnostics` (default) | `diagnostics`: each error or warning with its line, character, severity, message and code |
| `definition`, `references` | `locations`: each `path` (relative to the project), line and character, for the name at `line`/`character` (1-based) |
| `hover` | `hover`: the server's text for the name there |

Only Python, TypeScript and JavaScript files inside the project are asked about
(`backend/workspace/lsp.py`: no absolute path or traversal). The servers read the
project's own `pyrightconfig.json`/`tsconfig.json` and run none of its code, so the
tool is a read, never asked about. That holds although a session puts the project's
directories first on `PATH` and its user site-packages in `PYTHONUSERBASE`: the client
runs isolated (`python3 -I`), starts each server with the image's own `node` by path on
its package's entry file, and gives the servers an environment whose `PATH` names no
directory, so pyright's search for a Python interpreter (which would run in the project's
directory) finds none; it is given the image's and the project's site-packages as
directories instead. `tests/test_workspace_lsp.py` plants a `python3`, a `node`, a
`json.py`, a `.pth` file and `NODE_OPTIONS` in a project and checks none runs (where the
servers are installed). A runtime built before it answers that the runner needs
upgrading.

After rebuilding the runtime image, verify a real chart run and artifact export:

```sh
docker build -f docker/Dockerfile.workspace-runtime -t mizan-workspace-runtime:v1 .
PYTHONPATH=backend:. pytest tests/test_coding_workspace.py::TestRealRuntime -q
```

The chart check runs under the same network, memory, process and user restrictions
as other jobs, persists its generated file, publishes it through the artifact
API, and decodes the returned image. A missing Docker runtime skips these checks;
the CI image-build job must run them before publishing the new runtime tag.

For deployment, provide a dedicated Docker daemon (preferably rootless on an
isolated worker) that has no production containers, credentials or host mounts.
Do not use the production Docker socket. Build the two digest-pinned Dockerfiles,
load the runtime into that daemon, and set a random runner token
of at least 32 characters. The optional `docker-compose.workspace.yml` override
requires `MIZAN_WORKSPACE_DOCKER_SOCKET` to identify that dedicated daemon and
`MIZAN_WORKSPACE_RUNNER_TOKEN` to authenticate the private service. It exposes no
host port. Set `MIZAN_WORKSPACE_RUNNER_UID` and `MIZAN_WORKSPACE_RUNNER_GID` to
the dedicated daemon socket owner's numeric UID/GID; the runner drops all Linux
capabilities and cannot bypass socket permissions. The image supports an
unprivileged runner user. Production images use immutable commit tags
`ghcr.io/<owner>/<repo>/workspace-runtime:<sha>` and
`ghcr.io/<owner>/<repo>/workspace-runner:<sha>`, built by Deploy Production after
CI's isolation checks and sent to the server (local names: nothing is pushed to
or pulled from ghcr.io, see `deployment.md`). Set `MIZAN_WORKSPACE_RUNTIME_IMAGE`
and `MIZAN_WORKSPACE_RUNNER_IMAGE` to those images. The deploy also builds
`ghcr.io/<owner>/<repo>/workspace-browser:<sha>`; Shahid's browser jobs run
only when the runner has `MIZAN_WORKSPACE_BROWSER_IMAGE` set to it (see
`shahid.md`). The backend and runner share only the private API token. The runner
receives no Mizan database or project volume. A remotely hosted runner can
instead use `MIZAN_WORKSPACE_RUNNER_URL` and the same token through a private or
TLS-protected connection. Missing or unhealthy isolation returns HTTP 503 and
the frontend reports execution unavailable; there is no host-shell fallback.

`GET /api/workspaces/hardware` requires the administrator role and reports CPU,
memory and disk information visible to the backend container. This scope is
explicit. It does not grant unrestricted access to server files, hardware
devices, Docker administration or production secrets. Owner project file
management and isolated code execution are the concrete authorized operations.

Image artifacts accept decoder-verified PNG, JPEG and WebP data only; SVG and
external image URLs are rejected. HTML previews must use a sandboxed iframe with
no same-origin privilege. Saved images do not imply that the active language
model understands image attachments or can generate images.

See also `agentic-coding.md` for the agent coding tools, approvals and the in-browser preview.

## Project conventions (AGENTS.md)

A chat bound to a project reads the project's own instructions for coding agents: the
first of `AGENTS.md`, `CLAUDE.md` or `GEMINI.md` at the project's root goes into the
system prompt (at most 8 KB, as `<context-file path="…">`), to be followed where it does
not conflict with MIZAN's own rules. A conventions file in a folder below is shown once
a run, with the first file the agent reads under that folder (`context_notes` on the
`workspace_read` result). Each file is read through Amanah's rules first: one holding an
instruction aimed at overriding the AI, hidden text or an exfiltration link is not
loaded, and the agent is told so (`backend/workspace/conventions.py`).

## Niyyah: the project's goal

"Actions are judged by intentions" (Bukhari 1). A project keeps its goal: the
one you set (`PATCH /api/workspaces/{id}` with `{"goal": "..."}`, up to 1000
characters, or **Rename or set goal** on `/code`; `""` clears it), else the
first request of the project's chat. Each answer's work is read against it
(`backend/tadbir/niyyah.py`, ForgeKit's `anchor.js`):

- the goal's concepts are its distinctive words (more information than its
  average word), with a light suffix fold;
- each action of the run that changed something (a write, an edit, a run; not
  a read) is one item; its concepts are the request's words, the tool's name,
  its short arguments (a path, an id) and the names a program it wrote
  defines, split at camelCase and symbols;
- an item is on the goal with a noisy-OR of its hits, 1 − (1 − 0.6)^k for k
  distinct goal concepts it shows (a prefix of four letters or more meets a
  variant, `valid` → `validation`; a bare substring does not, `port` is not
  `report`);
- the run's drift is the off-goal share of its items (no change: 0), and a
  one-sided CUSUM C = max(0, C + drift − 0.35) alarms at C > 1.0, so one
  exploratory step drains back while sustained work elsewhere is noted.

The alarm is only a note under the answer: **Off the project's goal?** in the
answer's sources row, which opens to the goal and the off-goal actions
(`usage.niyyah`: `scope`, `goal`, `goal_source` stated or first_request,
`work`, `drift`, `cusum`, `alarm`, `off_goal`). Nothing is ever stopped. The
chart is kept per project with no words, in the person's `azm.sqlite3`; with
no store it starts from zero for that run. The goal also heads the project's
hand-off ([azm.md](azm.md)), which a new chat on the project starts from.

<a id="github"></a>
## GitHub pull requests

A project can propose its changes to a GitHub repository as a pull request. The code is
in `backend/workspace/github.py`; in the web app, Code → a project's menu → **GitHub…**.

1. **Link** the project: `PATCH /api/workspaces/{id}` with
   `{"github": {"repo": "owner/name", "base": "main", "via": null}}`. `via` pins a
   credential (`token`, `connector`, `app`); none tries them in that order.
2. **Import** the base branch: `POST /api/workspaces/{id}/github/import`. A checkpoint is
   taken first, then the project's files are replaced by the branch's (its tarball;
   regular files only, `.git`, links and paths outside the project left out; the
   download is followed only to `codeload.github.com`, which gets no token). MIZAN keeps
   the base commit and each imported file's hash in `github-base.json` beside the files.
   Answers 409 while a chat works in the project.
3. **Work** on the project as usual (chat, Slack thread, editor).
4. **Propose**: ask MIZAN to open a pull request. The tool `workspace_pull_request`
   `{title, body?, branch?}` commits the files that differ from the import (added,
   modified, deleted; an executable keeps its mode) on the base commit with GitHub's Git
   Data API (blobs → a tree on the base tree → a commit → branch `mizan/<title>-<6 hex>`,
   or the `branch` given) and opens a pull request **ready for review** on the base
   branch. The answer carries its link.

**Always asked.** `workspace_pull_request` is in `approvals.ALWAYS_ASK`: a person decides
it every time, in every permission mode, "Always" never covers it, an unattended run
holds it, and with no one to ask it is refused. The approval card lists the files
(`A`/`M`/`D`) and warns when `.github/workflows/` changes.
`GET /api/workspaces/{id}/github/changes` gives the same list.

**Refused before GitHub is called:** nothing changed since the import (409), more than
300 files (413), or a changed file holding what Satr reads as a secret (422, the paths
named), as is a title or description holding one. The files are read once, so the list approved and the files committed are the same reading; a pull request held for later approval proposes the project as it is when allowed. After a pull request merges, import again before the next one. A token GitHub refuses (revoked, expired) answers 403, never 401.

**Credentials** (only on the server: the sandbox never sees a token and nothing runs
`git push`):

- **Your token**: `PUT /api/github/token {"token"}` (checked with GitHub's `/user`, then
  sealed with the connectors key under `$MIZAN_DATA_DIR/github/`); `DELETE` removes it.
  A fine-grained token with Contents and Pull requests read/write on the repository is
  enough. `GET /api/github` says which credentials exist, never their values.
- **Your GitHub connector**: the token of your connector to GitHub's own MCP server
  (`api.githubcopilot.com`): a personal access token in its header, or an unexpired
  OAuth token.
- **MIZAN's GitHub App**: `MIZAN_GITHUB_APP_ID` and `MIZAN_GITHUB_APP_PRIVATE_KEY` (PEM,
  or its base64 on one line) in System settings. Admins may use it on any repository it
  is installed on; others only on repositories `MIZAN_GITHUB_APP_REPOS` lists
  (`owner/name` or `owner/*`). Each use asks GitHub for an installation token for that
  one repository with `contents` and `pull_requests` write only.

Requests send `X-GitHub-Api-Version: 2026-03-10`. Each pull request is a Sakk receipt like
any tool call, and its body ends with a line saying MIZAN opened it after its owner
allowed it.

<a id="publishing-a-site"></a>
## Publishing a site

A project's built `dist/` folder can be published as a site with its own link, from
**Published sites** (`/code/<id>/sites`: the globe in the project's header, or Settings →
Sites on a phone). Only the person publishes it, only what they looked at goes out, and a
site never runs as MIZAN (`backend/sinaah/sites.py`). Publishing also reads every text file
for Quran and hadith quotations that differ from MIZAN's source and refuses the publish
(`site_quote_altered`), failing closed when it cannot check: see
`docs/files.md#sites-every-text-file-is-checked-before-publishing`.

1. **Build.** A site is the project's `dist/` as the project store holds it. Run
   `npm run build` with the project's **Run** (a one-shot run writes `dist/` back). A build in
   a live session's terminal stays in its container, because `dist/` is a heavy folder that
   is not synced back. For Vite, set `base: './'` so the page asks for its files relative to
   the site's link.
2. **Draft.** `POST /api/workspaces/{id}/sites` snapshots `dist/`: each file kept once by
   its SHA-256 under `private/<sha256(owner)>/sites/blobs/`, the snapshot's manifest (path,
   digest, size, type) in `private/<sha256(owner)>/sites.sqlite3`, and a `digest` over the
   manifest. A draft has no public link and is never served to anyone else: the page shows it
   to its owner in an iframe with the same sandbox at `/sites/preview/<site>/`, after
   `POST /api/workspaces/{id}/sites/{site}/preview`, a signed-in person's own click
   (`inbox.service.clicked`; an API key, a watcher or a channel gets 403 `click_required`),
   sets a preview cookie: a new random token whose SHA-256 alone is kept, sent back only to that
   draft's paths (`Path=/sites/preview/<site>/`), `HttpOnly`, `Secure`, `SameSite=None` (the
   sandboxed page's own requests for its scripts come from an opaque origin) and living as long
   as the draft. Asking again replaces it. A draft not published within 15 minutes is gone. A
   later build never changes a snapshot. Refused: no `dist/` (422 `site_not_built`), no
   `dist/index.html` (422 `site_no_index`), more than `MIZAN_SITE_MAX_MB` (413
   `site_too_large`; default 10, the size of a project), or 20 sites and drafts held at once
   (409 `too_many_sites`).
3. **Publish.** `POST /api/workspaces/{id}/sites/{site}/publish {"digest", "indexable"}`
   publishes that draft only when the digest is the one the person saw (409
   `site_changed`), it has not expired (409 `site_expired`) and the request is a signed-in
   person's own click (`inbox.service.clicked`: an API key, a watcher, a queued task or a
   channel gets 403 `click_required`; no tool calls it). The page asks first. Each of the
   snapshot's files is then read and checked against its SHA-256 once (409 `site_changed` when
   one no longer matches), and publishing mints a new link: never the draft's preview token,
   which stops working at once.
4. **Revoke.** `DELETE /api/workspaces/{id}/sites/{site}` takes it down: its record and its
   link go at once, and bytes no other site names are deleted. Deleting the project takes
   every site of it down first (`api.coding_workspace.remove_project`), and account deletion
   calls `sites.erase_owner`.

`GET /api/workspaces/{id}/sites?limit=&offset=` lists a project's sites and open drafts,
newest first. Another person's project or site is 404 on every route.

**The link.** `/sites/<capability>/`: 256 random bits, the only credential (no login). A
global index (`$MIZAN_DATA_DIR/sites.sqlite3`) holds the SHA-256 of each capability and the
owner's folder name, never the link itself. A path naming no file of the snapshot and with
no `.` in its last part gets `index.html` (a single-page app's own routes); `..`, `.` and
empty segments are 404. Every file, and every 404, is served with:

| Header | Value |
|--------|-------|
| `Content-Security-Policy` | `sandbox allow-scripts allow-forms allow-popups` (never `allow-same-origin`: the page runs in an opaque origin and cannot read MIZAN's storage or cookies) |
| `X-Robots-Tag` | `noindex`, unless the person chose to let search engines list it |
| `Referrer-Policy` | `no-referrer` |
| `X-Content-Type-Options` | `nosniff` (types from a fixed list by extension, else `application/octet-stream`) |
| `X-Frame-Options` | `SAMEORIGIN` (MIZAN's own page shows the draft) |
| `Access-Control-Allow-Origin` | `*` (a module script or font asked for from the opaque origin is a CORS request; the files are public anyway) |
| `Cache-Control` | `no-cache`, with an `ETag` of the file's SHA-256 (the digest checked at publish, never hashed again per request; a matching `If-None-Match` is a 304 without reading the file), so a revoked site is gone on the next load |

Serving is limited per address by Wali, as the public routes are: past
`rate_limit_per_minute` requests a minute (and its burst), `/sites/` answers 429 with
`Retry-After`, `RateLimit-Limit` and `RateLimit-Remaining: 0` and the same headers as a 404.

**Receipts.** Each publish is a Sakk receipt `site_publish` (project, site, digest, files,
bytes, indexable) and each unpublish of a published site `site_unpublish` (`why`:
`revoked` or `project_deleted`). Neither holds the link. Dropping a draft writes none.

**Serving.** nginx passes `/sites/` to the backend (both `docker/nginx*.conf`), as Vite's dev
and preview proxy does. Its access log writes a site's path as `/sites/[link]/…` (the
`mizan_site` log format, with no referrer, which a page of the site would fill with its link),
and only critical error lines there, since nginx's error lines quote the request. The backend's
access log masks it the same way (`sites.LinkFilter` on `uvicorn.access`), so the link is in no
log. `docker/nginx.conf` passes the connecting address as `X-Forwarded-For`, so a forged header
cannot spread one client over many Wali limits; behind a load balancer (`nginx-nossl.conf`) the
balancer must replace the client's own header. The page is served from MIZAN's own host: the sandbox, not a
separate domain, keeps it from MIZAN's origin.
