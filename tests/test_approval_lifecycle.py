"""An approval's whole life: when it ends, who may end it, and that none is left waiting.

A remote client (an IDE such as Barq) shows the card, answers it, or gives up on it.
Each way out must end the server's wait; none may leave a pending approval behind.
"""

import asyncio
from datetime import UTC, datetime

import pytest

from agents import events
from security import approvals
from security.approvals import ApprovalContext, bind_approvals, request_decision
from tests.test_agent_activity import USER, Recorder, agent_with, sse_api  # noqa: F401


async def _asked(recorder: Recorder) -> dict:
    while not any(kind == "approval_request" for kind, _ in recorder.events):
        await asyncio.sleep(0.01)
    return next(p for kind, p in recorder.events if kind == "approval_request")


def _resolved(recorder: Recorder) -> dict:
    return next(p for kind, p in recorder.events if kind == "approval_resolved")


async def test_the_card_says_when_it_expires_and_a_returning_client_can_redraw_it():
    recorder = Recorder()
    context = ApprovalContext(USER.user_id, "chat-1", "ask")
    with events.bind_event_sink(recorder):
        asking = asyncio.create_task(
            request_decision(context, "workspace_write", {"path": "a.txt"}, timeout=300)
        )
        card = await _asked(recorder)
        expires = datetime.fromisoformat(card["expires_at"])
        assert 290 < (expires - datetime.now(UTC)).total_seconds() <= 300
        [pending] = approvals.broker.pending_for(USER.user_id)
        assert pending["approval_id"] == card["approval_id"]
        assert pending["expires_at"] == card["expires_at"]
        assert pending["tool"] == "workspace_write" and '"a.txt"' in pending["input"]["text"]
        assert pending["category"] == card["category"]
        approvals.broker.resolve(USER.user_id, card["approval_id"], "allow")
        allowed = await asking
        assert allowed == ("allow", "") and not allowed.expired
    assert approvals.broker.pending_for(USER.user_id) == []


async def test_no_answer_by_the_deadline_expires_it_and_says_so():
    recorder = Recorder()
    context = ApprovalContext(USER.user_id, "chat-1", "ask")
    with events.bind_event_sink(recorder):
        outcome = await request_decision(context, "workspace_write", {}, timeout=0.05)
    assert outcome == ("deny", "") and outcome.expired
    assert _resolved(recorder)["expired"] is True
    assert approvals.broker.pending_for(USER.user_id) == []


async def test_when_the_app_that_showed_the_card_goes_away_the_wait_ends_soon(monkeypatch):
    monkeypatch.setattr(approvals, "READER_GONE_SECONDS", 0.05)
    recorder, gone = Recorder(), asyncio.Event()
    context = ApprovalContext(USER.user_id, "chat-1", "ask", reader_gone=gone)
    with events.bind_event_sink(recorder):
        asking = asyncio.create_task(request_decision(context, "workspace_write", {}))
        await _asked(recorder)
        gone.set()
        outcome = await asyncio.wait_for(asking, 5)  # not the 600 s deadline
    assert outcome == ("deny", "") and outcome.expired
    assert approvals.broker.pending_for(USER.user_id) == []


async def test_an_approval_asked_after_the_app_left_expires_too(monkeypatch):
    monkeypatch.setattr(approvals, "READER_GONE_SECONDS", 0.05)
    gone = asyncio.Event()
    gone.set()
    context = ApprovalContext(USER.user_id, "chat-1", "ask", reader_gone=gone)
    with events.bind_event_sink(Recorder()):
        outcome = await asyncio.wait_for(request_decision(context, "workspace_write", {}), 5)
    assert outcome == ("deny", "") and outcome.expired


async def test_a_person_who_answers_within_the_grace_is_heard(monkeypatch):
    monkeypatch.setattr(approvals, "READER_GONE_SECONDS", 5)
    recorder, gone = Recorder(), asyncio.Event()
    context = ApprovalContext(USER.user_id, "chat-1", "ask", reader_gone=gone)
    with events.bind_event_sink(recorder):
        asking = asyncio.create_task(request_decision(context, "workspace_write", {}))
        card = await _asked(recorder)
        gone.set()
        await asyncio.sleep(0.02)
        assert approvals.broker.resolve(USER.user_id, card["approval_id"], "deny", "not now")
        heard = await asking
        assert heard == ("deny", "not now") and not heard.expired


async def test_the_app_that_asked_can_withdraw_it_and_only_its_owner():
    recorder = Recorder()
    context = ApprovalContext(USER.user_id, "chat-1", "ask")
    with events.bind_event_sink(recorder):
        asking = asyncio.create_task(request_decision(context, "workspace_write", {}))
        card = await _asked(recorder)
        assert not approvals.broker.withdraw("mallory", card["approval_id"])
        assert approvals.broker.withdraw(USER.user_id, card["approval_id"])
        withdrawn = await asking
        assert withdrawn == ("deny", "") and withdrawn.expired
        assert not approvals.broker.withdraw(USER.user_id, card["approval_id"])  # once
    assert _resolved(recorder)["expired"] is True


async def test_a_stopped_run_leaves_no_pending_approval():
    context = ApprovalContext(USER.user_id, "chat-1", "ask")
    recorder = Recorder()
    with events.bind_event_sink(recorder):
        asking = asyncio.create_task(request_decision(context, "workspace_write", {}))
        await _asked(recorder)
        asking.cancel()  # POST /api/chat/{session}/stop cancels the run's task
        await asyncio.gather(asking, return_exceptions=True)
    assert approvals.broker.pending_for(USER.user_id) == []


async def test_the_agent_says_no_one_answered_never_that_the_person_declined(monkeypatch):
    monkeypatch.setattr(approvals, "APPROVAL_TIMEOUT_SECONDS", 0.05)
    agent = agent_with([])
    ran = []

    async def handler(**params):
        ran.append(params)
        return {"ok": True}

    agent.tools["workspace_write"] = handler
    agent._chat_tool_allowed = lambda name: True
    with (
        events.bind_event_sink(Recorder()),
        bind_approvals(ApprovalContext(USER.user_id, "chat-1", "ask")),
    ):
        result = await agent._execute_tool_safe("workspace_write", {"path": "a.txt", "content": ""})
    assert not ran
    assert result["declined"] is True and result["expired"] is True
    assert "declined" not in result["error"] and "No one answered" in result["error"]


def test_withdrawing_over_http_is_for_the_owner_of_a_live_approval(sse_api):  # noqa: F811
    client, headers = sse_api
    unknown = client.delete("/api/chat/approvals/" + "b" * 32, headers=headers)
    assert unknown.status_code == 404
    assert client.delete("/api/chat/approvals/not-an-id", headers=headers).status_code == 404


@pytest.mark.parametrize("answer", ["deny", None])
async def test_what_the_person_did_not_allow_is_not_asked_again_in_the_same_run(
    monkeypatch, answer
):
    """Live, 26 Dec: after a Deny the model sent the same write again, and a second card."""
    if answer is None:
        monkeypatch.setattr(approvals, "APPROVAL_TIMEOUT_SECONDS", 0.05)
    agent = agent_with([])

    async def handler(**params):
        raise AssertionError("never allowed")

    agent.tools["workspace_write"] = handler
    agent._chat_tool_allowed = lambda name: True
    context = ApprovalContext(USER.user_id, "chat-1", "ask")
    recorder = Recorder()
    call = {"path": "a.txt", "content": "hi"}

    async def write(params):
        running = asyncio.create_task(agent._execute_tool_safe("workspace_write", params))
        if answer:
            card = await _asked(recorder)
            approvals.broker.resolve(USER.user_id, card["approval_id"], answer, "not here")
        return await running

    def cards():
        return [data for kind, data in recorder.events if kind == "approval_request"]

    with events.bind_event_sink(recorder), bind_approvals(context):
        first = await write(call)
        again = await agent._execute_tool_safe("workspace_write", dict(reversed(call.items())))
        assert len(cards()) == 1  # the same call, whatever the key order: no second card
        assert again["declined"] is True and again.get("expired") == first.get("expired")
        assert "Do not ask for it again" in again["error"]
        if answer:
            assert "not here" in again["error"]  # the person's reason still says why
        context.refused.clear()  # the person wrote again (steering): it may be asked anew
        monkeypatch.setattr(approvals, "APPROVAL_TIMEOUT_SECONDS", 0.05)
        await agent._execute_tool_safe("workspace_write", call)
        assert len(cards()) == 2
