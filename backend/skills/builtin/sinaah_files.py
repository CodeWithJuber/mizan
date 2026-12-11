"""Finished-file tools, for every signed-in user (docs/files.md).

``make_slides``, ``make_spreadsheet`` and ``make_image`` take a typed spec
(``sinaah/spec.py``): the model fills fields, MIZAN checks them, renders the file on
the server (an image: asks the image provider, after Iqtisad admits its fee) and keeps
it for the person in the chat they asked in. A workbook's formulas come from an
allow-list MIZAN parses and computes itself (``sinaah/formulas.py``); the result
gives the computed values, so the answer states MIZAN's numbers. Quran and hadith passages are given by
reference and inserted from MIZAN's sources; text the model wrote that is a
passage is refused, and an image prompt may neither hold nor name one. Saving a
file in the person's own store is an edit (``security/approvals.EDIT_TOOLS``).
"""

from __future__ import annotations

from pydantic import ValidationError

from security.auth import current_user_id, request_has_role

from ..base import SkillBase, SkillManifest

_METHODS = {
    "make_slides": "make_slides",
    "make_spreadsheet": "make_spreadsheet",
    "make_image": "make_image",
}


def allows_user_files_tool(tool_name: str, registry, *, native_tools: dict | None = None) -> bool:
    """The shipped file tools are open to every signed-in user (their own files)."""
    method_name = _METHODS.get(tool_name)
    if registry is None or method_name is None or tool_name in (native_tools or {}):
        return False
    skill = registry.get_skill("sinaah_files")
    if type(skill) is not SinaahFilesSkill:
        return False
    actual = registry.get_all_tools().get(tool_name)
    return (
        actual is not None
        and getattr(actual, "__self__", None) is skill
        and getattr(actual, "__func__", None) is getattr(SinaahFilesSkill, method_name)
    )


def _problems(error: ValidationError) -> str:
    """The spec's first problems, by field, for the model to correct."""
    shown = []
    for problem in error.errors()[:5]:
        where = ".".join(str(part) for part in problem.get("loc", ())) or "spec"
        shown.append(f"{where}: {problem.get('msg', 'invalid')}")
    return "; ".join(shown)


class SinaahFilesSkill(SkillBase):
    manifest = SkillManifest(
        name="sinaah_files",
        version="1.0.0",
        description=(
            "Make finished files (a slide deck, a spreadsheet, an image) the person can download."
        ),
        permissions=["files:write"],
        tags=["files", "slides", "pptx", "spreadsheet", "xlsx", "image", "sinaah"],
    )

    def __init__(self, config: dict | None = None):
        super().__init__(config)
        self._tools = {name: getattr(self, method) for name, method in _METHODS.items()}

    async def execute(self, params: dict, context: dict | None = None) -> dict:
        data = dict(params)
        tool = self._tools.get(str(data.pop("tool", "make_slides")))
        if tool is None:
            return {"error": "Unknown file tool"}
        result: dict = await tool(data)
        return result

    async def make_slides(self, params: dict) -> dict:
        """Render a deck spec to .pptx and an HTML deck, saved in this chat."""
        from sinaah import service
        from sinaah.spec import Deck

        return await self._make(Deck, service.make_slides, params, "deck")

    async def make_spreadsheet(self, params: dict) -> dict:
        """Render a workbook spec to .xlsx, saved in this chat."""
        from sinaah import service
        from sinaah.spec import Workbook

        return await self._make(Workbook, service.make_spreadsheet, params, "workbook")

    async def make_image(self, params: dict) -> dict:
        """Ask the image provider for a picture (its fee admitted first), kept in this
        chat as a chat image and a file."""
        from sinaah import service
        from sinaah.spec import ImageSpec

        made = await self._make(ImageSpec, service.make_image, params, "image")
        if "file" in made:
            # The fee first, so the run's timeline shows what the picture cost.
            fee = made["file"].pop("fee", None)
            made = {"fee": fee, **made, "image": made["file"].pop("image")}
        return made

    async def _make(self, model, make, params: dict, what: str) -> dict:
        from api import iqtisad
        from sinaah import images, scripture, store
        from sinaah.spec import SpecError
        from workspace.context import current_chat_session

        owner = current_user_id()
        if not owner:
            return {"error": "Authentication required"}
        try:
            spec = model.model_validate(params)
        except ValidationError as exc:
            return {
                "error": f"The {what} spec is not valid: {_problems(exc)}",
                "code": "invalid_spec",
            }
        session_id = current_chat_session() or ""
        extra = {"admin": bool(request_has_role("admin"))} if what == "image" else {}
        try:
            made = await make(owner, spec, session_id=session_id, **extra)
        except SpecError as exc:
            return {"error": exc.message, "code": exc.code}
        except scripture.SourceUnavailable as exc:
            return {"error": exc.message, "code": exc.code}
        except store.TooLarge as exc:
            return {"error": str(exc), "code": exc.code}
        except images.ImageFailed as exc:
            failed: dict = {"error": exc.message, "code": exc.code}
            if exc.fee_usd:
                failed["fee"] = {"usd": round(exc.fee_usd, 6)}
            return failed
        except iqtisad.BudgetExhausted as exc:
            return {"error": str(exc), "code": "budget_exhausted", "budget": exc.public()}
        except OSError:
            return {"error": "File storage is unavailable; try again later", "code": "unavailable"}
        return {
            "artifact": {"id": made["id"], "kind": "file", "session_id": session_id},
            "file": made,
        }

    def get_tool_schemas(self) -> list[dict]:
        from sinaah.spec import Deck, ImageSpec, Workbook

        schema = Deck.model_json_schema()
        schema.pop("title", None)
        book = Workbook.model_json_schema()
        book.pop("title", None)
        picture = ImageSpec.model_json_schema()
        picture.pop("title", None)
        return [
            {
                "name": "make_slides",
                "description": (
                    "Make a slide deck the person can download as .pptx (and view as a "
                    "web page). Fill the fields: a title, then 1-40 slides, each with a "
                    "title and at most 12 short bullets, speaker notes, and at most one "
                    "of: a chart (numbers exactly as computed), one of the person's "
                    "images by its id, or a Quran or hadith passage by reference "
                    '(quran: "2:255", hadith: "Bukhari 1"). Never write Quran or '
                    "hadith text yourself: MIZAN inserts it from its sources and "
                    "refuses a deck that holds it."
                ),
                "input_schema": schema,
            },
            {
                "name": "make_spreadsheet",
                "description": (
                    "Make a spreadsheet the person can download as .xlsx. Fill the "
                    "fields: a title, then 1-10 sheets, each with a name, column "
                    "headers and rows of cells: a number exactly as given or computed, "
                    "text, true/false, empty (null) or a formula as "
                    '{"formula": "=SUM(B2:B9)"}. Formulas may use only SUM, AVERAGE, '
                    "MIN, MAX, COUNT, ROUND, IF, arithmetic and comparisons over cells "
                    "of their own sheet. A sheet may have one chart of its columns, "
                    "named by their headers. The result gives each formula's value as "
                    "MIZAN computed it: state those numbers. Never write Quran or "
                    "hadith text into a cell."
                ),
                "input_schema": book,
            },
            {
                "name": "make_image",
                "description": (
                    "Draw a picture the person asked for (an illustration, a poster, a "
                    "photo-like scene) with MIZAN's image service; it costs the person a "
                    "fixed fee from their spending limit. Give a short title and a prompt "
                    "describing what to draw. Never ask for Quran or hadith text, verses "
                    "or their calligraphy in an image: MIZAN refuses such a prompt; offer "
                    "a slide deck or document with the passage by reference instead."
                ),
                "input_schema": picture,
            },
        ]
