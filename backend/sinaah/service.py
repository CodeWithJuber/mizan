"""Making a finished file: check the spec, gather what it names by reference,
render on the server, keep it for its owner (docs/files.md)."""

from __future__ import annotations

import asyncio
import io

from . import formulas, scripture, sheets, slides, store
from .spec import Deck, SpecError, Workbook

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
    scripture.refuse_written(deck)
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
    scripture.refuse_written(book)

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
