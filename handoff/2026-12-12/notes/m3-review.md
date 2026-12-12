# M3 review: sub-agents + background coding jobs (7b5e931..ee24913)

VERDICT: ALLOW (no blocking finding). Recorded tests: 302 passed / 10 skipped in both runs; frontend gates and forge verify PASS.

## Findings (most severe first)

1. NOT BLOCKING. backend/agents/subagents.py:~103 (`structured`) catches only ValueError around `json.loads`.
   Reproduced: a child report holding a fenced ```json block of 100,000 nested `[` raises RecursionError out of `structured`.
   The call is in `outcome()` in `_tool_subtask` (base.py ~6750) and `_tool_delegate_task` (~6820), outside their try blocks.
   Result: the tool call errors and the child's report is lost. The slot is still released (`async with`).
   A hostile web page read by the child could trigger it.
   Fix: `except (ValueError, RecursionError)`, and skip blocks longer than about 20 KB before parsing.

2. NOT BLOCKING. backend/workspace/jobs.py:~99-112 (`bound`). After `copy_project` succeeds, `store.settings(target)` or `bind_workspace` can still raise.
   Result: an orphan copy is left, counted against the owner's quota, with no job result pointing at it. Scheduled fresh-copy jobs also pile up copies until the quota is hit; this follows the spec but is undocumented.
   Fix: remove the copy if a later step fails before the run starts. Mention the buildup in docs.

3. NOT BLOCKING. base.py:~6812. `DELEGATE_PREFIX + task` is now the text a delegated agent's Tadbir/Fahm reads. Before, it read the raw task.
   A delegated "compute 2+2" may be understood differently now. The subtask path already behaves this way, but delegate_task is older, so this is a behaviour change. Not checked by any test (tests run in llm mode).
   Fix: have Fahm see the bare task, as the `_SUBTASK_ENTRY` path might, or add a test in hybrid mode.

4. NOT BLOCKING. A chat's `running_in` (context.py:22) does not check `claimed`. A chat can start in a project a no-copy job holds. The spec only requires that a busy project refuse the job, so this meets it. Worth documenting.

## Checked, no defect found

- No cross-owner access:
  - `WorkspaceStore(owner_id)` is rooted at the owner's own directory, and `project()` enforces `_ID.fullmatch` and rejects symlinks (store.py:448). Another person's id or an admin's request gives 404.
  - Checked at save (`check_saved`, main.py create_job and enqueue_task) and at run (`jobs.bound`).
  - Request `metadata` cannot set `workspace_id` or `fresh_copy`: they are filtered, and the explicit keys come after `**metadata`.
  - Anonymous queue requests naming a project get 401.
- Hard links (store.py `_linked_checkpoint`):
  - Linking is only within one owner's tree.
  - Objects are content-addressed, written by temp file plus `os.replace`, and never opened for writing in place.
  - `_prune` only unlinks, and nothing else touches objects. So deleting or pruning in one project cannot change the other's bytes.
  - It falls back to a copy on OSError, and symlinks are refused.
- Copy: protected_paths, rules, goal, defaults and run_usd are deep-copied (COPIED_SETTINGS).
  - `.git` is excluded (`files()` uses include_git=False).
  - Everything runs under the RLock `_LOCK`, which covers quota check, create and copy, so concurrent copies cannot exceed the quota within the process.
  - Failure after create does `rmtree`. Quota refusal happens before anything is created.
- `claimed` (context.py): check and increment happen under one lock, and the release is in `finally`. It sits in an ExitStack inside an asynccontextmanager, so cancellation and exceptions release it.
- Pool and nesting:
  - One `asyncio.Semaphore` per run, created in `execute` from the setting. It is not shared across runs, because `_run_copy` runs per request.
  - subtask and delegate_task both use `subagents.slots(self)`.
  - `_DELEGATE_DEPTH` and `_SUBTASK_DEPTH` are ContextVars, so they are inherited by child tasks. Both tools refuse at depth 1 in either direction.
  - Research angles go through the subtask tool and are bounded by the same depth rule and pool.
- `files`: filled only in `_execute_tool_safe`, after the call, from the call's params or result. Failed calls (including held calls, which carry `error`) are skipped. Parallel children keep their own list because each asyncio task has its own context. Count and path length are bounded.
- Regex `_BLOCK` is lazy with DOTALL and runs in roughly linear time on the model's output. Schema limits are enforced by jsonschema.
- Gates: nothing in the diff bypasses approvals, Amanah, Satr or Iqtisad. The job binds `iqtisad.project_cap` and runs under `approvals.unattended`. The ProjectUnavailable messages carry no task or file text, and the checkpoint failure log carries only origin and id.
