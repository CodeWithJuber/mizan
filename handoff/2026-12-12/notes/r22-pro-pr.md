## What and why

A person can turn a run that went well into a skill, and ask for it again with new values. Until now a skill was written only when the model chose to, and nobody could review it first.

- **Save as skill.** On Settings → Oversight, a finished run has **Save as skill**. MIZAN writes a draft from what the run did: each tool call is a step, the values the person said become inputs, and a value an earlier step returned becomes "the result of step N". A model words only the name, the description and when to use it.
- **Review before saving.** Skills → Drafts shows the draft as it will be saved. The person can rename inputs, remove an input or a step, and make a read step ask first. Saving makes it one of their own skills; a draft Amanah finds something in is held until trusted.
- **Run it again.** Asking for the skill with new values ("make the weekly report for April") runs the recorded steps with no model call. Every step that changes something asks first, in every mode, even after an "Always", and is held when nobody is watching. A failing step stops the replay and hands on to the agent with the reason.
- **Recordings from a browser.** `POST /api/skills/recordings` takes a recording of clicks and typing and makes a draft the same way. The value typed into a field is never sent or kept, only the input's name. The extension that sends it is a later PR.
- **Erased with its chat.** Erasing a chat erases the drafts made from its runs.

### What keeps it safe
- A draft is built from the run's own record, never by a model. Text a model composed, and anything Amanah flags in a tool result, become placeholders, so an injected instruction never reaches the skill file.
- A replayed step's category is read from the filled command by the live approval gate; the saved "asks first" mark can only make a step stricter.
- A value is replayed only if it fits its kind and holds no shell character in any Unicode form, no leading `-`, and no line break; values are quoted where they go into a command. A link keeps its recorded scheme, host and port and carries no user name.
- Quran and hadith text is never kept in a skill: it is flagged on a match against the source and left to be fetched from the source at run time. While the editions are unread, no Arabic literal is kept.
- A run with learning off, or a stateless run, offers nothing to save.

### Known limits
- "Save as skill" is on the Oversight page only; the button in the chat's run timeline follows with the chat changes.
- A recording replays through the browser sandbox, so it needs the private runner. The recorded CSS selector is kept but not used yet; a page whose label changed fails that step and hands on to the agent.
- A value with spaces can still split into words inside a nested `bash -c`, `xargs` or `find -exec`, and the program in "run make" can be filled with another word. Every such form reads as a change to the live gate, so it asks first, is held when unattended, or stops.
- Account deletion does not yet remove the drafts file; that hook lands with the account screens.

## How it was checked

**Independent review, three passes** (a review agent that saw only the diff, the spec and the test results):
1. `a846b4a`: BLOCK. A replayed read could become a write with nobody asked; model-written Quran text could be kept and rewritten; inputs went into commands unquoted. Fixed test-first in `b7cfdb6` (18 new tests failed on the old code).
2. `b7cfdb6`: ALLOW, with two should-fix items: quoting could be escaped inside a command's own quotes, and everyday Arabic was refused as scripture. Fixed test-first in `0a4984f`.
3. `0a4984f`: ALLOW. Its probes: option injection, Unicode separators and look-alike characters, nested shells, IDN and trailing-dot hosts, ordinary Arabic requests (3 of 3 no longer refused). No assertion was removed or loosened.

**Checks on the final tree:**
- `forge verify`: every suite passes (the full `pytest -q`, the frontend's `npm test`, the VS Code extension's). Its verdict is SUSPECT only for two renamed cases in `RunTimeline.spec.tsx` that came in with the agentic UX (#81), where they were checked: both keep their case with stronger assertions. This branch renames or removes no test.
- Playwright, every spec, desktop and phone, with axe: 135 passed, 17 skipped (specs that skip one project or need `SCREENSHOTS=1`).
- `PYTHONPATH=backend:. mypy backend/`: no issues in 375 files, after one fix (`387df14`: a value returned from a function-local import is wrapped as a string, as the codebase does elsewhere).
- The branch was built stacked on the agentic UX branch, which has since merged (#81); decisions are renumbered D-0120 to D-0133 and the API reference is regenerated (447 routes).
- Backend: the recorder, replay-gate, approval, Katib, Athar, Mahw, agent-skills and API-reference tests pass (131 and 89 in the builder's two groups; 143 on the reviewer's exported copy); ruff clean; mypy clean on the changed modules.
- Frontend: Vitest for the skills feature, typecheck, lint within the warning cap and the colour ratchet.
- `forge precommit` passed on every commit; the secret scan over the branch finds 0.

## Checklist

- [x] The tests, lint and typecheck pass locally (`make check`; `cd frontend && npm run typecheck && npm run lint && npm test` for frontend changes).
- [x] A change in behaviour updates its document under `docs/` (and `docs/diagrams/` for an architecture change).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (`NOTICE`, `REUSE.toml`, the data directory's `LICENSES.md`). None is added.
- [x] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which. Claude Code wrote this change; an independent review agent reviewed the diff in three passes.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
