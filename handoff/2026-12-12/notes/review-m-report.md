## VERDICT: BLOCK

Review of PR M (MIZAN in your own browser), range cc0f68b..fd435ff (580fe4d, 149c4c6, f2d7aeb, fd435ff), worktree /home/user/wt/mizan-browser. Probes were run in a copy at /tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/mprobe/tree.

The device layer is sound. The block is on one clause of the spec: "a form submit, a payment, sending or deleting is always asked first". Once a person has pressed Always for a site, a send can go out without anyone asking them.

### BLOCK

**B1. After "Always" on a site, sending, and paying or deleting outside a form, depends on a hold that lasts about one second and only covers this tab's non-GET requests.**
- Server side, `backend/devices/browser.py:228-258` (`_asks`) asks every time in only these cases:
  - Enter pressed *inside a `<form>`*;
  - a click on a submit button, a download or a file picker;
  - a click whose label contains one of the English danger words (`DANGER_WORDS`, :190-215).
- In every other case `send` is False (:462-464) and the only guard left is the extension's hold. That hold is a DNR rule scoped to this tab plus the page's form hold. It is switched on only for the act plus about one second of settling (`extension/src/lib/executor.ts:137-146`, `background.ts:139-156`, `SETTLE_MS`). These go out unheld:
  - WebSocket frames: WhatsApp Web, Telegram Web and Messenger send messages this way.
  - Requests made after the window closes (asynchronous click handlers, delayed sends).
  - Requests the page's service worker makes, which have tabId -1 and so fall outside `tabIds:[id]`. This one comes from reading the code; I did not check it in a real browser.
  - GET-based deletes and unsubscribes.
- What a person sees. They pressed Always on web.whatsapp.com for an earlier click. The model fills the composer with the person's words, which `_person_said` accepts, then presses Enter in it. Nothing asks, and the message goes out over the WebSocket. Similarly, a "Confirm", "Book now" or "Approve" button, or a label in Arabic, Hindi or Urdu ("ادفع", "حذف", "भुगतान करें"), is clicked with no ask, which matters for MIZAN's own users.
- Probes, in `mprobe/tree/tests/test_probe_m_browser.py`, all passing (so the behaviour is confirmed):
  - `test_enter_in_a_chat_composer_is_not_asked_after_always`: no ask for the fill or the Enter, and the press is sent with `send: false`.
  - `test_consequential_labels_not_asked_after_always[...]` (8 labels): no ask, and the click is sent with `send: false`.
- `docs/my-browser.md` says pay, send and delete are "Always asked, even after Always". The docs do mention the one-second window, but not the WebSocket, service-worker or language gaps.

### SHOULD-FIX

**S1. Browser receipts store the full URL and the element's page text in clear.**
- Where: `backend/devices/browser.py:647-668`, which writes `url` (including query string and fragment) and `label` into the Sakk body.
- The problem: after Mahw erases a chat, these stay in Sakk forever. Mahw's own statement (`memory/mahw.py:719`, "keyed digests only; no words from this chat are in them") is then false. Example: a reset token in a query string, or a link text like "Re: your biopsy results".
- Probe: `test_receipt_keeps_full_url_and_label_in_clear` passes.
- Shahid also keeps the URL in clear, but Shahid browses public pages; this tool browses pages where the person is signed in. Use the origin plus an HMAC or digest of the rest, and a digest for the label.

**S2. `_person_said` (`browser.py:179-185`) treats more than the person's words as the person's words.**
- It uses `tabayyun.Inquiry.own()`, which includes MIZAN's own earlier answers in the chat. Those answers can contain page-derived text.
- It also matches any substring, even one character long.
- Probes `test_person_said_counts_mizans_own_earlier_answer` and `test_person_said_single_letter` both pass.
- Effect: the rule "a value the person did not write asks" is weaker than the spec's "the person's own words".

**S3. Only the extension stops MIZAN's own server from being a site, and only by exact hostname.**
- Where: `extension/src/lib/checks.ts` `sitesFrom`, `background.ts:303`. The server's `site_of` and `report_sites` accept any host.
- If the person allows an alias of the server (for example `www.` or a second name), MIZAN can open its own chat and click Allow on its own approvals. The server should refuse its own public hosts as well.

### NOTE

- **N1. Account deletion is not wired.** `devices.store.erase_owner` exists and is tested (`tests/test_devices.py` `test_erasing_an_account_removes_its_devices_and_codes`), but the call from `security/erasure.py` is left to PR C. Until that merges, a deleted account's device files and sockets stay.
- **N2. The claim limit may not be per client.** It keys on `request.client.host` (`main.py`, `claim_device`), the same way login does. Behind nginx without proxy headers it becomes one shared limit of 10 claims a minute, which anyone can use to block pairing. Guessing a 128-bit code is infeasible regardless.
- **N3. Approval prompts quote a label the page chose.** The ask reason includes the element's label (up to 200 characters), so a page can word what the person reads in the prompt. The label is quoted and the site is named.
- **N4. Libraries.** Every extension dependency is dev-only, with exact versions and MIT, Apache-2.0 or MPL-2.0 licences (web-ext runs through npx only). WXT and Plasmo are named as alternatives. Health comes from the npm registry only; the report says live docs were not checked. The lockfile has 124 integrity hashes, all from registry.npmjs.org. Two builds gave identical SHA-256 for every bundle (reproducible). There is no `eval`, `new Function` or `innerHTML` in `src`. There is no `externally_connectable` and no `web_accessible_resources`. Host access is an optional `*://*/*` permission requested one site at a time.
- **N5. Things that held up under probing:**
  - Codes are 128-bit, kept only as SHA-256, expire after 10 minutes and work once.
  - The device credential is a 256-bit secret kept only as SHA-256. It never travels in a URL: a query-string credential is refused on the socket.
  - A device credential gets 401 on every person route I tried.
  - Bob gets 404 on Alice's device and her sites, and his list is empty.
  - A credential naming another person's folder, or a folder path with traversal, is refused.
  - Revoking closes the open socket; this is the builder's test.
  - Late, unknown and oversize answers are ignored or close the socket.
  - A device that never answers times out after 100 s (15 s for the look before an act).
  - Tickets are bound to their owner, used once, and a `_target` the model writes is dropped.
  - A password field is never filled, on the server and again in the extension.
  - Unattended runs are refused acts; with no approval context an act is refused.
  - Page text is fenced and an injection finding makes acts ask (the whole-request tests in llm and hybrid).
  - An ordinary chat still sends only `mizan_discover_tools`.
  - Messages from the page script are accepted only from MIZAN's own tab, the bar counts only trusted clicks, and Record never sends a typed value.
  - No existing test was removed or loosened (`git diff ... -- tests frontend/src frontend/e2e | grep '^-'` is empty).

### What I ran

- `pytest tests/test_devices.py tests/test_my_browser.py tests/test_dynamic_tool_catalog.py tests/test_api_reference.py` in the copy: 148 passed.
- My probes, all passing (each pass confirms a finding):
  - `tests/test_probe_m_devices.py`: 6 passed (isolation, credential scope, traversal, rate limit, no credential in the query string).
  - `tests/test_probe_m_browser.py`: 12 passed (B1, S1, S2).
- Extension, in the copy: `npx vitest run` gave 9 files, 86 tests passed; `tsc --noEmit` was clean; `node scripts/build.mjs` run twice produced identical bundles.
- Not run: Playwright, the full suite, `forge verify`, and any real browser. So the service-worker part of B1 is from reading the code, not observed.

### What would flip this verdict

Make Enter in any text field or editable area ask, not only Enter inside a `<form>`. Then do one of two things for clicks without `send`: keep the hold on for MIZAN's tab for the whole working period, or ask on every non-submit click after Always unless the label is recognised as safe. Add tests for both, including a non-English label. Document that a WebSocket send cannot be held. With that, S1 to S3 can follow in a later change.

# Re-review of 04f2c20

## VERDICT: ALLOW

This reviews the builder's fix commit `04f2c20` (one commit on `fd435ff`). Probes were run on a fresh export at `mprobe/t2` under the scratchpad, in hybrid mode, with `MIZAN_DATA_DIR=mprobe/data2`.

The fixes close B1 and S1 to S3. All 12 of my earlier weakness probes now fail, which is what the fix intends, and the 6 security probes still pass. Nothing I found lets a person be harmed, so none of the findings below blocks. What remains is design limits that are now documented, and polish.

### SHOULD-FIX

**R1. The card where the person turns Always on does not say what Always covers.**
- Where: `backend/devices/browser.py:710-715` (`first_reason`).
- The card still says Always lets MIZAN "click and type on {site} for the rest of this chat". That overstates it: buttons, Enter and other keys still ask every time.
- It also never mentions what can go unasked and cannot be held: a link that changes something just by being opened, WebSocket messages, and a service worker's own requests. These are only in `docs/my-browser.md` (the "Holding what a page sends" section).
- Fix: put one plain sentence on that card.

**R2. The extension does not re-check the element's kind when it acts.**
- At act time the extension compares only `expect.label` (`extension/src/page/dom.ts`, `perform`, `sameLabel`).
- The server decides "plain link" from `tag`, `role`, `href` and the flags at inspect time. The act frame does not carry those, so the extension cannot refuse when they changed in between.
- Example: a page changes a link's `href`, or adds `target` or `download`, between MIZAN's look and the click. MIZAN then clicks the changed element without asking.
- The element itself is a stable handle (a WeakRef ref), and clicks go to the element, not to screen coordinates, so overlays and `pointer-events` tricks do not matter.
- Fix: send `tag`, `href` and the flags in `expect` and compare them in `perform()`.

**R3. Text the person pasted counts as the person's own words.**
- Where: `_persons_words` at `browser.py:187` uses `inquiry.task`. That is the raw message, including any pasted or fenced outside text (`agents/base.py:4893`).
- Probe: `test_pasted_text_counts_as_persons_words` passes.
- Effect: a fill with a value taken from a paste goes unasked. Enter and clicks on that form still ask, so nothing is sent unasked.
- Holding up:
  - MIZAN's own answers do not count, and neither does a single letter.
  - A password field is refused whatever the words.
  - A card field asks even when the number is the person's own.

### NOTE

- **N1. A plain link to a GET address that changes something goes unasked.** Example: `/account/delete?confirm=1`, even labelled "حذف" (probe `test_get_changing_plain_link_is_unasked`). The same is true of a redirector on the allowed site (`test_redirector_on_allowed_site_is_plain`). This matches `goto` being a read, and the docs say plainly that it cannot be held. It is a design limit, not a regression.
- **N2. The hold has a few edges where it lapses.**
  - It lifts when the person pauses or stops MIZAN. That is correct: what follows is the person's own action.
  - It goes when the bar has been idle for about 30 s.
  - A restarted service worker starts with no hold until the next step.
  - A `ping`, `sendBeacon` or script POST from MIZAN's tab is held, because the rule matches the tab's non-GET methods.
  - An `onblur`, autosubmit or `oninput` POST while MIZAN is working is held. If that handler sends a GET or a WebSocket message instead, it is not held, and the docs list both.
- **N3. Own-server refusal has gaps that a name cannot cover.**
  - Refused, as probed in `mprobe/t2/tests/test_probe_m2.py`:
    - the public host, upper case, a trailing dot and the www twin;
    - localhost, `*.localhost`, 127/8 and 0.0.0.0;
    - when `MIZAN_PUBLIC_URL` is unset, the `Host` the browser used, with or without a port.
  - Not covered by name:
    - the server's own IP address;
    - another subdomain not listed in `ALLOWED_ORIGINS`;
    - a Unicode `MIZAN_PUBLIC_URL`, which is not punycoded first.
  - A decimal IP (`2130706433`) or hex IP (`0x7f.0.0.1`) is not matched by name. It is still refused, because the browser normalises it to 127.0.0.1 and it is never in the allowed sites.
  - A redirect into MIZAN's server keeps nothing of the page, and every act there is refused, on the server and again in the extension.
- **N4. Unattended runs are still read-only.** Probe `test_unattended_act_refused` passes.
- **N5. Receipts and erasure hold up.**
  - After a chat is erased (Mahw), no file under the data directory contains the page's path, query string, page text, title or link label (probe `test_mahw_then_search_every_file`).
  - Receipts keep the site and origin in clear; the address, label, value and page words are kept only as per-owner HMAC digests.
  - Not tested: the approval card's in-memory copy, and what a held action stores, which is the existing pattern for every tool.
- **N6. No test was removed or loosened.** The 14 deleted test lines are rewrites:
  - `e1` (a button, which now asks every time) became `e10`, a plain link;
  - `sha256` assertions became `mac` assertions.
- **N7. No model ids** appear in the commit's added lines.
- **N8. `hold.spec.ts` catches a hold that lapses.** I broke the hold three ways and the spec failed each time:
  - holding only while an action runs, not while MIZAN works: 4 tests failed;
  - acting even when the hold could not be set: 1 failed;
  - no hold during a plain action: 1 failed.

### What I ran

- My earlier probes (`tests/test_probe_m_browser.py` and `tests/test_probe_m_devices.py`, copied into `t2`): 12 failed, as the fix intends, and 6 passed.
- `tests/test_probe_m2.py`, new: 37 passed. It covers non-plain links (9 cases), keys (10 cases), S2, own server (10 cases), unattended runs, and the Mahw search of every file.
- Extension `vitest`: 97 passed.
- Hold mutations: 3 mutations, each caught by `hold.spec.ts`.
- Not run: a real browser and Playwright, so the service-worker and WebSocket limits come from reading the code.

### What would flip this to BLOCK

Any of these would flip it to BLOCK:
- evidence that a click on a non-plain link, or Enter, goes out unasked after Always;
- evidence that the hold lapses while MIZAN is working on a plain action;
- a receipt or store that keeps page or link text after erasure.

R1 to R3 can ship in a follow-up.

# Short look: 1c6b3e5

## VERDICT: ALLOW

This is a short look at the builder's commit `1c6b3e5` (on `04f2c20`), which answers my three should-fix items R1 to R3. Probes were run on a fresh export at `mprobe/t3` under the scratchpad, in hybrid mode.

- `tests/test_probe_m3.py` together with `tests/test_my_browser.py`: 138 passed.
- Extension unit tests: 123 passed.
- No test was removed or loosened. The deleted lines are rewrites: the step's `expect` now carries `kind`, and the type changed.

### SHOULD-FIX

None.

### NOTE

**N1. R1, the Always card, is fixed.**
- The card (`backend/devices/browser.py:749-762`) now names what Always covers, what still asks every time, and the three things that cannot be held. That matches `_asks` and `_plain_link`.
- The app shows the reason in full: no clamp or truncation at `frontend/src/features/chat/RunTimeline.tsx:140`.
- It is long, about 600 characters, so a later wording pass could shorten it.

**N2. R2, the element is re-checked when MIZAN acts.**
- The server builds `expect.kind` itself (`browser.py:500-508`, `:644-648`). A model-written `expect` or `_target` never reaches the extension (probe `test_model_expect_is_ignored`).
- In the extension, `perform` re-reads the element and compares it with `sameKind` (`extension/src/page/dom.ts:485-503`). That comparison and the click happen in one synchronous step, with nothing in between.
- What the re-check covers:
  - A `<base>` change is caught, because the comparison uses the resolved `href`.
  - Elements inside open shadow roots keep their handle.
  - Elements inside iframes cannot be reached at all.
  - A key press after focus moved away is refused.
- One edge remains. `clickOn` (`dom.ts:401-411`) fires the page's pointerdown and mousedown handlers before `.click()`. A handler that rewrites the `href` at that moment (as Google's result links do) changes where the click goes. What follows is only a GET to a site the extension then checks, and any non-GET is held, so I do not count this against the fix.

**N3. R3, pasted text no longer counts as the person's own words.**
- These real formats are all set aside:
  - Amanah's own `fence()`;
  - ```` ``` ```` code fences;
  - `>` quotes;
  - `---` blocks;
  - an `email:` label followed by the pasted text.
- After Always, a fill with a pasted value asks, and Enter after it asks too (probe `test_pasted_value_and_enter_ask_after_always`).
- Text pasted with no mark at all still reads as typed (`test_unmarked_paste_counts`). That is acceptable: typing never lets the page send, and every submit, Enter or non-link click still asks.
- Side effect: a short value the person typed inside quotes (under 30 characters) still counts as theirs, which is correct.

**N4. The hold now survives a restarted background worker.**
- On restart the extension clears the old network-blocking rule, then puts the hold back on MIZAN's tab if MIZAN was still working. A Stop or a pause is kept too (`extension/src/lib/work.ts`, `restore`; `extension/src/background.ts`, `restoreWork`). Safari without session storage starts idle, which the docs say.
- MIZAN's own server is now refused by its punycode name (`backend/devices/store.py:411-416`; probe `test_punycode_own`).
- The docs' reasons for not refusing it by bare IP address (`docs/my-browser.md:229-234`) are sound: sign-in is kept per origin, and https by IP normally fails the certificate check.
