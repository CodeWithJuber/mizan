"""Making a finished file: check the spec, gather what it names by reference,
render on the server (or, for an image, pay for and ask the image provider),
keep it for its owner (docs/files.md)."""

from __future__ import annotations

import asyncio
import io

from . import depiction, formulas, images, reader, scripture, sheets, sites, slides, store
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
    # Nothing is asked or charged before every check has passed: the scripture check, the
    # sacred guard (no setting, no override, also when the scripture sources cannot be
    # read, which stand as ``SourceUnavailable``), then the request read by evidence
    # (``reader.py``: a person, an animal or a god).
    try:
        await scripture.refuse_in_image(spec)
    except SpecError as refused:
        if getattr(refused, "guessed", False):
            depiction.refuse(spec)  # a sacred figure's reason beats a guessed request
        raise
    depiction.refuse(spec)
    await reader.refuse(spec)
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


async def check_site_scripture(owner: str, workspace_id: str, site_id: str) -> None:
    """Refuse a publish when a file of the site quotes the Quran or a hadith differently
    from MIZAN's source (``SpecError("site_quote_altered")``, naming the file and the
    reference), holds more quotations than a check reads (``site_too_many_quotations``),
    or cannot be checked (``SourceUnavailable``: the indexes are not loaded, or a source
    cannot be read). Every text file the site publishes is read (``sites.TEXT_SUFFIXES``),
    every reference in it, and a run of Quranic words given with no reference is read
    against its nearest ayah; a failure to read anything publishes nothing."""
    from tadbir import muhasaba

    found = await scripture._checked()  # the indexes must be loaded: else nothing is published
    files = await asyncio.to_thread(sites.page_texts, owner, workspace_id, site_id)
    with muhasaba.sources():
        for path, text in files.items():
            try:
                findings = await muhasaba.scripture(
                    text, strict=True, index=found.quran, owner=owner
                )
            except muhasaba.SourceDown as down:
                raise scripture.SourceUnavailable(
                    "scripture_check_unavailable",
                    f"MIZAN could not read the source of {down.label} to check {path}.",
                ) from down
            except muhasaba.TooManyQuotations as many:
                raise SpecError(
                    "site_too_many_quotations",
                    f"The file {path} has {many.count} Quran or hadith quotations, more than "
                    f"the {muhasaba.STRICT_LIMIT} MIZAN checks in one file, so nothing was "
                    "published. Split the file or take some quotations out.",
                ) from many
            for finding in findings:
                raise SpecError(
                    "site_quote_altered",
                    f"The file {path} quotes {finding['reference']} differently from MIZAN's "
                    "source, so nothing was published. Change it to the source's words (or "
                    "remove the quotation), build the project again and publish a new draft.",
                )
