"""Pictures drawn by an image provider MIZAN already routes (docs/files.md#images).

The model writes what to draw (``spec.ImageSpec``); ``scripture.refuse_in_image``
refuses a prompt that holds or names Quran or hadith text before anything is paid for.
OpenRouter draws it: one chat-completions request asking for an image, sent with
``OPENROUTER_API_KEY`` to the model ``MIZAN_IMAGE_MODEL``, after Iqtisad has admitted
its fixed fee (``MIZAN_IMAGE_FEE_USD``, ``service.make_image``). It is sent once and
never retried, so it is charged once.

The answer is outside data, read with bounds: at most :data:`MAX_ANSWER_BYTES`,
parsed off the event loop, and only an inline ``data:image/...;base64`` picture is
taken; a link in it is never fetched, and its words are never shown. The picture is
then prepared as a chat image is (``perception/basar.py``: decoded with a pixel
limit, re-encoded without its metadata).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import math
import os

import httpx

ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "google/gemini-2.5-flash-image"
DEFAULT_FEE_USD = 0.04
MAX_ANSWER_BYTES = 20 * 1024 * 1024
TIMEOUT = httpx.Timeout(120.0, connect=10.0)
WALL_SECONDS = 150.0
# MIZAN's own line after every prompt: the provider is asked to draw no scripture.
GUARD = "Do not write any Quran verse, hadith or other scripture text in the image."

# Tests hand an offline transport here; None is the network.
TRANSPORT: httpx.AsyncBaseTransport | None = None


class ImageFailed(RuntimeError):
    """No picture was made. ``charged`` says whether the fee stays: the provider may
    have made (and billed) it unless it refused the request outright."""

    def __init__(self, code: str, message: str, *, charged: bool = True):
        super().__init__(message)
        self.code = code
        self.message = message
        self.charged = charged


def model() -> str:
    return os.getenv("MIZAN_IMAGE_MODEL", "").strip() or DEFAULT_MODEL


def fee() -> float:
    """What one picture costs the person, in USD; a value that is not a finite,
    non-negative number is ignored for the default."""
    try:
        value = float(os.getenv("MIZAN_IMAGE_FEE_USD", "").strip() or DEFAULT_FEE_USD)
    except ValueError:
        return DEFAULT_FEE_USD
    return value if math.isfinite(value) and value >= 0 else DEFAULT_FEE_USD


def key() -> str:
    """The provider's key, or raise ``ImageFailed`` before anything is paid for."""
    found = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not found:
        raise ImageFailed(
            "image_unavailable",
            "No image provider is set up on this server: an administrator adds an "
            "OpenRouter key under Settings → Developer → Providers.",
            charged=False,
        )
    return found


def _picture(body: bytes) -> bytes:
    """The first inline picture of a chat-completions answer."""
    try:
        answer = json.loads(body)
        images = answer["choices"][0]["message"].get("images") or []
        url = str(images[0]["image_url"]["url"]) if images else ""
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise ImageFailed(
            "image_failed", "The image service sent an answer MIZAN cannot read."
        ) from None
    head, _, data = url.partition(",")
    if not (head.startswith("data:image/") and head.endswith(";base64")):
        raise ImageFailed("image_failed", "The image service answered without a picture.")
    try:
        return base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise ImageFailed(
            "image_failed", "The image service sent a picture MIZAN cannot read."
        ) from None


async def _ask(prompt: str, credential: str) -> bytes:
    body = {
        "model": model(),
        "messages": [{"role": "user", "content": f"{prompt}\n\n{GUARD}"}],
        "modalities": ["image", "text"],
    }
    headers = {
        "Authorization": f"Bearer {credential}",
        "HTTP-Referer": os.getenv("OPENROUTER_REFERER", "https://github.com/CodeWithJuber/mizan"),
        "X-Title": "MIZAN",
    }
    async with (
        httpx.AsyncClient(timeout=TIMEOUT, transport=TRANSPORT) as client,
        client.stream("POST", ENDPOINT, json=body, headers=headers) as response,
    ):
        if response.status_code >= 400:
            # Refused outright: nothing was drawn, so nothing is charged.
            raise ImageFailed(
                "image_failed",
                f"The image service refused the request (HTTP {response.status_code}).",
                charged=False,
            )
        read = bytearray()
        async for chunk in response.aiter_bytes():
            read += chunk
            if len(read) > MAX_ANSWER_BYTES:
                raise ImageFailed("image_failed", "The image service's answer was too large.")
    return bytes(read)


async def draw(prompt: str, credential: str) -> bytes:
    """Ask the provider once for a picture of ``prompt``; its bytes as sent."""
    try:
        body = await asyncio.wait_for(_ask(prompt, credential), WALL_SECONDS)
    except ImageFailed:
        raise
    except (httpx.ConnectError, httpx.ConnectTimeout):
        # Never reached the provider: nothing can have been drawn or billed.
        raise ImageFailed(
            "image_failed",
            "The image service could not be reached; try again later.",
            charged=False,
        ) from None
    except (TimeoutError, httpx.HTTPError):
        raise ImageFailed(
            "image_failed", "The image service did not finish the picture; try again later."
        ) from None
    return await asyncio.to_thread(_picture, body)
