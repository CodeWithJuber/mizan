## What and why

Your own context: MIZAN now knows what you give it, privately and under your control.

- **My knowledge**: files (PDF, Word, Markdown, CSV, text) kept per person in their own store, scoped to every chat, one agent or one project; found again by MIZAN's own information rule plus BM25 (no embeddings), fenced by Amanah, covered by Satr, cited under the answer ("N from your files"). PDFs are read in Qira'ah's reader process, never in the API.
- **Custom instructions** (Settings → Personal) and **saved prompts** (Settings → Saved prompts, `/name` with `{{values}}`).
- **Try an agent before saving** and **agent history with undo**.
- Every route is owner-only (another person's id is 404); Daftar lists and forgets each item; Mahw keeps files and erases a chat's citations (and says so); account erasure has two hooks to call.

Docs: `docs/my-knowledge.md` (new), `personal-agents.md`, `daftar.md`, `mahw.md`, CHANGELOG, CLAUDE.md. Decisions D-0430 to D-0434.

Not wired (files owned by other open PRs; exact changes are in the builder's report): Settings nav entries, the composer's `/` list, the agent editor's Try/History/Knowledge, account erasure.

## How it was checked

- `ruff check`, `ruff format --check`, `mypy backend/` pass (392 files).
- pytest on the touched suites plus API reference, dynamic tool catalog and chat SSE: 511 passed; with an unwritable data directory 510 passed and the known `test_workspace_selection_is_authorized_before_execution_and_bound_for_tools` fails.
- Frontend: typecheck, lint (colour ratchet unchanged), vitest (93 files), `test:utils`, build, size budget all pass.
- Playwright `e2e/my-context.spec.ts` on desktop and phone with axe: 6 passed (an axe finding on a button's accessible name was fixed on the way).
- Each feature has a test that failed first (missing function or UI) before the code.

## Checklist

- [x] The tests, lint and typecheck pass locally.
- [x] A change in behaviour updates its document under `docs/`.
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] No new third-party code or data.
- [ ] I have signed the CLA (the CLA check asks on the first pull request).
- [x] AI tool wrote this change, with the owner directing: the description says so.
