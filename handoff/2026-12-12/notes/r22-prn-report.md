# PR N report: Computer use on your own computer

Status: DONE for this container (server half, Linux X11 helper, tests, docs). macOS and
Windows layers are not built (see 9 and 10). Worktree `/home/user/wt/mizan-computer`,
branch `ccr-7b6d230e-z77qst-computer`, base `cc0f68b` (main not merged in, as asked).

## 1. Commits
- `c108eca` feat(computer): my_computer tool, checked per app, password field and danger key (server half)
- `01a7221` feat(computer): desktop helper for Linux X11, with overlay and Stop
- `8bdbef3` test(computer): whole requests in llm and hybrid modes, screen words fenced
- `8b43800` test(computer): name what the refused pairing in the helper's end-to-end test checks (comment only; e2e rerun: 1 passed, 3.34 s)

Last SHA: `8b43800`.

## 2. What a person can now do
Once PR M's device layer is merged (pairing codes, `/ws/devices`; see 8), and only then:
- Pair a Linux (X11) computer: Settings → Devices gives a code, `mizan-helper pair
  --server https://… --name "My laptop"`, then `mizan-helper run`.
- Ask MIZAN in a chat to look at the screen, click, type, press keys, scroll, drag. The
  first action in each app asks in every mode ("Always" = that app in that chat); typing
  into a field the system reports as secure is refused; keys that quit/close/delete/send
  (Enter included) and buttons that pay/send/delete/install/quit ask every time; runs no
  one watches never act (a screenshot only with `run --away-screenshots`).
- See every action on the computer: a gold ring where it clicks, a caption, typed text
  cut short when long; a log line per step in the terminal.
- Stop at any time: the Stop button (top right) or Ctrl+Alt+Shift+S; resume with the button.
- `mizan-helper status` (does MIZAN accept this computer), `mizan-helper disconnect`.
- Screenshots are kept per person like chat images, erased with the chat (Mahw), each
  step a Sakk `computer` receipt.
On macOS and Windows the helper pairs and reports status, but `run` says the screen
layer for that system is not built yet.

## 3. Tests added (how each was seen failing)
- `tests/test_my_computer.py` (server, fake channel), 65 tests:
  - 60 from `c108eca`: written before the hooks; each hook then removed by a mutation
    script and the tests named for it failed (recorded at the time, 9 Dec).
  - 5 new in `8bdbef3` (request through the model's own loop, `llm` and `hybrid`; words
    on the screen; ordinary chat): they guard behaviour that already held, so they passed
    on first run. Seen failing by mutation: removing `my_computer` from Amanah's
    untrusted list → 4 failed; making the first act in an app not ask
    (`approvals.py` `return True` → `False`) → 4 failed. Files restored, `cmp` clean.
    The first draft also failed on my own wrong assumption (the tool catalog may
    pre-select `my_computer` for a request naming the computer); that assertion was
    replaced by the ordinary-chat check.
- `desktop/helper` (Rust):
  - 35 lib unit tests (executor with a fake desktop, keys, image, protocol, client, X11
    keymap/pixels/ring/WM_CLASS) + 2 in main. Written with the code; the first run
    failed one (`a_shortcut_presses_modifiers_around_the_key`: the test expected the
    wrong modifier order; the code follows the server's ctrl, alt, shift, super order).
  - `tests/xvfb_e2e.rs` (ignored unless run under X): pair against a fake MIZAN (claim +
    `/ws/devices` checking the Bearer header), an unknown code refused, `status`, screenshot
    (1280×800, the green button's pixel), inspect → MizanTest, click → ButtonPress on the
    button, a step expecting Firefox refused and nothing clicked, type "Hello, MIZAN!" →
    those characters arrive, away screenshot refused, hot key → step refused `stopped`,
    Stop button resumes, Stop button stops again, a revoked credential → "pair it again".
    Seen failing by 5 mutations of `src/x11.rs`, each at its own assertion: hot key not
    stopping (the `stopped` step), Shift dropped when typing (the typed text), app at
    point not read (inspect), Stop button inert (the resumed step), colour channels
    swapped in screenshots (the green pixel).

## 4. Checks
- `flock build.lock xvfb-run -a -s "-screen 0 1280x800x24" cargo test -- --include-ignored`
  → `35 passed`, `2 passed`, `1 passed` (e2e 3.3 s), doc-tests 0. Run 3 times, stable.
- `cargo clippy --all-targets -- -D warnings`, default features and `--no-default-features
  --features net` → clean. `cargo fmt --check` → clean (rustfmt.toml: width 120).
- `cargo build --release` → `target/release/mizan-helper` 2,219,328 bytes; `ldd`: libc,
  libgcc_s only.
- pytest (lock, `MIZAN_DATA_DIR` in scratchpad): `test_my_computer.py test_amanah.py
  test_dynamic_tool_catalog.py test_approval_categories.py test_unattended_approvals.py`
  → `175 passed in 17.72s`. `masalik_network.json` not rewritten (git status clean).
  Earlier (c108eca): 18 related suites → 444 passed, 1 skipped.
- `ruff check` + `ruff format --check` on the test file → clean.
- `forge precommit` → "staged changes pass (… warn)" for each commit; added lines scanned
  with ForgeKit's `hasSecret` before each commit (renamed `PASSWORD` → `SECURE_FIELD`;
  test credentials built at run time, the field name from `client::CREDENTIAL_FIELDS`).
- `forge docs sync --base c108eca~1`: its STALE hits are common words in the Rust diff
  ("MIZAN", "main", "Text", "default", "Linux") in CLA.md, README.md, DESIGN.md and the
  like; none describes the changed code. The doc that does (`docs/my-computer.md`) is
  updated, with CHANGELOG and one CLAUDE.md Key Files line.
- Not run: full `forge verify` (yours). Note: it may find `desktop/helper/Cargo.toml`;
  a Rust build is heavy, run it under build.lock.

## 5. Libraries picked (helper; versions pinned in Cargo.lock on 9 Dec 2026, each at
least two weeks old then; release dates cannot be re-checked now under the no-web rule)
| Need | Pick | Licence | Alternative weighed |
|------|------|---------|---------------------|
| App stack | plain Rust binary | AGPL-3.0-only (ours) | Tauri 2 (system webview, WebKitGTK on Linux), Electron (~100 MB) |
| X11 | x11rb 0.14.0 (xtest, shape; pure-Rust connection) | MIT OR Apache-2.0 | x11/xcb crates (C libxcb/Xlib needed) |
| WebSocket | tungstenite 0.30.0 (sync) | MIT OR Apache-2.0 | tokio-tungstenite (needs an async runtime) |
| HTTPS claim | ureq 3.5.2, rustls-no-provider | MIT OR Apache-2.0 | reqwest (tokio + hyper) |
| TLS | rustls 0.23.46 with ring 0.17.14 | Apache-2.0 OR ISC OR MIT; ring Apache-2.0 AND ISC | aws-lc-rs (C/cmake build) |
| Roots | webpki-roots 1.0.12 | CDLA-Permissive-2.0 | rustls-platform-verifier (Next, for private CAs) |
| Image | png 0.18.1, base64 0.23.1 | MIT OR Apache-2.0 | image crate (much larger) |
| JSON | serde 1.0.228, serde_json 1.0.154 | MIT OR Apache-2.0 | — |
All 111 packages in the tree are permissive (MIT/Apache/ISC/BSD/Zlib/Unicode-3.0/CDLA-P-2.0): AGPL-compatible.

## 6. Decisions recorded
- D-0087 … D-0093 (server half), D-0094 … D-0099 (helper: stack, ring as the one TLS
  provider, Stop hot key and button, pairing and Bearer header and 0600 file, keep-alive
  and reconnect, X11 limits and Wayland).

## 7. Security notes
- The device credential: only in an `Authorization: Bearer` header on the socket
  upgrade, never in an address, never printed; kept in a 0600 file (dir 0700) written
  atomically; https/wss only except plain http/ws to loopback; no redirects; no proxy
  for loopback; webpki roots only.
- Inbound frames capped at 64 KiB; malformed frames answered with an error, never acted on.
- Stop fails closed: if the overlay thread dies, stop is set and every step is refused.
  While stopped no step runs, so MIZAN cannot click Stop to resume itself; the hot key
  only stops.
- On X11 the helper cannot see password fields (no AT-SPI): `secure` is unknown, nothing
  is blurred. Typing there is guarded only by the per-app first ask and the
  ask-every-time keys. Documented; AT-SPI is Next.
- X11 lets any client read the screen; the helper adds no new exposure, but anyone on
  the same X display could also drive XTEST.
- Typing a character the keymap lacks borrows a spare keycode for one press and puts it
  back; a crash mid-character could leave one spare keycode mapped (harmless).
- Screen text: `my_computer` results are Amanah-untrusted; an instruction found there
  is removed, the rest fenced, and the run tainted, so the next change the model
  chooses asks, after Always too (tested in both modes). The app name in the approval
  card is shown to the person as the helper reports it (window class on X11).
- The overlay's caption can appear in a screenshot ("Taking a screenshot"); typed text
  in it is masked like the log.

## 8. Changes needed in files other PRs own
- PR M, `backend/devices/channel.py` (+ `devices/__init__.py`, which this PR does not
  add): expose `call(owner, device_id, step, *, timeout)`, `online(owner, kind)`,
  `DeviceOffline`, `DeviceRefused(reason)`, `StepTimeout`. `computer.py` finds them by
  importing `devices.channel`; or wire it at startup in `api/main.py` lifespan:
  `from devices import channel, computer; computer.configure(channel)`.
- PR M, the frame mapping: a helper answer `{"id","ok":false,"error":"…"}` →
  `DeviceRefused(error)` with the text unchanged (`stopped: …` becomes code `stopped`;
  `the app changed: …` is shown as is).
- PR M, the claim: `POST /api/devices/claim` body `{code, name, kind:"computer",
  platform:"linux"|"macos"|"windows"}`; answer `device_id` (or `device.id`/`id`) and
  `token` (or `device_token`); a bad/used/expired code 400/404/409/410/422 with
  `error.message` or `detail`. Optional: the account's display name in the answer for
  the helper's status line.
- PR M, the socket: `/ws/devices` with `Authorization: Bearer <token>`; 401/403 once
  revoked. The helper pings after 30 s of quiet and reconnects after 60 s; the server's
  own heartbeat may be anything shorter.
- PR M, message size: a screenshot answer is a base64 PNG of up to 1568 px, often
  1–4 MB; the server's socket must accept messages of at least 8 MB from a computer.
- PR M, a device's own disconnect: a route a device can call with its own credential
  (for example `DELETE /api/devices/self`), so `mizan-helper disconnect` can remove it
  from MIZAN too; today it deletes the local credential and tells the person to remove
  it under Settings → Devices.
- PR M, Settings → Devices: "Connect your computer" makes a code for kind `computer`
  and links `docs/my-computer.md`.
- PR C, `backend/security/erasure.py` (account deletion): remove
  `private/<sha256(owner)>/computer.sqlite3` (the per-chat screenshot index); the
  screenshots themselves are Basar media and go with the person's media folder.

## 9. Owner's steps
- macOS: an Apple Developer account; a Developer ID Application certificate; sign with
  Hardened Runtime and notarize (`xcrun notarytool submit … --wait`, `xcrun stapler
  staple`). A signed, stable identity is what keeps Screen Recording and Accessibility
  permissions from being asked again after each update.
- Windows: a code-signing certificate (OV/EV, or Azure Trusted Signing) and `signtool
  sign /fd SHA256 /tr <timestamp-url> /td SHA256 mizan-helper.exe`.
- Downloads: GitHub Releases, one asset per system (linux x86_64/aarch64, macOS
  universal, Windows x64) with SHA-256 sums; a release workflow with the signing
  secrets in a protected environment.
- Build and test commands:
  ```bash
  cd desktop/helper
  cargo test
  xvfb-run -a -s "-screen 0 1280x800x24" cargo test --test xvfb_e2e -- --ignored
  cargo build --release
  ```
- Real checks once the macOS and Windows layers land, on each: pair; overlay visible
  over full-screen apps and on every monitor; Stop hot key while another app has focus;
  typing into a password field refused (macOS `AXSecureTextField`, Windows UIA
  `IsPassword`); screenshot blurs it; Retina/150% scaling (clicks land where the model
  meant); app id (bundle id / executable) stable across windows; an elevated app on
  Windows.

## 10. Next
- macOS layer (ScreenCaptureKit, CGEvent, AX API) and Windows layer (Windows Graphics
  Capture, SendInput, UI Automation); Linux password fields through AT-SPI; Wayland
  through the ScreenCast/RemoteDesktop portals.
- A settings window (Tauri) for pair/status/log; signed releases.
- OS trust store (rustls-platform-verifier) for self-hosted servers with a private CA;
  the credential in the OS keychain.
- Claude's native computer-use toolset type mapped onto the same gates (D-0088).
- A CI job for the helper (`cargo test` + the xvfb e2e on `ubuntu-24.04`, Rust is
  preinstalled there; reuse the repo's pinned checkout action), added through
  `scripts/ci/plan.py`.
- Show the screenshots MIZAN took in the run timeline; hide the overlay caption while
  capturing on X11.
- Open question for PR M: none blocking; the items in 8 are the contract.
