# Brief: PR C (the first hour), finish the last-look fixes

You take over from a builder that stopped (usage limit) in the middle of this round.
Worktree: `/home/user/wt/mizan-firsthour`, branch `ccr-7b6d230e-z77qst-firsthour`.
- Committed: `11b4992` "erase without rewriting shared databases or holding the server" (B1).
- Uncommitted, in progress: S1 (14 files: `backend/security/erasure.py`, `sakk.py`, `waqf.py`,
  `backend/tadbir/shahid.py`, `backend/api/main.py`, `scripts/verify_sakk.py`, tests, docs). Its last
  words were "Next docs/accounts.md: step 28, the kept list and the receipt chain section."
- Not started: S2, N1, N2, N3.

Read `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r22-common.md`
(machine rules), then the section "# Last look: stack, account screens, deletion" at the end of
`.../scratchpad/review-c2-report.md` (probes in `.../scratchpad/c3probe/scripts/`), the end of
`.../scratchpad/r21-prc-fix-report.md`, `git -C /home/user/wt/mizan-firsthour show 11b4992`, and
`git -C /home/user/wt/mizan-firsthour diff` (the uncommitted S1 work) before you change anything.
Keep the uncommitted work: read it, finish it, test it, commit it. Never discard it, never `git
stash`. Decisions: D-0215…D-0241 are this branch's; if they are used up, use D-0410 onwards and
say so.

## B1 (committed): check it

The delete request must run no VACUUM and hold no shared database's write lock longer than the
deletes; erasing connections use `PRAGMA secure_delete = ON`; erased bytes do not stay in a WAL or
journal; Dhikr's connections have a busy timeout; another person's chat write succeeds during a
deletion. Confirm `11b4992`'s tests prove this; if a part is missing, add it test first.

## S1: the person's own words survive in kept receipts

`waqf.py:281-292` wrote the pause reason in plain text and `shahid.py:143-157` every browsed address,
while erasure, `docs/accounts.md` and the delete screen say no content is kept. After deletion no word
the person typed and no address they browsed may remain anywhere. Smallest design that keeps receipts
verifiable: new receipts carry a digest under the owner's key with the readable text kept in an
erasable place beside the chain; deletion erases that readable part and the owner's key. Old receipts
are covered too; `scripts/verify_sakk.py` still verifies a chain after its owner is deleted. Fix every
other receipt writer with the same fault. The sweep test seeds through the person's own actions (sign
up, a self-pause with a marker word, a browsed address with a marker, delete): no marker remains in
sakk.db or anywhere. Docs and the screen say exactly what is kept.

## S2: the reset or confirm code is written to the access log

`main.py:1524` builds `/login?{kind}=1&k=<code>`. Carry it in the fragment (`#k=`); the page reads
it, removes it from the address at once (it already uses `replace`), and POSTs it. Also mask `k=` in
both nginx configs' log formats. Tests: no code before the `#` in the mailed link; reset and email
confirmation still complete from the fragment; decide and say what an old-style `?k=` link does.

## N1: an administrator deleting their own account

Their hifz, taallum, talaqqi, tajriba and qasd keys stay in the shared `mizan_memory.db`. Add the
steps and seed them in the sweep for an admin deleting themselves while another admin remains.

## N2: the delete dialog does not say what is kept

`AccountPage.tsx:370-371` must name, in plain words, each thing that stays and why, matching
`docs/accounts.md` exactly. Vitest for the words.

## N3: admin-only pages typed by address

A non-administrator who types `/automations/queue` or `/automations/tasks` sees a form and "Queue
unavailable". They must see the same plain "Only an administrator can open this" state your other
admin-only pages show, with a way back. Check every admin-only page (Developer pages, Queue,
Background jobs, Notebooks, Majlis, the terminal, the channel bot cards) and add one Vitest or router
test that walks them all. Key the guard on the paths.

## Checks

ruff, the format check, `PYTHONPATH=backend:. mypy backend/`, `tests/test_account_deletion.py` and
the account, sakk, waqf, shahid and dhikr suites you touch (pytest runs of at most 5 files,
`MIZAN_DATA_DIR` in the scratchpad, once more with `/proc/mizan-nope`), frontend typecheck, lint,
Vitest, build and size, `forge precommit` on every commit. Docs in the same change (`docs/accounts.md`,
`docs/sakk.md`, `docs/mahw.md` if its claims change, CHANGELOG, CLAUDE.md lines). One commit per
finding where they separate cleanly.

Append "## Last-look fixes" to `.../scratchpad/r21-prc-fix-report.md` (if the stopped builder began
it, continue it): per finding, the design, the tests that failed first, what remains possible, and
check output tails.
