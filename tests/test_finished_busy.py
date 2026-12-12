"""The strict scripture reading is bounded: at most ``MAX_READINGS`` at once on the server
and ``MAX_PER_OWNER`` per person, the rest refused at once (429 ``scripture_busy``, never
queued), a retry of the same file free, and the loop and other thread work stay responsive
while readings run (round 6; D-0306)."""

from __future__ import annotations

import asyncio
import time

import pytest

from tadbir import muhasaba
from tests import finished_files as ff
from tests import test_finished_sites as sites_tests

api = sites_tests.api
project, draft, publish = sites_tests.project, sites_tests.draft, sites_tests.publish

ARABIC = "بسم الله الرحمن الرحيم قل هو الله أحد "
BIG = ("(9:30) " + ARABIC) * 4_000  # about 150,000 characters: seconds of work


@pytest.fixture(autouse=True)
def fresh():
    muhasaba._kept.clear()
    assert muhasaba._active == 0 and muhasaba._owners == {}
    yield
    muhasaba._kept.clear()
    assert muhasaba._active == 0 and muhasaba._owners == {}  # nothing leaks a slot


@pytest.fixture
def held(monkeypatch):
    from sinaah import scripture

    ff.with_ayah_930(monkeypatch)
    return asyncio.run(scripture.sources())


def reading(held, owner: str, text: str = BIG):
    async def one():
        with muhasaba.sources():
            try:
                await muhasaba.scripture(text, strict=True, index=held.quran, owner=owner)
            except muhasaba.TooManyQuotations:
                pass  # a hostile text may also hold too many; it was read

    return one()


async def outcome(coro) -> str:
    try:
        await coro
    except muhasaba.Busy as busy:
        return "busy-server" if busy.whole_server else "busy-person"
    return "read"


def test_one_person_has_one_reading_at_a_time(held):
    async def main():
        return await asyncio.gather(
            outcome(reading(held, "alice")),
            outcome(reading(held, "alice", BIG + " ")),
            outcome(reading(held, "alice", BIG + "  ")),
        )

    assert asyncio.run(main()) == ["read", "busy-person", "busy-person"]


def test_the_server_has_two_readings_at_a_time(held):
    async def main():
        return await asyncio.gather(
            *(outcome(reading(held, who, BIG + who)) for who in ("a", "b", "c", "d"))
        )

    assert asyncio.run(main()) == ["read", "read", "busy-server", "busy-server"]


def test_the_slot_is_free_again_when_a_reading_ends(held):
    async def main():
        first = await outcome(reading(held, "alice", BIG))
        muhasaba._kept.clear()
        return first, await outcome(reading(held, "alice", BIG))

    assert asyncio.run(main()) == ("read", "read")


def test_a_failed_reading_frees_its_slot(held, monkeypatch):
    from tadbir import quran

    async def down(reference, language):
        raise quran.QuranUnavailable("down")

    monkeypatch.setattr(quran, "fetch", down)

    async def main():
        with muhasaba.sources():
            with pytest.raises(muhasaba.SourceDown):
                await muhasaba.scripture(
                    "Quran 9:30\n" + ARABIC * 200, strict=True, index=held.quran, owner="alice"
                )

    asyncio.run(main())  # the fixture asserts nothing is left counted


def test_a_small_text_is_never_refused_for_the_others(held):
    async def main():
        busy = asyncio.gather(*(outcome(reading(held, who, BIG + who)) for who in ("a", "b")))
        await asyncio.sleep(0.05)  # both readings hold their slots
        small = await outcome(reading(held, "c", "Quran 9:30\n" + ff.DOUBLE_930_WRITTEN))
        return small, await busy

    assert asyncio.run(main()) == ("read", ["read", "read"])


def test_a_retry_of_the_same_file_costs_nothing_even_when_the_server_is_full(held):
    async def main():
        first = await outcome(reading(held, "alice", BIG))
        with muhasaba.admitted("x"), muhasaba.admitted("y"):  # the server is at its bound
            started = time.perf_counter()
            again = await outcome(reading(held, "alice", BIG))
            instant = time.perf_counter() - started
            other = await outcome(reading(held, "alice", BIG + "!"))  # a different file
        return first, again, instant, other

    first, again, instant, other = asyncio.run(main())
    assert (first, again, other) == ("read", "read", "busy-server")
    assert instant < 0.5


def test_a_kept_reading_is_only_the_readers_own(held):
    """Another person's reading of the same text is not theirs to reuse: a shared kept
    reading would tell anyone holding a text whether someone checked it lately (an instant
    answer while the server is full)."""

    async def main():
        first = await outcome(reading(held, "alice", BIG))
        with muhasaba.admitted("x"), muhasaba.admitted("y"):  # the server is at its bound
            bob = await outcome(reading(held, "bob", BIG))
            alice = await outcome(reading(held, "alice", BIG))
        return first, bob, alice

    assert asyncio.run(main()) == ("read", "busy-server", "read")


def test_a_kept_reading_is_the_same_findings_and_changing_nothing_for_the_caller(held):
    text = "Quran 9:30\n\nقل ربي الله كتاب الله نبي لم رسول ولم عبد\n"

    async def once():
        with muhasaba.sources():
            return await muhasaba.scripture(text, strict=True, index=held.quran, owner="a")

    first = asyncio.run(once())
    first[0]["reference"] = "changed by the caller"
    second = asyncio.run(once())
    assert second and second[0]["reference"] == "Quran 9:30"  # the kept copy was not touched


def test_the_loop_and_other_thread_work_stay_responsive_while_readings_run(held):
    async def main():
        gaps: list[float] = []

        async def probe():
            last = time.perf_counter()
            while True:
                await asyncio.sleep(0.01)
                now = time.perf_counter()
                gaps.append(now - last)
                last = now

        task = asyncio.create_task(probe())
        running = asyncio.gather(*(outcome(reading(held, who, BIG + who)) for who in ("a", "b")))
        await asyncio.sleep(0.2)
        started = time.perf_counter()
        await asyncio.to_thread(lambda: 1)  # another request's thread work
        waited = time.perf_counter() - started
        await running
        task.cancel()
        return waited, max(gaps)

    waited, pause = asyncio.run(main())
    assert waited < 2.0 and pause < 2.0, (waited, pause)


# ── the routes answer 429 with plain words ────────────────────────────────────

PAGE = (
    "<!doctype html><p>Quran 9:30</p><p>"
    + ff.DOUBLE_930_WRITTEN
    + "</p>"
    + "<p>filler words</p>" * 300
)


def body(response) -> dict:
    return response.json()["detail"]


def test_a_publish_over_the_cap_answers_429_and_publishes_nothing(api, monkeypatch):
    ff.with_ayah_930(monkeypatch)
    workspace = project(api, files={"dist/index.html": PAGE.encode()})
    site = draft(api, workspace).json()["site"]
    with muhasaba.admitted("x"), muhasaba.admitted("y"):
        refused = publish(api, workspace, site)
    assert refused.status_code == 429, refused.text
    assert body(refused)["code"] == "scripture_busy"
    assert "try again" in body(refused)["message"].lower()
    assert "nothing was published" in body(refused)["message"].lower()
    assert refused.headers.get("retry-after")
    assert publish(api, workspace, site).status_code == 200  # free again: it publishes


def test_a_publish_by_a_person_already_reading_answers_429(api, monkeypatch):
    ff.with_ayah_930(monkeypatch)
    workspace = project(api, files={"dist/index.html": PAGE.encode()})
    site = draft(api, workspace).json()["site"]
    with muhasaba.admitted(api.users["alice"].id):
        refused = publish(api, workspace, site)
    assert refused.status_code == 429 and body(refused)["code"] == "scripture_busy"


LONG_DOC = "Quran 9:30\n\n" + ff.DOUBLE_930_WRITTEN + "\n\n" + "words " * 600


def make_doc(api) -> str:
    made = api.client.post(
        "/api/writing", json={"title": "Notes", "markdown": LONG_DOC}, headers=api.headers["alice"]
    )
    return made.json()["id"]


@pytest.mark.parametrize("route", ["quotes", "export?format=docx"])
def test_a_writing_check_over_the_cap_answers_429_and_changes_nothing(api, monkeypatch, route):
    ff.with_ayah_930(monkeypatch)
    doc = make_doc(api)
    with muhasaba.admitted("x"), muhasaba.admitted("y"):
        refused = api.client.get(f"/api/writing/{doc}/{route}", headers=api.headers["alice"])
    assert refused.status_code == 429, refused.text
    assert body(refused)["code"] == "scripture_busy"
    kept = api.client.get(f"/api/writing/{doc}", headers=api.headers["alice"]).json()
    assert kept["markdown"] == LONG_DOC
    ok = api.client.get(f"/api/writing/{doc}/{route}", headers=api.headers["alice"])
    assert ok.status_code == 200
