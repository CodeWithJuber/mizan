"""Pictures drawn by an image provider MIZAN already routes (docs/files.md#images).

The model writes what to draw (``spec.ImageSpec``); ``scripture.refuse_in_image``
refuses a prompt that holds or names Quran or hadith text before anything is paid for.
OpenRouter's Images API draws it: the model ``MIZAN_IMAGE_MODEL`` is looked up in the
provider's live list of image models first (:func:`check_model`, so a model it no
longer offers is refused before any fee is held), then one request is sent with
``OPENROUTER_API_KEY`` after Iqtisad has admitted the held fee (``MIZAN_IMAGE_FEE_USD``,
``service.make_image``). It is sent once and never retried, so it is charged once: the
provider's own ``usage.cost`` when the answer gives one, else the held fee.

The answer is outside data, read with bounds: at most :data:`MAX_ANSWER_BYTES`,
parsed off the event loop, and only inline bytes (``b64_json``) of a PNG, JPEG or WebP
picture are taken; a link in it is never fetched (the provider's links are signed and
expire), SVG and GIF are refused, and its words are never shown. The picture is then
prepared as a chat image is (``perception/basar.py``: decoded with a pixel limit,
re-encoded without its metadata).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import math
import os
import time
from dataclasses import dataclass

import httpx

ENDPOINT = "https://openrouter.ai/api/v1/images"
MODELS = "https://openrouter.ai/api/v1/images/models"
DEFAULT_MODEL = "google/gemini-2.5-flash-image"
# The hold before sending; the provider's own cost is charged when it gives one.
DEFAULT_FEE_USD = 0.06
MAX_ANSWER_BYTES = 20 * 1024 * 1024
MAX_LIST_BYTES = 2 * 1024 * 1024
LIST_SECONDS = 3600.0
TIMEOUT = httpx.Timeout(120.0, connect=10.0)
LIST_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
WALL_SECONDS = 150.0
# What MIZAN keeps; SVG (a document that can carry scripts) and GIF are refused.
MEDIA_TYPES = {"image/png", "image/jpeg", "image/webp"}
# MIZAN's own line after every prompt: the provider is asked to draw no scripture.
GUARD = "Do not write any Quran verse, hadith or other scripture text in the image."
# And no creature in it: MIZAN makes no picture of a person, an animal or a god, and
# cannot check what the provider draws, so every request asks for none.
FIGURES = (
    "Show no people, no animals, no faces, no figures: only places, plants, objects or patterns."
)

logger = logging.getLogger(__name__)

# Tests hand an offline transport here; None is the network.
TRANSPORT: httpx.AsyncBaseTransport | None = None

# The provider's image models as last read: (when, ids).
_LISTED: tuple[float, frozenset[str]] | None = None


class ImageFailed(RuntimeError):
    """No picture was made. ``charged`` says whether the fee stays: the provider may
    have made (and billed) it unless it refused the request outright."""

    def __init__(self, code: str, message: str, *, charged: bool = True):
        super().__init__(message)
        self.code = code
        self.message = message
        self.charged = charged
        # What the person was charged for it (``service.make_image`` sets it).
        self.fee_usd = 0.0


@dataclass(frozen=True)
class Drawn:
    """A picture as the provider sent it, and what it says the picture cost."""

    data: bytes
    cost_usd: float | None


OFF_MESSAGE = "Making pictures is not turned on on this server."


def enabled() -> bool:
    """Whether this server draws pictures at all (``MIZAN_IMAGE_GENERATION``, an
    administrator's setting). Only the word ``on`` turns it on; anything else, or
    nothing, is off: no guard of a picture's content has met its bars (docs/files.md),
    so drawing is opt-in."""
    return os.getenv("MIZAN_IMAGE_GENERATION", "").strip().lower() == "on"


def model() -> str:
    return os.getenv("MIZAN_IMAGE_MODEL", "").strip() or DEFAULT_MODEL


def fee() -> float:
    """What is held for one picture, in USD; a value that is not a finite,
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


def _headers(credential: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {credential}",
        "HTTP-Referer": os.getenv("OPENROUTER_REFERER", "https://github.com/CodeWithJuber/mizan"),
        "X-Title": "MIZAN",
    }


def _ids(body: bytes) -> frozenset[str]:
    """The model ids of the provider's list (``{"data": [{"id": …}, …]}``)."""
    listed = json.loads(body)
    rows = listed.get("data") if isinstance(listed, dict) else listed
    if not isinstance(rows, list):
        raise ValueError("no list of models")
    return frozenset(
        str(row["id"]) for row in rows if isinstance(row, dict) and isinstance(row.get("id"), str)
    )


async def _read_list(credential: str) -> frozenset[str]:
    async with (
        httpx.AsyncClient(timeout=LIST_TIMEOUT, transport=TRANSPORT) as client,
        client.stream("GET", MODELS, headers=_headers(credential)) as response,
    ):
        if response.status_code >= 400:
            raise ValueError(f"HTTP {response.status_code}")
        read = bytearray()
        async for chunk in response.aiter_bytes():
            read += chunk
            if len(read) > MAX_LIST_BYTES:
                raise ValueError("the list was too large")
    return await asyncio.to_thread(_ids, bytes(read))


_UNLISTED = (
    "The image model this server is set to use is not offered by the image service "
    "now, so no picture was made and nothing was charged: an administrator chooses "
    "another (MIZAN_IMAGE_MODEL) under Settings → Developer → System settings."
)
_NO_LIST = (
    "MIZAN could not read the image service's list of models just now, so no picture "
    "was made and nothing was charged. Try again in a few minutes."
)


async def check_model(credential: str) -> str:
    """The model to draw with, once the provider's live list holds it; else
    ``ImageFailed`` (nothing charged) with the reason in the log for the
    administrator. The list is read on the server and kept for an hour."""
    global _LISTED
    wanted = model()
    now = time.monotonic()
    if _LISTED is None or now - _LISTED[0] > LIST_SECONDS:
        try:
            ids = await _read_list(credential)
        except (OSError, ValueError, KeyError, TypeError, httpx.HTTPError) as error:
            logger.warning("images: the provider's model list could not be read: %s", error)
            raise ImageFailed("image_unavailable", _NO_LIST, charged=False) from None
        _LISTED = (now, ids)
    if wanted not in _LISTED[1]:
        logger.warning(
            "images: MIZAN_IMAGE_MODEL is not in the provider's list of %d image models",
            len(_LISTED[1]),
        )
        raise ImageFailed("image_unavailable", _UNLISTED, charged=False)
    return wanted


def _cost(answer: dict) -> float | None:
    """The provider's ``usage.cost``, when it is a finite non-negative number."""
    usage = answer.get("usage")
    cost = usage.get("cost") if isinstance(usage, dict) else None
    if isinstance(cost, bool) or not isinstance(cost, int | float):
        return None
    return float(cost) if math.isfinite(cost) and cost >= 0 else None


_MAGIC = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
)


def _sniffed(data: bytes) -> str:
    for head, media_type in _MAGIC:
        if data.startswith(head):
            return media_type
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def _picture(body: bytes) -> Drawn:
    """The first picture of an Images API answer, as inline bytes."""
    try:
        answer = json.loads(body)
        first = answer["data"][0]
    except (ValueError, KeyError, IndexError, TypeError):
        raise ImageFailed(
            "image_failed", "The image service sent an answer MIZAN cannot read."
        ) from None
    if not isinstance(first, dict):
        raise ImageFailed("image_failed", "The image service sent an answer MIZAN cannot read.")
    inline = first.get("b64_json")
    if not isinstance(inline, str) or not inline:
        # A link only (it expires, and MIZAN never fetches one) or no picture at all.
        raise ImageFailed("image_failed", "The image service answered without the picture's bytes.")
    declared = str(first.get("media_type") or "").lower()
    if declared and declared not in MEDIA_TYPES:
        raise ImageFailed(
            "image_failed",
            "The image service sent a kind of picture MIZAN does not keep (only PNG, "
            "JPEG and WebP).",
        )
    try:
        data = base64.b64decode(inline, validate=True)
    except (binascii.Error, ValueError):
        raise ImageFailed(
            "image_failed", "The image service sent a picture MIZAN cannot read."
        ) from None
    if _sniffed(data) not in MEDIA_TYPES:
        raise ImageFailed("image_failed", "The image service sent a picture MIZAN cannot read.")
    return Drawn(data, _cost(answer))


async def _ask(prompt: str, credential: str, drawing: str) -> bytes:
    body = {
        "model": drawing,
        "prompt": f"{prompt}\n\n{GUARD}\n{FIGURES}",
        "n": 1,
        "response_format": "b64_json",
    }
    async with (
        httpx.AsyncClient(timeout=TIMEOUT, transport=TRANSPORT) as client,
        client.stream("POST", ENDPOINT, json=body, headers=_headers(credential)) as response,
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


async def draw(prompt: str, credential: str, drawing: str | None = None) -> Drawn:
    """Ask the provider once for a picture of ``prompt`` with the model ``drawing``
    (checked by :func:`check_model`); its bytes as sent and its stated cost.

    The depiction guard runs here too, so no caller reaches the provider without it."""
    from . import depiction, reader

    if not enabled():
        raise ImageFailed("images_off", OFF_MESSAGE, charged=False)
    try:
        refused = depiction.verdict(prompt) or await reader.verdict(prompt)
    except depiction.DepictionUnavailable as unready:
        raise ImageFailed(unready.code, unready.message, charged=False) from None
    if refused is not None:
        raise ImageFailed(refused[0], refused[1], charged=False)
    try:
        body = await asyncio.wait_for(_ask(prompt, credential, drawing or model()), WALL_SECONDS)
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
