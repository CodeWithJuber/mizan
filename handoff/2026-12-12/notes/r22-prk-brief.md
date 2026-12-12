# PR K: Share links

Worktree `/home/user/wt/mizan-share`, branch `ccr-7b6d230e-z77qst-share`, ports 8779/4189.
Read `r22-common.md` first; its rules bind you.

## What a person gets
A public, read-only link to a chat, one answer, or a file, that anyone can open without an account,
and that the person can revoke at any time.

## Design
- **Snapshot, not live.** Sharing freezes a copy at that moment (like ChatGPT and Claude). The person
  can update the snapshot or revoke it. Later messages in the chat are not shared.
- **What a snapshot holds.** The messages' text, the plain-words tool steps ("Searched the web for
  …"), sources and Isnad grades, Sidq corrections, images in those messages. **Never** tool
  parameters or raw results, hidden reasoning, system prompts, memory recalls, connector names'
  secrets, approval fingerprints, or anything from another chat. Run every string through Satr
  (`security/satr.py`) before it is stored. Quran and hadith passages stay exactly as stored (they
  came from the source); never passed through a model again.
- **The link.** A 128-bit capability code, stored only as SHA-256 (the pattern of Bab's link codes,
  `gateway/store.py`, and the panel invite, `/api/public/panel/{code}`). Optional expiry (1 day, 7,
  30, never), view count, revoke. Public route `GET /api/public/share/{code}` (Wali rate limit, no
  login, `X-Robots-Tag: noindex`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`), and a
  page `/s/<code>` rendered outside the app shell the way `/reliability` and the panel invite page are
  (`frontend/src/main.tsx`). Images in a snapshot are served through the share code only.
- **Owner routes:** `POST /api/shares` (chat id, optional message id or file id, expiry),
  `GET /api/shares` (paged, the person's own), `PATCH /api/shares/{id}` (update snapshot, expiry),
  `DELETE /api/shares/{id}`. Another person's share is 404.
- **Records.** Each share, update and revoke is a Sakk receipt. Mahw erasing a chat revokes and
  erases its shares (`memory/mahw.py`, add a store to its list); account deletion erases all (write
  the hook for `security/erasure.py`, PR C's, into your report).
- **Files.** A file shares the file (download) plus its name. PR J's decks and sites will reuse this
  mechanism: keep the kinds extensible (`kind: chat | message | file`), and say in the docs how a new
  kind is added.

## UI
- A Share dialog component (`features/share/ShareDialog.tsx`): what will be shared (a preview of the
  snapshot), expiry choice, Create, copy link, a plain warning that anyone with the link can read it.
- Settings → Privacy (or Library → Shared links if that fits the nav better): the list of the
  person's links with views, expiry, update, revoke.
- The entry points live in files other PRs own: the chat header menu (`ChatHeader.tsx`, PR D) and the
  per-answer menu (`ChatMessage.tsx`, PR B). Write those two small wiring changes into the report.
  So it is usable before they merge, add a "Share this chat" action on the chat's row in the shared
  links page's "New link" picker (choose a chat from the person's sessions list).
- The public page: readable, light and dark, phone first, right-to-left text right, a header saying
  it is a shared snapshot and its date, no app chrome, no links into the app except "Made with MIZAN".

## Tests (first)
Snapshot contains no tool params, no system prompt, no other chat's text (seed secrets and check
they are absent); Satr scrubs a secret in an answer; expired and revoked links give 404 (not 410: do
not reveal that a link existed); another person cannot list, update or revoke; the code is not stored
in clear; images only through the code; Mahw erases; rate limit on the public route; view counted
once per request. Playwright (desktop, phone, axe): create a link, open `/s/<code>` signed out, revoke,
see it gone.

## Docs
`docs/sharing.md` (new), `docs/mahw.md`, `docs/sakk.md`, `docs/api-testing.md` (public route),
CHANGELOG, CLAUDE.md, API reference.
