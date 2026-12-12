# PR N: Computer use on your own computer

Worktree `/home/user/wt/mizan-computer`, branch `ccr-7b6d230e-z77qst-computer`, ports 8782/4192.
Read `r22-common.md` first; its rules bind you.

## What a person gets
A small desktop helper for Windows, macOS and Linux that lets MIZAN see the screen and use the mouse
and keyboard, with an overlay that shows every action, Stop at any time (a button and a hot key), the
first action in each app asked first, and password fields never read.

## The device layer belongs to PR M
PR M builds `backend/devices/store.py` and `channel.py` (pairing, tokens, the `/ws/devices` socket)
in parallel with you. **Do not create those two files.** Code against this interface, injected, and
test with a fake:
- `async def call(owner, device_id, step: dict, *, timeout: float) -> dict`, raising
  `DeviceOffline`, `DeviceRefused(reason)`, `StepTimeout`;
- `def online(owner, kind) -> list[DeviceInfo]`, `DeviceInfo(id, name, kind, platform, last_seen)`;
- frames over the socket: `{"id", "step"}` → `{"id", "ok", "result" | "error"}`; device kind
  `computer`; pairing by a one-time code typed into the helper, then a device token.
Put your server code in `backend/devices/computer.py` (a `Protocol` for the channel) and say in the
report how the merger wires the real channel in.

## Server side
- A tool `my_computer` (found through `mizan_discover_tools`, only when a computer device is online).
  Actions follow the model's computer-use tool: check the current tool version, its action names
  (screenshot, click, double click, type, key, scroll, mouse move, drag, wait, zoom) and its
  coordinate scaling in the Claude docs (Context7 or the docs site) before writing it, and record the
  version. Non-Claude providers get the same actions as an ordinary typed tool.
- Checks before each action is sent:
  - the first action in each application (by app name/bundle id the helper reports) asks first, and
    the person may answer "allow for this app in this chat";
  - typing into a field the helper reports as a password or secure field is refused; screenshots
    blur secure fields where the OS reports them;
  - keys and shortcuts that quit, delete, send, pay, or install (a list in one place, tested) ask
    first; unattended runs never act, only screenshot if allowed;
  - screenshots come back fenced by Amanah (text on screen is data); kept per owner like chat images,
    erased by Mahw with the chat;
  - each action is a Sakk receipt (action, app, coordinates, SHA-256 of the screenshot).
- Iqtisad: screenshots are images and count against the person's money as Basar images do.

## The helper (`desktop/`, new top-level folder)
- Pick the stack live and record it (candidates: Tauri 2 with Rust, which this machine has
  (`cargo`, `rustc`); Electron; a Python helper packaged with a bundler). Criteria: small download,
  signed builds possible on all three systems, a real overlay window, global hot key, an accessibility
  API to know the focused app and secure fields, an MIT/Apache licence.
- Screens: pair (enter the code), status (connected, which account, Disconnect), the overlay
  (each action drawn: a ring where it clicks, the text it types masked if long), Stop (button and hot
  key, documented per OS), a log of this session's actions.
- macOS needs Screen Recording and Accessibility permissions; Windows needs nothing extra; Linux
  X11 works, Wayland needs the portal (document what works).

## Tests
Server (first): every check above with a fake channel; unattended never acts; first-action-per-app
asked once then remembered for the chat only; secure field refused; receipts written. Helper: unit
tests of the action executor with the OS layer mocked; on Linux, an end-to-end run under `Xvfb`
(`xvfb-run`) with a small test window: pair against the fake, click a button, type text, take a
screenshot, Stop. Real Windows and macOS checks are listed in the report for the owner to run.

## Owner's steps (report + docs)
Apple developer account for signing and notarisation; Windows code signing certificate; where the
downloads will be hosted (GitHub Releases is the default).

## Docs
`docs/my-computer.md` (new: what it can do, permissions per OS, Stop, privacy), CHANGELOG, CLAUDE.md,
API reference.
