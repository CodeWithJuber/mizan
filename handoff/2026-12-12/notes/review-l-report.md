# Review of PR L (connectors), branch ccr-7b6d230e-z77qst-connect, cc0f68b..0f9f4fb

## VERDICT: BLOCK

One finding blocks: any signed-in "user" can freeze the whole backend (one uvicorn worker) for ~14 s per request by adding an API connector. The other findings are SHOULD-FIX or NOTE. The SSRF surface, ownership, switches, Mahw, the model check and the catalogue rule all held up.

## Findings (most severe first)

### 1. BLOCK: reading an OpenAPI document is CPU work done on the event loop (any non-admin can stall every chat)
- `backend/api/connectors.py:229-232` (`_read_openapi`) calls `openapi.load`/`openapi.read` synchronously inside `async def add_connector` (`:336`) and `refresh_openapi` (`:683`). `require_editor` (`:51`) admits role `user`.
- `backend/connectors/openapi.py:144` parses YAML with a pure-Python `SafeLoader` subclass (its `compose_node` override rules out libyaml), up to `MAX_SPEC_BYTES` = 2 MB. `:245` runs `Draft202012Validator.check_schema` on every inlined schema.
- Probe `lprobe/p6.py`: a 1.99 MB YAML document took **14.55 s** in `load` before it was refused.
- Probe `lprobe/p5.py`: a **14.7 KB** JSON document whose 100 operations each `$ref` a fan-out component took **13.1 s** in `read` before it was refused (`too_large`).
- While that runs, the single worker serves nothing: no SSE chat streams, approvals or health checks. CLAUDE.md requires one worker, and requests queue behind each other, so a few parallel posts make an outage that lasts as long as the posts keep coming.
- Fix: run load+read in `asyncio.to_thread` (or a process with a time limit), and lower the YAML cap or the inline budget.
- Test that would catch it: a timing test (document → bounded time), or a check that the route still answers `/api/health` while a large document is read.

### 2. SHOULD-FIX: a deeply nested schema raises an uncaught RecursionError (HTTP 500, no typed code)
- `openapi.py:241-248`: `_schema` catches only `SchemaError`. `check_schema` recurses about 7 frames per nesting level, so **about 100 nested objects (a 3–5 KB document)** raise `RecursionError`.
- `_read_openapi` (`api/connectors.py:233`) catches only `OpenApiError`.
- Probe `lprobe/p4.py`: depth 50 ok, depth 100 `RecursionError` from `read → _operation → _json_body → _schema → check_schema`.
- Probe `lprobe/p7.py`: `POST /api/connectors` with that document → **500 Internal Server Error**.
- The inliner (`:217`) also recurses without a depth bound on literal (non-`$ref`) nesting.
- Fix: catch `RecursionError` in `read` (and around `build`'s validator, `:452`) as `OpenApiError("too_deep")`, or bound literal depth in `_check_refs`.
- Test: a parametrised depth test expecting 422 `too_large`/`too_deep`.

### 3. SHOULD-FIX: the model can send its own value for the sealed key header (case-different duplicate)
- `openapi.py:53-55`: `RESERVED_HEADERS` does not include the connector's own secret header names.
- `:474-477` puts a document-declared header parameter in `headers` under the document's spelling.
- `:518` merges `{**built.headers, **secret_headers}` as a plain, case-sensitive dict.
- A document that declares `x-api-key` as a header parameter (common in older specs), with the person's key saved as `X-API-Key`, sends **both** headers, the model's first.
- Probe `lprobe/p1.py` through `openapi.call`: the server saw `x-api-key: ['MODEL-CHOSEN', 'REAL-SECRET-VALUE']`. Many servers read the first value (Flask/Werkzeug `get`, Express joins them).
- So the claim in the module docstring at `:17-18` ("the model can neither read nor replace it") is false. The model cannot read the key, but it can substitute a key of its choosing, or one an injected page supplied, and act under another identity on the API.
- Fix: drop any argument header whose name case-insensitively matches a sealed header name, both when operations are read (skip it like a reserved header) and at call time, and build `headers` as `httpx.Headers` with the secret set last.
- Test: a document declaring the key header in another case; assert the API sees exactly one value, the sealed one.

### 4. NOTE: a document path can leave the base path on the same host
- `openapi.py:480-485`: the "leave the API's address" check is `parts.path.startswith(home.path)` on the un-normalised string. httpx normalises dot segments before sending.
- Probe `lprobe/p1.py`: base `https://api.example.com/v1` with document path `/../admin` was sent to `https://api.example.com/admin`.
- Same origin and the person's own key, so this is low impact. It is still a gap against "server fixed at creation" when the base has a path.
- Fix: normalise (`posixpath.normpath` on the path) before comparing, or refuse `.`/`..` segments in document paths at read time.

### 5. NOTE: headers that change request framing are not reserved
- `RESERVED_HEADERS` (`openapi.py:53`) lacks `transfer-encoding`, `te`, `upgrade`, `proxy-authorization`, `x-forwarded-*`.
- A document can offer these as model-set header arguments (CR/LF is refused, `:475`).
- Fix: an allow-pattern (`x-*` plus a short list) is safer than a deny list.

### 6. NOTE: the request mapping is attached after the pin's fingerprint
- `manager.py:796-799` adds `entry["openapi"]` after `tool_snapshot` computed `fingerprint(raw, schema, annotations)`.
- Method and path are in the description and each argument's place is in its schema description, so practically every move changes the pin.
- But the argument → wire-name mapping (`Argument.name`) is not itself pinned. Contrived collisions (a query param literally named `query_x` vs a renamed `x`) can change where a value goes without a hold.
- Fix: include `request()` in the fingerprint.

### 7. NOTE: the model check covers only the message's own model
- `api/main.py:2837-2845` checks `req.model_override`. `:2880` then falls back to `project_defaults.get("model")`, which is not checked here.
- A stale or unknown project default reaches `create_provider` unrefused. This matches the brief ("`/api/chat/stream` already takes a model"), but it is a gap in "checked before anything is saved".

### 8. NOTE: response and storage size
- Inlined component schemas (descriptions, enums, examples) reach the model beyond the 300-char parameter cap (`openapi.py:299`) and the 500-char summary cap. They are Amanah-scanned (`manager.py:512`), but unbounded up to the 200k-node budget.
- Stored tool schemas can reach several MB in the person's connectors file.

## Checked and sound
- **SSRF.** Probes `lprobe/p1.py` and `lprobe/p2.py`, which also confirmed the YAML and `$ref` results below.
  - Base URL: userinfo, `file:`, http, 127.0.0.1, `::ffff:127.0.0.1`, 10/8 and 169.254.169.254 are refused. That includes a protocol-relative server resolved against the document address (`api/connectors.py:340-343` → `net_guard.check_url` refuses credentials and non-public hosts; `openapi.py:390-404`).
  - Server-variable defaults are substituted before the check.
  - Every call: `check_url(base)`, then `pinned_transport`, `follow_redirects=False`, and a same-origin hook that re-checks per request (`openapi.py:494-527`).
  - The document fetch: https, a per-redirect hook, the pinned transport and a 2 MB stream cap (`:565-604`).
- **YAML.** Anchors and aliases are refused, and `!!python/...` tags are refused (SafeLoader).
- **`$ref`.** Only references starting with `#` pass (`openapi.py:162-181`); `https:`, `file:` and `../x.yaml` were all refused in the probe.
- **Path arguments.** `quote(safe="")` encodes `/ ? # @`, `.` and `..` are refused, and `%2e%2e` is double-encoded.
- **Asking first.** `read_only`/`readOnlyHint` comes only from the HTTP method (`openapi.py:85-98`), so a document cannot mark a write read-only. GET/HEAD get `allow` and others fall to `default_policy: "ask"` (`store.py:339`). `_connector_asks` (base.py:3727) refuses with no approval context. The deferred (unattended) context holds, covered by `test_a_change_is_asked_first_and_held_when_no_one_watches`. Sakk receipts come from `_execute_tool_safe` as for every tool.
- **Outside text.** API results are treated as outside text (`amanah.py:424`, every `mcp__` tool). Satr runs in `_execute_tool_safe`, and the exact sealed values are removed from content and errors (`manager.py:1622-1624`).
- **Secrets.** Headers and the spec URL are sealed. `openapi_view` shows `spec_shown` without the query. The test checks the key is absent from the view, logs, the list and the file.
- **Ownership.**
  - `GET/PUT /api/chat/{id}/connectors` call `authorize_session`.
  - `switches.replace` refuses ids that are not the caller's own with 422 and says nothing about whose they are.
  - The store is per owner under `private/<sha256>/`, written atomically (O_EXCL, O_NOFOLLOW, 0600, `os.replace`) under a lock, and capped at 5000 chats.
  - An unreadable file means all connectors are off, and a fresh save sets it aside as `.bad-*`.
  - Mahw drops the chat's entry (`mahw.py:720`).
- **Switches on every path.**
  - The catalogue: `tools.user_tool_schemas` → `get_tool_schemas` → discovery and Amal.
  - Calls: `tools.call`, plus `_execute_tool_checked` (base.py:3614-3621), which covers model-named tools, Tadbir, sub-agents and delegates.
  - Resource tools are covered because `resolve_tool` resolves them.
  - Nested runs keep the parent's binding (`bind_run` returns None with no chat).
  - A switch made mid-run takes effect at the next call (mtime cache).
  - Other chats are unaffected.
- **Providers.** The `providers.py` refactor (`model_family`/`model_route`/`key_provider`) is behaviour-identical to the old `create_provider` chain, case by case: the grok/muse/gemini fall-through with no key, Claude with neither key, the `hf.co/` and `/` order. Temperature handling is untouched. Model ids are limited to `[A-Za-z0-9._:/@+-]`, `..` is refused, and they travel in request bodies, never URLs or keys.
- **Presets.** All 10 new presets are https on the vendor's own domain (googleapis.com, slack.com, asana.com, zapier.com, canva.com, hubspot.com, box.com, dropbox.com) and ship no credential or client secret. I could not verify them live (no web).
- **Catalogue test.** The `test_dynamic_tool_catalog.py` change only appends one test; the original assertions are intact.
- **Changed tests.** `test_chat_sse.py` and `test_chat_workspace_binding.py` only add env so the now-checked model is configured. They are not weakened.
- **Suppressions.** New `noqa`/`type: ignore`: `S506` on a SafeLoader (correct), `BLE001` on a typed-receipt catch, one `arg-type` on a Literal. No size or colour budget changed.

## Untested behaviours from item 1
None of these has a test:
- recursion depth and time bounds;
- a header-name collision with the sealed key;
- server variables;
- a relative server resolved to a private address;
- a redirect of the document fetch to a private host;
- YAML aliases or tags at the route;
- a document path with `..`.

The local server tests run over http to 127.0.0.1 through `MIZAN_MCP_ALLOW_PRIVATE_HOSTS`, so the https-only rule itself is exercised only by `_check_remote` cases.

## What I ran
- `pytest -q tests/test_openapi_connector.py tests/test_connector_switches.py tests/test_model_choice.py tests/test_connector_presets.py tests/test_dynamic_tool_catalog.py` → `94 passed in 13.99s`
- `lprobe/p1.py` → `x-api-key: ['MODEL-CHOSEN', 'REAL-SECRET-VALUE']`; `/../admin` sent to `https://api.example.com/admin`; remote and `file:` refs refused
- `lprobe/p2.py` → every private, userinfo and http base refused; anchors refused; a python tag refused
- `lprobe/p4.py` → depth 50 ok; depth 100+ `RecursionError via read/_operation/_json_body/_schema/check_schema`
- `lprobe/p7.py` → `POST /api/connectors` → `500 Internal Server Error` (doc 5112 bytes)
- `lprobe/p5.py` → a 14.7 KB document, `read` 13.14 s before `too_large`
- `lprobe/p6.py` → a 1.99 MB YAML document, `load` 14.55 s
- Probes are in `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/lprobe/`. None used the network: `httpx2.MockTransport` with `net_guard` stubbed.

## What flips BLOCK to ALLOW
1. Move the document load and read off the event loop with a time bound, and catch `RecursionError` as a typed 422. Add tests for both.
2. Ideally also: refuse or override case-insensitive sealed-header collisions, with a test.

# Re-review of a492b1d
## VERDICT: ALLOW

Scope: `git diff 0f9f4fb..a492b1d`, exported to `lprobe/a492/` (the worktree was not touched). The original three findings are closed. Notes 4–8 are fixed. No assertion was removed or loosened. What remains is NOTE-level only, and nothing below blocks.

## The original findings

### Finding 1: CLOSED
The document is now read in a bounded child process: `backend/connectors/openapi_reader.py`, `read` at :128-161 and `_limit` at :167-174.

- **Event loop stays responsive.** Probe `r1.py` ran a 50 ms ticker during two hostile reads: the 1.99 MB YAML and the fan-out document that used to take 13–14 s. The largest gap between ticks was **0.051 s** for both.
  - Both documents now also fail fast inside the child: 0.3–0.4 s, with event counting on libyaml (`openapi.py:206-227`) and per-operation budgets.
  - The worst document I could build that passes cost **0.52 s CPU and 43 MB** in the child (`r4.py`).
- **Limits hold.** Probe `r2.py` read `/proc/<child>/limits` after the child set them:
  - CPU time 5 s soft and 6 s hard (SIGXCPU, then SIGKILL);
  - file size 0 and core size 0;
  - address space 1 GiB.
- **What the child can reach.**
  - Environment: only `PATH=/bin:/usr/bin`, and `-E` means no `PYTHON*` variable takes effect.
  - Descriptors: only 0, 1 and 2 (stderr is /dev/null), because `close_fds` is the default.
  - The child runs only MIZAN's own parser over data: the safe loaders execute no tags, and `$ref` is never fetched. So a document cannot make it fork or open files or sockets.
  - It has no network namespace or seccomp. That is only a NOTE, since no document can drive code there.
- **A child that ignores SIGTERM.** The parent uses `kill()`, which is SIGKILL (:154-157).
  - `r2.py` swapped the child for a shell script that traps TERM; 20 reads under `WALL_SECONDS=1` all ended `too_slow`.
  - Afterwards: no children and no zombies, 2 free slots, and an empty per-person table. Descriptors went 7 → 7 after collection (`r3.py`, 20 real reads plus 20 time-outs).
- **Slots are released on every path.**
  - Cancelling a task mid-read killed the child and freed the slot and the person entry (`r2.py`).
  - A child that exits non-zero (`/bin/false`) gives `too_costly` and frees its slot.
  - A client that disconnects is not cancelled by uvicorn, so it holds its slot until the read ends: at most 15 s.
  - Waiting for a slot ends in 429 `reader_busy` after 30 s (:66-79).
  - Waiters on `asyncio.Semaphore` are served in order, and each person holds their own lock before the shared slot. So two people re-posting cannot lock out a third for good: the third gets the next slot that frees.
- **Cost per person per minute.** One read at a time per person, each at most 5 s CPU (plus about 0.3 s interpreter start-up), 15 s wall and 1 GiB. That is at most about one core and 1 GiB per person. Two people together reach the cap of 2 children: 2 cores of 4 and 2 GiB.
- **Parent-side work after a read.** `openapi_snapshot` (Amanah scan of 100 tools) still runs on the loop: 0.15 s warm. The first call in a process took 3.65 s, which is Amanah's one-time model load, the same as for MCP connectors.

### Finding 2: CLOSED
Every deep document gives a typed 4xx, never a 500. Probe `r7.py` through the real route, with the real reader process:

| Nesting | Objects | Arrays |
|---|---|---|
| 60 | stored | stored |
| 100 | `too_deep` | stored |
| 300 | `too_deep` | `too_deep` |
| 1000 | `too_deep` | `too_deep` |

- `read`, `load` and `build` all turn `RecursionError` into `too_deep` or `invalid_arguments` (`openapi.py:236-237`, 512-517, 664-671).
- A fan-out operation is now left out on its own and the document is still read (:524-530).
- **What "left open" means for a self-referencing schema.** At the loop, the reference is replaced by `{"description": "(nested further; any value)"}` (:86, :382-383). So the argument check accepts any JSON at that place.
  - Probe: `{"v":1,"next":{"v":"not-int",...}}` was accepted, while `{"v":"x"}` at the top level was refused.
  - The API itself still validates. This is a NOTE: the model's check is looser there, not a hole.

### Finding 3: CLOSED
- **Only one value is ever sent under the key's header.** A hand-made stored mapping with header `X-API-KEY` and query `x-Api-key`, called with the key sealed as `x-api-key`, sent exactly one `x-api-key: SECRET` and no query value (`r6.py`).
  - `build` skips arguments named like a sealed header (:687).
  - `call` builds `httpx2.Headers` and sets each sealed header last (:726-730).
  - `openapi_snapshot` drops those arguments from the tools when they are made (`manager.py:803-806`).
- **Header-name tricks** (`r6.py`):
  - `X-Api-Key ` (trailing space), `x_api_key`, `X-API-Key:`, `Authorization`, `authorization` and `Proxy-Authorization` are never offered.
  - A key the security scheme puts in the query, or a required cookie, leaves the operation out (`no_operations` when it is the only one).
  - A list value is refused, and CR/LF is refused (`invalid_arguments`).

## Notes 4–8
- **Note 4: closed for every path the model can influence.** `path_problem` (:452-473) runs on the document and again in `build`. It refuses:
  - `%2e%2e`, `%252e%252e`, `.%2e`, a backslash, `%2F%2F` and `//`;
  - for values, `..` is refused, and `/`, `%2f`, `;` and NUL are re-encoded (`..%2Fx`, `..%252f`, `..%3B`, `..%2500`);
  - the base-path check now works segment by segment (:700-702).

  Left: the document's own path template may hold `/a/..;/b`. Tomcat and Spring read `..;` as `..`, so such a path can climb out of the base path on the same host (NOTE A).
- **Note 5: closed.** The header allow list is `model_may_set` (:110-116). `x-forwarded-for`, `X-Forwarded-Host`, `x-http-method-override`, `X-HTTP-Method`, `x-original-url`, `x-real-ip`, `X-Envoy-Original-Path`, `Forwarded` and `Via` are refused. Some x- headers remain settable (NOTE B).
- **Note 6: closed.** The pin's fingerprint now includes the request mapping (`manager.py:446-461`, 506). The builder's test `test_a_moved_argument_is_held_even_when_the_listing_looks_the_same` passes.
- **Note 7: closed.** The project's default model is checked (`api/main.py:2881-2896`), with a test. The check runs after `authorize_session(create=True)`, so a refused default can leave an empty chat row; no message is saved (NOTE C).
- **Note 8: closed.** Schema descriptions are cut to 300 characters (:386-388), each operation has a budget of 20k values, and anything over 6 KB is not checked and left open.

## Tests and gates
- `git diff 0f9f4fb..a492b1d -- tests/ frontend/` removes no line. Every change only adds.
- One new suppression: `noqa: S506` on `yaml.load` with `CSafeLoader`/`SafeLoader`, which is correct.

## New findings (all NOTE)
- **A. `..;` path segments.** `path_problem` does not refuse a `..;` segment (`openapi.py:470-472`). A document's path `/a/..;/b` is kept, and Tomcat/Spring servers resolve it as `..`. The impact is same origin with the same key. Fix: strip `;…` from each segment before the dot-segment test.
- **B. Some x- headers stay settable.** `x-amz-security-token`, `x-amz-date` and `x-override-method` are still offered to the model (`openapi.py:79-82`). This matters little because MIZAN does no SigV4 signing, but `x-amz-*` and `x-*-method*` could join the routing list. A header value holding `\x0b` or NUL passes `build` (:676-677). A real HTTP/1.1 stack refuses such a header and it arrives as "could not be reached", so nothing is split.
- **C. Empty chat row.** A refused project default runs after the chat row may have been created (`api/main.py:2881`).
- **D. Grandchildren survive a kill.** The reader is killed by PID, not by process group (`openapi_reader.py:155`). The real reader never forks, so this is only defence in depth: a stand-in child's own children survived the kill in `r2.py` and exited by themselves.
- **E. A self-referencing schema leaves that branch unchecked** (see finding 2).

## What I ran
- `pytest -q tests/test_openapi_connector.py tests/test_chat_workspace_binding.py tests/test_connector_switches.py tests/test_model_choice.py tests/test_dynamic_tool_catalog.py` (exported a492b1d, fresh `MIZAN_DATA_DIR`) → `141 passed in 28.93s`
- `r1.py` → max loop gap 0.051 s during both hostile reads; child env `PATH` only; fds 0, 1, 2
- `r2.py` → limits CPU 5/6, file size 0, core 0, address space 1073741824; 20 stubborn reads `too_slow` in 10.0 s; no children left; 2 slots free; cancel frees the slot; `/bin/false` → `too_costly`
- `r3.py` → fds 7 → 7 after 40 reads
- `r4.py` → worst passing document: 0.52 s CPU, 43 MB
- `r5.py` → snapshot on the loop: 0.15 s warm, 3.65 s cold (Amanah load)
- `r6.py` → header and path tables above; one key value sent
- `r7.py` → typed 422 at every depth; self-reference open as described
- Probes are in `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/lprobe/`. None used the network: `MockTransport`, a stubbed `check_url`, and 127.0.0.1 only through `MIZAN_MCP_ALLOW_PRIVATE_HOSTS`.

## What would flip this to BLOCK
Evidence that a document can make the reader child run code of its choosing, or a path where a read keeps a slot past its 15 s wall time. I found neither.

# Last look: stack, notes, composer
## VERDICT: ALLOW

Scope: e808534 (the merge of share at 998b248), bf7ef54 and dbc3730. Probed on a fresh export of dbc3730 in `lprobe/dbc/`, with 998b248 exported to `lprobe/share/`. The worktree was not touched. Nothing below blocks.

## 1. bf7ef54
- **`..;` segments: closed.** `_dot_segment` (`backend/connectors/openapi.py:509-511`) is used both by `path_problem` and for path argument values (:717).
  - Probe `s1.py`, all refused: `/a/..;x/b`, `/a/.;x/b`, `/a/..;/b`, `/a/%2E%2E;x/b`, `/a/%252E%252e%3Bx/b`, `/a/..%3bjsessionid=1/b`, `/a/%2e;/b`, and the values `..;x` and `.;x`.
  - Still allowed, as they should be: `/a;v=1/b`, `/a/b;`, `/a/b;x=1`, `/a/...;x/b`.
  - Encoded values cannot become a dot segment: `%2E%2E;x` is sent as `%252E%252E%3Bx`, and `..%3b` as `..%253b`.
- **Header list: closed.**
  - `model_may_set` (:79-84) refuses, whatever the case: `X-HTTP-Method`, `x-http-method`, `X-Override-Method`, `X-Amz-Security-Token`, `X-AMZ-SECURITY-TOKEN`, a trailing space, the underscore form and `X Forwarded For`.
  - `x-amz-date`, `x-trace-id` and `x--forwarded-for` remain settable. That is harmless: no proxy reads the double-hyphen name.
  - A header the document declares twice in different case reaches the model as two arguments. The model can set both, but the sealed key still replaces any case (r6: one `x-api-key: SECRET`). NOTE.
- **Process-group kill: closed.**
  - The reader starts with `start_new_session=True` (`openapi_reader.py:163`), so its group id equals its own pid. If `setsid` failed in the child, `exec` would fail and `create_subprocess_exec` would raise: no reader runs, and the server's own group is never named.
  - `_stop` (:87-97) calls `killpg(pid)` only while `returncode is None`.
  - In r2, a stand-in child's grandchild (`sleep 60` with TERM trapped) is now gone: **0 orphans** (it was 40 before).
  - A reader that changed its own group would escape the kill, but MIZAN's reader never does.
  - Residual NOTE: asyncio's child watcher can reap the reader in a thread a moment before `returncode` is set. If every process in the group exited in that moment and the pid was reused by a new session leader, `killpg` would hit that group. The window is microseconds, needs pid reuse, and the reuser must itself be a session leader. `os.pidfd_send_signal` on the reader's own pidfd, or not killing once `communicate` has returned, would close it.

## 2. The merge e808534
- Probes r1, r2, r3, r6 and r7 rerun on the merged tree give the same results:
  - the event loop never paused more than 0.052 s;
  - the limits were 5/6 s CPU, 1 GiB address space, file size 0;
  - 20 stubborn reads ended `too_slow` with no child, zombie or descriptor left (7 → 7) and both slots free;
  - cancelling a read frees its slot;
  - only one sealed key value is sent;
  - deep documents give `too_deep` 422.
- The connector hooks survived the merge:
  - the switch refusal at `agents/base.py:3679-3685`, `bind_run` at :4866-4871, `reset` at :5235;
  - `_connector_asks` at :1386 and :3790;
  - the model checks at `api/main.py:3022-3027` and 3067-3071;
  - the routes at :5308, :5324 and :8413.
- `security/approvals.py` has no diff against 998b248.
- `pytest tests/test_openapi_connector.py tests/test_connector_switches.py tests/test_model_choice.py tests/test_dynamic_tool_catalog.py tests/test_chat_sse.py` → **231 passed in 95.41s**. That includes the rule that an ordinary chat sends only `mizan_discover_tools`.

## 3. dbc3730 (frontend only)
- **The server enforces the switch, and per chat and per owner.** Probe `s2.py`:
  - in chat-1, the switched-off Cal connector is not offered and a call gives `connector_off`;
  - in chat-2, Cal is offered and the call goes through to connecting;
  - bob sees nothing, and calling alice's tool gives `unknown_tool`.
  - `test_connector_switches.py` also covers another person's chat (404) and another person's connector id (422).
- **Switching on never grants more.** The store keeps only an "off" set, so switching on can only remove a restriction (`switches.py:121-128`). With nothing switched off, a `never` tool and a held tool were still not offered and gave `unknown_tool` (`tools.py:36-38`, `manager.resolve_tool`).
- **The model picker cannot override the server.** The picker only fills `model_override`, and `/api/chat/stream` checks it with `model_choice.check`. Any model a provider configured on this server serves may be picked, which is what the spec says.
  - A model with an unknown price is listed as "Price unknown" and is allowed. Charging it is Iqtisad's existing rule (NOTE: a paid model with no known price is not refused).
- **No HTML from connector names or ids.** There is no `dangerouslySetInnerHTML`, `innerHTML` or `insertAdjacentHTML` in `features/connectors`, `features/models`, `Composer.tsx`, `StatusBar.tsx` or `ConnectorsPage.tsx`. Names render as React text.

## 4. The test the builder reports failing
- **Not this branch's.** `tests/test_chat_sse.py::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools` fails the same way on 998b248 and on dbc3730, run alone and with `MIZAN_DATA_DIR=/proc/mizan-nope`. The failure is `assert [] == ['owned-project']`, with `ModuleNotFoundError: No module named 'workspace.browse_agent'; 'workspace' is not a package`.
- **Note for a later fix.** The test stubs `sys.modules["workspace"]` with a plain `ModuleType` (`tests/test_chat_sse.py:594`, 609). The chat path then imports `workspace.browse_agent`, which only works if an earlier test already imported the real submodule. Fix: give the stub `__path__`, or pre-import `workspace.browse_agent`.

## 5. Tests not weakened
- bf7ef54 removes no test line.
- dbc3730 removes only the old one-line `useApi` mock and two import lines in `Composer.spec.tsx`. The mock is replaced by a per-path mock, and the old "Esc while a run works" tests are unchanged. It also moves `ConnectorMenu` out of `ConnectorMenu.tsx` and the `ModelPicker` props.
- Against 998b248, the test-side lines the branch changes are:
  - the `test_unicode_…` signature (`monkeypatch` added);
  - one comment line in `coding-home.spec.ts` (plus a new model-picker test);
  - the mock Notion row (gains `registration`).

  No assertion is removed or loosened.

## What would flip this to BLOCK
- A connector tool reachable in a chat where it is switched off.
- A model refused by the server yet run.
- The reader's kill landing on a process group that is not its own in practice.

None was seen.

Note: in `s2.py`, chat-2's call to the stand-in `cal.example` connector tried a DNS lookup, which failed. No connection was made.
