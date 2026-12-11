# Devices: your own browser or computer, paired to MIZAN

A device is a browser with MIZAN's extension ([my-browser.md](my-browser.md)) or a
computer with MIZAN's helper ([my-computer.md](my-computer.md)). Once paired, it keeps
one connection open to your MIZAN, and MIZAN can send it one step at a time: open a
page, read it, fill a field you named. The device answers only the step it was asked.
It never starts anything, and what it sends back is treated as outside text, never as
your words ([Amanah](amanah.md)).

The code is in `backend/devices/`: `store.py` (codes and devices), `channel.py` (one
step out, its answer back) and `socket.py` (`/ws/devices`).

## Pairing

1. In MIZAN, open **Settings → Devices** and choose **Connect your browser** or
   **Connect your computer**. MIZAN shows a one-time code.
2. Type the code into the device: the extension's popup, or the helper's
   `pair` command.
3. The device shows your account name. It is paired.

The code:

- is 128 random bits written as 26 letters and digits (Crockford's base32: no I, L, O
  or U; case, spaces and dashes do not matter when you type it); only its SHA-256 is
  kept (`$MIZAN_DATA_DIR/devices.db`);
- lives 10 minutes and works once. Asking for a new code of the same kind ends
  the old one;
- pairs only the kind it was made for: a browser code typed into the computer
  helper is refused, and stays usable for a browser.

The device then gets its own credential, once, in the claim's answer. Only its SHA-256
is kept, in your private folder (`private/<sha256(you)>/devices.sqlite3`), with the
device's kind, name, platform, when it was paired and when it was last connected. You
can pair up to 20 devices.

## The connection

The device connects to `/ws/devices` with its credential in a header, never in the
address:

- the computer helper sends it in an `Authorization` header with the Bearer scheme;
- a browser cannot set that header on a WebSocket, so the extension offers the
  subprotocol `device.<credential>` beside `mizan.device`, and MIZAN accepts
  `mizan.device`.

An unknown or removed credential is refused before the connection opens (HTTP 401,
`unauthorized`). One device has one connection: a second one replaces the first (close
code 4409).

Frames are JSON text:

| From | Frame | Meaning |
|---|---|---|
| MIZAN | `{"id", "step"}` | One step to do |
| Device | `{"id", "ok": true, "result"}` | The step's result |
| Device | `{"id", "ok": false, "error"}` | The step was refused; the device's words are kept unchanged (`DeviceRefused.reason`), with a code before the first colon (`stopped: …`) or the error object's `code` |
| MIZAN | `{"type": "hello"}` | A browser is connected (computers get no hello) |
| Browser | `{"type": "ping"}` → `{"type": "pong"}` | Keeps the extension awake while it waits |
| Browser | `{"type": "sites", "sites": [...]}` | The sites you allowed in that browser |
| MIZAN | `{"type": "forget_site", "host"}` | You removed a site in Settings, or the browser reported MIZAN's own server as a site (never kept): the browser drops its permission |

Every other frame is ignored, including answers to steps that were never asked or have
timed out. A frame of up to 16 MiB is read (a computer's screenshot is 1 to 4 MB as
base64); a larger one closes the connection (1009). The server's own WebSocket pings
find dead connections.

## Removing a device

- **Settings → Devices → Remove**, or `DELETE /api/devices/{id}`: the device's rows are
  deleted and its connection is closed at once (close code 4401). Its credential no
  longer works anywhere.
- From the device itself (the extension's **Disconnect**, the helper's `unpair`):
  `DELETE /api/devices/self` with its own credential.
- Deleting your account removes your codes, your devices file and closes every
  connection (`devices.store.erase_owner`).

## Sites in a browser

The extension asks your browser for each site's permission when you allow it, and
reports the list. MIZAN acts only on a site that both your browser and this list hold.
Removing a site in Settings tells a connected browser to drop the permission at once;
if the browser is away, the site is kept as removed and the browser is told to drop it
when it reports the site again. MIZAN's own server is never kept as a site, by any name
it answers on ([my-browser.md](my-browser.md#sites-one-at-a-time)): the browser is told
to drop it at once.

## API

| Route | Who | Purpose |
|---|---|---|
| `POST /api/devices/pair` | you | A one-time code: `{"kind": "browser" \| "computer"}` → `{code, kind, expires, expires_in}` (10 a minute) |
| `POST /api/devices/claim` | the device, with the code | `{code, kind, name, platform}` → `{device_id, token, device, account}`; the credential is in `token`, given only here (10 tries a minute per address) |
| `GET /api/devices` | you | Your devices, newest first, paged (`limit` 1–100, `offset`, `kind`), each with `online` and `sites` |
| `DELETE /api/devices/{id}` | you | Remove one of your devices (another person's answers 404) |
| `DELETE /api/devices/{id}/sites?host=` | you | Stop MIZAN acting on one site in that browser |
| `GET /api/devices/self` | the device | Which device this credential is, and whose account |
| `DELETE /api/devices/self` | the device | The device removes itself |
| `/ws/devices` | the device | The connection |

Errors use the API's one envelope (`detail` and `error.code`): `code_invalid` (400: not
valid, used or older than 10 minutes), `code_kind` (400: a code for the other kind),
`too_many_devices` (409), `unauthorized` (401), `not_found` (404), `rate_limited` (429,
with `Retry-After`), `store_unavailable` (503: the data directory is not writable).

## For tools

```python
from devices import channel

for device in channel.online(owner, "browser"):     # DeviceInfo(id, name, kind, platform, last_seen)
    ...
result = await channel.call(owner, device.id, {"action": "read"}, timeout=30)
# raises channel.DeviceOffline, channel.DeviceRefused(reason), channel.StepTimeout
```

A route a device calls with its own credential (not a person's session) depends on
`require_device` in `api/main.py`, which gives the device and its owner
(`devices.store.require(credential, device_id)`: a device speaks only for itself).
