"""Muraqabah: watchers that work for the user, quiet around salah, and learn when to interrupt."""

import random
from datetime import date, datetime, timedelta

import httpx
import pytest

from automation import muraqabah
from tadbir import fahm, waqt

KARACHI = muraqabah.known_city("Karachi")
FRIDAY = date(2026, 10, 30)


def at(day: date, clock: str, place=KARACHI) -> datetime:
    hours, minutes = (int(part) for part in clock.split(":"))
    return datetime(day.year, day.month, day.day, hours, minutes, tzinfo=place.zone)


@pytest.fixture
def store(tmp_path):
    return muraqabah.Store(str(tmp_path / "muraqabah.db"))


# ── Prayer times and quiet windows ───────────────────────────────────────


def test_prayer_times_are_in_order_and_the_asr_school_matters():
    times = muraqabah.prayer_times(KARACHI, FRIDAY)
    order = ["fajr", "sunrise", "dhuhr", "asr", "maghrib", "isha"]
    assert [times[name] for name in order] == sorted(times.values())
    assert (
        times["fajr"].strftime("%H:%M") == "05:21" and times["maghrib"].strftime("%H:%M") == "17:53"
    )
    shafii = muraqabah.Place("Karachi", KARACHI.lat, KARACHI.lon, KARACHI.tz, "KARACHI", False)
    assert muraqabah.prayer_times(shafii, FRIDAY)["asr"] < times["asr"]  # Hanafi Asr is later


def test_nothing_interrupts_salah_and_jumuah_is_longer():
    windows = {name: (start, end) for name, start, end in muraqabah.quiet_windows(KARACHI, FRIDAY)}
    assert "jumuah" in windows and "dhuhr" not in windows
    start, end = windows["jumuah"]
    assert end - start == timedelta(minutes=90)
    assert muraqabah.quiet_until(KARACHI, at(FRIDAY, "12:20")) == end
    assert muraqabah.quiet_until(KARACHI, at(FRIDAY, "10:00")) is None
    thursday = FRIDAY - timedelta(days=1)
    fajr = muraqabah.prayer_times(KARACHI, thursday)["fajr"]
    assert muraqabah.quiet_until(KARACHI, fajr + timedelta(minutes=10)) == fajr + timedelta(
        minutes=20
    )
    quiet_off = muraqabah.Place(**{**KARACHI.to_dict(), "quiet": False})
    assert muraqabah.quiet_until(quiet_off, at(FRIDAY, "12:20")) is None


def test_triggers_find_their_next_moment():
    now = at(FRIDAY, "06:00")
    daily = muraqabah.next_due({"kind": "daily", "time": "08:30"}, KARACHI, now)
    assert daily.astimezone(KARACHI.zone) == at(FRIDAY, "08:30")
    after_fajr = muraqabah.next_due(
        {"kind": "prayer", "prayer": "fajr", "offset": 20}, KARACHI, now
    )
    tomorrow_fajr = muraqabah.prayer_times(KARACHI, FRIDAY + timedelta(days=1))["fajr"]
    assert after_fajr == tomorrow_fajr + timedelta(minutes=20)
    white_days = muraqabah.validate_trigger({"kind": "hijri", "days": [13, 14, 15]})
    due = muraqabah.next_due(white_days, KARACHI, now).astimezone(KARACHI.zone)
    assert waqt.to_hijri(due.date()).day in (13, 14, 15)
    assert muraqabah.next_due({"kind": "prayer", "prayer": "isha", "offset": 0}, None, now) is None
    with pytest.raises(ValueError):
        muraqabah.validate_trigger({"kind": "prayer", "prayer": "lunch"})


def test_a_daily_watcher_without_a_time_is_due_at_eight_as_a_hijri_one_is():
    # A plan with {"kind": "daily"} and no time raised KeyError, which no
    # caller expects (31 Oct 2026: it stopped a Tadrib lesson collection).
    assert muraqabah.validate_trigger({"kind": "daily"}) == {"kind": "daily", "time": "08:00"}
    assert muraqabah.validate_trigger({"kind": "daily", "time": "7:5"})["time"] == "07:05"
    with pytest.raises(ValueError):
        muraqabah.validate_trigger({"kind": "daily", "time": "noon"})


def test_a_once_trigger_fires_at_its_moment_and_never_again(store):
    # The Inbox's "remind me": one moment, UTC when the time names no zone.
    naive = muraqabah.validate_trigger({"kind": "once", "at": "2026-10-30T09:15:00"})
    assert naive == {"kind": "once", "at": "2026-10-30T09:15:00+00:00"}
    karachi = muraqabah.validate_trigger({"kind": "once", "at": "2026-10-30T14:15:00+05:00"})
    assert karachi == naive
    before = datetime(2026, 10, 30, 9, 0, tzinfo=muraqabah.UTC)
    assert muraqabah.next_due(naive, KARACHI, before) == datetime(
        2026, 10, 30, 9, 15, tzinfo=muraqabah.UTC
    )
    assert muraqabah.next_due(naive, KARACHI, before + timedelta(hours=1)) is None
    assert muraqabah.next_due(naive, KARACHI, before, last=before.isoformat()) is None  # fired
    assert muraqabah.describe(naive) == "once at 2026-10-30 09:15 UTC"
    for bad in ("tomorrow", "", "2026-13-40T00:00"):
        with pytest.raises(ValueError):
            muraqabah.validate_trigger({"kind": "once", "at": bad})
    with pytest.raises(ValueError, match="passed"):
        store.add("u1", "Too late", {"kind": "once", "at": "2001-01-01T00:00:00+00:00"}, "remind:x")
    assert "once" not in muraqabah.TRIGGERS  # not offered as a watcher kind of its own


def test_the_ayah_of_the_day_walks_the_whole_quran_in_order():
    first = date(2026, 1, 1)
    assert muraqabah.ayah_of_the_day(first) == (1, 1)
    assert muraqabah.ayah_of_the_day(first + timedelta(days=7)) == (2, 1)
    assert muraqabah.ayah_of_the_day(first + timedelta(days=6235)) == (114, 6)
    assert muraqabah.ayah_of_the_day(first + timedelta(days=6236)) == (1, 1)


# ── Judging when to interrupt ────────────────────────────────────────────


def notice(store, owner="amina", task="remind:drink water", priority="judge"):
    watcher = store.add(owner, "Water", {"kind": "daily", "time": "09:00"}, task, priority)
    store.notice(owner, watcher, "**Water**\n\ndrink water")
    return watcher


async def test_a_notice_waits_for_salah_then_arrives(store):
    store.set_place("amina", KARACHI)
    notice(store, priority="always")  # only salah decides here, not attention
    sent = []

    async def deliver(owner, text, meta):
        sent.append(text)

    during = at(FRIDAY, "12:30")
    assert (await muraqabah.deliver_waiting(store, during, deliver, random.Random(1)))["hold"] == 1
    assert sent == []
    later = at(FRIDAY, "13:20")
    assert (await muraqabah.deliver_waiting(store, later, deliver, random.Random(1)))[
        "deliver"
    ] == 1
    assert sent == ["**Water**\n\ndrink water"]


async def test_not_now_teaches_mizan_to_wait_for_the_digest(store):
    store.set_place("amina", KARACHI)
    watcher = notice(store)
    first = store.notices("amina")[0]
    for _ in range(12):
        store.feedback("amina", first["id"], useful=False)
    alpha, beta = store.posterior("amina", "daily")
    assert beta > alpha
    store.notice("amina", watcher, "again")
    verdicts = {
        muraqabah.decide(
            store, "amina", {"kind": "daily"}, "judge", at(FRIDAY, "10:00"), random.Random(seed)
        )[0]
        for seed in range(10)
    }
    assert verdicts == {"digest"}
    # A watcher marked "always" is delivered regardless (but still never during salah).
    assert (
        muraqabah.decide(store, "amina", {"kind": "daily"}, "always", at(FRIDAY, "10:00"))[0]
        == "deliver"
    )
    assert (
        muraqabah.decide(store, "amina", {"kind": "daily"}, "always", at(FRIDAY, "12:30"))[0]
        == "hold"
    )


async def test_the_daily_attention_budget_sends_the_rest_to_the_evening_digest(store):
    store.set_place(
        "amina", muraqabah.Place(**{**KARACHI.to_dict(), "budget": 1, "digest": "21:00"})
    )
    sent = []

    async def deliver(owner, text, meta):
        sent.append((text, meta))

    notice(store)
    notice(store)
    morning = at(FRIDAY, "10:00")
    counts = await muraqabah.deliver_waiting(store, morning, deliver, random.Random(3))
    assert counts["deliver"] == 1 and counts["digest"] == 1
    assert await muraqabah.send_digests(store, morning, deliver) == 0  # not yet evening
    assert await muraqabah.send_digests(store, at(FRIDAY, "21:05"), deliver) == 1
    assert sent[-1][0].startswith("**Muraqabah digest** (1)") and sent[-1][1] == {"digest": True}


async def test_a_due_watcher_fires_and_waits_out_the_salah_window(store):
    store.set_place("amina", KARACHI)
    watcher = store.add(
        "amina",
        "Witr",
        {"kind": "prayer", "prayer": "isha", "offset": 10},
        "remind:pray witr",
        "always",
    )
    due = datetime.fromisoformat(watcher["next_due"])
    sent = []

    async def deliver(owner, text, meta):
        sent.append(text)

    async def never(*args):
        raise AssertionError("a reminder needs no model and no page")

    # Isha + 10 min is inside Isha's quiet window: the reminder waits until it ends.
    counts = await muraqabah.tick(
        store, due + timedelta(minutes=1), run_task=never, deliver=deliver, read_page=never
    )
    assert counts["fired"] == 1 and counts["hold"] == 1 and sent == []
    assert datetime.fromisoformat(store.watcher("amina", watcher["id"])["next_due"]) > due
    await muraqabah.tick(
        store, due + timedelta(minutes=11), run_task=never, deliver=deliver, read_page=never
    )
    assert sent == ["**Witr**\n\npray witr"]


async def test_a_one_time_reminder_fires_once_and_waits_out_salah(store):
    # A to-do's reminder (docs/calendar.md): one moment, then never again.
    store.set_place("amina", KARACHI)
    day = datetime.now(KARACHI.zone).date() + timedelta(days=3)  # store.add reads the clock
    isha = muraqabah.prayer_times(KARACHI, day)["isha"]
    trigger = {"kind": "once", "at": (isha + timedelta(minutes=5)).isoformat()}
    assert muraqabah.validate_trigger(trigger)["at"].endswith("+00:00")
    # One `once` for the Inbox and the Calendar: a time naming no zone is UTC.
    assert muraqabah.validate_trigger({"kind": "once", "at": "2026-10-30T20:00:00"}) == {
        "kind": "once",
        "at": "2026-10-30T20:00:00+00:00",
    }
    with pytest.raises(ValueError):
        muraqabah.validate_trigger({"kind": "once", "at": "soon"})
    before = isha - timedelta(hours=3)
    assert muraqabah.next_due(trigger, KARACHI, before) == isha + timedelta(minutes=5)
    assert muraqabah.next_due(trigger, KARACHI, isha + timedelta(minutes=5)) is None
    assert muraqabah.describe(muraqabah.validate_trigger(trigger)).startswith("once at ")
    watcher = store.add("amina", "To-do due", trigger, "remind:Return the library book", "always")
    sent = []

    async def deliver(owner, text, meta):
        sent.append(text)

    async def never(*args):
        raise AssertionError("a reminder needs no model and no page")

    now = isha + timedelta(minutes=6)  # inside Isha's quiet window
    counts = await muraqabah.tick(store, now, run_task=never, deliver=deliver, read_page=never)
    assert counts["fired"] == 1 and counts["hold"] == 1 and sent == []
    # Fired, it never fires again: the watcher is gone (its place and its title free),
    # and the held notice keeps the reminder's priority on its own.
    assert store.watcher("amina", watcher["id"]) is None
    [held] = store.notices("amina")
    assert held["status"] == "held" and held["priority"] == "always"
    later = isha + timedelta(minutes=30)
    counts = await muraqabah.tick(store, later, run_task=never, deliver=deliver, read_page=never)
    assert counts["fired"] == 0 and sent == ["**To-do due**\n\nReturn the library book"]
    # The to-do's due time moved after its reminder fired: the reminder is made again
    # under the same id, so everything it posts stays one reminder's.
    moved = {"kind": "once", "at": (isha + timedelta(days=1)).isoformat()}
    assert store.update("amina", watcher["id"], trigger=moved) is None
    again = store.add(
        "amina", "To-do due", moved, "remind:Return the library book", "always",
        watcher_id=watcher["id"],
    )  # fmt: skip
    assert again["id"] == watcher["id"]
    assert datetime.fromisoformat(again["next_due"]) == isha + timedelta(days=1)
    with pytest.raises(ValueError, match="id"):  # an id in use is never taken over
        store.add("bilal", "x", moved, "remind:x", watcher_id=watcher["id"])


async def test_a_watched_page_reports_only_a_change(store):
    watcher = store.add(
        "amina", "Masjid page", {"kind": "page", "url": "https://masjid.example/times"}, ""
    )
    pages = iter(["Jumu'ah 1:15", "Jumu'ah 1:15", "Jumu'ah 1:30"])

    async def read(owner, url):
        return next(pages)

    for minutes in (0, 400, 800):
        await muraqabah.fire(
            store,
            store.watcher("amina", watcher["id"]),
            at(FRIDAY, "08:00") + timedelta(minutes=minutes),
            None,
            read,
        )
    texts = [item["text"] for item in store.notices("amina")]
    assert len(texts) == 1 and "Jumu'ah 1:30" in texts[0]


def test_watchers_are_private_and_bounded(store):
    store.add("amina", "Water", {"kind": "daily", "time": "09:00"}, "remind:drink water")
    assert store.watchers("bilal") == []
    with pytest.raises(ValueError, match="city"):
        store.add("bilal", "Witr", {"kind": "prayer", "prayer": "isha"}, "remind:witr")
    for index in range(muraqabah.MAX_WATCHERS - 1):
        store.add("amina", f"n{index}", {"kind": "daily", "time": "09:00"}, "remind:x")
    with pytest.raises(ValueError):
        store.add("amina", "one more", {"kind": "daily", "time": "09:00"}, "remind:x")


def test_erasing_a_watcher_takes_only_its_own_notices(store):
    gone, kept = notice(store), notice(store)
    other = notice(store, owner="bilal")
    store.mark(store.notice("amina", gone, "a second one"), "delivered")
    assert store.erase("amina", gone["id"]) is True
    assert store.watcher("amina", gone["id"]) is None
    assert {n["watcher_id"] for n in store.notices("amina")} == {kept["id"]}
    assert [n["watcher_id"] for n in store.notices("bilal")] == [other["id"]]
    assert store.erase("amina", gone["id"]) is False  # once gone, a retry is harmless
    assert store.erase("amina", other["id"]) is False and store.notices("bilal")  # not hers


def test_the_watchers_db_overwrites_what_it_deletes(store, tmp_path):
    # A reminder holds a to-do's title or an email's subject: once erased, its words
    # are not left in the file's free pages (as the calendar and the Inbox do).
    with store._connect() as conn:
        assert conn.execute("PRAGMA secure_delete").fetchone()[0] == 1
    marker = "Zamzam-" + "7f3c1d" * 4
    watcher = store.add("amina", marker, {"kind": "daily", "time": "09:00"}, "remind:" + marker)
    store.notice("amina", watcher, f"**{marker}**")
    assert store.erase("amina", watcher["id"]) is True
    assert marker.encode() not in (tmp_path / "muraqabah.db").read_bytes()


async def test_a_fired_reminder_frees_its_place(store):
    store.set_place("amina", KARACHI)
    day = datetime.now(KARACHI.zone).date() + timedelta(days=3)
    moment = datetime.combine(day, datetime.min.time(), KARACHI.zone) + timedelta(hours=10)
    reminder = store.add(
        "amina", "To-do due", {"kind": "once", "at": moment.isoformat()}, "remind:x", "always"
    )
    for index in range(muraqabah.MAX_WATCHERS - 1):
        store.add("amina", f"n{index}", {"kind": "daily", "time": "09:00"}, "remind:x")
    with pytest.raises(ValueError):
        store.add("amina", "one more", {"kind": "daily", "time": "09:00"}, "remind:x")

    async def never(*args):
        raise AssertionError("a reminder needs no model and no page")

    sent: list[dict] = []

    async def deliver(owner, text, meta):
        sent.append(meta)

    await muraqabah.tick(
        store, moment + timedelta(minutes=1), run_task=never, deliver=deliver, read_page=never
    )
    assert store.watcher("amina", reminder["id"]) is None
    # The chat message it posted names it (the daily ones were due too and post theirs).
    assert [meta for meta in sent if meta.get("watcher_id") == reminder["id"]]
    store.add("amina", "one more", {"kind": "daily", "time": "09:00"}, "remind:x")


async def test_a_reminder_that_could_not_run_still_says_so(store, monkeypatch):
    # A one-time reminder is gone once it has fired: when firing it fails, a notice is
    # left in its place (its own words when it is a reminder), never nothing at all.
    store.set_place("amina", KARACHI)
    day = datetime.now(KARACHI.zone).date() + timedelta(days=3)
    moment = datetime.combine(day, datetime.min.time(), KARACHI.zone) + timedelta(hours=10)
    reminder = store.add(
        "amina", "To-do due", {"kind": "once", "at": moment.isoformat()},
        "remind:Pay the rent", "always",
    )  # fmt: skip
    daily = store.add("amina", "Water", {"kind": "daily", "time": "09:00"}, "remind:water")
    store.update("amina", daily["id"], trigger={"kind": "daily", "time": "09:00"})

    async def broken(*args):
        raise RuntimeError("firing failed")

    monkeypatch.setattr(muraqabah, "fire", broken)

    async def never(*args):
        raise AssertionError("not reached")

    async def deliver(owner, text, meta):
        pass

    counts = await muraqabah.tick(
        store, moment + timedelta(minutes=1), run_task=never, deliver=deliver, read_page=never
    )
    assert counts["fired"] == 0
    assert store.watcher("amina", reminder["id"]) is None
    left = [n for n in store.notices("amina") if n["watcher_id"] == reminder["id"]]
    assert len(left) == 1
    assert "Pay the rent" in left[0]["text"] and "could not be run" in left[0]["text"]
    # A recurring watcher that failed leaves no notice: it is simply due again later.
    assert not [n for n in store.notices("amina") if n["watcher_id"] == daily["id"]]
    assert store.watcher("amina", daily["id"]) is not None


def test_spent_reminders_left_by_earlier_versions_go_at_start(tmp_path):
    path = str(tmp_path / "muraqabah.db")
    store = muraqabah.Store(path)
    spent = store.add(
        "amina", "Email: Rent", {"kind": "once", "at": "2099-01-01T00:00:00+00:00"},
        "remind:The email", "always",
    )  # fmt: skip
    daily = store.add("amina", "Water", {"kind": "daily", "time": "09:00"}, "remind:water")
    store.notice("amina", spent, "**Email: Rent**")
    with store._connect() as conn:  # as an earlier version left a fired reminder
        conn.execute(
            "UPDATE watchers SET last_fired = ?, next_due = NULL WHERE id = ?",
            ("2026-12-01T00:00:00+00:00", spent["id"]),
        )
        conn.execute("UPDATE notices SET priority = NULL")
    reopened = muraqabah.Store(path)
    assert reopened.watcher("amina", spent["id"]) is None
    assert reopened.watcher("amina", daily["id"]) is not None
    [kept] = reopened.notices("amina")
    assert kept["priority"] == "always"  # still delivered as the reminder was


def test_erasing_takes_the_posted_messages_first(store):
    gone = notice(store)
    delivered = store.notice("amina", gone, "already posted")
    store.mark(delivered, "delivered")
    calls: list[tuple] = []

    def retract(owner, watcher_id, notice_ids):
        calls.append((owner, watcher_id, sorted(notice_ids)))

    before = muraqabah.set_retract(retract)
    try:
        assert store.erase("amina", gone["id"]) is True
    finally:
        muraqabah.set_retract(before)  # the server's own, when it is loaded
    assert store.notices("amina") == []
    assert calls[0][:2] == ("amina", gone["id"]) and len(calls[0][2]) == 2

    kept = notice(store)

    def broken(owner, watcher_id, notice_ids):
        raise OSError("chat store unavailable")

    before = muraqabah.set_retract(broken)
    try:
        with pytest.raises(OSError):
            store.erase("amina", kept["id"])
    finally:
        muraqabah.set_retract(before)
    # Nothing was removed, so erasing again finishes the job.
    assert store.watcher("amina", kept["id"]) is not None and store.notices("amina")


def test_cancelling_a_reminder_drops_what_waits_and_keeps_what_was_sent(store):
    watcher = notice(store)  # one pending notice
    held = store.notice("amina", watcher, "held during salah")
    store.mark(held, "held", deliver_after="2099-01-01T00:00:00+00:00")
    sent = store.notice("amina", watcher, "already posted")
    store.mark(sent, "delivered")
    other = notice(store)
    assert store.cancel("amina", watcher["id"]) is True
    assert store.watcher("amina", watcher["id"]) is None
    left = {n["id"]: n["watcher_id"] for n in store.notices("amina")}
    assert sent in left and held not in left and len(left) == 2  # + the other's notice
    assert set(left.values()) == {watcher["id"], other["id"]}
    assert store.cancel("amina", watcher["id"]) is False  # harmless again
    assert store.cancel("bilal", other["id"]) is False and store.watcher("amina", other["id"])


# ── From the chat ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "message,trigger,task",
    [
        (
            "Har subah Fajr ke baad ek ayat aur Hijri date bhejo",
            {"kind": "prayer", "prayer": "fajr", "offset": 20},
            "ayah_of_the_day",
        ),
        (
            "every day at 8:30 pm remind me to read Surah Al-Mulk",
            {"kind": "daily", "time": "20:30"},
            "remind:read Surah Al-Mulk",
        ),
        (
            "Isha ke 10 minute baad mujhe witr padhne ka yaad dilana",
            {"kind": "prayer", "prayer": "isha", "offset": 10},
            "remind:witr padhne",
        ),
        (
            "15 minutes before Maghrib remind me to break my fast with dates",
            {"kind": "prayer", "prayer": "maghrib", "offset": -15},
            "remind:break my fast with dates",
        ),
        (
            "har shaam 7 baje mujhe Hijri date bhejo",
            {"kind": "daily", "time": "19:00"},
            "Hijri date",
        ),
    ],
)
def test_standing_requests_are_understood_without_a_model(message, trigger, task):
    understood = fahm.understand(message)
    assert understood.intent == "watch"
    assert understood.entities["trigger"] == trigger and understood.entities["task"] == task


@pytest.mark.parametrize(
    "message",
    [
        "Fajr ka time kya hai?",
        "Send me the Quran 2:255",
        "Remind me to call mom",
        "aaj ki date kya hai",
    ],
)
def test_ordinary_requests_are_not_watchers(message):
    assert fahm.understand(message).intent != "watch"


@pytest.fixture
def agent(monkeypatch, tmp_path):
    from agents.specialized import create_agent
    from security.auth import TokenPayload, bind_principal, reset_principal
    from security.izn import IznPermission

    monkeypatch.setenv("MIZAN_ORCHESTRATION", "mizan")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    created = create_agent("general", izn=IznPermission())
    created.ai_client = None
    token = bind_principal(TokenPayload("amina", "Amina", ["user"], 9999999999, 0, "t"))
    yield created
    reset_principal(token)


async def test_a_watcher_is_created_from_chat_and_a_watcher_never_creates_one(agent):
    result = await agent.execute("Har subah Fajr ke baad ek ayat aur Hijri date bhejo, Karachi")
    assert result["task_verified"] and "Ayah of the day" in result["result"]
    store = muraqabah.default_store()
    assert store.place("amina").label == "Karachi"
    (watcher,) = store.watchers("amina")
    assert watcher["when"] == "20 min after Fajr every day"
    with muraqabah.running_watcher():
        await agent.execute("har roz 7 baje mujhe news bhejo")
    assert len(store.watchers("amina")) == 1


async def test_prayer_times_are_answered_for_the_users_place(agent):
    result = await agent.execute("Karachi me Fajr ka time kya hai?")
    assert result["task_verified"]
    assert "**Fajr: " in result["result"] and "Maghrib: " in result["result"]
    assert "Karachi" in result["result"] and "Hanafi" in result["result"]


async def test_the_watchers_api_is_per_user(monkeypatch, tmp_path):
    monkeypatch.setenv("SECRET_KEY", "test-secret")
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    from api import main

    tokens = {
        name: main.auth.create_token(main.auth.create_user(f"watch-{name}", "pw", roles=["user"]))
        for name in ("amina", "bilal")
    }
    headers = {name: {"Authorization": f"Bearer {token}"} for name, token in tokens.items()}
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        place = await client.put(
            "/api/muraqabah/place", json={"city": "Lahore"}, headers=headers["amina"]
        )
        assert place.status_code == 200 and place.json()["method"] == "KARACHI"
        made = await client.post(
            "/api/muraqabah/watchers",
            json={"title": "Witr", "trigger": {"kind": "prayer", "prayer": "isha", "offset": 15},
                  "task": "remind:pray witr"},
            headers=headers["amina"],
        )  # fmt: skip
        assert made.status_code == 200, made.text
        overview = (await client.get("/api/muraqabah", headers=headers["amina"])).json()
        assert overview["today"]["times"]["isha"] and len(overview["watchers"]) == 1
        theirs = (await client.get("/api/muraqabah", headers=headers["bilal"])).json()
        assert theirs["watchers"] == [] and theirs["place"] is None
        gone = await client.delete(
            f"/api/muraqabah/watchers/{made.json()['id']}", headers=headers["bilal"]
        )
        assert gone.status_code == 404


async def test_a_city_named_in_the_message_is_geocoded_by_its_own_word(monkeypatch):
    looked_up = []

    async def find(name):
        looked_up.append(name)
        if name == "Sharjah":
            return muraqabah.Place("Sharjah city, AE", 25.3463, 55.4209, "Asia/Dubai")
        return None

    monkeypatch.setattr(muraqabah, "find_place", find)
    place = await muraqabah.place_named("Aaj Sharjah mein Maghrib kab hai?")
    assert place is not None and place.label.startswith("Sharjah")
    assert "kab" not in looked_up and "hai" not in looked_up  # ways of asking are not places
