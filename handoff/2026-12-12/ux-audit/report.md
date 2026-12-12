# MIZAN agentic chat UX audit (8 Dec 2026)

Walked with Playwright + Chromium at desktop 1280×800 and phone 390×844 against the production build and the e2e mock (delays ×5). Screenshots `shots/`, measurements `results-*.json`, ForgeKit output `harness-map.txt`, `harness-controls.json` in this folder.

Not auditable here: preview URLs (mock has none), steer route (mock has none), long runs (mock runs have 1–2 steps). No claims about Kimi.

## Why it does not feel agentic
1. The work is folded away while it happens: one grey spinner line; steps, todo list and changes only after a click.
2. Every run ends "✓ Worked · N steps" whether done, stopped, failed or needs review.
3. Nobody is told how much MIZAN may do on its own: Full auto is the hidden default; approving a plan quietly raises autonomy; approval cards don't say where a change happens or whether it can be undone.
4. Internal names leak into the main path (Khalifah, Mulhama, Daftar, Isnad sahih/hasan, UNDERSTANDING, quran_search, ForgeKit, MIZAN_REVIEW_RATE).

## Blockers
- **B1 Live progress is one collapsed line.** `RunTimeline.tsx:221` (`useState(false)`), `:274`; todo list inside the fold `:297-318`. Fix: open while live, collapse at end; todo list outside the fold; last 5 steps + Show all.
- **B2 Every ending looks like success; Stop does not say what was done.** End label/check `RunTimeline.tsx:246-250`, `:266`; outcome only in `completion_status` (`types.ts:312`) folded (`responseMetrics.ts:169-183`, `SourcesAndChecks.tsx:336`); stop notice `ChatMessage.tsx:841-850`; extra "No active run was found" box `ChatProvider.tsx:1597`, `chatRecovery.ts:80`, `ChatRunStatus.tsx:34`; empty Details chip `SourcesAndChecks.tsx:191-193`. Fix: outcome-aware end states (Done / Stopped by you / Interrupted / Failed / Needs your review / Incomplete), check icon only for Done; on Stop list finished changes + Rewind (`ChatMessage.tsx:805`); drop the recovery box after a confirmed Stop.

## Major
- **M1 Full auto default never shown.** Mode chip only when not default (`Composer.tsx:182`). Fix: always show the chip; the default itself is a product decision.
- **M2 Waiting for approval looks the same as busy.** Same spinner/shimmer (`RunTimeline.tsx:263-268`); only live region says "Finished" (`:272`). Fix: static icon, aria-live label.
- **M3 Approval card incomplete, choices lopsided.** No project, no undo info, raw JSON under Details; Allow 1 click, Deny 2; no Stop the run; contrast New file badge 3.41:1, Deny 4.43:1 (`RunTimeline.tsx:99-197`, `:143`, `:189`). Fix: headline in words, undo line, Deny one click, Stop the run, "Exact parameters".
- **M4 Raw tool names in status line** ("Using quran_search sabr"; `agentActivity.ts:182-199`, `RunTimeline.tsx:70`). Fix: plain verbs for every built-in, humanised MCP names.
- **M5 Jargon on ordinary screens** (`ChatHeader.tsx:71`, `EmptyState.tsx:60`, `SourcesAndChecks.tsx:147`/`:200`/`:266`, `RunTimeline.tsx:289`, `StatusBar.tsx:169`, Oversight MIZAN_REVIEW_RATE, Agents WAKIL/Majlis/Wisdom). Fix: plain words first, Arabic term as tooltip.
- **M6 A coding request in /chat silently creates a project** (only a Terminal-tab notice, `ChatProvider.tsx:869`; duplicate "todo-app" projects). Fix: "Created project … · Open" line; suffix/warn on duplicates.
- **M7 Runs off screen are invisible** (sidebar spinner only for the open chat, `AppSidebar.tsx:127`; phone project opens on Project tab while the run is in Chat, `ProjectView.tsx:108`, dot only for approvals `:313`). Fix: needs-you/working markers; open on Chat while a run is active.
- **M8 Plan approval silently raises autonomy** (`ChatControls.tsx:63-88`, only in project chats `:68`). Fix: three choices (auto-accept edits / approve each / keep planning), state the mode, show for any Plan answer.

## Minor
- m1 Stop is an unlabelled square (`Composer.tsx:484-487`), no Esc.
- m2 Steering hint hidden on phones, 11px (`Composer.tsx:497`); queued messages only "N waiting", not visible/cancellable (`:454-457`, `ChatProvider.tsx:1611-1630`).
- m3 Text below 12px (`Composer.tsx:497`, `AppSidebar.tsx:120`, `ChatMessage.tsx:793`/`:876`, SourcesAndChecks; 10px `SourcesAndChecks.tsx:368`).
- m4 Contrast failures (light): "Verified · 12 passed" 3.67; Changes badges 3.60; `text-warning` 3.10; `badge-success` 3.19; Agents labels 3.47–3.83; dark diff header 4.18. e2e axe for smoke/coding/code home turns color-contrast off.
- m5 Phone tap targets < 24px (chip remove 20×20, chat-row Options 20×20, preview toggles 20px, icons 22×22, Isnad summary and approval Details 16px).
- m6 Phone project name cut; status bar 97px (11.5% of screen).
- m7 Shimmer and uppercase letter-spaced labels against DESIGN.md (`index.css:844`, `RunTimeline.tsx:268`, `:289`).
- Advisory: model/token/cost text under every answer; free-text model id for normal users; duplicate chat titles; finished coding sessions all "Idle".

## Works well
Interrupted-run banner with "Continue the run"; the steer menu; Rewind checkpoints and per-hunk Accept/Reject; removable "Always" chips; no horizontal overflow.

## ForgeKit harness checks (developer setup, mapped to MIZAN)
`forge harness controls`: 6 gaps, 1 ok; `forge harness map`: 8 parts missing; `forge harness ux`: no runs.
Approval gate → M1/M3; confidence routing → Isnad folded; sampled review → env-var name shown; escalation → not on the live card; audit replay → run record link two clicks deep (`SourcesAndChecks.tsx:343`); kill switch → only in Settings → Oversight; streamed events → folded (B1). No agent UX metrics (time to approve, stop rate).

Suggested order: B1 + M2, B2, M1 + M8, M3, M4 + M5, minor.
