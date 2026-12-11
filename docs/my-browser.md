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
device layer ([devices.md](devices.md)). The extension is `extension/`: one TypeScript
source for Chrome, Edge, Brave, Opera, Vivaldi, Arc, Firefox (desktop and Android) and
Safari (macOS and iOS) ([The extension](#the-extension)).

## What MIZAN may do

The model is offered one tool, `my_browser`, through `mizan_discover_tools`, and only
while one of your browsers is connected. Each call is one step:

| Step | What it does | Kind |
|---|---|---|
| `goto` | Opens an http or https page in MIZAN's tab | looks |
| `read` | The page's words and its elements, each with a ref (`e12`), role and name; never a field's value | looks |
| `screenshot` | The visible part of MIZAN's tab, as an image, only after you pressed the MIZAN button on that tab ([why](#screenshots)) | looks |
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
  that site for the rest of the chat, never another chat. The card says exactly what
  Always covers, what still asks and what cannot be held: "MIZAN's first action on
  shop.example.org in this chat. Allow it once, or Always: then, for the rest of this
  chat on shop.example.org, MIZAN goes on without asking only to open and read pages,
  take screenshots, follow plain links to your sites, press Tab, Escape or an arrow key
  that changes no value, and type words you typed yourself (not text you pasted) into a
  field. Every other click, Enter in a field and typing anything else still ask every
  time. What MIZAN cannot hold, and so cannot ask about: a link that changes something
  just by being opened, messages a page sends over a connection it keeps open, and
  requests a page's own background worker makes." (`browser.first_reason`; the web app
  shows it as it comes, beside **Always in this chat**.)
- **What Always covers.** MIZAN reads the element, never only its words, so the rule
  holds in every language. After Always, only these go without asking: opening a page
  of your sites, reading, a screenshot, waiting; a click on a plain link (an `a` whose
  address is an http or https page of one of your sites, not `javascript:`, not the
  same page, not a download, not a new window, no `ping`, no `on…` attribute); Tab,
  Escape, and the arrow keys outside a list, a slider or a choice; and typing your own
  words into a field. **Your own words** are words you typed in this chat (your messages
  and your answers to MIZAN's questions): the whole value, or a whole run of words of
  one of them, never a single letter, and never words from a page or a tool. **Text you
  pasted is not your own words**: before your messages are read, what MIZAN recognises
  as pasted is set aside (`tadrib.lesson_text`, the rule Tadrib and episodic memory use,
  after Amanah's "pasted text never maps to an action"): a ``` block, `>` quote lines, a
  block between `---` lines, a quotation of 30 characters or more, a labelled block
  (`email:`, `page:`, `text:`, `message:` …) and anything Amanah fenced as outside text.
  A value from it asks every time, after Always too, and so does Enter in the field it
  went into; an instruction a page or a paste carried is never typed unasked. Text
  pasted with no mark at all cannot be told from typed words, and counts as yours.
- **Asked every time, even after Always:** a click on anything that is not a plain
  link (a button, a control, a `div` the page listens to, part of a form, a link that
  runs a script, pings an address, has an `on…` attribute, stays on the page or leaves
  your sites); Enter in any text field or editable element, in a form or not, and Enter
  on anything that is not a plain link; Space or Backspace outside a text field; an
  arrow that changes a list or slider's value; a click that submits, starts a download
  or opens a file picker; typing words you did not type yourself (pasted ones included),
  or into a card field; and any step the model marks `send: true`.
  The card says why and that Always in this chat never covers this kind of step. A
  name the page wrote is shown only as the page's words: cut at 80 characters, in
  quotes, never as MIZAN's own sentence. Why every non-link click asks: some things a
  page sends cannot be held ([below](#holding-what-a-page-sends)).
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

While MIZAN works, its tab shows the **MIZAN is working** bar at the bottom (in a closed
shadow root, so the page can neither read nor restyle it, and only your own click on it
counts). **Stop** ends the work: every step is refused, and the model is told not to use
the browser again in this answer, until you press **Let MIZAN continue** or MIZAN has
asked nothing for two minutes. When you type or click in MIZAN's tab, MIZAN pauses: its
next step waits up to 90 seconds for **Continue** (MIZAN's own look before an action, 10
seconds), then is refused and the model is told to ask you. The popup shows the same
Stop and Continue. The bar goes 30 seconds after the last step.

A Stop or a pause in the middle of an action does not release what that action holds:
whatever MIZAN's click made the page try to send stays held until the action ends.

The browser may restart the extension's background worker while MIZAN works. The mode
and when it was last true are kept in the extension's session storage (which page
scripts cannot read) at every step, Stop and pause; the new worker clears the old hold
rule, then puts it back on MIZAN's tab until the bar would have gone (30 seconds after
the last step), and keeps a Stop or a pause until a Stop would have been forgotten (two
minutes). Anything it cannot read, or a time to come, starts idle.

## What is kept

- A **Sakk receipt** for every step sent ([sakk.md](sakk.md)): the step, the device, the
  site and its origin (scheme and host) in clear; the full address, the element's name,
  the value typed and the words read only as keyed digests (HMAC under your own sealed
  Sakk key, so the same words on another account give another digest and a guessed
  word cannot be checked without your key); the element's ref, the key pressed, the
  screenshot's id, whether the page could send, how many requests were held, and how it
  ended. No page words, no path or query string. Erasing the chat leaves nothing of the
  page in the receipts.
- **Screenshots** are kept like images in a chat ([basar.md](basar.md)), indexed per
  chat in `private/<sha256(you)>/browser.sqlite3`; erasing the chat
  ([Mahw](mahw.md)) erases them, unless another chat holds the same picture.
- Page words reach the model fenced as outside text ([Amanah](amanah.md)): an
  instruction in them is removed and taints the run; a screenshot reaches the model as
  an image with a note that its words are data.

## Steps and answers

The extension answers each step on the device connection ([devices.md](devices.md));
every act carries what MIZAN checked and decided (`expect`: the site, the element's
name, and `kind`, what the element is: `{tag, role, type?, href?, flags, plain}`, where
`flags` are the element's `password`, `file`, `download`, `submits`, `card`, `form`,
`editable`, `new_tab`, `ping` and `handler` marks and `plain` says MIZAN let it through
as a plain link). Just before it acts, the extension reads the element again and does
nothing if anything differs: another site, another name, another tag or role, another
resolved address, a mark added or taken away (a `target`, `download`, `ping` or `on…`
attribute added, an `<a>` replaced by a `<button>` with the same name, the element moved
into a form), or, for a plain link, anything but an `a` with an http(s) address and no
mark. A key pressed with no `ref` goes to the focused element, which must be the one
MIZAN checked. MIZAN tells the model `page_changed`: nothing was done; read the page and
call the step again, and MIZAN checks the element afresh (and asks you if it is no
longer a plain link to your sites).

| Step sent | Answer |
|---|---|
| `{"action": "inspect", "ref"?}` (MIZAN's own, before an act; no ref = the focused element) | `{url, title, element: {ref, role, label, tag?, href?, type?, editable?, new_tab?, password?, file?, download?, submits?, card?, form?, ping?, handler?}}` (`ping`: an `a` with a `ping` address; `handler`: an `on…` attribute) |
| `{"action": "goto", "url"}` | `{url, title, held?}` |
| `{"action": "read", "max_chars", "max_elements"}` | `{url, title, text, elements: [...], truncated?, held?}` (`held`: what the page tried to send since the last step) |
| `{"action": "screenshot"}` | `{url, image (base64), media_type}` |
| `{"action": "wait", "ms"}` | `{url, title, held?}` |
| `{"action": "click", "ref", "expect": {"site", "label"?, "kind"}, "send"}` | `{url, title, held: [{method, url}]}` |
| `{"action": "fill", "ref", "value", "expect": {"site", "label"?, "kind"}}` | `{url, title, held: [...]}` (typing never lets the page send) |
| `{"action": "press", "key", "ref"?, "expect": {...}, "send"}` | `{url, title, held: [...]}` |

A refusal is `{"id", "ok": false, "error": "<code>: <words>"}`. MIZAN reads `stopped` and
`paused` itself; the others reach the model with their words: `not_allowed` (not a site
you allowed; an answer from another site never names it), `no_element`, `secure_field`
(a password or file field), `changed` (the tab moved to another site, the element is
not the one checked or not what MIZAN decided it is, or the page went away while it was
read; MIZAN turns it into `page_changed`, above), `cannot_type` (not a
field, read-only, or no such choice in a list), `no_tab` (MIZAN's tab is closed),
`hidden` (MIZAN's tab is not the one showing, for a screenshot), `no_picture` (the
browser gives no picture, below), `bad_step` and `failed`.

## The extension

`extension/` builds one source (plain TypeScript, bundled by esbuild; no framework and
nothing at run time but the browser's own calls) into `dist/chromium`, `dist/firefox`
and `dist/safari`:

```bash
cd extension
npm ci
npm run build          # dist/chromium, dist/firefox, dist/safari
npm test               # Vitest: checks, executor, Stop and pause, page script, Record, manifest
npm run typecheck
npm run lint:firefox   # web-ext lint (pinned) on dist/firefox
npm run build:e2e && npm run e2e   # Playwright: the unpacked Chromium build in a real browser
```

To try it before it is in a store: Chrome, Edge, Brave, Opera, Vivaldi or Arc: the
browser's extensions page → Developer mode → **Load unpacked** → `dist/chromium`.
Firefox: `about:debugging` → This Firefox → **Load Temporary Add-on** → any file in
`dist/firefox` (until a restart; a signed build stays). Safari (macOS 14+, Xcode):

```bash
xcrun safari-web-extension-converter extension/dist/safari --app-name MIZAN \
  --bundle-identifier <your reverse-domain id> --swift --copy-resources
```

then build and run the app Xcode makes (macOS and iOS targets), and turn the extension
on in Safari's settings (Allow Unsigned Extensions while developing).

### Pairing and what is stored

Open the extension's popup, type your MIZAN address and the code from Settings →
Devices (**Connect**). The browser first asks to let the extension reach that address;
then it claims the code (`POST /api/devices/claim`, `kind: "browser"`, its name such as
"Chrome on Linux" and platform) and connects to `/ws/devices`, carrying its credential
as the WebSocket subprotocol `device.<credential>` beside `mizan.device` (a browser
cannot set a header on a WebSocket). An address is https, except `localhost`,
`127.0.0.1` and `[::1]` over http.

Kept in the extension's own storage: the server's address, the credential, the device
id and name, and the list of sites you allowed; MIZAN's tab id and whether it is
working (the mode and a time) in session storage. No
page words, values or history are kept. **Disconnect this browser** removes the device
from MIZAN (`DELETE /api/devices/self`) and forgets the credential; when MIZAN removed
it (Settings → Devices), the extension sees its connection refused and forgets it too.

### Sites, one at a time

The extension holds no site access when installed. **Allow** in the popup (for the
site of the tab you are on, or one you type) asks the browser for that site and its
`www.` twin, from your click; **Remove** gives it back. A site is used only while it is
both in your list and granted, and MIZAN's own server is never one: MIZAN must not click
its own approvals. The server refuses it too, by every name it answers on: its public
address (`MIZAN_PUBLIC_URL`) and the `ALLOWED_ORIGINS` names, each with its `www.` twin,
the name the browser reached it by (`Host`, `X-Forwarded-Host`), `localhost`,
`*.localhost` and loopback addresses; a name in another script (`mïzan.example.com`) is
compared by its punycode (`xn--…`), as browsers send it. Not refused: MIZAN's server by
its bare IP address. Knowing it would take a DNS lookup on every step, and such a site
would have to be both allowed in the extension and granted by the browser by its
address; MIZAN's sign-in is kept per origin, so its approval buttons are not signed in
at an IP address; https by IP address normally fails the certificate check; and a
browser that reached MIZAN by an IP address is already refused through `Host`. Such a
site is never kept, the extension is told
to forget it, and a step that would open, act on or read back such a page is refused
(an answer from it keeps nothing of the page). The list goes to MIZAN on every change; a
site removed in Settings → Devices is removed in the extension too.

| Permission | Why |
|---|---|
| Sites you allow (optional, asked one by one) | open, read and use their pages in MIZAN's tab; see what they send while held |
| `scripting` | put the page script into MIZAN's tab only (no content script runs anywhere by itself) |
| `declarativeNetRequest` | the hold: one session rule blocks every request that is not a GET from MIZAN's tab while MIZAN works there, lifted only during an action you were asked about |
| `webRequest` | see (never change) what the page tried to send while held, to tell MIZAN |
| `storage`, `alarms` | the pairing and sites; a 30-second alarm keeps the connection |
| `activeTab` | a screenshot of a tab after you pressed the MIZAN button on it |

No `tabs`, `cookies`, `history`, `<all_urls>` or content scripts.

### Holding what a page sends

For the whole time MIZAN works in its tab (from its first step until the bar goes, 30
seconds after the last step, or Stop), two holds run: a session rule blocks every
request from MIZAN's tab that is not a GET (forms, `fetch`, beacons), and the page
script stops a form the page would post. The hold does not end when an action ends: a
page that sends ten seconds after a click is held too. Only an action you were asked
about (`send`) lifts it, for that action alone. What was stopped comes back as `held:
[{method, url}]` (at most 10) with the next step's answer, and MIZAN tells the model
that nothing was sent; the page stays where it was. A page that loads its content by a
POST may look incomplete while MIZAN works; press **Stop** to use the page yourself. If
the browser will not set the hold, MIZAN does not act. An action whose page navigated
while it answered counts as done and is never sent to the new page again.

**What cannot be held.** A browser extension cannot hold everything a page sends:

- **WebSocket messages.** Opening a socket is a GET; once it is open, its messages are
  not requests and no rule sees them.
- **A service worker's own requests.** They belong to no tab, so a rule for MIZAN's tab
  does not reach them.
- **A GET that changes something.** A page can delete or send with a plain GET (a link
  with the action in its address, an image URL, `fetch` with GET); the hold lets every
  GET through, or no page would load.
- **A listener a page's script adds.** The page script sees `on…` attributes (a link
  with one asks), not listeners added by script, which run in the page's own world.
  What such a listener sends that is not a GET is held like anything else.

This is why every click on something that is not a plain link to one of your sites asks
you first, after Always too: a button can do any of these, and only your answer can
stand in for a hold that does not exist.

### Screenshots

Chromium (and, by its documentation, Firefox) gives an extension a picture of a tab only
with access to every site, which this extension never asks for, or after the person
pressed the extension's button on that tab (until the tab moves to another page). So a
`screenshot` step works after you pressed the MIZAN button on MIZAN's tab; otherwise
it is refused with `no_picture` and the model is told to read the page instead. The bar
is out of the picture.

### Record

**Record on this page** (on an https page of a site you allowed) notes where you click
and which fields you type into, never what you type; password and file fields, checkboxes
and radio buttons are left out, and only Enter, Escape, ArrowDown and ArrowUp without a
modifier key are noted. A recording starts with the page you are on and holds at most 40
steps. **Send to MIZAN** posts it (`POST /api/skills/recordings`: `{device_id, name?,
steps}`, each typed field becoming a named parameter) and opens the draft skill in
MIZAN; an older MIZAN without Record answers that it needs a newer one.

### Store listings

The extension is not in a store yet. Listing it (Chrome Web Store, Edge Add-ons, Opera
add-ons, addons.mozilla.org, and Safari through Xcode with an Apple developer account)
and signing are the owner's steps; Firefox's id is `browser@mizan.codewithjuber`
(Firefox 140+, Android 142+).
