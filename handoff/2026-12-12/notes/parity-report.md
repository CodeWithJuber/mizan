# MIZAN feature parity: Manus and Perplexity

Drafted 2026-12-11. Read-only: no repository was edited, built or tested. MIZAN on main is `origin/main` at `ee3ace8` (fetched into `/home/user/wt/mizan-agentux`). Pending work was read from each branch's own worktree. Competitor facts come from the two research inventories and carry their sources and dates in the appendix.

## How to read the table
- **MIZAN on main** says where the feature lives (file or doc) and says "no" plainly when it is absent.
- **MIZAN pending (branch)** names the unmerged branch: P phone, C and C2 first hour, I Wide Research, J finished files, M browser extension, N computer use, Q your own context, composed-address rule. `-` means that branch adds nothing here.
- **Gap** is what is left if every pending branch merges as built: `none`, `partial` or `missing`. A `-` in a competitor column means that checklist does not list the feature; it does not prove the competitor lacks it.
- Numbers in the first column match the source appendix.

Totals: 68 rows. none 26, partial 26, missing 16.

## 1. Feature parity table

| # | Feature | Manus | Perplexity | MIZAN on main | MIZAN pending (branch) | Gap |
|---|---|---|---|---|---|---|
| 1 | Cited web answers (search) | not on checklist | yes: cited answers, Pro Search | yes: `web_search`/`web_browse` tools (docs/agentic-coding.md); the search recipe answers only from numbered results and MIZAN adds the source list (docs/tadbir.md); claims checked by Ahl al-Dhikr (docs/ahl-dhikr.md) | - | none |
| 2 | Deep research report | not on checklist | yes: multi-step report, PDF/DOCX export, now a Computer skill | yes: `backend/agents/research.py`, docs/research.md: confirm first, up to 3 angles at once, $0.50 default cost cap, a cited link counts only if a helper opened it | J: Writing docs as Word/PDF (docs/files.md) | none |
| 3 | Wide research (one helper per item into a table) | yes: hundreds of parallel agents, tested to 250 items, table/report output | - | no | I (`mizan-wide`): `backend/wide/`, up to 100 items, 4 helpers at once (1 to 8), table card, CSV, $2 run cap, estimate before Start | partial |
| 4 | Several tasks at once (parallel tasks) | yes: Pro 20 concurrent, Free 1 | - | yes: runs never queue behind each other (`_run_copy`, CLAUDE.md); Tasks home groups needs-you/working/done (docs/tasks-and-files.md); automation run slots (docs/automation.md) | I adds queued Wide runs (one per person by default) | none |
| 5 | Lead agent coordinating sub-agents (Multiagent) | - | yes: lead agent coordinates up to 16 agents on different models (2026-11-24) | partial: Majlis hands each part to the best agent (docs/tadbir.md); Deep research sub-agents default 3 (`MIZAN_SUBAGENTS_MAX`) | I: helpers per table row | partial |
| 6 | Branch (fork a task) | yes (title-only source) | - | no | no | missing |
| 7 | Model choice and automatic routing | tiers Lite/standard/Max (press only), Lite only on Free | yes: Best (auto) plus several vendors by plan | yes: providers Anthropic, OpenAI, OpenRouter, xAI, Meta, Ollama; per-chat picker `GET /api/models` (CLAUDE.md, connectors line); per-agent model; cheapest-ready Lisan model (Wazn) | - | none |
| 8 | Bring your own model key | yes: Manus Flex (many vendors) | - | partial: keys are the server's (admin settings, vault); a person's own key per account not found in the docs I read | - | missing |
| 9 | Several models answer, agreement shown (Model Council) | - | yes (2026-11-17) | partial: blind Compare of 2 to 4 models with Judge + merge (docs/compare.md), but under Settings -> Developer, not an everyday answer mode; Shura council agents (`agents/shura_council.py`) | - | partial |
| 10 | Effort levels | - | yes: Light to Multiagent on Computer (2026-09-17) | partial: per-agent `effort` low..max (docs/personal-agents.md), `MIZAN_CHAT_EFFORT`; Deep research picks an effort class itself; no per-message selector found | - | partial |
| 11 | Cloud sandbox agent (own machine per task) | yes: Ubuntu VM per task | yes: Computer, cloud agent with sandbox | yes: per-project hardened containers, egress allowlist proxy, terminal, previews; non-admin tools run in their own sandbox (CLAUDE.md, server sandbox sessions; docs/runner-setup.md) | - | none |
| 12 | Hosted browser, person takes over for CAPTCHA/MFA | yes: Cloud Browser | - | partial: Shahid, a one-shot container browser, public web, changes held for Allow (docs/shahid.md); no sign-in and no hand-over to the person found | M covers the signed-in case in the person's own browser | partial |
| 13 | Operate your own signed-in browser (extension) | yes: Chrome/Edge extension, per-session permission | yes: Chromium extension, per-site permissions, Take control | no | M (`mizan-browser`): `my_browser` tool, extension for Chromium family, Firefox, Safari, sites you allow, working bar with Stop (docs/my-browser.md) | none |
| 14 | AI-native browser with side-panel assistant (Comet) | - | yes: Mac, Windows, iOS, Android; @tab context, parallel errands | no | M is an extension with popup and working bar; no side-panel assistant seen | missing |
| 15 | Use the person's desktop apps (computer use) | yes: macOS (Apple Silicon) and Windows, per-app consent | - | no (chat permission modes `auto_edits`/`ask`/`plan`/`auto` apply to tools, CLAUDE.md) | N (`mizan-computer`): `my_computer`, checked per app, never types in a password field, Stop shortcut; Linux X11 only today, macOS and Windows pair but have no input layer yet (docs/my-computer.md) | partial |
| 16 | Drive the desktop from a phone (Remote Control) | yes: iOS/Android with device authorization | - | no | no | missing |
| 17 | Always-on cloud computer | yes: purchasable (2.0, 2026-09-28) | - | no: sessions are per project; nothing always-on found | no | missing |
| 18 | Connector catalog with OAuth sign-in | yes: 416 connectors (13 app, 369 MCP, 34 API key) | yes: about 16 named (Gmail, Calendar, Drive, Notion, Slack, GitHub, Linear, ...) | partial: 22 presets plus registry search; OAuth by dynamic registration, client metadata or a client the person makes (docs/connectors.md, checked 2026-12-11); Microsoft 365 and Outlook left out | - | partial |
| 19 | Custom MCP server | yes: HTTPS URL + key | partial: local MCP on Mac; consumer remote MCP unconfirmed | yes: HTTP, SSE, stdio; pinned tools; per-tool allow/ask/never (docs/connectors.md) | - | none |
| 20 | Any HTTP API as a connector (OpenAPI) | not found as a feature | - | yes: transport `openapi`, 3.0/3.1, bounded reader (CLAUDE.md, connectors line) | - | none |
| 21 | Per-chat connector switch | not found | - | yes: plug beside the composer, `PUT /api/chat/{id}/connectors` | - | none |
| 22 | Organisation control of connectors by role | partial: team admin | yes: role-based, org enable/disable (2026-10-19) | partial: admin settings and roles (docs/admin-settings.md); per-person tool policy; no org-wide per-role connector matrix found | - | partial |
| 23 | Public API | yes: REST for tasks and files | yes: Agent API with connectors, MCP, approvals | yes: API key or token, `POST /api/chat/stream` SSE, `mizan run`, AG-UI 1.0, OpenAPI document and route reference (docs/api-testing.md, docs/agui.md, docs/openapi.json) | - | none |
| 24 | Zapier and GitHub integration | yes: listed in docs | partial: GitHub connector | yes: Zapier and GitHub presets; GitHub pull requests from a project (docs/coding-workspaces.md#github); signed GitHub webhooks (docs/automation.md) | - | none |
| 25 | Email: send tasks by mail, mail assistant | yes: Mail Manus, approved senders | partial: via Gmail/Outlook connectors, no standalone product found | yes: MIZAN's own mailbox answers linked senders only (DMARC pass), never allows held actions by mail (docs/bab.md); Inbox reads up to 3 accounts read-only, triages, drafts, sends only on a click (docs/inbox.md) | - | partial |
| 26 | Calendar read and edit | - | yes: Gmail and primary Calendar, edit events | partial: ICS and CalDAV sources read-only; writes go to MIZAN's own calendar and ask first (docs/calendar.md); Google Calendar preset needs a client the person makes | - | partial |
| 27 | Schedules and event triggers | yes: Free 2, Pro 20; GitHub/Shopify/webhook/mail triggers | yes: recurring runs >= 15 min plus event triggers | yes: scheduled jobs per person, signed webhook triggers incl. GitHub signature, watchers for a page change (docs/automation.md, docs/muraqabah.md); chat creates watchers | - | none |
| 28 | Notifications | - | yes: in-app, push, web push, email; quiet when nothing new | partial: Web Push (VAPID), Telegram, Slack, WhatsApp; watchers sent only when useful, evening digest, notices held during prayer (docs/muraqabah.md, docs/bab.md); no notice email found | C2: Web Push when a run ends unwatched (docs/help.md) | partial |
| 29 | Slack | yes: @manus in a thread | yes: Teammates tagged in Slack | yes: Socket Mode, a chat per thread, approvals as cards only the writer answers (docs/bab.md) | - | none |
| 30 | Telegram | yes: all plans (2026-02-16) | - | yes: Bab Telegram, long polling, voice notes heard by Sama' (docs/bab.md, docs/sama.md) | - | none |
| 31 | WhatsApp / LINE / Messenger | not found as launched (PRESS ONLY) | - | partial: WhatsApp Cloud API; assistant mode only where Meta must admit assistants (EEA, Brazil, Turkiye), else notices only; no LINE or Messenger (docs/bab.md) | - | partial |
| 32 | Persistent role agents (Teammates) | - | yes: own computer, approvals, schedules; Max and Enterprise (2026-12-07) | partial: personal agents with persona, tools, connectors, starter prompts, per-agent default and watchers (docs/personal-agents.md); no own machine per agent | Q: agent edit history and restore (backend committed, UI in progress) | partial |
| 33 | Teammates inside Slack/GitHub/Linear, proactive | - | yes (undated) | partial: a named agent per Slack/Telegram app (`PUT /api/bab/agents/{channel}`); watchers act on their own; Linear and GitHub are connectors, not tagged teammates | - | partial |
| 34 | Skills (SKILL.md) | yes: upload, GitHub, library, Build with Manus | - | yes: loader project > user > bundled, GitHub/zip installer, bundled library (docs/agent-skills.md) | - | none |
| 35 | Record a finished task as a skill | not found | - | yes: Save as skill from a recorded run, draft reviewed before it loads (docs/skill-recorder.md) | - | none |
| 36 | Skills that improve themselves | - | yes: Brain skills, eligible US Max, can be off (2026-11-24) | yes: `learn_skills` agent setting writes SKILL.md; verified programs kept (Hifz) and repair lessons (Tajriba) under the person's consent (docs/automatic-learning.md, docs/consent.md) | - | none |
| 37 | Team skill library | announced as coming | - | no: agents can be shared (administrators' are shared by default) but there is no team skill library (docs/personal-agents.md) | no | missing |
| 38 | Projects: instructions + knowledge files | yes: master instruction and knowledge base, all plans | yes: 10,000 files / 5 GB, 8,000-char instructions, 5 contributors | partial: coding projects with defaults and protected paths (docs/coding-workspaces.md); admin-side knowledge ingest (`/api/knowledge/*`); agent persona | Q (`mizan-context`): My knowledge files by scope (me/agent/project), custom instructions, saved prompts, agent history; backend committed, frontend uncommitted, no docs yet | partial |
| 39 | Memory across chats, viewable and deletable | not found officially | yes: Brain memory, daily, viewable | yes: Dhikr recall, Daftar ledger (view, edit, forget, export, import), decisions log ('Azm) (docs/daftar.md, docs/azm.md) | - | none |
| 40 | Shared live workspace (Collab) | yes | partial: Projects with 5 contributors | no: share links are read-only snapshots; escalation hands one case to an administrator (docs/sharing.md, docs/oversight.md) | no | missing |
| 41 | Share link | yes: public and team | yes: private or anyone-with-link | yes: snapshot of a chat, answer or file at `/s/<code>`, expiry, revoke, no account (docs/sharing.md) | - | none |
| 42 | Export an answer as PDF / Word / Markdown | partial: PDF reports; Word unconfirmed | yes: PDF, Markdown, DOCX | partial: Writing export as Markdown or HTML, Save as document, Daftar export (docs/writing.md) | J: a Writing document as Word or PDF, quotes checked | partial |
| 43 | Slide decks | yes: pptx, PDF, web, notes, template import | yes: PPTX | no | J (`mizan-files`): `make_slides`, .pptx, native charts, speaker notes, scripture from source only; template import, PDF and web export not seen | partial |
| 44 | Spreadsheets | not found officially | yes: XLSX | no | J: `make_spreadsheet` (.xlsx, formulas checked) | none |
| 45 | Word and PDF documents made from a request | partial: PDF reports; Word unconfirmed | yes: DOCX, PDF | no | J: Word/PDF only for the person's own Writing documents; no free-form report tool seen | partial |
| 46 | Image generation and editing | yes: generate, understand, Design View edits | - | partial: pictures understood (Basar, docs/basar.md), none made | J: `make_image`, OFF by default because the measured guard misses its bars; no editing | partial |
| 47 | Video | yes: clips plus timeline editor | - | no | no | missing |
| 48 | Speech to text and read aloud | yes: TTS, STT with speakers | - | partial: STT on MIZAN's server, 90 s and 2 MB per clip, no speaker labels; read aloud by the browser and never the Quran (docs/sama.md) | - | partial |
| 49 | Voice conversation (hands-free) | - | yes: Pro/Max voice on web, Mac, mobile | no: voice is input to the message box, never auto-sent (docs/sama.md) | P: calls are scripted, not a conversation with the person | missing |
| 50 | Meeting minutes | yes: recording to summary and action items | - | no (clip cap 90 s) | no | missing |
| 51 | Website and app builder | yes: full stack, DB, auth, payments | yes: HTML apps with versions | partial: coding projects build web/Python projects, Sandpack/Pyodide preview, dev-server preview links (docs/coding-workspaces.md); no managed backend, database, auth or payments | J: publish a built `dist/` as a static site | partial |
| 52 | Hosting and publishing | yes: autoscale/reserved, custom domain, SSL | yes: pplx.app or Vercel, visibility, admin off-switch | partial: preview links only; Vercel as an MCP preset | J: hosted static site, 256-bit link, <= 10 MB, noindex by default, revoke; no custom domain (docs/coding-workspaces.md#publishing-a-site) | partial |
| 53 | Mobile app building and store publishing | yes: AAB / TestFlight flow | - | no | no | missing |
| 54 | Game developer mode | yes: games as websites | - | no dedicated mode seen | no | missing |
| 55 | Phone apps | yes: iOS 17+ and Android | yes: mobile | partial: installable PWA with Web Push (docs/bab.md); no native app | - | partial |
| 56 | Phone calls and SMS | partial: Cue number and calls (invite-only, billed apart); SMS press only | not found | no | P (`mizan-phone`): `send_sms`, scripted `place_call` that says it is an AI and asks up to 3 questions, texting MIZAN from a linked phone; each asked every time (docs/phone.md) | partial |
| 57 | Shopping and wallet | yes: Cue wallet | yes: Instant Buy, US | no (Stripe preset is a connector only) | no | missing |
| 58 | Licensed premium data | - | yes: Wiley, PitchBook, CB Insights, Statista, Midpage | no: Wikipedia, web, the six hadith books, Quran editions, Hugging Face | - | missing |
| 59 | Choose the source set for a search | - | yes: Academic, plugins via @, Project files | partial: Ahl al-Dhikr orders its sources by learned reliability; no per-question source picker found | Q: knowledge files as a source | partial |
| 60 | Defence against prompt injection | - | yes: classifiers, BrowseSafe, admits not solved (2026-11-02) | yes: Amanah, trained detector with measured held-out numbers, fenced data, tainted runs ask (docs/amanah.md) | composed-address rule: an address the model composed asks first | none |
| 61 | Ask before sending, buying, changing | partial: Ask / Approve for me / Full access | yes: Comet confirms | yes: Allow/Deny with reason, per-chat modes, always-asked tools, Tabayyun asks when a target was never said (docs/agentic-coding.md, docs/tabayyun.md) | - | none |
| 62 | Spending limits | yes: credits with estimates first | yes: credits, billing-level caps only | yes: Iqtisad admits each paid call against hard limits (docs/iqtisad.md) | C/C2: built-in $1 a day for non-administrators | none |
| 63 | Paid plans, checkout, credit top-ups | yes: Free, Pro, Team | yes: Free, Pro, Max, Enterprise | no plans or payments found in docs or routes | no ($1 a day limit only) | missing |
| 64 | Compliance attestations | SOC 2, ISO 27001, ISO 27701 | SOC 2 Type 2, ISO 27001, PCI DSS, GDPR | none claimed; consent and age rules written for GDPR (docs/consent.md) | - | missing |
| 65 | SSO, SCIM, audit trail, retention | partial: SSO, access control, analytics; SCIM and audit logs not found | yes: SSO, SCIM, audit logs, retention | partial: roles, signed Sakk receipts, security audit route, kill switch, Escalation; no SSO or SCIM found | - | partial |
| 66 | Data not used for training; deletion | partial: team opt-out; deletion on leaving | yes: Enterprise never, consumer opt-out | yes: training off unless the person turns it on, learning switch, Mahw erases a chat everywhere with a receipt (docs/consent.md, docs/mahw.md) | C/C2: account deletion that erases share links, skills, run histories | none |
| 67 | Agent harness efficiency | yes: Cascade harness (2026-09-28) | - | yes: harness nudges, flat context window (Siyaq), per-model profiles (docs/harness.md) | - | none |
| 68 | Sign-up, recovery codes, account page (not on either checklist) | not on checklist | not on checklist | partial: register and login (`/api/auth/*`) | C and C2 (`mizan-firsthour`, `-c2`): password rule, sign-up modes, recovery codes, mail reset, Account page, Help page (docs/accounts.md, docs/help.md) | none |

## 2. Where MIZAN goes beyond them

Neither inventory lists these. That means "not found in the inventories", not "they lack it". Each line points at a file on main unless marked pending.

- **Answers checked against sources before they are shown.** Sidq corrects arithmetic, replaces altered quotes with the source and drops links that do not exist (`docs/sidq.md`). Ahl al-Dhikr asks Wikipedia and the web about each unsupported claim and lists what supports or contradicts it under the answer (`docs/ahl-dhikr.md`). Isnad grades every claim sahih, hasan, da'if or mawdu' (`docs/isnad.md`).
- **Quran and hadith only from the source.** Quran and hadith text never comes from the model: a reference is looked up, and a pasted run of Quranic words is checked against its nearest ayah (`docs/fihris.md`, `docs/tadbir.md`, `docs/sidq.md`). Pending J applies the same rule to slide decks, spreadsheets, hosted sites and Word/PDF exports (`docs/files.md` on `mizan-files`).
- **Signed receipts.** Every tool call, held decision and erasure is a receipt in a hash-chained, Ed25519-checkpointed log that can be verified offline; a public reliability page publishes aggregates (`docs/sakk.md`).
- **True forget.** Deleting a chat erases it from every store, searches for leftover traces and returns a receipt without content (`docs/mahw.md`).
- **Notices held during salah.** Watchers run around prayer times computed locally; notices wait from 5 minutes before to 20 after the adhan and a daily budget decides what is worth sending (`docs/muraqabah.md`).
- **A published test of itself.** The AGI test sends the same tasks to the base model alone and to MIZAN, scores by rule, and reports Wilson intervals and calibration (`docs/imtihan.md`).
- **Asks before guessing and before installing.** Tabayyun asks once when an action touches something the person never said (`docs/tabayyun.md`). Wara' checks a package against its registry and OSV before an install (`docs/wara.md`). Satr covers secrets in tool output (`docs/satr.md`).
- **Measured injection defence.** Amanah reports its own held-out recall and false-positive rate and fences outside text as data (`docs/amanah.md`).
- **Hard spending limits.** Each paid call is admitted against the money left before it is sent, and the output is capped to fit (`docs/iqtisad.md`). Both competitors, per their inventories, cap only at billing level (Perplexity) or show estimates (Manus).
- **Oversight tools.** Replay of every run with a sound/flawed verdict (Katib), a live view of every agent (Standup), a kill switch (Waqf) and a hand-up to an administrator (Escalation) (`docs/oversight.md`).
- **Consent defaults.** Learning can be turned off, and a person's words become training data only with `training: on` (`docs/consent.md`).
- **Fewer paid model calls over time.** Verified programs and answers are reused with no model call, and the share of zero-call answers is reported with intervals (`docs/automatic-learning.md`, `docs/teacher-calls.md`, `docs/talaqqi.md`).
- **Blind model voting with a leaderboard** (Bradley-Terry with intervals), kept without prompts or answers (`docs/compare.md`).
- **Self-hostable** with Docker Compose, with its own small language models for language and intent reading (`docs/deployment.md`, `docs/ruh-reader.md`).

## 3. Ranked gaps after every pending branch merges

Ranked by how soon an ordinary person would notice, most noticed first. "Reuse" names MIZAN pieces that already exist. Effort words are my estimate from reading the code and docs, not a measured cost.

1. **Native phone apps.** Only an installable PWA with Web Push exists (`docs/bab.md`). Build: wrap the PWA for the two stores; reuse the PWA shell, Web Push, Sama' voice input, device pairing from M, share links. Needs store accounts and a check of current wrapper tooling before choosing one.
2. **Desktop control on macOS and Windows.** N runs on Linux X11 only (`docs/my-computer.md` on `mizan-computer`). Build: the helper's input and screen layer for each OS; reuse N's `my_computer` checks, pairing and Stop shortcut.
3. **Voice conversation and meeting minutes.** Speech is input only and clips stop at 90 s and 2 MB (`docs/sama.md`). Build: streaming or chunked speech-to-text, speaker labels, a minutes template; reuse Sama', Writing documents, Muraqabah for follow-ups, Iqtisad for cost.
4. **One-click Gmail, Outlook and a wider connector list.** 22 presets; Google needs a client the person creates, Microsoft is left out (`docs/connectors.md`). Build: MIZAN-owned OAuth clients per vendor and more presets; reuse the OAuth machinery, per-tool policy and Inbox triage.
5. **Hosting full-stack apps, custom domains.** Hosted sites are static, <= 10 MB, no custom domain (J). Build: a managed database and auth per project, domain mapping; reuse workspace sessions and their egress proxy, `sinaah/sites.py`, Hudud and Wara'. Large.
6. **Video, and picture editing.** Pictures are off by default because J's guard misses its bars. Build: a provider adapter and a spec for clips; reuse Sina'ah's typed spec, Iqtisad admission and the depiction guard. Blocked on the guard's measured results.
7. **Shared workspaces and teams.** Share links are read-only; no live co-working, no team skill library, no org SSO or SCIM. Build: shared projects with roles; reuse share snapshots, shared agents, Escalation, admin roles, Sakk receipts for audit.
8. **Branch (fork) a task.** Build: fork a chat at a message with its project checkpoint; reuse the per-message `turn` checkpoint (`docs/coding-workspaces.md`), Katib run records and Rerun.
9. **Plans, billing and credits.** Only limits exist ($1 a day on C). Build: plan table and checkout around Iqtisad's limits; reuse Iqtisad, Accounts (C), the Stripe connector preset for the vendor side only.
10. **A browser side panel.** M is an extension with a popup and a working bar. Build: a side-panel chat with the current tab as context; reuse `my_browser`, the extension's connection and the approvals broker.
11. **Document and deck format parity.** Template import and PDF/web export of decks, Word/PDF of any answer, a free-form report tool. Reuse J's spec-and-render pipeline and the Writing exporter.
12. **Enterprise identity.** SSO and SCIM not found. Reuse the JWT auth layer, Sakk and Escalation; add an OIDC login.
13. **Wide research scale.** 100 items and 4 to 8 helpers (I) against 250 tested at Manus. Raise `MIZAN_WIDE_MAX_ITEMS` and `MIZAN_WIDE_PARALLEL` as Iqtisad and the runner allow; reuse the queue and the run cap.
14. **Things that are not engineering.** Licensed premium data, compliance attestations (SOC 2, ISO), store wallet and shopping, an always-on cloud computer, a phone-driven remote control, hosted-browser hand-over for CAPTCHA.

## 4. Caveats

- **Competitor facts** come only from the two inventories, with the dates they give (appendix). Many Manus pages are marked undated. I did not re-fetch any competitor page.
- **Press-only or unverified items:** Manus model tiers (issoh.co.jp, Oct 2026), Manus SMS (thenextweb.com), Manus WhatsApp/LINE/Messenger ("not found as launched"), Manus Branch (title only), Team Skill Library (announced only), Perplexity consumer remote MCP (unconfirmed), Perplexity Mobile Assistant (likely 2025, left out of the table), Perplexity voice mode and email assistant (changelog index only).
- **MIZAN claims** are limited to what I saw in the main checkout's `CLAUDE.md` and `docs/`, and in the branch worktrees' commits, docs and PR texts. I ran no code. Where I did not find a feature I wrote "not found" or "no"; a feature could exist outside the files I read, for example a per-person model key or a per-message effort selector.
- **Pending branches are unmerged and unreleased.** I read P, J and I from their PR bodies and reports; C, C2, M, N and the composed-address rule from commit messages and docs; Q from its committed backend only. Q's backend is committed, its frontend is uncommitted in the worktree and it has no docs yet, so its row is the least certain. The branches' own claims of review passes were not re-checked.
- **Gap** counts the pending branches as if merged. On main alone, the rows owned by P, C, C2, I, J, M, N and Q would each be one step worse.
- Feature existence is compared, not quality: search quality, model quality, speed and price were not measured.
- Model names and IDs are left out on purpose.

## Appendix: competitor sources by row

1. Cited web answers (search): P: perplexity.ai/help-center/en/articles/10352903 (undated). Search quality was not compared.
2. Deep research report: P: .../articles/10738684 (2026-11-19)
3. Wide research (one helper per item into a table): M: manus.im/docs/features/wide-research (undated). Scale gap: 100 items and 4 to 8 helpers versus 250 tested.
4. Several tasks at once (parallel tasks): M: manus.im/docs/features/parallel-tasks.md; help.manus.im/en/articles/11711111 (2026-11-10)
5. Lead agent coordinating sub-agents (Multiagent): P: perplexity.ai/changelog/multiagent-teammates-on-mobile-and-chrome-extension (2026-11-24)
6. Branch (fork a task): M: manus.im/docs/features/branch.md (title only; detail unconfirmed)
7. Model choice and automatic routing: M tiers: issoh.co.jp/tech/details/11402 (Oct 2026, PRESS ONLY). P: .../articles/10354919 (snapshot 2026-11-19)
8. Bring your own model key: M: manus.im/docs/models/manus-flex.md (undated)
9. Several models answer, agreement shown (Model Council): P: perplexity.ai/hub/blog/introducing-computer-multiagent (2026-11-17)
10. Effort levels: P: .../articles/20260917-effort-mode-in-perplexity-computer
11. Cloud sandbox agent (own machine per task): M: manus.im/blog/manus-skills (undated). P: .../articles/13837784 (undated)
12. Hosted browser, person takes over for CAPTCHA/MFA: M: manus.im/docs/features/cloud-browser.md (undated)
13. Operate your own signed-in browser (extension): M: manus.im/docs/features/browser-operator.md (undated). P: changelog 2026-11-24
14. AI-native browser with side-panel assistant (Comet): P: perplexity.ai/hub/blog/comet-browser-vs-chrome (2026-12-01); help-center comet .../11734688 (undated)
15. Use the person's desktop apps (computer use): M: manus.im/docs/features/desktop (undated)
16. Drive the desktop from a phone (Remote Control): M: same desktop page
17. Always-on cloud computer: M: manus.im/blog/introducing-manus-2-0 (2026-09-28)
18. Connector catalog with OAuth sign-in: M: manus.im/docs/integrations/connectors.md (2026-11-02). P: connectors collection 18799295 (undated)
19. Custom MCP server: M: manus.im/docs/integrations/custom-mcp.md. P: .../articles/11502712
20. Any HTTP API as a connector (OpenAPI): M: not found
21. Per-chat connector switch: M: not found on connectors page
22. Organisation control of connectors by role: P: perplexity.ai/changelog/ultrafast-computer-models-decisions-api-and-connector-controls (2026-10-19)
23. Public API: M: manus.im/docs/integrations/manus-api.md. P: perplexity.ai/hub/blog/introducing-code-mode-in-the-agent-api (2026-12-03)
24. Zapier and GitHub integration: M: manus.im/docs/llms.txt (undated)
25. Email: send tasks by mail, mail assistant: M: manus.im/docs/features/mail-manus.md. P: changelog index (fetched 2026-12-09). No one-click Gmail or Outlook sign-in on MIZAN.
26. Calendar read and edit: P: .../articles/12168040 (undated)
27. Schedules and event triggers: M: manus.im/docs/automations.md. P: .../articles/11521526
28. Notifications: P: .../articles/11521526
29. Slack: M: manus.im/docs/integrations/slack-integration.md. P: .../articles/2026102601
30. Telegram: M: manus.im/blog/manus-agents-telegram (2026-02-16)
31. WhatsApp / LINE / Messenger: M: press only, unverified
32. Persistent role agents (Teammates): P: perplexity.ai/hub/blog/pre-built-teammates-get-work-started-faster (2026-12-07)
33. Teammates inside Slack/GitHub/Linear, proactive: P: .../articles/2026102601-perplexity-teammates
34. Skills (SKILL.md): M: manus.im/docs/features/skills
35. Record a finished task as a skill: M: not found (nearest: Build with Manus)
36. Skills that improve themselves: P: changelog 2026-11-24
37. Team skill library: M: manus.im/docs/features/skills (announcement only)
38. Projects: instructions + knowledge files: M: manus.im/docs/features/projects.md. P: .../articles/10352961
39. Memory across chats, viewable and deletable: M: manus.im/docs/features/overview.md (not found). P: .../articles/10352961
40. Shared live workspace (Collab): M: manus.im/docs/features/collab.md
41. Share link: M: help.manus.im/en/articles/11711198 (2026-04-24). P: .../articles/10354769
42. Export an answer as PDF / Word / Markdown: P: .../articles/10354769
43. Slide decks: M: manus.im/docs/features/slides.md. P: .../articles/12528830 (2026-09-01)
44. Spreadsheets: P: .../articles/12528830
45. Word and PDF documents made from a request: M: manus.im/docs/features/data-visualization.md
46. Image generation and editing: M: manus.im/docs/features/design-view.md
47. Video: M: manus.im/docs/features/video-editor.md
48. Speech to text and read aloud: M: manus.im/docs/features/multi-modal.md
49. Voice conversation (hands-free): P: perplexity.ai/changelog index (fetched 2026-12-09)
50. Meeting minutes: M: manus.im/docs/features/meeting-minutes.md
51. Website and app builder: M: manus.im/docs/website-builder/getting-started.md. P: .../articles/12528830
52. Hosting and publishing: M: manus.im/docs/website-builder/publishing.md. P: .../articles/20260711
53. Mobile app building and store publishing: M: manus.im/th/blog/manus-app-publishing (undated)
54. Game developer mode: M: manus.im/blog/introducing-manus-2-0 (2026-09-28)
55. Phone apps: M: apps.apple.com/us/app/id6740909540
56. Phone calls and SMS: M: manus.im/blog/introducing-manus-2-0; thenextweb.com/news/manus-2-0-cue-ai-agents-email-phone-wallet (SMS PRESS ONLY)
57. Shopping and wallet: P: .../articles/10352906
58. Licensed premium data: P: .../articles/12870803
59. Choose the source set for a search: P: .../articles/10354759
60. Defence against prompt injection: P: perplexity.ai/hub/blog/browsesafe-plus-plus (2026-11-02)
61. Ask before sending, buying, changing: M: manus.im/docs/features/desktop. P: comet-browser-vs-chrome (2026-12-01)
62. Spending limits: M: manus.im/docs/introduction/plans.md. P: .../articles/13838041
63. Paid plans, checkout, credit top-ups: M: help.manus.im/en/articles/11711111 (2026-11-10). P: perplexity.ai/hub/pricing (fetched 2026-12-11)
64. Compliance attestations: M: manus.im/security (2026). P: perplexity.ai/hub/security
65. SSO, SCIM, audit trail, retention: M: help.manus.im/en/articles/11711111. P: .../articles/13901210
66. Data not used for training; deletion: M: manus.im/security. P: .../articles/11187416 (2026-12-01)
67. Agent harness efficiency: M: manus.im/blog/introducing-manus-2-0
68. Sign-up, recovery codes, account page (not on either checklist): No competitor source; included because C is built for open sign-up

Manus inventory: `research-manus.md`, Parity checklist. Perplexity inventory: `research-perplexity.md`, Parity checklist. Shortened URLs: `manus.im` and `perplexity.ai` hosts; `P: .../articles/N` means `perplexity.ai/help-center/en/articles/N`.
