# Manus (manus.im) feature inventory, as of 9 December 2026

Researched 9 Dec 2026 from live sources (WebSearch, WebFetch, Exa). Each claim carries its source URL and that source's date. Manus docs pages (manus.im/docs) carry no date; they are marked "docs, undated, read 9 Dec 2026". "Unverified" marks what no live source confirmed.

Key context: Manus 2.0 launched 28 Sep 2026 as "a new architecture, new products, and new capabilities": Cascade harness, Cloud Computer, Automations, Manus Studio (desktop), Video Editor, Game Dev, Remote Control + Computer Use, and a separate app, Cue (https://manus.im/blog/introducing-manus-2-0, 28 Sep 2026). Model tiers 1.6 Lite/1.6/1.6 Max were replaced by 2.0 Lite/2.0/2.0 Max (https://www.issoh.co.jp/tech/details/11402/, Oct 2026, citing the official help page).

## 1. Agent loop and cloud sandbox

- Cascade, the new in-house harness, "keeps a project light from the start and brings in specialized capabilities only when the work needs them"; in one tested configuration 23.2% fewer tokens, 28.2% less time, 32% lower cost than the previous system (https://manus.im/blog/introducing-manus-2-0, 28 Sep 2026).
- Three places work can run: Cloud sandbox (default, "a computer in the cloud that Manus uses for each task"), Manus Studio / My Computer (your own computer, only while on and Studio running), Cloud Computer (dedicated subscribed cloud machine that stays on). If a feature does not work locally the task may show "Switched to Cloud · Temporary" (https://manus.im/docs/features/desktop, docs, undated, read 9 Dec 2026).
- The sandbox is "a fully isolated sandbox virtual machine environment with complete Ubuntu file system access and shell execution" (https://manus.im/blog/manus-skills, blog, undated).
- Cloud Computer: purchasable dedicated environment for always-on work (multiplayer game servers, 24/7 automations) (https://manus.im/blog/introducing-manus-2-0, 28 Sep 2026).
- Cloud browser vs local: an isolated cloud browser is used for general web tasks; logged-in sites need the local Browser Operator (https://manus.im/docs/integrations/manus-browser-operator.md, docs, undated).

## 3. Connectors

### My Browser (Browser Operator)
- A browser extension; enabled from the Connectors tab ("My Browser" connector), which installs the extension. Chrome and Edge recommended, "support for other browsers is coming soon" (https://manus.im/docs/integrations/manus-browser-operator.md, docs, undated). Beta launched for Chrome and Edge in Nov 2025 (https://alternativeto.net/news/2025/11/manus-browser-operator-beta-launches-for-local-automation-in-chrome-and-edge, Nov 2025; https://manus.im/blog/manus-browser-operator, 18 Nov 2025).
- Uses existing logins and sessions; works in a dedicated tab (tab group); "Manus will ask for permission to control your browser" per task; "You must authorize every session"; stop by closing the tab; take over by clicking into the tab; "All actions are logged"; "Manus never stores your passwords" (same docs page).
- Mobile: start and monitor tasks from the phone, but the Operator runs on the desktop browser, which must be online (same docs page).
- Limits: drag-and-drop and multi-step forms "may not work perfectly"; anti-bot sites may need manual help (same docs page).

### Computer Use (Manus Studio desktop app)
- Manus Studio is the desktop app for macOS (Apple Silicon M1-M4 only; Intel not supported) and Windows 10/11; Linux not supported; My Computer and Computer Use are not available on the web (https://manus.im/docs/features/desktop, docs, undated; https://help.manus.im/en/articles/14320382, 30 Mar 2026).
- My Computer = terminal + files in a chosen workspace folder (Python, Node, Git, Swift/Xcode, local GPU). Computer Use = Manus also operates desktop apps and the browser "in its own workspace" while the person keeps working in their windows (same docs page).
- Per-app consent: when Manus first wants an app, the person chooses; "Always allow" and "Never" apply to all agents on that computer, changeable in Settings. macOS needs Screen Recording permission (same docs page).
- Permission modes (chat box -> Permissions): Ask for approval (every local action), Approve for me (default; an automatic review approves safe actions and blocks high-risk ones such as sending private keys to the internet; if the review cannot finish, the action does not run), Full access (no approval, warning shown). In the approval modes, network access, changes outside the workspace, changing the working folder, and full access for one command need approval. Approval modes limit changes, not reading. Admin rights always need approval. Only the task owner can change the mode (same docs page).
- Planning happens in the Manus cloud; commands run locally; file content read becomes part of the task (same docs page).
- Remote Control: from the iOS/Android app (not mobile browsers) the person instructs by voice or text and watches the desktop live; first use shows a device-authorization request with a verification code on the computer; end a session with a lock shortcut, which locks the computer; review/remove authorized devices in Studio settings; "Keep this computer awake" setting (same docs page).
- Credits: same balance and rate as cloud tasks; no credits while idle (same docs page).

### Skill Recorder
- (in progress)

## 4. Skills (partial)
- Skills follow the Agent Skills open standard (SKILL.md + scripts) and run in the sandbox. Add via "+ Add": Build with Manus (from a successful task), Upload (.zip, .skill, folder), Add from official library, Import from GitHub. Invoke with "/" in the composer (https://www.manus.im/docs/features/skills, docs, undated; https://manus.im/blog/manus-skills, blog, undated).
- Project Skills: a curated skill library per Project, "available to all Manus users" (https://manus.im/blog/manus-project-skills, blog, undated). Projects can propose new or updated skills from a task; "proposed changes are reviewable before they take effect" (https://manus.im/blog/manus-projects-self-updating, blog, undated).

## 7. Plans (partial)
- Credits-based. Free (limited monthly credits), Pro, Team (shared pool, admin controls), Enterprise. Monthly credits reset; add-on credits never expire; low-balance alerts (https://manus.im/docs/introduction/plans.md, docs, undated).
- Free Access campaign: free and paid users may use Manus 2.0 Lite and Manus 2.0 at no charge within a daily allowance; paid users get priority queue; image/video daily caps: free 20 images and 1 video, paid 200 images and 10 videos; 2.0 Max excluded (https://help.manus.im/en/articles/16312548-manus-free-access-campaign-rules, 30 Sep 2026). The page's end date reads "through August 28 at 10:00 AM SGT" (as published; the year is not stated).

---
## Continuation, 11 Dec 2026 (docs index: https://manus.im/docs/llms.txt, undated; page text below read 11 Dec 2026)

### 2. Wide Research / parallel agents
- Wide Research "deploys hundreds of independent agents" in parallel, one agent per item; no exact number given. Tested with up to 250 items; "theoretically unlimited", practical limit depends on task complexity. Not recommended for fewer than 10 items, sequential-dependency work, or real-time interactive research. Credit cost and plan availability: not found on the page. Outputs: tables, reports, datasets, databases, visualizations (e.g. sortable spreadsheets with filters) (https://manus.im/docs/features/wide-research, docs, undated).
- Parallel Tasks and Branch are separate documented features (https://manus.im/docs/features/parallel-tasks.md, https://manus.im/docs/features/branch.md; titles from the docs index only, pages not read).

### 3b. Connector directory (completes section 3)
- Directory lists 416 connectors: 13 App, 369 MCP, 34 API-key. App connectors: Google Calendar, Google Workspace, Outlook Calendar, Gmail, Outlook Mail, GitHub, Google Ads, Instagram Creator Marketplace, Meta Ads Manager, Instagram, Shopify, Tailscale, My Browser. 14 categories (largest: developer tools 62, finance/payments 51, productivity 41, data 40, marketing 39, design/media 34) (https://manus.im/docs/integrations/connectors.md, "last updated November 2, 2026").
- Enable via Connectors: search, select, sign in (App/MCP) or give key/token (API key). Disconnect any time. Per-chat on/off switch: not found (page says Manus recommends a connector and enables it only after you approve; Projects can recommend connectors so tasks start with them). Some connectors "may not appear for every account or plan" (same page). No numeric limits found.
- MCP connectors: OAuth 2.0; prebuilt MCP servers "on all plans"; examples Gmail, Google Calendar, Drive, Notion, HubSpot, Stripe, GitHub, Hugging Face (https://manus.im/docs/integrations/mcp-connectors.md, docs, undated).
- Custom MCP: Settings -> Integrations -> Custom MCP Servers; name, HTTPS URL, API key or Bearer token; Manus verifies and fetches tools; requests that run long time out (use async pattern). Plan requirement: not found. A separate "custom API" feature: not found; REST APIs may work through general API calling (https://manus.im/docs/integrations/custom-mcp.md, docs, undated).
- Public Manus API (https://manus.im/docs/integrations/manus-api.md) and Zapier (https://manus.im/docs/integrations/zapier.md) exist per the docs index; pages not read.

### 4b. Mail Manus, Automations, Slack
- Mail Manus: personal address like name-abc123@mail.manus.ai (Settings -> Mail Manus); extra "workflow email" addresses (e.g. travel@manus.bot) paired with mail filters and a default prompt; forward or CC; results return by email with attachments; only Approved Senders can trigger; PDF/Word/Excel/images/CSV accepted; simple summary 1-2 min, research 10-15 min; confirmation email before complex tasks, reply "Cancel" to stop; consumes credits like any task; plan tiers not found (https://manus.im/docs/features/mail-manus.md, docs, undated).
- Automations (formerly Scheduled tasks): schedules (weekdays, weekly, monthly, one-off date/time, with timezone); triggered tasks from events (GitHub, Shopify, Webhook, Mail Manus arrive instantly; other connected apps polled at intervals); "Advanced automations (Beta)" build multi-connector workflows from a plain-language description; Updates tab with runs and calendar view; pause/test/edit/delete; a trigger can pause after repeated failures. Limits, credits, plans: not found (https://manus.im/docs/automations.md, docs, undated). In-app schedules for built sites: https://manus.im/docs/website-builder/schedules.md (not read).
- Slack: Settings -> Integrations -> Slack -> Connect; tag @manus in a thread; reads the whole thread; public and private channels; sees only threads where tagged; each teammate needs own Manus account; late joiners must request access, owner approves; tasks appear in the web task list; limits and plans not found (https://manus.im/docs/integrations/slack-integration.md, docs, undated).
- Other channels (WhatsApp, Telegram, etc.): see section 12 below.

### 6. Skill Recorder and Skills (finish)
- Skill Recorder: not found. The Manus Skills docs do not mention it; the nearest feature is "Build with Manus": after a good task, ask Manus to package it as a Skill (auto-generates SKILL.md and bundles scripts), invoke with /skill-name (https://www.manus.im/docs/features/skills, docs, undated). A search for "Manus Skill Recorder" returned only Microsoft's unrelated open-source "skill-recorder" (press/GitHub, not Manus).
- Skills load in three levels: metadata at startup (~100 tokens each), instructions when triggered (<5k tokens), resources only when referenced. Community skills can hold code and shell commands, review before use; Manus can analyze a skill and flag risks. Docs say a Team Skill Library (sharing across an organization) and a dedicated Manus Skills website are "coming" (same page; no dates).

### 5b. My Computer / desktop (finish)
- Notes in section 3 already cover Manus Studio, permission modes and Remote Control. Additions: Video Editor full timeline and Alchemy mode run only in Manus Studio (macOS Apple Silicon, Windows), web can only start and review a first version; Manus reads only folders connected through My Computer (https://manus.im/docs/features/video-editor.md, docs, undated). Website Builder can build locally in a folder via Studio (https://manus.im/docs/website-builder/getting-started.md, docs, undated).
- Browser Operator re-check: Chrome and Edge recommended, others "planned"; enabled from Connectors tab (installs extension); permission requested for every session (https://manus.im/docs/features/browser-operator.md, docs, undated). Cloud Browser: isolated per-user instance, logins kept in encrypted sessions, view/clear under Settings -> Cloud Browser -> Logged-in Accounts; data-center IP so CAPTCHAs/MFA need the person to take over; banking-type sites should use My Browser (https://manus.im/docs/features/cloud-browser.md, docs, undated).

### 8. Projects, knowledge, memory
- Projects: persistent workspace with a master instruction and a knowledge base of files; every new task inherits both; file changes apply only to tasks created afterwards; private by default; invitees get instruction + knowledge but see only tasks they created; no limit on project count; all plans (https://manus.im/docs/features/projects.md, docs, undated). Projects can propose skill updates, reviewable (section 4).
- Parallel Tasks: tasks started together "run at the same time", each uses its own credits; concurrency cap not on that page (https://manus.im/docs/features/parallel-tasks.md, docs, undated). Concurrency per plan comes from the pricing article (section 10). Branch (fork a task) exists per docs index; page not read.
- Manus Collab: owner picks "Collaboration" on the share button and adds emails; invitees sign in; one shared workspace, real-time, all see full history; collaborators can view, prompt, export; cannot invite others; simultaneous prompts are queued; sandbox login cookies cleared when first collaborator joins; only the owner's credits are used; replay: not found (https://manus.im/docs/features/collab.md, docs, undated).
- Memory: no cross-chat "memory" feature found in Manus docs (the features overview does not list one, https://manus.im/docs/features/overview.md, docs, undated). A Knowledge feature (user-saved context entries) is described only by unofficial pages; official page "not found". Mark as unverified.

### 7. Finished outputs
- Slides: full deck from a description; export .pptx (editable), PDF, Web Slides, speaker-notes document; import your own .pptx template; CSV/Excel to charts; 5-15 min to generate (https://manus.im/docs/features/slides.md, docs, undated).
- Data analysis: bar/line/pie/scatter/heat map/radar charts, up to 5 chart types per analysis; inputs CSV/XLSX/XLS (and PDF per FAQ); outputs are slides, dashboards, PDF reports, standalone web pages with permanent links; page does not describe Excel/spreadsheet output (so a spreadsheet deliverable: not found); static data only (https://manus.im/docs/features/data-visualization.md, docs, undated).
- Documents/reports: PDF reports via data analysis page; a general "Word/Docs" output page: not found.
- Images: generation and understanding (PNG/JPG/WEBP/GIF), Design View with Mark Tool targeted edits, text edit, reference images, powered by Nano Banana Pro, all users (https://manus.im/docs/features/multi-modal.md; https://manus.im/docs/features/design-view.md, docs, undated).
- Audio: text to narrated audio (tone, pace, style), speech to text with speaker identification and timestamps (multi-modal page above). Video understanding: transcripts, summaries from files or URLs (same page).
- Video: generation of short clips; Video Editor multi-track timeline, MP4 export only, 9:16/16:9 etc., built for 30-60 s ads (video-editor page above; blog https://manus.im/blog/introducing-manus-2-0, 28 Sep 2026). Built-in video/image/audio/3D models run on Manus credits; Manus picks the model unless you choose (https://manus.im/docs/models/built-in-models.md, docs, undated).
- Meeting minutes: in-person recording in the workspace, live transcript, summary with attendees and action items; not for online meetings; recording free, notes cost credits; all plans (https://manus.im/docs/features/meeting-minutes.md, docs, undated).
- Websites/apps: Website Builder makes landing pages, multi-page sites, full-stack apps with backend, database, login, payments (Stripe), Shopify, AI features; Publish deploys "within minutes"; redeploys on request; Autoscale (default, Cloud Run, 1 vCPU/512 MB, 0-5 instances) or Reserved (always-on, up to about $36/month); custom domains with DNS records or buy a domain, free SSL; every account gets $10/month cloud, $1 AI, $1 API free allowance; URL format and permanence of the default link: not found (https://manus.im/docs/website-builder/publishing.md; getting-started.md, docs, undated). Mobile app publishing to Google Play (AAB) and TestFlight/App Store Connect (https://manus.im/th/blog/manus-app-publishing, undated; docs https://manus.im/docs/website-builder/app-publishing.md not read). Game Developer (Game Dev add-on in Studio; multiplayer needs Cloud Computer) (https://manus.im/blog/introducing-manus-2-0, 28 Sep 2026).
- Share links: Share button at top right of a task; public access link (https://help.manus.im/en/articles/11711198-how-can-i-share-a-task, 24 Apr 2026); API exposes share_visibility private/team/public and share_url (https://open.manus.ai/docs/v2/task.update, undated, via search snippet). Replay of a session: not found.

### 9. Agent models and modes
- Tiers: 2.0 Lite (light tasks; the only one usable on the free daily grant), 2.0, 2.0 Max (complex/large tasks); Lite on Free, all three on Pro and Team; no per-model credit rates published (https://www.issoh.co.jp/tech/details/11402/, Oct 2026, press/third party citing the official help pricing article). The official help article itself (below) does not list models. Telegram launch post, Feb 2026, still names 1.6 Lite / 1.6 Max (https://manus.im/blog/manus-agents-telegram, 16 Feb 2026).
- Manus Flex (beta): bring your own API key for the agent's language model; providers OpenAI, Anthropic, Google AI Studio, xAI, Meta, OpenRouter, Fireworks, Modal; choose model and effort; provider bills model use, Manus still bills sandbox-adjacent paid features (media, Cloud Computer, hosting); no custom or self-hosted endpoints; plan availability not confirmed (https://manus.im/docs/models/manus-flex.md, docs, undated).
- Max Ultra mode exists as a Game Dev setting (blog, 28 Sep 2026).

### 10. Plans, credits, limits (finish)
- Official help article, dated 17 Mar 2026, updated 18 Oct 2026 per press, page itself reads 10 Nov 2026 (https://help.manus.im/en/articles/11711111-what-is-the-current-membership-pricing-for-manus): Free $0, 300 daily credits, 1 concurrent task, 2 scheduled automations. Pro Plan 1 from $20/month, from 4,000 credits/month; Pro Plan 2 from $40/month, from 8,000; both 20 concurrent tasks and 20 scheduled automations; features: advanced research, professional website deployment, slides, Wide Research, beta early access; annual billing 17% off. Team from $20 per seat/month: all Pro features plus SSO, data-training opt-out, usage analytics, internal access control, shared slide templates; Team concurrency not stated. Cue phone numbers sold separately and counted against a Cue weekly allowance, not credits. Press cross-check: add-on credits $20 per 2,000 (press blog, undated; not on the official page). A $200/40,000 tier appears only in press; unverified.
- Free-plan daily grant limited to 2.0 Lite and capped at 1,500/month (issoh, Oct 2026, press).
- Free Access campaign (30 Sep 2026) rules are in section 7 of the earlier notes; its end date reads "August 28" without a year, so whether it is still running in December is unverified.

### 11. Security, privacy, enterprise
- Certifications: SOC 2 Type 2, SOC 2 Type 1, ISO/IEC 27001:2022, ISO/IEC 27701:2019, attestation letters linked; "customer data deleted upon leaving"; encryption in use; no retention period, data location, sandbox isolation or training policy on that page (https://manus.im/security, footer 2026). Data residency US/Singapore: press only, unverified.
- Training: help center says only aggregated or de-identified data used to improve services (search snippet of https://help.manus.im/en/articles/11711822; direct fetch returned 404, so unverified). Team plan: data-training opt-out (pricing article above). Team: SSO, internal access control, usage analytics (same). SCIM / audit logs: not found on official pages.
- Retention: team member data retention may be set by the Team owner/admin; account deletion removes content, some data kept for legal reasons (search snippet of https://help.manus.im/en/articles/11711823, undated). Sandbox data retention 7 days free / 21 days paid appears only in a third-party analysis: unverified.
- Ownership news: Manus was acquired by Meta on 29 Dec 2025 and on 11 Aug 2026 announced it is returning to independent operation because of regulatory requirements; data generated by some users on or after 29 Dec 2025 was deleted 23-24 Aug 2026, with a restore portal from 25 Aug 2026 (https://manus.im/blog/a-note-to-our-users, 11 Aug 2026). Some manus.im page titles still say "part of Meta", so the current status is unclear; confirm before stating ownership in a comparison.
- Controls seen in docs: per-session browser authorization, local permission modes, Mail Manus approved senders, connector approval, Slack thread-only access (earlier sections).

### 12. Mobile apps, phone, SMS, messaging
- Mobile: iOS app "Manus - AI Agent & Automation" (iOS 17+; runs asynchronously in the cloud, notifies on completion) (https://apps.apple.com/us/app/id6740909540, store listing, undated). Android app: exists per docs (Remote Control needs the iOS/Android app); store page not read. Manus 2.0 "available now on web, desktop, and mobile" (blog, 28 Sep 2026).
- Telegram: Manus Agents in Telegram, launched 16 Feb 2026, connect by QR from the Agents tab, voice/photos/documents, all plans; private chat only (https://manus.im/blog/manus-agents-telegram, 16 Feb 2026). WhatsApp, LINE, Messenger: announced or reported but no official launch found (press: https://alternativeto.net/news/2026/2/..., Feb 2026; https://www.testingcatalog.com/manus-ai-prepares-whatsapp-business-integration-for-its-agent.md, Mar 2026).
- Cue (separate app, launched 28 Sep 2026): each agent gets its own phone number, email, wallet and computer; agents "can also take your calls and leave you a summary"; SMS not mentioned by Manus; early access with invite code; iOS pending App Store review at launch (https://manus.im/blog/introducing-manus-2-0, 28 Sep 2026). Number subscription billed separately (pricing article). Press says texts and calls (https://thenextweb.com/news/manus-2-0-cue-ai-agents-email-phone-wallet, Sep 2026, press). Outbound phone calls by Manus the main agent: not found.
- Developer surface: Manus API (REST, run tasks, manage files; reference at https://open.manus.im/docs), Zapier integration, GitHub integration (docs index, 11 Dec 2026).

## Parity checklist
Format: feature — what Manus does — source. "Not found" means no official source confirmed it.
- Cloud sandbox agent — isolated Ubuntu VM per task, shell and file access — https://manus.im/blog/manus-skills (undated)
- Cascade harness — in-house agent harness, fewer tokens/time — https://manus.im/blog/introducing-manus-2-0 (28 Sep 2026)
- Wide Research — hundreds of parallel agents, one per item, tested to 250 items, table/report outputs — https://manus.im/docs/features/wide-research (undated)
- Parallel Tasks — several tasks run at once, each with own credits; Pro 20 concurrent, Free 1 — https://manus.im/docs/features/parallel-tasks.md; https://help.manus.im/en/articles/11711111 (10 Nov 2026)
- Branch — fork a task — https://manus.im/docs/features/branch.md (title only)
- Connectors — 416 (13 app, 369 MCP, 34 API key), OAuth sign-in — https://manus.im/docs/integrations/connectors.md (2 Nov 2026)
- Per-chat connector switch — not found (disconnect globally; Projects can recommend connectors) — same page
- Custom MCP server — HTTPS URL plus API key/Bearer token in Settings — https://manus.im/docs/integrations/custom-mcp.md (undated)
- Custom API connector — not found as separate feature; API-key connectors exist — same pages
- Manus API — REST for tasks and files — https://manus.im/docs/integrations/manus-api.md (undated)
- Zapier and GitHub integration — listed in docs — https://manus.im/docs/llms.txt (undated)
- Mail Manus — email a personal or workflow address, approved senders only, replies by email — https://manus.im/docs/features/mail-manus.md (undated)
- Automations — schedules plus event triggers (GitHub, Shopify, webhook, mail), Beta natural-language workflows; Free 2, Pro 20 — https://manus.im/docs/automations.md (undated)
- Slack — @manus in a thread, public/private channels — https://manus.im/docs/integrations/slack-integration.md (undated)
- Telegram agent — chat with Manus in Telegram, all plans — https://manus.im/blog/manus-agents-telegram (16 Feb 2026)
- WhatsApp / LINE / Messenger — not found as launched — press only
- Browser Operator (My Browser) — Chrome/Edge extension using your logins, per-session permission — https://manus.im/docs/features/browser-operator.md (undated)
- Cloud Browser — isolated hosted browser, user takes over for CAPTCHA/MFA — https://manus.im/docs/features/cloud-browser.md (undated)
- Manus Studio / My Computer — macOS (Apple Silicon) and Windows app running terminal and files locally — https://manus.im/docs/features/desktop (undated)
- Computer Use — operates desktop apps with per-app consent — same page
- Permission modes — Ask / Approve for me (default) / Full access — same page
- Remote Control — drive the desktop from iOS/Android with device authorization — same page
- Cloud Computer — purchasable always-on cloud machine — https://manus.im/blog/introducing-manus-2-0 (28 Sep 2026)
- Skills — SKILL.md open standard, upload/GitHub/library/Build with Manus, "/" to invoke — https://www.manus.im/docs/features/skills (undated)
- Skill Recorder — not found (nearest: Build with Manus packages a finished task) — same page
- Team Skill Library — announced as coming — same page
- Projects — master instruction plus knowledge base inherited by tasks, all plans — https://manus.im/docs/features/projects.md (undated)
- Cross-chat memory — not found officially — https://manus.im/docs/features/overview.md (undated)
- Collab — shared live task workspace, collaborators prompt and export — https://manus.im/docs/features/collab.md (undated)
- Share link — public (and team) link to a task — https://help.manus.im/en/articles/11711198 (24 Apr 2026)
- Task replay — not found
- Slides — deck from a description, export pptx/PDF/web/notes, import template — https://manus.im/docs/features/slides.md (undated)
- Sheets/spreadsheet output — not found officially; analysis gives charts, dashboards, reports — https://manus.im/docs/features/data-visualization.md (undated)
- Documents — PDF reports; Word/Docs output not confirmed — same page
- Images — generate, understand, Design View targeted edits (Nano Banana Pro) — https://manus.im/docs/features/design-view.md (undated)
- Video — short-clip generation plus Video Editor timeline, MP4 only, full editor in Studio — https://manus.im/docs/features/video-editor.md (undated)
- Audio — text to speech, speech to text with speakers — https://manus.im/docs/features/multi-modal.md (undated)
- Meeting minutes — in-person recording to summary and action items — https://manus.im/docs/features/meeting-minutes.md (undated)
- Websites and apps — full-stack builder with backend, DB, auth, payments, one-click publish — https://manus.im/docs/website-builder/getting-started.md (undated)
- Hosting — Autoscale or Reserved, custom domain, free SSL, $10/month free hosting credit; link permanence not found — https://manus.im/docs/website-builder/publishing.md (undated)
- Mobile app building and store publishing — AAB / TestFlight flow — https://manus.im/th/blog/manus-app-publishing (undated)
- Game Developer — games published as websites; multiplayer needs Cloud Computer — https://manus.im/blog/introducing-manus-2-0 (28 Sep 2026)
- Models — 2.0 Lite / 2.0 / 2.0 Max, Lite only on Free — https://www.issoh.co.jp/tech/details/11402/ (Oct 2026, press)
- Manus Flex (BYO key) — Anthropic, OpenAI, Google, xAI, Meta, OpenRouter, Fireworks, Modal — https://manus.im/docs/models/manus-flex.md (undated)
- Plans — Free $0 (300 credits/day), Pro from $20 (4,000) and $40 (8,000), Team from $20/seat — https://help.manus.im/en/articles/11711111 (10 Nov 2026)
- Credits — monthly credits expire, add-ons never expire, estimates shown first — https://manus.im/docs/introduction/plans.md (undated)
- Security attestations — SOC 2 Type 2/Type 1, ISO 27001, ISO 27701 — https://manus.im/security (2026)
- Team admin — SSO, training opt-out, usage analytics, access control — https://help.manus.im/en/articles/11711111 (10 Nov 2026); SCIM/audit logs not found
- Data retention — deletion on leaving; no period stated officially — https://manus.im/security (2026)
- Mobile apps — iOS (iOS 17+) and Android, async cloud work — https://apps.apple.com/us/app/id6740909540 (undated)
- Cue phone/email/wallet agent — own number, calls with summaries, invite-only, billed separately — https://manus.im/blog/introducing-manus-2-0 (28 Sep 2026)
- SMS — not found officially (press says texts) — https://thenextweb.com/news/manus-2-0-cue-ai-agents-email-phone-wallet (press)
- Ownership status — Meta acquisition 29 Dec 2025; return to independence announced 11 Aug 2026 — https://manus.im/blog/a-note-to-our-users (11 Aug 2026)
