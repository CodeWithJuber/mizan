# M2c re-review (range 9652683..333f338, HEAD 333f338)

## VERDICT: ALLOW

Recorded results: pytest 377 passed (with and without data dir), frontend exit 0. `forge verify` exits 1 ("SUSPECT"), but only because its symbol scan lists English words and local names (getattr, lists, both, or, from, Depends, sum, onUnreadable, setEditing...) as "not in codebase". Its suites all PASS. Not blocking, but the PR description should say so.

## Findings

1. Unreadable file overwritten silently: CLOSED.
   - `harness_profiles.save` (backend/agents/harness_profiles.py ~L226-250) calls `load().error` inside `_lock`. It raises `Unreadable` before `_write_temporary`, so the 409 path never writes.
   - The PUT route maps it to `HTTPException(409, {"code": "profiles_unreadable", ...})` (backend/api/main.py ~L7266).
   - With `replace_unreadable`, the new file is fully written and synced first. The old file is renamed to `.bad-<UTC>` (collision-suffixed), then `os.replace`. A crash in the middle leaves a backup and no live file, which means no profiles, not corruption.
   - Tests: `test_a_save_never_replaces_an_unreadable_file_unasked`, `..._keeps_it_as_a_dated_backup`, `test_a_put_over_an_unreadable_file_is_a_typed_conflict_and_changes_nothing`, `test_a_put_that_asks_replaces...`, `test_asking_to_replace_a_readable_file_only_saves`.
   - The frontend sends `replace_unreadable` only from the confirmed action. Ordinary saves and removals handle the 409 through `unreadableConflict`.

2. Denial enforced only when tools are offered: CLOSED.
   - `_execute_tool_checked` (backend/agents/base.py L3462-3467) calls `harness.denied_by(agent_settings.of(self.config), tool_name)` and returns `harness.refusal(...)` (`code: tool_denied`).
   - `_execute_tool_checked` is called only from `_execute_tool_safe` (L3402). Every other path goes through `_execute_tool_safe`: tadbir/engine.py:690/699, tadbir/athar.py:535, reasoning/aql_engine.py:183, agents/research.py:406, imtihan/agentic.py:125, and the api/main.py replays. Connector (`mcp__*`) tools are dispatched inside the same function.
   - The check is before `trace.fixture` and `injected_fault`, so the AGI test's fixture path cannot run a denied tool.
   - The refusal still gets a Sakk receipt (the `finally` in `_execute_tool_safe`).
   - Siyaq replay returns a recorded result before the check; no tool runs, so acceptable.
   - Tests: Tadbir-recipe denial test, and the profile-denial test at tests/test_harness_profiles.py ~L438-458.
   - Residual, not blocking: a `_execute_tool_safe` call outside any run (held-action replay at main.py:4946, `web_browse` at 5697) has no profile and no parent denials. Only the agent's own `tools_deny` applies there. That matches the per-run profile design.

3. Sub-agent escape via a different profile: CLOSED.
   - `harness.bind_denials(own)` (base.py L4668) runs right after `bind_model`, so the profile is already active. It accumulates the parent's `_DENIED` ContextVar, this run's profile denials and the agent's own.
   - `denied_by` checks profile, agent and parent, so a child's different profile cannot remove a parent denial.
   - The reset is in the same `finally` as the other bindings (base.py L5013).
   - ContextVars propagate through await, gather, create_task and to_thread, so Majlis parallel agents inherit them.
   - Test: `test_a_sub_agent_inherits_its_parents_denials` (expects `denied_by == "parent"` under a different profile).
   - Residual, not blocking: only denials are inherited, not the parent's profile allow list. The spec asks for denials only.

4. Save not atomic: CLOSED.
   - Temporary file in the same directory (NamedTemporaryFile, 0600), then flush, fsync, `os.replace`, folder fsync. The temporary file is unlinked on any error.
   - The read-check-write-rename sequence is under a process-wide `threading.Lock`. This is correct for the one-uvicorn-worker deployment. Multi-process would not serialise, but each rename is still atomic, so no torn file.
   - `load()` takes no lock; a reader sees the old file or the new one.
   - Test: `test_concurrent_saves_leave_one_complete_valid_file` (six threads, widened rename window, one valid file, no temporary files left).

5. Profile allow list widens the agent's: CLOSED.
   - `harness.tool_allowed` checks the profile's deny and the agent's deny, then requires a match in the profile's allow list when it is non-empty.
   - The agent's own allow list is checked separately by `agent_settings.tool_allowed` (base.py L1115-1116, ANDed), so the result is the intersection.
   - Tests: the renamed test and the parametrised `test_the_tools_offered_are_the_intersection_of_both_allow_lists` (both lists, agent only, profile only).

6. Wara' check failed while `MIZAN_WARA=off`: CLOSED.
   - The check returns `(None, "skipped (Wara' is off): MIZAN_WARA=off ...")`. `run()` emits `skipped: True` and `passed: False`, and excludes skipped checks from `total`.
   - `passed` counts only real passes and `total` only checks that ran, so another gate's failure still shows as `passed < total`. The CLI exit code (`imtihan/__main__.py:55`, `passed == total`) stays correct.
   - Markdown and the frontend show "skipped".
   - Tests: `test_wara_turned_off_is_skipped_not_failed` (tests/test_imtihan_capability.py L83-88), and the commit "a skipped Wara' check hides no other gate's failure".

## Renamed test: `test_tools_the_agent_allows_win_and_denials_add_up` -> `test_a_profile_only_narrows_the_tools_and_denials_add_up`

| Old assertion | New |
|---|---|
| L269 `web_search` allowed, no own lists | L346, kept |
| L270 `python_exec` blocked (outside profile list) | L347, kept |
| L271 `web_browse` blocked (profile deny) | L348, kept |
| L273 own allow `[python_exec, bash]`: `python_exec` allowed ("own list wins") | L350, inverted on purpose (finding 5): now `not tool_allowed`. New L351 adds `web_search` allowed because it is in both lists |
| L274 `bash` blocked despite own allow (profile denial holds) | L352, kept, with own allow `["bash"]`; the denial still wins |

Nothing the old test covered is now untested. Extra coverage: the parametrised intersection test goes through `get_tool_schemas` (the offering path in base.py) and covers own-side `tools_deny` (`read_file`).
Small gap, not blocking: `harness.tool_allowed` honouring `own["tools_deny"]` with a profile active is tested only indirectly through `get_tool_schemas`.

## A/B and capability block
- The diff does not change the A/B apply path. A profile is applied only via an explicit `bind_profile` or a model match.
- `capability.run` still wraps each check in `stateless.evaluation()`.
- The refusal text names only the tool and the profile name. The 409 message carries only the exception class name. No secrets or user text reach logs.

## New issues
None blocking.
- Non-blocking: in a replace, the window between renaming the old file to `.bad-*` and `os.replace` of the new one has no live file. Runs use no profiles for that instant, and the backup exists.
- Non-blocking: `_cache` updates are not locked. A stale read is harmless: the key includes mtime and size, and `save` resets the cache.

## Flip condition
Nothing found would flip this to BLOCK. A BLOCK would need evidence of a tool dispatch path that does not go through `_execute_tool_checked`.
