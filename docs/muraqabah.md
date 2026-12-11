# Muraqabah: watchers that judge when to interrupt

Personal agents that act on a schedule tend to interrupt too much, at the wrong moment, and never learn. Muraqabah (`backend/automation/muraqabah.py`) gives each user watchers that work for them, with two judgements about when a notice reaches them:
- never during salah
- only as often as the user finds it useful

## Watchers

A watcher pairs a trigger with a task.

| Trigger | Example | Fires |
|---|---|---|
| `daily` | `{"kind": "daily", "time": "20:30"}` | Every day at that local time |
| `prayer` | `{"kind": "prayer", "prayer": "fajr", "offset": 20}` | 20 minutes after Fajr; a negative offset is before |
| `hijri` | `{"kind": "hijri", "days": [13, 14, 15], "time": "20:00"}` | On those days of each Hijri month (Umm al-Qura calendar); `months` narrows it |
| `page` | `{"kind": "page", "url": "https://…", "hours": 6}` | When the page's text changes (read through the web tool and [Amanah](amanah.md)) |
| `once` | `{"kind": "once", "at": "2026-12-09T09:00:00+00:00"}` | Once at that moment (ISO 8601, UTC when no zone is given), then never again; a past time is refused. The Inbox's **Remind me** makes these ([Inbox](inbox.md#reminders)), and so does a to-do's reminder ([calendar](calendar.md#to-dos)), made and moved by the to-do (a moved reminder fires at its new time even if the old one fired), not on the Watchers page |

| Task | What runs |
|---|---|
| `ayah_of_the_day` | MIZAN's own: the next ayah of the Quran in order (one a day, the whole Quran over 6,236 days), verbatim from its Quran source, with the Hijri and Gregorian date. No model call. |
| `morning_brief` | MIZAN's own [morning brief](#the-morning-brief): today's calendar, open to-dos, prayer times and the notices held overnight. No model call. |
| `remind:<text>` | The reminder text. No model call. |
| anything else | A request run through the user's own agent (the watcher's `agent_id` when it names one and the user may still use it, else MIZAN's own with a note saying so; their default agent when it names none: [personal agents](personal-agents.md#the-default-agent)) and its gates, so Quran, hadith, dates and calculations come from MIZAN's recipes. No one is watching the run, so an action that needs a person is held for the owner, and the notice says what waits ([agentic coding](agentic-coding.md#runs-no-one-is-watching)). |

Notices go to the user's own **Muraqabah** chat, and also to their devices (Web Push), linked Telegram and linked WhatsApp ([Bab](bab.md)).

A watcher's task can never create another watcher, so a watcher cannot multiply; nor can a scheduled job's ([automation](automation.md#a-jobs-run-never-makes-watchers)). A user has at most 30 watchers.

A watcher whose owner's account is deleted or switched off does not run: each pass checks the owner as scheduled jobs do (`_unattended_principal`, `owner_active` in `muraqabah.tick`), and the watcher stays due, so it runs at the next pass once the account is switched back on. Its task and page are never run or read for an owner who cannot sign in (`_watcher_task`, `_watcher_page`).

A `once` reminder is removed as it fires, in the same transaction that writes its notice: it no longer keeps its title (a to-do's title, an email's subject) or a place among the 30. Its notice carries the reminder's own priority, so a notice held during salah is still delivered as `always`. Spent reminders an earlier version kept are removed when the store opens. A reminder that fails to fire still leaves a notice, its own words with a line saying it could not be run as usual, so a missed reminder is never silent. Each posted chat message names its watcher (`watcher_id` in its metadata, beside `notice_id`).

Each firing of a recurring watcher is recorded: when, what came of it (`notice`, `quiet` when it had nothing to say, `held` when an action waits for approval, `failed`), the notice it left and what became of that notice (delivered, held during salah, in the digest), and the note when its agent was not the one chosen. The last 10 are kept per watcher (`runs` in `muraqabah.db`), go with the watcher, and are read at `GET /api/muraqabah/watchers/{id}/runs` (`{runs, session_id}`, the Muraqabah chat the notices are in; anyone else's watcher answers 404). A `once` reminder keeps none: it is gone as it fires.

## The morning brief

A built-in task (`morning_brief`, `muraqabah.morning_brief`) put together by MIZAN with no model call, in the user's local time:

- **Today**: up to 12 of the day's events from their [calendar](calendar.md), each with its local time or "All day", or "Nothing on your calendar today.";
- **To-dos**: up to 10 open to-dos with their due dates, or "No open to-dos.";
- **Prayer times** for their place, or how to set one;
- **While you were away**: up to 20 notices waiting for the evening digest, which the brief delivers and so takes out of the digest.

A part that cannot be read says so in its place ("Your calendar could not be read just now.", "Your to-dos could not be read just now.") and the rest still comes. The brief is a notice like any other: due during salah, it waits until the window ends. It is turned on from the Watchers page (the **Morning brief** card, or "Morning brief: today's calendar, to-dos and prayer times" under What to do, with "Every day at a time"). A request in the chat that names the agenda, to-dos or the calendar stays the person's own task, run through their agent ("every day at 8 am post my agenda to the team slack channel" posts the agenda; it is never swapped for the brief).

## On the Watchers page

Automations → Watchers (`pages/WatchersPage.tsx`):

- **The agent by name.** "Ask MIZAN each time" offers "Agent that does it" (the person's agents by name; none is "Your default agent"). A watcher an agent runs says "Done by" it and has **Change agent** (`PATCH … {agent_id}`, `""` back to the default agent); the brief, the ayah, a reminder and a page check name none.
- **Runs.** A recurring watcher's **Runs** opens its last firings: when, what came of it in words (Sent a notice, Nothing to say, Waiting for you, Failed), what became of its notice ("Its notice: in tonight's digest") and **Open chat** (the Muraqabah chat) when it left one.
- **Picked from a card.** `?watcher=<id>` scrolls to that watcher, marks it and moves focus to it.

`muraqabah.db` is written with SQLite's `secure_delete`, so a removed watcher's title and a removed notice's text are overwritten, not left in the file's free pages (as the calendar and the Inbox do).

Taking a reminder back has two strengths:

- **Cancel** (`Store.cancel`): a to-do done, its reminder turned off or its due time gone. The watcher and its notices still waiting (pending, held during salah, in a digest) go; a notice already delivered and its chat message stay.
- **Erase** (`Store.erase`): a to-do deleted, an Inbox account removed. The watcher, every notice it left and the messages those notices posted to the owner's Muraqabah chat go. The chat messages are taken out first (`muraqabah.set_retract`, registered by the server: `Dhikr.forget_notice_messages` over that owner's own Muraqabah chat only, matching the watcher id or the notice ids, and the chat's running summary dropped so it is rebuilt); if that fails, nothing in the store is removed and the erase can be tried again. Copies already sent to Telegram, WhatsApp or a phone cannot be called back.

## Creating watchers from the chat

Fahm recognises standing requests without a model:

| Message | Watcher |
|---|---|
| "Har subah Fajr ke baad ek ayat aur Hijri date bhejo" | 20 min after Fajr · ayah of the day |
| "Isha ke 10 minute baad mujhe witr padhne ka yaad dilana" | 10 min after Isha · reminder "witr padhne" |
| "15 minutes before Maghrib remind me to break my fast with dates" | 15 min before Maghrib · reminder |
| "every day at 8:30 pm remind me to read Surah Al-Mulk" | 20:30 daily · reminder |
| "har shaam 7 baje mujhe Hijri date bhejo" | 19:00 daily · "Hijri date" (MIZAN's calendar recipe) |
| "every morning at 7 send me today's to-dos and prayer times" | 07:00 daily · "today's to-dos and prayer times" through the user's agent |
| "every evening at 7 send me the news" | 19:00 daily · "the news" through the user's agent |
| "every night at 12 remind me to sleep" | 00:00 daily · reminder "sleep" |

With no number of minutes, "after" a prayer means 20 minutes after and "before" means 30 minutes before. A clock time with no am or pm ("at 7") is read by the part of the day the message names, one part only: morning (subah) 4–11 as written; evening (shaam) 4–11 plus 12 hours; night (raat) 7–11 plus 12 hours, 12 as midnight, 1–4 as written. A 24-hour time says itself (0, 13–23, or written with a leading zero, "07:30"). An hour with no part of the day ("every day at 7") is not guessed: the message gets no schedule from Fahm's time grammar, which only reads a time; whether a message asks for a watcher at all is Qasd's to judge, so "the meeting is every day at 7 in room 5" makes none. "baje" uses the same table when a part of the day is named ("har raat 12 baje" is midnight) and otherwise its earlier rule. "ayat" becomes the ayah of the day; any other task is the person's own words.

When the chat makes a watcher, the answer carries a card of it (`usage.watcher`: `id`, `title`, `does`, `when`, `next`, `agent_id`, `enabled`, and `by_agent`, false when MIZAN does the task itself: the brief, the ayah, a reminder, a page check, `muraqabah.by_agent`) with **Open** (the Watchers page at `?watcher=<id>`, that watcher scrolled to and marked) and **Pause** (`PATCH … {enabled: false}`; the card then says "Paused. Resume it on the Watchers page."). The card names the agent that runs it, "Your default agent" when none is chosen, and "None: MIZAN does it itself, with no model" when no agent runs it (`features/chat/WatcherCard.tsx`). Other wording is mapped by Lisan to a `watch` step. MIZAN validates the trigger and refuses a task that is itself a schedule.

If the message names a city that MIZAN knows ("… Karachi"), that city becomes the user's place.

**Prayer times:** asking "Fajr ka time kya hai?", "Karachi me iftar kab hai" or "prayer times in London" returns today's times, computed by MIZAN for the user's place or the named city:
- Sehri is answered with Fajr and iftar with Maghrib.
- The method and Asr school are stated.
- The user's masjid's own timetable and iqamah come first.

## Quiet around salah

Prayer times are computed on the server with [adhanpy](https://github.com/alphahm/adhanpy), a port of the Adhan astronomical library (MIT licence, no network calls). Each user's place sets:
- the coordinates and time zone
- the calculation method (Karachi, Umm al-Qura, Muslim World League, Egyptian, Dubai, Moonsighting Committee, North America, Kuwait, Qatar, Singapore or UOIF)
- the Asr school (Hanafi or Shafi'i)

Countries get a sensible default; Pakistan, India, Bangladesh, Afghanistan and Turkey default to Hanafi Asr.

Nothing is delivered from **5 minutes before each adhan until 20 minutes after**. On **Friday** the window runs from **30 minutes before Dhuhr until 60 minutes after**, for Jumu'ah. A notice due in a window waits until it ends. The user can turn quiet windows off.

## Attention

Each kind of watcher keeps a Beta posterior per user of how often its notices were useful. It starts at Beta(2, 1), mostly trusting, and learns from the **Useful** and **Not now** buttons on each notice.

When a notice is ready:

1. **During salah** → held until the window ends.
2. **Marked "always"** → delivered.
3. **Today's attention budget used up** (default 6 a day) → into the digest.
4. **Otherwise** → a Thompson draw from the posterior:
   - **≥ 0.5** → delivered.
   - **Below 0.5** → into the digest.

The **digest** arrives once a day at the user's chosen time (default 21:00), outside salah, with everything that waited.

## Places

MIZAN knows 33 cities offline (37 names, counting spellings such as Makkah/Mecca): Makkah, Madinah, Karachi, Lahore, Delhi, Dhaka, Jakarta, Istanbul, Cairo, London, New York and more. Other cities are found with Open-Meteo's free geocoder, or the user enters coordinates.

## Niyyah: a watcher's goal

A watcher keeps a goal: the one you set (`goal` on `POST` or `PATCH
/api/muraqabah/watchers/{id}`, **Set goal** on the Watchers page; `""` clears
it), else its task. Each run of its task is read against that goal as a
project's is ([coding-workspaces.md](coding-workspaces.md#niyyah-the-projects-goal)):
the actions that changed something are scored by a noisy-OR of shared goal
concepts, and a CUSUM (k = 0.35, h = 1.0) over the runs notes sustained drift.
When it alarms, the notice ends with a line saying the work drifted from the
goal, and the run's `usage.niyyah` says which actions. It never stops the
watcher or holds its notice.

## API and settings

All routes act on the signed-in user's own watchers.

| Route | Purpose |
|---|---|
| `GET /api/muraqabah` | Watchers, place, today's times and quiet windows, attention, budget |
| `PUT /api/muraqabah/place` | `city`, or `lat`/`lon`/`tz`; `method`, `hanafi`, `budget`, `digest`, `quiet` |
| `POST /api/muraqabah/watchers` | `title`, `trigger`, `task`, `priority` (`judge` or `always`), `agent_id`, `goal` |
| `PATCH` / `DELETE /api/muraqabah/watchers/{id}` | Change (`goal` included), pause or remove |
| `POST /api/muraqabah/watchers/{id}/run` | Run now; the notice is judged like any other |
| `GET /api/muraqabah/watchers/{id}/runs` | Its last 10 firings, newest first, and the Muraqabah chat's id |
| `GET /api/muraqabah/notices` | Recent notices and their status |
| `POST /api/muraqabah/notices/{id}/feedback` | `{"useful": true\|false}` |

- **Admin switch:** `MIZAN_MURAQABAH=on|off` in System settings.
- **Storage:** `$MIZAN_DATA_DIR/muraqabah.db`. All times are stored as UTC. Each notice
  keeps its watcher's id; `Store.erase` removes a watcher with every notice it left (an
  Inbox account's erase uses it, `docs/inbox.md`), while `DELETE` on a watcher keeps its
  notices. A notice already posted is also a message in the Muraqabah chat, deleted
  like any chat message.
- **Interface:** the **Watchers** page.
