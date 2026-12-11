# Share links: a read-only snapshot anyone with the link can open

A share link lets a person show a chat, one answer, or a file to someone who has no MIZAN
account. The link opens a frozen copy, a **snapshot**, taken when the link was made. Later
messages are not added until the owner updates the snapshot, and the owner can turn the link
off at any time, after which it never opens again.

Code: `backend/sharing/` (`store.py` keeps links, `snapshot.py` builds what a link shows),
the `/api/shares*` and `/api/public/share/*` routes in `backend/api/main.py`, and in the web
app `features/share/` (the dialog and the snapshot view), `pages/SharedLinksPage.tsx`
(Library → Shared links, `/library/shared`) and `pages/SharePage.tsx` (the public page at
`/s/<code>`, rendered by `main.tsx` outside the app). Decisions D-0160 to D-0164 and D-0166 to
D-0176 in `.forge/decisions.md` (D-0166 replaces D-0165; D-0171, D-0174 and D-0175 each name
the earlier rule they replace).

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
- **Private links masked.** A link whose path is itself the access (a project's running dev
  server `/api/workspaces/preview/<code>/<port>/`, another share link `/s/<code>`, a panel
  invite `/panel/<code>`, and their API forms) is shown as `[redacted:link_code]` wherever it
  appears: message text, a Markdown link's target, titles, source titles and source
  addresses. Only MIZAN's own routes: the route must start the link's path (a relative link,
  `./` or `../`, or right after a host, also a host inside another link such as an archive's)
  and the code must have the exact shape MIZAN makes (a share or panel code is
  `secrets.token_urlsafe(16)`: 22 characters, the last always `A`, `Q`, `g` or `w` because it
  holds the final 2 of the 128 bits; a preview is 96 lowercase hex), so another site's
  `https://example.com/en/s/<article>` or a Reddit `/r/…/s/…` link is shared as written and a
  cited source still opens. A code ends where no letter or digit follows it. The link is read
  as the page, a browser and the server read it: HTML entities and percent escapes decoded,
  backslashes as slashes, `.` and `..` segments and doubled slashes resolved, so
  `previe%77`, `workspaces%2Fpreview`, `/api/./workspaces/…` or `https:\\host\s\<code>` is
  masked too (and shown resolved). Markdown emphasis touching a link is read around it, since
  the page shows the code between the markers: `_/s/<code>_`, `__/s/<code>__`, `/s/**<code>**`,
  `~~/s/<code>~~`, `/s/<code>--…` and `_mizan.example/panel/<code>_` are masked (the markers
  kept), while `~/s/notes`, `_1/2_` or an italic `example.com/s/<article>` stay as written.
  Characters a page shows as nothing (zero-width space, joiner and non-joiner, word joiner,
  soft hyphen, byte-order mark, direction marks and Unicode tags: the set Amanah reads as
  hidden) are left out when a link is matched, written raw, percent-escaped or as entities,
  since a reader sees the code whole around them; a masked link is shown without them, and
  everywhere else they stay as written (Arabic and Persian need the joiners).
  Satr never reads a link's path, so these routes are listed once in
  `security/capability_links.py`; a new route that carries a code in its path is added there in
  the same change, and the access-log filter reads the same list (there any code after a route
  is masked, since a request line is always MIZAN's own path).

  Left as written, because they open nothing: a route or a preview code in another case
  (`/S/<code>`, upper-case hex: the server's routes and capabilities are lower case), and a
  route inside another path (`a/s/<code>`, `/en/s/<code>`). The characters of a code can
  still be read there; a link written that way reaches no capability. The other way round, a
  page name at the root `/s/` or `/panel/` of another site with a code's shape (22 characters,
  the last `A`, `Q`, `g` or `w`) is masked: a mask too many fails closed.
- **Told before sharing.** The preview counts what Satr and the link mask hid in the
  snapshot (`hidden`), and the dialog says so before **Create link** ("2 values that look like
  keys, codes or private links are hidden in this copy"). The public page never sees the
  count.
- **Scripture as stored.** Quran and hadith passages are kept exactly as the chat stored them
  (they came from the source); Satr changes no Arabic, and no model ever reads or rewrites a
  snapshot.
- **Plain words for steps.** A run's steps come from its Katib record (`security/katib.py`
  `replay`): the tool's name is turned into words (`snapshot.step_words`), bookkeeping tools
  (to-dos, skill reads, compaction) are left out, and every connector tool reads "Used a
  connected app".
- **Bounded.** The whole public answer, the checks under each answer included, is at most
  1,000,000 bytes of JSON (`snapshot.MAX_BYTES`). A chat snapshot keeps its latest 500 messages
  that fit; earlier ones are counted ("12 earlier message(s) are not in this snapshot."). When
  the newest message alone is too large, its steps and checks are left out, its text is cut,
  and it is marked `cut` ("its end and its checks are not in this copy"); a one-answer link
  keeps the question first (up to a quarter of the room) and cuts the answer. A cut keeps whole
  paragraphs and drops the first one that does not fit with everything after it, so a quoted
  ayah or hadith is shown whole or not at all; a fenced code block is one paragraph, blank
  lines inside it and all, so a cut never leaves its fence open. Only when not even the first
  paragraph fits is it cut at a space (an open code fence closed after the cut), and then only
  if it may quote no scripture, in any language; else none of it is shown. A paragraph may
  quote scripture when it holds Arabic script, a word that gives a passage as the Quran or a
  hadith or names a surah or an ayah (Quran, ayah, surah, hadith, narrated, "the Prophet
  said", "peace be upon him", Ayat al-Kursi, and their Roman Urdu and Hindi forms: every word
  Sidq's reference readers need), an ayah cited in brackets (`(24:35)`), a hadith book's name
  (Muslim and Malik with a number), or, once Iqtibas has read its editions, a Quran quote
  Iqtibas reads in the 32 words each side of the cut. This is read generously: an essay that
  only mentions the Quran is also not cut, it is left out. The reading is linear in the
  paragraph's length (whitespace runs read as one space, no unbounded repeat before a required
  character, the book names in one pass behind one word-start test); a megabyte made to make
  a pattern backtrack is read in about a quarter of a second, and `tests/test_sharing.py`
  times each pattern the cut and the link mask use on such inputs. Each answer keeps at most
  30 steps and 50 claims, sources or corrections.
- **Written with AI, said plainly.** Beside "Answer from MIZAN" the public page reads "Written
  with AI; it may contain mistakes."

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

An answer's `message_id` is the id the app knows it by: the id it streamed under, which the
saved row keeps as `metadata.message_id` (what history and `chat_complete` give). The row's own
id also names it and wins if both match (`snapshot.build_message`, as Writing's from-chat reads
it). Either is looked for only among that chat's messages, after the chat is checked to be
yours, so the same stream id in another chat (yours or anyone's) is `404`.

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
  (`/s/[code]`, `/api/public/share/[code]`, and the same for every route in
  `security/capability_links.py`; `sharing.store.CodeFilter` on `uvicorn.access`). The
  repository's nginx configs do the same (below).
- **Not passed on.** Every public response carries `Referrer-Policy: no-referrer`,
  `X-Robots-Tag: noindex, nofollow` and `Cache-Control: no-store`; the public page sets the
  same referrer and robots rules in its `<meta>` tags, so a link followed from a snapshot does
  not carry the code to another site and search engines do not index it.
- **Rate-limited.** The public routes are Wali-limited per address, answered `429` with
  `Retry-After`. A snapshot's own pictures have a budget of their own, so a page with many
  pictures loads whole: per link and address, twice the pictures it shows plus 10 a minute, at
  most 500 (`store.PictureBudget`). A code that opens nothing counts against the public bucket,
  so the picture route is no way to guess codes.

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
([sakk.md](sakk.md)). No receipt, no live link:

- **Make:** when the receipt cannot be written, the new link is removed at once and the answer
  is `503 receipt_failed` ("The link was not made"); nothing opens.
- **Update:** the receipt is written first; when it cannot be, nothing changes (`503`).
- **Turn off:** the link is turned off first, then the receipt is written; when it cannot be,
  the link stays off and the answer is `503 receipt_failed` ("The link is turned off, but its
  receipt could not be written."), and Library → Shared links shows "Link turned off" with that
  message. This fails closed on purpose: a turn-off that waited for its receipt would leave a
  link live that its owner asked to end, and an outage of the receipt chain would keep every
  link open. The chain then lacks that one `share_revoke`; the link's earlier `share` receipt
  stays, and its code opens nothing.

Every one of these answers carries one message: the error envelope's `error.message` is the
`detail.message` itself, never a generic line beside it (`error_body` in `api/main.py`, for any
error whose detail has a message).

## What changes a link after it is made

A link is a frozen copy. Only three things change it: the owner updates it, turns it off, or
deletes the chat it was made from.

- **Stateless chats can be shared.** A chat sent with `stateless: true` keeps nothing for
  learning or recall; sharing it is the person's own act, done by hand from the dialog, so it
  is allowed like any other chat.
- **A watcher's notices.** Erasing a watcher takes the notices it posted out of the person's
  Muraqabah chat (`Dhikr.forget_notice_messages`). A link made from that chat before keeps the
  copy it took; Update snapshot or Turn off changes it.
- **Deleting the chat (Mahw)** removes every link made from it, a whole-chat, one-answer or
  file link alike: the snapshot (overwritten, `secure_delete`) and the code's entry in
  `shares.db`, so the link answers the same 404 as a code never made
  (`sharing.store.forget_chat`; the receipt lists them under "shared links"). Mahw's check then
  searches the person's other snapshots for the erased words, and a copy (an answer pasted into
  another chat that was shared) is reported as a trace, not deleted ([mahw.md](mahw.md)).

## Deleting an account

`sharing.store.erase_owner(owner)` deletes every link and the person's `shares.sqlite3`; the
account-deletion path calls it.

## API

| Route | Who | What |
|---|---|---|
| `POST /api/shares/preview` | signed in | what a link to `{chat_id, message_id?, file_id?}` would show, plus `hidden` (how many values were masked), nothing kept |
| `POST /api/shares` | signed in | make a link: `{chat_id, message_id?, file_id?, expires_in_days: 1 \| 7 \| 30 \| null, title?}` → `201 {share, code, path}`; `message_id` and `file_id` together is `422`; a chat with nothing to show is `422 nothing_to_share`; no receipt is `503 receipt_failed` and no link |
| `GET /api/shares?limit=&offset=` | signed in | your links, newest first: `{shares, total, limit, offset}`, never a code or a snapshot |
| `PATCH /api/shares/{id}` | owner | `{refresh: true}` takes a new snapshot; `{expires_in_days}` sets a new expiry from now; no receipt is `503 receipt_failed` and nothing changed |
| `DELETE /api/shares/{id}` | owner | turn the link off → `{revoked: id}`; no receipt is `503 receipt_failed`, the link already off |
| `GET /api/public/share/{code}` | anyone | the snapshot (`kind`, `title`, `taken`, `messages` or `file`, `omitted`; a message too large for the bound carries `cut`), one view counted |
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
- **The dialog** (`features/share/ShareDialog.tsx`) shows exactly what the link will show, how
  many values were hidden in it, the expiry choice, and after **Create link** the link with
  Copy, once. It takes
  `target={{chatId, messageId?, fileId?}}`, and two places in the chat open it: **Share chat**
  in the chat's menu (the header's options, `features/chat/ChatHeader.tsx`; off in a new chat
  with nothing saved) and **Share this answer** among a saved answer's actions
  (`components/ChatMessage.tsx`, given by `features/chat/ChatThread.tsx` once the answer has
  its message id and nothing is streaming), which shares that answer and the question before it.
  Both load the dialog only when it opens (`features/share/LazyShareDialog.tsx`), so the chat's
  bundle does not carry it; a load that fails says so in a small dialog of its own with Try
  again (and reloads once when MIZAN was updated since the tab opened), never the route's error
  page. Closing it puts focus back on what opened it: the chat's options button or the
  answer's Share button.
- **The public page** (`/s/<code>`): the title, "Shared snapshot taken on <date>", the messages
  with "Written with AI; it may contain mistakes." beside each answer's label and their steps,
  sources and checks folded under each answer, light and dark, phone first,
  right to left where the text is, no app around it and only a "Made with MIZAN" link.

## Behind a reverse proxy

The repository's nginx configs (`docker/nginx.conf`, `docker/nginx-nossl.conf`) keep the code
out of their access log and send the page's headers from the server:

- **Masked log.** A `map` on `$request_uri` rewrites `/s/`, `/panel/`, `/api/public/share/`,
  `/api/public/panel/` and `/api/workspaces/preview/` paths to `<route>[code]<rest>`, and each
  `server` writes its access log in the `mizan_masked` format (no referrer). A query string is
  kept as it was.
- **`/s/` headers.** `location /s/` adds `X-Robots-Tag: noindex, nofollow`,
  `Referrer-Policy: no-referrer` and `Cache-Control: no-store` (the frontend's own
  `Cache-Control` hidden) beside the site's usual headers. The API's public share routes get
  the same three headers from MIZAN itself.
- **The frontend's nginx** (`frontend/nginx-spa.conf`) answers `/s/<code>` and `/panel/<code>`
  with `index.html`, `no-store` and no access log.

Checked with nginx 1.24 (`nginx -t` on both configs, then requests to every route: the access
log held `/s/[code]` and the rest masked, `/s/` answered with the three headers). nginx's error
log is not masked: when a request fails (the backend is down), its error line still names the
request. Keep that log short-lived, as with any log that may name a person's request. A proxy
of your own in front of MIZAN keeps its own log: mask or turn off the same paths there, and
do not cache them.
