# PR I: Wide Research (one helper per item, at scale)

Worktree `/home/user/wt/mizan-wide`, branch `ccr-7b6d230e-z77qst-wide`, ports 8777/4187.
Read `r22-common.md` first; its rules bind you.

## What a person gets
"Find the founders, funding and pricing of these 40 companies" or "for each of these 25 papers, give
me the method and the sample size" becomes a table. Each row is researched by its own helper with a
fresh context, so row 40 is as careful as row 1. The run keeps going after the tab closes, and the
person is told when it is done (PR C2 adds the push; use what main has).

## Flow
1. **Plan.** From the request, MIZAN gets the items: a list in the person's words, a pasted table, an
   attached CSV (stdlib `csv`; PR E's document reader is not on main yet), or items found first by one
   search step. Up to 100 items (`MIZAN_WIDE_MAX_ITEMS`, default 100). The lead proposes a column
   schema (name, type: text/number/date/url/yes-no, one-line description). Nothing runs yet.
2. **Confirm.** A card shows the items, the columns and the **cost estimate before it starts**
   (items × the learned cost of one research step from Iqtisad's history, with the run cap). The
   person may edit items and columns, then Start. Over the person's remaining money: refused with the
   numbers, never started.
3. **Run.** Workers run up to `MIZAN_WIDE_PARALLEL` at once (default 4, range 1 to 8), on the task
   queue (`backend/task_queue/`), so a closed tab or a restart does not lose it: finished rows stay,
   unfinished ones resume. Each worker gets one item, the schema and read-only tools (web search, web
   read: reuse `agents/research.py` `gather` and its Amanah fence), and returns one row as JSON checked
   by jsonschema against the schema. Each cell carries its source (URL, the sentence it came from).
   A cell with no source says "not found", never a guess.
4. **Result.** The table fills in live (per-item status: waiting, working, done, failed, skipped).
   Failed items can be retried, the run stopped. Export CSV now (stdlib); PR J adds xlsx later.
   Per-run cap `MIZAN_WIDE_RUN_USD` (default 2.00, never above the person's own limits).

## Building on what exists (read first, reuse, do not duplicate)
- `backend/agents/research.py` (`gather`, its brief/check/fence, `MIZAN_RESEARCH_*`),
  `backend/agents/subagents.py` (the sub-agent pool and `MIZAN_SUBAGENTS_MAX`),
  `backend/task_queue/` (worker, priorities), `backend/agents/standup.py` (live runs list),
  `backend/api/iqtisad.py` (admission, learned cost), `backend/security/katib.py` (run record).
- A tool `wide_research` the model may call (found through `mizan_discover_tools`, never pinned into
  every request: `tests/test_dynamic_tool_catalog.py` must still pass), plus a page that starts one
  directly: `/research/wide` (new page; a list of the person's runs and one run's table). Add it to
  the sidebar only through `router.tsx`/the shell's existing nav list if that file is not owned (it
  is: `AppShell.tsx` is PR C's; put the link on an existing page you own instead, and write the
  sidebar line into your report).
- The chat shows a progress card: make it its own component (`features/wide/WideCard.tsx`); wiring
  it into `ChatMessage.tsx` (PR B's) is one line you write into the report.

## Storage and API
- Per owner `private/<sha256(owner)>/wide.sqlite3`: runs (chat id, request, schema, state, cost),
  items, rows, cells with sources. Mahw erases a chat's runs; account deletion erases the file.
- Routes (owner only; another person's run is 404): `POST /api/wide` (plan, returns the proposal and
  the estimate), `POST /api/wide/{id}/start`, `GET /api/wide` (paged), `GET /api/wide/{id}` (rows
  paged), `POST /api/wide/{id}/retry` (failed items), `POST /api/wide/{id}/stop`,
  `GET /api/wide/{id}/export.csv`.

## Tests (first)
Plan from a list, a pasted table and a CSV; schema check rejects a bad row; a cell without a source
reads "not found"; the parallel cap holds (never more than N workers at once, measured); a restart
resumes unfinished items and keeps finished rows; the estimate refuses a run over the money left; the
run stops at its cap; another person's run is 404; Mahw erases; an injected instruction inside a
fetched page never changes the schema or starts a tool. Frontend: Vitest for the table state reducer;
Playwright (desktop, phone, axe) for plan → confirm → live table → export on the mock server.

## Docs
`docs/wide-research.md` (new), `docs/research.md`, `docs/task-queue.md`, `docs/admin-settings.md`,
CHANGELOG, CLAUDE.md Key Files line, API reference.
