# PR O: Skill Recorder (turn a run you liked into a skill)

Worktree `/home/user/wt/mizan-recorder`, branch `ccr-7b6d230e-z77qst-recorder`, ports 8783/4193.
Read `r22-common.md` first; its rules bind you.

## What a person gets
After MIZAN did something well, "Save this as a skill" turns that run into a reusable skill: a
SKILL.md with the steps, the inputs as parameters, and the moments it must ask. Next time "do the
weekly report again for March" runs it. Later, the browser extension (PR M) can record the person's
own clicks into the same kind of skill.

## Draft from a run
- Source: the finished run's record (`backend/security/katib.py`: tool calls, results' digests, the
  plan, approvals) plus the request. Only the person's own runs; a stateless or `learning: off` run
  offers nothing.
- MIZAN builds the step list **deterministically** from the record: each tool call becomes a step
  with its tool and arguments; literal values that came from the person's words become parameters
  (anti-unification across the run's arguments where the same value repeats; reuse
  `tadbir/hifz.py`'s template logic if it fits), values from tool results stay as "use the result of
  step N". Lisan only writes the prose: the skill's name, one-line description and when to use it.
- Steps that changed something (writes, sends, connector actions) are marked "asks first" in the
  skill, whatever mode the original run used.
- The draft is **held until trusted** (Itqan's rule, `tadbir/itqan.py`): shown to the person with
  every step and parameter, editable, scanned by Amanah (a poisoned description is held, as
  `agent_skills` does), saved into the person's skills (`backend/agent_skills/` loader, user scope)
  only when they press Save. Earned skills already exist (Itqan); reuse its store and review screen
  if it fits rather than adding a second one.

## Replay
A saved recorded skill runs through Athar (`tadbir/athar.py`, replay of verified runs) when its
inputs are all known, with every changing step asked first, else through the normal loop with the
skill activated (`activate_skill`). A step that fails stops the replay and hands the rest to the loop
with the reason; never retried blindly.

## Recording from the extension (server side only here)
`POST /api/skills/recordings`: a typed list of captured browser steps (goto, click with a selector
and the visible label, fill with a parameter name instead of the typed value, press) from a paired
device (PR M's device token; code against the device id and owner only, PR M builds the pairing).
It becomes the same kind of draft. Typed values are never stored: the extension sends the field's
label and the person names the parameter. The extension's Record button is PR M's folder: write what
it must send into your report.

## Routes and UI
- `POST /api/skills/drafts` (from a run id), `GET /api/skills/drafts` (paged), `PATCH`, `POST
  .../save`, `DELETE`; owner only, 404 for others. Mahw erasing the run's chat erases drafts from it.
- Entry points you own: the Run records page (`pages/RunRecords.tsx`) gets "Save as skill" on a
  finished run; the Skills page gets "Drafts" with the review screen. The same action on a finished
  run inside the chat (`RunTimeline.tsx`, PR B) goes in your report.

## Tests (first)
A run with 3 tool calls becomes 3 steps; a value from the person's words becomes a parameter, a value
from a result becomes a reference; a write step is marked asks-first even if the run was Full auto;
an injected instruction in a tool result never reaches the SKILL.md text; the draft is not loadable
until saved; replay asks before a write and stops on a failure; another person's run gives 404;
stateless runs offer nothing; a recording never stores a typed value. Playwright (desktop, phone, axe):
Run records → Save as skill → review → Save → listed in Skills.

## Docs
`docs/skill-recorder.md` (new), `docs/agent-skills.md`, `docs/automatic-learning.md`, CHANGELOG,
CLAUDE.md, API reference.
