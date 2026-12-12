# Help and pages for everyone

What a person who is not an administrator finds in MIZAN's web app, and the Help page
that tells them what MIZAN can do.

## The Help page

`/help`, **Help** in the sidebar (`frontend/src/pages/HelpPage.tsx`). It has two parts.

**Four kinds of work.** Each has one sentence and a button, **Start this chat**, that
opens a new chat with an example request in the message box. Nothing is sent until the
person sends it, so they can change the example first.

| Kind | What it means |
|---|---|
| A long task with a result | Research, compare and write it up; the run goes on if the tab closes, and a device notice can say when it is ready ([bab.md](bab.md)). |
| Coding on a project | MIZAN writes and runs code in the person's project, shows a preview and asks before it changes files ([agentic-coding.md](agentic-coding.md)). |
| An agent you build | An agent of their own, with its instructions, tools and the moments it asks ([personal-agents.md](personal-agents.md)). |
| An agent that works alone | A watcher that runs a task daily, around a prayer or when a page changes; anything it would change waits ([muraqabah.md](muraqabah.md)). |

**What MIZAN checks**, in plain words with each check's name:

| Name | In plain words | Document |
|---|---|---|
| Ahl al-Dhikr | Claims about the world are looked up in Wikipedia or on the web, and the answer shows which a source supports or contradicts. | [ahl-dhikr.md](ahl-dhikr.md) |
| Sidq | Quran and hadith text comes from the source, never the model's memory; a changed quote is replaced and wrong sums corrected. | [sidq.md](sidq.md) |
| Sakk | Every action MIZAN takes or holds gets a signed receipt (Settings → Receipts). | [sakk.md](sakk.md) |
| Mahw | Deleting a chat erases it everywhere MIZAN kept something from it, with a record of what was removed. | [mahw.md](mahw.md) |
| Muraqabah | Watchers' notices are held during salah, from 5 minutes before each adhan until 20 minutes after it. | [muraqabah.md](muraqabah.md) |

## Pages for everyone

Every page either works for a person without the administrator role or says, in words,
that it is for administrators. A page that is wholly theirs is wrapped in
`RequireAdminPage` (`frontend/src/app/adminOnly.tsx`, listed in `ADMIN_ONLY_PAGES`), which
shows "Only an administrator can open this" with a way back to the chat; the Tasks
section's tabs for Background jobs and Queue are offered to administrators only.

| Page | For a person who is not an administrator |
|---|---|
| Library → Memory | Their own notes, preferences, summaries and what MIZAN learned; the administrator's knowledge records (`/api/memory/*`) are neither loaded nor shown. |
| Library → Knowledge, Notebooks | "Only an administrator can open this". |
| Library → Documents, Writing, Inbox | Their own, as before. |
| Tasks → Watchers, Calendar | Their own, as before. |
| Tasks → Background jobs, Queue | Not offered as tabs; the address says it is for administrators. |
| Agents → Your agents, Standup | Their own agents and runs. |
| Agents → Majlis | The page says it is for administrators. |
| Settings → Channels | Their own links (this device, Telegram, Slack, email, WhatsApp); the server's bots and gateway state are for administrators. |
| Settings → Skills, Connectors, Spending, Receipts, Oversight, Appearance | Their own parts; the administrator's sections stay hidden. |

Headings say what a page is in plain words, with MIZAN's own name muted beside it
(`frontend/src/app/PageTitle.tsx`): Memory · Daftar, Watchers · Muraqabah, Spending ·
Iqtisad, Receipts · Sakk.

When the server refuses a request because only an administrator may make it (403 with
"Administrator role required" or no reason), the page reads "Only an administrator can
open this." (`apiErrorMessage` in `frontend/src/hooks/useApi.ts`); a 403 with its own
reason keeps that reason.

## When something fails

- A page that throws shows "This page stopped working" with one sentence and two
  buttons, **Reload** and **Go to chat**; the error is folded under "Details for a
  report" (`frontend/src/app/ErrorBoundary.tsx`).
- While the browser is offline a banner says so, and that a run already started keeps
  going on the server (`frontend/src/app/OfflineBanner.tsx`).
- When a spending limit stops a message, the message links to Settings → Spending; when
  it is the server's limit for everyone (`budget.scope: "server"`), it says so rather
  than speaking of the person's own limit ([iqtisad.md](iqtisad.md)).
