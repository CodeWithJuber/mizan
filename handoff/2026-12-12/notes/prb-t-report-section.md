
## Third-pass items (review of 4fe6cd7: BLOCK on T1, plus T2–T4)

Commit: **SHA_HERE**, on `4fe6cd7`. Main was not fetched or merged. I wrote the tests first and they failed before the fix:

- pytest: 8 failed, 22 passed (`prb-t-before-py.out`; reasons in `prb-t-before-py-reasons.out`).
- Vitest: 1 failed, 34 passed (`prb-t-before.out`).

**T1 [BLOCK]. The `cut` list was attached after the size check.**

- What changed in `backend/agents/events.py`:
  - `fit(payload, *, cuts_key=None)` now attaches the cut list itself and measures the event with the list included. The event it returns is never over `MAX_EVENT_BYTES`, and `emit` only sends what `fit` returns.
  - `_compact` merges cuts to shallower places, one step at a time, until there are at most 50 entries in 8 KB. For example, 2,400 cuts at `input.children[i].children[j].children[0]` become one entry, `input.children`, holding the sum. Past one entry per field, it keeps the first places and puts the rest into one count at `""`.
  - `_steps` splits a place into steps, and the steps joined are always the start of the place.
  - A last step keeps fields in order while the event fits and counts the rest. It is reached only by events with very many fields.
  - No cut character goes uncounted.
- Tests in `tests/test_approval_scope.py`:
  - `test_deeply_nested_arguments_stay_within_one_event_and_can_be_answered`: the reviewer's Notion shape. The sink behaves like the stream: a frame over 128 KB never answers. Before the fix the decision was `deny` and the event was 222 KB. Now the decision is allow, the event is at most 96 KB, and `cut == [{"at": "input.children", "more": 2400 * 30}]`.
  - `test_cuts_under_long_names_are_merged_until_the_event_fits`: the reviewer's long-names shape. Before: 1,106,940 bytes. Now it is within 96 KB, with 15 entries, one per row, each counting 1,800.
  - `test_past_fifty_places_the_rest_of_the_cuts_are_one_count`: 120 long fields. The event is within 96 KB, there are at most 50 entries, the last is at `""`, and the sum of `more` covers everything not shown.
- Card test in `RunTimeline.spec.tsx`: "says in words how much was cut from deeply nested values, and from parts past its list". `input.children` gives "Cut here: 72,000 more characters not shown." and `""` gives "Cut before it reached this page: 5 more characters of this request not shown." The card needed no change for this, so this test passed on the old card too. It guards the shape the server now sends.

**T2. In the last fallback, `scope` arrived as JSON text.**

- What changed: `_summarised` keeps any value whose JSON fits the summary room (4,000, halved down to 250) as it is, structured values included. `scope`, `fatigue`, `category`, the id and the tool all arrive as they are, and only long values become summary text.
- Test: `test_past_every_shortening_the_scope_stays_structured` checks that `scope == {"where": {"kind": "server"}, "undo": "none"}` and that `fatigue` is a dict, while `input` is summary text. Before the fix, scope was the string `'{"where": …}'`.

**T3. Satr ran after the cut.**

- What changed: `bounded` now covers the whole string first, then cuts it.
  - Each text is covered once per `fit` (`memo`, keyed by id and checked with `is`), so the halving passes do not repeat the cover.
  - A redaction marker that the cut would split is kept whole, so the card reads `[redacted:api_key]…`, not `[redacte…`.
- Test: `test_a_secret_the_cut_would_split_shows_only_its_marker[4|8|14]`.
  - The secret-shaped value is built at run time from parts and a seeded random tail, so the commit gate never sees a credential literal.
  - Before the fix, the shown text ended in `sk-a…`, `sk-ant-a…` and `sk-ant-api03-8…`. Now it ends in ` [redacted:api_key]…`, with `cut == [{"at": "input.command", "more": 5}]`.
- The reviewer's `satr_cut_probe.py` now prints a marker at 8, 14, 20 and 30 characters, for both token kinds.
- Cost: covering the whole value is one Satr pass over each long string. A 1 MB value takes about 0.4 s in `fit` and in `summarize`, the tool-result summary that runs on every call. Before, only the first 32K characters were covered. If that is too slow, a window of the cut plus 16 KB would cover every bounded Satr rule; I did not do it, because the instruction was to cover the whole value.

**T4. `workspace_id` was hidden even when no project was named.**

- What changed in the backend: `BaseAgent._approval_scope` uses the chat's bound project, or, when none is bound, the project a `workspace_*` tool's `workspace_id` names, which is how `selected_workspace` takes it.
  - The project is named only if it is one of the person's projects (`store.list()`).
  - A `bash` call with a stray `workspace_id` names nothing, because bash ignores it.
  - Rewind is not promised for a project that is not bound, because there is no turn checkpoint for it.
- What changed in the frontend: `approvalParts(..., { projectNamed })` hides `workspace_id` only when `scope.where.kind === "project"`, so until the card names the project, the id is one of its lines.
- Tests:
  - pytest `test_with_no_project_bound_the_card_names_the_project_the_arguments_name`: covers `workspace_write`, `workspace_git`, another person's project, and bash.
  - Vitest "says which project a write goes to: the project's name, else the id it names".
- Not in this item: a non-admin's `bash` or `python_exec` in a chat with no project runs in their Scratch project (`_sandbox_project`). The card does not name Scratch, because it is neither bound nor named in the arguments. It could be named without creating the project. I left it as a follow-up.

**Reviewer's probes on the fixed tree:**

- `cut_size_probe.py`: event 62,238 bytes, 1 cut. Before, 222,077 bytes.
- `events_probe.py` case 1: 33,962 bytes with 15 cuts. Before, 1.1 MB. Case 2: `scope` is a dict.
- `satr_cut_probe.py`: every case shows a marker.

Docs: the approval card bullet in `docs/agentic-coding.md`, Satr's live-events bullet in `docs/satr.md`, and the CHANGELOG entry.

Decisions: D-0106 to D-0109.

### Checks for SHA_HERE
CHECKS_HERE
