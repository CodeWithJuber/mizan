# PR Q: Your own context (knowledge, instructions, saved prompts, agent history)

Worktree `/home/user/wt/mizan-context`, branch `ccr-7b6d230e-z77qst-context`, ports 8785/4195.
Read `r22-common.md` first; its rules bind you. This absorbs PR D2.

## What a person gets
1. **My knowledge.** Upload files (PDF, text, Markdown, CSV, docx) once and MIZAN uses them in every
   chat, or only with one agent, or only in one project. Today knowledge upload is admin-only
   (`/api/knowledge/*` is in `_ADMIN_PREFIXES`, `backend/knowledge/ingest.py`).
2. **About me and how to answer.** Account-wide custom instructions in Settings.
3. **Saved prompts.** Name a prompt once ("weekly-report"), reuse it by typing `/weekly-report`.
4. **For an agent:** try it before saving, and see its edit history with undo.

## 1. Knowledge per person, agent and project
- New owner-scoped routes (not under `/api/knowledge`, which stays admin): e.g. `/api/my/knowledge`
  with `scope = me | agent:<id> | project:<id>`; upload, list (paged), delete, re-index. An agent or
  project must be the person's own (404 otherwise).
- Storage per owner (`private/<sha256(owner)>/knowledge/`), text extracted (reuse PR E's reader if it
  has merged by the time you need it; otherwise the libraries main already has; never execute
  anything in a file), chunked, indexed for retrieval (reuse MIZAN's BM25 in `core/adaptive.py`;
  a vector index only if one already runs per owner). Limits per person (files, MB) as settings.
- Retrieval in a run: the chunks that match the request from the person's, the agent's and the
  project's knowledge, **fenced by Amanah** as data, cited as sources under the answer (file name and
  passage). An injected instruction in a file never steers the run (test it).
- Mahw and account deletion erase it; Daftar lists it under the person's data.
- UI: Library → Knowledge for ordinary people (the admin page stays where it is); the agent dialog's
  knowledge picker and the project's knowledge tab are in files other PRs own (`AgentModal.tsx`, PR D):
  build the picker component and write the wiring into the report; the project tab is in `pages/code/`
  (not owned): add it there.

## 2. Custom instructions
- Settings → Personal: "What should MIZAN know about you?" and "How should MIZAN answer?" (length
  caps), on/off. Scanned by Amanah when saved (an instruction aimed at overriding MIZAN's rules is
  refused with the reason). Added to the system prompt **after** MIZAN's rules and scripture rules,
  never above them, for the person's chats and their agents; an agent's own persona comes after it.
  Not used in stateless runs or evaluations. Find the prompt builder (`agents/base.py`
  `_build_system_prompt`, `tadbir/lisan.py` persona) and keep the change small.

## 3. Saved prompts
- Store per owner: name (slug), text, optional variables `{{name}}`. Routes CRUD, paged.
- The composer's "/" list is a fixed list inside `Composer.tsx` (PR B's). Do not edit it: add
  `GET /api/my/prompts` and a small hook `useSavedPrompts()`, and write the two-line change to the "/"
  list into your report. Also make them usable now from Settings → Saved prompts with "Use in a new
  chat" (opens a new chat with the text filled in).

## 4. Agent: try before saving, edit history
- `POST /api/agents/preview`: run one message against an unsaved agent definition (stateless, no
  memory written, charged like a chat, same checks as a saved agent).
- Each saved change of an agent's definition is kept as a version (who, when, a diff of fields);
  `GET /api/agents/{id}/versions` (paged), `POST /api/agents/{id}/versions/{v}/restore`. Owner only;
  shared agents' history visible to admins. Store it beside `agents/agent_settings.py` (not
  `memory/dhikr.py`).
- UI for both lives in `AgentModal.tsx` (PR D): build `features/agents/TryAgent.tsx` and
  `AgentHistory.tsx` as components, test them, and write the wiring into the report.

## Tests (first)
Upload and retrieve per scope; another person's agent or project scope is 404; an injected file
cannot start a tool or change the answer's rules; citations point at the right passage; limits hold;
Mahw and deletion erase; instructions come after the rules (inspect the built prompt), are refused
when they try to override them, and are absent in stateless runs; saved prompt variables fill in;
preview writes nothing to memory; restore brings back the old fields and is itself a new version.
Playwright (desktop, phone, axe): upload a file and see it cited; set instructions; save and use a
prompt.

## Docs
`docs/my-knowledge.md` (new), `docs/personal-agents.md`, `docs/daftar.md`, `docs/mahw.md`,
CHANGELOG, CLAUDE.md, API reference.
