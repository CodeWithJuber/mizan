# My browser: MIZAN in your own browser

With MIZAN's browser extension, MIZAN can open, read and use pages in your own
browser, on the sites you allow, while you watch. It works in a tab of its own, with a
**MIZAN is working** bar and a **Stop** button. Nothing of your browser leaves it
except what a step reads: page words, element names and, when asked, a screenshot.
Your cookies, saved passwords and what is typed in fields stay in the browser.

This is different from [Shahid](shahid.md), which browses in a one-shot container on
MIZAN's server: Shahid sees the public web as a stranger; the extension sees what you
see, signed in as you. That is why it asks more.

The server side is `backend/devices/browser.py` (the checks) and
`backend/skills/builtin/my_browser.py` (the tool); pairing and the connection are the
device layer ([devices.md](devices.md)).

## What MIZAN may do

The model is offered one tool, `my_browser`, through `mizan_discover_tools`, and only
while one of your browsers is connected. Each call is one step:

| Step | What it does | Kind |
|---|---|---|
| `goto` | Opens an http or https page in MIZAN's tab | looks |
| `read` | The page's words and its elements, each with a ref (`e12`), role and name; never a field's value | looks |
| `screenshot` | The visible part of MIZAN's tab, as an image | looks |
| `wait` | Waits up to 10 seconds for the page | looks |
| `click` | Clicks an element by its ref | acts |
| `fill` | Types text into a field by its ref | acts |
| `press` | Presses Enter, Tab, Escape, ArrowDown, ArrowUp, Space or Backspace (no modifier keys) | acts |

Before an act is sent, MIZAN asks the extension what the element is (its role and
name, whether it is a password or file field, whether it submits a form, starts a
download or is a card field) and which page the tab is on, then:

- **Only your sites.** Only http and https pages of sites you allowed in the extension
  and that MIZAN's list holds too ([devices.md](devices.md#sites-in-a-browser)). Never a
  browser page (`chrome://`, `edge://`, `about:`), a file, a script or a link with a
  name or password written in it. An answer from a page on another site is dropped.
- **Never a password.** A password field is never filled, and never asked about: ask
  the person to type it. A file field is never filled: the person picks files.
- **The first action on each site asks**, in every permission mode. **Always** allows
  that site for the rest of the chat, never another chat.
- **Always asked, even after Always:** a click that submits a form, starts a download,
  opens a file picker, or whose name says pay, buy, order, send, submit, post, reply,
  share, delete, remove and the like; Enter in a form; typing a value you did not write
  in the chat; typing into a card field; and any step the model marks `send: true`.
  Only such a step lets the page send anything: during every other act the extension
  holds each request that is not a GET and MIZAN says what the page tried to send.
- **After a page tried to instruct the AI** ([Amanah](amanah.md)), opening a link you
  did not give asks first, and every act asks (Amanah's own rule).
- **Unattended runs only look.** A watcher, schedule or queued task may open and read
  pages of your sites; it never clicks or types, and nothing is held for later (a click
  held for later would land on a page that has changed). With no one in the chat to ask,
  an act is refused.
- **Plan mode** only looks.

Each check issues a ticket for exactly that step; the tool sends only a step with a
ticket, so a call that skipped the gates sends nothing, and a ticket the model writes
is never trusted.

## Stop and pause

While MIZAN works, its tab shows the **MIZAN is working** bar. **Stop** ends the work:
the next step is refused, and the model is told not to use the browser again in this
answer. When you type or click in MIZAN's tab, MIZAN pauses: its next step waits up to
90 seconds for **Continue**, then is refused and the model is told to ask you.

## What is kept

- A **Sakk receipt** for every step sent ([sakk.md](sakk.md)): the step, the device, the
  site and full URL, the element's ref and name, the key, the SHA-256 of the words read
  or of the value typed (never the value), the screenshot's SHA-256, whether the page
  could send, how many requests were held, and how it ended.
- **Screenshots** are kept like images in a chat ([basar.md](basar.md)), indexed per
  chat in `private/<sha256(you)>/browser.sqlite3`; erasing the chat
  ([Mahw](mahw.md)) erases them, unless another chat holds the same picture.
- Page words reach the model fenced as outside text ([Amanah](amanah.md)): an
  instruction in them is removed and taints the run; a screenshot reaches the model as
  an image with a note that its words are data.

## Steps and answers

The extension answers each step on the device connection ([devices.md](devices.md));
every act carries what MIZAN checked, so the extension refuses it if the tab moved to
another site or the element changed meanwhile.

| Step sent | Answer |
|---|---|
| `{"action": "inspect", "ref"?}` (MIZAN's own, before an act; no ref = the focused element) | `{url, title, element: {ref, role, label, type?, password?, file?, download?, submits?, card?, form?}}` |
| `{"action": "goto", "url"}` | `{url, title}` |
| `{"action": "read", "max_chars", "max_elements"}` | `{url, title, text, elements: [...], truncated?}` |
| `{"action": "screenshot"}` | `{url, image (base64), media_type}` |
| `{"action": "wait", "ms"}` | `{url, title}` |
| `{"action": "click", "ref", "expect": {"site", "label"?}, "send"}` | `{url, title, held: [{method, url}]}` |
| `{"action": "fill", "ref", "value", "expect": {"site", "label"?}}` | `{url, title}` |
| `{"action": "press", "key", "ref"?, "expect": {...}, "send"}` | `{url, title, held: [...]}` |

A refusal is `{"id", "ok": false, "error": "<code>: <words>"}`; the codes MIZAN reads
are `stopped`, `paused`, `not_allowed`, `no_element`, `secure_field` and `changed`.
