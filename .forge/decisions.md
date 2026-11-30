# Decisions

Append-only — supersede an old choice with a NEW entry (`forge decide`), never an edit.

- **D-0001** (2026-11-29): Harness Engineering port: build the harness's behaviours into MIZAN's own gate and loop, never harness.py as a second loop (it would bypass Amanah, Sakk, Satr, Iqtisad, approvals)
- **D-0002** (2026-11-29): New MCP connectors default to ask (default_policy ask); older connectors keep allow — owner's choice 2026-11-29
- **D-0003** (2026-11-29): FyroDB not adopted in MIZAN — no Redis/PostgreSQL to replace, its vector search needs client-side embeddings, single maintainer with only a :latest image and no TLS; revisit when a cache is needed
- **D-0004** (2026-11-30): AG-UI in MIZAN: POST /api/agui runs the web chat's own turn (no second loop) with approvals held and returned as AG-UI 1.0 interrupts; plus an AG-UI client so MIZAN agents can call outside AG-UI agents; ag-ui-protocol pinned 1.0.0 — owner's choice 2026-11-30
- **D-0005** (2026-11-30): DFly2 (speculative-decoding drafter for DeepSeek-V4.1-Flash, Apache-2.0) not adopted now — MIZAN calls hosted models and its own models only score; adopt as a vLLM serving setting when MIZAN self-hosts DeepSeek V4.1 Flash on GPUs and vLLM ships DFly2 support — owner's choice 2026-11-30
- **D-0006** (2026-11-30): Document intelligence built on MIZAN's own queue, Tadbir and SQLite (not LangGraph/Celery/Redis/Postgres, a second orchestrator and database): queue reliability first (leases, heartbeat, retries for safe tasks, idempotency, timeouts), then documents with schema extraction grounded in the source and rule validation — owner's choice 2026-11-30
- **D-0007** (2026-11-30): Context compaction: all missing parts — tool results kept per run with id + stub and a read-back tool, a summary every N steps by the cheapest model (flat window for every provider), Katib written step by step with continue-from-record that never repeats a step — owner's choice 2026-11-30
- **D-0008** (2026-11-30): Organ-Agents (arXiv 2508.14357) not built as medicine — credentialed MIMIC-IV data, GPU training, harm from unvalidated clinical predictions; instead the pattern without medicine: coupled specialist agents that each model one part of a system plus what-if runs, design proposed before building — owner's choice 2026-11-30
