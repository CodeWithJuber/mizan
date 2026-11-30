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
- **FR-003**: Each angle runs as a read-only sub-agent: the existing `subtask` tool, profile `explore`, so plan mode. Its brief names the angle's objective, asks it to search wide first and then narrow, and asks for a link with every finding. At most 3 run at once (`SUBTASK_PARALLEL`); the others wait. Measured by a run test with fake search results: one `subtask` call per angle, all in plan mode, never more than 3 in flight.
- **FR-004**: Each sub-agent's report is a tool result of the lead's run:
  - recorded by Katib with its Sakk receipt;
  - kept by ref when longer than 4,000 characters (Siyaq);
  - shown on the Standup as a sub-agent while it works.

  Measured by the run's Katib record, which lists one step per angle.
- **FR-005**: The lead writes the answer from the reports, which are given to it as fenced data. The answer passes Sidq, Isnad and Ahl al-Dhikr as any chat answer does, and the links the reports cite are listed under it as sources. A failed angle is named in the answer, and the others still answer. Measured by a run test: `isnad` and `ahl` are in the usage, the sources list holds the reports' links, and one failed angle out of three is named.
- **FR-006**: A sub-agent that read an instruction aimed at the AI taints the lead's run, as `subtask` already does. The answer never repeats what the instruction wanted said (`amanah.scrub`). Measured by a run test with a fake page that carries an instruction.
- **FR-007**: Every model call of the run goes through Iqtisad and counts toward the person's limits: the plan, the sub-agents and the lead. When the budget runs out mid-run, the lead answers with the reports it has, `error_code` is `budget_exhausted` if no answer is possible, and nothing else is spent. The answer's usage shows the run's research tokens and cost. [NEEDS CLARIFICATION: keep a per-run cap for Deep research on top of Iqtisad (today $0.50), or Iqtisad's limits only?] Measured by a run test with a tiny budget.
- **FR-008**: The cost confirmation stays: Deep research runs only when the request says `confirmed: true`. Otherwise the route answers 409, the chat request is refused, and no model is called. Measured by route and chat tests, and Playwright on desktop and phone.
- **FR-009**: `POST /api/modes/deep-research` keeps its request fields and runs the same pipeline as the chat. [NEEDS CLARIFICATION: keep the response fields `subquestions`, `worker_outputs` and `unsupported_claims`, filled from the angles, reports and Ahl al-Dhikr, or change the response shape?] Measured by a route test.
- **FR-010**: An ordinary chat with Deep research off sends the same tools as today: only `mizan_discover_tools` in its first request. Measured by `tests/test_dynamic_tool_catalog.py` plus one assertion with the flag off.
- **FR-011**: Under `MIZAN_ORCHESTRATION=mizan` (the model never controls a tool): [NEEDS CLARIFICATION: refuse Deep research, run it anyway because the person asked, or answer in words only?] Measured by a run test in that mode.
- **FR-012**: A question in Hindi or Urdu (Devanagari, Arabic script or Roman) is answered in the question's language. [NEEDS CLARIFICATION: sub-agents search in the question's language, in English, or one angle in each?] Measured by a run test with a Roman Hindi question.
- **FR-013**: The improvement is measured once, live, on a fixed list of 20 questions (12 English, 8 Hindi/Urdu): the share of the answer's claims that Ahl al-Dhikr finds supported by a source, old Deep research against new. The result goes in `docs/research.md`. [NEEDS CLARIFICATION: approve the spend for this one run, estimated under $5?]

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

<!-- Questions asked and their answers, dated: - 2026-11-30: Q … → A … -->
