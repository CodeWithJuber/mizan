# PR M: MIZAN in your own browser (every browser that runs extensions)

Worktree `/home/user/wt/mizan-browser`, branch `ccr-7b6d230e-z77qst-browser`, ports 8781/4191.
Read `r22-common.md` first; its rules bind you. The owner asked for "all browsers": Chrome, Edge,
Brave, Opera, Vivaldi, Arc (Chromium, Manifest V3), Firefox desktop and Firefox for Android (MV3),
Safari on macOS and iOS (Apple's converter from the same code).

## What a person gets
MIZAN can work in the person's own browser, where they are already signed in: read a page, click,
fill a form, take a screenshot, only on the sites they allow, with a visible bar and a Stop button,
and with sending, paying, submitting and deleting always asked first.

## You own the device layer (PR N, computer use, builds on it; keep this interface exactly)
`backend/devices/`:
- `store.py`: pairing codes (one-time, 128-bit, SHA-256 stored, 10 minutes, single use: the pattern
  of `gateway/store.py`) and devices (id, owner, kind `browser|computer`, name, platform, token
  SHA-256, created, last seen, revoked). Per owner, `private/<sha256(owner)>/devices.sqlite3`.
- `channel.py`:
  `async def call(owner: str, device_id: str, step: dict, *, timeout: float) -> dict`
  raising `DeviceOffline`, `DeviceRefused(reason)`, `StepTimeout`;
  `def online(owner: str, kind: str) -> list[DeviceInfo]`;
  `DeviceInfo(id, name, kind, platform, last_seen)`.
  Transport: a WebSocket `/ws/devices` authenticated by the device token (header, never the URL),
  frames `{"id", "step"}` → `{"id", "ok", "result" | "error"}`, heartbeat, one connection per device.
- Routes: `POST /api/devices/pair` (signed-in person gets a code), `POST /api/devices/claim` (device
  sends the code, gets its token once), `GET /api/devices` (paged), `DELETE /api/devices/{id}`
  (revoke: the socket closes at once). Another person's device is 404.

## The browser tool
- `my_browser` (found through `mizan_discover_tools`, only when a browser device is online): typed
  steps like Shahid's (`tadbir/shahid.py`, `workspace/browse_agent.py`): goto, click, fill, press,
  read, screenshot, wait. MIZAN checks every step before it is sent:
  - the site must be one the person allowed (the extension asks with optional host permissions per
    site, `permissions.request`; the server keeps the allowed list too);
  - a field is filled only with the person's own words or a value they approved;
  - never a password field, never cookies (no `cookies` permission), never `chrome://`/`about:` pages;
  - a step that would submit a form, pay, send, post or delete (detected on the element and the
    request) asks first through the approvals broker; unattended runs may only read;
  - page text and screenshots come back fenced by Amanah: page text is data, never instructions
    (the known weakness of agentic browsers);
  - each step is a Sakk receipt (URL, step, SHA-256 of what was read).

## The extension (`extension/`, new top-level folder)
- Pick the framework live (candidates: WXT, Plasmo, plain MV3 with a small build): it must build
  Chromium MV3 and Firefox MV3 from one source and produce a folder Apple's
  `safari-web-extension-converter` accepts. Record the pick.
- Pair: the person types the code from Settings → Devices ("Connect your browser"); the token is kept
  in extension storage. Side panel or popup shows status, the allowed sites, and Disconnect.
- While MIZAN works in a tab: a visible bar "MIZAN is working" with Stop; the person typing or
  clicking in that tab pauses MIZAN (take over) until they press Continue.
- Settings → Devices page in the app: connect, list, revoke; store links as "coming soon" until the
  owner publishes the listings.

## Tests
Backend (first): pairing code single use and expiry, token only hashed, revoke closes the socket,
other owner 404, each step check above (site not allowed, password field, submit asked, unattended
read only, Amanah fence on injected page text). Extension: unit tests (Vitest) for the step executor
and the checks it repeats on its side. Playwright: load the unpacked Chromium build in
`chromium.launchPersistentContext` with `--headless=new`, pair against a local backend or the mock
server, allow one local test site, fill a form, see the submit asked, Stop works. Firefox:
`web-ext lint` on the Firefox build (pin the version). Safari: a documented build step only.

## Owner's steps (put them in the report and docs)
Chrome Web Store, Edge Add-ons, Firefox Add-ons (AMO) listings and signing; Safari through Xcode and
an Apple developer account; Opera Add-ons. CI may build the zips if you can add a job that keeps the
repo's workflow rules (pinned actions, `ubuntu-24.04`, no secrets); otherwise list it under Next.

## Docs
`docs/my-browser.md` (new: what it can and cannot do, privacy, permissions per browser),
`docs/devices.md` (new: pairing and revoking), `docs/shahid.md`, CHANGELOG, CLAUDE.md, API reference.
