"""The client address MIZAN counts its limits by (sign-ups, logins, recovery tries).

Only the address a trusted proxy wrote counts. When the direct peer is a trusted proxy
(``MIZAN_TRUSTED_PROXIES``; by default loopback and Docker's bridge networks, where the
bundled nginx runs), the client is its ``X-Real-IP``, else the right-most
``X-Forwarded-For`` entry: the one that proxy added, never one a client sent before it.
Any other peer is counted by its own address, whatever headers it sends. The bundled
nginx sets both headers to ``$remote_addr``, and the production image runs uvicorn with
``--no-proxy-headers`` so uvicorn's own handling (which reads the left-most entry when
every peer is trusted) never runs first.
"""

from __future__ import annotations

import functools
import ipaddress
import logging
import os
from collections.abc import Iterable

from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger("mizan.security.client_address")

Network = ipaddress.IPv4Network | ipaddress.IPv6Network
Address = ipaddress.IPv4Address | ipaddress.IPv6Address

# Loopback, and the address pools Docker gives a compose network by default.
DEFAULT_TRUSTED = "127.0.0.0/8, ::1, 172.16.0.0/12"


def _address(text: str) -> Address | None:
    try:
        found = ipaddress.ip_address(text.strip())
    except ValueError:
        return None
    if isinstance(found, ipaddress.IPv6Address) and found.ipv4_mapped is not None:
        return found.ipv4_mapped
    return found


def trusted_proxies(setting: str | None = None) -> tuple[Network, ...]:
    """The networks whose forwarded headers are believed. ``none`` trusts no peer;
    an entry that is not an address or network is skipped with a warning."""
    text = os.getenv("MIZAN_TRUSTED_PROXIES") if setting is None else setting
    if text is None or not text.strip():
        text = DEFAULT_TRUSTED
    return _parse(text.strip())


@functools.lru_cache(maxsize=8)
def _parse(text: str) -> tuple[Network, ...]:
    if text.lower() == "none":
        return ()
    networks: list[Network] = []
    for entry in text.split(","):
        entry = entry.strip()
        if not entry:
            continue
        try:
            networks.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            logger.warning("MIZAN_TRUSTED_PROXIES: %r is not an address or network", entry)
    return tuple(networks)


def _trusted(peer: str, networks: Iterable[Network]) -> bool:
    address = _address(peer)
    return address is not None and any(address in network for network in networks)


def forwarded_client(headers: dict[str, str]) -> str | None:
    """The client a trusted proxy wrote: X-Real-IP, else the right-most
    X-Forwarded-For entry; None when what it wrote is not an address."""
    real = headers.get("x-real-ip")
    if real is not None:
        address = _address(real)
        if address is not None:
            return str(address)
    forwarded = headers.get("x-forwarded-for")
    if forwarded is not None:
        address = _address(forwarded.split(",")[-1])
        if address is not None:
            return str(address)
    return None


class ClientAddress:
    """ASGI middleware: rewrites ``scope["client"]`` (and the scheme) from a trusted
    proxy's headers, so every limit reads ``request.client.host`` as the client."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            client = scope.get("client")
            if client and _trusted(client[0], trusted_proxies()):
                headers = {
                    name.decode("latin-1").lower(): value.decode("latin-1")
                    for name, value in scope.get("headers", [])
                }
                found = forwarded_client(headers)
                proto = headers.get("x-forwarded-proto", "").split(",")[-1].strip().lower()
                if found is not None or proto in ("http", "https"):
                    scope = dict(scope)
                    if found is not None:
                        scope["client"] = (found, 0)
                    if proto in ("http", "https"):
                        websocket = scope["type"] == "websocket"
                        scope["scheme"] = (
                            {"http": "ws", "https": "wss"}[proto] if websocket else proto
                        )
        await self.app(scope, receive, send)
