# Review: PR K, share links (cc0f68b..10168ad)

## VERDICT: ALLOW (no blocking defect; two SHOULD-FIX items, best fixed in this PR)

## Findings, most severe first

1. **SHOULD-FIX: capability URLs in an answer's text are shared unredacted.**
   `backend/sharing/snapshot.py:79` (`_text` -> `satr.cover_text`) relies on Satr, and Satr never scores a link's path (`backend/security/satr.py:199`). A 96-hex workspace preview path is not "high entropy" either. Probe:
   `cover_text("Open /api/workspaces/preview/<96 hex>/5173/")` and the `https://host/...` form both come back unchanged.
   Failure scenario: the model echoes the `preview_url` that `workspace_sandbox` returns (`skills/builtin/coding_workspace.py:302`). Anyone with the share link then also holds a no-login capability to the owner's running dev server (`_PUBLIC_API_PREFIXES`) for as long as the session runs. The same applies to other `/s/<code>` codes and `/panel/<code>` invites quoted in an answer.
   Mitigations: the person sees the text in the preview before sharing, and the capability dies with the session.
   Fix: in `_text`, mask `/api/workspaces/preview/<cap>`, `/s/<code>` and `/panel/<code>` (the pattern `store.hide_codes` already uses).
   Test that would catch it: an answer containing a preview URL, where the public view must not contain the cap.

2. **SHOULD-FIX: a link can go live with no Sakk receipt.**
   `backend/api/main.py:10259-10276`: `_share_receipt` swallows every exception (`noqa: BLE001`) after the link is already created. The spec says every share and revoke is a receipt. Other receipt writers in this file (`delete_chat` at main.py:2514, consent at :4024) let the failure surface.
   Fix: write the receipt in the same path and fail the request, or roll back the share, when the receipt fails.
   Test: monkeypatch `sakk.record` to raise. Expect 5xx with no live code, or the documented behaviour.

3. **NOTE: stateless chats can be shared.** A probe chat whose messages carry `stateless: true` gave `POST /api/shares` -> 201. The spec does not forbid it, and sharing is the person's own act, not a learned-state write. Decide this explicitly and write it in `docs/sharing.md`.

4. **NOTE: the `/s/<code>` HTML page has no server-side noindex or no-referrer.**
   `frontend/src/pages/SharePage.tsx:27-28` adds the robots and referrer `<meta>` only after the JS runs. nginx (`docker/nginx.conf:82-88`) sends `strict-origin-when-cross-origin` and no `X-Robots-Tag` for `/s/`. Cross-origin requests get only the origin, so the code does not leak, and Google does render JS. nginx also logs the codes in plain text (D-0092, acknowledged). An nginx `location /s/` with `X-Robots-Tag: noindex` and `access_log off` is an owner step.

5. **NOTE: the rate limit.**
   - `_open_rate_limit` (main.py:10377) shares the `public:` bucket with the reliability and panel routes.
   - Images use a separate `public-image` bucket (main.py:10398). At the default 60 per minute, a snapshot with many pictures will partly fail to load.
   - Pre-existing: uvicorn runs with `--forwarded-allow-ips *` (`docker/Dockerfile.backend.prod:107`). If nginx passes a client's own `X-Forwarded-For`, the per-IP limit can be dodged. This matters for denial of service, not for guessing codes, since a code is 128 bits.

6. **NOTE: the response size is only loosely bounded.** `MAX_CHARS` (snapshot.py:288) counts only `text`. The Isnad ledger, Ahl claims and Sidq details repeat answer text, so the worst case is a few MB per response. A file snapshot can hold an artifact of up to about 500k characters (`artifacts.py:92`).

7. **NOTE: Satr can change a shared code file.** `build_file` runs Satr over the whole file, so a base64 or high-entropy constant becomes `[redacted:high_entropy]`. The preview shows only the file's name and size, so the person cannot see that the download differs from their artifact.

8. **NOTE: other erases do not reach snapshots.** Erasing a watcher (`_watcher_retract`, main.py:5813, which uses `forget_notice_messages`) removes its notices from the Muraqabah chat but not from a frozen share of that chat. Account deletion is not wired (`erase_owner` exists and is tested; there is no deletion route on base, and the spec allows a hook in the report). SQLite's rollback journal is unlinked, not overwritten, so old pages can remain at the filesystem level (same as the other private stores).

9. **NOTE: the public page does not say "written with AI" in words.** It says "A read-only copy someone shared" (SharePage.tsx:68) and "Answer from MIZAN" (SnapshotView.tsx:137).

## Checked and found sound
- **What a stranger can read.** The view is an explicit allowlist: `message_view`, `_isnad`, `_sidq`, `_ahl`, `_sources` and `public_view` are built field by field, so a new stored field is not exported by default. One probe used a chat with Katib tool parameters and results, an `mcp__` connector, `thinking` and `tool_calls` metadata, an Ahl `ilm` item, a secret in the first line or title, a source URL with a password, and the `stateless` flag. In the public JSON:
  - none of the owner's name, user id, chat id, message id, parameters, results or ilm text appeared;
  - the title and source title were redacted;
  - the URL password was masked.
- **Frozen and erased.**
  - A message added after sharing does not appear.
  - Mahw removes the shares and codes, the link answers 404, and the receipt counts "shared links".
  - After the erase no file under the data dir held the marker text. Both databases use `secure_delete = ON`.
  - A message share holds only that answer and the question just before it.
- **The code.**
  - `secrets.token_urlsafe(16)`, stored only as SHA-256.
  - Revoked, expired, unknown, malformed (3 characters) and 200-character codes all gave a byte-identical 404 body and identical headers (probe: ALL SAME: True).
  - The list never returns the code, and the code was found in no file outside the share stores.
  - The access-log filter masks it.
- **Owner routes.**
  - All need a login (no login: 401).
  - Another person's chat gives 404, and another person's share gives 404 for list, update and revoke (existing test).
  - An artifact must be the caller's own and in that chat. Expiry is a `Literal[1, 7, 30]` or null (365 and 0 give 422). Lists are paged (at most 100), and each person keeps at most 200 links.
  - Admins see only their own links.
- **Public headers.** `no-store`, `noindex, nofollow` and `no-referrer` are sent on 200, 404 and 429. Images are served only if their sha is in the snapshot, with nosniff. A file is a `text/plain` attachment, and `Content-Disposition` is built safely.
- **Rendering.** Streamdown runs rehype-raw, then rehype-sanitize (default schema), then harden. The `img` override blocks every picture from inside the text, including raw HTML `<img>`, since the override applies to the HTML element. The `a` override allows only http(s) and sets `noreferrer`. The page fetches with `credentials: "omit"` and renders outside `App` (no `authFetch`, no token read).
- **Scripture.** Arabic is untouched by Satr. Transliteration and hadith references were unchanged in the probes, and the snapshot is stored with `ensure_ascii=False`.
- **Receipts.** `share`, `share_update` and `share_revoke` use keyed MACs of the ids, and no content or code.
- **Gates.** No assertions were removed. The only `noqa` added is BLE001 with a reason, plus one F401 in the test. No lint cap or ratchet file was changed. The tests call the public route with no credentials.

## Runs (tails)
- `pytest tests/test_sharing.py`: `23 passed in 19.72s`
- `pytest tests/test_api_reference.py tests/test_mahw.py tests/test_sakk.py tests/test_satr.py -n 4`: `110 passed in 15.93s`
- `ruff check` / `ruff format --check` / `mypy backend/sharing`: `All checks passed!` / `4 files already formatted` / `Success: no issues found in 3 source files`
- Probes `kprobe/test_probe.py`: `4 passed`. Leak probe: every forbidden string False. 404 probe: ALL SAME True. Erase probe: no leftover files, link 404. Stateless share: 201. Bad expiry: 422. No-login list: 401. Code in list: False. Code in other files: False.
- Satr probe: the preview capability was unchanged, `https://user:[redacted:url_password]@...`, and the Bukhari reference and transliteration were unchanged.

---

# Re-review of 4ff258d (branch head c901ce2; the main merge was not reviewed, as asked)

## VERDICT: ALLOW
Both earlier SHOULD-FIX items are fixed, and I verified each by probe. The fix brings one new SHOULD-FIX (over-masking of ordinary links, R1) and a few NOTEs. Nothing blocks the merge.

## Findings

**R1. SHOULD-FIX: ordinary third-party links that contain `/s/` or `/panel/` are broken.**
`backend/security/capability_links.py:26-34`: the page forms `/s/[A-Za-z0-9_-]{16,}` and `/panel/...{16,}` match on any host and at any depth. Probe, using `snapshot._text`:
- `https://example.com/s/introduction-to-islam` -> `.../s/[redacted:link_code]`
- `https://www.reddit.com/r/islam/s/AbCdEf1234567890xy` -> redacted
- `https://islamqa.info/en/s/prayer-times-in-ramadan` -> redacted
- `https://docs.example.org/panel/administration_guide` -> redacted

`_sources` and `_ahl` pass their URLs through `_text`, so a cited source's address on the public page becomes a dead link. The reader sees a source that does not open. It fails closed (no leak), but it alters citations.
Fix: match the page forms only as a relative path or as the first path segment, with exactly 22 characters (`token_urlsafe(16)`).
Test: a source URL `https://example.com/en/s/some-long-article-slug` must survive unchanged.

**R2. NOTE: obfuscated capability links still pass the mask.**
Probe: these forms leak the 96-hex capability or the code unchanged:
- mixed-case prefix (`/API/Workspaces/Preview/`)
- percent-encoded (`workspaces%2Fpreview`, `previe%77`)
- dot segment (`/api/./workspaces/preview/`)
- double slash
- backslashes
- the code wrapped in Markdown emphasis (`/preview/**<cap>**/`)
- a bare 96-hex capability with no prefix

The percent-encoded and dot-segment forms reach the real route: uvicorn decodes the path and browsers remove dot segments. A model echoing a tool result writes none of these by accident, so this is defence in depth only.

The following are all masked: relative paths, other hosts, schemes and ports, trailing path or query, Markdown links, autolinks, `<a href>`, code blocks, reference definitions, and `?next=/s/<code>`.

Quran, hadith and ordinary links without these segments are unchanged (Wikipedia, quran.com, `/s/about`, the 24:35 ayah, Bukhari 5031).

The route list is complete for this branch. I searched every unauthenticated route:
- the public webhooks require a signature, and the id is not the credential (`automation/triggers.py:231-246`);
- the OAuth callback carries a single-use `state` in the query and is finished only by the starting user;
- `/api/media/{sha}` is owner-only;
- no calendar feed or signed download route exists.

**R3. NOTE: a cut answer can end mid-word, including inside an ayah.**
`snapshot._fit` (snapshot.py `_fit`) cuts at a code point. Probe, a message share of a 2 MB answer: the response is 996,086 bytes, and the text ends with `ٱللَّهُ نُورُ ٱلسَّمَٰوَٰتِ و`, a partial Quranic word. The cut is marked: `cut: true`, and SnapshotView says "its end and its checks are not in this copy". Sources and Isnad are dropped with it, so the answer does not look falsely supported, and the page says the checks are missing. The JSON stays valid because it is built as a dict.
Better: cut at a paragraph or line boundary, and never inside a run of Arabic text.

**R4. NOTE: in a chat share, the cap drops older messages that would still fit.**
After a non-fitting message the loop stops, and every older message is counted as omitted. Probe: a small earlier question was omitted (omitted: 2). The suffix stays contiguous and the page says how many messages are missing, so this is acceptable.

**R5. NOTE: a revoke whose receipt fails turns the link off anyway.**
It answers 503 "The link is turned off, but its receipt could not be written." Probe: the link then answers 404 and no rows remain in either store. The coordinator asked for "stay as it was"; failing closed, as built, is the safer choice. Record it as a decision.

A further cosmetic point: every 503 carries `error.message: "The request is not valid"` from the existing envelope, beside the correct `detail.message`.

**R6. NOTE: limits on the picture budget.**
- It is in memory, keyed by (code digest, client address).
- With `--forwarded-allow-ips *` (pre-existing), a spoofed `X-Forwarded-For` gives each request a fresh client key.
- The 10,000-key LRU can be flushed the same way.

The budget does not widen access:
- Only the snapshot's own shas are served. Probe: an unshared sha through a live code gives 404.
- A wrong code gives 404 and costs the public bucket.
- The budget gives 429 after 2·shown+10 fetches. Probe: 6 of 15 fetches over the limit got 429.
- Cycling codes needs live codes, which an outsider cannot get.

## Checked and found sound
- **No live link without a receipt.** With `sakk.record` raising:
  - Create gives 503 with no code in the body, and both stores are back to the earlier link only (codes 1, rows 1). The new row exists between `store.create` and `store.revoke`, but its code has not left the server, so it cannot be reached.
  - Update gives 503, and neither the snapshot nor the expiry changes. The receipt is written before the change.
- **nginx.**
  - `nginx -t` passes for `nginx.conf`, `nginx-nossl.conf` and `frontend/nginx-spa.conf`. I used copies with local upstreams and a throwaway certificate.
  - I also ran the nossl config live against a stub upstream:
    - The access log shows `/s/[code]`, `/api/public/share/[code]/images/abc`, `/api/workspaces/preview/[code]/5173/x?y` and `/panel/[code]`.
    - `/s/` answers with X-Robots-Tag, `no-referrer`, `no-store`, X-Frame-Options DENY and the CSP.
  - The new `location /s/` repeats all six headers that `location /` sets, so none is lost to nginx's add_header rule.
  - It does not shadow `/api/`, `/ws/` or `/`.
  - The SPA's regex location applies only to `^/(s|panel)/<code>/?$`, before the asset regex.
  - The new log format drops the Referer field, which could carry a code.
- **Tests.**
  - The one changed assertion was made stronger: the header test now also requires the 429 response to carry the headers.
  - The mock adds `hidden: 0`.
  - Nothing else was removed or loosened, and no `noqa` was added. The old BLE001 suppression was removed.

## Runs (tails)
- `pytest tests/test_sharing.py` at head: `34 passed in 29.52s`. `ruff`: `All checks passed!` `mypy backend/sharing backend/security/capability_links.py`: `Success: no issues found in 4 source files`.
- `kprobe/test_probe2.py` (receipts, pictures): `2 passed`. Create 503 with stores (1, 1). Update 503, unchanged. Revoke 503, link 404, stores (0, 0). Wrong-code image 404. Unshared sha 404. Budget 429 after the limit.
- `kprobe/test_probe3.py` (cap): message share of 996,086 bytes, answer `cut: true`, sources dropped. Chat share: oversized older message omitted.
- Mask probe: 20 forms (results under R1 and R2). nginx `-t`: 3 configs ok. Live log probe: 4 paths masked.

---

# Last look: fb48e9b
## VERDICT: ALLOW

I probed an exported copy (`kprobe/tree2`, made with `git archive fb48e9b`) and never touched the worktree.

## Findings

**L1. SHOULD-FIX: Markdown emphasis markers that touch a code still let it through.**
`backend/security/capability_links.py:47` sets `_END = (?![A-Za-z0-9_-])`, and `_IN_PATH` (:65) includes `~`. So a code followed by `_` or `-`, or a route preceded by `~`, is not matched. The rendered page then shows the live code as plain text. Probe, using `snapshot._text`, with each case left unmasked:
- `_open /s/<code>_` (italic)
- `__/s/<code>__` (bold)
- `/s/**<code>**`
- `~~/s/<code>~~`
- `/s/<code>--that is it`
- `_/api/workspaces/preview/<96 hex>_` (the dev-server preview)

The raw string is not a working link (23+ characters), but a reader sees the code in it. Share and panel codes never reach the model. The preview capability does reach it (`coding_workspace.py:302`), but only an answer that italicises a URL leaks it this way.

Fix:
- after a full-length code, treat trailing `[_*~-]` runs as ending the code;
- skip `*` and `~` before a route the way quotes already are;
- for the hex capability, end on `(?![0-9a-f])`.

Test: the six strings above.

**L2. NOTE: forms that reach no live route are left as written.** Mixed case (`/S/<code>`), an upper-case preview capability, and the route inside a path (`a/s/<code>`) are all unmasked. The server's routes are case-sensitive and lower-case only, so none of these opens anything; they only show the characters.

**L3. NOTE: the paragraph rule has one gap in English hadith.** The rule holds for Arabic: an ayah is shown whole or not at all. An Arabic first paragraph that does not fit is dropped (text `''`, `cut: true`). Tables have no blank lines, so they stay whole. Two gaps remain:
- A hadith quoted in English only (no Arabic script) in a first paragraph that does not fit is still cut at a space. `snapshot.py`, `_fit`, branch `elif first and not _ARABIC.search(first)`.
- A code block with a blank line inside can be cut there, leaving an unclosed fence (probe: one fence). This is cosmetic, and the message is marked as cut.

## Checked and found sound
- **R1: ordinary links survive.** These are unchanged: `example.com/s/introduction-to-islam`, Reddit's `/r/islam/s/<22 chars>`, Wikipedia, quran.com, `1/2`, `and/or`, dates, the 24:35 ayah and "Bukhari 5031". A 22-character slug at the root of another host (`blog.example/s/aaaa…`) is masked. That is fail-closed and acceptable.
- **R2: live forms are masked.** Every form that reaches a live route was masked:
  - relative paths, absolute paths and another host
  - percent-encoding, including `%73`, `%2Fs`, `s%2F`, `%2Fpreview` and the first character of the code
  - `/./` and `//`
  - backslashes and HTML entities
  - a trailing `.` or `/`, a fragment, a query, `/images/x`
  - Markdown links, `<…>` autolinks, `<a href>`, code spans, table cells
  - `see:`, `x=`, quotes and brackets
  - a host without a scheme
  - a link nested inside another link's path, such as a web.archive.org address
- **Access log.** It now uses `logged()`, the earlier loose patterns (store.py:53).
- **R5 and `error_body`.**
  - `main.py:916-926` copies a dict detail's `message` into `error.message`. That message was already in the same body under `detail`, so nothing new reaches the client.
  - I read every dict-detail site: the 38 `"message":` lines in `backend/api/`, including main.py:4411, 7319, 8250, 10295 and 12777. None is new exposure. The existing ones carry Katib refusal text, a harness-profiles reason, or a run's failure message, all already sent before this change.
  - `qwen3.py` uses a `detail` key, not `message`, so it is unaffected.
  - A non-string `message` falls back to the generic sentence because of the `isinstance(said, str)` check, so the envelope cannot break.
- **Tests.** No line was removed from `tests/`; the change adds tests.

## Runs
- `MIZAN_DATA_DIR=kprobe/data-last pytest tests/test_sharing.py tests/test_api_reference.py tests/test_mahw.py -n 3` on tree2: `63 passed in 18.33s`. `ruff` on the touched modules: `All checks passed!`
- Mask probes: 49 strings. The leaks are listed under L1 and L2; everything else was masked, or left as written where it was ordinary text.
- Cut probes: `_fit` at budgets of 150, 260, 400 and 900 bytes, plus an Arabic-only message and a long English hadith.

## What would flip this to BLOCK
A probe in which a link that opens a live capability as written, or a working link once its percent-escapes, entities and dot segments are read as a browser and the server read them, appears in the public view unmasked. None was found. L1 shows the code only as text beside Markdown emphasis.

---

# Check of 035f8c6
## VERDICT: ALLOW

I probed an exported copy (`kprobe/tree3`, made with `git archive 035f8c6`) and never touched the worktree.

## Findings

**C1. SHOULD-FIX, best in this PR: the new hadith-book matcher backtracks quadratically.**
`backend/sharing/snapshot.py`, `_books()`, builds `(?:weak)\s*(?:no\.?|#|:)?\s*\d` for Muslim and Malik. Two `\s*` around an optional group make a run of spaces after "Muslim" or "Malik" with no digit cost O(n²). CPython's `re` holds the GIL while it matches, and production runs one uvicorn worker.

Measured with `_scripture`:

| Spaces after "Muslim" | Time |
|---|---|
| 16,000 | 1.05 s |
| 32,000 | 4.43 s |
| 32,000, mixed spaces and tabs | 4.07 s |

`_fit` on "Muslim" + 32k spaces + 2 MB of words took 4.93 s, against 1.02 s for plain words. Extrapolated, a run of about 1 MB would hold the whole server for over an hour.

It is reached only when a single first paragraph is larger than its budget:
- about 996 KB for an answer;
- about 249 KB for the question of a message share.

User-typed text cannot get there: chat and task content are capped at 50,000 characters (`main.py:1038`, `:1046`, `:1126`). I found no path that stores an assistant message that large: Tadbir keeps the last 4,000 characters of program output (`engine.py:2533`), and model output is token-bounded. That is why this is not a BLOCK.

Fix: `\s{0,3}(?:no\.?|#|:)?\s{0,3}\d`, or run `_scripture` on a bounded window.
Test: `_scripture("Muslim" + " " * 100_000 + "x")` finishes in well under a second.

**C2. NOTE: invisible characters inside a code defeat the mask.**
A zero-width space (U+200B) or soft hyphen (U+00AD) inside a code leaves it unmasked: `/s/LffipIQ3e​yfUJX4VI514hQ`. The rendered page shows the whole code, and the reader can retype it. A model does not insert these by accident.
Fix: strip `­​-‍⁠﻿` before matching.

**C3. NOTE: the scripture test misses unattributed translations.**
Each of these returns False from `_scripture`:
- the translation "Allah is the Light of the heavens and the earth."
- the Hindi "अल्लाह आकाशों और धरती का प्रकाश है"
- "Sahih International: Indeed, Allah is with the patient."
- "Abu Hurairah reported:"
- the unattributed hadith text "Actions are judged by intentions…" and "The strong man is not…"

In production `_quoted_at` covers translated ayat at the cut: Iqtibas is on by default (`iqtibas.py:48`) and reads Fihris's Saheeh, Jalandhry and Hindi editions. Hadith translations without a book name or attribution are not covered. Sidq does not treat such text as a cited hadith either (it needs a book), so the gap matters little. It applies only to a single first paragraph over about 750 KB.

## Checked and found sound
- **L1 is fixed.**
  - Every capability code the server issues has the matched shape:
    - share codes, `store.py:175`, `token_urlsafe(16)`;
    - panel invites, `imtihan/quwa.py:373`, `token_urlsafe(16)`;
    - previews, `session_client.capability`, 96 lowercase hex.
  - 20,000 sampled `token_urlsafe(16)` values all fit `[A-Za-z0-9_-]{21}[AQgw]`. No other path-capability route exists (checked in the previous round).
  - Masked in the probe:
    - all six forms that leaked in the previous round;
    - nested emphasis: `***…***`, `_**…**_`, `/s/**_…_**`;
    - a code followed by `_`, `-`, `.` or `)`;
    - a table cell, a link title, link text;
    - a zero-width space after the code or before it (the second is caught by Satr);
    - percent-encoding or HTML entities combined with emphasis;
    - an emphasised host without a scheme;
    - a preview capability followed by `_` or wrapped in `**`;
    - `~~…/panel/…~~`, `_…/api/public/share/…/images/x_`.
  - Ordinary text is unchanged (`example.com/s/<slug>`, Reddit `/r/…/s/…`, `my_var/s_file and a_b/c_d`).
- **No bad backtracking in the mask.** 15 hostile 2 MB shapes each ran in 0.01–0.65 s:
  - `/`×N, `a/`, `a.b/`, `/s/`+`_`×2M
  - `//a?`, `./`, `../`, `~/`, `_x.y/`
  - `%2F`, `&#47;`
  - chains of routes and preview links
- **R3 and fences.**
  - A fenced block with blank lines inside stays one paragraph (`_blocks`).
  - A first paragraph cut at a space has its open fence closed (`_at_space`).
  - In the probes no output was left with an open fence: a fence after the intro, a huge first block, four-tick fences with three-tick fences inside, `~~~` fences, an indented fence in a list, at budgets of 200, 700 and 1,500 bytes.
  - Tables have no blank lines, so they stay whole.
  - Arabic script, `(24:35)` or a book name keep a paragraph whole or out.
- **Timing of `_fit` on 2 MB:**

| Input | Time |
|---|---|
| plain words | 1.02 s |
| fence lines | 1.28 s |
| fences with blank lines | 1.11 s |
| `~~~` fences | 1.10 s |
| a cited ayah | 0.19 s |

  The C1 shape is the only one that grows.
- **Tests.** No line was removed from `tests/` in fb48e9b..035f8c6.

## Runs
- `MIZAN_DATA_DIR=kprobe/data-035 pytest tests/test_sharing.py tests/test_api_reference.py tests/test_mahw.py -n 3` on tree3: `83 passed in 24.21s`. `ruff`: `All checks passed!` `mypy`: `Success: no issues found in 4 source files`.
- Mask probe: 31 forms. Timing: 15 shapes for `mask`, 6 for `_fit`, 4 sizes for `_scripture`. Fence probe: 5 texts × 3 budgets.

## What would flip this to BLOCK
Any path by which a signed-in person can store a message whose first paragraph is about 750 KB or more with a long whitespace run after "Muslim" or "Malik" makes C1 a server-wide freeze. Examples: an answer that saves tool or page output verbatim, a model that streams whitespace, an import route. Fixing C1 removes the question.

---

# Check of adcf725
## VERDICT: ALLOW

I probed an exported copy (`kprobe/tree4`, made with `git archive adcf725`) and never touched the worktree.

## Findings

**A1. NOTE: the invisible-character list misses some characters that render as nothing.**
`backend/security/capability_links.py:82`. These, each placed inside a code, leave it unmasked while the page still shows the whole code:
- U+034F combining grapheme joiner
- variation selectors U+FE00–FE0F (VS1, VS16 probed)
- U+180E and the Mongolian selectors U+180B–180F
- U+061C Arabic letter mark
- U+17B4/17B5
- U+FFF9–FFFB

Copying the shown text does not open the link: the browser percent-encodes the character and the server sees a different path. The code can still be read and retyped, as with ZWSP, and a model does not insert these by accident.
Fix: match against Unicode's Default_Ignorable_Code_Point set (or category Cf plus U+034F and the variation selectors) instead of a hand list.
Test: each of the characters above inside a code.

**A2. NOTE: look-alikes stay as written.** Full-width letters and digits (`／s／` with an ASCII code, or `/s/ＢＢＯ…`) and a combining accent on a code character (`Ó`) are not masked. Neither the browser nor the server folds a URL path, so none of these opens a link; a reader could only retype it by eye.

## C1 fixed: every pattern is linear
`snapshot.py:340` collapses each whitespace run to one space (`_SPACES`) before any search. Every whitespace quantifier before a required character is now bounded (`_NUMBERED` :344, `_AYAH_CITED` :343, `\s{1,3}` in `_LATIN_WORDS`). The book names are folded into three passes (`_readers` :438).

Each input was 1 MB, timed one at a time:
- **`_scripture`**, all 0.00–0.41 s:
  - "Muslim" or "malik" followed by spaces, tabs, NBSP, ZWSP or ` #` runs (the previous worst: about 4 s at 32 KB);
  - `bukh`+`a`×1M, `nas`+`a`×1M, `muwatt`+`a`×1M, `jami`+`q`×1M;
  - repeated `an `, `al `, `abu `, `ibne `, `sahih `, `allah `, `muslim `, `wali `, `dehla `;
  - `(`×1M, `( q. `, `[1:`;
  - Hindi `मुस्लिम` repeated, and followed by spaces; `इब्ने`+spaces.
- **`mask`**, all 0.01–0.30 s: `/s/`+`_`×1M, `/s/`+ZWSP×1M, `ZWSP/` repeated, many routes holding ZWSP, tag characters, `_~` runs, `a/`, `a.b/`.
- **`_fit`**: words + "Muslim" + 1M spaces 0.17 s; `w`+ZWSP×1M 0.67 s.

## C2 fixed for the listed characters
- Each of U+00AD, U+200B–U+200F, U+2060–U+2064, U+FEFF, U+202E, U+2066 and the tag U+E0041 was placed at every position 0–22 of a code (345 cases). There were zero leaks.
- Also masked:
  - a run of 5 ZWSP;
  - ZWSP+ZWNJ between route and code;
  - ZWSP inside the route;
  - emphasis with ZWSP;
  - ZWSP percent-encoded (`%E2%80%8B`) or as an entity (`&#8203;`);
  - a soft hyphen percent-encoded inside emphasis;
  - U+2060 inside a preview capability.
- The masked span is placed correctly in the original text (`_written` :184). Persian and Arabic text with ZWNJ or ZWJ, and a Persian Wikipedia URL with ZWNJ, stayed exactly as written. ZWNJ just before or after a masked link was kept.

## Tests
One line in `tests/` changed and none was loosened (035f8c6..adcf725). The changed line is the Arabic character class in `test_a_cut_answer_ends_at_a_paragraph_and_never_inside_an_ayah`: the same ranges, rewritten from literal characters to `\u` escapes, so the assertion is equivalent.

## Runs
- `MIZAN_DATA_DIR=kprobe/data-adc pytest tests/test_sharing.py tests/test_api_reference.py tests/test_mahw.py -n 3` on tree4: `109 passed in 16.13s`. `ruff`: `All checks passed!` `mypy`: `Success: no issues found in 4 source files`.
- Timing: 24 inputs for `_scripture`, 8 for `mask`, 2 for `_fit`, each 1 MB. Invisible-character probe: 15 characters × 23 positions, plus 13 other invisible or look-alike characters, 8 combined forms, full-width forms and Arabic with joiners.

## What would flip this to BLOCK
Either of these:
- a 1 MB input that takes `_scripture`, `mask` or `_fit` more than a few seconds;
- a code shown unmasked that opens a live capability when its shown text is copied into a browser.

None was found. The A1 characters leave the code visible, but copying them does not open the link.

---

# Last look at d148d54
## VERDICT: BLOCK

**D1. BLOCK: "Share this answer" fails for every real answer.**
- **Client side.** The app identifies an answer by the stream's id:
  - `chat_complete` sends `data.message_id` (`frontend/src/features/chat/ChatProvider.tsx:775`);
  - history maps `metadata.message_id` (`frontend/src/utils/chatFailure.ts:58`).
  The backend saves that id only in metadata (`backend/api/main.py`, `save_assistant(…, {"message_id": message_id, …})` near :3590). The row gets its own uuid (`backend/memory/dhikr.py:1440`).
- **Server side.** `backend/sharing/snapshot.py:589` (`build_message`) matches only `message.get("id")`. Writing's from-chat accepts both ids (`backend/writing/chat.py:53-54`).
- **Probe** (`kprobe/p5/test_msgid.py` on a `git archive d148d54` export), `POST /api/shares/preview`:
  - with the client's id: **404 "No answer with that id in this chat"**;
  - with the row id: 200;
  - Writing from-chat with the client's id: 200.
- **Why the tests pass anyway.** The e2e mock matches `m.metadata?.message_id` (`frontend/e2e/mock-server.mjs`, `shareSnapshot`). The Vitest specs stub the dialog. So the e2e test passes against behaviour the backend does not have.
- **Fix.** In `build_message`, match `id` or `metadata.message_id`, as `writing/chat.py` does. Add a backend test that shares an answer by its `metadata.message_id`.

## Other points (NOTE)
- **The dialog is preview-first.** Both entry points only set a target. `ShareDialog` loads the preview, keeps Create disabled until it has loaded, and shows the server's error words with Try again.
- **Share chat is off in a new chat.** It is `disabled={!hasChat}` (`ChatHeader.tsx`).
- **The answer action is hidden in three cases:** while streaming, on the person's own messages, and on answers with no id (`ChatThread.tsx` `onShare` condition; `ChatMessage.tsx` `msg.messageId`).
- **Another chat's message cannot be shared.** The server takes the chat id from the open chat and looks for the message only inside it.
- **Stateless chats.** The server allows sharing them (noted in an earlier round), so there are no refusal words to show there.
- **A failed chunk load gives no local error state.** `features/share/LazyShareDialog.tsx` has no error boundary, so a failed load throws to the route's `RouteError` (the whole chat view). The stale-build handler reloads at most once a minute, so the button is not dead, but a local boundary with retry would be kinder.
- **Focus return is unverified.** No browser was run (the e2e lock was held). The answer action returns focus to its own button. For Share chat, opened from a menu item that unmounts, check that focus lands back on the "Chat options" trigger.
- **Labels.** "Share this answer" (IconAction label) and "Share chat" (menu item text), both keyboard reachable as a button and a menu item.
- **Tests.**
  - The specs check that the right target is passed (`{chatId}`; `{chatId, messageId: "msg-7"}`), the disabled state in a new chat, and that the action is hidden while streaming, on unsaved answers and on the person's own messages.
  - That preview comes before create is covered by ShareDialog's own spec.
  - None of them caught D1, because none crosses the real API.
- **Merge 0f8bf1f.** It resolved sensibly:
  - the 8 share routes are intact in `main.py`;
  - `tests/test_api_reference.py` passes;
  - D-0160 to D-0176 are present once each, with no duplicate numbers.

## Runs
- `MIZAN_DATA_DIR=kprobe/data-d148 pytest kprobe/p5/test_msgid.py`: 404 / 200 / 200, as above.
- `MIZAN_DATA_DIR=kprobe/data-d148b pytest tests/test_sharing.py tests/test_api_reference.py -n 2` on the export: `96 passed`.

## What flips it to ALLOW
`build_message` (and so preview, create and refresh) finds an answer by its `metadata.message_id`, with a backend test sending that id. Also align the e2e mock with whichever rule the backend uses.

---

# Last look at b591748
## VERDICT: ALLOW

## D1 fixed: probed through the real routes
`backend/sharing/snapshot.py:588` (`build_message`) first matches the row's own id, then `_stream_id` (:299). Both lookups run only over this chat's messages, and only over answers.

Probe (`kprobe/p6/test_d1.py` on a `git archive b591748` export):

| Case | Result |
|---|---|
| Preview by the app's stream id | 200, `[Q1, A1-answer]` |
| Create | 201 |
| Public view | 200 |
| Refresh after a new turn | 200, still `[Q1, A1-answer]` |
| Another person's stream id in my chat | 404 |
| Another person's chat | 404 |
| My other chat's stream id | 404 |
| A user message's `metadata.message_id` | 404 |
| A user row id | 404 |
| Numeric `metadata.message_id` sent as "12345" | 404 (`_stream_id` takes strings only) |
| Mahw erase of a link made by stream id | `shared links: 1`, then public 404 |
| Turn-off | 200, then public 404 |

## Findings (NOTE)
- **N1. A shared stream id picks the first answer.** When two answers of one chat carry the same stream id, `next(...)` picks the earliest. Probe: `FIRST-partial` (status error) was shared, not `SECOND-final`, and nothing tells the person which one. The server saves one assistant row per request (`persisted` guard, `main.py:3300-3341`), so this does not happen in normal use. Prefer the last match, or the one with `status: complete`.
- **N2. Try again (`frontend/src/features/share/LazyShareDialog.tsx`).**
  - The failure dialog is titled ("The share window did not load"), and Close and Try again are ordinary buttons.
  - Each try builds a new `lazy()` under a new `key`. A second failure shows the same dialog again; nothing retries on its own.
  - `reloadIfStale` is limited to one reload a minute.
  - A second consecutive failure is not tested; it holds by construction.

## Tests
- **The mock follows the backend rule.** `frontend/e2e/mock-server.mjs` `shareSnapshot` matches the row id first, then `metadata.message_id`. The e2e now reloads, so the answer is read back from history, and checks that focus returns to the opener for both entry points (not run here: the e2e lock was held).
- **The answer action's spec kills a row-id mutant.** I changed my copy of `ChatMessage.tsx` to call `onShare(String(msg.id))`. Both `ShareAnswer.spec.tsx` ("sends the id the app knows it by…") and `ChatMessage.spec.tsx` ("share that answer by its saved message id") failed. With the original restored, they pass.
- **Nothing loosened.** The 3 removed e2e lines were rewritten into stronger checks (`toBeFocused`, a second open with Escape). No backend assertion was removed.

## Runs
- `MIZAN_DATA_DIR=kprobe/data-b59 pytest kprobe/p6/test_d1.py`: results in the table above.
- `MIZAN_DATA_DIR=kprobe/data-b59t pytest tests/test_sharing.py tests/test_mahw.py -n 2` on tree6: `110 passed`.
- Vitest, with caches off and node_modules linked read-only: ShareAnswer, LazyShareDialog, ChatThread and ChatMessage specs, `7 passed`. The mutant run gave `2 failed | 2 passed`.

## What would flip this to BLOCK
Either of these:
- a stream id that opens an answer outside the caller's own chat;
- an e2e run in which focus does not return to the opener, or the answer read back from history is not shared.
