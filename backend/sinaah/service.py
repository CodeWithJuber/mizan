"""Making a finished file: check the spec, gather what it names by reference,
render on the server (or, for an image, pay for and ask the image provider),
keep it for its owner (docs/files.md)."""

from __future__ import annotations

import asyncio
import io

from . import depiction, formulas, images, scripture, sheets, slides, store
from .spec import Deck, ImageSpec, SpecError, Workbook

# Computed cells a result names per sheet; the file holds every one.
SHOWN_COMPUTED = 200


def plain_name(title: str, extension: str) -> str:
    """The ASCII download name every client reads (``writing.export.filename``)."""
    from writing import export

    return f"{export.plain_name(title)}.{extension}"


def _pictures(owner: str, deck: Deck) -> dict[int, slides.Picture]:
    """The owner's own kept images the deck names; another person's never resolve."""
    from PIL import Image

    from perception import basar

    found: dict[int, slides.Picture] = {}
    for index, slide in enumerate(deck.slides):
        if slide.image is None:
            continue
        kept = basar.load(owner, slide.image.sha)
        if kept is None:
            raise SpecError(
                "image_not_found",
                f"Slide {index + 1} names an image that is not one of yours; attach it "
                "in the chat first.",
            )
        with Image.open(io.BytesIO(kept.data)) as picture:
            width, height = picture.size
        found[index] = slides.Picture(
            kept.data, kept.media_type, width, height, slide.image.alt or slide.title
        )
    return found


async def make_slides(owner: str, deck: Deck, *, session_id: str = "") -> dict:
    """A deck as ``.pptx`` and a self-contained HTML deck, kept for ``owner``."""
    await scripture.refuse_written(deck)
    pictures = await asyncio.to_thread(_pictures, owner, deck)
    passages = await scripture.gather(deck)

    def render() -> dict:
        deck_bytes = slides.pptx(deck, passages, pictures)
        page = slides.page(deck, passages, pictures)
        return store.put(
            owner,
            title=deck.title,
            kind="slides",
            session_id=session_id,
            forms={
                "pptx": (deck_bytes, plain_name(deck.title, "pptx")),
                "html": (page, plain_name(deck.title, "html")),
            },
        )

    return await asyncio.to_thread(render)


async def make_spreadsheet(owner: str, book: Workbook, *, session_id: str = "") -> dict:
    """A workbook as ``.xlsx``, kept for ``owner``, with every formula's value as
    MIZAN computed it (``computed``: sheet → cell → value), so the answer states
    those numbers and not the model's."""
    await scripture.refuse_written(book)

    def render() -> dict:
        computed = {sheet.name: formulas.compute(sheet) for sheet in book.sheets}
        made = store.put(
            owner,
            title=book.title,
            kind="spreadsheet",
            session_id=session_id,
            forms={"xlsx": (sheets.xlsx(book), plain_name(book.title, "xlsx"))},
        )
        shown = {
            name: dict(list(cells.items())[:SHOWN_COMPUTED]) for name, cells in computed.items()
        }
        return {**made, "computed": shown}

    return await asyncio.to_thread(render)


async def make_image(
    owner: str, spec: ImageSpec, *, session_id: str = "", admin: bool = False
) -> dict:
    """A picture of ``spec.prompt`` from the image provider, kept for ``owner`` as a
    chat image (Basar) and as a file. Everything that can refuse it is checked before
    the fee is held (the scripture check, the key, room in the person's files, the
    model in the provider's live list); the fee is charged once (the provider's
    stated cost, else the held fee), or released when the provider refused the
    request outright (``images.ImageFailed.charged``). What was charged is returned
    as ``fee`` so the run's timeline shows it."""
    from api import iqtisad
    from perception import basar

    # Off by default: nothing is read, asked or charged (docs/files.md#images-off).
    if not images.enabled():
        raise SpecError("images_off", images.OFF_MESSAGE)
    # A quoted passage keeps its own reason (``scripture_in_image``); for anything else
    # the depiction guard (no setting, no override) speaks first, also when the
    # scripture sources cannot be read, and always before a fee is held.
    try:
        await scripture.refuse_in_image(spec)
    except SpecError as refused:
        if refused.code == "deen_in_image":
            # The deen reason stands, unless a sacred figure is what is asked for.
            depiction.refuse(spec, sacred_only=True)
        elif refused.code != "scripture_in_image":
            depiction.refuse(spec)
        raise
    # Unreadable scripture sources: nothing is made either way (and ``images.draw``
    # checks the guard once more before any request).
    depiction.refuse(spec)
    credential = images.key()
    if await asyncio.to_thread(store.room, owner) < basar.MAX_BYTES:
        raise store.TooLarge(
            f"Your files are close to the {store.MAX_OWNER_BYTES // (1024 * 1024)} MB you "
            "may keep; delete some on the Files page before making an image."
        )
    model = await images.check_model(credential)
    fee = iqtisad.hold_fee(owner, images.fee(), f"image:{model}", admin=admin)
    try:
        drawn = await images.draw(spec.prompt, credential, model)
    except images.ImageFailed as failed:
        if failed.charged:
            failed.fee_usd = fee.charge()
        else:
            fee.release()
        raise
    except BaseException:
        fee.charge()  # it may have been drawn upstream
        raise
    charged = {"usd": round(fee.charge(drawn.cost_usd), 6), "held_usd": fee.usd}
    try:
        picture = await asyncio.to_thread(basar.prepare, drawn.data)
    except basar.ImageError:
        unreadable = images.ImageFailed(
            "image_failed", "The image service sent a picture MIZAN cannot read."
        )
        unreadable.fee_usd = charged["usd"]
        raise unreadable from None
    form = "png" if picture.media_type == "image/png" else "jpg"

    def keep() -> dict:
        basar.store(owner, picture)
        made = store.put(
            owner,
            title=spec.title,
            kind="image",
            session_id=session_id,
            forms={form: (picture.data, plain_name(spec.title, form))},
        )
        return {
            **made,
            "image": {"sha": picture.sha, "media_type": picture.media_type},
            "fee": charged,
        }

    return await asyncio.to_thread(keep)
