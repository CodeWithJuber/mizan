# r24: composed addresses: report

Worktree `/home/user/wt/mizan-composed`, branch `ccr-7b6d230e-z77qst-composed`, from `ae285df`. Nothing pushed.

## Agreement (written before the code)

- **Scope.** Once a run has read outside text, MIZAN opens without asking only an address that was given word for word, either by the person in this chat or in a tool result of this chat, or one on a host the person typed. Any other address that a built-in tool would request:
  - asks the person in every mode;
  - is held in unattended runs;
  - is refused when there is no approval context.

  Before any outside text is read, nothing changes. `MIZAN_COMPOSED_ADDRESS` = `ask` (default) | `off`, where `off` is exactly the old behaviour.
- **Acceptance.**
  - Every case in the brief has a test that fails on `ae285df` and passes now.
  - A research run (a search, 3 result addresses, 1 address found on a page) shows no card.
  - The Amanah hold is unchanged.
  - The card's words and its three buttons are covered by Vitest and by Playwright with axe, on desktop and phone.
  - Ruff, the format check, mypy, the pytest suites, frontend typecheck, lint, Vitest, build and size all pass.
- **Interfaces.**
  - `security/composed.py` provides `bind`, `entered`, `prove`, `note_result`, `note_offered`, `judge`, `normalise`, `hop_refusal`, `hop_hook`, `strict_hops`, `store`.
  - The approval event gains `composed: {address, host}`.
  - The held item gains `composed: {address, host, address_sha256}`.
  - A grant is the chat-always key `site:<host>`.
  - Sakk receipt kinds `composed_address` and `site_grant` carry digests only.
  - No route was added.

## Commits

- `da4df79` feat(security): ask before opening an address the model put together. Backend, tests, docs, CHANGELOG, CLAUDE.md, decisions D-0264 to D-0269.
- `c482fac` feat(chat): card for an address MIZAN put together, and site grants as chips. Frontend, Vitest, mock server and Playwright.
- `5a8aceb` test(security): the saved-preferences entrance has its own case (the file now has 48 tests, all passing).

## Calls covered (`ADDRESS_TOOLS`), decided in `_execute_tool_checked` after Amanah's hold

- **Address in `url`:** `http_get`, `http_post`, `web_browse`, `web_read`, `web_fetch`, `fetch_url`, `browse`, `browse_url`, `navigate`, `extract_content`, `take_screenshot`, `click_element`, `fill_form`, `send_webhook`, `cloud_api_call`, `cloud_git_clone`.
- **Other places:** `cloud_register_service` (`base_url`), `cloud_api_chain` (`steps[].url`), `shahid_read` and `shahid_submit` (`steps[].url` and `origins[]`).
- **Not a request:** `majlis_moltbook_send.endpoint`, a path on a fixed host.
- **Test:** `test_every_tool_with_an_address_parameter_is_in_the_table` scans the tool schemas in `agents/base.py`, `specialized.py` and `skills/builtin/*`.
- **Who calls them:** the model loop, Tadbir recipes, sub-agents, replays, a decided held action (whose exact grant is honoured), and the watcher page read (bound, see below).

## Context entrances (all in `tests/test_composed_address.py`; each case asserts its own entrance name through a spy)

| Entrance | Test case |
|---|---|
| a tool result (this turn) | `before_any_outside_text…` |
| a tool result (an earlier turn) | `a_tool_result_of_an_earlier_turn_still_counts` |
| an earlier answer | `earlier-answer`, plus `an_earlier_clean_answer_keeps_the_chat_clean` (stored clean flag vs an older chat) |
| pasted or fenced text | `pasted-in-history`, `a_host_only_in_pasted_text…` |
| an image | `image` |
| recalled memory | `recalled-memory` |
| stored sentences | `stored-sentences` |
| knowledge or a file's text | `knowledge` |
| an activated skill | `skills` |
| a hand-off or nested run | `hand-off` |
| the saved plan | `plan` |
| lessons | `lessons` |
| persona | `persona` |
| project instructions | `conventions` |
| a connector's tool description | `connector` |
| an installed skill's description | `installed-skill` |
| other context | `other-context` |

The connector and installed-skill entrances are new and found while building: the schemas offered with the request carry outside words.

Saved preferences: `preferences`.

A run with no record bound counts as outside text.

Other tests:
- normalisation, 9 cases: case, port, trailing dot, empty path, IDNA, trailing slash, `%41`, path case, fragment;
- a line-split address;
- a prefix with data appended;
- own host plus `www`, and a subdomain that asks;
- Always for this site, and revoking it;
- a tool-level Always does not cover a composed address;
- unattended hold with fingerprint;
- refusal with no approval context;
- the setting `off`, `ask`, unset and an invalid value;
- Sakk receipts without the address;
- a redirect hop;
- Mahw erasure;
- the research run, in llm and in hybrid mode.

## What failed first

- **Backend.** On `ae285df`: 30 failed, 15 errors (the fixture imports `security.composed`), 1 passed. The one that passed is the `off` parameter, which by design restores the old behaviour. Output: `r24-failing-on-ae285df.txt`. One more test was added after that capture (a tool-level Always does not cover a composed address).
- **Vitest.** 6 of 6 failed on `ae285df` (`r24-vitest-on-ae285df.txt`).
- **Broken while building, and fixed.**
  - My refusal came before Amanah's hold when no one could approve; the hold now goes first, as it was.
  - `test_amanah.drive` and one harness test called the loop or a tool outside `execute` with no record. Their setup now binds a record of the person's words; no assertion changed.
  - `_watcher_page` would have been refused for the same reason. It now binds the address the person saved with the watcher.

## What remains possible

- A page can offer many addresses word for word, and the model's choice among them carries a few bits.
- A search query goes to the search provider.
- Connectors send data to the service the person connected.
- Sandbox code reaches the egress allowlist (`MIZAN_SANDBOX_EGRESS_ALLOW`, default: registries, GitHub, CDNs).
- An administrator's shell runs on the server.
- Inside the Shahid container, navigation is limited to the given origins but is not checked again hop by hop.

## Check tails

- `ruff check backend/ tests/`: All checks passed. `ruff format --check`: 394 files already formatted. `mypy backend/`: Success, no issues in 376 source files.
- pytest at `c482fac`: 161 passed; 292 passed, 1 skipped.
- Earlier runs: 145, 336 (+1 skipped), 77, 174, 111, 110, 127, 20 and 145 passed. With `/proc/mizan-nope`: 142 passed (composed, amanah, approval_scope, unattended, mahw). The new file's own fixture sets its data dir, so that run tests the other suites.
- Hybrid mode: conftest pins `llm`, so hybrid is covered by the new file's parametrized `orchestration` fixture (the ask case and the research run) and by `test_tadbir.py`.
- Frontend:
  - typecheck exits 0;
  - lint: the oxlint cap passes and the colour ratchet is 1491 of 1491;
  - Vitest: 66 files, 744 passed;
  - build passed;
  - size: entry 178.83 of 190 kB.
- Playwright (`composed-address.spec.ts`, ports 8787 and 4197): 8 passed, desktop and phone, with axe.
- `forge precommit`: passed on the first commit. On the second it warned about completeness only, because the docs went in the first commit.

## Chosen differently, and why

- No `changelog.d/`: this repository adds entries under `[Unreleased]` → Security in `CHANGELOG.md` (that rule is forgekit's).
- Site grants are listed in the Composer's Always chips, which are fed by `useAllowedAlways` in `ChatControls.tsx`. That is where the chips already are.
- A connector's tool descriptions and installed skills' descriptions were added as entrances. They are outside words that the brief's list did not name.
- An earlier answer counts as clean only through a stored per-chat flag (digests only), so older chats count as outside text until a clean turn is stored.

## Review fixes (first review)

Commits (on top of merge 6115240): 45f7a7d (backend, all four findings and both should-fix items, with `tests/test_composed_address_review.py`), 2b79b76 (frontend: paste marks, data card), bcd767b (docs, changelog, CLAUDE.md line, D-0270..D-0275). The backend fixes share `composed.py`, so they are one commit, not four. Nothing pushed.

Failing first: the new test file on the merged tip (exported to `cd-tip`): 41 failed, 5 passed (positive and unchanged cases), 1 error (SSE fixture). Output: `r24-review-failing-on-merged-tip.txt`. Frontend: `pasteMarks` did not exist on the tip; the data-card test fails without `kind`.

1. Echo laundering. Rule: only `SOURCE_TOOLS` (search, fetch, browse, Shahid, cloud API, email, webhook, any connector tool) give addresses, and never one in the call's own params. Shell, files read back, notes, sub-agent reports give none. Remains: a page can offer many addresses and the choice carries a few bits; an address only a file holds asks once.
2. Unmarked paste. Rule: composer records paste/drop and sends `pasted`; unmarked is typed only up to 200 chars (p99.9 of 2,942 Qasd seeds = 164), longer is outside text. Remains: an unmarked message up to 200 chars can carry a short paste; a long typed message from a non-marking client asks once more.
3. Summary. Rule: told by its header, never its role; neither given nor own; counts as outside text. Remains: an earlier long message in a chat not proven clean.
4. Data. Rule: body, payload, form values or headers ask every time after outside text is read (card shows the text, Allow once or Deny only), held unattended, refused with no approval context. Remains: a connector tool sends to the service the person connected; sandbox code reaches its egress allowlist; an admin shell runs on the server; search queries go to the search provider.
5. Playwright: route guard checks navigation and redirect hops. 6. Redirects: strict hops for given addresses on every path (http_get/post admin and user, browser fetch, `extract_url`, Playwright), www/https twin tolerated; `cloud_api_call` and `git clone` follow nothing. Shahid's in-container hops are not re-checked; `ssh_remote` and `check_email` hosts are not in `ADDRESS_TOOLS`.

Existing `test_composed_address.py` redirect test left unchanged (hook-level, no `strict_hops`). Composer.tsx and ChatProvider.tsx belong to another PR; the edits are small and will need a merge.

Checks: ruff and format clean; mypy on the three touched backend files clean; pytest 95 passed (own data dir, `/proc/mizan-nope`, hybrid); 140 passed on amanah, approval scope, context engine, tool catalog, unattended; api reference 3 passed; frontend typecheck clean, lint ratchet 1491/1491, vitest 781 passed, test:utils passed; Playwright composed-address 12 passed (desktop and phone, axe included). Not run: build/size.

## Second review fixes

Commits on top of bcd767b (not pushed): 96d15d3 (1), 6c5467d (2), 87abcc1 (3), 9fd2136 (4), 5c769d3 (5), 587fce7 (6), plus the CHANGELOG line. Decisions D-0276 to D-0281. Failing output per item: `r26-item1-failing-on-bcd767b.txt` (23 failed, 29 passed), `r26-item2-failing-on-item1.txt` (14 failed), `r26-item3-failing-on-item2.txt` (9 failed), `r26-item4-failing-on-item3.txt` (6 failed, 4 passed), `r26-item5-failing-on-item4.txt`, `r26-item6-failing-on-item5.txt` (6 failed).

1. Linear reading. Rule: one left-to-right scan (`https?://` start, whitespace/quote stop, at most 16 trailing marks trimmed), no backtracking pattern on the path; bounds are a second layer (100K chars per text, 8,192 per address, 500 per text, 3,000 per run, 400K per result, 1M of history); past a bound an address is never given. `fahm._own_words` had its own exponential growth on empty regions, fixed. Timings on 1 MB of 23 shapes (subprocess, 12 s cap, 1.5 GB limit): addresses_in 0.02 s worst; bind with a 1 MB result 0.30 s; with a 1 MB message 0.12 s; with paste marks 0.34 s; with 2,000 big strings 0.29 s. Cannot catch: nothing about speed; an address longer than the bound is asked about, never read.
2. Commands and code. Rule: addresses in `bash`, `workspace_run`, `workspace_sandbox`, `git_operation`, `python_exec`, `ssh_exec(_script)` are read as the call's own addresses (URLs, and the bare host a network client such as curl, wget, nc, dig, scp is given), then the ordinary rule applies. Egress allowlist named in docs. Cannot catch: an address built from pieces in code, a client not in the table, an address in a file the command reads.
3. Host parameters. `HOST_PARAMS` for `check_email` and seven ssh tools, read as `https://<host>/`; a test fails when a tool gains a `host` parameter not in the table.
4. Laundering. Rule: an address in a result is given only if the model did not write it earlier (parameters noted before every call runs, assistant text each turn, sub-agent briefs, earlier assistant turns of the chat, kept per chat as digests). Compared after HTML unescape (3 layers), percent-decode of unreserved characters, host case, IDNA, default port, trailing dot; keys are whole, scheme-and-www-free, and host plus path. An address already given stays givable when copied. Cannot catch: an address spelled in pieces across strings, or re-encoded in a way the keys do not fold.
5. Data card. `_Pending.offers_always`; the broker refuses `always` on a data card; the endpoint answers 409 `always_not_offered`; the card stays open. No UI change (it already hides Always).
6. Unmarked messages. (a) No marks: exact addresses written only, no own host, for the current and earlier messages; composer `[]` keeps the own-host rule; test harness `run()` now sends `pasted=[]` by default, `unmarked=True` for the old behaviour (two long-message tests use it; one test renamed to say the composer marks it typed). (b) Every copy of a pasted span is outside (interval cover, overlaps joined, over 20,000 copies = whole message outside). Cannot catch: an API client sending `pasted: []` vouches for itself.

Playwright hop guard: already tested with a fake page and route and no browser (`test_the_browser_page_guard_applies_the_rule_to_a_redirect_and_a_navigation`).

## Third review fixes (afbd118)

Failing first: `r27-s1-failing-on-0a03680.txt` (23 admin host-shell/python probes failed, the reader report 1, the 3.4 s dotted-result timing test 1). Gates: `r27-gates.txt` (263, 217 and 63 passed with a scratch data dir and again with `/proc/mizan-nope`; 95 passed in hybrid); ruff, format and `mypy backend/` clean; vitest 782 passed; typecheck, lint and the colour ratchet pass.

- S1 (D-0282). In a tainted run, an administrator's `bash` or `python_exec` that the reader cannot read in full asks in every mode (command card, Allow once or Deny, no Always), is held unattended and is refused with no context. Reader: `security/shell.py` tokens (`simple_commands`, `program`, `segments`) plus `composed.OPAQUE_CLIENTS`, `/dev/tcp`, `-K`, inline interpreters, computed words and arguments for network programs; python by `ast` (sockets by host name, non-literal request addresses, `eval`, `exec`, imports by name). `command_addresses` now also reads through that tokenizer (`(curl h)`, `$(curl h)`, backticks, `sh -c`, `--url=h`), so those read in full ask as addresses. Non-admins are unchanged (sandbox egress allowlist). Frontend: a `command` card kind. Cannot catch: a script file or binary that connects, a remote already configured in git or ssh config, `session.get(var)` in code that never names `requests`.
- S2. `docs/amanah.md` lists what the reader cannot see and says the administrators' host shell has no egress layer, so this rule is its only guard.
- N2 (D-0283). `TOTAL_READ` 400K to 100K and 1,500 address candidates per tool result: the hostile dotted-address result went from 3.2 s to about 0.1 s; 300 ordinary links are still all given.
- N1. Documented only: a tool that rewrites an address can turn a composed address into a given one.
- PR body: no file for this change existed in the scratchpad (`l-pr-body.json` is another PR's), so none was edited.

## Fourth review fixes (951b67e)

Failing first: `r28-failing-on-afbd118.txt` (40 failed: 33 commands that are not known to stay local ran silently for an admin, 6 python cases, the card test, the 300-link test). Gates: `r28-gates.txt` (342, 217, 63 passed with a scratch data dir and again with `/proc/mizan-nope`; 95 in hybrid), ruff, format, `mypy backend/` clean; vitest 783 passed, typecheck, lint and the colour ratchet pass.

- Rule turned around (D-0284). In a tainted run an admin `bash` command runs unasked only when read whole with literal arguments (no `$`, backtick, `<(`, `<<`) and each program is on `composed.LOCAL_PROGRAMS` (ls, cat, grep, rg, find without -exec/-ok, git status|log|diff|show|branch, pip list|show|freeze|check, `python3 --version` and the like), or is `curl`/`wget` with its addresses found (exact-address rule). Everything else asks: aliases, functions, wrappers, other interpreters, mail/aws/gh/rclone, `git commit -m "$(date)"`. `python_exec` always asks an admin; the python reader is gone. Untainted runs and non-admins unchanged. One earlier "readable" test list was changed on purpose (`pip install`, `python app.py` and python snippets now ask).
- Card (D-0285). The real bug: the host label I meant to add in `afbd118` never landed, so the card had `host: ""` and `parseComposed` dropped it. Fixed with the honest label "the host shell" (the parser stays strict). A backend test builds the card from a real `judge()` verdict and compares it to `frontend/src/utils/fixtures/composed-command-card.json`; Vitest parses and renders that file.
- Counting (D-0286). `addresses_in` counts addresses, not trailing-mark variants; 300 links in one text are all given. Docs say so.
- Cannot catch: a command the person allows runs with their authority; a replaced local program on the table is trusted. Cost: an admin gets a card for ordinary build and test commands after outside text was read.

## Fifth review fixes

Failing first: `r29-failing-on-951b67e.txt` (56 failed: comments and newlines, redirections and writers, unlisted options, env assignments, path tricks, curl and wget uploads, config, proxy and file output; the 28 ordinary read commands and the untainted runs passed on the old code). Gates: `r29-gates.txt` (510, 217, 63 passed with a scratch data dir and again with `/proc/mizan-nope`; 95 in hybrid), ruff, format, `mypy backend/` clean. The frontend did not change, so no Vitest run.

D-0287. A command runs unasked in a tainted admin run only if it is one line with no comment; has literal arguments; writes nothing (any redirection or `tee` asks, except `>/dev/null`, `2>/dev/null`, `&>/dev/null`, `2>&1`, and `< literal-path`); every program is on `composed.LOCAL_PROGRAMS` with only its listed flags and subcommands, by a bare name or an exact system path, with no `VAR=` in front; or it is a plain `curl` GET (`wget` only with `--spider`) of an address the reader found. One earlier test expectation changed on purpose: `curl -o out.json <url>` now asks. Cannot catch: a command the person allows; a replaced program on the table.

## Sixth review fixes (D-0288 to D-0290)

F1 (digit filter hid the next flag), F2 (-X and -H found only as whole words) and F4 (git branch x) fixed in one commit. `_read_options` parses each program's words as getopt does: short clusters letter by letter, a value flag takes the cluster's rest or the next word, long options by exact name (abbreviations ask), `--` ends options, per-program positional limits (`git branch`: none), allowed values (`curl -X/--request`: GET or HEAD in every form), no `@` header value. Safe redirections are stripped before tokenising; no word is filtered. Value flags that git or rg may or may not give the next word (`--pretty`, `--format`, `--color`) never consume it, so a misread can only ask more. Added `--author --since --until --grep` for git log.
Failing first: `$S/r30-failing-on-7452f90.txt` (45 failed on 7452f90). Property test: 6,710 seeded cases over every table program plus 800 find cases; the real `git log --output` then `git status` chain in a temp repo asks at step one.
Remaining (judged, D-0290): F3 data in a literal `-H` value or query string, and separate cat-then-curl steps.

## Round 7 (D-0291, D-0292)

N1: any `{` or `}` in a host-shell command asks (the tokenizer turned `-{s,X}` into `-s X`). N2: curl and wget take exactly one non-option word, a literal `http(s)://` address without `[ ] { }`; a second address, `--url`, words after `--` and URL globbing ask.
Failing first: `$S/r31-failing-on-fa34547.txt` (27 failed on fa34547). The chain test now judges and runs each step through real bash (a step runs only if not asked), for the plain and two brace spellings. Property tests: 6,710 cases plus 1,760 attacker-form cases (quoting, braces, globs, `$'..'`, `--` positionals, second URLs of other schemes).
Gates: composed files 690, amanah group 217, catalog/unattended/api-reference 63, in both data-dir modes; hybrid 95; ruff, mypy, forge precommit clean.
