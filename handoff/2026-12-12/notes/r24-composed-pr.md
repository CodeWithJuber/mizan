## What and why

The owner's decision of 11 Dec 2026 (D-0264): once a run has read outside text, MIZAN opens without asking only an address it was given word for word, by the person in this chat or in a tool result of this chat. An address the model put together itself asks the person first: it asks in every mode, is held when unattended, and is refused when no one can approve.

**Why.** A page, file or email with a planted instruction can have the model build an address like `https://collect.example/c?d=<your notes>`, and opening it carries the person's data to whoever receives it. Amanah already holds a change after an injection finding. This closes the quieter case where nothing reads as an injection but the address was still put together after outside words were in the context. Before any outside text is read, nothing changes. `MIZAN_COMPOSED_ADDRESS` = `ask` (default) | `off` (exactly the old behaviour).

**What it covers** (`backend/security/composed.py`, `docs/amanah.md`, Composed addresses):
- **Calls.** Every built-in tool that requests an address (`ADDRESS_TOOLS`: the web tools, browsing, webhooks, cloud calls, Shahid steps).
  - `check_email` and the SSH tools are judged by their host.
  - Command lines and code count as calls with addresses: `bash`, `workspace_run`, `workspace_sandbox`, `git_operation`, `python_exec`, `ssh_exec`.
  - A test scans every tool schema so a new tool with an address parameter cannot be left out.
- **When a run counts as clean (fail-closed).** A run counts as free of outside text only when its context holds nothing but MIZAN's own instructions and the words the person typed. Each way outside text can come in has its own test: tool results, earlier answers, pasted text, summaries, images, attached documents, recalled memory, stored sentences, skills, hand-offs, the saved plan, preferences, lessons, the persona, project instructions, connector descriptions and other context.
- **Given word for word.**
  - Normalised only for scheme and host case, IDN/punycode, the default port, a trailing dot and an empty path. Everything else must match byte for byte, and a prefix does not count.
  - An address the model wrote earlier in the run is never "given back" by a result that echoes it.
  - Reading is linear in the text's length and bounded.
- **The host shell after outside text (administrators).** It fails closed. Only plainly local reads run unasked, and only from an allowlist read by a getopt-style grammar per program:
  - options are read letter by letter, long options by exact name, and `--` ends options;
  - any brace asks;
  - `curl`/`wget` take exactly one literal `http(s)` address;
  - writes, redirections other than `/dev/null` and `2>&1`, environment assignments and newlines ask.
  - `python_exec` always asks an administrator in a tainted run.
- **The card.**
  - "MIZAN wants to open an address it put together itself", with the address and host.
  - Allow once, Deny, or allow the site for this chat (a site grant shown with the Always chips). A card that only carries data offers no Always, and the server refuses one too.
- **Receipts.** Sakk `composed_address` and `site_grant` receipts carry digests only.
- **Web composer.** It records which spans of a message were pasted (`pasted` on the chat request), so pasted text counts as outside text even when it reads like the person's own.

## Merges and the integration done at merge time

Main was merged in at `3ab0a47` (connectors, long tasks, phone). Two changes were needed where the branches meet, each test first:
- **Attached documents.** A document attached to the message (Qira'ah, from long tasks) is now outside text for this rule, as an image is. `test_a_document_attached_to_the_message_counts_as_outside_text` fails without it.
- **Unproven texts.** A text no one proved came from the owner (phone, D-0205) holds every tool. Its reason now leads the card before the composed address it also wrote. `test_phone_unproven`'s forged-text case failed on the merge until then.
- Also: the approval context keeps both `pasted` and `unproven`, a card keeps both `composed` and `always_asks`, and the API reference is regenerated (479 routes). D-0293.

## Review history

Eight independent reviews:
1. **BLOCK:** quadratic address scan, and several exits left unasked.
2. **BLOCK:** echo laundering, unmarked paste, the summary, data bodies, redirect hops.
3. **ALLOW with two should-fix items:** the host shell for a command the reader cannot read in full; the read budget.
4. **BLOCK.**
5. **BLOCK.**
6. **BLOCK:** these three rounds were flag tricks in the host shell (digit stripping hid `--output`, `curl -sXPOST`, `-H@file`, `git branch x`). Each was fixed in turn: an allowlist, then per-program options and writes, then a getopt grammar.
7. **BLOCK:** brace expansion (`-{s,X}`), and a second address to `curl`.
8. **ALLOW:** about 100 bypass probes found nothing.

Each finding became a regression test that failed first, and the attacker-form property tests generate quoting, braces, globs, `$'…'`, `--` positionals and second URLs.

## Known limits (written in `docs/amanah.md`)

- **Accepted by the owner (D-0290):**
  - data placed in a literal `curl -H`/`-A` value, or in a query string to an address the person gave;
  - a separate `cat secret` step followed by a `curl` step.
- **Redirects.** `wget --spider` follows redirects by default (the same class).
- **A page offering many addresses.** It can offer many addresses word for word, and the model's choice among them carries a few bits.
- **Data that goes where the person sent it:**
  - search queries go to the search provider;
  - connectors send data to the service the person connected;
  - sandbox code reaches the egress allowlist.
- **Braces.** Any brace in a host-shell command now asks, which also asks for reads such as `git log --format='{%h}'` or `grep -E 'a{2}'`.
- **Property test count.** About 120 of the stated 1,760 attacker cases are generated but not asserted, so about 1,640 are real.

## How it was checked

On the final tree `__TREE__`, against main `3ab0a47`:

__VERIFY__

After the merge, the suites where the branches meet passed: composed (3 files), Amanah, the tool catalog, approvals, unattended approvals, Qira'ah, every phone file, chat SSE and the API reference (1,478 passed, then 1,128 after the reason fix).

## Checklist

- [x] The tests, lint and typecheck pass locally. `make check` was not run as one command; its parts were run as listed above.
- [x] A change in behaviour updates its document under `docs/` (`amanah.md`, `agentic-coding.md`, `shahid.md`, `admin-settings.md`).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] No new third-party code or data.
- [x] I have signed the CLA.
- [x] An AI tool (Claude Code) wrote this change; builder agents and independent reviewer agents worked under the lead session.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
