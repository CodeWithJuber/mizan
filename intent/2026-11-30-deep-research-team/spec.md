# Spec: Deep research team

## Requirements

- **FR-001**: With Deep research on, a request runs as one chat turn of the person's own agent (the chat's agent, else their default agent). The question and the answer are saved in the chat: after the run, `GET /api/chat/{id}` lists both. Measured by an API test.
- **FR-002**: MIZAN sizes the work before any search. The cheapest ready model (Lisan task `research_plan`, chosen by Wazn) proposes an effort class and its angles; MIZAN checks the proposal in code:
  - `fact`: exactly 1 angle;
  - `compare`: 2–4 angles;
  - `deep`: 3–5 angles;
  - extra angles are cut to the limit, near-duplicates are dropped (content-word Jaccard ≥ 0.6), and an empty or overlong brief is refused;
  - a plan that cannot be parsed becomes one angle, the question itself.

  Measured by unit tests of the check, one case per rule.
- **FR-003**: Each angle runs as a read-only sub-agent: the existing `subtask` tool, profile `explore`, so plan mode. At most 3 run at once (`SUBTASK_PARALLEL`); the others wait. Each brief has four parts:
  - **the objective:** search wide first, then narrow;
  - **the output format:** one finding per line (the claim, its link, the sentence quoted from the page, the page's date), then a list of what was not found;
  - **the sources:** the web search and web read tools, primary sources first (the official docs, the paper, the standard, the repository), pages written to rank last;
  - **what is out of bounds:** the other angles' objectives, and any action.

  An angle that finds no new source in 3 searches in a row reports what it tried and stops.

  Measured by a unit test of `brief()` (every part present for every angle) and a run test with fake search results: one `subtask` call per angle, all in plan mode, never more than 3 in flight, and an angle whose searches all come back empty stops after 3.
- **FR-004**: Each sub-agent's report is a tool result of the lead's run:
  - recorded by Katib with its Sakk receipt;
  - kept by ref when longer than 4,000 characters (Siyaq);
  - shown on the Standup as a sub-agent while it works.

  Measured by the run's Katib record, which lists one step per angle.
- **FR-005**: The lead writes the answer from the reports, which are given to it as fenced data. The answer passes Sidq, Isnad and Ahl al-Dhikr as any chat answer does, and the links the reports cite are listed under it as sources. A failed angle is named in the answer, and the others still answer. Measured by a run test: `isnad` and `ahl` are in the usage, the sources list holds the reports' links, and one failed angle out of three is named.
- **FR-006**: A sub-agent that read an instruction aimed at the AI taints the lead's run, as `subtask` already does. The answer never repeats what the instruction wanted said (`amanah.scrub`). Measured by a run test with a fake page that carries an instruction.
- **FR-007**: Every model call of the run goes through Iqtisad and counts toward the person's limits: the plan, the sub-agents and the lead. When the budget runs out mid-run, the lead answers with the reports it has, `error_code` is `budget_exhausted` if no answer is possible, and nothing else is spent. The answer's usage shows the run's research tokens and cost. One Deep research run also has its own cap, `DEEP_RESEARCH_MAX_COST_USD` (default $0.50, an admin setting), counted from Iqtisad's settled costs and registered in the admin settings (`backend/runtime_settings.py`), replacing the old flat-price `DEEP_RESEARCH_MAX_TOKENS` and `DEEP_RESEARCH_USD_PER_1M_TOKENS`: once the run reaches it, no further sub-agent starts and the lead answers from the reports it has. Measured by run tests with a tiny Iqtisad budget and with a tiny run cap.
- **FR-008**: The cost confirmation stays: Deep research runs only when the request says `confirmed: true`. Otherwise the route answers 409, the chat request is refused, and no model is called. Measured by route and chat tests, and Playwright on desktop and phone.
- **FR-009**: `POST /api/modes/deep-research` keeps its request fields and runs the same pipeline as the chat. Its response keeps every field it has today: `subquestions` holds the angles, `worker_outputs` the reports, and `unsupported_claims` the claims Ahl al-Dhikr found no source for. It adds `chat_id` and `sources`. The old request fields keep a meaning:
  - `max_subquestions` caps the number of angles, below the effort class's own limit;
  - `model` is the lead's model, while the plan and the sub-agents keep Wazn's choice;
  - `session_id` names the caller's own chat to save the run in (404 when it is not theirs); without it, a new chat is made.

  When every angle fails, the lead is not called: the answer names each angle's failure and `error_code` is `research_failed`. A budget stop now answers 200 with what the run has, where the old route answered 402; `docs/research.md` says so for API callers. The old progress code (`emit_progress`, `set_progress_sink`, ChatProvider's `mode_progress` case) is removed, because nothing ever sent those events (`modes-audit.md`).

  Measured by route tests on the response shape, on `max_subquestions` capping the angles, on a `session_id` that is not the caller's (404), and on three failed angles (no lead call, `research_failed`).
- **FR-010**: An ordinary chat with Deep research off sends the same tools as today: only `mizan_discover_tools` in its first request. Measured by `tests/test_dynamic_tool_catalog.py` plus one assertion with the flag off.
- **FR-011**: Under `MIZAN_ORCHESTRATION=mizan` (the model never controls a tool), a confirmed Deep research request still runs: the person's request is the consent to model-chosen searches. The sub-agents stay read-only, and every other request keeps mizan mode. Measured by a run test in that mode.
- **FR-012**: A question in Hindi or Urdu (Devanagari, Arabic script or Roman) is answered in the question's language. Every angle searches in English, and one angle also searches in the question's own language (its brief says so). Measured by a run test with a Roman Hindi question: the answer is in Roman Hindi, and one brief asks for a search in Hindi.
- **FR-013**: The improvement is measured once, live, on a fixed list of 20 questions (12 English, 8 Hindi/Urdu): the share of the answer's claims that Ahl al-Dhikr finds supported by a source, old Deep research against new. The result goes in `docs/research.md`. The run is stopped at $5 by Iqtisad (owner approved, 30 Nov).
- **FR-014**: A link counts as a source only if the sub-agent that cites it opened it in its own run: a web read, fetch or search result of that run. A sub-agent's run reports the links its tools opened (`opened`), so this check needs no model. A cited link it never opened is dropped from the sources and counted in `usage.research.unopened`. Measured by a run test where a fake sub-agent cites one link it opened and one it did not.
- **FR-015**: While research runs, the person sees one step per angle in the run timeline, each marked working, done or failed. Every refusal names its next step:
  - unconfirmed: confirm the cost in the Deep research option;
  - run cap reached: which angles did not run, and the setting that raises the cap;
  - spending limit reached: Settings → Spending.

  Measured by API tests on the messages and Playwright on desktop and phone.
- **FR-016**: Every step a sub-agent takes is recorded in the lead's run record (Katib) with its sub-agent's label, the angle id, and the replay groups steps under their sub-agent. Today a sub-agent's tool calls do land in the lead's record (they share its context), but unlabelled: three running in parallel interleave. Measured by a run test with three parallel sub-agents (every step carries its angle id) and a replay test (steps grouped per sub-agent).

## Design

```text
chat request {content, research: true, confirmed: true}         (or POST /api/modes/deep-research)
  _chat_turn → agent.execute(task, context.research = True)
    research.plan(question)        Lisan "research_plan" (Wazn: cheapest ready model)
    research.check(plan)           effort limits, dedupe, fallback        → angles
    for each angle, 3 at a time:   _execute_tool_safe("subtask", {prompt: brief(angle), profile: "explore"})
                                   → report (kept by ref if long; Katib + Sakk; Standup)
    lead: the normal answer path, the reports as one fenced [RESEARCH REPORTS] block
    → Sidq · Isnad · Ahl al-Dhikr → saved in the chat, sources under the answer
```

- New: `backend/agents/research.py` holds the plan prompt, the effort limits, the check, the brief and the sources list. Its logic is pure; one async function drives the run.
- `backend/agents/base.py`: when `context.research` is set, `execute` runs the research step before the answer path.
- `backend/api/main.py`: `StreamChatMessage.research` and `research_confirmed`, passed into the context.
- `backend/api/modes.py`: the route calls the same pipeline. The old workers, the overlap check and its own token estimate are removed.
- `frontend/src/features/chat/ChatProvider.tsx` and `Composer.tsx`: the toggle sends the normal chat stream with `research: true`, so the run streams, is saved, and shows its steps in the run timeline.
- Docs: `docs/research.md` (new); `CLAUDE.md` key files; `docs/api-reference.md` regenerated.

## Areas of concern

- **Cost.** Up to 5 sub-agents of up to 25 steps each. Iqtisad bounds every call; the confirmation and the effort cap keep a fact question to one sub-agent; usage shows the spend.
- **Injection from pages.** Sub-agents read the open web. Amanah fences their results, a finding taints the lead's run, and sub-agents can only read. A test with an injected page covers it (FR-006).
- **Time.** Sub-agents run 3 at a time under the chat's run clock. A sub-agent cut off by the clock is a failed angle, which the answer names (FR-005).
- **`mizan` orchestration mode.** It conflicts with model-chosen searches; the owner decides (FR-011).
- **Partial failure.** One failed sub-agent never fails the run (FR-005).
- **Steering.** Words sent while research runs join the lead's run as today, and are not passed to sub-agents.
- **API callers.** The route's request stays the same; only the response may change (FR-009).

## Clarifications

- 2026-11-30: Q: keep a per-run cap on top of Iqtisad? → A: yes, `DEEP_RESEARCH_MAX_COST_USD`, default $0.50 (owner).
- 2026-11-30: Q: response shape of `POST /api/modes/deep-research`? → A: keep every field and add `chat_id` and `sources`. Settled by the repository's rule to keep public contracts stable (`AGENTS.md`); not asked.
- 2026-11-30: Q: what happens in `MIZAN_ORCHESTRATION=mizan`? → A: run it; the confirmed request is the consent (owner).
- 2026-11-30: Q: search language for Hindi and Urdu questions? → A: English, plus one angle in the question's language (owner).
- 2026-11-30: Q: approve one live measurement run? → A: yes, stopped at $5 (owner).
- 2026-11-30: FR-014 and FR-015 added from the build method (step 4, ground sub-agents' claims; step 2, ease for the user). They await the owner's approval with the plan.
- 2026-11-30: Q (agent-controls audit, gap G3): label sub-agent steps in the run record? → A: yes, as FR-016 (owner; decision D-0012).
- 2026-11-30: FR-003's brief widened from the research method (brief each angle fully: objective, output format, sources, what is out of bounds; primary sources first; drop a lead that keeps finding nothing). The stop after 3 empty searches is a proposed default. It awaits the owner's approval with the plan.
- 2026-11-30 (build): the lead answers in words with no tools, so it cannot call `read_result`; each angle's report (at most 8,000 characters, `subtask`'s own cap) therefore reaches it whole inside the fenced block, instead of by reference as FR-004 said. Katib still records every report. Recorded as a build decision; the owner may ask for the by-reference form.
- 2026-11-30: the audit of the old pipeline (`modes-audit.md`) found six gaps; FR-009 and FR-007 now settle them as proposed defaults (the old request fields' meaning, all angles failing, 200 instead of 402 on a budget stop, the dead progress code, the admin setting's file). They await the owner's approval with the plan.
