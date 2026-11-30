# Decisions

Append-only — supersede an old choice with a NEW entry (`forge decide`), never an edit.

- **D-0001** (2026-11-29): Harness Engineering port: build the harness's behaviours into MIZAN's own gate and loop, never harness.py as a second loop (it would bypass Amanah, Sakk, Satr, Iqtisad, approvals)
- **D-0002** (2026-11-29): New MCP connectors default to ask (default_policy ask); older connectors keep allow — owner's choice 2026-11-29
- **D-0003** (2026-11-29): FyroDB not adopted in MIZAN — no Redis/PostgreSQL to replace, its vector search needs client-side embeddings, single maintainer with only a :latest image and no TLS; revisit when a cache is needed
- **D-0004** (2026-11-30): AG-UI in MIZAN: POST /api/agui runs the web chat's own turn (no second loop) with approvals held and returned as AG-UI 1.0 interrupts; plus an AG-UI client so MIZAN agents can call outside AG-UI agents; ag-ui-protocol pinned 1.0.0 — owner's choice 2026-11-30
