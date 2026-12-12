# M6a Writing: builder report

- Worktree: `/home/user/wt/mizan-writing`
- Branch: `ccr-7b6d230e-z77qst-writing`
- Base: origin/main 8800c5a
- Date: 8 Dec 2026

## Status: committed (8 commits on `ccr-7b6d230e-z77qst-writing`, not pushed: the 3 below, then 5 review fixes in the addenda)

| SHA | Commit | Files |
|---|---|---|
| `6b51cab` | `feat(writing): documents store, routes and AI actions` | 14: `backend/writing/*`, `backend/api/main.py`, `backend/tadbir/lisan.py`, `backend/requirements.txt`, `pyproject.toml`, `tests/test_writing.py`, `docs/api-reference.md`, `docs/openapi.json`, `docs/writing.md`, `.forge/decisions.md` |
| `dbd4721` | `feat(writing): editor, list and Save as document` | 23: `frontend/` package files, `.size-limit.json`, router, `index.css`, `ChatMessage.tsx`, `ChatThread.tsx`, `src/features/writing/*`, `WritingPage.tsx`, `WritingEditorPage.tsx`, `e2e/mock-server.mjs`, `e2e/writing.spec.ts` |
| `d15ba5e` | `docs(writing): changelog, CLAUDE.md and DESIGN.md` | 3: `CHANGELOG.md`, `CLAUDE.md`, `DESIGN.md` |

- **Totals:** after these 3 commits, 40 files, +5709 / −12 against 8800c5a. At `efda8f0`, the branch head: 42 files, +5989 / −12, and the working tree is clean.
- **Trailers:** each commit ends with both lines, checked by grep (2 of 2 in each).
- **Files left out:** `.forge/state.md` and `node_modules` are not in any commit.
- **Gate:** `forge precommit` passed for each set. Set 1 printed `✓ staged changes pass (14 file(s), warn)` and set 3 printed `✓ staged changes pass (3 file(s), warn)`. Set 2 printed one warning, which does not block: `[completeness] code staged with no doc/state artifact`, then `→ allowed (warn mode)`. Its docs are commit 3.
- **Probe:** before each commit, the lead's probe (the gate's `hasSecret && redactSecrets !== l` rule over staged added lines) printed nothing for set 1 (14 files), set 2 (23 files) or set 3 (3 files). I ran it with the default options and with `entropy: true`.

### The commit gate: what happened and the fix

1. **Refused twice.** Before the lead's decision, `forge precommit` refused the backend commit twice with the same finding: `✗ [secret] staged added lines look like a credential in: tests/test_writing.py`. Under the hard rule I stopped and reported it. I never used `FORGE_COMMIT_GATE=0` or `--no-verify`.
2. **The cause.** ForgeKit's detector over every added line flagged one line, `tests/test_writing.py:311`: `calls.append({... "max_tokens": max_tokens})` redacts to `"max_tokens": [REDACTED]`. ForgeKit's `KEYISH` matches `token` anywhere in a key, so a value of 8 or more characters assigned to a key ending in "tokens" reads as a credential. It is a false positive: there is no secret. My first fix moved the HOSTILE fixture's base64 `data:` payloads to run-time `base64.b64encode`. It was harmless (the document is byte-for-byte the same) but beside the point, because line 311 was there both times.
3. **Correction: my proposed fix would not have passed.** My first report proposed `calls.append(dict(..., max_tokens=max_tokens))` and said that with it the scanner would flag nothing. I had not run the rule on that form. The lead did, and it is refused too: `max_tokens=[REDACTED]`. Any key ending in "tokens" that is assigned a value trips the rule.
4. **Applied at the lead's decision.** The call recorder now stores the limit under a key that is not a credential word: `calls.append({"system": system, "user": user, "task": task, "limit": max_tokens})`. No assertion read `["max_tokens"]`. The recorder's readers use only `system`, `task` and the number of calls (lines 442–471, 552–593), so the tests check exactly what they checked before. ForgeKit and its config were not changed.

## What was built

**Backend**

`backend/writing/`:
- `store.py`: per-person SQLite at `private/<sha256(owner)>/writing.sqlite3`, with versions and an If-Match lock.
- `export.py`: markdown-it-py with `html=False`, then an nh3 allowlist, `dir=auto`, and CSP plus nosniff headers.
- `assist.py`: rewrite, shorten, continue and explain through Lisan task `writing`, plus cite and `insert/quran`.
- `chat.py`: turns a chat answer into Markdown.

Routes in `backend/api/main.py`, all under `/api/writing*`:
- list, create, get, PATCH (If-Match: 428/409), delete
- versions, restore, export (md or html)
- assist
- `insert/quran` (no model call)
- `from-chat` (owner-checked)

`docs/api-reference.md` and `docs/openapi.json` were regenerated: 407 routes.

**Frontend**
- Library → Writing (`/library/writing`) and the editor (`/library/writing/:docId`). The editor uses TipTap 3.35.2 with `@tiptap/markdown` and `textDirection:"auto"`, and loads with its route only.
- Autosave every 1.5 s with If-Match. A save from another tab shows "Edited elsewhere: reload or keep yours".
- A bubble menu and a keyboard-reachable toolbar menu for the AI actions.
- Each suggestion is a word-diff card with Accept and Reject.
- A Versions sheet, which closes after a restore so the restored text is visible.
- An Insert-an-ayah dialog.
- "Save as document" under Deep research answers.

**Docs**
- `docs/writing.md` (new).
- CHANGELOG `[Unreleased] → Added`.
- CLAUDE.md: a Key Files line, the router list, the route count, and TipTap among the heavy libraries.
- DESIGN.md: the heavy parts and axe lists.

## Gates (results from this session)

| Gate | Result |
|---|---|
| `ruff check backend/ tests/ && ruff format --check backend/ tests/` | `All checks passed!` / `593 files already formatted` |
| `PYTHONPATH=backend:. mypy backend/` | `Success: no issues found in 349 source files` |
| Targeted pytest (`tests/test_writing.py`, `test_api_reference`, `test_amanah*`, `test_sidq*`) | `88 passed in 23.43s` |
| The same with `MIZAN_DATA_DIR=/proc/mizan-nope` | `88 passed in 22.55s` |
| `tests/test_writing.py` after the base64 change | `25 passed` |
| `npm run typecheck` | exit 0 |
| `npm run lint` | exit 0. oxlint: 155 warnings against a cap of 162, none in Writing files. Colour ratchet: `Raw palette colour classes: 1529 (allowed 1529)` |
| `npm test` (Vitest) | 35 files, `252 passed` |
| `npm run build` | exit 0 |
| `npm run size` | all budgets pass (table below) |
| Playwright `e2e/writing.spec.ts` | `6 passed` (3 tests × desktop and phone) |
| Playwright full suite | `87 passed, 17 skipped` (4.3m), 0 failed |
| `forge verify` (fresh `MIZAN_DATA_DIR`, `FORGE_VERIFY_TIMEOUT_MS=3600000`) | **PASS**, exit 0. Suites: `pytest -q=PASS, npm test (frontend)=PASS, npm test (vscode-extension)=PASS`. 40 changed files, 3/3 packages covered (1 excluded), 302 symbols checked. Its "not in codebase" list (`HTTPException`, `Query`, `Depends`, `Header`, `getattr`, `isinstance`, `zip`, `max`, …) is FastAPI imports, Python builtins and English words, not a missing symbol. Provenance run 3bead121-4fcb-41e6-8ca8-acd85b433a53 |
| `forge precommit` | Refused twice before the lead's decision (Status). After the `limit` key: **passed** for all three sets |
| After the commits: targeted pytest (`tests/test_writing.py tests/test_api_reference.py tests/test_amanah.py tests/test_amanah_evidence.py tests/test_sidq.py`) | `88 passed in 20.89s` |
| The same with `MIZAN_DATA_DIR=/proc/mizan-nope` | `88 passed in 22.09s` |
| After the commits: `npm test` in `frontend/` | `Test Files  35 passed (35)`, `Tests  252 passed (252)` |
| `forge docs sync` | STALE on 327 generic identifiers (noise such as `Lisan`, `sha256`, `failed`). The genuinely stale lists in CLAUDE.md and DESIGN.md were fixed |

Size budgets (gzip):

| Budget | Size | Limit |
|---|---|---|
| Entry | 172.38 kB | 190 kB |
| Chat | 59.44 kB | (unchanged) |
| Code | 34.82 kB | (unchanged) |
| Merge | 8.81 kB | (unchanged) |
| Writing list (new) | 1.57 kB | 4 kB |
| Writing editor (new) | 162.69 kB | 175 kB |
| Styles | 33.6 kB | 40 kB |

How the e2e suite was run locally: Playwright 1.65.1 expects Chromium 1255, and this machine has 1243. I ran the suite through a scratchpad config that sets `launchOptions.executablePath` to the 1243 headless shell. That config is not committed, and the repo's config is unchanged.

## Decisions recorded (`.forge/decisions.md`)

- **D-0036**: the store. One SQLite file per person, limits of 1 MB and 500 documents, If-Match returning 409/428, and 503 `store_unavailable`.
- **D-0037**: Markdown is the only stored form.
- **D-0038**: HTML export is markdown-it-py (`html=False`) followed by an nh3 allowlist (http/https/mailto).
- **D-0039**: the AI actions. Limits, Amanah guard and scrub, Sidq, cite through Ahl al-Dhikr with no model call, and suggestions only.
- **D-0040**: Satr is not applied to a stored document, and no document text is logged.
- **D-0041**: `from-chat` is owner-checked and takes only answers.
- **D-0042**: a version at most every 5 minutes and before every restore, keeping the last 50.
- **D-0043**: editor links use `isAllowedUri` (http/https/mailto), not `protocols`. Its reason was corrected in place after reading the TipTap 3.35.2 Link source.

## Security requirements: where each is tested (`tests/test_writing.py`)

- **Owner checks with two users** on every route: another person's id is 404, the same answer as an unknown id.
- **Hostile documents through the export.** The input includes script, raw HTML, `javascript:` and `data:` links, an svg onload, and event attributes. The tests assert none of them survive, check the CSP header, and check `dir=auto`.
- **Hostile documents through the AI actions.** An injected instruction is fenced and neutralised, and the payload is scrubbed from the answer.
- **The rest:** If-Match (428/409), versions and restore, the size and count limits, the selection limits, `insert/quran` making no model call, `from-chat` on someone else's chat (404), and an unwritable data folder (503).

## Open questions

1. **ForgeKit `KEYISH`.** It reads any key ending in "tokens" with an assigned value as a credential. The lead is raising this with ForgeKit. The test now uses the key `limit`.
2. **Mahw does not erase Writing documents.** They are not chat-bound. A document saved from a chat keeps its words after that chat is erased. D-0036 says "Mahw-style erasure by directory", which is looser than what was built. Should erasing a chat also erase documents whose `source.chat_id` names it, or only unlink them?
3. **`cite` runs with no web search** (`consult(web=None)`): the person's `ilm` and Wikipedia only. Is that the wanted scope?
4. **Route count and merges.** CLAUDE.md now says 407 routes and `api-reference`/`openapi.json` are regenerated. Both will conflict with M5a, which also adds routes. Whichever PR merges second regenerates them (brain fact `api-reference-merge`).
5. **npm version.** npm 10.9.9 is installed, while `engines` asks for npm >= 11. Install prints an EBADENGINE warning but works.
6. **`protocols` vs `isAllowedUri`.** The libraries file suggested TipTap's `protocols` option for links. It can only add schemes, so `isAllowedUri` is used instead (D-0043).
7. **Chromium version.** Playwright 1.65.1 expects Chromium 1255, and this environment has 1243. CI uses its own install.
8. **Architecture docs.** `docs/architecture.md` and `docs/diagrams/` were not updated for Writing. They need an Archify re-render at a pinned commit, which is better done after the merge.
9. **Bundle weight.** `prosemirror-tables` (about 15 kB gzip) comes in through the bubble menu's dependency chain. It sits inside the editor's own 175 kB budget.
10. **RTL blockquote border.** The shared `.prose blockquote` border is on the physical left, so an RTL ayah quote has its rule on the far side. The fix belongs to the shared style (`border-inline-start`) and touches chat too, so it was left alone.
11. **Restore behaviour change.** Restore now closes the Versions sheet. On a phone the sheet covered the whole editor, so the restored text was not visible.
12. **No memory notes** were read or used for this work.

## Handoff

```
forge handoff "M6a done" --next "review + PR"
```

This rewrote `/home/user/wt/mizan-writing/.forge/state.md` (27 lines, not committed). It replaces the earlier handoff, which named the commit-gate blocker that is now resolved. The lead plans to merge `main` (after M5a) into this branch and run `forge verify` again.

## Files

- Report: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/m6a-report.md`
- Detector scripts (read only): `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/find-secret.mjs` and `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/scan-all.mjs`
- forge verify log: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/forge-verify.log`
- Local Playwright config (not committed): `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/pw-writing.config.ts`

---

## Addendum: review fixes (after the review of d15ba5e, verdict ALLOW)

Every item was done tests first. Each commit has the two trailers and passed `forge precommit` with the hooks on. The lead's secret probe printed nothing for each staged set. Nothing was pushed, and `main` was not merged in.

| # | Item | Commit | The test that failed first |
|---|---|---|---|
| 1 | A source that is not a web address is never a link | `a956eba` | **Vitest** `Findings.spec.tsx` › "shows a source that is not a web address as text, never as a link". It failed because the list dropped non-web sources (`Sources: 4` not found). **pytest** `test_a_source_that_is_not_a_web_address_keeps_no_url`: 8 of its 10 cases failed (`javascript:`, `//host`, `data:`, `file:` × supported/contradicted). |
| 3 | Host-relative addresses dropped from the HTML export | `10b2f27` | `test_a_host_relative_address_is_not_kept_in_the_export`: `'evil.example'` was found in the exported page. |
| 4 | `docs/writing.md`: what Find sources asks and keeps, and what happens to a chat copy | `6ea40eb` | (docs only) |
| 2 | Tables and images kept by the editor | `46e9d1f` (budget 180 kB at the lead's decision; Addendum 2) | `extensions.spec.ts`: both cases failed on the d15ba5e list (StarterKit + Markdown) |

**What each fix does.**
1. `assist.cite` sends a source's `url` only when it is http(s) with a host (`_web` now also requires a netloc), and `""` otherwise. The source is still listed with its verdict and quote. `findingsView` keeps every source and gives each an `href` only for a web address, and the list renders any other source as text. Before this, `findingsView` silently dropped such sources. The old spec case was changed to assert `href` per source, which checks the same thing more strictly.
2. (Item 3.) `export.clean` uses nh3's `attribute_filter`, which drops an `href` or `src` matching `^[\s\x00-\x1f]*[/\\]{2}`. That covers `//host`, `///host`, `/\host`, `\\host` and a leading space. markdown-it already percent-encodes backslashes, but raw HTML given to `clean` does not. The element and its words stay. Relative paths, `#anchors`, `http(s)` and `mailto` are unchanged, and the test asserts that.
3. (Item 4.) The docs describe the code as it behaves:
   - Find sources asks the person's `ilm`, then Wikipedia (the first 300 characters of the passage as the search). **There is no web search**: `cite` passes `web=None`, while chat passes `web_search`. **This differs from the lead's wording, "Wikipedia and web search, as chat does"**, and needs the owner's decision.
   - A deen passage is asked of `ilm` only.
   - (Superseded by `efda8f0`, Addendum 2: Find sources now keeps nothing.) Settled claims joined the person's `ilm`. They were not removed when the document was deleted or a chat was erased, and Daftar did not list them.
   - A from-chat document is the person's own copy: Mahw neither erases it nor searches it, and its `source` keeps the erased chat's id.

### Item 2: the fix works but the size budget is exceeded, so I stopped and am asking (resolved: Addendum 2)

**Done, in the working tree** (not committed):
- `features/writing/extensions.ts` exports `writingExtensions()`, and the page uses it.
- The list is StarterKit (as before), plus `TableKit`, plus `Image.configure({ allowBase64: false })`, plus `Markdown.configure({ markedOptions: { gfm: true } })`.
- `@tiptap/extension-table@3.35.2` and `@tiptap/extension-image@3.35.2` were installed with `--save-exact`. Both are MIT, from registry.npmjs.org, and the lockfile has +29 lines.
- No toolbar buttons were added.

**Before the fix**, the round trip lost the whole GFM table and turned the image into its alt text, "Counts by site". Heading, bold, link, nested and numbered lists, blockquote and code block were all exact.

**After the fix**, nothing is lost. The output differs from the input **in whitespace only, and only around the table**. I checked this byte for byte in a probe and then deleted the probe.
- Each cell and each rule-row run of dashes is padded to its column's width: `| Site  | Count |`, `| ----- | ----- |`, `| North | 3     |`.
- The table has one more blank line before and after it, so there are two blank lines on each side. When the table is the last block, the output also ends with `\n`.
- The cause is TipTap 3.35.2's `renderTableToMarkdown`: its output starts with `"\n"`, ends with a newline after the last row, and the block joiner adds `"\n\n"`.
- **It is stable**: a second save writes the first save's text byte for byte.
- A `data:` image already written in the Markdown is kept as written. `allowBase64: false` only stops pasted HTML from bringing one in. The comment in `extensions.ts` says so.

**The test I committed to nothing yet, and the oracle change the lead should judge.** The spec still compares exactly (`toBe`). Its expected value is no longer the input: it is a literal `SAVED` string, which is the input with exactly the two whitespace changes above. A comment names both changes. A second case checks that `SAVED` round-trips to itself. With the d15ba5e list both cases fail, and with the fix both pass. I did not normalise or trim anything. **If you count this oracle as loosening, the alternative is to strip the extra blank lines by extending `Table`'s `renderMarkdown`. Cell padding would still differ unless the test document's table is written already padded.**

**Size**, which is the blocker:

| Chunk | Size | Limit | Result |
|---|---|---|---|
| Writing editor route, with item 2 | 176.74 kB | 175 kB | over by 1.74 kB, `npm run size` exits 1 |
| Writing editor route, committed HEAD `6ea40eb` (item 2 set aside, built, then restored and checksummed identical) | 162.74 kB | 175 kB | passes |

- **Where the 14 kB comes from.** `prosemirror-tables` and `@tiptap/extension-table`, which `TableKit` brings in, plus about 2 kB for `@tiptap/extension-image`. My earlier note that `prosemirror-tables` was already in the editor chunk through the bubble menu was **wrong**: it was not.
- **What else could be trimmed.** Nothing else in the chunk: no word-diff library, and the rest is TipTap and our own UI.
- **Options I ruled out.**
  - Moving the extensions into a separate lazy chunk would only hide the same bytes from the route budget.
  - Writing our own table nodes would replace the package you chose.
- **What I did not do.** I did not raise the budget, because you said the chunk must stay within `.size-limit.json`.

**Question:** may I raise the "Writing editor" budget in `frontend/.size-limit.json` from 175 kB to 185 kB (about 8 kB of headroom over 176.74; the entry bundle is unchanged at 172.37 of 190 kB)? Or would you prefer tables without the editing plugins, which would mean our own nodes? On a yes, item 2 is one commit: `fix(writing): the editor keeps tables and images`, with the budget change in it.

### Gate output tails (tree = committed HEAD `6ea40eb` plus uncommitted item 2)

- `ruff check backend/ tests/`: `All checks passed!`
- `ruff format --check backend/ tests/`: `593 files already formatted`
- `PYTHONPATH=backend:. mypy backend/`: `Success: no issues found in 349 source files`
- `tests/test_writing.py tests/test_api_reference.py`: `39 passed in 21.77s`
- The same with `MIZAN_DATA_DIR=/proc/mizan-nope`: `39 passed in 21.01s`
- `npm run typecheck`: exit 0
- `npm run lint`: exit 0, `Raw palette colour classes: 1529 (allowed 1529).`
- `npm test`: `Test Files 36 passed (36)`, `Tests 255 passed (255)`
- `npm run build`: `✓ built in 1.92s`
- `npm run size`: **exit 1**. Writing editor: `Package size limit has exceeded by 1.74 kB`, `Size: 176.74 kB gzipped` against 175 kB. Every other budget passes: entry 172.37/190, chat 59.44/70, code 34.82/35, merge 8.82/12, writing list 1.57/4, styles 33.6/40 kB.
- At committed HEAD without item 2: Writing editor `162.74 kB` against 175 kB, exit 0.
- `forge precommit`: passed for each of `a956eba` (6 files), `10b2f27` (3) and `6ea40eb` (1). On the now-empty index it prints `nothing staged — nothing to gate`.

### New open questions

- **Find sources and web search.** It does not use web search (`web=None`). Should it, as chat does? The docs describe it without.
- **Seeing and forgetting `ilm`.** (Resolved by `efda8f0`: Find sources keeps nothing.) Claims a document's Find sources settled joined `ilm` with no place to see or forget them.
- **A wrong note in my first report.** Open question 9 said `prosemirror-tables` "comes in through the bubble menu's dependency chain". That was wrong: before item 2 it was not in the editor chunk.

## Addendum 2: item 2 committed, and Find sources keeps nothing

Both are committed on `ccr-7b6d230e-z77qst-writing`. Nothing was pushed and `main` was not merged in. Each commit ends with both trailers (grep: 2 of 2 in each of the 8 branch commits). `.forge/state.md` and `node_modules` are in no commit. Before each commit, the lead's probe rule (`hasSecret && redactSecrets !== line` over the staged added lines, per line and as one text, default options and `entropy: true`) found nothing.

| SHA | Commit | Files | `forge precommit` |
|---|---|---|---|
| `46e9d1f` | `fix(writing): the editor keeps tables and images` | 7: `docs/writing.md`, `frontend/.size-limit.json` (Writing editor 175 → **180 kB**), `package.json`, `package-lock.json`, `extensions.ts`, `extensions.spec.ts`, `WritingEditorPage.tsx` | `✓ staged changes pass (7 file(s), warn)` |
| `efda8f0` | `fix(writing): Find sources keeps nothing it learns` | 5: `backend/writing/assist.py`, `tests/test_writing.py`, `docs/writing.md`, `CHANGELOG.md`, `.forge/decisions.md` (D-0044) | `✓ staged changes pass (5 file(s), warn)` |

### Item 2 (`46e9d1f`)

This is the same change as in the first addendum, with the oracle the lead accepted: the literal `SAVED` string, plus a second-save test. The budget is 180 kB, and the Writing editor chunk is **176.74 kB**, so `npm run size` exits 0.

### Find sources keeps nothing (`efda8f0`)

**The mechanism.** I used the existing one: `stateless.no_learning(...)` around the `ahl_dhikr.consult` call in `writing/assist.cite` (`backend/writing/assist.py`, the `with` block in `cite`). No keyword was added to `consult`, and every other caller is unchanged. I checked the lead's two conditions:
- **The `ilm` is still read.** `no_learning` sets only `_no_learning`, and only `stateless.learns()` reads it. `AdaptiveStateStore.get` has no stateless check (`core/adaptive.py:510`), so `known()`, `order()`, `single_witness()` and `trust()` read as before.
  - `ahl_dhikr` and everything `consult` calls have no stateless check: `amanah`, `gharib`, `isnad`, `qamus`, `qasd`, `taallum`, `lughah`, `muhasaba`, `hadith`, `quran` and `fahm` (grep).
  - `ruh_reader` checks `learns()` only in `learn` and `rest`, which train it and are never reached from `consult`.
- **Nothing else `cite` returns changes.** Every write in `consult` (`record` → `ilm:sources`, `keep` → `_save` → the person's `ilm`, `credit` → `ilm:hosts`) goes through `store.put`. `put` returns before writing when `learns()` is false (`core/adaptive.py:525`). Within one `consult`, no write is read back: `order` and `single_witness` are computed before the loop, and `keep` runs last. So the findings and `heard` are the same.

**The test that failed first.** `test_find_sources_reads_the_persons_ilm_and_keeps_nothing` in `tests/test_writing.py` works like this:
- It seeds the person's `ilm` with "Paris is the capital of France.", held on one site (britannica.com), so a second witness is sought.
- Wikipedia (stubbed) agrees, and `known` is the real one.
- It asserts that the claim is settled from the `ilm` (`source == "ilm"`, the britannica URL), and that `ilm:<user>`, `ilm:sources` and `ilm:hosts` are unchanged.

On the old code the test failed on all three keys:
- the Wikipedia second witness joined the `ilm`;
- `ilm:sources` went from `None` to `{'wikipedia': {'alpha': 2.0, …}}`;
- `ilm:hosts` credited both en.wikipedia.org and britannica.com.

The `ilm` read assertion passed both before and after. The `api` fixture's fake store (`_Kept`, whose `put` ignored learning-off) was replaced with a real `AdaptiveStateStore` on the test memory's SQLite file, as `BaseAgent.adaptive` keeps it (`agents/base.py:1642`). No existing test read the store, and all 37 writing tests pass.

**Docs.**
- In `docs/writing.md`, "What it keeps" is now "**What it keeps: nothing.**" with the reason, which is Mahw. The "What it asks" wording is unchanged: `ilm`, then Wikipedia; no web search; a deen passage asks only the `ilm`. The test list names the new test.
- The CHANGELOG line adds "and it keeps nothing it learns".
- D-0044 is recorded with `forge decide`.

**Two caveats** (not changed; for the lead):
1. **The second-witness search still runs.** When the `ilm` holds a claim on one site's word, `consult` still asks Wikipedia for a second witness and then keeps nothing it finds. That is "no second-witness search that stores". The search costs one Wikipedia request, and `heard` and the "Sources asked" row then truthfully list Wikipedia. To skip the request too, the alternative is the `keep: bool = True` keyword on `consult`, with `False` from `cite` gating `lone`/`seeking`, `record` and `keep`. That would change `heard` in that case.
2. **`no_learning` does not hold for a store with no file.** `AdaptiveStateStore.get` returns the live cached dict when there is no file (`db_path` is `None`) or after a SQLite error. `record` and `credit` set a key on that dict before their `put` is refused, so the change stays in memory. A probe confirmed it: under `no_learning`, `record` changed `ilm:sources` for `AdaptiveStateStore(None)`, and changed nothing for a SQLite-backed store.
   - It does not apply to cite in production. Every memory has a file path (`api/main.py:786` `DB_PATH`, `:2172` each person's private `memory.db`), so the agent's store is SQLite-backed.
   - It is not new. It applies the same way to every learning-off and evaluation run.
   - A general fix would be for `get` to return a copy. That is outside this item, so I did not make it.

### Gate output tails (tree = `efda8f0`, clean)

- `ruff check backend/ tests/`: `All checks passed!`
- `ruff format --check backend/writing/assist.py tests/test_writing.py`: `2 files already formatted`
- `PYTHONPATH=backend:. mypy backend/`: `Success: no issues found in 349 source files`
- `tests/test_writing.py tests/test_api_reference.py`: `40 passed in 22.18s`
- The same with `MIZAN_DATA_DIR=/proc/mizan-nope`: `40 passed in 21.94s`
- `npm run typecheck`: exit 0
- `npm run lint`: exit 0, `Raw palette colour classes: 1529 (allowed 1529).`
- `npm test`: `Test Files 36 passed (36)`, `Tests 255 passed (255)`
- `npm run build`: exit 0, `✓ built in 1.50s`
- `npm run size`: exit 0. Writing editor `Size limit: 180 kB`, `Size: 176.74 kB gzipped`.
- `forge precommit`: `✓ staged changes pass (5 file(s), warn)` for `efda8f0`, and `(7 file(s), warn)` for `46e9d1f`.
- The new test on the old code: `1 failed, 1 passed`, at `assert {key: kept.get(key) for key in learned} == before`.
