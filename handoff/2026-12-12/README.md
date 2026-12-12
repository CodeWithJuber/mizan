# Handoff, 12 Dec 2026: where every branch stands

Work stopped here at the owner's request. Every branch is committed and pushed. Nothing
uncommitted is left (a local Playwright config was never meant to be committed). This
folder holds the plan and the working notes, which lived only in the session's
scratchpad.

- `PLAN.md` is the approved plan, newest status at the top (R22, then older rounds).
- `notes/` holds every brief, builder report, independent review report and PR body
  written during these rounds:
  - `r2x-pr*-brief.md`: the brief each builder worked from;
  - `r2x-pr*-report.md`: what each builder did, with test evidence;
  - `review-*-report.md`: independent reviews, newest round last
    (e.g. `review-j6`, `review-q`, `review-composed8`);
  - `r2x-*-pr.md`: PR descriptions ready to use;
  - `research-manus.md`, `research-perplexity.md`, `parity-report.md`: the research.
- `ux-audit/`: the agentic UX audit (R20).

Model names in these notes were replaced with tier words ("the largest model", "the
mid-size model"), as the repository's rules ask.

## Merged on main (`1dc0c7e`)

Everything up to PR C (#90, "the first hour, safe for open sign-up"), merged 12 Dec
07:00 UTC, pinned to its checked head after Codex's security review finished with no findings.

## Pushed, not yet a PR: ship order

| # | Branch | Head | State | Next step |
|---|---|---|---|---|
| 1 | `ccr-7b6d230e-z77qst-firsthour-c2` (C2, pages for everyone, Help, plain headings, notice when a run ends unwatched) | `beaf842` | Main `1dc0c7e` merged in by its builder (`327aa8e`, 13 conflicts), plus `beaf842` (three new components back under the lint cap). Its builder was stopped while `forge verify` waited for the lock, so verify did not finish; its report is appended to `notes/r21-prc2-report.md` if it got that far | Run `forge verify --base origin/main` and the secret scan, then draft PR → ready when green → merge |
| 2 | `ccr-7b6d230e-z77qst-wide` (I, Wide Research) | `13281e9` | Sixth review ALLOW. **Main not merged yet**: 11 conflicts, one hard: `backend/api/iqtisad.py` (I's per-run caps vs C's server-wide day ceiling) | Follow `notes/r22-pri-merge-brief.md` exactly, then the release checks |
| 3 | `ccr-7b6d230e-z77qst-files` (J, finished files: slides, sheets, Word/PDF, images off, hosted sites) | `05b82e1` | Sixth review ALLOW (`notes/review-j6-report.md`). Its note 3 fixed in `05b82e1` (a kept strict reading is its reader's only, D-0309; test failed first); docs corrected (note 4); notes 1–2 documented as limits. Pictures stay off | Merge main; renumber decisions if they collide with the composed branch (both used D-0280..D-0293 at one point); release checks; PR |
| 4 | `ccr-7b6d230e-z77qst-composed` (an address the model composed after outside text asks first) | `9f13321` | Eighth review ALLOW. Main `1dc0c7e` merged in (`1619106`); targeted suites 1,018 passed; mypy clean; e2e 223 passed; secret scan 0. Full `forge verify` failed only on 8 `tests/test_wara.py` tests, which called tools with no run record, so the composed rule failed closed. Fixed in `9f13321` (an autouse fixture binds a clean, proven record as `test_amanah.py` does; no assertion changed; 146/146 pass). The second verify was stopped before it finished | Rerun `forge verify --base origin/main`; fill `__TREE__`/`__VERIFY__` in `notes/r24-composed-pr.md`; PR. After it merges, other branches whose tests call tools directly may need the same fixture |
| 5 | `ccr-7b6d230e-z77qst-browser` (M, MIZAN in your own browser, all browsers) | `1c6b3e5` | Review done, built on an older main | Merge main, renumber decisions (D-0340+), release checks, PR |
| 6 | `ccr-7b6d230e-z77qst-computer` (N, computer use on your own machine) | `8b43800` | Built; ships after M | Merge main, review, checks, PR |
| 7 | `ccr-7b6d230e-z77qst-context` (Q, knowledge files, custom instructions, saved prompts, agent edit history) | `a9c9846` | Independent review ALLOW (`notes/review-q-report.md`) with two should-fix items, fixed in `321363c` (a DOCTYPE refused in any Word encoding; a knowledge file name kept to one line in the prompt). Main `1dc0c7e` merged in (`962ba9a`), then the wiring (`a9c9846`: Settings nav, composer "/", Try/History/Knowledge in the agent dialog, erasure hooks). The builder was stopped while its `forge verify` waited, so the gates after the wiring did not finish | Read `notes/r22-prq-report.md` for the test evidence; check the review's notes 3–4 (oversize PDF on the attach path, preview charged through Iqtisad); a short look at `46b20da..a9c9846`; release checks; PR (last) |

## How each PR ships (the owner's standing rule)

1. Draft PR from the template, subscribed.
2. When CI is green, mark it ready. This starts Codex's security review.
3. Try GitHub auto-merge (`pulls/{n}/ccr/auto_merge`). If it answers "clean status",
   merge pinned to the head SHA once Codex finishes with no findings and no open threads.
4. Before each push: `forge precommit`, `forge verify --base origin/main` PASS, ruff,
   mypy, the touched tests in both data-dir modes, frontend typecheck/lint/vitest, and the
   secret scan at 0 hits.
5. A merge of main: keep both sides of CHANGELOG and decisions, regenerate the API
   reference (`PYTHONPATH=backend:. python3 scripts/api_reference.py`), set the
   `backend/api/main.py` counts in CLAUDE.md, set the colour ratchet to what
   `node scripts/color-ratchet.mjs` prints.

## Open follow-ups (not in these branches)

- `standup.spec.ts:64` race; order-dependent `tests/test_chat_sse.py:594`.
- `agents/research.py:421` logs a sub-agent's result text.
- The Skill Recorder's `POST /api/skills/recordings` should move to the public API with
  `require_device` once M lands.
- A "deleted" mark every writer checks, so nothing writes after an account is deleted.
- The Sakk checkpoint test fails with an unwritable data dir (on main too).
- A stronger image guard before pictures are turned on.
- PR G and PR H (harness parity, the always-on agent) still need planning with the owner.

## The owner's steps (unchanged)

`MIZAN_TRUSTED_PROXIES` and pinning the Docker subnet; mail settings; store listings and
signing for the browser extension and the desktop helper; the `/sites/` nginx location;
a RunPod price in `MIZAN_PRICE_OVERRIDES`; the Twilio setup; approve Deploy Production;
`FORGE_LLM=1`/`FORGE_JEV_MEMORY=all` and the setup script in the cloud environment; the
runner upgrade.
