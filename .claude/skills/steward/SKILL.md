---
name: steward
description: How to look after pull requests in this repository during a /ship or /steward watch and for PR Steward. Read before pushing a fix.
---

# Looking after pull requests here

<!-- forge:begin -->
## Before every push

Watch pushes run with git hooks turned off, so this repository's commit gates do not run
on their own. Run them yourself before each push:

1. `forge verify` — the verdict must be PASS. INCOMPLETE and NOT_CONFIGURED are not a pass.
2. `forge precommit` on the staged change — it stops a leaked secret.
3. This repository's own test and lint commands.

If the same check fails twice for the same reason, stop and report it instead of pushing
another attempt. Never weaken or skip a test to turn a check green.
<!-- forge:end -->
