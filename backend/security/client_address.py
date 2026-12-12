"""The client address MIZAN counts its limits by (sign-ups, logins, recovery tries).

Only the address a trusted proxy wrote counts. When the direct peer is a trusted proxy
(``MIZAN_TRUSTED_PROXIES``; by default loopback and Docker's bridge networks, where the
bundled nginx runs), the client is its ``X-Real-IP``, else the right-most
``X-Forwarded-For`` entry: the one that proxy added, never one a client sent before it.
Any other peer is counted by its own address, whatever headers it sends. The bundled
nginx sets both headers to ``$remote_addr``, and the production image runs uvicorn with
``--no-proxy-headers`` so uvicorn's own handling (which reads the left-most entry when
every peer is trusted) never runs first.

A private peer that sends those headers without being trusted (the proxy on a network
outside ``MIZAN_TRUSTED_PROXIES``) makes every client one address; that is logged once
per process with the peer's own address and reported by ``mizan doctor``. Limits key an
IPv6 client by its /64 (``limit_key``), the network one subscriber is given.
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


def limit_key(host: str) -> str:
    """The client a limit counts: an IPv6 address by its /64 (one subscriber's network,
    in which it may use any address), any other address as it is."""
    address = _address(host)
    if isinstance(address, ipaddress.IPv6Address):
        return str(ipaddress.IPv6Network((address, 64), strict=False))
    return host if address is None else str(address)


# The first private peer seen forwarding a client without being trusted (logged once).
_UNTRUSTED_SENDER: str | None = None
_FORWARDING = (b"x-real-ip", b"x-forwarded-for")
# Where a proxy on the same host or network sits (Docker's pools, a LAN, loopback).
_PRIVATE = _parse("10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 127.0.0.0/8, ::1, fc00::/7")


def untrusted_sender() -> str | None:
    """A private peer that sent X-Real-IP or X-Forwarded-For but is not trusted, if one
    did since this process started: its own address, never what it sent."""
    return _UNTRUSTED_SENDER


def _note_untrusted(peer: str, headers: Iterable[tuple[bytes, bytes]]) -> None:
    global _UNTRUSTED_SENDER
    if not _trusted(peer, _PRIVATE):
        return  # a client on the internet sending these is ignored, not a proxy to name
    address = _address(peer)
    if not any(name.lower() in _FORWARDING for name, _ in headers):
        return
    _UNTRUSTED_SENDER = str(address)
    logger.warning(
        "Peer %s sent X-Real-IP or X-Forwarded-For but is not in MIZAN_TRUSTED_PROXIES, "
        "so every client it forwards is counted as that one address (sign-up, sign-in "
        "and recovery limits). If it is your proxy, add its network to "
        "MIZAN_TRUSTED_PROXIES (docs/accounts.md).",
        address,
    )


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
            elif client and _UNTRUSTED_SENDER is None:
                _note_untrusted(client[0], scope.get("headers", []))
        await self.app(scope, receive, send)
