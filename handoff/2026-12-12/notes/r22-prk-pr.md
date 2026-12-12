## What and why

A person can now show someone a chat or an answer without giving them an account. Until now the only way was a screenshot or copy and paste, which loses the sources and the checks that make an answer worth trusting.

- **Make a link.** From a chat's menu (**Share chat**), from a saved answer (**Share this answer**), or from Library → Shared links. The dialog shows exactly what the link will show before the link exists. The person chooses 1, 7 or 30 days, or no end date, and copies the link, which is shown once.
- **What the other person sees.** `/s/<code>` opens with no account, outside the app: the title, "Shared snapshot taken on <date>", the messages, and under each answer what MIZAN did and checked (steps in plain words, sources, Isnad grades, Sidq corrections, what the sources said). Light and dark, phone first, right to left where the text is. It says the answer was written with AI and may contain mistakes.
- **Stay in control.** Library → Shared links lists each link with its views and its end date, with **Update snapshot**, **New expiry** and **Turn off**. A link that is turned off stops opening at once and its copy is deleted.
- **A file too.** Through the API, a chat's file can be shared as a download (always an attachment, text as plain text).
- **Erased with its chat.** Deleting a chat turns off every link made from it, and Mahw's search covers the copies that remain.

### What keeps it safe
- The copy is built field by field from an allow-list, so a new stored field is never shared by default. It never holds tool parameters or results, prompts, hidden reasoning, recalled memories, connector names, approval fingerprints or another chat's words. Satr covers every string.
- MIZAN's own private links inside an answer (a preview link, another share link, a panel invite) are masked in the copy, also when written with invisible characters, emphasis marks or percent-encoding. Ordinary links are left alone.
- Quran and hadith text is kept exactly as stored and is never cut in the middle; no model reads or rewrites a copy.
- The code is 128 bits, shown once, and kept only as a SHA-256 digest. Unknown, expired and turned-off codes give the same 404. Every public answer is `noindex`, `no-referrer` and `no-store`; the access logs (uvicorn's and the repository's nginx configs) mask the code.
- A link never goes live without its Sakk receipt: if the receipt cannot be written, the link is removed and the person is told.
- The public page loads no picture from an address inside the text, opens only http(s) links with no referrer, and reads no account state.
- Public routes are rate-limited per address, pictures in a bucket of their own; a person may hold 200 links.

### Known limits
- A shared copy is frozen: erasing a watcher's notices later does not change a copy made earlier. Deleting the chat removes it.
- Account deletion does not yet erase a person's links; `erase_owner` is here and tested, and the call lands with the account screens.
- A server whose nginx config differs from the repository's needs the same three log lines to mask codes.
- Characters outside the listed invisible ones (variation selectors and a few others) inside a code are shown as written; such a string does not open a link when copied.

## How it was checked

**Independent review, seven passes** (a review agent that saw only the diff, the spec and the test results):
1. `10168ad`: ALLOW with two should-fix items (private links in an answer's text were shared as written; a link could go live with no receipt). Fixed test-first in `4ff258d`.
2. `4ff258d`: ALLOW. The fix masked ordinary third-party links whose path held `/s/` or `/panel/`. Fixed in `fb48e9b`: only MIZAN's own private links are masked, and a long answer is cut at a paragraph.
3. `fb48e9b`: ALLOW. Emphasis marks touching a code let it through; fixed in `035f8c6`, which also never cuts scripture or a code block.
4. `035f8c6`: ALLOW with two items: a new matcher that backtracked on long input, and invisible characters inside a code. Fixed in `adcf725`.
5. `adcf725`: ALLOW. The reviewer timed 34 hostile 1 MB inputs (0.00 to 0.67 s) and ran 345 invisible-character cases (none leaked).
6. `d148d54` (the two entry points in the chat): BLOCK. "Share this answer" failed on every real answer, because the app sends the stream's id and the server matched only the saved row's id; the browser test passed because the mock server was more lenient than the real one. Fixed test-first in `b591748`: the server finds the answer by the id the app sends, and the mock server now follows the real rule.
7. `b591748`: ALLOW.

`d69e5c9` changes the browser tests only: the share tests get a chat of their own in the mock server, because another spec wrote to the chat they shared. That commit was checked by the lead, not by the reviewer; every assertion is kept, with only the chat's text changed.

**Checks on the final tree:**
- `forge verify --base` main (`bb1eb5f`, with today's dependency updates merged in): PASS. Every suite passes: the full `pytest -q`, the frontend's `npm test`, the VS Code extension's.
- Playwright, every spec, desktop and phone, with axe: 153 passed, 17 skipped (specs that skip one project or need `SCREENSHOTS=1`).
- `PYTHONPATH=backend:. mypy backend/`: no issues in 379 files.
- `forge precommit` passed on every commit; the secret scan over the branch finds 0.

## Checklist

- [x] The tests, lint and typecheck pass locally (`make check`; `cd frontend && npm run typecheck && npm run lint && npm test` for frontend changes).
- [x] A change in behaviour updates its document under `docs/` (and `docs/diagrams/` for an architecture change). New: `docs/sharing.md`; updated: `docs/mahw.md`, `docs/sakk.md`, `docs/api-testing.md`.
- [x] No secrets, personal data, private links or data whose licence forbids redistribution. Test codes are built at run time.
- [x] New third-party code or data is listed with its licence (`NOTICE`, `REUSE.toml`, the data directory's `LICENSES.md`). None is added.
- [x] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which. Claude Code wrote this change; an independent review agent reviewed the diff in several passes.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
