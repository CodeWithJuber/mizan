# Deep research

Deep research answers a question by splitting it into angles, sending one read-only
sub-agent to research each angle, and having your own agent write the answer from
their reports. It runs as one turn of your chat, so the question, the steps and the
answer are saved there like any other message.

Turn it on with the **Deep research** option in the composer and confirm its cost. An
unconfirmed request is refused before anything is saved or any model is called.

The intent, spec and plan are in `intent/2026-11-30-deep-research-team/`. The code is
`backend/agents/research.py`, which `BaseAgent.execute` calls when a chat turn carries
`research`.

To ask the same few questions of many items ("the founders and funding of these 40
companies") and get a table back, use [Wide research](wide-research.md) instead. It
uses the same read-only helpers, labels and opened-link check, one helper per item,
and runs on the task queue.

## What happens in one run

```text
chat request {content, research: true, research_confirmed: true}
  _chat_turn -> agent.execute(question, context.research)
    research.plan      Lisan task research_plan (Wazn: the cheapest ready model)
    research.check     effort class and its limits, in code      -> angles
    each angle, at most MIZAN_SUBAGENTS_MAX (default 3) at once, until the run's cost cap:
      _execute_tool_safe("subtask", {brief, profile: explore})    read-only sub-agent
      -> one "Research <objective>" step in the run timeline (working, done or failed)
    the lead: the reports as one fenced block, answered in words with no tools
    -> Sidq, Isnad and Ahl al-Dhikr, as for any answer -> saved, sources listed under it
```

## Sizing the work

The planner proposes an effort class and its angles, and MIZAN holds the proposal to the
class in code:

| Effort | Angles |
|---|---|
| `fact` | exactly 1 |
| `compare` | at most 4 (never padded up to 2) |
| `deep` | at most 5 (never padded up to 3) |

- **Limits:**
  - extra angles are cut;
  - two angles that share 60% or more of their content words count as one;
  - an empty objective, or one over 1,000 characters, is dropped.
- **Fallback:** a plan that cannot be read becomes one angle, the question itself.
- **The route's cap:** `max_subquestions` lowers the limit further.

## What each sub-agent is told

Every brief has the four parts the research method asks for:
- **The objective:** search wide with short queries first, then narrow.
- **The output format:** one finding per line, giving the claim, its link, the sentence quoted from the page and the page's date. Then what it looked for and did not find.
- **The sources:** primary first (official documentation, the paper, the standard, the repository); pages written to rank last.
- **What is out of bounds:** the other angles' objectives, and any action (it only reads).

Two more rules apply:
- **Stopping:** after 3 searches in a row with no new source, it stops and reports what it tried. MIZAN enforces this: the angle's next `web_search` is refused, and the refusal tells it to report.
- **Language:** every angle searches in English. When the question is in Hindi, Urdu or Arabic (Devanagari, Urdu script or Roman), the first angle also searches in that language, and the lead answers in it.

## What the answer can cite

A link counts as a source only if the sub-agent that cites it fetched it in its own run:
a page it read with `web_browse`, `http_get` or a fetch tool. A link a `web_search` only
listed was never read, so it is not a source (it counts only for the stop rule above).

`_execute_tool_safe` notes these links as the tools run, so the check needs no model:
- a fetch that answered 404 or worse opened nothing;
- links are compared in one normal form: host lower-cased, no fragment, no trailing slash;
- the text each fetch gave is kept beside its link (`research.Opened.pages`), which Wide
  research checks every quoted sentence against.

A cited link the sub-agent never fetched is dropped, and the answer's `research.unopened`
counts it. Until 11 December 2026 a link a search listed counted as opened, so a source
could be listed without its page ever being read; Wide research's first review found the
hole (`tests/test_research.py::test_a_link_a_search_only_listed_is_not_a_source`).

The lead sees the reports as one block. Each report is neutralised and fenced by Amanah,
so an instruction a page planted in a report taints the run, and the answer never
repeats what it wanted said. Each report reaches the lead whole, up to 8,000 characters
(`subtask`'s own cap), with its `{"summary", "findings"}` block. The lead answers in
words with no tools, so it cannot read a report by reference.

## Costs and limits

- **Spending limits:** every model call goes through Iqtisad: the plan, the sub-agents and the lead. Your daily and monthly limits apply.
- **Angles at once:** `MIZAN_SUBAGENTS_MAX` (an admin setting under Chat limits, 1–8, default 3), read when the run starts. The angles take their slots from the run's one pool of sub-agents, the same one `subtask` and `delegate_task` use (`docs/agentic-coding.md`, Sub-agents and hooks).
- **The run's own cap:** `DEEP_RESEARCH_MAX_COST_USD` (an admin setting, default $0.50) is counted from Iqtisad's settled cost of the plan and the sub-agents. Once a run reaches it, no further sub-agent starts. Sub-agents already running (up to `MIZAN_SUBAGENTS_MAX`, default 3) still finish, so a run can end above the cap by what they spent. The lead answers from the reports it has, and the answer says which angles did not run and why (`research.stopped: "run_cap"`).
- **If every angle fails:** the lead is not called. The run ends with `error_code: research_failed`, and the message names each angle by its objective.
- **Spending limit reached:**
  - before the run could start, it ends with `error_code: budget_exhausted` (see Settings → Spending);
  - during the run, no further angle starts and the lead answers from what it has (`research.stopped: "budget"`). If nothing came back, the run ends with `budget_exhausted`.
- **Why an angle failed:** shown in fixed words (out of time, the spending limit, could not finish). The raw error goes to the server log only. Known limit: an angle that did not finish is logged with the first 300 characters of its result (`[RESEARCH] … did not finish`), which may hold a page's words; Wide research logs only its row's number, status and error code.

## The answer's `research` object

It is in the answer's usage and saved with the message. "Sources and checks" under the
answer shows it.

```json
{"angles": [{"id": "angle-1", "objective": "…", "status": "done|failed|not_run", "error": "…", "report": "…"}],
 "sources": [{"url": "https://…", "title": null, "angle": "angle-1"}],
 "unopened": 0, "tokens": 0, "cost_usd": 0.0, "stopped": null}
```

`tokens` and `cost_usd` are the plan's and the sub-agents' spend. The lead's own spend is
in the usual usage fields.

## The run record

Katib records each sub-agent's tool steps in your run record with `by: "angle-N"` and
`by_label: "<objective>"`, so sub-agents running at once read apart. The replay
groups the steps under each sub-agent. The Standup shows a running sub-agent as working.

## `mizan` orchestration mode

Under `MIZAN_ORCHESTRATION=mizan` the model never controls a tool. A confirmed Deep
research request still runs: your request is the consent to model-chosen searches. Each
angle's sub-agent runs model-driven (`llm`), in every mode, and only reads (plan mode).
The lead answers in words, and every other request keeps its mode.

## The API

- **Who can start it:** only the confirmed chat turn, by a flag the server sets (`research.requested`). A caller's context (for example `POST /api/tasks`) cannot start research or hand the lead reports: `execute` drops those keys.
- **`POST /api/chat/stream`:**
  - `research: true` and `research_confirmed: true` turn it on;
  - `research_max_angles` (1–5) caps the angles;
  - without the confirmation the request is refused with 409 `research_unconfirmed`, before anything is saved.
- **`POST /api/modes/deep-research`:**
  - its request fields are unchanged: `query`, `session_id`, `confirmed`, `max_subquestions`, `model`;
  - it runs the same chat turn:
    - `session_id` names your own chat (404 if it is not yours);
    - without one, a new chat is made;
    - `model` is the lead's model;
  - its response keeps `run_id`, `query`, `answer`, `subquestions` (the angles), `worker_outputs` (the reports), `unsupported_claims` (claims Isnad, using the reports as evidence, graded da'if or mawdu'), `tokens_used` and `cost_usd`, and adds `chat_id` and `sources`.
- **Changed for API callers:**
  - **Budget stops:** a budget stop during a run now answers 200 with what the run has. The old route answered 402. A spending limit reached before the run starts still answers 402.
  - **Every angle failed:** answers 502 with `research_failed`.
  - **Removed:** the old `mode_progress` WebSocket events, which were never sent, and the settings `DEEP_RESEARCH_MAX_TOKENS` and `DEEP_RESEARCH_USD_PER_1M_TOKENS`.

## How it was checked

- `tests/test_research.py` covers the effort limits, every brief part, the run cap, opened-link sources, failed angles, an injected report, Katib's labels, the lead's fenced block and the no-lead-call failure.
- `tests/test_chat_upgrade_modes.py` covers the refusal before any model call, the answer saved in the chat, the route's response fields, a chat that is not yours, and every angle failing.
- `frontend/e2e/research.spec.ts` covers the option, the refusal and the steps, on desktop and phone.

## Measured: old against new

`scripts/research_eval.py` compares the two on 20 fixed questions (12 English, 8
Hindi/Urdu):
- **Metric:** the share of each answer's claims that Ahl al-Dhikr finds supported by a source.
- **Old arm:** the old pipeline, loaded from git at `--old-ref`.
- **Stop rule:** the whole run stops at $5 of settled cost (the owner's approval of 30 Nov 2026).

**Status:** not run yet. It needs a model provider key (`ANTHROPIC_API_KEY` or
`OPENROUTER_API_KEY`) and network access to the sources, and the development runner has
neither. `--dry-run` checks the plumbing without a model.
