## What and why

Anyone can now build a personal agent without inside knowledge, and can always see which agent is answering. Before this, the starter list could not be scrolled on a phone, "Create agent" failed until a raw model id was picked, the agent that answers was one browser-wide setting, and answers never showed whose they were.

- **The agent belongs to the chat.** A new `chat_sessions.agent_id` is set by `PATCH /api/chat/{id}` and restored when the chat opens. The chat header has one control: use an agent in this chat, make it my default, or go back to MIZAN's own agent; it also says why the current agent answers. The agent is re-checked on every message, so one that was deleted or unshared stops answering at once and MIZAN's own agent takes over.
- **You can see who answers.** Each answer shows its agent's picture and name, or "A deleted agent". A new chat offers the agent's starter prompts, and each agent card has "Chat with this agent".
- **A builder in plain words.** The dialog asks for a picture, a name, what the agent should do and starter prompts; everything else sits under Advanced. New agents follow MIZAN's default model, models are listed by name, and tools are groups you switch on or off, with one sentence each. `tools_allow` and `tools_deny` keep their shape.
- **An agent's connector list is a hard boundary.** On the server, an agent that names connectors is never offered a connector tool outside that list, whatever its tool list says.
- **Honest messages.** A refused import shows the server's reason. A copy of someone else's shared agent says its instructions were not copied. Arabic terms have a plain word beside them.
- **Messaging apps.** An answer sent through Telegram, email or WhatsApp is saved with the agent that answered.
- **Phones.** Every dialog fits a 390×844 screen and scrolls inside. Majlis is hidden from non-admins.

### Known limits
- Older WebSocket answers by non-admins saved the id of a private copy of the agent, so they read "A deleted agent". New answers save the right id.
- Sonner's coloured toast titles in the shared `components/Toast.tsx` fail contrast on every page; the new axe checks leave only the toast area out. It needs its own fix.
- Knowledge files per agent, a try-before-saving chat and edit history are a later PR.

## How it was checked

- **Independent review, two passes.** The first pass allowed the change and found no way for a person to bind, run or read another person's private agent or its instructions; it asked for one fix: the "Connected apps" switch could make an agent limited to one connector see all of the person's connectors. That is fixed on the server and on the page in `d62f79d`, with tests that failed first. The second pass allowed that commit with no new findings.
- **Full verification** (`forge verify` against main `6d09845`, on the merged tree `6a42a04`): the whole backend suite (`pytest -q`), the frontend suite and the editor extension's suite all pass. Its verdict is "suspect", not "pass", for one reason: four test cases were renamed or rewritten. Each was checked against main:
  - `tests/test_chat_sessions_api.py`: renamed for the new column; it now also expects `agent_id`.
  - `frontend/src/features/agents/agents.spec.ts`: renamed, with the same assertions plus one.
  - `frontend/src/components/AgentModal.spec.tsx`, two cases: rewritten for the new dialog. Two checks the rewrite had dropped (no temperature for a Claude model; an empty starter prompt is dropped on save) are restored in `898e4e5`.
- **After that test-only commit:** the frontend suite again, 414 passed.
- **Secret scan** over the branch's commits: 0 hits. `forge precommit` passed on each commit.
- **A wider test run found two regressions of this branch's first commit**, fixed in code without touching their tests: `/api/agui/<an agent that does not exist>` answered 200 instead of 503, and the chat stream crashed for an agent with no id. Both tests pass on main, failed on that commit, and pass now.
- **Builder's runs:** ruff and mypy clean; the 62 backend test files that reach the changed code pass, and the touched files also pass with an unwritable data directory; frontend typecheck, lint (raw colour classes down from 1526 to 1501), build and size budgets; Playwright with axe on desktop and phone (agents, my-agents, smoke): 37 passed, 1 skipped by design.

## Checklist

- [x] The tests, lint and typecheck pass locally (`make check`; `cd frontend && npm run typecheck && npm run lint && npm test` for frontend changes).
- [x] A change in behaviour updates its document under `docs/` (and `docs/diagrams/` for an architecture change).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (`NOTICE`, `REUSE.toml`, the data directory's `LICENSES.md`). None is added.
- [x] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which. Claude Code wrote this change; an independent review agent reviewed the diff.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
