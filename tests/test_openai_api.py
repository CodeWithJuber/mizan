"""The OpenAI-compatible API (docs/openai-api.md), driven by the real ``openai`` SDK."""

import openai
import pytest

from api import openai_compat
from tests.test_agui import HoldingAgent, api  # noqa: F401 - the AG-UI routes' fixture and agent

BASE = "http://testserver/api/openai/v1"


def sdk(client, key: str) -> openai.OpenAI:
    return openai.OpenAI(api_key=key, base_url=BASE, http_client=client, max_retries=0)


def key_for(main, user) -> str:
    return main.auth.create_api_key(user.id)


def test_an_api_key_sent_as_bearer_signs_in_like_x_api_key(api):  # noqa: F811
    main, client, tokens, users, _ = api
    key = key_for(main, users["alice"])
    listed = sdk(client, key).models.list()
    names = [model.id for model in listed.data]
    assert names == ["mizan", "mizan/agui-agent"]
    # A JWT still works as a Bearer token, and a wrong key is refused.
    assert client.get("/api/openai/v1/models", headers=tokens["alice"]).status_code == 200
    with pytest.raises(openai.AuthenticationError):
        sdk(client, "mzn_" + "0" * 32).models.list()


def test_a_completion_is_the_chat_turn_and_its_held_action_is_named(api):  # noqa: F811
    main, client, _, users, agent = api
    agent.hold = True
    key = key_for(main, users["alice"])
    reply = sdk(client, key).chat.completions.create(
        model="mizan", messages=[{"role": "user", "content": "push my branch"}]
    )
    text = reply.choices[0].message.content or ""
    assert text.startswith("Ready")
    assert "1 action held for your approval" in text and "Nothing held has run" in text
    [(content, approvals)] = agent.calls
    assert content == "push my branch"
    # Held, never asked: no one answers prompts through an OpenAI client.
    assert approvals.deferred and approvals.attended


def test_a_stream_sends_deltas_then_stop_then_done(api):  # noqa: F811
    main, client, _, users, agent = api
    key = key_for(main, users["alice"])
    chunks = list(
        sdk(client, key).chat.completions.create(
            model="mizan/agui-agent",
            messages=[{"role": "user", "content": "hello"}],
            stream=True,
        )
    )
    words = "".join(c.choices[0].delta.content or "" for c in chunks if c.choices)
    assert words == "Ready"
    assert chunks[-1].choices[0].finish_reason == "stop"
    assert agent.calls[0][0] == "hello"


def test_a_follow_up_continues_the_same_chat_and_a_keyed_retry_runs_once(api):  # noqa: F811
    main, client, tokens, users, agent = api
    key = key_for(main, users["alice"])
    first = [{"role": "system", "content": "Be brief"}, {"role": "user", "content": "hi"}]
    sdk(client, key).chat.completions.create(model="mizan", messages=first)
    later = [*first, {"role": "assistant", "content": "Ready"}, {"role": "user", "content": "more"}]
    sdk(client, key).chat.completions.create(model="mizan", messages=later)
    assert [call[0] for call in agent.calls] == ["hi", "more"]
    turn = openai_compat.read(
        openai_compat.CompletionRequest(messages=later), users["alice"].id, None
    )
    saved = client.get(f"/api/chat/{turn.chat_id}", headers=tokens["alice"]).json()["messages"]
    assert [m["content"] for m in saved if m["role"] == "user"] == ["hi", "more"]
    # A retry carrying the same Idempotency-Key is not answered twice.
    retry = {"Idempotency-Key": "retry-1"}
    final = [*later, {"role": "assistant", "content": "Ready"}, {"role": "user", "content": "end"}]
    sdk(client, key).chat.completions.create(model="mizan", messages=final, extra_headers=retry)
    with pytest.raises(openai.ConflictError):
        sdk(client, key).chat.completions.create(model="mizan", messages=final, extra_headers=retry)
    assert len(agent.calls) == 3


def test_the_same_opening_message_twice_is_answered_twice(api):  # noqa: F811
    # An IDE sends one fixed system prompt, and Regenerate resends the same words.
    main, client, _, users, agent = api
    key = key_for(main, users["alice"])
    same = [{"role": "system", "content": "You are a coding assistant"},
            {"role": "user", "content": "explain this"}]  # fmt: skip
    for _ in range(2):
        sdk(client, key).chat.completions.create(model="mizan", messages=same)
    assert [call[0] for call in agent.calls] == ["explain this", "explain this"]


def test_a_private_agent_of_another_person_is_an_unknown_model(api):  # noqa: F811
    main, client, _, users, agent = api
    agent.owner_id, agent.shared = users["alice"].id, False
    message = [{"role": "user", "content": "hi"}]
    with pytest.raises(openai.NotFoundError):
        sdk(client, key_for(main, users["bob"])).chat.completions.create(
            model="mizan/agui-agent", messages=message
        )
    assert "mizan/agui-agent" not in [
        m.id for m in sdk(client, key_for(main, users["bob"])).models.list().data
    ]
    sdk(client, key_for(main, users["alice"])).chat.completions.create(
        model="mizan/agui-agent", messages=message
    )
    assert len(agent.calls) == 1


def test_a_key_ended_by_signing_out_everywhere_is_refused_as_bearer(api):  # noqa: F811
    main, client, _, users, _ = api
    key = key_for(main, users["alice"])
    assert sdk(client, key).models.list().data
    main.auth.revoke_all(users["alice"].id)
    with pytest.raises(openai.AuthenticationError):
        sdk(client, key).models.list()


def test_another_persons_chat_and_client_tools_are_refused(api):  # noqa: F811
    main, client, _, users, agent = api
    alice, bob = key_for(main, users["alice"]), key_for(main, users["bob"])
    message = [{"role": "user", "content": "hi"}]
    sdk(client, alice).chat.completions.create(
        model="mizan", messages=message, extra_headers={"X-Mizan-Chat-Id": "alices-chat"}
    )
    with pytest.raises((openai.PermissionDeniedError, openai.NotFoundError)):
        sdk(client, bob).chat.completions.create(
            model="mizan", messages=message, extra_headers={"X-Mizan-Chat-Id": "alices-chat"}
        )
    tool = {"type": "function", "function": {"name": "edit_file", "parameters": {}}}
    with pytest.raises(openai.BadRequestError) as refused:
        sdk(client, alice).chat.completions.create(model="mizan", messages=message, tools=[tool])
    assert "MCP server" in str(refused.value)
    with pytest.raises(openai.NotFoundError):
        sdk(client, alice).chat.completions.create(model="gpt-4o", messages=message)
    assert len(agent.calls) == 1


@pytest.mark.parametrize(
    "messages,code",
    [
        ([{"role": "assistant", "content": "hi"}], "last_message_not_user"),
        ([{"role": "user", "content": "  "}], "empty_message"),
        (
            [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "x"}}]}],
            "content_unsupported",
        ),
    ],
)
def test_requests_mizan_cannot_take_say_why(messages, code):
    with pytest.raises(openai_compat.Refused) as refused:
        openai_compat.read(openai_compat.CompletionRequest(messages=messages), "u1", None)
    assert refused.value.code == code


def test_text_parts_are_read_and_chat_ids_never_collide_across_people():
    parts = [{"role": "user", "content": [{"type": "text", "text": "one"}, {"type": "text",
                                                                          "text": "two"}]}]  # fmt: skip
    request = openai_compat.CompletionRequest(messages=parts)
    mine, theirs = (openai_compat.read(request, who, None) for who in ("u1", "u2"))
    assert mine.text == "one\ntwo" and mine.chat_id != theirs.chat_id
    assert openai_compat.read(request, "u1", None).request_id != mine.request_id
    keyed = (openai_compat.read(request, "u1", None, "k1") for _ in range(2))
    assert len({turn.request_id for turn in keyed}) == 1
    with pytest.raises(openai_compat.Refused):
        openai_compat.read(request, "u1", None, "x" * 201)


def test_errors_tell_the_sdk_not_to_resend_a_turn_by_itself(api):  # noqa: F811
    main, client, _, users, _ = api
    headers = {"Authorization": "Bearer " + key_for(main, users["alice"])}
    refused = client.post(
        "/api/openai/v1/chat/completions",
        json={"model": "mizan", "messages": [{"role": "user", "content": "hi"}], "n": 2},
        headers=headers,
    )
    assert refused.status_code == 400 and refused.headers["x-should-retry"] == "false"
    assert refused.json()["error"]["code"] == "n_unsupported"
    with pytest.raises(openai_compat.Refused):
        openai_compat.agent_of("mizan/agui-agent\n")
