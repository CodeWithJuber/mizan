"""A run that finishes while nobody reads it tells its owner with one Web Push.

The reader leaves (a closed tab, a locked phone): the run goes on and saves its
answer (``test_chat_sse``). When it ends, the owner's devices get one notice that
opens the chat. Nothing is sent while the reader still watches, when the person
stopped the run, or when they turned notifications on for no device.
"""

import asyncio
import base64
import json
import uuid

import pytest

from tests.test_chat_sse import api, message, stop_run  # noqa: F401 - the fixture

P256DH = base64.urlsafe_b64encode(b"\x04" + bytes(range(64))).decode().rstrip("=")
AUTH = base64.urlsafe_b64encode(bytes(range(16))).decode().rstrip("=")
DEVICE = "https://fcm.googleapis.com/fcm/send/" + uuid.uuid4().hex


@pytest.fixture
def pushes(api, tmp_path, monkeypatch):  # noqa: F811 - pytest fixture by name
    import pywebpush

    from gateway import push
    from gateway import store as bab_store

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path / "data"))
    bab_store._STORES.clear()
    sent: list[dict] = []

    def webpush(subscription_info, data, **kwargs):
        sent.append({"endpoint": subscription_info["endpoint"], **json.loads(data)})

    monkeypatch.setattr(pywebpush, "webpush", webpush)
    main, _, tokens, users, *_ = api

    def device(name="alice"):
        push.subscribe(bab_store.store(), users[name].id, DEVICE, P256DH, AUTH)

    yield sent, device
    bab_store._STORES.clear()


async def finish(main, principal, agent, *, leave: bool, stop: bool = False):
    """Start a run, optionally drop the reader, then let it end or stop it."""
    agent.block = True
    response = await main.stream_chat(main.StreamChatMessage(**message()), principal)
    frames = response.body_iterator
    await anext(frames)
    await asyncio.wait_for(agent.started.wait(), 1)
    lease = main._stream_runs[(principal.user_id, "session-a")]
    if leave:
        await response.close()  # the tab was closed
    if stop:
        await stop_run(main, principal)
    else:
        agent.release.set()
        if not leave:
            async for _ in frames:  # the reader stays to the end
                pass
        await asyncio.wait_for(asyncio.shield(lease.producer), 2)
    await asyncio.gather(*list(main._run_notices))


async def test_a_run_that_ends_after_its_reader_left_sends_one_push(api, pushes):  # noqa: F811
    main, _, tokens, _, _, agent, _ = api
    sent, device = pushes
    device()
    await finish(main, main.auth.verify_token(tokens["alice"]), agent, leave=True)
    assert len(sent) == 1
    notice = sent[0]
    assert notice["endpoint"] == DEVICE
    assert notice["url"] == "/chat/session-a"
    # The lock screen says nothing of the answer unless the person chose previews.
    assert notice["body"] == "MIZAN has a new notice"
    assert "world" not in json.dumps(notice, ensure_ascii=False)


async def test_with_previews_on_the_notice_says_the_answer_is_ready(api, pushes):  # noqa: F811
    main, _, tokens, users, memory, agent, _ = api
    sent, device = pushes
    device()
    await memory.set_chat_preference(users["alice"].id, "push_preview", "on")
    await finish(main, main.auth.verify_token(tokens["alice"]), agent, leave=True)
    assert len(sent) == 1
    assert sent[0]["body"].startswith("Your answer is ready")
    assert "world" in sent[0]["body"]


async def test_a_run_its_reader_watched_to_the_end_sends_nothing(api, pushes):  # noqa: F811
    main, _, tokens, _, _, agent, _ = api
    sent, device = pushes
    device()
    await finish(main, main.auth.verify_token(tokens["alice"]), agent, leave=False)
    assert sent == []


async def test_a_run_the_person_stopped_sends_nothing(api, pushes):  # noqa: F811
    main, _, tokens, _, _, agent, _ = api
    sent, device = pushes
    device()
    await finish(main, main.auth.verify_token(tokens["alice"]), agent, leave=True, stop=True)
    assert sent == []


async def test_no_device_means_no_push_and_the_answer_is_still_saved(api, pushes):  # noqa: F811
    main, _, tokens, _, memory, agent, _ = api
    sent, _ = pushes
    await finish(main, main.auth.verify_token(tokens["alice"]), agent, leave=True)
    assert sent == []
    stored = await memory.get_messages("session-a")
    assert stored[-1]["metadata"]["status"] == "complete"


async def test_the_push_goes_only_to_the_runs_owner(api, pushes):  # noqa: F811
    main, _, tokens, _, _, agent, _ = api
    sent, device = pushes
    device("bob")
    await finish(main, main.auth.verify_token(tokens["alice"]), agent, leave=True)
    assert sent == []
