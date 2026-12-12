## What and why

Anyone who signs up can now have agents that work alone: a schedule or a watcher of their own, run by the agent they choose, with a history of what happened. Until now schedules were for administrators only, written as raw cron, and nothing showed whether a run had happened.

- **Schedules for everyone.** Every signed-in person may make scheduled jobs (20 by default, `MIZAN_AUTOMATION_MAX_JOBS`). Each person sees and changes only their own; another person's job answers 404. Webhooks stay with administrators.
- **Plain words, your time zone.** The Schedules page says "Every day at 09:00" or "Every Monday at 08:30"; raw cron is under Advanced. A job keeps an IANA time zone, taken from the browser.
- **A job runs as its owner.** It uses the owner's agent, limits and spending cap, in the job's own chat, and holds anything that needs a person as an approval card. An agent that is gone runs as MIZAN's own agent, with a note saying so.
- **Run history.** Each job and each watcher keeps its last 10 runs: when, how it ended, the chat and the run record.
- **Runs take turns.** Runs go side by side within a cap per person and a cap for the server. A freed slot goes to the person with the fewest runs going, and among equals to the one who has waited longest, so one person's backlog never holds up another's. A run delayed by the caps is kept and says so. A minimum interval between a job's runs (`MIZAN_AUTOMATION_MIN_INTERVAL_MINUTES`) is checked when the job is saved and again at each run.
- **A job that changed while it waited.** A job deleted or paused while waiting for a slot does not run; an edited one runs what is saved now.
- **After a restart.** A run the server missed gets one history line saying so, and the job runs at its next time. There is no catch-up burst.
- **Morning brief.** A built-in watcher: today's calendar, open to-dos, prayer times and the notices that waited overnight, with no model call, held during salah like any notice.
- **Watchers from the chat.** A watcher the chat makes comes back as a card in the answer, with Open and Pause.
- **Connected apps.** Settings → Connected apps links Telegram, Slack, email and WhatsApp per person and lets them choose the agent that answers in each app. Unlinking an app forgets that choice.

### Known limits
- A run that had already started when the server stopped gets no history line; only waiting runs are marked as missed.
- The list of pending approval cards is capped at 100 per person.
- The chat no longer makes a morning brief from a sentence; it is made on the Watchers page. The mapping was removed during review: a sentence that only mentions an agenda or a calendar ("post my agenda to the team channel") was read as asking for a brief.

## How it was checked

**Independent review, four passes** (a review agent that saw only the diff, the spec and the test results):
1. `3092fb3`: BLOCK. One signed-in person could starve every schedule on the server: no minimum interval, and due jobs ran one after another. Fixed test-first with the caps, the minimum interval and side-by-side runs, plus a daylight-saving defect and the brief's parsing.
2. `a85ebcc`: BLOCK, narrow. Two accounts could still take every server slot because the queue did not rotate between people; a leap-day cron slipped under the minimum interval. Fixed test-first in `03cf5f2`.
3. `03cf5f2`: ALLOW, with two defects to fix first: a deleted or paused job still ran once after waiting, and turn-taking was unfair with both caps at 1. Fixed test-first in `5d14311` (7 new tests failed on the old code).
4. `5d14311`: ALLOW, nothing open. Its probes: delete and pause landing while a job waits, caps of 1/1, 2/1 and the defaults, a newcomer mid-backlog, the `due` column added in place to an old database, exactly one "missed" line after a restart and none after a second.

One older test's expected order was rewritten to the new turn-taking rule; the reviewer confirmed it keeps both exact-order assertions. The old test that a normal user gets 403 on `/api/automation/jobs` now asserts 200 with only her own jobs, and 403 on webhooks: that is this PR's purpose.

**Checks on the final tree** (stacked on the agentic UX and Skill Recorder branches, with main merged in):
- `forge verify`: every suite passes (the full `pytest -q`, the frontend's `npm test`, the VS Code extension's). Its verdict is SUSPECT only for two renamed cases in `RunTimeline.spec.tsx` that came in with the agentic UX (#81), where they were checked: both keep their case with stronger assertions.
- Playwright, every spec, desktop and phone, with axe: 147 passed, 17 skipped (specs that skip one project or need `SCREENSHOTS=1`).
- `PYTHONPATH=backend:. mypy backend/`: no issues in 375 files. Vitest 723 passed before the two new card tests; typecheck; lint within the warning cap; the colour count goes down to 1491.
- Decisions are renumbered D-0134 to D-0159 and the API reference is regenerated (451 routes).
- This PR is stacked on the Skill Recorder's branch, so until that one merges its diff shows both.
- The chat stopped passing an agent list to an answer when personal agents merged, so the watcher card now looks up its agent's name itself; two new tests cover it.
- `forge precommit` passed on every commit; the secret scan over the branch finds 0.

## Checklist

- [x] The tests, lint and typecheck pass locally (`make check`; `cd frontend && npm run typecheck && npm run lint && npm test` for frontend changes).
- [x] A change in behaviour updates its document under `docs/` (and `docs/diagrams/` for an architecture change).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (`NOTICE`, `REUSE.toml`, the data directory's `LICENSES.md`). None is added.
- [x] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which. Claude Code wrote this change; an independent review agent reviewed the diff in four passes.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
