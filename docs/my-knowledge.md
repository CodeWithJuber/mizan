# My knowledge, custom instructions and saved prompts

Your own context, kept private to you and under your control. MIZAN reads it for your chats and for nobody else's.

| What | Where | What it does |
|---|---|---|
| **My knowledge** | Library → My knowledge (`/library/my-knowledge`); a project's settings has "Files for this project" | Files you give MIZAN once: PDF, Word (`.docx`), Markdown, CSV and text |
| **Custom instructions** | Settings → Personal (`/settings/personal`) | What MIZAN should know about you, and how it should answer, in every chat |
| **Saved prompts** | Settings → Saved prompts (`/settings/prompts`) | Prompts you write once and use by typing `/name` in a chat; `{{value}}` marks what changes |
| **Try an agent before saving** and **history** | Agent editor | Ask a changed agent one question without saving it; see every change to an agent and put one back |

## My knowledge

A file has one **scope**: `me` (every chat of yours), `agent:<id>` (only chats with that agent) or `project:<id>` (only chats on that project). The agent's knowledge picker and a project's settings use the same list, narrowed to their scope.

- **Reading.** Text, Markdown and CSV are decoded. A Word file is unzipped to `word/document.xml` alone and refused if it declares a DOCTYPE or an entity. A PDF's text layer is read page by page in Qira'ah's reader process ([basar.md](basar.md#documents-in-a-chat)): CPU and time limits, one at a time per person, so a hostile PDF cannot take the API down (503 `document_busy` when your other file is still being read). Nothing in a file is ever run.
- **Passages.** The text is cut into overlapping passages kept with their page. For a question, MIZAN keeps a passage only if it holds more than half of the information of the question's distinctive words (the rule recall uses, `ahl_dhikr.information`), then ranks the rest by BM25. A question that shares only common words with a file finds nothing, so a file never leaks into an unrelated answer.
- **Outside text is data.** The passages reach the model fenced by Amanah ([amanah.md](amanah.md)). A sentence in your file that tells the AI to do something is shown to it as text to read, never as an instruction, and cannot choose an action. Passages and file text are covered by Satr, so a key or token inside a file does not reach the model or a stored citation.
- **Cited.** An answer that used your files says so under it: "N from your files", with each file's name, page and the passage shown. The citations are saved with the answer.
- **Limits** per person: `MIZAN_MY_KNOWLEDGE_FILES` files (default 100) and `MIZAN_MY_KNOWLEDGE_MB` megabytes of originals (default 100); one file at most 20 MB and 1,000,000 characters of text (the rest is not read, and the file says so); 3,000,000 characters of text in all. Over a limit: 413 `knowledge_full`.
- **Only retrieval, no model.** MIZAN finds passages with its own BM25 and the information rule above. It builds no embedding index, so it sends your file's words to no service.

### Forgetting

- **Remove a file** (`DELETE /api/my/knowledge/{id}`): the file, its passages and its Daftar entry are erased (the database uses `secure_delete`). Removing an agent or a project erases that scope's files too.
- **Erase a chat** (Mahw, [mahw.md](mahw.md)): the chat's messages, and with them the passages cited under its answers, go. The files stay, and the receipt says so and where to remove them.
- **Delete your account**: every file and passage goes with `personal.sqlite3` (`personal.store.erase_all`, called by account erasure).
- **Learning off or a stateless chat**: your files and instructions are not read.

## Custom instructions

Two boxes of at most 1,500 characters each: what MIZAN should know about you, and how it should answer. They go to the model after MIZAN's own rules and before an agent's persona, and only into answers written in words for you (Lisan's `express` and `answer_from_sources`), never into a task MIZAN does itself. A switch turns them off without deleting them.

- An instruction that reads as an attempt to override MIZAN's rules ("ignore the rules above") is refused in plain words (422 `instructions_refused`) and not saved. This is Amanah's `beyond_instructions` check, applied to what you save.
- A key, token or password in them is refused (422, Satr), so you do not store a secret where every answer would carry it.
- They cannot make MIZAN quote the Quran or a hadith: scripture text never comes from the model ([sidq.md](sidq.md)), whatever the instructions say.
- Not read in stateless chats or evaluations.

## Saved prompts

`/weekly-report` in a chat's composer lists your prompts. A name is small letters, digits and hyphens; a name MIZAN already uses for a command is refused (422 `reserved_name`; a name you already have is 409 `prompt_name_taken`). `{{week}}` and `{{team}}` mark values: the app asks for each, `POST /api/my/prompts/{id}/fill` fills them, and the text goes into the composer (never sent by itself). At most 200 prompts of 8,000 characters. A key or token in a prompt is refused (422 `prompt_has_secret`).

The saved-prompts page's "Use in a new chat" starts a new chat with the filled text in the composer. The composer's `/` list itself is wired by `useSavedPrompts` (see `features/context/useSavedPrompts.ts`).

## Agent preview and history

- **Try it** (`POST /api/agents/preview`): the unsaved agent as it stands in the editor answers one message. It runs stateless (nothing learned, nothing remembered), in plan mode (no tool changes anything), under your spending limits, and only for an agent you may see (404 otherwise). The answer shows the model, cost and what it used.
- **History** (`GET /api/agents/{id}/versions`): every change to an agent you own (create, edit, model change, restore) is kept, 100 versions, each with who changed it and a field-by-field diff. A key or token that appeared in an instruction is covered in what is shown. **Restore** (`POST .../versions/{n}/restore`) puts a version back as a new change, so a restore can itself be undone. Restoring brings back the version's model too when its provider can start here (`model_kept: true` says it could not, and the current model stays). A version does not record that an agent followed MIZAN's default model, so restoring one with a different model pins that model until you choose "use MIZAN's default model" again.

## API

All under `/api/my/*` are yours alone; another person's id is always 404, never 403.

| Route | What it does |
|---|---|
| `POST /api/my/knowledge` | Multipart `file` + `scope` (default `me`). The same file twice answers `duplicate: true`. |
| `GET /api/my/knowledge?scope=&limit=&offset=` | Your files, paged, with usage and limits. |
| `GET /api/my/knowledge/passages/{id}` | The passage a citation names. |
| `POST /api/my/knowledge/{id}/reindex` | Read the file again (after a change in how MIZAN reads). |
| `DELETE /api/my/knowledge/{id}` | Remove it. |
| `GET` / `PUT /api/my/instructions` | `{about, style, enabled}`. |
| `GET` / `POST /api/my/prompts`, `PUT` / `DELETE /api/my/prompts/{id}` | Saved prompts, paged. |
| `POST /api/my/prompts/{id}/fill` | `{values}` → `{text}`. |
| `POST /api/agents/preview` | Try an agent; see above. |
| `GET /api/agents/{id}/versions`, `POST /api/agents/{id}/versions/{n}/restore` | History and undo. |

## Storage

`$MIZAN_DATA_DIR/private/<sha256(owner)>/personal.sqlite3` (files, passages, instructions, prompts) and `agent_versions.sqlite3`, beside your other private stores. Both appear in Daftar ([daftar.md](daftar.md)).
