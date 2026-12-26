"""The teacher-student loop on project work: a cheaper listed model does the work MIZAN
checks itself, and the agent's own model repairs what fails (docs/automatic-learning.md)."""

from __future__ import annotations

import json
import random

import pytest

from tests.test_tadbir import (  # noqa: F401 - fixtures
    ScriptedProvider,
    _verdict,
    _with_project_tests,
    agent,
    handoff,
    tool_use,
)

STUDENT, TEACHER = "local/small", "own/big"
REQUEST = "Update the total in total.js to show 2"


def edit(total: int, call_id: str = "t1"):
    return tool_use(
        "workspace_write", call_id, path="src/total.js", content=f"export const total = {total};\n"
    )


@pytest.fixture
def shop(agent, handoff, monkeypatch):  # noqa: F811
    """A project with tests, one ready student and the agent's own model as the teacher.
    ``run(student, teacher, verdicts)`` gives each model its replies."""
    from tadbir import wazn
    from workspace.context import bind_workspace, reset_workspace

    monkeypatch.setenv("MIZAN_LISAN_MODELS", STUDENT)
    monkeypatch.setattr(wazn, "_RNG", random.Random(1))
    workspace = handoff.store.create("Shop")["id"]
    handoff.store.write(workspace, "package.json", '{"scripts": {"test": "node --test"}}\n')
    handoff.store.write(workspace, "src/total.js", "export const total = 1;\n")
    for _ in range(12):  # enough verified work for the readiness level
        wazn.record(wazn.PROJECT_WORK, STUDENT, True)
    before = wazn.estimate(wazn.PROJECT_WORK, STUDENT)

    class Shop:
        small = ScriptedProvider()
        big = ScriptedProvider()

        async def run(self, student, teacher, verdicts, **execute):
            self.small.replies, self.big.replies = list(student), list(teacher)
            agent.ai_client, agent.ai_model = self.big, TEACHER
            _with_project_tests(agent, handoff, monkeypatch, list(verdicts))
            monkeypatch.setattr(
                "agents.base.client_for",
                lambda model, current: self.small if model == STUDENT else current,
            )
            selected = bind_workspace(workspace)
            try:
                return await agent.execute(REQUEST, **execute)
            finally:
                reset_workspace(selected)

        def total(self):
            return handoff.store.read(workspace, "src/total.js")["content"]

        def moved(self):
            """How the student's record changed: +1 a verified run, -1 a failed one, 0 none."""
            now = wazn.estimate(wazn.PROJECT_WORK, STUDENT)
            return (now > before) - (now < before)

    return Shop()


@pytest.fixture
def declined(agent, monkeypatch):  # noqa: F811
    """The person answers No to every change."""
    act = agent._execute_tool_safe

    async def ask(name, params):
        if name == "workspace_write":
            return {"error": "The user declined this action", "declined": True}
        return await act(name, params)

    monkeypatch.setattr(agent, "_execute_tool_safe", ask)


async def test_work_mizan_checks_starts_on_the_ready_student(shop):
    result = await shop.run([edit(2), "The total is 2."], [], [_verdict("PASS")])
    assert shop.total() == "export const total = 2;\n"
    assert {r["model"] for r in shop.small.requests} == {STUDENT}
    assert not shop.big.requests  # the teacher was not needed
    assert result["completion_status"] == "verified_by_mizan"
    assert result["usage"]["lisan"]["student"] == {"model": STUDENT, "passed": True, "teacher": ""}
    assert shop.moved() > 0


async def test_the_teacher_repairs_what_the_student_failed_once(shop):
    failing = "AssertionError: expected 2, actual 3"
    result = await shop.run(
        [edit(3), "I changed the total."],
        [edit(2, "t2"), "Fixed the total so the test passes."],
        [_verdict("FAIL", failing), _verdict("PASS")],
    )
    assert shop.total() == "export const total = 2;\n"
    assert {r["model"] for r in shop.big.requests} == {TEACHER}
    assert failing in json.dumps(shop.big.requests[0]["messages"])  # the teacher sees why
    assert result["completion_status"] == "verified_by_mizan"
    assert result["usage"]["lisan"]["student"] == {
        "model": STUDENT,
        "passed": False,
        "teacher": TEACHER,
    }
    assert shop.moved() < 0


async def test_a_model_the_person_chose_is_never_replaced(shop, agent):  # noqa: F811
    result = await shop.run(
        [], [edit(2), "The total is 2."], [_verdict("PASS")], model_override=TEACHER
    )
    assert not shop.small.requests and shop.big.requests
    assert "student" not in result["usage"]["lisan"]
    # Chosen for this agent, not for one message.
    agent.config["provider_override"] = {"provider": "openrouter", "model": TEACHER}
    shop.big.requests.clear()
    await shop.run([], [edit(3), "The total is 3."], [_verdict("PASS")])
    assert not shop.small.requests and shop.big.requests


async def test_a_student_that_cannot_be_reached_leaves_the_work_to_the_teacher(shop, monkeypatch):
    def down(**_kwargs):
        raise ConnectionError("connection refused")

    monkeypatch.setattr(shop.small, "create", down)
    result = await shop.run([], [edit(2), "The total is 2."], [_verdict("PASS")])
    assert shop.total() == "export const total = 2;\n"
    assert result["success"] and result["completion_status"] == "verified_by_mizan"
    assert shop.moved() == 0  # a server that is down says nothing about the model's work


async def test_a_student_that_changed_nothing_leaves_the_work_to_the_teacher(shop):
    result = await shop.run(
        ["Done, the total is 2 now."], [edit(2), "The total is 2."], [_verdict("PASS")]
    )
    assert shop.total() == "export const total = 2;\n"
    assert result["usage"]["lisan"]["student"] == {
        "model": STUDENT,
        "passed": None,
        "teacher": TEACHER,
    }
    assert shop.moved() == 0  # nothing of its work was checked


async def test_a_change_the_person_declined_is_not_asked_again_by_the_teacher(shop, declined):
    result = await shop.run([edit(2), "You declined the change, so I stopped."], [], [])
    assert not shop.big.requests and shop.total() == "export const total = 1;\n"
    assert "I stopped" in result["result"] and shop.moved() == 0


async def test_a_question_about_the_project_stays_with_the_agents_model(shop, monkeypatch):
    # Nothing checks an answer in words, so no cheaper model is trusted with it.
    monkeypatch.setattr("tests.test_teacher_student.REQUEST", "what does my project do?")
    await shop.run([], ["It keeps a shop's total."], [])
    assert not shop.small.requests and shop.big.requests


async def test_with_no_listed_model_nothing_changes(shop, monkeypatch):
    monkeypatch.setenv("MIZAN_LISAN_MODELS", "")
    result = await shop.run([], [edit(2), "The total is 2."], [_verdict("PASS")])
    assert not shop.small.requests and "student" not in result["usage"]["lisan"]


def test_a_student_is_only_a_ready_model_cheaper_than_the_agents_own(monkeypatch):
    from tadbir import wazn

    monkeypatch.setenv("MIZAN_LISAN_MODELS", "a,b,c")
    ready = random.Random(1)
    monkeypatch.setattr(ready, "betavariate", lambda _a, _b: 1.0)
    assert wazn.student("work", "c", ready) == "a"
    assert wazn.student("work", "unlisted", ready) == "a"
    assert wazn.student("work", "a", ready) is None  # the agent's own is the cheapest
    monkeypatch.setattr(ready, "betavariate", lambda _a, _b: 0.0)
    assert wazn.student("work", "c", ready) is None  # none is ready: no student


def test_a_listed_model_is_called_at_the_provider_that_serves_it(monkeypatch):
    import providers

    class Client:
        provider_name = "anthropic"

    current, local = Client(), object()
    asked = []

    def create(model):
        asked.append(model)
        return local if model.startswith("qwen") else None

    monkeypatch.setattr(providers, "create_provider", create)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    assert providers.client_for("claude-haiku-4-5", current) is current and not asked
    assert providers.client_for("qwen3:4b", current) is local
    # No provider is set up for it: the agent's own is asked, as before.
    assert providers.client_for("openai/gpt-x", current) is current


async def test_a_person_who_stopped_the_student_neither_charges_it_nor_calls_the_teacher(
    shop,
    agent,  # noqa: F811
    monkeypatch,
):
    act, writes = agent._execute_tool_safe, []

    async def ask(name, params):
        if name == "workspace_write":
            writes.append(params)
            if len(writes) > 1:  # the first change approved, the second not
                return {"error": "The user declined this action", "declined": True}
        return await act(name, params)

    monkeypatch.setattr(agent, "_execute_tool_safe", ask)
    await shop.run(
        [edit(3), edit(4, "t2"), "You declined, so I stopped."],
        [],
        [_verdict("FAIL", "AssertionError: expected 2, actual 3")],
    )
    assert shop.total() == "export const total = 3;\n"
    assert not shop.big.requests and shop.moved() == 0  # no repair, and no charge


async def test_a_student_no_provider_here_serves_is_never_tried(shop, monkeypatch):
    monkeypatch.setattr("providers.serves", lambda model, current: False)
    result = await shop.run([], [edit(2), "The total is 2."], [_verdict("PASS")])
    assert not shop.small.requests and "student" not in result["usage"]["lisan"]


def test_an_owned_model_or_a_persons_own_key_keeps_its_provider(monkeypatch):
    import providers
    from byo.wiring import MeteredProvider

    monkeypatch.setattr(providers, "create_provider", lambda model: object())
    monkeypatch.delenv("MIZAN_OWNED_ONLY", raising=False)

    class Owned:
        provider_name = "mizan-owned"

    owned = Owned()
    assert providers.client_for("qwen3:4b", owned) is owned
    assert not providers.serves("qwen3:4b", owned)
    # A person's own key: billed and capped as theirs, never swapped for the server's.
    byo = MeteredProvider.__new__(MeteredProvider)
    byo.provider_name = "openrouter"
    assert providers.client_for("qwen3:4b", byo) is byo
    assert not providers.serves("qwen3:4b", byo)
    assert providers.serves("vendor/small", byo)  # its own provider serves it, on their key
    # Owned-only server: nothing leaves the owned model.
    monkeypatch.setenv("MIZAN_OWNED_ONLY", "1")

    class Hosted:
        provider_name = "anthropic"

    hosted = Hosted()
    assert providers.client_for("qwen3:4b", hosted) is hosted
    assert not providers.serves("qwen3:4b", hosted)


async def test_without_a_student_a_change_the_person_declined_gets_no_repair_turn(
    shop,
    agent,  # noqa: F811
    monkeypatch,
):
    monkeypatch.setenv("MIZAN_LISAN_MODELS", "")
    act, writes = agent._execute_tool_safe, []

    async def ask(name, params):
        if name == "workspace_write":
            writes.append(params)
            if len(writes) > 1:  # the first change approved, the second not
                return {"error": "The user declined this action", "declined": True}
        return await act(name, params)

    monkeypatch.setattr(agent, "_execute_tool_safe", ask)
    await shop.run(
        [],
        [edit(3), edit(4, "t2"), "You declined, so I stopped."],
        [_verdict("FAIL", "AssertionError: expected 2, actual 3")],
    )
    assert shop.total() == "export const total = 3;\n"
    assert len(shop.big.requests) == 3 and len(writes) == 2  # asked once, never again
