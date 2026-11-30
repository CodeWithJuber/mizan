"""Starter agents: five careful starting points that import like any exported agent."""

from agents.starters import starters


def test_each_starter_is_a_valid_import_and_starts_careful():
    from api.main import AgentImport
    from tadbir import amanah

    found = starters()
    assert {s["id"] for s in found} == {
        "research", "writing", "support", "operations", "coding", "seo", "watch", "connectors",
    }  # fmt: skip
    for starter in found:
        body = AgentImport.model_validate(starter["import"])  # the import route's own model
        assert body.agent.settings is not None
        assert body.agent.settings.permission_mode in {"ask", "auto_edits"}  # never "auto"
        assert amanah.beyond_instructions(body.agent.system_prompt or "", "starter") == []
        # Each stops and asks a person at named moments, and its instructions say so.
        assert len(starter["review_points"]) >= 3
        assert all(point in (body.agent.system_prompt or "") for point in starter["review_points"])
