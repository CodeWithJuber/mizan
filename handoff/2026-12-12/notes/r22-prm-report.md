# PR M report: MIZAN in your own browser

Branch `ccr-7b6d230e-z77qst-browser` in `/home/user/wt/mizan-browser`, base `origin/main` `cc0f68b`.
Not pushed, no PR opened. Working tree clean after commit 4.

## 1. Commits

1. `580fe4d` feat(devices): pair your own browser or computer to MIZAN (server device layer, `/ws/devices`,
   API reference 447 routes, `docs/devices.md`).
2. `149c4c6` feat(devices): Settings → Devices page and codes a person can type (Crockford base32 codes).
3. `f2d7aeb` feat(browser): my_browser, MIZAN's checked steps in the person's own browser
   (`backend/devices/browser.py`, `skills/builtin/my_browser.py`, hooks in base/approvals/amanah/mahw,
   PR N's provider hunk for tool-result images, `docs/my-browser.md` server part, D-0089).
4. `fd435ff` feat(extension): MIZAN's browser extension for Chromium, Firefox and Safari (43 files:
   `extension/` source, Vitest and Playwright tests, build and manifest scripts; `docs/my-browser.md`
   extension part, `docs/shahid.md` pointer, CHANGELOG `[Unreleased]`, one CLAUDE.md Key Files line,
   D-0090..D-0092). **Last SHA: `fd435ff`.**

## 2. What a person can do

- Pair a browser or a computer: Settings → Devices (`/settings/devices`) makes a one-time code
  (API `POST /api/devices/pair`); the device claims it (`POST /api/devices/claim`) and keeps one socket
  open (`/ws/devices`). A code is 26 letters and digits; case, spaces and dashes do not matter.
- See their devices, online or not, with the sites allowed in each browser; remove a device (its socket
  closes at once) or one site of a browser.
- Ask MIZAN to open, read and use pages of their allowed sites in their own browser (`my_browser`):
  reads go ahead, the first act on each site asks, consequential steps ask every time, password fields
  are never filled, watchers only read.
- Install the extension (unpacked today; store listings are the owner's step) in Chrome, Edge, Brave,
  Opera, Vivaldi, Arc, Firefox desktop and Android (MV3), and Safari on macOS/iOS through Apple's
  converter. From its popup:
  - pair with the server address and the code from Settings → Devices;
  - see status (connected, working, paused, stopped), the allowed sites, and Disconnect (forgets the
    credential and tells the server, `DELETE /api/devices/self`);
  - allow a site one at a time (the browser's own permission prompt; MIZAN's own server is refused);
    remove a site (the permission is given back and the server told).
- Watch MIZAN work in a tab of its own with a "MIZAN is working" bar: **Stop** refuses every step
  until "Let MIZAN continue" (or 2 minutes with no step); the person's own click or key in that tab
  pauses MIZAN until **Continue** (a step waits up to 90 s, a look 10 s); the bar hides after 30 s idle.
- Every non-GET request of MIZAN's tab during an act without `send` is held and reported (`held`), so a
  form submit, a `fetch` POST or a late `requestSubmit` never leaves before MIZAN asks the person; after
  they allow it the act is sent once.
- Record a task (fill, Tab, click…) from the popup: the steps go to the server as a draft skill
  (`POST /api/skills/recordings`) with a parameter name in place of every typed value, and the draft
  opens at `/settings/skills?tab=drafts&draft=<id>`. Password and file fields are skipped.
- A screenshot works only after the person pressed the MIZAN button on that tab (`activeTab`);
  otherwise MIZAN is told `no_picture` and reads the page instead.

## 3. Tests (how each failed first)

`tests/test_devices.py` (32 tests): written before `backend/devices/` existed; every test failed first with
`ModuleNotFoundError: No module named 'devices'`, then:
- the rate-limit test (`test_claims_are_limited_per_client`) and the per-test fresh limiters were added
  after 19 tests failed with 429 (the module's buckets outlived a test);
- the denial test was tightened to `status_code == 401` and the `unauthorized` envelope;
- the base32 tests (`len == 26`, `test_a_code_may_be_typed_in_groups_and_in_lower_case`) failed against the
  old url-safe codes before `_make_code`/`normalize_code`.

`tests/test_my_browser.py` (64 tests): failed first at collection (no `devices.browser`, no skill). Then all
passed on the first full run, so two checks were broken on purpose to prove the tests bite: removing the
password-field refusal and the first-act-per-site ask made 7 tests fail (password, first act, Always, both
whole-request tests in llm and hybrid, both injection tests); restored. Whole requests run in `llm` and
`hybrid` (the model's own loop through `agent.execute`, page text with an injected instruction).

Frontend: `src/features/devices/logic.spec.ts` (6 Vitest tests, failed first: module missing);
`e2e/devices.spec.ts` (2 tests × desktop + phone, axe before and after pairing; failed first: no route).

Extension (`extension/test/*.spec.ts`, Vitest, 9 files, 86 tests: bar 4, checks 15, connection 9, dom 15,
executor 18, manifest 2 + cases, record 6, server 7, work 7):
- `executor.spec.ts` "an answer lost on the way back" (3 tests): failed first with "unreached is not a
  function" (the e2e had shown a navigated act re-sent to the new page, `no_element`); then
  `unreached`/`lostAnswer` were written.
- `executor.spec.ts` "says plainly when the browser gives no picture": failed first (the capture's
  rejection came out as `failed:`; the e2e showed Chromium's "Either the '<all_urls>' or 'activeTab'
  permission is required"); then the `no_picture` refusal.
- `manifest.spec.ts`: failed first at typecheck (`version` not a known property) and on the
  e2e-hosts case; then `manifest()` got its JSDoc type and the e2e-only hosts.
- `bar.spec.ts` `owns()`: failed first because `composedPath()` is empty after dispatch; the test now
  checks inside the listener, as the bar does.
- Mutation runs (each guard broken on purpose, run with jsdom and again with happy-dom, restored and
  checked with `cmp`): bar ignores untrusted clicks → bar 1 failed; Stop refuses steps → work 1 failed;
  network hold during acts → executor 3 failed; page form hold → dom 1 failed; server host excluded from
  sites → checks 1 failed; `<all_urls>` added to the manifest → manifest 3 failed; lostAnswer for an
  act → executor 1 failed; `no_picture` code → executor 1 failed.

Extension e2e (`extension/e2e/extension.spec.ts`, Playwright 1.65.1 on the unpacked Chromium e2e build,
`launchPersistentContext` + `--headless=new`, a mock server on port 8781): pair through the popup; allowing
`127.0.0.1` (the server) refused; allow `shop.example.test`; a goto elsewhere → `not_allowed`; goto, read;
fill the password → `secure_field`; fill the coupon (a read never shows its value); inspect; click Place order
(POST /order held, no navigation); click Save (a `fetch` POST held, nothing posted); Confirm with `send`
(POST /order carries the coupon, never the password); Shift pauses, Continue by the bar; screenshot →
`no_picture` with the bar still attached; Stop refuses reads and gotos until "Let MIZAN continue"; Record
fill + Tab + click → 3 steps with `parameter: "coupon_code"` and no value, draft page opens; Disconnect
→ server told once. Failed first twice for different reasons (the `no_element` and screenshot failures
above), fixed by the tests named there. With the DNR hold disabled it failed (the POST reached the route);
restored, rebuilt, passes.

## 4. Checks (latest)

Server and web app (commits 1–3):
- `pytest tests/test_devices.py`: 32 passed. With test_api_reference, test_dynamic_tool_catalog, test_chat_sse:
  172 passed; with `MIZAN_DATA_DIR=/proc/mizan-nope` 171 passed, 1 failed, the same failure on main
  (`test_chat_sse::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`,
  FileNotFoundError on /proc).
- ruff check + format: pass. mypy `backend/`: no issues in 379 files (after commit 3).
- After commit 3: test_my_browser + test_devices + test_chat_sse + test_api_reference +
  test_dynamic_tool_catalog 237 passed; test_my_browser + test_approval_categories + test_mahw +
  test_amanah + test_dynamic_tool_catalog 176 passed; with `/proc/mizan-nope` test_my_browser +
  test_chat_sse 152 passed, 1 failed (the same main failure).
- `scripts/api_reference.py`: 447 routes.
- Frontend: typecheck pass, lint pass (colour ratchet 1526 / 1526), Vitest 50 files 378 tests pass,
  test:utils pass, Playwright `e2e/devices.spec.ts` 4 passed (desktop + mobile).

Extension (commit 4's tree):
- `npm test` (Vitest 5.1.2, happy-dom 21.0.4): 9 files, 86 tests passed.
- `npm run typecheck` (`tsc --noEmit`, TypeScript 7.0.2): clean.
- `npm run build` (chromium, firefox, safari) and `npm run build:e2e`: exit 0 (under build.lock).
- `npm run lint:firefox` (`npx --yes web-ext@10.9.0 lint --self-hosted`): 0 errors, 0 warnings, 0 notices
  (after raising `strict_min_version` to 140.0 desktop / 142.0 Android for `data_collection_permissions`).
- `npx playwright test -c e2e/playwright.config.ts --trace off` with
  `E2E_CHROMIUM=/opt/pw-browsers/chromium` (Playwright 1.65.1 wants chromium-1255, the container has 1243):
  1 passed, 18.6 s (under e2e.lock).
- Frontend after commit 4: `npm run build` exit 0 (the existing >500 kB chunk warning only), `npm run size`
  exit 0 (every budget met, e.g. Styles 33.79 / 40 kB, Writing editor 176.77 / 180 kB).
- `forge precommit` and the commit gate: pass ("staged changes pass (43 file(s), warn)").
- `forge docs sync`: 98 "STALE" findings, all generic identifiers already true (e.g. README naming
  `docs/shahid.md`); nothing to change in files I own. README not edited (not in my files).
- Not run (coordinator runs it): full `forge verify`.

## 5. Libraries

None added on the server or the web app. Extension (dev-only; nothing ships at runtime), versions, dates and
licences from the npm registry (`npm view`, 11 Dec 2026):

| Package | Version | Licence | Use |
|---|---|---|---|
| esbuild | 0.28.2 | MIT | bundle the three IIFE scripts |
| typescript | 7.0.2 | Apache-2.0 | typecheck |
| @types/chrome | 0.3.10 | MIT | WebExtension types |
| vitest | 5.1.2 | MIT | unit tests |
| happy-dom | 21.0.4 (published 2026-10-20) | MIT | test DOM (replaced jsdom: its lock entries trip the commit gate, D-0092) |
| @playwright/test | 1.65.1 | Apache-2.0 | e2e on unpacked Chromium |
| web-ext | 10.9.0 | MPL-2.0 | `npx` only, not a devDependency (its tree tripped the gate) |

Framework pick (D-0090): plain MV3 TypeScript + esbuild over **WXT** 0.21.5 (MIT; pre-1.0, a large
dependency tree, magic entry points) and **Plasmo** 0.90.5 (MIT; last published 2025-05-17, effectively
unmaintained). One source builds all three targets; the manifest is code (`scripts/manifest.mjs`) and tested.
Not checked from live docs (no web tools allowed): the questions are in `r22-prm-questions.md`.

## 6. Decisions

- D-0087 credential shape and stores; D-0088 browser sites; D-0089 what my_browser reads freely, asks first
  per site, asks every time, and when a page may send.
- D-0090 plain MV3 TypeScript + esbuild, not WXT or Plasmo.
- D-0091 holds (DNR session rule for MIZAN's tab + page form hold, kept through Stop and pause), `no_picture`
  for a screenshot without `activeTab`, a lost page answer: act = done and never re-sent, read = `changed`.
- D-0092 happy-dom and `npx web-ext`, superseding D-0090's test DOM.
- Numbers may clash with other PRs' new entries: the merger renumbers.

## 7. Security notes

Server:
- Codes: 128-bit, SHA-256 only, 10 min, once; a code of the wrong kind is refused without being spent.
- Credential: `mzd1.<sha256(owner)>.<256-bit secret>`, given once (`Cache-Control: no-store`), SHA-256 only
  kept; in a header (`Authorization` or the `device.` subprotocol), never the URL.
- Claim limited to 10 tries a minute per client address; pairing codes 10 a minute per person.
- Another person's device answers 404; `require_device` binds a device credential to its own device id.
- A device never starts anything: unknown frames, unasked answers and late answers are ignored.
- my_browser: a ticket per checked step (a model-written `_target` is dropped); the extension is asked what
  the element is before an act and re-checks `expect.site`/`label` when it acts; an answer from a page on a
  site not allowed is dropped; a fill's value is never in a receipt (SHA-256 only); read never returns a
  field's value; after an Amanah finding a link the person did not give asks before it is opened (a GET can
  carry data out in its URL); a goto is a read, so watchers can read pages of allowed sites, nothing more.

Extension:
- The credential lives only in extension storage (`storage.local`), goes only in the `device.<cred>`
  subprotocol or the Authorization header, never a URL or a page; Disconnect forgets it.
- No `<all_urls>`, `tabs`, `cookies`, `history` or content scripts (a test fails if any appears); each site
  is an optional host permission the person grants at their own click; MIZAN's own server can never be a site.
- MIZAN works only in its own tab; its page script runs only there, and messages from page scripts are
  accepted only from that tab.
- During an act without `send`, a DNR session rule (tab-scoped) blocks every non-GET request and a page-level
  capture-phase hold stops form submits; a failed hold refuses the act; Stop and pause never drop a hold
  mid-act; what was held is reported so the server asks the person.
- An act whose answer was lost because the page navigated counts as done and is never re-sent (no double
  submit); a lost read or inspect is refused as `changed`.
- The bar sits in a closed shadow root and counts only trusted clicks (`isTrusted`), so a page cannot press
  Stop, Continue or "Let MIZAN continue" for the person.
- Password fields are never read or filled (`secure_field`); Record never keeps a typed value and skips
  password and file fields; the recording body is checked against PR O's contract before it is sent.
- Cookies, passwords and stored form data never leave the browser: the extension has no API that reads them.

## 8. Changes needed in files other PRs own

- PR C (`backend/security/erasure.py`): account deletion must call `devices.store.erase_owner(owner)`
  (sync; deletes codes and the devices file, closes the sockets).
- PR C (`frontend/src/app/SettingsLayout.tsx`): nav entry `{ to: "/settings/devices", label: "Devices" }`.
- PR N, same lines as mine (expect conflicts, resolve by keeping both): `backend/agents/base.py`
  (`_chat_tool_allowed`; the tool-result `body` for `my_computer`/`my_browser` → one `if` per tool or
  `block.name in {...}` dispatch; the `before_gate` call after validation; the mode-ask reason:
  `else self._first_on_computer(tool_name, params) or self._first_in_browser(tool_name, params)`; `_doubt`
  appends both `computer.doubt` and `browser.doubt`), `backend/security/approvals.py` (READ_ACTIONS entries,
  `COMPUTER_TOOL`/`BROWSER_TOOL`, `always_key`, `needs_approval`), `backend/tadbir/amanah.py` (`_UNTRUSTED`),
  `backend/memory/mahw.py` (`_erase_chat_rows`).
- PR N, `backend/providers.py`: their tool-result image hunk fails mypy (`parts` is also annotated later in
  the same function, `no-redef` at the `elif image_parts:` branch). My copy names it `pieces`; PR N should
  do the same, then the two hunks are identical except formatting (ruff wraps the longer line).
- PR O (Record route `POST /api/skills/recordings`): the extension calls it with the **device credential**,
  so the route must be in `_PUBLIC_API` (past `credentials_first`) and depend on `require_device` (both exist
  in `backend/api/main.py`), not `require_auth`; the owner comes from the device. The body the extension sends:
  `{"device_id", "name"?, "steps": [...]}`, 1–40 steps, first a `goto` (https, ≤1990 chars); `click`
  `{selector ≤300, label ≤200}`; `fill` `{selector, label, parameter: [a-z][a-z0-9_]{0,39}}` (no value field);
  `press` `{key ∈ Enter|Tab|Escape|ArrowDown|ArrowUp|Space|Backspace}`; answer `{id}`, opened at
  `/settings/skills?tab=drafts&draft=<id>` (`extension/e2e/mock.mjs` `checkRecording` mirrors this).
- Optional (README is not mine): one README line for My browser pointing at `docs/my-browser.md`.
- CI (`.github/workflows/ci.yml` is not mine): see §9 for the extension job.

## 9. Owner's steps

- Store listings and signing (accounts and keys are the owner's): Chrome Web Store, Edge Add-ons, Opera
  add-ons (zip of `extension/dist/chromium`); AMO with id `browser@mizan.codewithjuber` (zip of
  `dist/firefox`; `data_collection_permissions`: websiteContent, browsingActivity); Safari through Xcode:
  `xcrun safari-web-extension-converter extension/dist/safari` with an Apple developer account (macOS + iOS
  app, App Store review). Privacy text: pages of allowed sites only, nothing read without a step.
- A CI job for the extension (in `ci.yml`, plan line from `scripts/ci/plan.py`): `runs-on: ubuntu-24.04`,
  `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1` with `persist-credentials: false`,
  `actions/setup-node@949feb2413d6458794dcd2491c4babbbce0c15c1 # v7.1.0`, then in `extension/`: `npm ci`,
  `npm test`, `npm run typecheck`, `npm run build`, `npm run lint:firefox`; optional e2e
  (`npx playwright install chromium`, `npm run build:e2e`, `npm run e2e`); zips uploaded with
  `actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2`. No secrets.
- Try it in a real Firefox (desktop and Android) and a real Safari (macOS, iOS): only Chromium ran here
  (no browser downloads allowed).
- Answer `r22-prm-questions.md` (10 questions: Safari DNR `tabIds`/`requestMethods`, optional host
  permissions, service-worker lifetime, webRequest, `storage.session`; Firefox event-page lifetime and data
  collection categories; `captureVisibleTab` with `activeTab` in Firefox; Safari's wording of "Receiving end
  does not exist").

## 10. Next

- PR O's route as in §8 (the extension and its e2e mock already speak it).
- Check by hand that a screenshot works after the person presses the MIZAN button (`activeTab`), in Chromium
  and Firefox.
- Safari: if it rejects the DNR rule's `tabIds` + `requestMethods`, acts without `send` are refused there (the
  hold fails closed); confirm and document.
- Open choice: while MIZAN works, the page-level form hold also holds the person's own submits in MIZAN's tab
  (documented: press Stop first). It could be narrowed to MIZAN's own acts.
- Merger: renumber D-0087..D-0092 if they clash; regenerate the API reference after PR O.

## Review fixes (first review)

Commit `04f2c20` (on `fd435ff`, local, not pushed): `fix(browser): ask by the element after Always, hold while MIZAN works, keyed receipts`. Decision D-0093 supersedes D-0091's act-only hold window. Main not merged.

### Findings, fixes, tests

Fail-first runs were made on `fd435ff` with the new tests in place:
- server: `$S/failfirst-server.txt`, 51 failed and 99 passed;
- extension: `$S/failfirst-ext.txt`, 5 failed and 85 passed, and `hold.spec.ts` did not load.

The reviewer's probes against the fixed tree are in `$S/probes-after.txt`. All 12 weakness probes now fail, as intended. The 6 security probes pass.

**B1. After Always, a send, a payment or a delete can go out with nobody asked.**

The fix:
- `backend/devices/browser.py`:
  - `_plain_link` at :288: an `a` with role link, an http(s) href on an allowed site that is not MIZAN's own, not the same page, and no download, submits, file, form, editable, card, password or new_tab flag (`_NOT_PLAIN` at :270).
  - `_asks` at :305: the reasons come from the element's tag, role, flags and href, never only its words. `DANGER_WORDS` stays as an English second look.
  - `_asks_text` at :369: the card says "Always in this chat never covers this kind of step".
  - `_quoted` at :273: a page-written label is shown as `the element the page calls "…" (the page's words)`, cut at 80 characters.
  - `before_gate` at :535 inspects with `href`.
  - `HELD_NOTE` and `_held` at :728 add what was held to read, goto, wait and act results.
- Extension:
  - `extension/src/lib/hold.ts` `NetHold` at :28 keeps the DNR hold on for the whole time the Work mode is working. Only an asked act (`begin`/`end`) lifts it. A plain act whose hold cannot be set is refused.
  - `executor.ts` :150-157 lifts the hold for an asked act. `withHeld` at :93 reports what was held on goto, read and wait.
  - `background.ts` wires `NetHold`.
  - `page/dom.ts` `describe` at :220 emits `tag`, `href`, `editable` and `new_tab`.
  - `protocol.ts` declares those fields.
- Unattended runs stay read-only (unchanged; `test_unattended_*` passes).

The tests, in `tests/test_my_browser.py`. All failed on `fd435ff`:
- the reviewer's composer case at :407;
- 9 label cases in other languages at :465 (the reviewer's 8 plus one);
- Enter in 4 kinds of field, including a `contenteditable`, at :438;
- 12 non-plain-link clicks at :481-497. These cover a div with a click handler, a span, a checkbox, an `a` with role button, a form link, `javascript:`, a link that leaves the sites, a same page `#`, `#top`, no href, an element with no tag, and `target=_blank`. The `target=_blank` case was added after the fail-first run.
- 3 keys that press, delete or change a value at :538;
- what was held between steps is said on the next read at :544.

The controls are at :507: goto, read, scroll by Tab and arrows, a plain link and filling the person's own words go unasked, and nothing unasked sends. This passed on `fd435ff` too, by design.

Extension tests that failed on `fd435ff`:
- `executor.spec` "lets the page send only during an action the person was asked about" and "held between steps is said on read, wait and goto";
- `dom.spec` "tag, href, editable" and "posts between actions kept and said".

Extension tests that could not load on `fd435ff`, because the module is new:
- `hold.spec.ts` at :50, "stays on for the whole time MIZAN works, not a second after a link click", with a fake clock that advances 10 s and more;
- the other `hold.spec.ts` tests at :67-133.

New since the fail-first run:
- `dom.spec` "says when a link opens another window". It failed before `dom.ts` emitted `new_tab`, then passed.
- e2e: a "Remind me later" button POSTs 1.5 s after a click without `send`. The request is not sent, and the next read reports `POST /api/later` as held.

**S1. Receipts keep page details in clear.**

The fix, in `browser.py`:
- `_receipt` at :821 keeps `site` and `origin` (scheme and host, from `_origin` at :811) in clear.
- `url_mac`, `label_mac`, `value_mac` and `text_mac` are per-owner `sakk.store().mac` values.
- The screenshot is kept as its Basar id.
- There is no receipt in an evaluation, and none when the key cannot be read.

The tests:
- `test_receipts_keep_the_site_and_nothing_a_page_or_link_says` at :601 erases the chat with Mahw, then searches the receipts for distinctive words from the page, the link label, the query string and the typed value. It failed on `fd435ff`.
- 4 existing receipt tests were rewritten to the keyed form. None was removed or loosened.

**S2. `_person_said` counts more than the person's words.**

The fix, in `browser.py`:
- `_persons_words` at :187 reads the task, the user-role turns of this chat and answers to Tabayyun.
- `_person_said` at :212 needs at least 2 characters and the whole value, or a whole run of words of one of those texts, with word boundaries on both sides.

The tests, at :642, :668 and :673:
- MIZAN's own answer does not count;
- 4 whole-word cases;
- earlier messages and answers count.

All failed on `fd435ff`.

**S3. MIZAN's own server can become a site.**

The fix:
- `backend/devices/store.py`:
  - `own_hosts` at :425 collects `MIZAN_PUBLIC_URL` and `ALLOWED_ORIGINS`, each with its `www.` twin, plus the names the browser came in by;
  - `is_own` at :439 also matches localhost, `*.localhost` and loopback or unspecified IPs;
  - `report_sites` at :468-482 refuses such a host, drops it and returns it first in `forget`.
- `socket.py` `_reached_by` at :90 reads `Host` and `X-Forwarded-Host`.
- `channel.py` adds `Link.host` and `DeviceInfo.host`.
- `browser.py`:
  - goto and acts are refused with code `own_server` (:588, :658);
  - an answer from such a page keeps nothing of it (:756).
- Extension: `checks.ts` `isOwnServer` at :59.

The tests, all failed on `fd435ff`:
- in `tests/test_my_browser.py`, 8 URLs at :569 and the act and read-back case at :577;
- in `tests/test_devices.py`, the two own-server tests (the browser is told to forget the site);
- in the extension, `checks.spec` "is never a site, by any name".

### After Always

Not asked:
- goto on an allowed site, read, screenshot and wait;
- a plain-link click, and Enter on a plain link;
- Tab and Escape;
- arrows outside a list, slider or choice;
- filling the person's own words.

Asked every time, in every mode:
- every other click;
- Enter in any text field or editable element, and on anything that is not a plain link;
- Space or Backspace outside a field;
- arrows that change a value;
- submit, download or file;
- words the person did not write, and card fields;
- `send: true`.

The first act on each site still asks. Unattended runs only look.

### What cannot be held

The docs (`docs/my-browser.md`, "Holding what a page sends") name what the hold cannot stop:
- WebSocket messages;
- a service worker's own requests;
- a GET that changes something.

They also say that this is why every non-link click asks. A page that loads its content by POST may look incomplete while MIZAN works.

### Docs

- `docs/my-browser.md`: what is asked and not asked, what is kept, the own server, the permission table and the hold.
- `docs/devices.md`: `forget_site` and the own server.
- `CHANGELOG.md`: the PR M entry under `[Unreleased]`.
- `CLAUDE.md`: the My browser line.
- `.forge/decisions.md`: D-0093.

### Checks (`04f2c20` tree)

pytest, each run with `MIZAN_DATA_DIR` in the scratchpad and under `pytest.lock`. The `masalik_network.json` files were unchanged after every run.

| Files | Result |
|---|---|
| `test_my_browser`, `test_devices` | 151 passed |
| The same with `MIZAN_DATA_DIR=/proc/mizan-nope` | 151 passed |
| `test_dynamic_tool_catalog`, `test_api_reference`, `test_approval_categories`, `test_unattended_approvals`, `test_mahw` | 93 passed |

Hybrid and llm modes are covered at `test_my_browser.py` :1016 and :1045.

Extension:
- vitest: 97 passed (10 files);
- `tsc`: clean;
- `npm run build` (chromium, firefox and safari) and `build:e2e`: built, under `build.lock`;
- Playwright e2e on unpacked Chromium (`E2E_CHROMIUM=/opt/pw-browsers/chromium`, under `e2e.lock`): 1 passed.

Linters and gates:
- ruff and `ruff format --check` on the touched Python: clean;
- `PYTHONPATH=backend:. mypy backend/`: no issues in 379 files;
- `forge precommit`: pass (22 files);
- `forge docs sync`: the stale findings match only common words such as `Work`, `name`, `held` and `failed` in other subsystems' docs, so nothing to change.

### Frameworks already checked (no new web check)

| Framework | Licence | Version | Why not chosen |
|---|---|---|---|
| WXT | MIT | 0.21.5 | Pre-1.0, large tree |
| Plasmo | MIT | 0.90.5 | Last published 2025-05-17 |

The extension stays plain MV3 TypeScript with esbuild (D-0090).

### Open

- Account deletion will call `devices.store.erase_owner` later, as the coordinator decided.

## Re-review fixes (04f2c20)

Commit `1c6b3e5` on `ccr-7b6d230e-z77qst-browser` (local, not pushed). Each item test first; fail-first output in `failfirst-r3-server.txt` (12 failed before the fix) and `failfirst-r3-ext.txt` (16, then 9 behavioural, then 11 for the worker restart).

- **R1 Always card.** `browser.first_reason` now names exactly what Always covers (open/read, screenshots, plain links to your sites, Tab/Escape/non-value arrows, words you typed yourself, not pasted), what still asks (every other click, Enter in a field, other words) and one sentence on what cannot be held (GET-changing link, open-connection messages, background-worker requests). Server test asserts the substrings and the exact text; `frontend/src/features/chat/RunTimeline.spec.tsx` renders the same text in `ApprovalPrompt` beside "Always in this chat".
- **R2 act-time check.** `expect.kind` = `{tag, role, type?, href?, flags, plain}` (flags gain `ping`, `handler`; both make a link non-plain). `checks.parseKind` requires it, `sameKind` compares; `dom.perform` refuses `changed` and clicks nothing. Vitest: href, target, download, ping, onclick, `<a>`→`<button>` same label, moved into a form, plus focus moved for a ref-less press; replaced node gives `no_element`. Server: `changed` → `page_changed` ("nothing was done … read the page again"), next call re-checks and asks (`never_covered`) when e10 became a button.
- **R3 pasted text.** Chosen: typed words only. `_persons_words` applies `tadrib.lesson_text` (Amanah's own fence, ``` blocks, `>` quotes, `---` blocks, long quotes, labelled blocks). Tests: 5 formats as task and history; Amanah-fenced injection never typed unasked; pasted fill asks (after Always too) and Enter after it asks. D-0094. Unmarked pastes read as typed (documented). Note: the probe's `<<untrusted paste>>` marker is not a format Amanah or the app writes, so that probe passes only by accident.
- **Optional, done:** `Work.restore` + kept mode in `storage.session`; a restarted worker clears, then re-arms the hold until the bar would have gone, and keeps a Stop/pause ≤ 2 min (work.spec 9 tests, hold.spec 1). Unicode own-server name refused by punycode. Not done: own server by IP (reasons in `docs/my-browser.md`: DNS per step, both lists, per-origin sign-in, cert, `Host` already refuses).
- **Checks:** pytest `test_my_browser.py`+`test_devices.py` 163 passed (scratchpad data dir, and `/proc/mizan-nope`); Vitest 123, extension tsc, 3 builds + build:e2e, Playwright e2e 1 passed; frontend vitest RunTimeline 4 passed, `npm run typecheck`, oxlint clean; ruff, format check, mypy clean; `forge precommit` pass; `forge docs sync` hits are only generic words (`Work`, `text`, `CLAUDE.md`). masalik files untouched.
