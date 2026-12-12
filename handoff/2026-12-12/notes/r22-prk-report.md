# PR K: Share links — report

Worktree `/home/user/wt/mizan-share`, branch `ccr-7b6d230e-z77qst-share`, base `cc0f68b`.
Nothing pushed, no PR opened.

## Status
- [x] Contract, brief, CLAUDE.md, AGENTS.md, DESIGN.md read; `forge substrate` run.
- [x] Backend: tests first (`tests/test_sharing.py`, 23 tests), `backend/sharing/`, routes, Mahw. Commit `82d92f4`.
- [x] Frontend: ShareDialog, Library → Shared links, public `/s/<code>` page, unit specs, e2e spec (desktop + phone, axe).
- [x] Docs: `docs/sharing.md` (new), `docs/mahw.md`, `docs/sakk.md`, `docs/api-testing.md`, CHANGELOG `[Unreleased]`, CLAUDE.md (Key Files line, 447 routes).
- [x] Checks (section 4), commit `10168ad`. `forge verify` INCOMPLETE twice (full `pytest -q` over 600 s on the loaded machine). A parallel full run gave 5116 passed and 1 failed, the failure an unrelated ForgeKit-version test (section 4), so it needs one rerun on a quiet machine. Resumed 11 Dec after the usage-limit stop and container restart; nothing was lost.
- [x] Review fixes (review of `10168ad`: ALLOW with two should-fix items and notes): all seven done in one commit `4ff258d`, tests first (section 11).
- [x] Re-review of `4ff258d` (ALLOW; R1 should fix, R2/R3/R5 notes), on head `c901ce2` after the coordinator's main merge: all four in one commit `fb48e9b`, tests first (section 12).
- [x] Last look at `fb48e9b` (ALLOW; L1 should fix, L2/L3 notes): L1, the R3 gap, code fences and the L2 note in one commit `035f8c6`, tests first (section 13). Main not merged; waiting for PR B's final branch.

## 1. Commits
- `82d92f4` feat(share): read-only share links to a chat, an answer or a file (backend, tests, API reference, decisions D-0087..D-0091)
- `10168ad` feat(share): Library → Shared links, the share dialog and the public snapshot page (+ e2e, docs, D-0092)
- `4ff258d` fix(sharing): mask capability links, no live link without a receipt, bound the answer (review fixes, D-0093..D-0097; D-0093 replaces D-0092)
- `fb48e9b` fix(share): mask only MIZAN's own capability links, cut at paragraphs (re-review R1, R2, R3, R5; D-0098..D-0100; D-0098 supersedes D-0094's matching rule)
- `035f8c6` fix(share): mask codes beside emphasis, never cut scripture or a code block (last look L1, R3 gap, fences, L2 note; D-0101 supersedes D-0098's code shape and path start, D-0102 supersedes D-0099's Arabic-only rule)

## 2. What a person can now do
- Make a read-only link to one of their chats (Library → Shared links → **New link**, choose a chat), see exactly what the link will show before it exists, choose 1 / 7 / 30 days or never, and copy the link (shown once).
- Send it to anyone: `/s/<code>` opens with no account, outside the app (no sidebar, no composer), light and dark, phone first, right to left where the text is: the title, "Shared snapshot taken on <date>", the messages, and under each answer what MIZAN did and checked (tool steps in plain words, sources, Isnad grades, Sidq corrections, Ahl al-Dhikr findings), with only a "Made with MIZAN" link.
- See each link's kind, views, when it was made or updated and when it stops opening; **Update snapshot**, **New expiry**, **Turn off** (it stops opening at once, its snapshot deleted).
- Through the API (and, once the two wiring changes in section 8 land, from a chat's menu and an answer's actions): share one answer, or a file (a chat artifact) as a download.
- Deleting a chat turns off its links; deleting an account erases them all (hook below).

## 3. Tests added (each seen failing first)
Fail-first evidence kept in `$S/prk-failfirst.txt`.
- `tests/test_sharing.py` (23): written before `backend/sharing/` existed; first run `ModuleNotFoundError: No module named 'sharing'` / 404 on every route (19 tests), then the 4 added later each failed on the missing behaviour before its fix (bounded count 409, `taken` on the public view, access-log mask, erase trace).
- `frontend/src/features/share/logic.spec.ts` (9): failed on a real bug first (`expiryDays("never")` returned 7 because `?? 7` treated `null` as missing), fixed in `logic.ts`.
- `frontend/src/features/share/SnapshotView.spec.tsx` (3): shown failing with the safe Markdown overrides removed (`× never loads a picture from elsewhere, and a script link is not a link`), passing with them.
- `frontend/e2e/share.spec.ts` (1 test × desktop + phone, axe on the list, the dialog and the public page): create a link, open `/s/<code>` in a fresh signed-out browser context, view counted, turn it off, the same link shows "This link does not open". Written after the UI; its first run failed on the desktop project only because the row locator also matched the sidebar's "Invoices" chat (a test locator, fixed by scoping to the "Your links" region). It was not run against main (no `/library/shared` there).

## 4. Checks
Backend (worktree, after both commits' code was in place):
- `ruff check backend/ tests/ scripts/` → `All checks passed!`; `ruff format --check backend/ nlp/ tests/` → `655 files already formatted`.
- `PYTHONPATH=backend:. mypy backend/` → `Success: no issues found in 375 source files`.
- `flock $S/pytest.lock python3 -m pytest -q -p no:cacheprovider tests/test_sharing.py tests/test_mahw.py tests/test_api_reference.py tests/test_dynamic_tool_catalog.py tests/test_chat_sse.py` → `177 passed in 64.68s`.
- Same with `MIZAN_DATA_DIR=/proc/mizan-nope` → `1 failed, 176 passed`: the one failure is the known main failure `test_chat_sse.py::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools` (`FileNotFoundError: '/proc/mizan-nope'`); every sharing and Mahw test passes.
- `PYTHONPATH=backend:. python3 scripts/api_reference.py` → `447 routes in 77 areas` (was 439); CLAUDE.md says 447.

Frontend (`frontend/`):
- `npm run typecheck` → exit 0.
- `npm run lint` → exit 0, 154 warnings (cap 162), none in the new files; `Raw palette colour classes: 1526 (allowed 1526)`.
- `npx vitest run` → `Test Files 51 passed (51)`, `Tests 384 passed (384)` (share specs after the scanner fix: `Tests 12 passed`).
- `npm run test:utils` → exit 0 (all script suites pass).
- `flock $S/build.lock npm run build` → `✓ built in 19.82s`; `npm run size` → exit 0: entry `172.98 kB` of 190, Chat 57.02/70, Code 34.99/35 (unchanged by this PR), Styles 33.84/40. New lazy chunks: `SharePage` 1.4 kB gz, `SharedLinksPage` 3.9 kB gz.
- Playwright: `E2E_MOCK_PORT=8779 E2E_PREVIEW_PORT=4189 flock $S/e2e.lock npx playwright test -c playwright.cloud.config.ts e2e/share.spec.ts --trace off` → `[desktop] … [mobile] … 2 passed (14.4s)` (axe: no serious or critical violation on the links page, the dialog and the public page). The copied config was deleted before committing.

ForgeKit:
- `forge precommit`: first refused two secret-shaped lines (a fixed 22-character code in `logic.spec.ts`, a `Bearer $MIZAN_TOKEN` curl line in `docs/sharing.md`); replaced by a code built at run time and `-H "$AUTH"`; then `✓ staged changes pass (20 file(s), warn)`.
- `forge docs sync`: `docs/api-testing.md`, `docs/mahw.md`, `docs/sakk.md` UPDATED; the STALE hits (CONTRIBUTING, DESIGN, README, SECURITY, Gemini skills) match only generic words (`CLAUDE.md`, `Checks`, `status`, `create`, the doc file names) and say nothing about sharing, so left as they are.
- `forge verify --base origin/main`: **NOT VERIFIED — INCOMPLETE, twice, for the same reason**, so I stopped as the rules say. Both runs (`$S/prk-verify.log`, then under `pytest.lock`: `$S/prk-verify2.log`): `npm test (frontend)=PASS`, `npm test (vscode-extension)=PASS`, `pytest -q=INCOMPLETE` — `"pytest -q" HUNG: "pytest -q" produced no verdict in 600000ms — killed`; no test failed, the full serial suite simply did not finish in forge's 600 s on this shared 4-CPU machine (load 3.5–7 while fifteen agents ran). PR O hit the same (`$S/r22-pro-verify.log`). Every suite this PR touches passes (above). The "not in codebase" list (`ValueError`, `HTTPException`, `Depends`, `Query`, `ord`, `isinstance`, …) is builtins and FastAPI names, as in other PRs' passing runs. A diagnostic full run (`pytest -n 3 --dist loadscope tests/`, `$S/prk-full.log`) ran under `pytest.lock` and finished: `1 failed, 5116 passed, 125 skipped, 69 warnings in 285.53s`. The one failure is `tests/test_workspace_forgekit.py::test_the_command_runs_the_real_forgekit_and_changes_no_file` (line 603 expects `"-1 !== 5"` in the detail, got `"npm test" FAILED: !== 5`): it runs the ForgeKit CLI installed on this machine (now `Forge (forgekit) v2.6.0`) on a tmp project, and its message format no longer matches. That has nothing to do with share links, and this PR touches no file it reads. I did not check it against main, because the rules say not to fetch or merge. So the lead should rerun `forge verify --base origin/main` on a quiet machine (or with more than 600 s) before shipping.
- `forge handoff` written (`.forge/state.md`, not committed).

## 5. Libraries picked
None added. Reused: Base UI dialog and radio group (`components/ui/`), TanStack Query, streamdown (already in the app) for the snapshot's Markdown with link/image overrides, `secrets`/`hashlib`/`sqlite3` from the standard library on the server.

## 6. Decisions recorded (`.forge/decisions.md`)
- D-0087 snapshot built field by field; global `shares.db` holds only code digest → id, owner; snapshots per person.
- D-0088 tool steps from the answer's own Katib record, plain words, connectors anonymised.
- D-0089 one 404 for unknown/expired/revoked codes; `noindex`, `no-referrer`, `no-store`; code masked in the access log.
- D-0090 a shared file is a chat artifact, downloaded as `text/plain` attachment; how to add a kind.
- D-0091 7-day default, choices 1/7/30/never, 200 links a person, code shown once.
- D-0092 nginx access logs left to the owner (untestable here; SPA fallback would still log the request line).

## 7. Security notes
- Code: `secrets.token_urlsafe(16)` (128 bits), returned only by `POST /api/shares`, stored only as SHA-256; the owner's list never includes it. Tests build codes at run time; no secret-shaped literal in any commit.
- Public routes: Wali-limited per address (snapshot and images in separate buckets), `429` with `Retry-After`; every answer (and every 404/429) carries `Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex, nofollow`, `Cache-Control: no-store`; images and files add `nosniff`; files are always `attachment`, text as `text/plain`.
- Unknown, expired and turned-off codes are the same 404, same words.
- uvicorn's access log masks `/s/<code>` and `/api/public/share/<code>` (`sharing.store.CodeFilter`, tested). The global middleware's `Referrer-Policy` became `setdefault` so a route can send `no-referrer`.
- Owner routes: every id checked against the caller (`authorize_session` for chats; another person's share id or chat is 404, tested for create, list, update and revoke; preview goes through the same `authorize_session`).
- Snapshot content: Satr on every string; never tool params/results, prompts, hidden reasoning, recalls, connector names or secrets, approval fingerprints, other chats (tested by planting tool params and results, a system prompt, another chat's recalled words, an Amanah payload and a connector's server/tool names in the chat's stored record and asserting none reaches the public answer or the files on disk; approval fingerprints and secrets are not read by the builder at all); Quran/hadith kept as stored (tested); no model reads a snapshot.
- Public page: no account state read or written; links only for `http(s)` with `noopener noreferrer nofollow ugc` and no referrer; Markdown images by address never loaded; `<meta name="referrer" content="no-referrer">` and `<meta name="robots" content="noindex, nofollow">` set while it is open.
- Mahw: a deleted chat's links and snapshots go; remaining snapshots are searched for the erased words (a copy is a trace, tested). Account deletion: `erase_owner` (tested), wiring below.
- Not done here: the repo's nginx configs still write their own access logs (section 9).

## 8. Changes needed in files other PRs own (exact)
**PR D — `frontend/src/features/chat/ChatHeader.tsx`** (chat menu → "Share this chat"):
```tsx
import { Link2 } from "lucide-react"; // add to the existing lucide import
import { ShareDialog } from "../share/ShareDialog";
// state
const [sharing, setSharing] = useState(false);
// in DropdownMenuContent, after Export's DropdownMenuSub:
<DropdownMenuItem disabled={!hasChat} onClick={() => setSharing(true)}>
  <Link2 /> Share
</DropdownMenuItem>
// beside <RenameDialog …/>:
<ShareDialog open={sharing} onOpenChange={setSharing} target={{ chatId: state.sessionId }} />
```
**PR B — `frontend/src/components/ChatMessage.tsx`** (an answer's actions → "Share this answer"):
```tsx
// ChatMessageBubbleProps
/** Make a read-only link to this answer and the question before it. */
onShare?: (messageId: string) => void;
// destructure onShare; in the answer's action row, after "Save as document":
{onShare && msg.messageId && (
  <IconAction label="Share this answer" onClick={() => onShare(msg.messageId!)}>
    <Link2 />
  </IconAction>
)}
```
**PR B — `frontend/src/features/chat/ChatThread.tsx`** (owns the thread):
```tsx
import { ShareDialog } from "../share/ShareDialog";
const [sharingAnswer, setSharingAnswer] = useState<string | null>(null);
// on <ChatMessageBubble …>:
onShare={message.role === "assistant" && message.messageId && !streaming ? setSharingAnswer : undefined}
// once, after the list:
<ShareDialog
  open={Boolean(sharingAnswer)}
  onOpenChange={(open) => !open && setSharingAnswer(null)}
  target={{ chatId: sessionId, messageId: sharingAnswer ?? undefined }}
/>
```
**PR C — `backend/security/erasure.py`** (account deletion), with the person's other private stores:
```python
from sharing import store as share_store
removed["shared links"] = await asyncio.to_thread(share_store.erase_owner, owner_id)
```
(`erase_owner` deletes the person's rows in `shares.db` and their `private/<sha256(owner)>/shares.sqlite3`, returns the count; covered by `tests/test_sharing.py::test_erasing_a_person_removes_every_share_they_made`.)

**PR J** (decks/sites as a kind): follow `docs/sharing.md`, Adding a kind.

## 9. Owner-only steps
- None for the logs any more: the repo's nginx configs mask capability codes themselves (section 11, item 3). A server whose nginx config differs from the repo's needs the same `map` + `log_format mizan_masked` + `access_log` lines.
- Nothing else: no new setting, secret or migration (the stores are created on first use; the new `pictures` column is in the CREATE of a store that is new in this PR).

## 10. Next
- Rerun `forge verify --base origin/main` where the full `pytest -q` can finish within 600 s (it was INCOMPLETE twice here; the parallel diagnostic run's only failure was `tests/test_workspace_forgekit.py`, which depends on the installed ForgeKit version).
- Wire the two entry points (section 8) when PR B and PR D land.
- Call `erase_owner` from PR C's account deletion.
- nginx's error log still names a failed request's path (not maskable in nginx); keep it short-lived on the server.

## 11. Review fixes (commit `4ff258d`)

The review (`review-k-report.md`) asked for seven changes. Each test below failed before its fix (10 failed and 4 passed on the first run of the new backend tests; 4 failed among the new frontend tests).

1. **Capability links masked.** A new module, `backend/security/capability_links.py`, holds the one list of routes whose path is the access: `/api/workspaces/preview/`, `/api/public/share/`, `/s/`, `/api/public/panel/` and `/panel/`. A search of the app found no other such route; webhooks need an HMAC signature, so they are not capabilities. `snapshot._text` masks these routes before Satr runs, as `[redacted:link_code]`, and `store.hide_codes` and `CodeFilter` use the same list for logs (`[code]`). Tests: `test_a_capability_link_in_shared_words_is_masked_everywhere[preview|share|share_api|panel|panel_api]` (title, question, answer text, Markdown link target, source title, source url) and `test_access_logs_mask_every_capability_link`. `/s/about` stays as written.
2. **No receipt, no live link.** `_share_receipt` raises `_NoReceipt`. Create removes the new row and answers 503 `receipt_failed`. Update writes its receipt first and changes nothing on failure. Turn-off turns the link off first, then answers 503 saying it is off. Test: `test_no_receipt_no_live_link`, with `sakk.record` monkeypatched to raise. Frontend: Library → Shared links shows a warning toast, "Link turned off", with the server's message, then refetches (`SharedLinksPage.spec.tsx`).
3. **Headers and nginx.** `GET /api/public/share/{code}` already sent noindex, no-referrer and no-store. The headers test now also checks them on a 429. Both `docker/nginx.conf` and `docker/nginx-nossl.conf` gained a `map $request_uri $mizan_logged_uri` and a `log_format mizan_masked` (no referrer), plus `access_log ... mizan_masked` in each `server` and a `location /s/` with the three headers and the site's usual ones (`proxy_hide_header Cache-Control`). These are their own blocks, and no `proxy_set_header` line was touched. `frontend/nginx-spa.conf`: `/s/<code>` and `/panel/<code>` are served with no access log and with `no-store`. Checked with nginx-light 1.24.0 in `$S/nginx-check/`: `nginx -t` passed on both configs. In a live run, the access log read `/s/[code]`, `/api/public/share/[code]`, `/api/public/share/[code]/images/abc`, `/panel/[code]` and `/api/workspaces/preview/[code]/5173/x.js`, with no code in it. `/s/` answered with `X-Robots-Tag`, `Referrer-Policy` and a single `Cache-Control: no-store`, and the spa logged no `/s/` or `/panel/` line. The nginx error log is not masked (it names a failed request), which is recorded in the docs and D-0093. The harness nginx was stopped by its own pid file.
4. **Whole response bounded.** `MAX_CHARS` is replaced by `MAX_BYTES = 1_000_000`, the UTF-8 JSON size of the whole public answer with its checks. The newest messages are kept while they fit. When the newest one alone is too large, its text is cut by binary search, its steps and checks are dropped, and it gets `cut: true`. For a one-answer link the question goes first, with up to a quarter of the budget. Test: `test_the_whole_public_answer_is_bounded_with_its_checks` (monkeypatched to 120 KB; chat kind and message kind). The UI says: "This message is longer than a shared link holds: its end and its checks are not in this copy."
5. **Honesty.** (a) The public page reads "Written with AI; it may contain mistakes." beside "Answer from MIZAN" (`SnapshotView.spec.tsx`). (b) The preview returns `hidden`, a count of Satr markers added plus capability links masked (title counted once). The dialog shows "N values that look like keys, codes or private links are hidden in this copy…" before Create link (`ShareDialog.spec.tsx`, `logic.spec.ts`). `public_view` never carries `hidden`. Backend test: `test_the_preview_says_how_many_values_were_hidden`.
6. **Pictures.** `store.pictures(code)` reads only the expiry and the picture list (a new `pictures` column). `store.PictureBudget` allows, per (code digest, address), `min(2*pictures+10, 500)` per 60 s, with an LRU of 10,000 keys, and answers 429 with `Retry-After` and the share headers. A code that opens nothing is a 404 counted against the public bucket. Test: `test_a_snapshot_s_own_pictures_load_past_the_public_bucket` (70 pictures all 200, then 429; wrong codes 404 then 429).
7. **Documented** in `docs/sharing.md` under "What changes a link after it is made". A stateless chat can be shared, because sharing is the person's own act; test `test_a_stateless_chat_can_be_shared_by_its_owner`. A share is a frozen copy that erasing a watcher's notices does not change. Deleting the chat removes every link made from it (snapshot and code, the same 404), and Mahw's search reports copies in the person's other snapshots as traces. Decisions D-0093 (replaces D-0092), D-0094, D-0095, D-0096 and D-0097.

Other files touched: `frontend/e2e/mock-server.mjs` (the preview returns `hidden: 0`), `docs/api-testing.md` (503), CHANGELOG `[Unreleased]` and the CLAUDE.md share line. No route changed, so the API reference was not regenerated.

Checks on `4ff258d`'s tree:
- `pytest tests/test_sharing.py tests/test_mahw.py tests/test_api_reference.py tests/test_satr.py tests/test_sakk.py -q`: 144 passed in 42.4 s (`test_sharing.py` alone has 34).
- `ruff check backend/ tests/test_sharing.py`: all checks passed. `ruff format --check` on the changed files: passed. `mypy backend/`: no issues in 376 files.
- Frontend: `npm run typecheck` clean; `npm run lint` exit 0 (under the 162-warning cap, no finding in share files, colour ratchet 1526/1526); `npx vitest run` 390 passed; `npm run build` exit 0 and `npm run size` all budgets met (entry 173.11 of 190 kB), under the build lock.
- Playwright `e2e/share.spec.ts` on ports 8779/4189 under the e2e lock: 2 passed (desktop and phone). The config copy was deleted afterwards.
- `forge precommit`: staged changes pass (23 files). The full `forge verify` was not run, as asked.

Left to the merger, as before: the account-deletion hook (`erase_owner` from PR C) and the share buttons (PR B and PR D files).

## 12. Review fixes, round 2 (commit `fb48e9b`, on `c901ce2`)
The re-review of `4ff258d` (ALLOW) asked for R1, R2, R3 and R5 in one commit, tests first. The new tests failed before the fixes: 9 failed and 1 passed (the dot-dot form) on the first run; the three extra written forms and the linear-time test then failed (4 failed) against the first rewrite before its final form.

- **R1. Only MIZAN's own links.** `security/capability_links.mask` now masks a link only when the route starts the link's path and the code has MIZAN's exact shape. The route can start the path in a relative link, after `./` or `../`, right after a host, or after a host inside another link. The code shape is 22 characters (`token_urlsafe(16)`) for share and panel, and `[0-9a-f]{96}` for a preview, which is what `session_client` accepts. These now stay exactly as written, in text and as source links, and the preview's `hidden` is 0 (`test_another_site_s_link_is_shared_as_written`):
  - `example.com/s/introduction-to-islam`
  - Reddit's `/r/…/s/…`
  - `docs…/panel/administration_guide`
  - `/en/s/<slug>`, including a 22-character slug

  The access log keeps the lenient patterns, through the new `capability_links.logged`, because a request line is always MIZAN's own path. Every earlier capability test still passes.
- **R2. Normalised.** The link is decoded and resolved before matching: HTML entities, percent escapes (`%2F` included, as uvicorn decodes), backslashes as slashes, `.` and `..` segments, and doubled slashes. A path ends at `?`, `#` or an inner `scheme://`, so `?next=/s/<code>` and an archive's `…/https://mizan.example/s/<code>` are masked too. A masked link is shown resolved; any other link is returned byte for byte.

  The pass is linear. 1 MB of ordinary text takes 0.08 s, and pathological runs take at most 0.2 s (`//a`×300k, `a://`×250k, `/s/<code>`×40k, which used to recurse). Test: `test_a_capability_link_is_masked_however_it_is_written` covers ten forms (percent letter, percent slash, percent code, dot, dot-dot, doubled slashes, backslashes, HTML entities, dot-relative, inside another link). `test_masking_stays_linear_on_long_runs_of_links` is the speed test.

  Not covered, by design:
  - mixed-case route names, which reach no route;
  - a code with no route before it;
  - a code wrapped in Markdown emphasis (`/preview/**<cap>**/`), which resolves to no route but shows the code as text;
  - a base-relative `./<code>` without a route name.
- **R3. Cut at a paragraph.** `snapshot._fit` keeps whole paragraphs, split at blank lines, and drops the first paragraph that does not fit together with everything after it. Only when not even the first paragraph fits is it cut at a space, and then only if it holds no Arabic script. Otherwise its text is empty, still with `cut`.

  Test: `test_a_cut_answer_ends_at_a_paragraph_and_never_inside_an_ayah` checks both the chat and the message kind. The answer's last paragraph is an ayah run that straddles a 60 KB limit; the text equals the whole earlier paragraphs and holds no Arabic. A single paragraph with the ayah comes out empty and `cut`.

  The reviewer's `test_probe3` now gives an empty, cut answer for its one-paragraph 2 MB answer that ends in Arabic, where it used to end in the partial word `…ٱلسَّمَٰوَٰتِ و`. The existing 300 KB "word word" test still passes through the space fallback.
- **R5. Turn-off fails closed, one message.** Behaviour is unchanged: the link is off, the answer is 503. It is now recorded as D-0100 and in `docs/sharing.md` (why: a turn-off that waits for its receipt keeps a link live). `error_body` in `api/main.py` now uses a dict detail's own `message` as `error.message`. This applies to every route; string details are unchanged, and lists still get the generic line. Test: `test_no_receipt_no_live_link` asserts `error.message == detail.message` for refused create, update and turn-off. The reviewer's `test_probe2` shows all three 503s carrying their own message.

  Side effect worth knowing: the web app's `apiErrorMessage` reads `error.message` for dict details. So every dict-detail error across the app (409 `edited_elsewhere`, `too_many_shares` and the like) now shows its true message instead of "The request is not valid". Frontend mocks (`mock-server.mjs` 409 bodies, two specs) still carry the old generic line, and they pass unchanged.

Docs and decisions:
- `docs/sharing.md`: the masking rule and its forms, the paragraph cut, the fail-closed turn-off, and the single message.
- The CHANGELOG share entry and the CLAUDE.md share line.
- D-0098, which supersedes D-0094's matching rule; D-0099 (paragraph cut); D-0100 (turn-off and envelope).

No route changed, so the API reference was not regenerated. No frontend file changed.

Checks on `fb48e9b`'s tree:
- `pytest tests/test_sharing.py tests/test_mahw.py tests/test_api_reference.py tests/test_satr.py tests/test_sakk.py -q`: 157 passed (`test_sharing.py` 47).
- Tests that read the error envelope: `test_auth_session`, `test_chat_sessions_api`, `test_headless`, `test_taqwim_calendar` and `test_tabayyun`, 83 passed.
- The reviewer's `kprobe/test_probe2.py` and `test_probe3.py`: 3 passed. Their output is described above.
- `ruff check` and `ruff format --check` on the changed files: passed. `mypy` on the changed modules: no issues.
- `mypy backend/` reports 43 errors in 10 files outside the change (`mizan_reply/`, `nlp/`, `ruh_model/`). The parent `c901ce2` with these files reverted gives the same 43, so they predate this commit.
- `forge precommit`: staged changes pass (9 files). The full `forge verify` was not run, as asked.

Not in this PR, as the re-review says: the picture budget's reliance on the client address (PR C's proxy-header change), and older small messages dropped after one oversized message.

## 13. Last-look fixes (commit `035f8c6`, on `fb48e9b`)

1. **L1, codes beside Markdown emphasis** (`backend/security/capability_links.py`).
   - A share or panel code is matched as `secrets.token_urlsafe(16)` makes it: 21 characters, then `A`, `Q`, `g` or `w` (the last character holds the final 2 of the 128 bits). It ends where no letter or digit follows, so `_`, `-`, `*` or `~` after it no longer hide it. A preview's hex ends on `(?![0-9a-f])`.
   - `[*_~]*` may sit between a route and its code (`/s/**<code>**`). The mark replaces the code only, so the markers stay balanced.
   - A run of `_` or `~` at a boundary starts a path (`_/s/…`, `~~/s/…`, `see:_/s/…`), and a host after one is read (`_mizan.example/panel/…`).
   - Tests (`tests/test_sharing.py`): `test_a_capability_code_beside_emphasis_is_masked`, 10 forms. These include the review's six, `/s/__<code>__`, an italic host and an italic after a colon. One more, `**https://…/s/<code>**`, already passed and is kept as a guard.
   - Also `test_ordinary_links_beside_emphasis_stay_as_written`, 11 strings: the first one, an italic `example.com/s/introduction-to-islam`, was over-masked before this change, so the exact last character fixed it. And `test_every_share_code_has_the_masked_shape`, 256 real codes.
   - Over-masking that remains, fail closed and documented: a 22-character page name at the root `/s/` of another site that ends in `A`, `Q`, `g` or `w`.
2. **R3 gap, scripture in any language** (`backend/sharing/snapshot.py` `_scripture`, `_quoted_at`, `_fit`). When even the first paragraph does not fit, it is cut at a space only if it may quote no scripture. Otherwise the text is `""` and `cut` is true. The paragraph counts as scripture when it holds any of these:
   - Arabic script.
   - A word that gives a passage as the Quran or a hadith (English, Roman Urdu, Hindi). This includes every word Sidq's reference readers need: a surah, Quran or ayah word, and Ayat al-Kursi.
   - An ayah cited in brackets, such as `(24:35)`.
   - A hadith book's name from `hadith.COLLECTIONS`. Muslim and Malik count only with a number after them.
   - A quote Iqtibas reads in the 32 words each side of the cut, once its editions are loaded. If that reading fails, the text is hidden and a warning is logged with no content.
   
   I first called `quran.parse_reference` and `hadith.parse_reference` directly, but they cost about 1.2 s per 2 MB. The words they need are now in the pattern instead, and `test_every_reference_sidq_reads_counts_as_scripture` checks that 12 references both readers find are read as scripture.
   - Tests: `test_scripture_in_english_is_never_cut_inside`, 5 forms: a hadith with its book, an ayah with "Quran 24:35", "(24:35)" alone, "As Bukhari reports", and "Narrated …".
   - `test_a_quote_iqtibas_reads_is_never_cut_inside` monkeypatches `iqtibas.ready` and `quoted`, and also checks that a plain paragraph is still cut.
3. **Code fences** (`_fence`, `_blocks`, `_at_space`). A fenced block (backticks or tildes, indented too) with blank lines inside is one paragraph. A cut at a space closes a fence left open. The fence lines are read once per cut, and the binary search reads them by bisect.
   - Test: `test_a_cut_never_leaves_a_code_block_open`. The block straddling the bound is left out whole, and a lone oversized block (both ``` and ~~~~) is cut with exactly two fence lines.
4. **L2 note** in `docs/sharing.md`. Another case (`/S/<code>`, upper-case hex) and a route inside a path (`a/s/<code>`) open nothing and are left as written. The fail-closed root-slug case is noted there too.

Docs: `docs/sharing.md` covers the exact code shape, emphasis, the L2 paragraph, the scripture rule and fences. The CHANGELOG share entry and the CLAUDE.md share line are updated. D-0101 (supersedes D-0098's code shape and path start) and D-0102 (supersedes D-0099's Arabic-only rule) are recorded. No route changed; no frontend file changed.

Checks on `035f8c6`:
- New tests run against `fb48e9b`'s two modules (checked out for the run, then restored): 18 failed. The 2 that passed are guards: 256 real codes and the bold full link. All 20 pass on `035f8c6`.
- `pytest tests/test_sharing.py tests/test_mahw.py tests/test_api_reference.py tests/test_satr.py tests/test_sakk.py -n 3`: 177 passed (`test_sharing.py` 67). `masalik_network.json` was untouched.
- The reviewer's `kprobe/test_probe2.py` and `test_probe3.py`: 3 passed.
- A probe through `snapshot._text` masked 13 forms, among them the six L1 strings, autolinks, code spans, table cells and Markdown links in italics. It left 9 ordinary strings unchanged: example.com `/s/`, Reddit, Wikipedia, quran.com, `1/2`, `and/or`, a date, "Bukhari 5031", and an italic blog slug.
- Timing:
  - Masking 1 MB of links: 0.15 s.
  - The cut of one 2 MB paragraph: 2.3 s, against 0.8 s on `fb48e9b`; the scripture patterns add about 0.25 s per MB.
  - Every pathological case is linear: 40,000 lines, a code block with 250,000 blank lines, 170,000 fences, an unclosed fence, nested fence runs. Each takes 0.8 to 2.3 s for 2 MB.
  - The build runs in a worker thread (`asyncio.to_thread` in `_share_snapshot`).
- `ruff check` and `ruff format --check` on the changed files: passed. `mypy` on `sharing/snapshot.py`, `sharing/store.py` and `security/capability_links.py`: no issues.
- `forge precommit`: staged changes pass (7 files). The full `forge verify` was not run.

Next: wait for PR B's final branch. Then merge it in, add the share buttons where its chat files now are, and renumber D-0087..D-0102 after its last decision.

## 14. Stack and wiring (commits `adcf725`, `0f8bf1f`, `d148d54`)

### Step 1: `adcf725`, fix(sharing): linear time and invisible characters (tests first)

**C1, slow patterns** (`backend/sharing/snapshot.py`):
- The weak book matcher `(?:muslim|malik)\s*(?:no\.?|#|:)?\s*\d` became `_NUMBERED = \s{0,3}(?:no\.?|#|:)?\s{0,3}\d`.
- `_AYAH_CITED`'s four `\s*` became `\s{0,3}`. "Allah/God/the Prophet … says" went from `\s+` to `\s{1,3}`. Whitespace runs are collapsed to one space before matching (`_SPACES`).
- After bounding, the 13 separate IGNORECASE passes still cost about 0.5 s per MB. They are now:
  - one pass over the lower-cased text behind a single `\b` (`_readers()`; book names split at their top-level `|` by `_alternatives`);
  - a case-insensitive pass only for a name with a capital (none today);
  - Arabic-letter names left to the Arabic-script test;
  - the Devanagari pass only when the text has Devanagari.
- `capability_links.py`: every pattern was checked with hostile shapes, and none was quadratic. These shapes are routes then markers or underscores, routes in a row, a preview then hex, and invisible runs.
- Test `test_every_pattern_reads_a_hostile_megabyte_in_linear_time` has 17 shapes × 4 readers (`_scripture`, `_blocks`, `_at_space`, `mask`), each under 1 s on 1 MB.
  - **Before:** "Muslim then spaces" and "Malik then spaces and tabs" did not finish within a 30 s timeout. The review's figures were 1.05 s at 16k spaces and 4.43 s at 32k.
  - **After:** the worst `_scripture` is about 0.28 s per MB ("a " repeated), and prose about 0.13 s per MB. The worst mask is about 0.25 s per MB.
- Guards:
  - `test_the_scripture_reader_answers_as_each_book_pattern_does` checks that the one-pass reader agrees with plain per-book IGNORECASE patterns on every book name and on ordinary names.
  - `test_a_pattern_splits_only_at_its_top_level_bars`.

**C2, invisible characters** (`backend/security/capability_links.py`):
- Each span is matched with zero-width space/joiner/non-joiner, word joiner, soft hyphen, byte-order mark, the bidi marks and Unicode tags removed (`_INVISIBLE`). `_written()` maps each match back to the decoded text, so the right span is masked. A run just before the code stays outside the mask.
- Test `test_an_invisible_character_never_hides_a_code` covers 6 characters × 9 forms: inside, a run inside, beside, before the route, inside the route, between emphasis, a preview hex, percent-escaped, and an HTML entity.
  - **Before:** all 6 failed. **After:** all 6 pass.
- `test_joiners_outside_a_code_are_kept`: Persian ZWNJ/ZWJ outside the codes are kept exactly.
- Every invisible character in my files is written as a `\u` escape.

Docs moved in the same commit: `docs/sharing.md`, the CHANGELOG line, the CLAUDE.md share line, and a new decision (now D-0176).

### Step 2: `0f8bf1f`, merge of `ccr-7b6d230e-z77qst-alone` at `e7dd80b` (`--no-ff`, no rebase)

How each conflict was resolved:
- **`.forge/decisions.md`:** resolved with `lead-resolve.py <wt> 87 103 160 'capability_links'`, which printed "decisions: 176 last 176 dups 0 ordered True".
  - Theirs are unchanged through D-0159. Mine, D-0087..D-0103, are now **D-0160..D-0176** in the same order.
  - My internal citations were renumbered: D-0166 supersedes D-0165, D-0171 cites D-0167, D-0173 refines D-0168, D-0174 cites D-0171, and D-0175 cites D-0172.
  - `docs/sharing.md` now cites "D-0160 to D-0164 and D-0166 to D-0176". None of theirs changed.
- **`CHANGELOG.md`:** both sides kept, the Share line first.
- **`CLAUDE.md`:** theirs, plus my Share line.
- **`docs/api-reference.md` / `docs/openapi.json`:** took theirs, then regenerated: "459 routes written". CLAUDE.md's `backend/api/main.py` line reads "459 routes … ~13.6k lines".
- **`frontend/.color-ratchet.json`:** `node scripts/color-ratchet.mjs` counts 1491, equal to theirs, so unchanged.
- Everything else auto-merged. No `package.json` or lock change, so no `npm ci`.

### Step 3: `d148d54`, feat(chat): share a chat from its menu and an answer from its actions

**Wiring:**
- `features/share/LazyShareDialog.tsx`: `ShareDialog` is loaded with `lazy()` only when a target is set.
- `features/chat/ChatHeader.tsx`: **Share chat** in the chat options menu, after Export. It is disabled in a new chat and opens the dialog with `{chatId}`.
- `components/ChatMessage.tsx`: an `onShare` prop and an IconAction **Share this answer** (lucide `Share2`) after Ask again, shown only with `onShare` and a `messageId`.
- `features/chat/ChatThread.tsx`: passes `onShare` for assistant messages with a `messageId` while nothing streams, and renders `LazyShareDialog` with `{chatId, messageId}`.
- The chat changes from the stack (`useAnswerer`, run timeline, Stop note, watcher card) are untouched.

**Vitest**, each seen failing before the wiring:
- `ChatHeader.spec.tsx` (2): opens with `{chatId:"chat-1"}`; aria-disabled in a new chat.
- `ChatMessage.spec.tsx` (3): calls `onShare(messageId)`; no button without an id or handler, or on a user message.
- `ChatThread.spec.tsx` (2): only the saved answer gets Share, opening with `{chatId, messageId}`; none while streaming.

**e2e** (`e2e/share.spec.ts`, + 2 tests, desktop and phone, axe):
- "a chat's menu shares the chat it is on, preview first": `POST {chat_id:"chat-cut", expires_in_days:7}`.
- "an answer's Share makes a link to that answer and its question only": `message_id` sent; the preview and the stranger's page each show exactly 2 articles (question and answer).
- The mock now shares one answer with the question before it (`kind: "message"`), as `snapshot.py` does.
- Without the wiring (the three files set back to HEAD, desktop): both new tests failed waiting for the "Share chat" menu item and the "Share this answer" button. The files were restored and checked by SHA-256.
- **Axe in the answer test leaves out `[data-streamdown="code-block-body"]`, like `agent-run.spec.ts` and `research.spec.ts`.** Shiki's github-light keyword colour #D73A49 on #fdfdfd is 4.49:1. That is the chat's existing open item, and now visible in the dialog's preview and on `/s/` too wherever an answer has highlighted code. Contrast stays checked everywhere else, and the other two share tests scan without exclusions.

**Size**, HEAD → with the wiring:
| Bundle | HEAD | With wiring | Budget |
|---|---|---|---|
| Entry | 178.54 | 178.56 | 190 |
| Chat page | 62.54 | 63.04 | 70 |
| Code page | 34.57 | 34.46 | 35 |

All values are kB. The other budgets are unchanged.

Docs: `docs/sharing.md` (the dialog bullet names both entry points and the lazy load) and the CHANGELOG share line.

### Checks (final tree `d148d54`)

**Frontend:**
- `npm run typecheck`: 0 errors.
- `npm run lint`: exit 0. oxlint has 155 warnings against a cap of 162, none in my files (my test stubs use `<dialog open>`). The colour ratchet is 1491 (allowed 1491).
- `npx vitest run`: 71 files, **750 passed**.
- e2e `share` + `smoke` + `agent-run`, desktop and phone, under `e2e.lock` on 8779/4189:
  - `smoke` and `agent-run`: all passed, 1 skipped (`smoke`'s phone drawer test on desktop, as designed).
  - The answer test first failed twice for causes in my test:
    - an ambiguous `getByText`, because the title and the question share words;
    - the Shiki code contrast above.
  - Final `share` run: **6 passed**.
- Note: my first e2e run used the filter `share`, which matches every file under `mizan-share`. I stopped that run (my own task) after about 30 tests and reran with exact paths.
- `npm run build` and `npm run size` (under `build.lock`): pass, figures above.

**Backend** (no backend file changed after `0f8bf1f`):
- `ruff check backend/ tests/`: passed. `ruff format --check`: 646 files formatted.
- `pytest tests/test_sharing.py tests/test_mahw.py tests/test_api_reference.py tests/test_satr.py tests/test_sakk.py -n 3` (`MIZAN_DATA_DIR` in the scratchpad): **204 passed**.
- `PYTHONPATH=backend:. mypy backend/`: 1 error, `backend/agent_skills/replay.py:157 Returning Any from function declared to return "str" [no-any-return]`.
  - The file is identical to the alone tip `e7dd80b` (the Skill Recorder's). The alone tree alone shows it too.
  - Not mine and not changed here: it needs the Skill Recorder branch's owner.

**Housekeeping:**
- `forge precommit`: "staged changes pass (11 file(s), warn)". The full `forge verify` was not run.
- `masalik_network.json` was untouched.
- `playwright.cloud.config.ts`, `dist-e2e/` and `test-results/` were removed before committing.

Open: if the alone branch moves past `e7dd80b`, merge it again. The Shiki github-light contrast in highlighted code is the chat's open item, now also seen in share previews.

## 15. Last-look fix (D1)

Commit `b591748` on `ccr-7b6d230e-z77qst-share` (on 998b248), one commit, not pushed.

### Fixes
- D1: `backend/sharing/snapshot.py:299` `_stream_id` (a row's `metadata.message_id`, or ''); `build_message` (`:588`, lookup `:597-602`) matches an assistant row's own `id` first, else its stream id. The messages it reads are still only `memory.get_messages(chat_id)` after `authorize_session` in `_share_snapshot` (`api/main.py`, unchanged), so another chat's answer is never reachable. This is the same rule as Writing's from-chat. The stored ref stays the id the client sent, so PATCH refresh rebuilds by the same id.
- The e2e mock follows the backend's rule (`frontend/e2e/mock-server.mjs:1441-1449` `shareSnapshot`: this chat only, row id, else `metadata.message_id`). Mock history rows have a numeric `id` that differs from their `m-<rid>` stream id.
- Lazy load: `frontend/src/features/share/LazyShareDialog.tsx`:
  - `Loaded` error boundary at `:17` (logs, and calls `reloadIfStale` once).
  - `NotLoaded` at `:35` ("The share window did not load", Close and Try again).
  - Try again makes a fresh `lazy()` under a new boundary key (`:52`).
- Focus: no code change was needed. The Base UI dialog already returns focus. The e2e now pins it for both entry points.
- Docs: `docs/sharing.md` (which ids name an answer; failed load; focus). The CHANGELOG share line was extended.

### Tests, with fail-first evidence
- (a) `tests/test_sharing.py:189` `test_an_answer_is_shared_by_the_id_the_app_gives_it`: preview, create, public view, PATCH refresh by the stream id, plus sharing by the row's id. On 998b248 it failed with `404 "No answer with that id in this chat"`; it passes after the fix.
- Unit `:217` `test_a_rows_own_id_names_its_answer_before_another_rows_stream_id`: it failed on the old `snapshot.py` (the stream id lookup gave None) and passes after.
- (b) `:236` `test_a_stream_id_from_another_chat_is_not_an_answer_of_this_one`: the same stream id is in amina's other chat and in another person's chat. Preview and create are 404 both ways, and the list stays empty.
  - This test cannot fail on 998b248, because the old code matched no stream id at all. It guards against a fix that matches too widely.
- (c) `frontend/e2e/share.spec.ts`: the answer test reloads, so the id comes from history (`:134`). Run against a mock on the OLD rule (row id only), the answer test timed out waiting for the preview's "One answer" (`$S/prk-d1-fail.log`). It passes with the rule.
  - Focus is asserted after closing from the menu (`:114`, plus a second cached open closed with Escape at `:121`) and from the answer's Share button (`:155`).
  - The header focus assertions passed before any change (`$S/prk-focus-before.log`).
- (d) `frontend/src/features/chat/ShareAnswer.spec.tsx`: real ChatThread, ChatMessageBubble and LazyShareDialog/ShareDialog, with history rows mapped as ChatProvider maps them. It expects the preview body `{chat_id:"chat-1", message_id:"m-9"}` for row id 41.
  - It passes on 998b248, because the client already sent the stream id.
  - A mutant `ChatMessage.tsx` sending `String(msg.id)` failed it (`message_id: '41'`). The mutant was then restored, and `git diff` is empty.
- `frontend/src/features/share/LazyShareDialog.spec.tsx` (the first chunk import throws): it failed before the boundary (dialog "The share window did not load" not found, the error escaped). It passes after: Try again loads the dialog, `loads === 2`, and onClose is not called.

### Checks
- pytest (`tests/test_sharing.py`, `test_mahw.py`, `test_api_reference.py`, `test_satr.py`, `test_sakk.py`, `-n 3`):
  - with `MIZAN_DATA_DIR=$S/data-k`: 207 passed. A first run during the e2e build had one failure under CPU load; it passed on rerun when the machine was idle.
  - `tests/test_sharing.py` with `MIZAN_DATA_DIR=/proc/mizan-nope`: 96 passed.
- Vitest on the touched specs (LazyShareDialog, ShareAnswer, ChatThread, ChatHeader, ChatMessage): 9 passed.
- `npm run typecheck`: 0 errors.
- `npm run lint`: exit 0, 155 warnings (cap 162, none in these files), ratchet 1491/1491.
- Share e2e, desktop and phone, under `e2e.lock` on ports 8779/4189: 6 passed (`$S/prk-d1-final.log`). The local config, `dist-e2e` and `test-results` were removed afterwards.
- `ruff check`: clean. `ruff format --check`: 646 files formatted. `PYTHONPATH=backend:. mypy backend/`: no issues in 379 files.
- `forge precommit`: staged changes pass (warn).
- Both masalik_network.json files were unchanged.

## 16. e2e isolation

Commit `d69e5c9` (on b591748); only `frontend/e2e/` was changed. Not pushed.

### Cause
- `standup.spec.ts:64` ("an interrupted run is continued…") opens the mock's `chat-cut` and clicks "Continue the run". That POSTs `/api/chat/stream` with "Check the three invoices", and the mock appends a user message and an answer to `chat-cut` (`mock-server.mjs`, stream handler).
- The share spec shared that same chat. With one worker and one mock server, the order is: desktop share (passes), then desktop standup (adds a second copy), then phone share (two matches, strict-mode failures at `share.spec.ts:46` and `:95`).
- Reproduced before the fix by running share.spec.ts and standup.spec.ts together on both projects: the desktop tests passed, and the two phone share tests failed with exactly those violations (`$S/prk-iso-fail.log`).

### Fix
- `mock-server.mjs`: a new seeded chat `chat-share` ("Orchard lease" / "Summarise the orchard lease terms"). Only share.spec.ts reads it and nothing writes to it.
- `share.spec.ts`: both chat tests share `chat-share`, with the same assertions, as strict as before.
- The answer test erases the chat it made at its end (DELETE `/api/chat/<id>`, expected ok). Links were already reset before each test.

### Runs
- Full e2e, every spec, desktop then phone, ports 8779/4189 under e2e.lock:
  - First run: 151 passed, 17 skipped, 2 failed (`$S/prk-iso-full.log`). All share tests passed.
    - `[desktop] automation.spec.ts:21` failed; this is the known flake.
    - `[mobile] standup.spec.ts:64` failed: no stream POST after "Continue the run".
  - The standup failure is a race in that spec, not in share. Opening a chat with history starts a run-state check (`ChatProvider.tsx:1260`), and a Send during that check is silently blocked (`:1442`). The spec clicks as soon as the banner shows (`standup.spec.ts:70`).
  - It passed in the coordinator's run, and in share+standup on both projects (12/12, `$S/prk-iso-pair.log`). It was left alone (not my spec).
  - Second full run: 153 passed, 17 skipped, 0 failed (`$S/prk-iso-full2.log`).
- `share.spec.ts --repeat-each 3`, both projects: 18 passed (`$S/prk-iso-repeat.log`).

### Other checks
- `npm run lint`: exit 0. oxlint on both e2e files: clean.
- `tsc` on share.spec.ts: clean. The repo's `tsc --noEmit` covers `src` only and is clean.
- `forge precommit`: allowed, with one warning (no doc in a test-only commit).
- The local config, `dist-e2e` and `test-results` were removed afterwards.
