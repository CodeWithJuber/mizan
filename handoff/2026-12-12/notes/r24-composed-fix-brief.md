# Brief: the composed-address rule, first review fixes

You take over from the builder of this change, who stopped at a usage limit after finishing it.
Read `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r22-common.md`
(machine rules), then in this order:
1. `.../scratchpad/r24-composed-brief.md`: the decision and the rule as specified.
2. `.../scratchpad/r24-composed-report.md`: what the builder built (calls covered, entrances).
3. `.../scratchpad/review-composed-report.md`: the independent review, **BLOCK** on `5a8aceb`, with
   four blocking findings and two should-fix items. Its probes are in
   `.../scratchpad/cprobe/t/tests/test_probe_echo.py`: each probe that shows a weakness must fail
   after your fix; copy its cases into your own tests.

Worktree: `/home/user/wt/mizan-composed`, branch `ccr-7b6d230e-z77qst-composed`, tip `5a8aceb`,
clean. Ports: mock 8787, preview 4197. Decisions: D-0264 onwards (keep the builder's numbers).

## Step 0: take the base's new tip

The branch sits on the link fix (`ae285df`). The link fix branch has since merged main (share links
and the dependency updates): run `git -C /home/user/wt/mizan-composed merge --no-edit
ccr-7b6d230e-z77qst-linkcheck` (local branch, tip `c0551c9`). A merge, never a rebase. In
`.forge/decisions.md` keep main's D-0160…D-0176 first, then D-0260…D-0263, then this branch's
D-0264 onwards. Keep both sides of any other conflict. Then `flock $S/npm.lock npm ci` in
`frontend/` (the frontend's dependencies changed). Run this branch's tests once before you change
anything, and note the result.

## The four blocking findings (tests first, each failing on the merged tip)

The principle the review asks for: an address counts as "given" only when it reached MIZAN from
somewhere other than the model itself, and the person's own words are only the words the person
typed. Anything MIZAN cannot show to be one of those fails closed.

1. **Echo laundering.** Every tool result counts as "given", including text the model wrote: the
   model runs `bash echo <composed address>` (or writes a file and reads it back, or stores a note
   and recalls it, or asks a sub-agent to say it) and the address becomes "given". Fix: only the
   results of tools that bring in content MIZAN did not get from the model count as a source of
   given addresses (a search's results, a fetched page's own links, a connector's result, a file
   the person uploaded), and even then never an address that also appears in that call's own
   parameters. Shell and code output, files in a project the model can write, memory and notes the
   model can write, sub-agent and helper reports, and anything else the model could have authored
   never make an address "given". Decide the list from the code, write it in the docs, and test
   each kind of laundering, including the indirect ones above.
2. **Unmarked pasted text fails open.** `amanah.pasted` recognises only quotes, fences and labels,
   so a plain pasted article with an instruction in it leaves the run "clean", and a host in it
   counts as the person's own. Fix both halves:
   - The web app knows when text was pasted: have the composer record pasted spans (the paste
     event) and send them with the message, so the server treats them as outside text. Check how
     the composer builds the request and how the server already receives message metadata; reuse
     that path.
   - For text with no paste marks (API clients, Bab channels, an app that did not mark it), fail
     closed for this rule: a host or address counts as the person's own only from a message MIZAN
     can show the person typed (marked typed spans, or a short message under a bound you measure on
     the existing chat seeds and state). Otherwise the message counts as outside text for this
     rule. Say in the docs what this costs (a long typed message may ask once more).
3. **The running summary counts as the person's words.** `reasoning/context_engine.py` inserts the
   model-written summary as `role: user`. The summary, earlier assistant turns, and any other
   inserted context are model or outside text for this rule: never "given", never "own", and their
   presence means outside text may have been read. Mark the summary so the rule can tell it from
   the person's messages without trusting its role.
4. **`http_post` body and headers leave unasked.** The rule checks only the address, and `docs/amanah.md`
   says only "a few bits" can leave, which is wrong for a POST. Fix: once a run has read outside
   text, any request whose body or model-chosen headers carry data asks the person in every mode,
   whatever the address (the same card, saying what is sent, with the body shown as text, bounded),
   and is held unattended. Correct the docs.

## The should-fix items

5. The Playwright paths (`agents/specialized.py:77`, `_guarded_page`) never apply the per-hop
   rule. Apply the same rule there, or route them through the one check, with a test.
6. Redirects from a given address are followed to addresses nobody gave. Brief clause 5 says:
   do not follow, or apply the same rule to each hop. Do one of these for every request-making
   path, with a test per path, and update the docs.

## What must keep working

The research flow: a search, then opening three result addresses and an address found on a page,
shows no card. Receipts and logs hold no address. `MIZAN_COMPOSED_ADDRESS=off` restores the old
behaviour exactly. No test removed or loosened.

## Checks

ruff, the format check, `PYTHONPATH=backend:. mypy backend/`; pytest on
`tests/test_composed_address.py` and the approvals, amanah, context-engine and tool suites you
touch (runs of at most 5 files, `MIZAN_DATA_DIR` in the scratchpad, once more with
`/proc/mizan-nope`), in hybrid mode as well; frontend typecheck, lint, Vitest, build, size; the
`composed-address.spec.ts` Playwright spec (desktop and phone, under `e2e.lock`, your ports);
`forge precommit` on every commit. Docs in the same change.

## Report

Append "## Review fixes (first review)" to `.../scratchpad/r24-composed-report.md`: per finding,
the rule chosen, the tests that failed first, what remains possible, and check output tails.
