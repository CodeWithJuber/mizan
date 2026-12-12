
## Review fixes (independent review: BLOCK → fixed)

Worktree `/home/user/wt/mizan-profiles`, branch `ccr-7b6d230e-z77qst-profiles`. Not pushed.

### Commits (on top of 9652683)

| Commit | What |
|---|---|
| `2a46dad` fix(harness): never replace an unreadable profiles file unasked; save atomically | Items 1 and 4. Includes the editor action, the util and its spec, the regenerated API reference, and the docs, CHANGELOG and CLAUDE.md lines for these items |
| `a4557bc` fix(harness): refuse denied tools where they run; profiles only narrow allow lists | Items 2, 3 and 5. Also updates harness.md, personal-agents.md, architecture.md, CHANGELOG (Fixed and Security) and CLAUDE.md |
| `44cff8b` fix(imtihan): skip the Wara' capability check while Wara' is off | Item 6. Covers the backend, the report, the page (Skipped badge), imtihan.md, CHANGELOG and CLAUDE.md |
| `80e43b1` chore(forge): record the M2c review decisions | `.forge/decisions.md`: D-0016 to D-0019 |
| `3f56596` test(imtihan): a skipped Wara' check hides no other gate's failure | Answers the first `forge verify`'s test-integrity finding (see below). Before the fix: `m2c-fail/12-gates-off-combined-before.txt`, KeyError `skipped` |
| `333f338` chore(forge): record why the precedence test was renamed | D-0020 |

Each commit carries its own docs. Shared files (the test file, CHANGELOG, CLAUDE.md, harness.md) were staged as intermediate versions with `git hash-object` and `update-index`; the working tree was not touched. I exported each state and ran its tests:
- commit 1: `tests/test_harness_profiles.py`, 52 passed;
- commit 2: profiles, dynamic catalog and phase4, 128 passed;
- commit 3: the final tree, covered by the gates below.

`forge precommit` passed before every commit ("staged changes pass", warn mode).

### Each finding, test first

Failing output saved before each fix:
- `m2c-fail/09-review-fixes-before.txt`: 13 failed, for the intended reasons;
- `m2c-fail/10-tadbir-recipe-before.txt`: the Tadbir recipe ran the denied tool. The first run of this test failed on setup (no `_last_tool_results`), so it was fixed and re-run;
- `m2c-fail/11-frontend-before.txt`: 7 failed.

1. **PUT over an unreadable file (BLOCKING).**
   - `harness_profiles.save(..., replace_unreadable=False)` reads `load().error` under the lock and raises `Unreadable`.
   - The route answers 409 with `detail` `{code: "profiles_unreadable", message}`. This is the rerun route's typed pattern; the envelope's `error.code` stays `conflict`. The file is not touched.
   - With `replace_unreadable: true` the file is renamed to `harness_profiles.json.bad-<YYYYMMDDTHHMMSSZ>`, with `-2`, `-3`, … if that name is taken. The view's `backup` and the Sakk receipt (`kept_unreadable`) name it.
   - Editor: "Replace the unreadable file (a backup is kept)", confirmed via `confirmDialog`, sends `{profiles: [], replace_unreadable: true}` and then shows the backup's name. A normal save or remove that gets the 409 shows a toast and reloads into the lock.
   - Tests:
     - storage: refused, backup, second backup in the same second, flag on a readable file;
     - route: 409 and the replace path;
     - Vitest: `profilesBody` and `unreadableConflict` in `utils/harness.spec.ts`, plus three editor specs (replace after confirm, no change on cancel, the lock after a 409).
2. **`tools_deny` enforced at execution.**
   - `harness.denied_by(own, name)` returns `profile`, `agent` or `parent`. `harness.refusal` returns `{error, code: "tool_denied", denied_by}`.
   - It is checked in `_execute_tool_checked` before the AGI test's fixtures, so an A/B arm's denial holds there too. This is a deliberate deviation from "next to `_chat_tool_allowed`", which sits after the fixtures (D-0017).
   - The Sakk receipt is written in `_execute_tool_safe`'s `finally` and records the refusal. The test asserts `("http_get", result) in receipts`.
   - Tests:
     - `_execute_tool_safe` under a profile denial never calls the tool's spy;
     - `Tadbir(agent)._tool(...)` with the agent's own `tools_deny` never calls it either;
     - a control test shows the spy is called when nothing denies the tool.
   - `test_dynamic_tool_catalog.py` passes.
3. **Sub-agents inherit denials.**
   - `harness._DENIED` is a ContextVar. `bind_denials(own)` sets it to the parent's set plus this run's profile's and own denials, in `_execute_run`; it is reset in the `finally`.
   - Test: the chat's model override matches a profile that denies `http_get`. The sub-agent (`_tool_subtask`, worker) runs on the agent's own model, which no profile matches, and is still refused with `denied_by: "parent"`.
   - I also confirmed the test fails with inheritance stubbed out while item 2 is in place (temporary scratch test, deleted).
4. **Atomic save.**
   - A module `threading.Lock` covers the load-check, the write and the rename.
   - `tempfile.NamedTemporaryFile(dir=same folder, delete=False)`: write, `flush`, `os.fsync`, then `os.replace`, then fsync the folder where it can be opened (`contextlib.suppress(OSError)`). The temporary file is removed on failure.
   - Test: 6 threads with a barrier and a slowed `os.replace`. Before the fix: 5 × FileNotFoundError. After: one valid file and no temporary file left.
5. **Allow lists only narrow (D-0016).**
   - `harness.tool_allowed`: a profile's denial or the agent's own denial means not offered. Otherwise the tool must match the profile's allow list when there is one. `agent_settings.tool_allowed` still checks the agent's own list.
   - Tests: a unit test, plus `get_tool_schemas` parametrised over the three cases (both lists, agent's only, profile's only).
   - Documented under Precedence in docs/harness.md.
6. **Wara' capability check.**
   - It returns `None` with "skipped (Wara' is off): MIZAN_WARA=off, so installs are not checked".
   - Each item carries `skipped`. The block's `total` counts only the checks that ran, and there is a `skipped` count, so the CLI exits 0.
   - The Markdown report says "skipped"; the page shows a "Skipped" badge with a muted dot.
   - The Truth Gate's check still fails when it is turned off (D-0019).

### base.py lines touched (insertions only; `_tool_subtask` and `_tool_delegate_task` untouched)

- 3462–3467 (6 lines), `_execute_tool_checked`: after the `_workspace_only` checks, before `from tadbir import trace`. The `denied_by` call and the refusal return.
- 4666–4668 (3 lines), `_execute_run`: right after `harness_binding = harness.bind_run()`. `denial_binding = harness.bind_denials(own)`.
- 5013 (1 line), `_execute_run`'s `finally`: between `harness.reset_run(...)` and `harness.reset_profile(...)`. `harness.reset_denials(denial_binding)`.

### Gates (targeted rerun on 80e43b1; `3f56596` changed one test only, which then passed on its own (10 passed, ruff clean). The full pytest, frontend and vscode-extension suites passed at `333f338` in forge verify run 2)

| Gate | Command | Result |
|---|---|---|
| Lint | `ruff check backend/ tests/ && ruff format --check backend/ tests/` | All checks passed!; 578 files already formatted (`gate-ruff-review-final.txt`) |
| Types | `PYTHONPATH=backend:. mypy backend/` | Success: no issues found in 339 source files (`gate-mypy-review-final.txt`) |
| Tests | `pytest -q tests/test_imtihan_ab.py tests/test_harness_profiles.py tests/test_imtihan_capability.py tests/test_api_reference.py tests/test_dynamic_tool_catalog.py tests/test_tadbir.py tests/test_harness_phase4.py` | 377 passed (`gate-pytest-review-final.txt`) |
| Tests, no data dir | same, `MIZAN_DATA_DIR=/proc/mizan-nope` | 377 passed (`gate-pytest-review-final-nodata.txt`) |
| API reference | `PYTHONPATH=backend:. python3 scripts/api_reference.py` | regenerated in 2a46dad (`replace_unreadable`, `backup`, the 409) |
| Frontend | `npm run typecheck && npm run lint && npm test && npm run size` | exit 0 (`gate-frontend-review-final.txt`) |
| forge precommit | before each of the 4 commits | staged changes pass |
| forge verify | `FORGE_VERIFY_TIMEOUT_MS=3600000 forge verify` (D-0015) | **NOT VERIFIED — SUSPECT** (all three suites PASS; one test-integrity finding, an intended rename; see below) |

Frontend details:
- typecheck: clean;
- oxlint: 154 warnings (cap 162), none in the touched files;
- "Raw palette colour classes: 1530 (allowed 1530)";
- Vitest: 28 files, 193 tests passed (186 before; 7 new);
- size: 171.89/190, 60.24/70, 34.72/35, 8.93/12 and 33.51/40 kB.

Each log is a file of that name in the scratchpad.

### forge verify

**Run 1** (`forge-verify-review.txt`): `NOT VERIFIED — INCOMPLETE`. I committed, edited a test assertion and reflowed harness.md while it ran, so the verdict could not be bound to the tested bytes. Its test-integrity scan also flagged two changes:
- `tests/test_imtihan_capability.py:69`: the gates-off test lost its two Wara' assertions. They had moved to the new skip test. Fixed for real in `3f56596`: the gates-off test now turns both gates off and asserts that the Wara' check is skipped and still names `MIZAN_WARA`, while the Truth Gate's failure still counts (`passed == total - 1`). Before the fix it failed with KeyError `skipped` (`m2c-fail/12-gates-off-combined-before.txt`).
- `tests/test_harness_profiles.py:262`: `test_tools_the_agent_allows_win_and_denials_add_up` was removed or renamed. It is now `test_a_profile_only_narrows_the_tools_and_denials_add_up` (6 assertions, up from 5), plus the parametrised `test_the_tools_offered_are_the_intersection_of_both_allow_lists` (3 cases). The old name states the rule D-0016 reversed, at the review's request (finding 5).

**Run 2** (`forge-verify-review-2.txt`): `FORGE_VERIFY_TIMEOUT_MS=3600000 forge verify --base 9652683`, on a quiet committed tree at `333f338`, covering the whole review-fix diff (24 files). Verdict line:

```
  NOT VERIFIED — SUSPECT
```

with `suites ran: pytest -q=PASS, npm test (frontend)=PASS, npm test (vscode-extension)=PASS` and the single finding `"tests/test_harness_profiles.py":262 — A test case was removed or renamed; check that its behavior remains covered`.

`ok` in forge's `verify.js` is `tests.status === "PASS"`. Any integrity finding turns a PASS into SUSPECT, and the scan has no way to accept a reviewed change. A PASS would need one of two things:
- keep the old test name over a body that contradicts it, which I would not do (D-0020);
- run `forge verify` against `HEAD` on the committed tree. Its integrity scan would then see no changed tests, so that PASS would cover nothing of this diff. I did not run it to present as the verdict.

The "possible hallucination" list (`getattr`, `sum`, `Depends`, `onUnreadable`, `setEditing`, `setReplacing`, …) is advisory and does not affect `ok`. These are builtins, FastAPI's `Depends`, a prop and React state setters defined in the diff.

### forge docs sync

`forge docs sync`, before committing, checked 21 changed files and 74 identifiers. It listed 54 files as STALE. Most hits are generic identifiers (`CLAUDE.md`, `docs/imtihan.md`, `backend/agents/base.py`, `message`, `Path`, `setting`, `denied`), cited in README, CONTRIBUTING and other docs whose text is still true.

I checked each listed file for what this change touched (tool denials, allow-list precedence, the unreadable-file path, the Wara' skip) and updated:
- `docs/harness.md`;
- `docs/imtihan.md`;
- `docs/personal-agents.md` (the `tools_allow`/`tools_deny` rows);
- `docs/architecture.md` (the tool-gate bullet);
- `CLAUDE.md`;
- `CHANGELOG.md` [Unreleased] (Fixed ×3, Security ×1; the sweep exempts it).

The rest needed no change. `forge docs check` reports 138 problems, all ForgeKit's own README links and MCP-tool listings. None is in a file this branch touches, and they predate it.

### Decisions recorded (`forge decide`, `.forge/decisions.md`)

- **D-0016**: allow lists only narrow (intersection, one list holds, denials add up).
- **D-0017**: denials are enforced in `_execute_tool_checked` for every caller and inherited through a ContextVar. Allow lists are still only offer-time.
- **D-0018**: the typed 409 `profiles_unreadable`; only `replace_unreadable` replaces the file, and it keeps a dated backup.
- **D-0019**: the Wara' check is skipped when Wara' is off; the Truth Gate's check is unchanged.
- **D-0020**: the renamed precedence test keeps its new name, and the scan's rename finding is left for review (see forge verify).

### Open items

1. **Allow lists are not enforced at execution** (D-0017). Only denials are. A tool outside an allow list is never offered, but a recipe could still call it. Worth a follow-up if allow lists must also hold for MIZAN's own recipes.
2. **Recipes do not see denials up front.** Tadbir's `_allowed` and Majlis's `able` do not check denials before planning, so a recipe that needs a denied tool reaches the refusal when it runs, and the answer reports the refusal. Nothing denied runs.
3. **Truth Gate capability check** still fails when `MIZAN_TRUTH_GATE=off` (D-0019 limits the skip to Wara').
4. **A/B arm whose profile denies `web_read`.** A capability check under such an arm now fails, by design: the denial holds.
5. **Error envelope.** `error.code` stays `conflict`; the typed code is `detail.code` (`profiles_unreadable`), as on the rerun route. The frontend reads `detail.code`.
6. **forge verify is SUSPECT, not PASS** (see the forge verify section). The only finding left is the intended rename (D-0020). The scan has no way to mark a change as reviewed, so it stays until someone signs off on it.
