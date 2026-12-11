"""``/ws/devices``: the one socket a paired device keeps open.

The device proves itself with its credential in a header, never in the URL:
an ``Authorization`` header with the Bearer scheme (MIZAN's computer helper), or, since a browser
cannot set headers on a WebSocket, as the subprotocol ``device.<credential>`` beside
``mizan.device`` (MIZAN's browser extension), accepted as ``mizan.device``. A missing,
unknown or removed credential is refused before the socket opens (401).

Frames are JSON text. MIZAN sends ``{"id", "step"}`` and the device answers
``{"id", "ok", "result" | "error"}`` (``channel.resolve``). A browser also gets
``{"type": "hello"}`` once connected, may send ``{"type": "ping"}`` (answered
``{"type": "pong"}``: it keeps an extension's service worker awake) and reports the
sites the person allowed in it with ``{"type": "sites", "sites": [...]}``. Every other
frame is ignored: a device cannot start anything. Answers up to 16 MiB are read (a
computer's screenshot is 1–4 MB as base64); a larger frame closes the socket (1009).
Dead connections are found by the server's own WebSocket pings.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from functools import partial
from typing import Any

from starlette.responses import JSONResponse
from starlette.websockets import WebSocket, WebSocketDisconnect

from . import channel, store
from .errors import DeviceError

logger = logging.getLogger("mizan.devices")

PROTOCOL = "mizan.device"
MAX_FRAME = 16 * 1024 * 1024
SEEN_EVERY = 60.0


def credential(websocket: WebSocket) -> tuple[str, bool]:
    """The credential the device offers, and whether it came as a subprotocol."""
    header = websocket.headers.get("authorization", "")
    if header[:7].lower() == "bearer " and header[7:].strip():
        return header[7:].strip(), False
    for item in websocket.headers.get("sec-websocket-protocol", "").split(","):
        item = item.strip()
        if item.startswith("device.") and len(item) > 7:
            return item[7:], True
    return "", False


async def _deny(websocket: WebSocket) -> None:
    if "websocket.http.response" in websocket.scope.get("extensions", {}):
        error = DeviceError("unauthorized")
        await websocket.send_denial_response(JSONResponse(error.body(), status_code=401))
    else:
        # A close before the handshake is answered 403 by the server.
        await websocket.close(code=channel.REVOKED)


def _parse(text: str) -> Any:
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None


async def _handle(link: channel.Link, frame: Any) -> None:
    if not isinstance(frame, dict):
        return
    if "id" in frame and "ok" in frame:
        channel.resolve(link, frame)
        return
    kind = frame.get("type")
    if kind == "ping":
        await link.send({"type": "pong"})
    elif kind == "sites" and link.kind == "browser" and isinstance(frame.get("sites"), list):
        _kept, forget = await asyncio.to_thread(
            partial(store.report_sites, seen=tuple(link.host.split(","))),
            link.owner,
            link.device_id,
            frame["sites"],
        )
        for host in forget:
            await link.send({"type": "forget_site", "host": host})


def _reached_by(websocket: WebSocket) -> str:
    """The names this browser reached MIZAN by, comma-joined: MIZAN's own server is
    never a site it uses, by any name (``store.own_hosts``)."""
    names = [websocket.headers.get(name, "") for name in ("host", "x-forwarded-host")]
    return ",".join(
        part.strip()[:255] for name in names for part in name.split(",")[:4] if part.strip()
    )


async def serve(websocket: WebSocket) -> None:
    cred, as_protocol = credential(websocket)
    found = None
    if cred:
        try:
            found = await asyncio.to_thread(store.find, cred)
        except DeviceError:
            found = None
    if found is None:
        await _deny(websocket)
        return
    await websocket.accept(subprotocol=PROTOCOL if as_protocol else None)

    async def close_socket(code: int) -> None:
        await websocket.close(code=code)

    link = channel.Link(
        owner=found.owner,
        device_id=found.device_id,
        kind=found.kind,
        name=found.name,
        platform=found.platform,
        send_text=websocket.send_text,
        close_socket=close_socket,
        loop=asyncio.get_running_loop(),
        host=_reached_by(websocket),
    )
    channel.attach(link)
    seen = time.monotonic()
    try:
        await asyncio.to_thread(store.touch, found.owner, found.device_id)
        if found.kind == "browser":
            await link.send(
                {"type": "hello", "device_id": found.device_id, "kind": found.kind,
                 "name": found.name}
            )  # fmt: skip
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break
            text = message.get("text")
            if text is None:
                raw = message.get("bytes") or b""
                if len(raw) > MAX_FRAME:
                    await close_socket(1009)
                    break
                text = raw.decode("utf-8", errors="replace")
            if len(text) > MAX_FRAME:
                await close_socket(1009)
                break
            frame = _parse(text) if len(text) < 1_000_000 else await asyncio.to_thread(_parse, text)
            await _handle(link, frame)
            if time.monotonic() - seen > SEEN_EVERY:
                seen = time.monotonic()
                link.seen = time.time()
                await asyncio.to_thread(store.touch, found.owner, found.device_id)
    except (WebSocketDisconnect, RuntimeError, OSError, DeviceError, channel.DeviceOffline) as exc:
        # The socket was closed under us (revoked, replaced) or the store failed.
        logger.debug("device socket ended: %s", type(exc).__name__)
    finally:
        channel.detach(link)
        with contextlib.suppress(DeviceError):
            await asyncio.to_thread(store.touch, found.owner, found.device_id)
