"""Finished-file tools, for every signed-in user (docs/files.md).

``make_slides`` takes a typed deck spec (``sinaah/spec.py``): the model fills
fields, MIZAN checks them, renders the deck on the server and keeps it for the
person in the chat they asked in. Quran and hadith passages are given by
reference and inserted from MIZAN's sources; text the model wrote that is a
passage is refused. Saving a file in the person's own store is an edit
(``security/approvals.EDIT_TOOLS``).
"""

from __future__ import annotations

from pydantic import ValidationError

from security.auth import current_user_id

from ..base import SkillBase, SkillManifest

_METHODS = {"make_slides": "make_slides"}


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
        description="Make finished files (a slide deck) the person can download.",
        permissions=["files:write"],
        tags=["files", "slides", "pptx", "sinaah"],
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
        from sinaah import scripture, service, store
        from sinaah.spec import Deck, SpecError
        from workspace.context import current_chat_session

        owner = current_user_id()
        if not owner:
            return {"error": "Authentication required"}
        try:
            deck = Deck.model_validate(params)
        except ValidationError as exc:
            return {
                "error": f"The deck spec is not valid: {_problems(exc)}",
                "code": "invalid_spec",
            }
        session_id = current_chat_session() or ""
        try:
            made = await service.make_slides(owner, deck, session_id=session_id)
        except SpecError as exc:
            return {"error": exc.message, "code": exc.code}
        except scripture.SourceUnavailable as exc:
            return {"error": exc.message, "code": exc.code}
        except store.TooLarge as exc:
            return {"error": str(exc), "code": exc.code}
        except OSError:
            return {"error": "File storage is unavailable; try again later", "code": "unavailable"}
        return {
            "artifact": {"id": made["id"], "kind": "file", "session_id": session_id},
            "file": made,
        }

    def get_tool_schemas(self) -> list[dict]:
        from sinaah.spec import Deck

        schema = Deck.model_json_schema()
        schema.pop("title", None)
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
            }
        ]
