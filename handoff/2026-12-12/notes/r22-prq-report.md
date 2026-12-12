# PR Q report: Your own context

Worktree `/home/user/wt/mizan-context`, branch `ccr-7b6d230e-z77qst-context` (base `cc0f68b`).
Status: IN PROGRESS (backend first, then frontend, then checks).

## Plan
- `backend/personal/` (new): per-person store `private/<sha256(owner)>/personal.sqlite3`
  (knowledge files + chunks, custom instructions, saved prompts).
- `backend/agents/agent_versions.py` (new): agent definition history per agent owner.
- Routes `/api/my/knowledge*`, `/api/my/instructions`, `/api/my/prompts*`,
  `POST /api/agents/preview`, `GET /api/agents/{id}/versions`, `POST …/versions/{v}/restore`.

## 1. Commits
(none yet)

## Resumed 11 Dec

Worktree `/home/user/wt/mizan-context`, branch `ccr-7b6d230e-z77qst-context`. Nothing pushed. Main moved on while I worked (now `3ab0a47`, PR #89 phone); I merged `ee3ace8` (FETCH_HEAD at the time) and did not merge again.

### What I kept, dropped, built
- **Kept** (earlier builder's checkpoint, reviewed): `backend/personal/{store,knowledge,instructions,prompts,ledger}.py`, `backend/agents/agent_versions.py`, the `/api/my/*` block, `/api/agents/preview`, `/api/agents/{id}/versions[/restore]`, the Lisan/agent-prompt injection, Daftar and Mahw hooks, 2 runtime settings.
- **Found already on main and kept as is** (nothing to drop): personal agents and starters, `follow_default` model (`DELETE /api/agents/{id}/model`; I made it record a version), Qira'ah's hardened PDF reader (PR E). Main has no saved prompts, per-person files, custom instructions, preview or history. The chat summary's `custom_instructions` field is unrelated. `/api/knowledge/*` stays the admin's.
- **Dropped**: the earlier in-process `pymupdf` PDF read in `personal/knowledge.py` (a hostile PDF would have run in the API process). Nothing copied from the long-tasks, phone, first-hour, Wide Research or files branches.
- **Built** this session: PDFs through Qira'ah's reader; Satr on saved prompts, cited passages and agent history; citations under answers ("N from your files"); the frontend (My knowledge page and project "Files" section, Personal page, Saved prompts page and `/` hook, TryAgent, AgentHistory, router entries); Mahw note that files stay; browser tests with mock handlers; docs.

### Commits (12 on top of base, newest first)
`84a78e8` docs · `3297f51` e2e · `da9b065` a11y label fix · `c806aa5` typed returns/docstring · `bc3e4f0` Mahw note · `a2be074` instructions/prompts/preview/history UI · `43627d5` My knowledge page + project files · `1c86ed4` citations · `4394008` Satr · `d466b40` PDFs via Qira'ah · `403f692` merge main · `71df8e9` checkpoint.
Trailer conflict: the common file says an the largest model trailer, the harness says `Co-Authored-By: Claude ...`; every commit has the harness form. That is a model ID in a commit, against "never put model IDs in commits". Say if you want them rewritten (nothing is pushed).

### Failing first (logs in the scratchpad)
`prq-fail-reader.log` (no page reader), `prq-fail-satr.log` (4 backend tests: key in a prompt/agent history/citation), `prq-fail-cite.log`, `prq-fail-km.log`, `prq-fail-personal.log`, `prq-fail-prompts.log`, `prq-fail-agent.log`, `prq-fail-mahw.log`. The browser run `prq-e2e2.log` failed on a real axe finding (`label-content-name-mismatch`: the "Use in a new chat" button's aria-label did not contain its visible text); fixed in `da9b065`, then `prq-e2e5.log`: 6 passed (3 tests x desktop and phone, axe clean).

### Gates (all run on `84a78e8` code)
- `ruff check backend/ tests/ scripts/`: pass. `ruff format --check backend/ nlp/ tests/`: pass after formatting `tests/test_mahw.py`. `mypy backend/`: Success, 392 files (fixed 3 `no-any-return`).
- pytest (my files, Qira'ah, Mahw, Daftar, personal agents, Tadbir, API reference, dynamic tool catalog, chat SSE) under `pytest.lock`: 511 passed. With `MIZAN_DATA_DIR=/proc/mizan-nope`: 510 passed, 1 failed, the known `test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`.
- Frontend: typecheck 0, lint 0 (colour ratchet 1487/1487), vitest 0 (93 files), `test:utils` 0, build 0, size 0.
- Playwright `my-context.spec.ts`, ports 8810/4220, desktop and phone: 6 passed. `playwright.cloud.config.ts` deleted, not committed; `dist-e2e` and `test-results` are gitignored.
- `forge verify --base origin/main`: see the end of this section.
- API reference regenerated: 479 routes, no new route since the merge; CLAUDE.md says 479.

### Libraries
None added. PyMuPDF and Qira'ah's reader already exist; retrieval is `core/adaptive` BM25 plus recall's information rule (no embeddings; vector index not built, measure first).

### Decisions
D-0430 PDFs only through Qira'ah's reader. D-0431 retrieval by information rule + BM25, no embeddings. D-0432 Satr/Amanah at save boundary for every stored text a model sees. D-0433 Mahw keeps files, erases a chat's citations. D-0434 `/library/knowledge` stays admin-only, others go to My knowledge; version has no follows-default flag.

### Security notes
Every `/api/my/*` and version/preview route is owner-checked (another person's id is 404, tested). Knowledge text is Amanah-fenced and never chooses an action; Satr covers prompts, instructions, passages (in the model block and stored citations) and agent history; instructions refused 422 when they try to override rules or hold a secret; scripture never from these. Sizes bounded (20 MB/file, 1M chars/file, 3M chars in all, 100 files/100 MB default, 200 prompts of 8,000, 1,500-char instructions, 100 versions) and every list paged. PDFs in a hardened process, one per person. Known limit: restoring a version of an agent that followed the default model pins that model until set to follow again (D-0434).

### Changes needed in files other PRs own (exact)
1. `frontend/src/features/settings/SettingsLayout.tsx` (PR C), USER list: add `{ to: "/settings/personal", label: "Personal" }` and `{ to: "/settings/prompts", label: "Saved prompts" }`.
2. `frontend/src/features/chat/Composer.tsx` (PR B), the "/" list: `const { prompts } = useSavedPrompts();` and append `...promptItems(prompts, slashWord)` to `slashItems`; picking one calls `actions.setInput(item.text)`, first asking for each variable via `promptsApi.fill(item.id, values)` when `item.variables` is not empty (all in `features/context/useSavedPrompts.ts`, `api.ts`).
3. `frontend/src/features/agents/AgentModal.tsx` (PR D): render `<TryAgent definition={{agent_id, name, type, provider, model, system_prompt, settings}} />`, `<AgentHistory agentId userId onRestored />` and `<KnowledgeManager scope={`agent:${id}`} bare />` (Knowledge picker).
4. `backend/security/erasure.py` (PR C, account deletion): call `personal.store.erase_all(owner)` and `agents.agent_versions.erase_all(owner)`.
5. `perception/qiraah.py` (PR E, on main): my edit is minimal and backward compatible (`_run_reader` factored out, `read_pdf_pages`, reader's third argv `pages:<chars>:<max_pages>`); existing `test_qiraah.py` passes unchanged.

### Owner-only steps
None. (No settings to flip; `MIZAN_MY_KNOWLEDGE_FILES`/`_MB` default to 100.)

### Open items / Next
- The four wiring items above are the merger's; until they land, saved prompts are not in the composer's `/` list and an agent's Try/History/Knowledge are not in its editor (components and specs exist).
- Restore pinning for follow-default agents (D-0434).
- Main is ahead (`3ab0a47`): merge once more before the PR; regenerate the API reference and recount routes then.
- Vector index for large libraries: not built.

### Update after a second merge of main (same day)
Main moved to `3ab0a47` (PR #89 phone). `forge verify --base origin/main` against a base my branch had not merged reported removed phone tests and pytest INCOMPLETE (its own 10-minute limit), so I merged main again (`46b20da`; conflicts in decisions, CHANGELOG, CLAUDE.md, `agents/base.py`, API reference kept both sides; 494 routes, `~14.8k` lines). After it: ruff, ruff format, mypy (403 files) clean; pytest on my suites + phone tests 995 passed; frontend typecheck, lint, vitest, test:utils, build, size 0; Playwright my-context + smoke 25 passed; `forge verify --base origin/main` with `FORGE_VERIFY_TIMEOUT_MS=2700000` (the full pytest takes about 15 minutes, over the default 10): **PASS** (pytest, frontend and vscode-extension suites pass; provenance run 7300c3d3). `forge docs sync`: clean. `forge handoff` written. Last SHA `46b20da`. Nothing pushed.

## Review fixes and wiring (12 Dec)

### Review fixes (`321363c`), each test first (log `prq-fail-review.log`)
1. **UTF-16 Word file bypassing the DOCTYPE/entity refusal** (`personal/knowledge.py`): the `<!DOCTYPE|ENTITY` byte check could not see UTF-16 text. Failing first: 5 of 9 parametrised cases (UTF-16 with BOM, LE/BE with BOM, LE/BE without BOM) did not raise. Fix: `document.xml` is read only as UTF-8; a UTF-16/32 BOM, a NUL byte or an `encoding=` other than UTF-8 in the declaration is refused (415 `unreadable_file`) before the declaration check. UTF-8 with BOM still reads (own test); UTF-32 and a declared UTF-16 are in the table.
2. **File name with `\n`, `\r`, `\x0c` in the prompt**: `_name` kept them and `_knowledge_block` printed the name as its own line. Failing first (the new test). Fix: `_name` now turns every control and line-break character (C0, C1, U+2028/9) into a space and collapses; `knowledge.one_line()` does the same where a name is shown (prompt header and cited `file`), so rows saved before the fix are cleaned too. The name is one line in the header and also the label of Amanah's fence.
3. **Oversize attached PDF vs the raised stdin cap**: already refused at `MAX_BYTES` (10 MB) in `qiraah.read` before any process starts; none of the tests proved that no reader starts, so I added `test_an_oversize_pdf_is_refused_before_the_reader_runs` (the reader is patched to fail if started). Passed at once (a regression guard, not a fix).
4. **Preview charged through Iqtisad**: it is (the person's principal is bound for the request, so `iqtisad.admit` in the provider charges them). Added `test_a_preview_is_charged_to_the_person_through_iqtisad_like_a_chat` (spend recorded under the person) and `test_a_preview_stops_when_the_persons_spending_limit_is_reached`; both pass at once (regression guards).
Gates for this commit: ruff, ruff format, mypy (403 files) clean; pytest (my_context, my_context_api, qiraah, mahw, daftar, chat_sse) 215 passed under a fresh `MIZAN_DATA_DIR`.

### Merge of main `1dc0c7e` (C, accounts) (`962ba9a`)
Conflicts kept both sides: decisions (main's D-0417/0418 first, D-0430..D-0434 after), CHANGELOG, `mock-server.mjs` (main's `accountRoutes`, then `/api/my/*`), CLAUDE.md. Router: I took main's `RequireAdminPage` on `/library/knowledge` (its `adminOnly.spec` lists the guarded pages) and dropped my `ServerKnowledge` redirect; D-0434 reworded. API reference regenerated: 506 routes; CLAUDE.md says 506 and ~15.6k lines; colour ratchet 1486 of 1486 allowed (unchanged).

### Wiring (`a9c9846`)
- `backend/security/erasure.py`: steps `my knowledge` (`personal.store.erase_all`) and `agent history` (`agent_versions.erase_all`) in the "Later stores" block, before the private folder. Test first: `test_my_context_has_its_own_steps_before_the_private_folder` failed (`'my knowledge' not in STEPS`, `prq-fail-erasure.log`); STORES gained a "my context" case (seed, count) used by the per-store, all-together and sweep tests. `docs/accounts.md` renumbered (new 27, 28; private folder is 29 … write-ahead logs 33).
- `SettingsLayout.tsx`: Personal and Saved prompts after Phone (the existing spec wants Phone right after Channels); spec added.
- `Composer.tsx`: `useSavedPrompts` + `promptItems` in the "/" list; picking one puts its text in the composer with `{{values}}` left to edit (the fill-dialog route was not wired; nothing is sent). e2e checks it.
- `AgentModal.tsx`: "Try it before saving" for every agent; "Files for this agent" (scope `agent:<id>`) and "History" (restore closes the dialog) for an agent you may edit. Spec added with the three components stubbed.
- Browser tests: `my-context.spec.ts` gained the menu test and the "/" list check.
### Gates
ruff/format/mypy clean; pytest account-deletion + my-context + api reference + daftar 123 passed; frontend typecheck, lint, vitest (all), `test:utils`, build, size 0; Playwright my-context + smoke 27 passed, and with my-agents + composer 41 passed (desktop and phone). Pytest with `MIZAN_DATA_DIR=/proc/mizan-nope` and `forge verify` results are below.
