"""My computer: the ``my_computer`` tool, for every signed-in user with a computer online.

The tool is offered (through ``mizan_discover_tools``) only while one of the person's
computers is connected. Each call is checked by ``devices.computer.before_gate`` inside
the agent's gates, which issues a ticket for exactly that step; this handler sends only
a step with a ticket, so a call that skipped the gates sends nothing.
See ``devices/computer.py`` and docs/my-computer.md.
"""

from __future__ import annotations

from security.auth import current_user_id

from ..base import SkillBase, SkillManifest

TOOL = "my_computer"


def allows_user_computer_tool(
    tool_name: str, registry, *, native_tools: dict | None = None
) -> bool:
    """The shipped tool is open to every signed-in user (their own computers only)."""
    if registry is None or tool_name != TOOL or tool_name in (native_tools or {}):
        return False
    skill = registry.get_skill("my_computer")
    if type(skill) is not MyComputerSkill:
        return False
    actual = registry.get_all_tools().get(tool_name)
    return (
        actual is not None
        and getattr(actual, "__self__", None) is skill
        and getattr(actual, "__func__", None) is MyComputerSkill.my_computer
    )


class MyComputerSkill(SkillBase):
    manifest = SkillManifest(
        name="my_computer",
        version="1.0.0",
        description="See the person's own computer screen and use its mouse and keyboard "
        "through the MIZAN helper they connected.",
        permissions=["device:computer"],
        tags=["computer", "desktop", "device"],
    )

    def __init__(self, config: dict | None = None):
        super().__init__(config)
        self._tools = {TOOL: self.my_computer}

    async def execute(self, params: dict, context: dict | None = None) -> dict:
        return await self.my_computer(**params)

    async def my_computer(self, **params) -> dict:
        """Send the one step MIZAN checked for this call."""
        owner = current_user_id()
        if not owner:
            return {"error": "Authentication required"}
        from devices import computer

        result: dict = await computer.run(owner, params.get(computer.TARGET))
        return result

    def get_tool_schemas(self) -> list[dict]:
        from devices import computer

        owner = current_user_id()
        if not owner or not computer.computers(owner):
            return []
        return [computer.schema()]
