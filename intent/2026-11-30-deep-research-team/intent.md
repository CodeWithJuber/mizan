---
title: Deep research team
source: idea
status: draft
date: 2026-11-30
---

# Deep research team

## Problem

The chat's **Deep research** option (composer toggle, `POST /api/modes/deep-research`,
`backend/api/modes.py`) does not research:

- Its workers answer from the model's memory only. `_WORKER_SYSTEM` says "Use only what you
  know from training", and no worker can search or read a page.
- Its check (`_verify_claims`) is word overlap between the answer and the workers' own
  unsourced text, so a confident wrong answer passes it.
- The answer is added to the chat in the browser only (`ChatProvider.tsx`,
  `runDeepResearch`). It is not saved, so it is gone after a reload. It also skips the
  chat's answer checks (Sidq, Isnad, Ahl al-Dhikr) and is not in the person's run record
  (Katib).
- It always plans 2–5 sub-questions, so a simple fact costs as much as a comparison.
- Its budget is its own estimate at a fixed $3 per million tokens
  (`DEEP_RESEARCH_USD_PER_1M_TOKENS`), not the real price.

Sources: the owner's decisions D-0009 (build the research team) and D-0010 (upgrade Deep
research in place, 30 Nov); the reuse check of 30 Nov (`.forge/decisions.md`); the post
the owner shared on parallel research teams (lead splits angles, sub-agents fan out, files
instead of telephone).

## Proposed outcome

With Deep research on, a question is answered by a lead (the person's own agent) and up to
five read-only sub-agents that search and read the web, each on one angle. Each sub-agent's
report reaches the lead whole, by reference. The answer:

- is saved in the chat like any other answer;
- passes the chat's checks (Sidq, Isnad, Ahl al-Dhikr);
- shows its sources;
- is in the person's run record.

Measured by:

- **tests** for effort sizing (1 / 2–4 / up to 5 angles), the angle checks, the end-to-end
  run with fake search results, the route's contract and confirmation, and the composer
  toggle (Playwright, desktop and phone);
- **a before/after comparison** on a fixed set of questions: the share of the answer's
  claims Ahl al-Dhikr finds supported by a source. Old Deep research has no sources, so
  its share is the baseline.

## Affected users and systems

- People who use the Deep research toggle in the chat; callers of
  `POST /api/modes/deep-research`.
- `backend/api/modes.py` (pipeline), `backend/agents/base.py` (the run),
  `backend/api/main.py` (the chat request), `frontend/src/features/chat/ChatProvider.tsx`
  and `Composer.tsx`.
- Cost: sub-agents and their searches are paid model calls under the person's Iqtisad
  limits.
- The Standup shows the sub-agents while they work.

## Constraints

- Owner's decisions: D-0009 (research team first, then the what-if simulator) and D-0010
  (upgrade in place). Keep the toggle, the route, its confirmation (409 without
  `confirmed: true`) and its progress events.
- Sub-agents only read. They use the existing `subtask` tool's `explore` profile (plan
  mode), one level deep, at most `SUBTASK_PARALLEL` (3) at once.
- Outside text is data (Amanah). A run that read an instruction is tainted.
- Every paid call goes through Iqtisad. No new dependency.
- An ordinary chat must still send only `mizan_discover_tools`.
- The constitution (`intent/constitution.md`).

## Open questions

1. In `MIZAN_ORCHESTRATION=mizan` mode the model never controls a tool. Should Deep research
   then refuse, run anyway (the person asked for it), or answer in words only?
2. Keep a per-run cap for Deep research on top of Iqtisad (today `DEEP_RESEARCH_MAX_COST_USD`,
   $0.50), or rely on Iqtisad's daily and monthly limits only?
3. The route's response has `subquestions`, `worker_outputs` and `unsupported_claims`. Keep
   these fields, filled from the new run (angles, reports, Ahl al-Dhikr's unsupported
   claims), or change the response shape (a breaking change)?
4. A question in Hindi or Urdu: should sub-agents search in the question's language, in
   English, or both?
