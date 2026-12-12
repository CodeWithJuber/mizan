## What and why

A person can now follow a run while it works and trust what the screen says when it ends. An audit of the chat on desktop and phone found the work folded away while it happened, every ending labelled "Worked", Full auto as a hidden default, and an approval card that left out where an action acts.

- **Live run.** The timeline is open while a run is live and folds when it ends. The to-do list sits outside the fold. Tools read as plain verbs ("Searching the Quran for 'sabr'"), and checks have plain names with the Arabic term beside them.
- **Waiting for you.** A run waiting for approval shows a still icon and "Waiting for your approval", not the busy spinner.
- **Honest endings.** The end label comes from the run's own status: Done, Stopped by you, Interrupted, Failed, Needs your review, Incomplete. Only Done gets the tick, and an unknown status reads "Ended" with no tick.
- **Stop.** Stopping lists what the run already did, with Rewind. It names a command that was still running ("it may have partly run") and anything done outside the project's files. "Nothing was changed." appears only when every step only read. Esc stops the run, except while an input method is composing.
- **Autonomy shown.** The permission-mode chip is always visible, Full auto included. Approving a plan offers three choices, and each says which mode it sets, for this chat only.
- **Approval card.** It says in words what will happen and where: the project, the file, the host, "On the server itself" for an administrator's shell command, or the person's Scratch project when no project is bound. It says whether Rewind can undo it, promised only from this turn's own checkpoint. What is approved is shown whole: a long command, address or path goes in a wrapped block that scrolls. A request too large for one event is cut on the server, and the card then says where and by how many characters; it never looks complete when it is not. Secrets are covered before the cut, so a token split by the cut shows no readable piece. The backend sends the scope on the approval event; it names only the caller's own projects.
- **Projects.** "Created project X · Open" shows in the chat, and a duplicate name gets a number ("todo-app 2"), per owner.
- **Elsewhere.** The sidebar marks chats "Working" or "Needs you". On a phone a running project opens on its Chat tab. Queued messages are listed and removable.
- **Accessibility.** axe's colour-contrast rule is back on in the smoke, coding and coding-home specs. The Stop button has a label, a scrolling diff is keyboard-reachable, and spinners stop under reduced motion.

### Known limits
- Shiki's light code-token colours fail contrast inside answers' code blocks, so the new agent-run spec leaves code blocks out of its contrast check.
- When the model loop itself creates a project, no "Created project" line shows; MIZAN's build recipes do show it.
- The sidebar marker can lag up to 5 s behind the poll.

## How it was checked

**Independent review, four passes** (a review agent that saw only the diff, the spec and the test results):
1. `3d872c1`: BLOCK. The card cut a shell command to 72 characters; an administrator's `bash` was labelled as running in a project; Stop said "Nothing was changed." after a change. Fixed test-first in `b1edd08`, with the three smaller findings (undo promised from an old checkpoint, Esc during IME composition, an unknown status shown as Done).
2. `b1edd08`: ALLOW.
3. `4fe6cd7`: BLOCK. The list of cut values was added after the size check, so a large approval event could exceed the frame limit and cancel the run. Fixed in `358a7d3`, with secrets now covered before the cut.
4. `358a7d3` and `6811735`: ALLOW. Its probes: 20-level nesting, 5,000 arguments, a 5 MB string and Arabic text all stay under the frame limit with the cut counted; no piece of any secret (API tokens, a PEM block, maximum-size JWTs, a URL password) shows across the cut; another person's project id names nothing.

**Checks on the final tree** (`5636af5`: main, with personal agents, merged in; the one code conflict, in `ChatThread.tsx`, keeps both sides):
- `forge verify --base main`: every suite passes (the full `pytest -q`, the frontend's `npm test`, the VS Code extension's). Its verdict is SUSPECT for one reason only: two renamed cases in `RunTimeline.spec.tsx`. "names a running tool before an older note" is now "names a running tool in words before an older note" (the label it expects changed with the plain verbs), and "says it waits for the person before anything else" is now "says it waits for the person with a still icon, never the busy spinner or a shimmer" (same check, plus the status role and no spinner). Neither lost an assertion.
- Playwright, every spec, desktop and phone, with axe: 129 passed, 17 skipped (specs that skip one project or need `SCREENSHOTS=1`).
- Frontend: Vitest 666 passed; typecheck; lint within the warning cap and the colour ratchet (1501).
- Backend: `PYTHONPATH=backend:. mypy backend/`, no issues in 372 files; ruff clean; the approval, personal-agent, chat-session, tool-catalog and API-reference tests, 153 passed. The API reference is regenerated (440 routes).
- `forge precommit` passed on every commit; the secret scan over the branch finds 0.

**Left for a follow-up, not in this PR:**
- The cover margin's length is a hand-written constant, tested against the longest pattern today; a test should tie it to Satr's patterns.
- When many cuts are merged, the count moves to a "this request" line and the long value itself only ends with "…".
- `hf_import` writes into Scratch, but its card names no place.
- An administrator's `http_post` follows a redirect to a host the card did not name.
- Paths with no approval context at all (WebSocket `task`, `/api/tasks`, federation) are unchanged by this PR.

## Checklist

- [x] The tests, lint and typecheck pass locally (`make check`; `cd frontend && npm run typecheck && npm run lint && npm test` for frontend changes).
- [x] A change in behaviour updates its document under `docs/` (and `docs/diagrams/` for an architecture change).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (`NOTICE`, `REUSE.toml`, the data directory's `LICENSES.md`). None is added.
- [x] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which. Claude Code wrote this change; an independent review agent reviewed the diff in four passes.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
