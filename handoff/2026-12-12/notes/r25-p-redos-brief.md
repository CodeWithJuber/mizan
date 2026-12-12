# Brief: PR P (phone and SMS), make the link scan linear

You take over from a builder that stopped (usage limit) before starting this job. Its work is all
committed. Worktree: `/home/user/wt/mizan-phone`, branch `ccr-7b6d230e-z77qst-phone`, tip `c608865`.
Read `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r22-common.md`
(machine rules), then sections 15 and 16 at the end of
`/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r22-prp-report.md` and
the review notes at the end of `.../scratchpad/review-p-report.md`. Your decisions, if any: D-0249
is taken; use D-0250 onwards.

## The fault

The phone path strips links from a texted reply and an inbound text (`backend/phone/inbound.py`
and whatever it calls). The builder found that a link pattern added in `53118de` slows down sharply
on long `a.a.a…` runs: 16,000 characters take 6.7 s, and that blocks the one server process for
everyone while a reply is built. The text it scans can come from the model's answer, which a web
page can steer. It is a fault this PR adds, so it is fixed here.

## What to do (tests first, each failing or timing out on `c608865`)

1. Find every regular expression the phone path runs on text that is not MIZAN's own (the reply
   being built, an inbound text, anything from `53118de` onwards) and make each one linear in its
   input: no nested or adjacent quantifiers that can match the same characters, or replace the
   pattern with a plain left-to-right scan. Python's `re` has no time limit, so do not rely on one;
   cap the length scanned only as a second layer, and say what the cap is and what happens to text
   beyond it (the link rule must still hold for the whole reply that is sent).
2. Tests: `a.` repeated to 16,000 and 100,000 characters, the same with each wide full stop
   (U+3002, U+FF0E, U+FF61), long runs of `/`, `-`, `:` and digits, a long host-like run with no
   top-level name, and a 1 MB reply. Each must finish well under a bound you state and give the same
   answer as before on every existing case in `tests/test_phone_inbound.py`. Keep the timing test
   robust on a slow CI runner (a generous bound, or count steps instead of seconds).
3. Look once more at the four over-removals listed in section 16 (`好的。ok`, `Done。Next`,
   `…。中国。`, Hindi `है.आप`). If the rule requires the last label to be on the official list
   (`backend/phone/tlds.py`) or an ASCII name of 2 to 18 letters, `है.आप` should stay. Fix whatever
   falls out of that without a new miss; leave the rest and say so.

## Checks

ruff, the format check, `PYTHONPATH=backend:. mypy backend/`, the phone suites (pytest runs of at
most 5 files, `MIZAN_DATA_DIR` in the scratchpad, once more with `/proc/mizan-nope`), `forge
precommit` before the commit. Update the third note in
`.../scratchpad/r22-prp-pr.md` to say the slow pattern was found and fixed in this PR, with the
before and after timings.

Append "## 17. Linear link scan" to `.../scratchpad/r22-prp-report.md`.
