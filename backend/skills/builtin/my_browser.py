"""My browser: the ``my_browser`` tool, for every signed-in user with a browser online.

The tool is offered (through ``mizan_discover_tools``) only while one of the person's
browsers is connected through the MIZAN extension. Each call is checked by
``devices.browser.before_gate`` inside the agent's gates, which issues a ticket for
exactly that step; this handler sends only a step with a ticket, so a call that
skipped the gates sends nothing. See ``devices/browser.py`` and docs/my-browser.md.
"""

from __future__ import annotations

from security.auth import current_user_id

from ..base import SkillBase, SkillManifest

TOOL = "my_browser"


def allows_user_browser_tool(tool_name: str, registry, *, native_tools: dict | None = None) -> bool:
    """The shipped tool is open to every signed-in user (their own browsers only)."""
    if registry is None or tool_name != TOOL or tool_name in (native_tools or {}):
        return False
    skill = registry.get_skill("my_browser")
    if type(skill) is not MyBrowserSkill:
        return False
    actual = registry.get_all_tools().get(tool_name)
    return (
        actual is not None
        and getattr(actual, "__self__", None) is skill
        and getattr(actual, "__func__", None) is MyBrowserSkill.my_browser
    )


class MyBrowserSkill(SkillBase):
    manifest = SkillManifest(
        name="my_browser",
        version="1.0.0",
        description="Read and use pages in the person's own browser through the MIZAN "
        "extension they connected.",
        permissions=["device:browser"],
        tags=["browser", "web", "device"],
    )

    def __init__(self, config: dict | None = None):
        super().__init__(config)
        self._tools = {TOOL: self.my_browser}

    async def execute(self, params: dict, context: dict | None = None) -> dict:
        return await self.my_browser(**params)

    async def my_browser(self, **params) -> dict:
        """Send the one step MIZAN checked for this call."""
        owner = current_user_id()
        if not owner:
            return {"error": "Authentication required"}
        from devices import browser

        result: dict = await browser.run(owner, params.get(browser.TARGET))
        return result

    def get_tool_schemas(self) -> list[dict]:
        from devices import browser

        owner = current_user_id()
        if not owner or not browser.browsers(owner):
            return []
        return [browser.schema()]
