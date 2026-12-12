# Bab (باب): your own MIZAN from Telegram, Slack, WhatsApp, email, your phone and on your devices

When an administrator saves a Telegram bot token, MIZAN runs the bot itself. It uses long polling over the Bot API (`httpx`), so no public webhook is needed. Each user links their own Telegram account. The code is in `backend/gateway/telegram.py` and `backend/gateway/store.py`.

## Turning it on (administrator)

1. In Telegram, ask @BotFather for a new bot and copy its token.
2. In MIZAN → Settings → Developer → System settings, save it as `TELEGRAM_BOT_TOKEN`. It is stored sealed, like other secrets. Restart the backend.
3. Channels then shows Telegram as **Connected**. `MIZAN_TELEGRAM=off` keeps the bot stopped even with a token.

## Linking (each user)

1. MIZAN → Channels → **Link Telegram** gives a one-time link: `t.me/<bot>?start=<code>`. The code is 128 random bits. Only its SHA-256 is kept. It works once, for 10 minutes.
2. Open the link on your phone and press **Start**. The bot replies "Linked".
3. A user has one linked account. Linking again replaces it. `/unlink` in Telegram, or **Unlink** in MIZAN, removes it.

## What the bot does

- **Who it answers:**
  - only private chats, and only a linked account;
  - a group, another bot, or an account that is not linked never reaches MIZAN;
  - an unlinked account is told how to link.
- **The turn:** each message runs the same turn as the web chat: the agent you chose for that app ([the agent that answers](#the-agent-that-answers-in-each-app)), else your default agent (`PUT /api/agents/default`, Khalifah when you chose none: [personal agents](personal-agents.md#the-default-agent)), your gates, Tadbir, Iqtisad. The chat is saved to MIZAN, where it shows in History. `/new` starts a new chat.
- **Voice notes:** heard on MIZAN's own server ([Sama'](sama.md)), shown back as "Heard: …" and then answered like text. A forwarded voice note is fenced as data like forwarded text.
- **Forwarded text:** treated as quoted data inside a fence, never as your request (the same rule as pasted text, [Amanah](amanah.md)).
- **Actions:** no one can answer an approval prompt in the middle of a run, so actions that need a person are **held** (the same as for watchers, [agentic coding](agentic-coding.md)). Each comes back as its own card after the reply: the tool, why, **the exact parameters** and their fingerprint (the first 12 characters of their SHA-256), with **Allow once / Deny**. The Allow button carries the fingerprint, so a press allows exactly what the card showed; a parameter list too long for a card gets only Deny, and is allowed from Held actions in MIZAN, where it can be read whole. A button works only for the account linked to that action's owner, and only once. Links in replies are sent without previews.
- **Watchers:** Muraqabah notices are posted to MIZAN and also sent to your Telegram, with buttons for anything held.
- **Long replies:** split at paragraph, line or word boundaries to fit Telegram's 4,096-character limit.
- **Limits:**
  - one message at a time per user, and at most 4 users' turns at once;
  - updates are processed at most once: the poll position is saved before the work, so a restart never answers, and pays for, the same message twice.

## API

| Route | Purpose |
|---|---|
| `GET /api/bab/telegram` | Whether the bot runs, its username, and whether you are linked |
| `POST /api/bab/telegram/link` | A one-time link for your account |
| `DELETE /api/bab/telegram/link` | Unlink your account |
| `GET /api/bab/slack` | Whether MIZAN runs in Slack, the workspace name, and whether you are linked |
| `POST /api/bab/slack/link` | A one-time code: send `link <code>` to the MIZAN app in a Slack DM |
| `DELETE /api/bab/slack/link` | Unlink your Slack account |
| `GET /api/bab/whatsapp` | Whether MIZAN is on WhatsApp, your linked number, its country and mode |
| `POST /api/bab/whatsapp/link` | A one-time code and a `wa.me` link with `link <code>` ready to send |
| `DELETE /api/bab/whatsapp/link` | Unlink your number |
| `GET`/`POST /api/public/whatsapp` | Meta's webhook (verify token; events signed with the app secret) |
| `GET /api/bab/email` | Whether MIZAN reads its mailbox, its address, and your linked address |
| `POST /api/bab/email/link` | A one-time code: mail `link <code>` to MIZAN from your own address |
| `DELETE /api/bab/email/link` | Unlink your address |

| `GET /api/bab/agents` | The agent that answers you in each app: `{agents: {telegram, slack, email, whatsapp}}`, each `{channel, agent_id, agent_name, note}` |
| `PUT /api/bab/agents/{channel}` | `{"agent_id": "…"}` (one you may use) or `null` for your default agent; another app's name 404 |

Links, codes and the poll positions live in `$MIZAN_DATA_DIR/bab.db`.

### The agent that answers in each app

Each person may choose the agent that answers them in Telegram, Slack, email and WhatsApp, one per app (`PUT /api/bab/agents/{channel}`; kept in the person's own row of `app_agents` in `bab.db`, read and written only under their own id, so it is in no shared list such as `GET /api/preferences` and no one else's request can read or change it; a store that cannot be written answers 503 `store_unavailable`, and one that cannot be read leaves the default agent answering). Only an agent they may use (shared, or their own) can be chosen (404 otherwise). It is checked again at each message: if it was deleted or is no longer theirs, MIZAN's own agent answers, the reply ends with a note saying so, and `GET /api/bab/agents` shows the note until another is chosen. None chosen: their default agent answers, as before. Unlinking an app (`/unlink`, **Unlink**, or the `DELETE …/link` route) forgets the agent chosen for that app, and only that one (`BabStore.unlink` deletes both rows together); linking again starts with the default agent.

### Settings → Connected apps

One page per person (`/settings/apps`, `pages/ConnectedAppsPage.tsx`) for Telegram, Slack, email and WhatsApp, each with what this server runs ("Not running" and what an administrator saves to turn it on), the person's link (linked, or the one-time link or code to send, 10 minutes, once; **Unlink**), and "Agent that answers you in <app>": their agents by name, "Your default agent" for none, saved as it is chosen and said back ("Katib answers you here.", or the note when the chosen agent no longer stands). The link parts are the same components as the Channels page.

## Slack

MIZAN joins a Slack workspace over **Socket Mode**: it opens an outbound WebSocket to Slack (the official `slack_sdk` client), so no public URL or webhook is needed. Web API calls go over `httpx` with the bot token. The code is in `backend/gateway/slack.py`.

**Turning it on (administrator).**

1. At api.slack.com/apps, create an app in your workspace. Turn on **Socket Mode** and make an app-level token with `connections:write` (it starts `xapp-`).
2. Under **OAuth & Permissions**, add the bot scopes `app_mentions:read`, `chat:write`, `channels:history`, `groups:history` and `im:history`, and install the app. Copy the bot token (it starts `xoxb-`).
3. Under **Event Subscriptions**, subscribe the bot to `app_mention`, `message.channels`, `message.groups` and `message.im`. Under **Interactivity**, turn it on (Socket Mode needs no request URL). Under **App Home**, allow messages in the Messages tab.
4. In MIZAN → System settings → Channels, save `SLACK_BOT_TOKEN` and `SLACK_APP_TOKEN` and restart. `MIZAN_SLACK=off` keeps it stopped.

**Linking (each person).** MIZAN → Channels → **Link Slack** gives a one-time code. Send `link <code>` to the MIZAN app in a **direct message**. A code posted in a channel where the app is mentioned is spent at once (anyone there could have read it), and the bot says so; a code posted where the app cannot read it cannot be spent, so never post one in a channel. The Slack card in MIZAN shows which Slack user is linked: unlink at once if it is not you. `unlink` in Slack, or **Unlink** in MIZAN, removes the link.

**Threads.**

- Mention the app in a channel and the thread under that message is the conversation. Once MIZAN is in a thread, replies there steer it without a mention.
- **Each message runs as the linked person who wrote it**: their default agent, projects, permission mode, spending limits and memory. No one acts with the authority of whoever started the thread. Each person has their own MIZAN chat per thread (`threads` table in `bab.db`).
- What others wrote in the thread since your last message there (teammates, and MIZAN's answers to them) is passed in a fence, as data to work on and never as your request ([Amanah](amanah.md)). MIZAN's answers to you are left out: they are in your chat already. Its replies carry Slack message metadata (`mizan_turn`) naming whom they answered.
- People who are not linked get a private hint when they mention the app, and are otherwise ignored. Bots, edits and MIZAN's own messages are never taken. Slack's redeliveries run once.
- In a direct message, top-level messages are one running chat; `new` starts another.
- While your turn works in a thread, what you send there joins it before its next step ("Added to what MIZAN is working on."), and `stop` ends it ([steering](agentic-coding.md#steering-a-run-that-is-working)). A teammate's message starts their own turn, never joins yours.
- `project <name>` binds your chat for this thread (or DM) to one of your projects, `project none` unbinds it. Coding requests then work in that project, like a web chat bound to it ([coding workspaces](coding-workspaces.md)).

**Approvals are live.** You are present in Slack, so a run is the web chat's run: it uses your permission mode and waits for you. A question comes as a card **only you see** (ephemeral in a channel, so the parameters stay private), with the tool, why, the exact input, a change's diff and **Allow once / Always in this chat / Deny**. A tool that asks every time (`MIZAN_ALWAYS_ASK_TOOLS`) gets no Always. Only the person whose run asked can answer; anyone else's press is refused. Unanswered, the question is denied after 10 minutes. Answers arrive through Slack's response URL (only `https://hooks.slack.com/` is used).

**Progress.** A status message is posted in the thread ("Working on it…") and edited at most every 2 seconds with the step and the tool running. The answer comes as a new message (Slack notifies people of new messages, not of edits), and the status line then reads "Done · N steps". Answers use Block Kit markdown blocks and are split to fit Slack's limit of 12,000 characters per message. In the thread context, only MIZAN's own bot is labelled MIZAN; other bots are "another bot".

**Notices.** Watcher notices go to your Slack DM, with fingerprinted Allow / Deny cards for anything held (the same rules as on Telegram).

**Limits.** One turn at a time per person per thread and at most two per person at once (a run waiting on your approval card holds only your own turns, never anyone else's), and the web chat's message limit per person (`MIZAN_CHAT_PER_MINUTE`).

## Email

MIZAN gets its own mailbox and answers mail from the address each user links
(`backend/gateway/mail.py`, standard library only: IMAP over TLS, SMTP).

- **Turning it on (administrator):** System settings → Channels: MIZAN's
  address, an app password for it, the IMAP and SMTP servers, and the
  receiving server's name as it writes it first in `Authentication-Results`
  (Gmail: `mx.google.com`). The ports default to 993 (IMAP) and 465 (SMTP
  over TLS; another port uses STARTTLS). MIZAN reads the inbox every 30
  seconds, read-only: nothing is marked, moved or deleted. On first start,
  mail already there is not answered. `MIZAN_EMAIL=off` keeps the mailbox
  unread even when it is configured.
- **Linking (each user):** MIZAN → Channels → **Link email** gives a one-time
  code (10 minutes). Send a mail from your own address to MIZAN's with the
  subject `link <code>`; MIZAN replies when it is linked.
- **Who it answers:** only a linked address, and only when the sender is
  proven. A From line proves nothing, so the receiving server's own
  `Authentication-Results` header (RFC 8601; the topmost one carrying its
  name, which a sender cannot put above it) must say `dmarc=pass` for the
  From address's domain. Unproven, unlinked and automatic mail (RFC 3834
  `Auto-Submitted`, `Precedence: bulk`) is ignored and never answered, so
  nothing bounces to forged senders and two robots never answer each other.
- **What is read:** your own words. Quoted lines (`>`, with the "On … wrote:"
  line before them) and the signature after `-- ` are left out. An attached
  message (`message/rfc822`) is fenced as quoted data, never as your request.
  HTML-only mail is read as its text. Messages over 1 MB are skipped.
- **Read within bounds.** Anyone can send MIZAN's mailbox a message, and
  Python's `email` parser takes minutes on some shapes of one (a `From` of
  `"a" "a" …`, a long `References`, thousands of parts or deeply nested
  ones). So the mailbox reads mail with the Inbox's bounded parser
  (`backend/gateway/mime.py`, its limits in [Inbox](inbox.md)): a field cut
  back to its last whole address, the first copy of a field read once, 16
  levels of nesting and 256 parts. A message whose `From` came twice or was
  cut to fit is not taken as anyone's: the part not read could name someone
  else.
- **The turn:** the same as the web chat's; the chat shows in MIZAN. The
  answer goes back as a reply in the same thread (`In-Reply-To`,
  `References`), marked `Auto-Submitted: auto-replied`.
- **Actions are never allowed by email.** Mail can be forged or replayed, so
  held actions are named in the reply with a pointer to Held actions in MIZAN,
  where each shows exactly what it would do.

## Notifications on your devices (Web Push)

MIZAN is installable as an app (`manifest.webmanifest`, icons). It sends standard Web Push to every device where you turned notifications on, even when the app is closed. It uses VAPID (RFC 8292) and end-to-end encrypted payloads (RFC 8291), sent with `pywebpush` (MPL-2.0). The code is in `backend/gateway/push.py`.

- **Turning it on:** MIZAN → Channels → **Notifications on this device** → Turn on. The browser asks for permission, and MIZAN keeps the subscription for this device only. **Test** sends one notice. On iPhone, add MIZAN to the Home Screen first.
- **What sends:** watcher notices, including the ones that hold an action for you, and a chat's answer that finished while you were not reading it (below).
- **The lock screen:** shows only "MIZAN has a new notice". To show the text, set the chat preference `push_preview: on`. Pressing a notice opens the watcher chat, or the chat whose answer it announces.
- **When a long answer is ready:** a web chat's run keeps going after you close the tab or lose the connection. When it ends while no screen is reading it (the stream's reader detached), MIZAN sends one notice to your devices (`_notify_run_finished` in `backend/api/main.py`):
  - it opens `/chat/<id>` and is tagged `chat-<id>`, so a second one for the same chat replaces the first;
  - with `push_preview: on` it reads "Your answer is ready: " and the first 200 characters of the answer, or "Your request ended with an error. Open the chat to see what happened."; otherwise "MIZAN has a new notice";
  - nothing is sent when you pressed Stop, when the run was watched to its end, when you have no device on, or for an AG-UI run (`/api/agui`, whose client reads the run itself);
  - a push that cannot be sent is logged and never changes the answer, which is saved first.
- **Offered after a long wait:** when a run took longer than 60 seconds on a browser that can show notices and has them off, the chat asks "Want a notice when a long answer is ready?" with **Turn on** (the same steps as the Channels card, `turnOnPush` in `frontend/src/utils/push.ts`) and **Not now**, which this browser remembers (`mizan_push_offer` in local storage) (`features/chat/PushOffer.tsx`).
- **Where MIZAN sends:**
  - only to known push services over HTTPS: Google FCM, Mozilla, Apple, Microsoft WNS;
  - a subscription to any other address is refused, so MIZAN never posts to an address a browser chose;
  - a device the push service reports gone (404/410) is removed.
- **Signing key:** MIZAN makes its own key on first use. It is sealed with the data key (`connectors.key`) and kept in `bab.db`.
- **The service worker** (`/sw.js`) only shows notifications. It caches nothing and handles no requests, so a deploy is never served stale. nginx serves it and the manifest with `no-cache`.

| Route | Purpose |
|---|---|
| `GET /api/bab/push/key` | MIZAN's public key to subscribe with, and how many of your devices are on |
| `POST /api/bab/push/subscription` | Turn notifications on for this device |
| `DELETE /api/bab/push/subscription?endpoint=` | Turn them off |
| `POST /api/bab/push/test` | Send yourself a test notice |

## WhatsApp

MIZAN uses the **official WhatsApp Cloud API** (`backend/gateway/whatsapp.py`),
never an unofficial client, and only as Meta's terms allow.

- **Why it is policy-aware:** section 4.7 of the Meta Terms for WhatsApp
  Business Platform (23 Sep 2026) prohibits AI providers whose AI is the
  primary functionality. Regulators compelled exceptions, which Meta's own AI
  Providers pricing page lists: the EEA (European Commission interim
  measures, 9 Jun 2026), Brazil (CADE, 4 Mar 2026) and Türkiye (Competition
  Board, 5 Jun 2026). So MIZAN decides per linked number, from its country
  (`phonenumbers`, Apache-2.0):
  - **assistant** (EEA, Brazil, Türkiye): you chat with your own MIZAN there,
    the same turn as the web chat;
  - **ancillary** (everywhere else): MIZAN never chats there. A message gets
    one fixed answer pointing to the app and Telegram; your notices still
    come.
- **Notices:** watcher notices go to your linked number as text inside
  Meta's 24-hour window after your last message. Outside it only an approved
  template may be sent, which Meta charges for: MIZAN sends one only when the
  administrator set `MIZAN_WHATSAPP_TEMPLATE` and its price, and only when
  your spending limits leave room for it (Iqtisad `charge_fee`, recorded as
  `whatsapp:template`).
- **Never training data:** words that came through WhatsApp are never
  captured for training (s.4.7 forbids using platform data to train or
  improve models; `stateless.no_training`, reported as `usage.memory.training:
  false`). They are still remembered in your chat like any other.
- **Who it answers:** only events signed by Meta (`X-Hub-Signature-256`, HMAC
  of the body with the app secret) for MIZAN's own phone number ID, and only
  linked numbers. Meta's redeliveries are answered once. Forwarded text is
  fenced as data. Links in replies are never previewed.
- **Actions** are never allowed from WhatsApp: the reply points to Held
  actions in MIZAN.
- **Turning it on (administrator):** in Meta's developer console make a
  WhatsApp Business app, then in System settings → Channels set the access
  token (a permanent System User token), phone number ID, MIZAN's number,
  app secret and a webhook verify token; in Meta's webhook settings use
  `<public URL>/api/public/whatsapp` with the same verify token and subscribe
  to `messages`. The Graph API version is a setting (default `v24.0`).
  `MIZAN_WHATSAPP=off` keeps the channel off even when it is configured.

## Phone (texts)

Through the administrator's Twilio account a person links their own phone with a
texted 6-digit code (Settings → Phone) and texts MIZAN's number; the answer comes back
as a text they pay for. Unlike the channels above, who sent a text cannot be proven (a
sender number can be forged), so a text's words are read as data: fenced under the
person's own note, never mapped to an action, every change held for them in the app,
an "Always" not covering it, and never training data. MIZAN can also text and call
others for the person, always asked first. See [phone.md](phone.md).
