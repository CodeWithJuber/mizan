# Tasks and files

Give MIZAN a task, come back to what needs you, and keep what it made. This page covers
the **Tasks** home, **Library → Files**, documents attached in a chat and **Save as
document** under any answer.

## The Tasks home (`/tasks`)

Open it from **Tasks** in the sidebar (the fifth of its seven places), or go to `/tasks`.
A row of tabs at its top, the same on every automations page, leads to **Watchers**,
**Calendar** and **Schedules** in one click, and back to **Tasks** in one more.
Administrators also see **Background jobs** (`/automations/tasks`: a job for one agent
over the live connection) and **Queue** (`/automations/queue`); no one else does, as only
administrators may use them. Tasks stays highlighted in the sidebar on all of these pages,
and every `/automations/*` address works as before (bookmarks, an old saved tab, links in
notifications). On a phone the sidebar is a drawer behind the menu button, and the tab row
wraps onto a second line rather than scroll sideways (`app/TasksSection.tsx`,
`app/SidebarPlaces.tsx`).

- **The task box.** Type what MIZAN should do and press **Start** (or Ctrl/⌘ + Enter).
  A new chat opens and the task is sent as its first message, once. The task travels in
  the page's router state, never in the address, so a reload does not send it again,
  and `?new=1` leaves the address once the chat is set up (`features/chat/ChatPage.tsx`).
  A run still streaming in another chat goes on; the task is never sent into it.
- **Your tasks**, grouped by what they need. Each row opens its chat at `/chat/<id>`,
  and the address stays there while that chat loads, so a reload opens it again. A chat
  that is gone, or not yours, is replaced by a new chat at `/chat`, unless you have
  already left the chat page or sent a message in it while it loaded: that message stays,
  with its answer or the server's refusal in its own words.
  - **Needs you**: a run waiting for your approval or your answer.
  - **Working**: any other run still going (working, waiting on a sub-agent, quiet,
    blocked).
  - **Done**: every other chat, newest first, with how its latest run ended when Katib
    recorded it in the last 12 hours (Finished, Failed, Stopped, Interrupted).
- **Where it comes from.** The chats are the sidebar's own list (`GET
  /api/chat/sessions/list`, **Show more** pages through it); what is live comes from
  Standup (`GET /api/standup`, read every 5 seconds while the page is visible). A
  sub-agent's run is part of its caller's. A run whose chat is beyond the loaded page is
  still listed, titled by its request. The grouping is pure code in
  `features/tasks/logic.ts`, no model.
- **Nothing yet.** The page says so and points at the task box. If Standup cannot be
  read, the page says a working task may show as done, and keeps trying.

## Library → Files (`/library/files`)

What your agents made in chats (artifacts, each with its versions) and the answers you
saved as documents (Writing), newest first, a page at a time.

- **Preview.** Text and code, Markdown, images, and web pages. A web page runs in a
  sandboxed frame without `allow-same-origin`, so its scripts cannot reach your session,
  cookies or storage (the frame the chat's artifacts use, `components/ArtifactPreview.tsx`).
  An artifact's earlier versions are a choice in **Version**; a web page or Markdown can
  also be shown as **Source**.
- **Download** saves the version shown: an image as itself, a saved document as
  `<title>.md`, anything else as text under a name with its kind's extension.
- **Open the chat it came from** shows only while that chat is still yours; a chat
  deleted since (Mahw) is not offered. A saved document also has **Open in Writing**.
- **Owner only.** `GET /api/files` lists only your own artifacts and documents; the
  previews read them through the routes that already check the owner (`GET
  /api/artifacts/{id}/versions`, `GET /api/writing/{id}`), so another person's file is
  404 and never listed (`tests/test_files.py`).

### `GET /api/files`

| Parameter | Meaning |
|---|---|
| `limit` | 1–100, default 30 |
| `offset` | 0–5000, default 0 |

Answer: `{files, limit, offset, next_offset}`. Each file is `{kind: "artifact" |
"document", id, title, type, language, version, chat_id, chat_open, updated}`. `type` is
an artifact's kind (`code`, `html`, `markdown`, `image`) or `markdown` for a document;
`version` is an artifact's latest version (none for a document). `next_offset` is null
at the end. When your Writing store cannot be read, the artifacts are still listed and
the answer says `documents_unavailable: true`.

The two stores are merged by time (`backend/api/files.py`): each is read for
`offset + limit + 1` rows, then sorted together. Artifacts are dated to the second and
documents to the microsecond, so two files made within the same second may be listed in
either order.

## Documents in a chat

Attach a PDF, a plain text file, Markdown or CSV with **Attach images, documents or
audio** in the message box. MIZAN reads it on its own server and gives the model its
text beside your message (Qira'ah, `backend/perception/qiraah.py`). The details are in
[Basar](basar.md#documents-in-a-chat).

- At most 4 documents per message, each at most 10 MB, and at most 36 MB of images and
  documents together.
- What a file is comes from its bytes, not its name. A PDF is read in a bounded process
  of its own, so a file built to take the server's time or memory is refused in
  seconds.
- A scanned PDF (pictures of pages, no text) is refused in plain words: there is no OCR
  yet. Word, Excel and PowerPoint files are refused too, in the message box by their
  name and on the server by their bytes. Save them as PDF, or paste the text.
- A document is something to read, never a request: code, a sum, a schedule or
  "remember that…" inside it is never run, scheduled or saved as a note. Only your
  own words decide what MIZAN does.
- The message keeps each document's id and name; the text stays on the server once
  the message is saved, and is erased with the chat.

## Save as document

**Save as document** is under every finished answer of your own chat, not only Deep
research answers. It keeps the answer as a Writing document (`POST
/api/writing/from-chat`), with:

- the research sources, when the answer had them;
- **Sources asked**: each claim Ahl al-Dhikr found a source for, or a source saying
  otherwise, with the source linked when it is a web address, and how many claims no
  source settled;
- **Checks**: what Sidq corrected, removed or flagged in the answer;
- **Isnad**: each claim's grade.

The document opens in Library → Writing and is listed in Library → Files.

## Not yet

- Word, Excel and PowerPoint files, and scans (OCR).
- A limit on a message's raw size in MIZAN itself. The 36 MB count runs once the request
  is parsed; until then the proxy in front of MIZAN bounds it, nginx's
  `client_max_body_size 50M` in `docker/nginx.conf` and `docker/nginx-nossl.conf`
  ([Basar, Limits](basar.md#limits)).
- Making slides, spreadsheets or Word/PDF files, and publishing a page.
- Sharing a file from Library → Files. Share links ([Share links](sharing.md)) can share an
  artifact of a chat, but nothing on the Files page starts one yet.
