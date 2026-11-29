# Decisions

Append-only — supersede an old choice with a NEW entry (`forge decide`), never an edit.

- **D-0001** (2026-11-29): Harness Engineering port: build the harness's behaviours into MIZAN's own gate and loop, never harness.py as a second loop (it would bypass Amanah, Sakk, Satr, Iqtisad, approvals)
- **D-0002** (2026-11-29): New MCP connectors default to ask (default_policy ask); older connectors keep allow — owner's choice 2026-11-29
