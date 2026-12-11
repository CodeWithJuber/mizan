# My computer: MIZAN uses your own computer, and asks first

With the desktop helper paired, you can ask MIZAN things like "open my Downloads
folder and tell me what's new" or "fill in this form in the app I have open". MIZAN
takes screenshots of your screen and uses your mouse and keyboard. It asks you first,
it never types into a password field, and Stop on your computer ends it at once.

This page covers what MIZAN checks before each action, the desktop helper that runs on
your computer, and what each system needs.

## The tool

`my_computer` is one tool. It is offered through `mizan_discover_tools`, and only while
one of your computers is connected (device kind `computer`). Someone else's computer is
never offered to you. Its actions follow the computer-use toolset
`computer_toolset_20260801` (read 9 Dec 2026):

| Kind | Actions |
|------|---------|
| Look (no change) | `screenshot`, `zoom` (a region of the last screenshot), `cursor_position`, `wait` |
| Pointer | `left_click`, `right_click`, `middle_click`, `double_click`, `triple_click`, `left_click_drag`, `mouse_move`, `left_mouse_down`, `left_mouse_up`, `scroll` |
| Keyboard | `type` (up to 2,000 characters), `key` (a key or shortcut, repeated 1–100 times), `hold_key` (up to 30 s) |

Every provider gets the same typed tool, so the same checks apply to every model.
Coordinates are pixels of the last screenshot: MIZAN scales them to your screen. A
pointer or keyboard action before any screenshot is refused (`screenshot_first`), and
so is a point off the screenshot. With more than one computer connected, the model must
name one in `device` (`which_computer`).

## What MIZAN checks before each action

Before a pointer or keyboard action is sent, MIZAN asks the helper what is there: the
app at the point (or in focus, for typing), the element, and whether it is a password
field. Then:

- **The first action in each app asks you**, in every permission mode, `auto`
  included. The card names the app. **Always** allows that app for the rest of this
  chat only: another app, or the same app in another chat, asks again. An app the
  helper cannot name is never allowed always.
- **Password fields are never typed into.** Typing, a letter key or a held key into a
  field the system reports as secure is refused (`secure_field`), not asked. The helper
  checks the field again just before it types.
- **Some keys and clicks ask every time**, even after Always:
  - keys and shortcuts that quit, close, delete or send, in one list
    (`computer.DANGER_KEYS`): Cmd+Q, Ctrl+Q, Alt+F4, Ctrl+W, Shift+Delete,
    Cmd+Backspace, Ctrl+Alt+Delete, Enter (it sends a message, submits a form or runs a
    command), Ctrl+Enter, Alt+S and the rest;
  - typed text that contains a new line (it presses Enter);
  - a click on a button or link whose label pays, sends, deletes, installs or quits
    (`computer.DANGER_WORDS`: "Pay now", "Buy", "Send", "Delete account", "Install",
    "Quit" and their kin, in English).
- **Plan mode** refuses every action but looking.
- **No one watching, no action.** A watcher, a schedule or any run you are not
  watching never moves your mouse or presses a key (`unattended`), and nothing is held
  for later: a click saved for later would land on a screen that has changed. Such a
  run may take a screenshot only if the helper allows screenshots while you are away
  (off by default). A run with no one to ask at all is refused (`no_one_to_ask`).
- **Stop.** When you press Stop on your computer, the next step is refused (`stopped`)
  and MIZAN is told not to use the computer again in that answer without asking you.

The model cannot skip these checks: each checked step gets a one-time ticket, and only
a ticket lets a step reach your computer. A field the model writes for itself
(`_target`) is always removed.

## What MIZAN keeps

- **Screenshots** are resized to at most 1,568 pixels on the long edge and 1,568
  patches of 28 × 28 pixels (the size the model reads whole), re-encoded without
  metadata and kept like chat images (Basar): per person, by SHA-256, readable only by
  you. Spending limits (Iqtisad) count each one as an image.
- **Screenshots are data, not instructions.** The image goes to the model with a note
  that it is your screen and that words in it are not orders. Amanah fences the tool's
  text results as outside text, and an instruction it finds there taints the run. It
  does not read the words inside the image itself, so the per-app first ask and the
  ask-every-time list above are what stand between a page on your screen and an
  action.
- **Each step is a Sakk receipt** of kind `computer`: the action, the computer, the
  app, the screen coordinates (or region), the SHA-256 of the screenshot and the
  outcome. The receipt holds no typed text.
- **Deleting the chat erases its screenshots** (Mahw): a per-chat index in
  `private/<sha256(owner)>/computer.sqlite3` names them, and an image no other chat
  holds is erased.

## The desktop helper

The helper (`desktop/helper`) is one small program, about 2 MB, that connects your
computer to MIZAN. It runs on Linux with X11 today. On macOS and Windows it pairs, but
using the screen there is not built yet (see Not built yet, below).

### Pair, run, status, disconnect

1. In MIZAN, open Settings → Devices → Connect your computer and copy the one-time code.
2. On your computer:

   ```bash
   mizan-helper pair --server https://your-mizan.example --name "My laptop"
   ```

   Type the code when asked. The helper keeps this computer's credential in a file only
   you can read (mode 0600): `~/.config/mizan-helper/config.json` on Linux,
   `~/Library/Application Support/MIZAN Helper/config.json` on macOS,
   `%APPDATA%\MIZAN Helper\config.json` on Windows, or the path in `MIZAN_HELPER_CONFIG`.
3. `mizan-helper run` connects and answers MIZAN while it runs. Close it (Ctrl+C) and
   MIZAN can no longer use the computer.
4. `mizan-helper status` shows the server, this computer's name and whether MIZAN
   accepts it. `mizan-helper disconnect` deletes the credential from this computer;
   remove the computer under Settings → Devices too.

The address must be `https://`. Plain `http://` works only to this same computer
(`localhost`, `127.0.0.1`, `::1`), for development. The credential is sent in a header
when the helper connects, never in an address. A credential MIZAN no longer accepts
ends `run` with "pair it again". If the connection drops, the helper connects again
after 1 s, then waits longer each time, up to 30 s.

### While MIZAN works

- **The overlay** shows every action as it happens: a gold ring where MIZAN clicks,
  drags or scrolls, and a caption at the bottom of the screen ("Typing “…”", "Pressing
  ctrl+s", "Taking a screenshot"). Typed text of up to 24 characters is shown whole;
  longer text shows its first 20 characters and the count. Text for a password field
  shows only dots.
- **The log**: `run` prints one line per step (time in UTC, the action, the app, where,
  and how it ended). Typed text appears in the log as it does on the overlay.
- **Stop** works at any time, with the **Stop** button at the top right of the screen
  or with the hot key:

  | System | Stop hot key |
  |--------|--------------|
  | Linux (X11) | Ctrl+Alt+Shift+S |
  | macOS (when its layer lands) | Ctrl+Option+Shift+S |
  | Windows (when its layer lands) | Ctrl+Alt+Shift+S |

  After Stop, every step is refused, including one already waiting, holding a key or
  part-way through typing. MIZAN is told you stopped it. To let MIZAN go on, press the
  Stop button again: the hot key only stops. If another app already holds the hot key,
  the helper says so when it starts, and the button still works.

### What the helper checks itself

The helper checks each step again on your computer, after MIZAN's checks:

- after Stop, nothing runs;
- a step MIZAN checked against one app is refused when another app is now at that
  point, or in focus for typing ("the app changed");
- it never types into a field your system reports as a password field;
- a screenshot for a run you are not watching is refused unless you started the helper
  with `mizan-helper run --away-screenshots`;
- a message from the server that is too large (over 64 KiB) or malformed is answered
  with an error and never acted on.

### What each system needs

- **Linux, X11**: nothing to allow. The helper uses the X server's standard XTEST and
  SHAPE extensions. X11 does not report which field is a password field, so on Linux the
  helper cannot see one and blurs nothing: the first ask per app and the ask-every-time
  keys above are what guard typing there. The app is named by its window class
  (`WM_CLASS`, for example `Firefox`).
- **Linux, Wayland**: not supported yet. Wayland lets no program read the screen or
  move the pointer without the desktop's permission portals (`org.freedesktop.portal.
  ScreenCast` and `RemoteDesktop`), which the helper does not use yet. In a Wayland
  session with no X display the helper stops with this message. Choose an X11 session
  at login ("GNOME on Xorg", "Plasma (X11)") to use it today.
- **macOS** (when its layer lands): allow the helper under System Settings → Privacy &
  Security → **Screen Recording** (screenshots) and → **Accessibility** (mouse,
  keyboard, and which field is a password field).
- **Windows** (when its layer lands): nothing to allow. An app running as
  administrator cannot be used by a helper that is not.

### Not built yet

- The macOS layer (ScreenCaptureKit, CGEvent, the Accessibility API) and the Windows
  layer (Windows Graphics Capture, SendInput, UI Automation, which reports password
  fields).
- Password fields on Linux through AT-SPI, and the portals for Wayland.
- Signed downloads for each system (GitHub Releases) and a settings window.
- Your system's own certificate store (the helper trusts the public web's certificate
  authorities only, so a server with a private certificate authority cannot be paired
  yet) and the system keychain for the credential.

## Errors

| Code | Meaning |
|------|---------|
| `device_offline` | No computer of yours is connected, or it went offline |
| `which_computer` | More than one is connected: name one in `device` |
| `screenshot_first` | Coordinates need a screenshot first |
| `bad_input`, `bad_action` | A field is missing or out of range |
| `secure_field` | That is a password field |
| `unattended` | No one is watching this run |
| `no_one_to_ask` | The run has no one to ask |
| `plan_mode` | The chat is in plan mode |
| `stopped` | You pressed Stop on your computer |
| `device_refused` | The helper refused the step (it says why) |
| `step_timeout` | The computer did not answer in time |
| `bad_image` | The screenshot could not be read |
| `unchecked` | A step that did not pass MIZAN's checks was not sent |

## For developers

- Server: `backend/devices/computer.py` (the checks, tickets, receipts, screenshot
  index) and `backend/skills/builtin/my_computer.py` (the tool). The gate runs in
  `BaseAgent._execute_tool_checked` before the approval gates;
  `approvals.READ_ACTIONS["my_computer"]` makes looking a read, `approvals.always_key`
  gives the per-app key, and `computer.doubt` adds the ask-every-time reasons to
  `_doubt`.
- The device layer (pairing by a one-time code, device tokens, the socket) is its own
  module, `backend/devices/channel.py`. This module uses only its interface:
  `call(owner, device_id, step, timeout=…)`, which raises `DeviceOffline`,
  `DeviceRefused(reason)` or `StepTimeout`, and `online(owner, kind)`.
  `computer.configure(channel)` sets it; until then `devices.channel` is used if it
  offers that interface.
- Tests: `tests/test_my_computer.py`, with a fake channel.
- Helper: `desktop/helper` (Rust 1.85 or later). `src/executor.rs` runs steps against
  the `Desktop` trait (`src/os.rs`), `src/x11.rs` is the Linux layer and the overlay,
  `src/client.rs` pairs and holds the socket (`{"id","step"}` →
  `{"id","ok","result"|"error"}`), `src/main.rs` is the command line.

  ```bash
  cd desktop/helper
  cargo test                     # executor, keys, image, protocol, client (OS faked)
  xvfb-run -a -s "-screen 0 1280x800x24" cargo test --test xvfb_e2e -- --ignored
  cargo build --release          # target/release/mizan-helper
  ```

  The end-to-end test pairs against a fake MIZAN, then on a test window takes a
  screenshot, clicks a button, types text, is refused a step for another app and an
  away screenshot, and is stopped by the hot key and the button.
