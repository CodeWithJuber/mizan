# Review P3: 03945d5, f56e92d, 97e5bd3 (worktree /home/user/wt/mizan-phone, tip 97e5bd3)
## VERDICT: ALLOW (one should-fix note, pre-existing, not a regression)
Probe scripts: scratchpad/p3/{probe,p2,p3,time,time2}.py. Old trees for diffing: p3/t-03945d5 (before the fix), p3/t-c608865.

## 1. 03945d5 (backend/phone/inbound.py:215-222, _LATER)
Change: `_LATER` = non-ASCII letter | any BMP Mn/Mc/Me (`_MARKS`, built at inbound.py:174-188) | U+200C/U+200D. It is used in `_ASCII_NAME_BEFORE_LETTER` (inbound.py:220) and `_name_before_letters` (inbound.py:270-280).
Probes, `without_links` on HEAD:
- Every Mn/Mc/Me/Cf code point (2,620, BMP and astral) placed after `evil.com`, `evil.中国`, `evil.कॉम`, in the shapes `see H<c> now`, `H<c>` and `see H<c>/path now`: 0 leaks. The name is replaced and the mark kept.
- Variation selectors FE00-FE0F and E0100-E01EF, tag characters E0000-E007F, and astral marks (U+1D167, U+11300, U+1F3FB): removed. U+FE0F and U+034F were leaks at 03945d5^ and are fixed.
- Fullwidth stops `evil。com`, `evil．com`, `evil｡com`, `ｅｖｉｌ．ｃｏｍ`: removed.
- `http://evil.com<U+0301>`, `http://evil.com<ZWSP>`, `HTTPS://EVIL.COM<ZWJ>`: removed.
- IDN hosts (`.中国`, `.कॉम`, `.москва`) with marks or joiners after them, and `evil.xn--p1ai<U+0301>`: removed.
- Percent-encoding (`evil%2ecom`) is left as text. It is not a host to a linkifier.
- `site.café` becomes `<L>é`. This is the known over-removal from the earlier report, and the mangling is the intent (`site.caf` is not a TLD). Nothing new.
- Bare `xn--p1ai<U+0301> x` is left. It has no dot, so it is not a link.
Timing, `without_links` called directly, bypassing the 8,192-char cap (inbound.py:39). 250 KB vs 1 MB, 4x length:
| shape | 250 KB | 1 MB | ratio |
|---|---|---|---|
| `a.` | 0.64 s | 2.62 s | 4.1 |
| `a。` | 0.65 | 2.64 | 4.0 |
| `a.` + U+0301 | 0.60 | 2.40 | 4.0 |
| `a.` + U+0301 chain `a.́.́` | 0.71 | 2.82 | 4.0 |
| `evil.com`+U+0301+space | 0.20 | 0.79 | 3.9 |
| `x.com`+ZWJ | 0.23 | 1.02 | 4.4 |
| `a.co`+tag char | 0.26 | 1.00 | 3.9 |
| `1.` | 0.55 | 2.49 | 4.5 |
| `日本語。a。` | 0.60 | 2.30 | 3.8 |
| `a.b@` | 0.37 | 1.49 | 4.1 |
| `[a](` | 0.06 | 0.23 | 4.1 |
Every ratio is 3.4-4.5 for a 4x input, so the scan is linear. The worst case is about 2.8 s per 1 MB, and replies are capped at 8,192 characters before the scan (`reply_text`).
Regression test `test_a_host_directly_followed_by_a_mark_or_a_joiner_loses_its_link` (tests/test_phone_inbound.py, ~line 626): 5 marks x 4 hosts, both a sentence and a bare host. It fails on 03945d5^ (U+FE0F and U+034F leaked in my run of that tree) and passes at HEAD.
Finding (should-fix, pre-existing, same output on c608865, 03945d5^ and HEAD, so not caused by this commit): a format character INSIDE a host is not handled. Examples: `evil<U+00AD>.com`, `evil<U+200B>.com`, `evil<U+200D>.com`, `evil<U+2060>.com`, `evil<U+FEFF>.com`, `evil.<U+00AD>com`, `evil.<Cf>com` and tag-char variants (1,282 Cf code points before the dot). All stay verbatim and keep their link. Combining marks inside the host are removed. UTS 46 ignores U+00AD, U+2060, U+FEFF and ZWSP, so a linkifier that normalises could link `evil.com`. Whether iOS or Android does is unconfirmed. This is outside the spec's wording ("a host followed by ..."), so it does not block. Fix: treat Cf characters like `_MARKS` inside `_LABEL_CHAR` and `_LABEL`, or strip them in `_as_read`.

## 2. f56e92d (drop check_links)
- Main's decision D-0262 supersedes D-0260: `git grep D-0262 3376c17 -- .forge/decisions.md` gives line 190, "Sidq never resolves or requests an address taken from an answer, in any run or mode, and no setting brings it back". It came in with a459bfd (fix(security): never open links from answers). Evidence: `3376c17:backend/tadbir/sidq.py:54-60` defines `gate(text, ledger=None, *, language="en", max_citation=0)`, with no `check_links`.
- The call site is `backend/agents/base.py:2878-2882`. The commit deleted only the `check_links=not _unproven()` argument and its comment. `_unproven` is still used at base.py:2949 and :5627.
- Test change (tests/test_phone_unproven.py): the web-chat test now asserts the link stays in the result and `network == {"lookups": [], "requests": []}`. This matches D-0262, the stronger rule. It does not hide a regression. The sibling test `test_in_hybrid_mode_sidq_opens_no_link_in_the_answer_to_a_text` is unchanged and asserts the same empty network.
- `git grep "check_links=" HEAD` shows no caller passes it. The other `check_links` hits are the unrelated Tadbir recipe step (`engine.py:2364`, `express.py:419`). All other `sidq.gate(` callers (capability.py:226, writing/assist.py:97, tests) use no keyword it lacks.
- D-0210 and docs/phone.md say Sidq opens no link, consistent with main.

## 3. 97e5bd3 (merge of main 3376c17)
- `.forge/decisions.md`: no conflict markers. Each of D-0202..D-0214 and D-0249..D-0252 appears exactly once (loop result: all 1). The D- line sets of main (3376c17) and of the branch before the merge (f56e92d) are both fully present verbatim in HEAD (`comm` of both = empty). No duplicate D-numbers (204 unique).
- CHANGELOG.md: one added Phone bullet under [Unreleased] -> Added. It matches the code: Sidq opens none of its links, and a name followed by a mark or joiner loses its link. No markers. (This repo's CHANGELOG practice on main also puts entries in [Unreleased]; CLAUDE.md's changelog.d rule is not followed on main either, so I do not count it against this branch.)
- API reference: `scripts/api_reference.py` rewrote docs/api-reference.md and docs/openapi.json to "478 routes in 79 areas" and `git status` stayed clean, so they are in sync. `tests/test_api_reference.py` (compares `api_reference.routes(main)` to the `| METHOD | `path`` rows) passed. Main had 463, the branch adds 15. openapi path-method count is 469 vs main's 454, the same +15. CLAUDE.md counts say 478 and ~14.1k lines, matching.
- backend/memory/mahw.py: the branch's three phone places (`_owner_places`) and `phone_store.forget_chat` in `_erase_chat_rows` sit beside main's `_forget_connector_switches`. Both are kept; `removed["connector switches"]` and the phone keys do not clash.
- backend/api/main.py: it merged without markers; ruff and mypy are clean.
- Outdated-signature check: functions changed in bf67abd..3376c17 in agents/base.py, mahw.py, connectors/tools.py and providers.py are additions (`model_family`, `model_route`, `key_provider`, `_forget_connector_switches`, a `create_provider` refactor) or sidq. Phone code imports only `connectors.secrets` (`seal`/`unseal`, unchanged). The only dead call was `check_links`, already fixed in f56e92d.

## Gates
- `ruff check` + `ruff format --check` on the 29 .py files changed since 3376c17: All checks passed, 29 files already formatted.
- `PYTHONPATH=backend:. mypy backend/ --ignore-missing-imports`: Success: no issues found in 394 source files.
- pytest under the lock, fresh MIZAN_DATA_DIR: tests/test_phone_{call,inbound,link,sms,twilio,unproven}.py + test_sidq.py + test_sidq_links.py + test_api_reference.py: **472 passed in 60.48 s**.

## Would flip to BLOCK
A phone-confirmed case that `evil<U+00AD>.com` or `evil<ZWSP>.com` is clickable, or a spec reading that covers format characters inside a host.
