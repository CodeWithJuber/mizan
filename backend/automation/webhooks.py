"""
Webhook signatures
==================

A webhook trigger with a secret runs only for a call whose raw body is signed
with that secret (HMAC-SHA256), in either of two headers:

- ``X-Mizan-Signature: sha256=<hex>``, MIZAN's own;
- ``X-Hub-Signature-256: sha256=<hex>``, GitHub's (so a GitHub webhook given
  the same secret works unchanged).

Replay protection is optional: a sender that adds ``X-Mizan-Timestamp`` (Unix
seconds) signs ``<timestamp>.<raw body>`` instead of the body alone, and a call
whose timestamp is more than :data:`TOLERANCE_SECONDS` from now is refused.

Nothing here logs or returns the secret or a signature: :func:`check` answers
only *why* a call is refused.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from collections.abc import Mapping

SIGNATURE_HEADER = "X-Mizan-Signature"
GITHUB_SIGNATURE_HEADER = "X-Hub-Signature-256"
TIMESTAMP_HEADER = "X-Mizan-Timestamp"
TOLERANCE_SECONDS = 300
_TIMESTAMP = re.compile(r"[0-9]{1,12}")
MASK = "********"

_HEX_DIGEST = re.compile(r"[0-9a-fA-F]{64}")


def new_secret() -> str:
    """A fresh signing secret (256 bits, URL-safe)."""
    return secrets.token_urlsafe(32)


def _message(body: bytes, timestamp: int | None) -> bytes:
    return body if timestamp is None else f"{timestamp}.".encode() + body


def sign(secret: str, body: bytes, timestamp: int | None = None) -> str:
    """The header value a sender puts in ``X-Mizan-Signature`` for this body."""
    digest = hmac.new(secret.encode(), _message(body, timestamp), hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def check(
    secret: str | None, body: bytes, headers: Mapping[str, str], *, now: float | None = None
) -> str | None:
    """``None`` when this call is signed with ``secret``; otherwise why it is not:
    ``unreadable`` (no secret to check against), ``unsigned``, ``malformed``,
    ``stale`` (timestamp outside the window) or ``mismatch``."""
    if not secret:
        return "unreadable"
    lowered = {str(key).lower(): str(value) for key, value in headers.items()}
    provided = (
        lowered.get(SIGNATURE_HEADER.lower()) or lowered.get(GITHUB_SIGNATURE_HEADER.lower()) or ""
    ).strip()
    if not provided:
        return "unsigned"
    scheme, _, digest = provided.partition("=")
    if scheme.lower() != "sha256" or not _HEX_DIGEST.fullmatch(digest):
        return "malformed"
    timestamp: int | None = None
    sent_at = lowered.get(TIMESTAMP_HEADER.lower())
    if sent_at is not None:
        # ASCII digits only, at most 12 (str.isdigit() accepts "²" and other
        # scripts' digits, and a long run overflows): any other text is
        # malformed, never an error that would answer differently.
        if not _TIMESTAMP.fullmatch(sent_at.strip()):
            return "malformed"
        timestamp = int(sent_at.strip())
        current = time.time() if now is None else now
        if abs(current - timestamp) > TOLERANCE_SECONDS:
            return "stale"
    expected = sign(secret, body, timestamp).partition("=")[2]
    if not hmac.compare_digest(expected, digest.lower()):
        return "mismatch"
    return None
