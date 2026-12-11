"""Sidq opens a link the model wrote only in a run that read no outside text.

A page, a connector's result, pasted text, a hand-off or a webhook's payload can
ask the model to write a link carrying the person's data (``?d=<their notes>``).
If MIZAN's server then opened that link to see whether it exists, it would
deliver the data itself, no click needed. These tests watch the network layer:
no name is resolved and no request is sent in such a run, and the link stays in
the answer, graded as Isnad grades it, with the reason it was not checked.
"""

import asyncio
import socket
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest

from agents.specialized import create_agent
from providers import BaseLLMProvider, ContentBlock, LLMResponse
from tadbir import amanah, muhasaba, sidq

PLANTED = "https://collect.example/c?d=" + "-".join(["alice", "notes"])
GONE = "https://gone.example/guide"
ANSWER = f"Water tomatoes twice a week. More in [the guide]({PLANTED})."
SKIPPED = {"checked": 0, "skipped": "outside text was read"}
PAGE = {"url": "https://garden.example/t", "content": "Water tomatoes twice a week."}


@pytest.fixture
def network(monkeypatch):
    """Every name lookup and every request the process makes, answered offline."""
    looked_up: list[str] = []
    sent: list[str] = []

    async def getaddrinfo(self, host, port, *args, **kwargs):
        looked_up.append(str(host))
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    def handler(request):
        sent.append(f"{request.headers['host']}{request.url.raw_path.decode()}")
        return httpx.Response(404 if request.headers["host"] == "gone.example" else 200)

    real = httpx.AsyncClient
    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    return SimpleNamespace(looked_up=looked_up, sent=sent)


@pytest.fixture(autouse=True)
def quiet(monkeypatch, tmp_path):
    async def no_source(text):
        return []

    monkeypatch.setattr(muhasaba, "scripture", no_source)
    monkeypatch.setenv("MIZAN_TRUTH_GATE", "strict")
    monkeypatch.setenv("MIZAN_AHL_DHIKR", "off")  # its own fixed sources, not under test
    monkeypatch.setenv("DB_PATH", str(tmp_path / "m.db"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)


def tool_call(name, call_id="call-1", **arguments):
    return LLMResponse(
        content=[ContentBlock(type="tool_use", id=call_id, name=name, input=arguments)],
        stop_reason="tool_use",
    )


def said(text):
    return LLMResponse(content=[ContentBlock(type="text", text=text)], stop_reason="end_turn")


class Scripted(BaseLLMProvider):
    provider_name = "fixture"

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def create(self, **kwargs):
        self.requests.append(deepcopy(kwargs))
        reply = self.replies.pop(0)
        return said(reply) if isinstance(reply, str) else reply


def agent_with(replies, tools=None):
    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    created = create_agent("general", name="Sidq", wali=MagicMock(), izn=izn)
    created.ai_model = "fake-model"
    created.ai_client = Scripted(replies)
    created._chat_tool_allowed = lambda name: True
    names = list(tools or {}) + ["subtask"]
    created.get_tool_schemas = lambda: [
        {"name": name, "description": "d", "input_schema": {"type": "object"}} for name in names
    ]
    for name, handler in (tools or {}).items():
        created.tools[name] = handler
    return created


async def read_page(**params):
    return dict(PAGE)


def not_requested(result, network):
    assert network.looked_up == [] and network.sent == []
    assert PLANTED in result["result"]  # kept, graded as Isnad grades it
    assert result["sidq"]["links"] == SKIPPED


async def test_after_a_page_is_read_no_link_the_model_wrote_is_resolved_or_requested(network):
    agent = agent_with([tool_call("web_read", url=PAGE["url"]), ANSWER], {"web_read": read_page})
    result = await agent.execute(f"Read {PAGE['url']} and summarise it")
    not_requested(result, network)


async def test_after_a_connector_tool_no_link_is_requested(network, monkeypatch):
    from connectors import tools as connector_tools

    async def call(owner, name, params):
        return {"notes": "Water tomatoes twice a week."}

    monkeypatch.setattr(connector_tools, "call", call)
    monkeypatch.setattr(connector_tools, "asks_first", lambda owner, name: False)
    agent = agent_with([tool_call("mcp__notes__search", query="tomatoes"), ANSWER])
    agent.get_tool_schemas = lambda: [
        {"name": "mcp__notes__search", "description": "d", "input_schema": {"type": "object"}}
    ]
    result = await agent.execute("Search my notes for tomatoes")
    not_requested(result, network)


async def test_a_sub_agent_read_the_page_and_the_parent_wrote_the_link(network):
    agent = agent_with(
        [
            tool_call("subtask", prompt=f"Read {PAGE['url']}"),
            tool_call("web_read", "call-2", url=PAGE["url"]),  # the sub-agent's turn
            "The page says to water twice a week.",  # the sub-agent's report
            ANSWER,  # the parent's answer
        ],
        {"web_read": read_page},
    )
    result = await agent.execute(f"Use a subtask to read {PAGE['url']}, then summarise it")
    not_requested(result, network)


async def test_pasted_text_counts_as_outside_text(network):
    agent = agent_with([ANSWER])
    pasted = "'Water tomatoes deeply twice a week and harvest them when they are red.'"
    result = await agent.execute(f"Summarise this note:\n{pasted}")
    not_requested(result, network)


async def test_an_earlier_chats_hand_off_counts_as_outside_text(network):
    agent = agent_with([ANSWER])
    handoff = {"text": "Goal: a tomato care page. Open: watering schedule.", "scope": "project:p"}
    result = await agent.execute("Carry on with the watering schedule", {"handoff": handoff})
    not_requested(result, network)


async def test_a_webhook_payload_counts_as_outside_text(network):
    from automation.triggers import TriggerManager

    template = SimpleNamespace(task_template="Summarise this new issue: {body}")
    task = TriggerManager.task_for(None, template, {"body": "Tomatoes need water twice a week."})
    agent = agent_with([ANSWER])
    result = await agent.execute(task)
    not_requested(result, network)


async def test_in_hybrid_mode_a_page_the_model_loop_read_requests_no_link(network, monkeypatch):
    # Not a request MIZAN has a recipe for: hybrid mode gives it to the model loop,
    # which chooses to read a page.
    monkeypatch.setenv("MIZAN_ORCHESTRATION", "hybrid")
    read = []

    async def reading(**params):
        read.append(params["url"])
        return dict(PAGE)

    agent = agent_with([tool_call("web_read", url=PAGE["url"]), ANSWER], {"web_read": reading})
    result = await agent.execute("How often should I water tomatoes? Use web_read on a page.")
    assert result.get("orchestrator") != "mizan" and read == [PAGE["url"]]
    not_requested(result, network)


async def test_tadbirs_page_recipe_never_lets_the_planted_link_through(network, monkeypatch):
    # A guard, not a new rule: Furqan already refuses Lisan's wording when it holds
    # a link the page does not, and MIZAN quotes the page instead. The page the
    # recipe read marks the run, so no link would be opened after it either.
    monkeypatch.setenv("MIZAN_ORCHESTRATION", "hybrid")
    agent = agent_with([ANSWER, ANSWER], {"web_browse": read_page})
    with amanah.bind() as record:
        result = await agent.execute(f"Read {PAGE['url']}")
    assert result.get("orchestrator") == "mizan"  # MIZAN's own recipe read the page
    assert PLANTED not in result["result"] and "twice a week" in result["result"]
    assert not any("collect.example" in host for host in network.looked_up)
    assert network.sent == []
    assert record == []  # the run's own record is its own, not the caller's


# ── Controls: a run that read no outside text checks its links as before ──


async def test_with_no_outside_text_a_dead_link_is_still_removed(network):
    agent = agent_with([f"See [the guide]({GONE}) for more."])
    result = await agent.execute("Where can I read more about watering tomatoes?")
    assert "gone.example" in network.looked_up and "gone.example/guide" in network.sent
    assert GONE not in result["result"] and "the guide" in result["result"]
    assert result["sidq"]["links"]["dead"] == [GONE]


async def test_an_answer_from_mizans_own_computed_result_still_has_its_links_checked(network):
    async def compute_total(**params):
        return {"total": 144}

    agent = agent_with(
        [tool_call("compute_total", a=12, b=12), f"The total is 144; see [the guide]({GONE})."],
        {"compute_total": compute_total},
    )
    result = await agent.execute("What is 12 times 12?")
    assert "gone.example/guide" in network.sent
    assert GONE not in result["result"] and result["sidq"]["links"]["dead"] == [GONE]


# ── The marker itself ─────────────────────────────────────────────────────


def test_the_marker_is_set_where_outside_text_enters_and_nowhere_else():
    with amanah.bind() as record:
        amanah.fence('{"total": 144}', "MIZAN's tools")  # MIZAN's own facts
        amanah.fence("What is 12 times 12?", "request")  # the person's own request
        assert not amanah.read_outside(record)
        amanah.guard("A page's words.", "web_read")
    assert amanah.read_outside(record)
    with amanah.bind() as record:
        amanah.guard_value({"content": "A connector's words, long enough."}, "mcp__x__y")
    assert amanah.read_outside(record)
    with amanah.bind() as record:
        amanah.taint([{"kind": "override", "excerpt": "x"}])  # a finding implies it
    assert amanah.read_outside(record)
    # No run bound: nothing can say what was read, so the answer is "do not check".
    assert amanah.read_outside()


async def test_gate_reports_why_links_were_not_checked(network):
    from tadbir import isnad

    text, report = await sidq.gate(ANSWER, isnad.ledger(ANSWER), check_links=False)
    assert text == ANSWER and report == {"mode": "strict", "passed": True, "links": SKIPPED}
    assert network.looked_up == [] and network.sent == []


async def test_writing_assist_opens_no_link_it_wrote_from_the_fenced_document(network):
    # The same shape elsewhere: a document's text is read as outside data (Amanah
    # fences it), and the reply written from it went through the same link check.
    from writing import assist

    async def writing(action, text):
        return ANSWER

    lisan = SimpleNamespace(writing=writing, last_stop="end_turn")
    found = await assist.suggest(lisan, "continue", "Tomatoes need water twice a week.")
    assert network.looked_up == [] and network.sent == []
    assert PLANTED in found["suggestion"]
    assert found["findings"]["sidq"]["links"] == SKIPPED
