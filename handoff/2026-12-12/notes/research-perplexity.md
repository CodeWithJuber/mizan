# Perplexity agent products, as of 9-11 December 2026

Status: COMPLETE (appended 11 Dec 2026; see "Items needing a second look"). Every claim carries its source URL and that source's date.
"unverified" marks anything not confirmed by a live source.

## Raw findings (to be sorted into sections)

- Multiagent effort level above Ultra: lead agent splits work across up to 16 agents on different
  frontier models; agents share findings and check each other; one combined deliverable; agent panel
  shows each agent; Max + Enterprise Max; web, iOS, Android, Mac; admins can set it as a role's max effort.
  https://www.perplexity.ai/changelog/multiagent-teammates-on-mobile-and-chrome-extension (2026-11-24)
- Multiagent: Claude plans; default team the largest model, GPT 6.1 Sol, Gemini 4 Carbon; stopping the
  thread stops the whole team; Ultra = lead delegates, sub-agents report only to lead; Model Council =
  several models answer independently, shows agreement/disagreement; effort controls launched Sept (4 settings).
  https://www.perplexity.ai/hub/blog/introducing-computer-multiagent (2026-11-17)
- Teammates (agents that own ongoing work) launched about a month before 7 Dec; pre-built roles; each runs
  on its own isolated computer with desktop + browser, uses saved credentials without seeing them;
  approval rules; schedules; chat notes become standing rules; Max on web, iOS, Mac (Android soon);
  Enterprise admin-controlled (role permissions, connector settings, action approvals, audit logs).
  https://www.perplexity.ai/hub/blog/pre-built-teammates-get-work-started-faster (2026-12-07)
- Teammates on iOS/Android/CarPlay/Mac; Chrome extension (Chromium browsers, side panel Option+A/Alt+A,
  per-site permissions in Settings > Browser use, Take control); Brain self-improving skills (on by default
  for eligible US Max; edit/delete in Plugins tab; can be turned off). Changelog 2026-11-24 (URL above).
- Connector role-based access (sales-assisted Enterprise), audit logs; local Mac folder in Projects (Mac
  app 26.38+); SPACE open-source Firecracker sandbox behind Computer (Apache 2.0).
  https://www.perplexity.ai/changelog/ultrafast-computer-models-decisions-api-and-connector-controls (2026-10-19)
- Agent API connectors (GitHub, Slack, Drive, Datadog, Linear, Notion, custom remote MCP), allowed_tools,
  require_approval. Changelog 2026-11-24.
- Code Mode in the Agent API.
  https://www.perplexity.ai/hub/blog/introducing-code-mode-in-the-agent-api (2026-12-03)
- MCP Tasks for the Computer MCP server; require_approval on mcp/connector tools (default no approval).
  https://docs.perplexity.ai/docs/resources/changelog (Oct 2026)

### Raw notes batch 2 (Computer, credits, plans, Comet, security)
- Changelog index: 2026-08-04 Projects with shared files + Brain, Personal Computer for Windows, Model Council;
  2026-08-24 Computer in Email, subagents; 2026-09-21 Effort Mode, Skills Marketplace, Hybrid compute on Mac,
  Side Chat; 2026-10-05 Automations, inline visualizations; 2026-10-19 Ultrafast, connector controls;
  2026-11-06 Teammates, fully local Computer on Mac, Voice mode, Agent Plugins; 2026-11-24 Multiagent, Chrome ext.
  https://www.perplexity.ai/changelog (index, fetched 2026-12-09)
- What is Computer: background/asynchronous execution, condition-based triggers (email, calendar, flight,
  files), scheduled jobs, wide research + parallel web search, sub-agents, connectors (Gmail, Outlook, GitHub,
  Linear, Slack, Notion, Snowflake, Databricks, Salesforce), persistent memory, isolated cloud sandbox,
  sandbox files expire after 30 days inactivity; paid plans, some free accounts get one-time free turns,
  free turns = one agent at a time. https://www.perplexity.ai/help-center/en/articles/13837784-what-is-computer (undated, fetched 2026-12-09)
- Credits: 100 credits = $1; quick fact 15-70, research report 350-950, dashboard 2,400-9,800, app 15,000+;
  Pro = weekly included Computer usage (Light effort only without credits), bonus 4,000; Max 10,000/month
  (+35,000 bonus); Ent Pro 500/month; Ent Max 15,000/month; Ask searches and Comet Search mode use no
  credits; Comet Work mode runs Computer and uses credits; out of credits -> active tasks pause, resume by
  hand; Max spending cap default $200, up to $5,000; Pro cap fixed.
  https://www.perplexity.ai/help-center/en/articles/13838041-how-credits-work-on-perplexity (undated, fetched 2026-12-09)
- Effort mode: Light, Standard, High, Ultra, Multiagent (+Custom); web, iOS 26.38+, Android 2.100+; not in
  Mac/Windows desktop apps (model picker); effort is not a cap on steps/sources/spend; Enterprise admins set
  max/default effort and max speed per role.
  https://www.perplexity.ai/help-center/en/articles/20260917-effort-mode-in-perplexity-computer (2026-09-17)
- Agents cannot see balance; asking "stay under $20" does not enforce; only billing settings cap spend.
  https://www.perplexity.ai/help-center/en/articles/2026120201-how-to-reduce-credit-usage-in-computer-and-teammates (undated, ~2026-12-02 by id)
- Enterprise Computer: admins disable Computer org-wide, manage connectors (org + role), named usage limits,
  usage-based billing off by default. https://www.perplexity.ai/help-center/en/articles/13901210-computer-for-enterprise (undated)
- Deep Research and Model Council are now built-in skills in Computer (web, Pro and Max; not yet in desktop
  and mobile apps); Deep Research can browse, use connectors/skills, run apps to create files; continue into
  slides in same session; picked from + menu or /, or Computer picks; included usage first, then credits;
  choosing a model yourself uses credits. https://www.perplexity.ai/help-center/en/articles/2026102603-deep-research-and-model-council-in-computer (undated, id ~2026-10-26)
- Plans: Free (3 Pro Searches/day, 1 Research query/month, no Comet Assistant agent queries); Pro, Education
  Pro ($10/mo w/ SheerID), Max; Enterprise Pro from $40/mo or $400/yr per seat; Ent Pro limits: 400 Pro
  Search/week, 50 Research/month, 80 Comet Assistant/month, 50 file+app creation/month, 100 upload
  sessions/week; Ent Max 4000/500/800/500/1000; Ent Max 15 videos/month; consumer training opt-out;
  Enterprise data never used for training. Last modified 2026-12-01.
  https://www.perplexity.ai/help-center/en/articles/11187416-which-perplexity-plan-is-right-for-you (2026-12-01)
- Comet Assistant panel: @tab context, parallel errands; context = visible text, headlines, metadata.
  https://www.perplexity.ai/help-center/comet/en/articles/11734688-assistant-panel (undated)
- Comet Android: blue edges when AI in control; review step-by-step actions; only works while app open
  (no background); local storage; Android 12+.
  https://www.perplexity.ai/help-center/comet/en/articles/12875447-comet-for-android-quick-start-and-key-features (undated)
- Control what Comet Assistant can use: Settings > Privacy and security > Comet Assistant (history, navigate,
  interact), block tasks on specific sites; asks before connecting other services; no access to passwords
  or payment data; incognito stops indexing.
  https://www.perplexity.ai/help-center/comet/en/articles/12658082-control-what-comet-assistant-can-use (undated)
- Comet setup: Chromium, most Chrome extensions, Gmail connector, Summarize, AdBlock, Voice mode, keychain.
  https://www.perplexity.ai/help-center/comet/en/articles/11583745-getting-started-with-comet-set-up (undated)
- Comet vs Chrome blog: Mac, Windows, iOS, Android (no Linux); Work mode = agentic browsing on Pro/Max with
  Computer usage/credits; asks before sending, buying, calendar changes; @tab on all plans incl Free; context
  kept 30 days; sync off by default, passphrase-encrypted; classifiers flagged 1.15M injections Sep 2025-Sep
  2026; "no current defense stops every prompt injection".
  https://www.perplexity.ai/hub/blog/comet-browser-vs-chrome (2026-12-01)
- Review (AI Alleyway): free account Assistant could not fill form; Work mode -> upgrade wall; BrowseSafe
  accuracy drop >90% -> ~81% with distractors; reqs Win 10/11 incl ARM, macOS 13+, no Linux/ChromeOS;
  Android 12+ (Nov 2025), iOS 18+ (Mar 2026). https://aialleyway.com/comet-browser-review/ (2026-10-20)
- Review (benchtested): v155 tested on Win 11 Free; almost every free answer pushed to Computer; background
  assistants (Oct 2025); AI data retention on by default for consumers.
  https://benchtested.app/apps/comet/ (2026-10-28)
- Security: Brave indirect injection (reported 2025-07-25, disclosed 2025-08-20, re-reported as not fully
  fixed) https://brave.com/blog/comet-prompt-injection/ (2025-08-20); Brave screenshot injections
  https://brave.com/blog/unseeable-prompt-injections/ (2025-10-21); LayerX CometJacking (rejected as N/A,
  later patched per Perplexity to TIME) https://www.bleepingcomputer.com/news/security/commetjacking-attack-tricks-comet-browser-into-stealing-emails/ (2025-10-03),
  https://time.com/7323827/ai-browsers-perplexity-comet/ (undated, Oct 2025); Perplexity defence-in-depth
  (classifiers, intent reminders, confirmation for email/calendar/orders/unknown user details)
  https://www.perplexity.ai/hub/blog/mitigating-prompt-injection-in-comet (2025-10-22); Trail of Bits audit
  (April 2025 pre-launch; 4 techniques exfiltrating Gmail)
  https://blog.trailofbits.com/2026/02/20/using-threat-modeling-and-prompt-injection-to-audit-comet/ (2026-02-20);
  Zenity PleaseFix/PerplexedBrowser (zero-click calendar invite -> file:// exfiltration, 1Password; hard
  file:// boundary, fixed 2026-02-13; background run showed no warning)
  https://labs.zenity.io/post/perplexedbrowser-perplexity-s-agent-browser-can-leak-your-personal-pc-local-files (2026-03-03),
  https://zenity.io/press-release/zenity-labs-discloses-pleasefix-perplexedagent-vulnerability (2026-03-03);
  Guardio phishing page tuned in <4 min (Mar 2026) per https://octoweb.xyz/blog/is-comet-browser-safe (2026-10-07)

### Raw notes batch 3 (search modes, Labs, pricing, Teammates)
- Deep Research: Pro/Max/Ent; monthly limit, rolling recovery (no single reset date); report as Markdown,
  export PDF/DOCX; web, mobile, desktop; in Computer can browse, use connectors, run apps; model auto-picked,
  choosing a model in Computer costs credits. Last modified 2026-11-19.
  https://www.perplexity.ai/help-center/en/articles/10738684-what-is-research-mode (2026-11-19)
- Pro Search: no longer a toggle, applied automatically in Search up to plan limit; several searches,
  cited answer; can run code for charts on paid plans; falls back to basic search at the limit.
  https://www.perplexity.ai/help-center/en/articles/10352903-what-is-pro-search (undated)
- Deep Research launch: dozens of searches, hundreds of sources, 2-4 min, most tasks under 3 min; export
  PDF/doc or Page. https://www.perplexity.ai/hub/blog/introducing-perplexity-deep-research (2025-02-14)
- Advanced Deep Research: clarifying questions for broad queries, follow-ups while running, live progress
  (sources being read), key findings as it goes, report streams into an editable shareable file, code
  sandbox, uploaded documents. Last modified 2026-11-12.
  https://www.perplexity.ai/help-center/en/articles/13600190-what-s-new-in-advanced-deep-research (2026-11-12)
- Deep Research product page: Search as Code, "thousands of retrieval steps, in parallel", hundreds of
  sources, every claim cited, premium sources Statista/PitchBook/CB Insights, 20+ models, outputs report,
  deck, spreadsheet, dashboard. https://www.perplexity.ai/hub/products/deep-research (undated)
- Labs renamed "Create files and apps" (+ menu, with Deep research, Model council, Learn step by step).
  https://www.perplexity.ai/changelog/what-we-shipped---february-6th-2026 (2026-02-05)
- Asset creation: DOCX, PDF, XLSX, PPTX, HTML apps; preview side panel, version history, export to Google
  Drive; citations on documents only; Pro/Edu/Max/Ent. Last modified 2026-09-01.
  https://www.perplexity.ai/help-center/en/articles/12528830-creating-assets-with-perplexity-overview (2026-09-01)
- Labs guide: App tab + Assets tab; 10+ min self-supervised work at launch (29 May 2025); fragile apps.
  https://perplexityaimagazine.com/perplexity-hub/how-to-use-perplexity-labs/ (2026-12-02); 5-15 min per run
  https://toolchase.com/blog/how-to-use-perplexity/ (2026-05-06)
- Pricing page: Free $0; Pro $17/mo billed annually; Max $167/mo billed annually; "Connect 400+ app
  connectors"; Max "several Model Council runs per month". https://www.perplexity.ai/hub/pricing (fetched 2026-12-09)
- Pro monthly price $20/mo or $200/yr (unchanged with weekly Computer usage) per
  https://howtoai.com/perplexity-pro-weekly-computer-usage/ (2026-11-26); Max $200/mo launched July 2025
  https://techcrunch.com/2025/07/02/perplexity-launches-a-200-monthly-subscription-plan/ (2025-07-02).
  Monthly (non-annual) prices in Dec 2026 not seen on official page: unverified.
- Pro weekly Computer usage: meter in Settings > Usage and credits; Light effort only without credits;
  auto-refill off by default; task stops when meter and credits run out.
  https://www.perplexity.ai/hub/blog/perplexity-pro-now-includes-weekly-computer-usage (2026-11-25)
- Teammates launch: personal agents for long-running work; remember goals, history, files; proactive
  monitoring; work across Slack channels; pass work to each other; separate environment per teammate;
  encrypted credentials; review, take over the desktop, redirect; web first for Max.
  https://www.perplexity.ai/hub/blog/teammates-are-agents-for-complex-ongoing-work (2026-11-04)
- Teammates help: research preview on individual Max, Ent Pro, Ent Max (Pro not included); multi-agent
  orchestration, each agent its own computer; desktop + browser use, take over; proactive monitoring
  (Slack, GitHub, Linear); model choice per teammate; Projects shared context; tag as apps in Slack/GitHub/
  Linear; shared chats read-only for others.
  https://www.perplexity.ai/help-center/en/articles/2026102601-perplexity-teammates (undated, id ~2026-10-26)
- Teammates for Enterprise: only owner changes instructions, approves actions, connects accounts; anyone in
  the Slack channel can stop a task; audit logs; retention.
  https://www.perplexity.ai/help-center/en/articles/2026111701-teammates-for-enterprise (undated, id ~2026-11-17)
- Teammates product page: work 24/7 in background, ping when a decision is yours.
  https://www.perplexity.ai/hub/products/teammates (undated)

---
## Continuation, 11 Dec 2026 (sections appended as researched)

## 5. Connectors
- Help-centre connector collection lists 26 articles: File App Connectors (Pro), Google Drive, Notion, Asana, Jira,
  Confluence, Gmail + Google Calendar, Outlook.com, Microsoft 365, Microsoft Teams, Slack, Box, Dropbox, HubSpot,
  Local and Remote MCPs, Databricks, Linear, GitHub (+ troubleshooting), Snowflake, Salesforce, Apple Health
  troubleshooting, Submit a Connector Proposal, Role-based access control for connectors. Index states no dates.
  https://www.perplexity.ai/help-center/en/collections/18799295-connectors-integrations (undated, fetched 2026-12-11)
- Gmail + Google Calendar: Plugins in sidebar > Connect > Google login > Allow (OAuth). Personal connection (no one
  else in the org can query your inbox). Scopes listed: contacts view/download; calendar view, edit events on all
  calendars, availability; email "read, compose, and send". Only the primary calendar is queried. Creating events
  and sending email from the Assistant needs Comet. Enterprise admins can enable/disable for all users. Plan tiers
  not stated on the page. https://www.perplexity.ai/help-center/en/articles/12168040-connecting-perplexity-with-gmail-and-google-calendar (undated)
- GitHub: Plugins > find GitHub > Connect > authorise on GitHub; personal; separate troubleshooting article and an
  Enterprise article. Agent API id `connector_github`; access limited to what the connected GitHub account permits.
  https://www.perplexity.ai/help-center/en/articles/12275669-github-connector-for-enterprise (undated);
  https://docs.perplexity.ai/docs/agent-api/tools/connectors (undated)
- Slack connector (data into Perplexity) is distinct from the Perplexity Slack app; reported on Pro, Max, Enterprise Pro,
  Enterprise Max, not Free (from a search summary of the article; plan line not re-read directly).
  https://www.perplexity.ai/help-center/en/articles/12167980-using-the-connector-for-slack (undated)
- Snowflake: Pro, Max, Enterprise Pro/Max; User OAuth or service account (from the collection index above).
- MCP: help article "Local and Remote MCPs": local MCPs on the Mac app (Mac App Store build); remote MCP support in
  the consumer app: cached copy said "coming soon", current state NOT confirmed.
  https://www.perplexity.ai/help-center/en/articles/11502712-local-and-remote-mcps-for-perplexity (undated)
  Agent API accepts remote MCP servers with allowed_tools and require_approval (see raw notes above).
- Enterprise: role-based access control for connectors (see raw notes, changelog 2026-10-19). Pricing page says
  "400+ app connectors" (fetched 2026-12-09, above).
- Not found: Google Drive and Notion setup steps read directly (index only); exact Drive scope wording.

## 6. Spaces, Projects and memory
- Spaces were renamed Projects (third-party guides date it 30 Jul 2026, press/guide level; the official article's
  URL still says "what-are-spaces", article title "What are Projects?"). Changelog index entry 2026-08-04: "Projects
  with shared files + Brain" (above).
- Project = persistent, shareable workspace holding searches, Computer tasks, files, instructions, connected tools.
  Files: up to 10,000 files and 5 GB per Project, 100 MB per file, no type restriction; connector-added files are
  one-time copies. Instructions up to 8,000 characters (owner sets after creation). Title 50 chars, description 1,000.
  Contributors: 5 (9,999 if owner is in an org or verified student/educator); roles Owner / Can edit / Can view;
  default invite-only; org-wide sharing Enterprise only; "cannot be made publicly queryable".
  https://www.perplexity.ai/help-center/en/articles/10352961-what-are-projects (undated, fetched 2026-12-11)
- Brain = Project memory, updated daily from conversations and files; owner can toggle auto-update, view/delete
  entries under Sources > Brain; included in Pro and Max, no credits (same page). Personal memory can be used in shared
  Projects unless org settings forbid it (same page / search summary). A third-party guide says Brain runs are billed to
  the Project creator (press/blog level, not confirmed on the official page).
- Account-level Personalization / memory: older launch coverage only (press): https://yourstory.com/ai-story/perplexity-memory-ai-assistants (undated).
  Official page for Personalization settings: not found this pass.
- Local Mac folder in Projects (Mac app 26.38+): see raw notes (changelog 2026-10-19).

## 9. Shopping, payments, email assistant
- Instant Buy: product cards in search results; "Instant Buy" saves details once, order and payment passed to the
  merchant; only merchants supporting agentic checkout; order history under purchases settings; Perplexity Support
  cannot answer product questions. https://www.perplexity.ai/help-center/en/articles/10352906-what-is-instant-buy (undated)
- Instant Buy with PayPal ("Pay with PayPal" at checkout): US; eligible merchants named include Wayfair, Abercrombie &
  Fitch, BigCommerce/Shopware/Wix stores; the 5,000-point reward promo ran 25 Nov-3 Dec and 11-31 Dec 2025 (expired).
  https://www.perplexity.ai/help-center/en/articles/12932923-instant-buy-buy-with-paypal (undated; promo dates 2025)
  PayPal-side description (press/partner): https://newsroom.paypal-corp.com/2025-11-PayPal-and-Perplexity-Launch-Instant-Buy (2025-11)
- Email assistant: Computer in Email (changelog 2026-08-24, index above); Gmail/Outlook connectors; Comet Assistant
  can send email with confirmation (Comet vs Chrome blog, 2026-12-01). A dedicated "email assistant" product page: not found.
- Comet asks before sending, buying and calendar changes (Comet vs Chrome blog, 2026-12-01).

## 1. Search and answers (additions to batch 3)
- Models in Search (snapshot 19 Nov 2026; list changes without notice): GPT-6.2 Sol (Pro, Max), GPT-6.2 Astra (Max),
  Gemini 4 Carbon (Max), Gemini 4 Neon (Pro, Max), Claude (Pro, Max), Claude (Max),
  Claude (Max), Kimi K3, GLM 5.3, Grok 4.7, Nemotron 3.5 Super VL (Pro, Max). Free: "Best" only, no manual
  model choice. "Best" lets Perplexity pick. Computer and Model Council have separate model lists. Sonar not mentioned
  on this page. NOTE: raw notes above say "GPT 6.1 Sol" (Multiagent blog, 2026-11-17); the help page says 6.2: treat
  as a version difference between pages, not resolved.
  https://www.perplexity.ai/help-center/en/articles/10354919-what-advanced-ai-models-are-included-in-my-subscription (snapshot 2026-11-19)
- Sonar (own grounded model) is an API family (sonar, sonar-pro, sonar-reasoning-pro, sonar-deep-research); docs say
  Agent API does not accept Sonar ids. Whether Sonar is still pickable in the consumer app: not found.
  https://docs.perplexity.ai/docs/sonar/models (undated)
- Focus modes / source picker: the home-bar picker is gone; Perplexity "automatically classifies your query and chooses
  sources". Still available: Academic (More > Academic, perplexity.ai/academic, or "use academic sources only"),
  plugins via + > Use a plugin or @, Project files inside a Project. Finance source: not confirmed on this page (older
  guides mention a Finance toggle for SEC filings: undated hub pages, not re-verified). Organization Files retired
  1 Oct 2026. https://www.perplexity.ai/help-center/en/articles/10354759-why-can-t-i-see-focus-mode-on-my-search-bar (undated)
- Premium data: included for all users (Wiley, PitchBook Essentials, CB Insights, Statista, Midpage legal);
  licensed connectors for Pro/Max/Enterprise with partner licence (FactSet, Morningstar, Daloopa, Crunchbase, Coinbase,
  Quartr, Zacks and others; Morningstar needs an MCP licence or Morningstar Direct); connect via Plugins, then @.
  https://www.perplexity.ai/help-center/en/articles/12870803-premium-data-sources (undated)
- Citations: Deep Research "every claim cited" (product page, undated, in batch 3); asset creation: citations on documents
  only (batch 3). Inline-citation behaviour in standard answers: not found on a page read this pass.

## 4. Teammates and Tasks (finished)
- Scheduled "Perplexity Tasks" are now Automations (Computer). Create in plain language on perplexity.ai/automations or
  "run this every morning" in a Computer chat; schedules: every >=15 min, hourly, daily, weekdays, weekly, monthly,
  custom; runs in the cloud, laptop need not be open. Most run in the background with no chat context; tasks that make
  documents, drive a browser, publish sites or need context run attended; if stuck it notifies instead of guessing.
  Conditional triggers: new email (Gmail/Outlook), Slack message or emoji reaction, Calendar event created/updated/
  cancelled, Drive file change, Linear issue activity. Each run uses credits; skipped when out of credits or without
  Computer access; repeated skips pause the task. Dashboard groups Active/Paused/Completed; Run now, Pause, Edit,
  Pin, Delete (permanent). https://www.perplexity.ai/help-center/en/articles/11521526-perplexity-tasks (undated, fetched 2026-12-11)
- Notifications: in-app (default), mobile push (iOS/Android apps), web push, email; set in Settings > Notifications;
  notification links to the task's session; runs that find nothing new stay silent (same page). The credits page
  mentions an email when credits run out and tasks pause (https://www.perplexity.ai/help-center/en/articles/13838041-how-credits-work-on-perplexity, undated).
- Older Tasks (created from normal prompts) vs Computer Automations: separate management paths
  https://www.perplexity.ai/help-center/en/articles/20260710-how-to-delete-scheduled-tasks-perplexity-tasks-vs-computer-scheduled-tasks (undated, id ~2026-07-10; title only seen)
- Teammates: voice mode for teammates on iOS/Android reported 18 Nov 2026 (press, single outlet:
  https://unite.ai/perplexity-brings-voice-controlled-ai-teammates-to-mobile, ~2026-11-18); official changelog 2026-11-06
  lists "Voice mode" (index in batch 2). Teammate-specific notification settings: not found.

## 7. Sharing
- Sessions (threads) are private by default. Share button: Private / Anyone with the link (viewable and reshareable;
  viewers' follow-ups make their own session) / "Anyone in my org with the link" (Enterprise Pro). On Enterprise,
  @-mention shares read access with a notification. Signed-out sessions vanish after 14 days. Export on an answer:
  PDF, Markdown, DOCX. https://www.perplexity.ai/help-center/en/articles/10354769-what-is-a-thread (undated; screenshots from Jul 2025, so the article may be older than the product)
- Computer Markdown outputs render as reports, downloadable as PDF/DOCX. https://www.perplexity.ai/changelog/what-we-shipped--march-27-2026 (2026-03-27)
- Assets: preview side panel, version history, export to Google Drive (batch 3). Deep Research exports PDF/DOCX or Page (batch 3).
- Projects: invite-only, roles Owner/Can edit/Can view, never publicly queryable (section 6).
- Pages (publishable article): a current help article was not found this pass; the 2025 Deep Research blog mentions "Page".
- Bulk export of all threads: not found (forum feature request only).

## 8. Voice, mobile, Assistant, phone, SMS
- Voice mode: iOS voice icon in the input box; reported move to OpenAI gpt-live-1 on Mac and web on 28 Oct 2026, Pro and Max
  only (press: https://cryptobriefing.com/perplexity-voice-mode-openai-gpt-live-1/, ~2026-10-28, single outlet).
  Changelog 2026-11-06 lists Voice mode (batch 2). Comet also has Voice mode (batch 2).
- Mobile Assistant (device actions): help article lists apps: Email (write only), Messages (write only), Safari (only
  opens specific sites such as OpenTable, Amazon), Settings (limited), Browser, Phone, Spotify, YouTube/YouTube Music,
  Uber, Clock. Platforms and date not stated on the page (links point to iOS/Android articles). So: it drafts email and
  messages; sending is not stated. https://www.perplexity.ai/help-center/en/articles/10452641-which-apps-is-the-perplexity-assistant-able-to-use (undated; looks like a 2025 article)
- Samsung: Perplexity integrated at system level on Galaxy S26 (reminders, calendar entries) per a Perplexity blog
  (title seen only in search: not opened) ; Motorola partnership: assistant on Motorola phones (press-level detail:
  send emails, reminders, rides, reservations). https://www.perplexity.ai/hub/blog/announcing-our-global-partnership-with-motorola (undated); Samsung support page https://www.samsung.com/us/support/answer/ANS10010357/ (undated)
- WhatsApp: a Perplexity AI contact existed (2025 press, https://www.peoplematters.in/article/technology/perplexity-ai-debuts-on-whatsapp-next-stop-voice-videos-more-45402, undated); current status not found.
- Phone calls (Perplexity placing calls) and SMS (sending): not found. Teammates run in CarPlay (batch 1/changelog 2026-11-24).
- Mobile app Teammates, Comet iOS (changelog 2026-03-27), Comet Android (batch 2). Effort mode on iOS 26.38+, Android 2.100+ (batch 2).

## 11. Security, privacy, enterprise (partial; more below)
- SOC 2 Type II (Help Centre), ISO/IEC 27001:2022 and PCI DSS cited on the security page; SSO via IdP; SCIM, audit logs,
  custom retention are "premium": need 50+ Enterprise Pro seats or at least one Enterprise Max seat; org data never
  used for training; session files deleted after 7 days per Help Centre vs "up to 1 day" auto-deletion on marketing page
  (conflict, not resolved); zero data retention: not found.
  https://www.perplexity.ai/help-center/en/articles/10352973-what-is-enterprise-pro (undated, title from search);
  https://www.perplexity.ai/hub/security (undated); https://www.perplexity.ai/help-center/en/articles/12310544-what-is-enterprise-max (undated)
  (these three pages were seen only through search summaries, not opened)

## 2. Labs: reports, dashboards, spreadsheets, apps, hosting
- Labs launched 29 May 2025 for Pro: reports, spreadsheets, dashboards, simple web apps, charts, images, CSV, code,
  basic slides/sites; assets under an "Assets" tab; "develop and deploy simple interactive web apps directly below your
  query" (no other hosting described). https://www.perplexity.ai/hub/blog/introducing-perplexity-labs (2025-05-29)
- Labs was renamed "Create files and apps" (2026-02-05, batch 3), and its work now sits under Computer. Outputs listed
  in Computer: reports, dashboards, apps, files (credit costs in batch 2); formats DOCX, PDF, XLSX, PPTX, HTML apps (batch 3).
- Hosting: Computer publishes websites/full-stack apps either to a Perplexity-hosted pplx.app URL (customisable;
  re-publish keeps the URL; visibility private / organisation / specific people / public; org-published defaults to
  org-only, consumer-published defaults to public; non-authorised visitors can request access) or through the Vercel
  connector ("Publish with Vercel", custom domain). Org admins can disable public publishing in Organization Settings >
  Computer (this also removes the Vercel option). Web only; no plan or quota stated.
  https://www.perplexity.ai/help-center/en/articles/20260711-publishing-your-website-to-the-web (undated, id ~2026-07-11)
  Persistent .pplx.app URLs first reported in changelog 2026-05-04: https://www.perplexity.ai/changelog/improved-computer-models-and-enterprise-updates---may-4-2026 (2026-05-04; seen in search summary only)
- Spreadsheet/dashboard publishing on their own: not found.

## 3. Comet (additions to batch 2)
- Agentic actions / asks first: Comet asks before sending, buying, calendar changes (Comet vs Chrome blog 2026-12-01);
  Assistant can send email and create calendar events through the Gmail/Calendar connector (help article, undated, section 5);
  Android shows blue edges while AI controls and only runs with the app open (batch 2). Free accounts: Work mode
  behind an upgrade wall (review, batch 2).
- Security fixes and defences: BrowseSafe (open-weight injection detector, Qwen3-30B-A3B, F1 90.4% on a 14,719-item
  bench; Dec 2025) https://huggingface.co/perplexity-ai/browsesafe (undated card; date from press);
  BrowseSafe++ (2 Nov 2026): benchmark of 38,675 page pairs, BrowseSafe-Guard 0.8B detectors (~94.84% F1 text);
  Perplexity itself reports that adaptive attackers succeeded on at least 79% of tasks against five of seven agents,
  and 84.2% (vs 93.6% without) even with Guard in front; "no detection model is a silver bullet". The post does not
  say Guard is deployed in Comet; it says Comet's own detector flagged 1.15M injections Sep 2025-Sep 2026.
  https://perplexity.ai/hub/blog/browsesafe-plus-plus (2026-11-02)
- Earlier incidents and fixes are in batch 2 (Brave, LayerX, Trail of Bits, Zenity; Zenity fix 2026-02-13).
  Chrome extension in Chromium browsers has per-site permissions (batch 1).

## 10. Plans and limits (additions)
- Pricing page (fetched 2026-12-11): Free $0 (search with citations, basic models, limited daily use); Pro $17/mo billed
  annually (Computer access, 4,000 bonus credits, Deep Research, model selection, document and app creation); Max
  $167/mo billed annually (10,000 monthly credits, 35,000 bonus credits, priority access). Monthly (non-annual) prices
  not shown; $20 and $200 seen only in press/blog (batch 3). https://www.perplexity.ai/hub/pricing (undated, ©2026)
- Enterprise Max: $325 per seat per month or $3,250 per seat per year (direct card billing); 15,000 Computer credits per
  seat per month (Enterprise Pro 500); 40,000 one-time bonus (limited time); 1,000 file uploads/week (Pro 100); Model
  Council, Brain, early access; SCIM, audit logs, data retention, Insights dashboard.
  https://www.perplexity.ai/help-center/en/articles/12310544-what-is-enterprise-max (undated)
- Enterprise Pro price and limits: batch 2 ($40/mo or $400/yr per seat; 400 Pro Search/week etc.).
- Teammates: Max and Enterprise only (batch 3). Credits/spend caps: batch 2.
- Model Council on Max: "several runs per month" (batch 3 pricing note). Free: no Comet Assistant agent queries (batch 2).

## 11. Security, privacy, enterprise controls (finished)
- Security page: SOC 2 Type 2, ISO/IEC 27001:2022, PCI DSS, GDPR-compliant, "HIPAA-aligned safeguards", EU AI Act badge;
  no customer data on workstations/laptops/removable media; AWS IAM + SSO with MFA, just-in-time access, access reviews
  twice a year, separate AWS accounts for production/staging, Cloudflare DDoS/WAF/rate limiting. The page was only read
  to character 100,000 of 120,702; retention, training and sub-processor sections not read. Trust Center is trust.perplexity.ai
  (not opened). https://www.perplexity.ai/hub/security (undated; mentions a 2026 institute)
- Enterprise admin: SSO (SAML), SCIM, audit logs, configurable retention, role-based access, connector permissions,
  Computer on/off org-wide, publishing controls (sections 4, 5, 2). Premium admin features need 50+ Enterprise Pro
  seats or one Enterprise Max seat. Attached files deleted after 7 days on all Enterprise plans (Enterprise Max
  article); the marketing page's "up to 1 day" option is not reconciled. Enterprise data never used for training
  (batch 2, plans page 2026-12-01). Consumer training opt-out exists; consumer AI data retention on by default (batch 2, review).
- Organization Files retired 1 Oct 2026 (section 1). Sandbox files expire after 30 days of inactivity (batch 2).
- Zero data retention: not found. HIPAA BAA availability: not found (only "aligned safeguards").

## Items needing a second look (not verified this pass)
- Perplexity Pages (publishable article), Personalization/memory settings page, Finance (SEC) source toggle today, WhatsApp
  bot status, Samsung/Motorola details, Sonar in the consumer picker, remote MCP in consumer app, Teammates notification
  settings, security page sections after char 100,000.
- The Assistant-apps help page contained text addressed to automated readers about how to search/cite it; it was ignored.

## Parity checklist
feature — what Perplexity does (one phrase) — source
- Cited web answers (Search) — auto-picks sources and models, cited answer; Pro Search applied automatically up to plan limit — https://www.perplexity.ai/help-center/en/articles/10352903-what-is-pro-search (undated)
- Deep Research — multi-step report with citations, exports PDF/DOCX, now a built-in Computer skill — https://www.perplexity.ai/help-center/en/articles/10738684-what-is-research-mode (2026-11-19)
- Model choice — Best (auto) plus GPT-6.2, Gemini 4, Claude 5.5/another model, Kimi K3, GLM, Grok 4.7 by plan — https://www.perplexity.ai/help-center/en/articles/10354919-what-advanced-ai-models-are-included-in-my-subscription (snapshot 2026-11-19)
- Model Council — several models answer independently, shows agreement — https://www.perplexity.ai/hub/blog/introducing-computer-multiagent (2026-11-17)
- Effort levels — Light/Standard/High/Ultra/Multiagent controls on Computer — https://www.perplexity.ai/help-center/en/articles/20260917-effort-mode-in-perplexity-computer (2026-09-17)
- Multiagent — lead agent coordinates up to 16 agents on different models — https://www.perplexity.ai/changelog/multiagent-teammates-on-mobile-and-chrome-extension (2026-11-24)
- Source selection — automatic; Academic page, plugins via @, Project files — https://www.perplexity.ai/help-center/en/articles/10354759-why-can-t-i-see-focus-mode-on-my-search-bar (undated)
- Premium data — Wiley, PitchBook, CB Insights, Statista, Midpage included; FactSet etc. via licence — https://www.perplexity.ai/help-center/en/articles/12870803-premium-data-sources (undated)
- File/app creation — DOCX, PDF, XLSX, PPTX, HTML apps with versions and Drive export — https://www.perplexity.ai/help-center/en/articles/12528830-creating-assets-with-perplexity-overview (2026-09-01)
- Labs — early (May 2025) reports/dashboards/apps mode, since renamed Create files and apps — https://www.perplexity.ai/hub/blog/introducing-perplexity-labs (2025-05-29)
- Website/app publishing — pplx.app hosting or Vercel, visibility controls, admin off-switch — https://www.perplexity.ai/help-center/en/articles/20260711-publishing-your-website-to-the-web (undated)
- Computer — cloud agent with sandbox, sub-agents, connectors, persistent memory, credits — https://www.perplexity.ai/help-center/en/articles/13837784-what-is-computer (undated)
- Credits and spend caps — 100 credits = $1, plan allowances, billing-level caps only — https://www.perplexity.ai/help-center/en/articles/13838041-how-credits-work-on-perplexity (undated)
- Automations (scheduled tasks) — recurring cloud runs, >=15 min, plus event triggers — https://www.perplexity.ai/help-center/en/articles/11521526-perplexity-tasks (undated)
- Notifications — in-app, mobile push, web push, email; quiet when nothing new — https://www.perplexity.ai/help-center/en/articles/11521526-perplexity-tasks (undated)
- Teammates — persistent role agents with own computer, approvals, schedules; Max and Enterprise — https://www.perplexity.ai/hub/blog/pre-built-teammates-get-work-started-faster (2026-12-07)
- Teammates in Slack/GitHub/Linear — tag as apps, proactive monitoring — https://www.perplexity.ai/help-center/en/articles/2026102601-perplexity-teammates (undated)
- Comet browser — Chromium AI browser on Mac, Windows, iOS, Android, no Linux — https://www.perplexity.ai/hub/blog/comet-browser-vs-chrome (2026-12-01)
- Comet Assistant — side panel, @tab context, parallel errands, privacy toggles — https://www.perplexity.ai/help-center/comet/en/articles/11734688-assistant-panel (undated)
- Comet confirmations — asks before sending, buying, calendar changes — https://www.perplexity.ai/hub/blog/comet-browser-vs-chrome (2026-12-01)
- Chrome extension — Chromium side panel with per-site permissions and Take control — https://www.perplexity.ai/changelog/multiagent-teammates-on-mobile-and-chrome-extension (2026-11-24)
- Prompt-injection defence — classifiers, intent reminders, BrowseSafe detector, admitted not fully solved — https://perplexity.ai/hub/blog/browsesafe-plus-plus (2026-11-02)
- Gmail and Calendar connector — OAuth via Plugins, read/compose/send mail, edit events, primary calendar only — https://www.perplexity.ai/help-center/en/articles/12168040-connecting-perplexity-with-gmail-and-google-calendar (undated)
- Other connectors — Drive, Notion, Slack, GitHub, Linear, Jira, Confluence, Box, Dropbox, HubSpot, Snowflake, Salesforce, Databricks, Outlook, Teams — https://www.perplexity.ai/help-center/en/collections/18799295-connectors-integrations (undated)
- MCP — local MCP on Mac app; Agent API takes remote MCP with approvals; consumer remote MCP unconfirmed — https://www.perplexity.ai/help-center/en/articles/11502712-local-and-remote-mcps-for-perplexity (undated)
- Connector admin control — role-based access and org-level enable/disable — https://www.perplexity.ai/changelog/ultrafast-computer-models-decisions-api-and-connector-controls (2026-10-19)
- Projects (ex-Spaces) — shared workspace, 10,000 files/5 GB, 8,000-char instructions, 5 contributors — https://www.perplexity.ai/help-center/en/articles/10352961-what-are-projects (undated)
- Brain memory — daily-updated project memory, viewable and deletable — https://www.perplexity.ai/help-center/en/articles/10352961-what-are-projects (undated)
- Self-improving skills — Brain skills on by default for eligible US Max, can be turned off — https://www.perplexity.ai/changelog/multiagent-teammates-on-mobile-and-chrome-extension (2026-11-24)
- Share links — Private or anyone-with-link (org-link on Enterprise Pro) — https://www.perplexity.ai/help-center/en/articles/10354769-what-is-a-thread (undated)
- Export — PDF, Markdown, DOCX from an answer — https://www.perplexity.ai/help-center/en/articles/10354769-what-is-a-thread (undated)
- Voice mode — Pro/Max voice conversations on web, Mac, mobile; Comet voice — https://www.perplexity.ai/changelog (index, fetched 2026-12-09)
- Mobile Assistant — drafts email/messages, opens limited sites, Spotify/Uber/Clock actions — https://www.perplexity.ai/help-center/en/articles/10452641-which-apps-is-the-perplexity-assistant-able-to-use (undated, likely 2025)
- Phone calls / SMS sending — not found — n/a
- Shopping (Instant Buy) — in-chat checkout with supporting merchants, PayPal option, US — https://www.perplexity.ai/help-center/en/articles/10352906-what-is-instant-buy (undated)
- Email assistant — via Gmail/Outlook connectors and Computer in Email; no standalone product found — https://www.perplexity.ai/changelog (index, fetched 2026-12-09)
- Plans — Free $0, Pro $17/mo annual, Max $167/mo annual, Enterprise Pro $40, Enterprise Max $325/seat/mo — https://www.perplexity.ai/hub/pricing (fetched 2026-12-11); https://www.perplexity.ai/help-center/en/articles/12310544-what-is-enterprise-max (undated)
- Enterprise controls — SSO, SCIM, audit logs, retention, role permissions, Computer off-switch — https://www.perplexity.ai/help-center/en/articles/13901210-computer-for-enterprise (undated)
- Compliance — SOC 2 Type 2, ISO 27001, PCI DSS, GDPR — https://www.perplexity.ai/hub/security (undated)
- Training on data — Enterprise never; consumer opt-out available — https://www.perplexity.ai/help-center/en/articles/11187416-which-perplexity-plan-is-right-for-you (2026-12-01)
- Agent API — connectors, MCP, Code Mode, require_approval — https://www.perplexity.ai/hub/blog/introducing-code-mode-in-the-agent-api (2026-12-03)
