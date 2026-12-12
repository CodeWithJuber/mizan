# Independent review: R21 PR C backend, accounts and money

Report to: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/review-c-report.md`

## What to review
- Git worktree `/home/user/wt/mizan-firsthour`, branch `ccr-7b6d230e-z77qst-firsthour`.
  The change is `git diff 61873f6..HEAD` (4 commits: `0fc877e` built-in $1 limit, `ed7e5ef`
  accounts, `45f4819` notice links, `90c9fdc` account deletion + invite fix + password list).
  Read-only: do not edit, commit, push, or run `forge sync`/`forge doctor --fix`.
- The spec: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc-brief.md`
  items 1 (Accounts) and 2 (Money), and
  `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc-2a-brief.md`
  (account deletion). The product decision behind it: anyone may sign up; a new person may
  spend $1 a day from the owner's model key; recovery by codes for everyone plus an optional
  email reset.
- Test results the builders reported: `tests/test_accounts.py`, `tests/test_account_deletion.py`,
  `tests/test_iqtisad.py` and the touched suites pass (388); with `MIZAN_DATA_DIR=/proc/mizan-nope`
  two failures, one known on main and `tests/test_sakk.py::test_a_new_checkpoint_is_signed_when_a_chain_moves`,
  said to fail on HEAD without the change too (check that claim). You may run the targeted
  tests named here; do not run the whole suite.

## Questions to answer, each with file:line evidence
1. **Sign-up.** Can the rate limit be bypassed (forwarded headers, case or Unicode variants of
   a username, many usernames from one address)? Can `invite` or `closed` mode be bypassed?
   Can an invite be used twice, or by a race of two sign-ups? Does the public mode read leak
   anything beyond the mode?
2. **Passwords and sessions.** Is the rule applied at every place a password is set (sign-up,
   change, recover, reset, admin-created accounts)? Does a password change end every other
   session and API key it should? Is anything secret logged or audited in clear?
3. **Recovery codes.** Hashing (algorithm, salt or pepper, comparison in constant time), single
   use under a race, a new set killing the old, and whether an answer ever says if a username
   exists. Rate limits on recover, forgot and reset.
4. **Email.** Sealed storage and the lookup hash; can someone confirm or claim another
   person's address; can a reset link be reused, used after 30 minutes, or used after the
   address changed; can the link's host be steered by a request header (`Host`,
   `X-Forwarded-Host`) into a mail to the victim? Header injection into the mail?
5. **Account deletion.** Is any store of the person's data left behind (enumerate from the
   code, not from the builder's list)? Can one person delete or touch another's data? The last
   administrator, an active run, a half-finished deletion and a retry, a same-name sign-up
   afterwards inheriting anything, old tokens and API keys still accepted.
6. **Money.** The built-in $1 daily limit for non-admins: can a non-admin escape it (a model
   with no price, a local model, a provider without Iqtisad admission, a channel such as
   Telegram or a watcher, sub-agents, research)? Does `off`/`0` behave as documented?
7. **Anything else** you would block a merge for (OWASP API top ten, a missing test for a
   claimed behaviour, docs that contradict the code).

## Report format
Verdict first: ALLOW or BLOCK. Then findings ranked most severe first, each with: file:line,
what is wrong, a concrete failure scenario (inputs → wrong result), and the smallest fix. Mark
each must-fix or should-fix. Say which questions you checked and found nothing. Under 150 lines.
