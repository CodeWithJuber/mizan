---
title: Coding agent workspace
source: idea
status: accepted
date: 2026-11-30
---

# Coding agent workspace

## Problem

The owner, 30 Nov 2026: "In Dashboard no Coding Agentic Ui Where i can do code like Claude
Code/kimi Code/deepseek harness/codex cursor". The request is to collect those tools'
features and pain points, fix the pains by design, and build a fully configurable coding UI
that uses ForgeKit's tools and MIZAN's own orchestration.

What `/code` is today (`frontend/src/pages/code/`, `frontend/src/features/code/`; screenshots
from `e2e/screens.spec.ts`, 30 Nov):
- `/code` is a project list: a name field, Create, Open.
- `/code/<id>` is one chat beside four tabs: Preview, Code, Changes (per-hunk accept/reject)
  and Terminal. The project opens its newest chat and has no list of its sessions.
- The composer has a model override, the permission mode, deep research and steering, all
  hidden under "+".

What the backend has with no screen:
- per-project rules (allow/ask/deny by tool + glob) and protected paths
  (`PATCH /api/workspaces/{id}`; 0 frontend references);
- the context window and compaction (Siyaq), which the chat never shows;
- each run's spend (Iqtisad), shown only per answer;
- the plan and task list (the `todo_write` tool), sub-agents, the Forge verify verdict per tree, and
  Katib replay, each on a different page or not shown at all.

The features and pain points of Claude Code, Kimi Code, the DeepSeek harness, Codex and
Cursor are researched in `research.md` beside this file.

## Proposed outcome

`/code` is a coding-agent workspace a person can use instead of a terminal agent.
- One screen: start a task on a project, watch it, steer it, review its diff, verify it
  and ship it (PR).
- Every setting a terminal agent keeps in files is editable here, per project:
  - memory and instructions;
  - rules and protected paths;
  - model and effort;
  - the permission mode;
  - connectors and skills;
  - the budget.
- The ranked pain points in `research.md` each have a requirement in `spec.md` that
  fixes them by design.

Measured by:
- each requirement's test and Playwright spec, on desktop and phone;
- a feature table in `research.md` with MIZAN's column filled in, where every "yes" is
  backed by a test;
- the owner's review of screenshots.

## Affected users and systems

- Every MIZAN user with a project.
- Admins, through each project's rules and the server sandbox.
- Frontend: `/code` routes, the chat composer and header.
- Backend: `api/coding_workspace.py`, `workspace/`, `agents/base.py` (session status and
  usage events), `api/main.py` (routes only where none exist).

## Constraints

- MIZAN directs, the model speaks: the Tadbir orchestration, approvals, Hudud, Wara', Satr,
  protected paths, Sidq and Sakk receipts stay in force. No UI path bypasses a gate.
- DESIGN.md: one gold primary action per view; token colours only (the colour ratchet only
  goes down); heavy parts load on demand inside the size budget; WCAG AA; desktop and
  phone.
- One uvicorn worker (approvals are in-process futures).
- No new dependency without the owner's approval and a `forge vet`.
- AGPL-3.0: no code copied from closed tools. Ideas, not code.

## Decisions (the owner, 1 Dec 2026)

- **Scope:** all five phases, in order. Each phase is its own PR:
  1. coding home and live status;
  2. full project settings;
  3. "done" you can trust and context you can see;
  4. review and rewind;
  5. parallel sessions.
- **Parallel sessions:** each session gets its own copy of the project, forked from a checkpoint. Its changes return through the Changes review, with per-file conflicts shown, and nothing merges unreviewed.
- **The two plugins:** repo level only for now. Enable mizan-mind and frontier-weaver for Claude Code sessions in this repository, and bundle both skills inside MIZAN for its own agents. Runners and ForgeKit are not changed.

## Open questions

none
