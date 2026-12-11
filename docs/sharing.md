# Share links: a read-only snapshot anyone with the link can open

A share link lets a person show a chat, one answer, or a file to someone who has no MIZAN
account. The link opens a frozen copy, a **snapshot**, taken when the link was made. Later
messages are not added until the owner updates the snapshot, and the owner can turn the link
off at any time, after which it never opens again.

Code: `backend/sharing/` (`store.py` keeps links, `snapshot.py` builds what a link shows),
the `/api/shares*` and `/api/public/share/*` routes in `backend/api/main.py`, and in the web
app `features/share/` (the dialog and the snapshot view), `pages/SharedLinksPage.tsx`
(Library → Shared links, `/library/shared`) and `pages/SharePage.tsx` (the public page at
`/s/<code>`, rendered by `main.tsx` outside the app). Decisions D-0087 to D-0092 in
`.forge/decisions.md`.

## What a link shows, and what it never shows

A snapshot is built field by field from what the chat stored. Nothing is copied whole, so a
field added to messages later is not shared until someone adds it here on purpose.

| Shown | Never shown |
|---|---|
| Each message's text (the question and the answer) | Tool inputs and raw tool results |
| Images attached to a message, fetched only through the link's own code | Hidden reasoning, system prompts, Lisan's prompts, model usage |
| The answer's tool steps in plain words ("Searched the web", "Ran Python code", "Used a connected app"), with how many times and whether one failed | Which connector it was, or what was searched for |
| Sources the answer cited (title and web address) | Memory recalled from other chats, Daftar notes, hand-offs |
| Isnad grades of the answer's claims | Connector secrets, approval prompts, held-action fingerprints |
| The Truth Gate's corrections (Sidq) and what MIZAN's sources said (Ahl al-Dhikr) | Amanah's findings, Sakk receipts, other chats |

Rules that hold for every snapshot:

- **Satr first.** Every string passes through Satr (`security/satr.py`) before it is kept, so
  a key or a token that appeared in an answer is shown as `[redacted:<kind>]`.
- **Scripture as stored.** Quran and hadith passages are kept exactly as the chat stored them
  (they came from the source); Satr changes no Arabic, and no model ever reads or rewrites a
  snapshot.
- **Plain words for steps.** A run's steps come from its Katib record (`security/katib.py`
  `replay`): the tool's name is turned into words (`snapshot.step_words`), bookkeeping tools
  (to-dos, skill reads, compaction) are left out, and every connector tool reads "Used a
  connected app".
- **Bounded.** A chat snapshot keeps its latest 500 messages and at most 1,000,000 characters
  of text; earlier ones are counted ("12 earlier message(s) are not in this snapshot."). Each
  answer keeps at most 30 steps and 50 claims, sources or corrections.

On the public page, the answer's Markdown is shown with two limits: a link is a link only when
it is an `http(s)` address (opened with `rel="noopener noreferrer nofollow ugc"` and no
referrer), and a picture written into the text by address is never loaded (it reads
"[picture…, not loaded here]"), so opening a link tells no outside server who read it.

## Kinds

| Kind | Made from | The public page shows |
|---|---|---|
| `chat` | `chat_id` | every message (see the bounds above) |
| `message` | `chat_id` + `message_id` | that answer and the question before it |
| `file` | `chat_id` + `file_id` (an artifact of that chat) | the file's name and size, and a Download button |

A file is sent only as a download (`Content-Disposition: attachment`, `text/plain` for text,
`X-Content-Type-Options: nosniff`), so a shared page or script is never rendered on MIZAN's own
address. Images keep their type.

### Adding a kind

A new kind (a deck, a site) needs four small changes and no new route:

1. `snapshot.py`: add it to `KINDS` and write `build_<kind>(...)` returning
   `{"kind": "<kind>", "title": ..., ...}` with every string through `_text` (Satr). Keep
   only the fields a reader needs.
2. `snapshot.py`: give it a branch in `public_view` (what the page reads) and, if it carries
   images or a download, in `images_in` / `download`.
3. `api/main.py` `_share_snapshot`: build it when the request names it (add the id field to
   `ShareCreate`, checked against the chat with `authorize_session`, as `file_id` is).
4. Web app: add it to `ShareKind` and `kindWords` (`features/share/`), and render it in
   `SharePage.tsx`.

Tests go in `tests/test_sharing.py`: what the kind shows, what it never shows, and that another
person's id is a 404.

## The code

A link is `https://<your MIZAN>/s/<code>`. The code is 22 characters of
`secrets.token_urlsafe(16)`, 128 random bits.

- **Shown once.** The code is returned only by `POST /api/shares`. MIZAN keeps its SHA-256 in
  `$MIZAN_DATA_DIR/shares.db` (with the link's id and owner) and never the code itself, so
  nobody who reads the data, MIZAN included, can rebuild a link. A lost link is turned off and
  made again.
- **Snapshot per person.** The snapshot and the owner's list live in
  `$MIZAN_DATA_DIR/private/<sha256(owner)>/shares.sqlite3` (`secure_delete` on).
- **One 404 for everything.** An unknown, expired or turned-off code gets the same 404 with the
  same words, so a reader cannot tell which.
- **Not in logs.** The server's access log keeps the path with the code masked
  (`/s/[code]`, `/api/public/share/[code]`, `sharing.store.CodeFilter` on `uvicorn.access`).
- **Not passed on.** Every public response carries `Referrer-Policy: no-referrer`,
  `X-Robots-Tag: noindex, nofollow` and `Cache-Control: no-store`; the public page sets the
  same referrer and robots rules in its `<meta>` tags, so a link followed from a snapshot does
  not carry the code to another site and search engines do not index it.
- **Rate-limited.** The public routes are Wali-limited per address (the snapshot and its images
  in separate buckets, so a page with pictures is not cut short), answered `429` with
  `Retry-After`.

## Expiry, views, update and turning off

- **Expiry:** 1, 7 (the default) or 30 days, or never, chosen when the link is made and changed
  later from Library → Shared links ("New expiry", counted from now).
- **Views:** each answered `GET /api/public/share/{code}` counts one view; the owner sees the
  count.
- **Update snapshot:** takes a new snapshot of the same chat, answer or file for the same link;
  the link's address does not change.
- **Turn off:** deletes the link and its snapshot. The code stops opening at once.
- **Limit:** a person keeps at most 200 links (`409 too_many_shares`); turning old ones off
  frees room.

Each make, update and turn-off is a Sakk receipt (`share`, `share_update`, `share_revoke`): the
link's id and chat as keyed digests, the kind and the expiry, never the code or any words
([sakk.md](sakk.md)).

## Deleting a chat or an account

- **Mahw:** deleting a chat turns off every link made from it and deletes their snapshots
  (`sharing.store.forget_chat`; the receipt lists them under "shared links"). Mahw's check then
  searches the snapshots left for the erased words, and a copy is reported as a trace
  ([mahw.md](mahw.md)).
- **Account deletion:** `sharing.store.erase_owner(owner)` deletes every link and the person's
  `shares.sqlite3`; the account-deletion path calls it.

## API

| Route | Who | What |
|---|---|---|
| `POST /api/shares/preview` | signed in | what a link to `{chat_id, message_id?, file_id?}` would show, nothing kept |
| `POST /api/shares` | signed in | make a link: `{chat_id, message_id?, file_id?, expires_in_days: 1 \| 7 \| 30 \| null, title?}` → `201 {share, code, path}`; `message_id` and `file_id` together is `422`; a chat with nothing to show is `422 nothing_to_share` |
| `GET /api/shares?limit=&offset=` | signed in | your links, newest first: `{shares, total, limit, offset}`, never a code or a snapshot |
| `PATCH /api/shares/{id}` | owner | `{refresh: true}` takes a new snapshot; `{expires_in_days}` sets a new expiry from now |
| `DELETE /api/shares/{id}` | owner | turn the link off → `{revoked: id}` |
| `GET /api/public/share/{code}` | anyone | the snapshot (`kind`, `title`, `taken`, `messages` or `file`, `omitted`), one view counted |
| `GET /api/public/share/{code}/images/{sha}` | anyone | an image the snapshot shows, and no other |
| `GET /api/public/share/{code}/file` | anyone | a file snapshot as a download |

Another person's link id is a 404, as is a chat, answer or file that is not yours.

Try it without the web app, with `$AUTH` holding your sign-in header ([api-testing.md](api-testing.md), Sign in):

```bash
curl -s -X POST "$MIZAN/api/shares" -H "$AUTH" \
  -H "Content-Type: application/json" -d '{"chat_id": "<chat id>", "expires_in_days": 1}'
curl -si "$MIZAN/api/public/share/<code>"   # no credential
```

## In the web app

- **Library → Shared links** (`/library/shared`): every link with its kind, views, when it was
  made or updated and when it stops opening; Update snapshot, New expiry and Turn off on each;
  **New link** chooses one of your chats to share.
- **The dialog** (`features/share/ShareDialog.tsx`) shows exactly what the link will show, the
  expiry choice, and after **Create link** the link with Copy, once. It takes
  `target={{chatId, messageId?, fileId?}}`, so a chat's menu or an answer's actions open it the
  same way.
- **The public page** (`/s/<code>`): the title, "Shared snapshot taken on <date>", the messages
  with their steps, sources and checks folded under each answer, light and dark, phone first,
  right to left where the text is, no app around it and only a "Made with MIZAN" link.

## Behind a reverse proxy

MIZAN masks the code in its own access log. A proxy in front of it keeps its own log: on
nginx, turn the access log off for `/s/` and `/api/public/share/` (or log a masked path), and
do not cache those paths.
