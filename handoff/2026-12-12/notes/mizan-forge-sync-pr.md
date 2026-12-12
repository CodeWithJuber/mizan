## What and why

ForgeKit 2.6 adds a plan gate for Claude Code: a `PermissionRequest` hook that lets a session leave plan mode only after a person approves the plan (in the chat prompt, with `forge harness plan approve`, or in `forge dash`). It decides nothing else. This change:

- adds that hook to `.claude/settings.json`, written like the other entries: it calls only the installed `forge` CLI (`command -v forge … || exit 0`), never a repository script;
- documents it in `docs/forgekit.md`, together with a fresh-clone note: run `forge brain` before `forge sync`, otherwise ForgeKit up to 2.6.0 drops AGENTS.md's "Project memory" block, because the brain index it reads is generated and gitignored (fixed upstream in CodeWithJuber/forgekit#391);
- adds a CHANGELOG line under [Unreleased].

`.claude/settings.json` is an agent hook file, so `scripts/ci/agent-config-guard.sh` will ask for the owner's authorship or the `agent-config-reviewed` label. The guard lists exactly that file.

## How it was checked

- `forge verify --base origin/main` (ForgeKit 2.6.0, `MIZAN_DATA_DIR` in a temporary directory): **PASS**, exit 0.
- `forge precommit`: passes. `forge docs sync`: nothing stale.
- `bash scripts/ci/agent-config-guard.sh` against the diff: lists `.claude/settings.json`, as expected.
- The gitleaks generic-rule stand-in over `origin/main..HEAD`: 0 hits.
- `.claude/settings.json` parses as JSON; the new hook exits 0 when `forge` is missing.

## Checklist

- [x] The tests, lint and typecheck pass locally (`forge verify` runs them; no Python or frontend code changed).
- [x] A change in behaviour updates its document under `docs/` (`docs/forgekit.md`).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (none added).
- [ ] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which: written by Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
