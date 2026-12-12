## Status: committed (3 commits on `ccr-7b6d230e-z77qst-writing`, not pushed)

| SHA | Commit | Files |
|---|---|---|
| `6b51cab` | `feat(writing): documents store, routes and AI actions` | 14: `backend/writing/*`, `backend/api/main.py`, `backend/tadbir/lisan.py`, `backend/requirements.txt`, `pyproject.toml`, `tests/test_writing.py`, `docs/api-reference.md`, `docs/openapi.json`, `docs/writing.md`, `.forge/decisions.md` |
| `dbd4721` | `feat(writing): editor, list and Save as document` | 23: `frontend/` package files, `.size-limit.json`, router, `index.css`, `ChatMessage.tsx`, `ChatThread.tsx`, `src/features/writing/*`, `WritingPage.tsx`, `WritingEditorPage.tsx`, `e2e/mock-server.mjs`, `e2e/writing.spec.ts` |
| `d15ba5e` | `docs(writing): changelog, CLAUDE.md and DESIGN.md` | 3: `CHANGELOG.md`, `CLAUDE.md`, `DESIGN.md` |

- **Totals:** 40 files, +5709 / −12 against 8800c5a, and the working tree is clean.
- **Trailers:** each commit ends with both lines, checked by grep (2 of 2 in each).
- **Files left out:** `.forge/state.md` and `node_modules` are not in any commit.
- **Gate:** `forge precommit` passed for each set. Set 1 printed `✓ staged changes pass (14 file(s), warn)` and set 3 printed `✓ staged changes pass (3 file(s), warn)`. Set 2 printed one warning, which does not block: `[completeness] code staged with no doc/state artifact`, then `→ allowed (warn mode)`. Its docs are commit 3.
- **Probe:** before each commit, the lead's probe (the gate's `hasSecret && redactSecrets !== l` rule over staged added lines) printed nothing for set 1 (14 files), set 2 (23 files) or set 3 (3 files). I ran it with the default options and with `entropy: true`.

### The commit gate: what happened and the fix

1. **Refused twice.** Before the lead's decision, `forge precommit` refused the backend commit twice with the same finding: `✗ [secret] staged added lines look like a credential in: tests/test_writing.py`. Under the hard rule I stopped and reported it. I never used `FORGE_COMMIT_GATE=0` or `--no-verify`.
2. **The cause.** ForgeKit's detector over every added line flagged one line, `tests/test_writing.py:311`: `calls.append({... "max_tokens": max_tokens})` redacts to `"max_tokens": [REDACTED]`. ForgeKit's `KEYISH` matches `token` anywhere in a key, so a value of 8 or more characters assigned to a key ending in "tokens" reads as a credential. It is a false positive: there is no secret. My first fix moved the HOSTILE fixture's base64 `data:` payloads to run-time `base64.b64encode`. It was harmless (the document is byte-for-byte the same) but beside the point, because line 311 was there both times.
3. **Correction: my proposed fix would not have passed.** My first report proposed `calls.append(dict(..., max_tokens=max_tokens))` and said that with it the scanner would flag nothing. I had not run the rule on that form. The lead did, and it is refused too: `max_tokens=[REDACTED]`. Any key ending in "tokens" that is assigned a value trips the rule.
4. **Applied at the lead's decision.** The call recorder now stores the limit under a key that is not a credential word: `calls.append({"system": system, "user": user, "task": task, "limit": max_tokens})`. No assertion read `["max_tokens"]`. The recorder's readers use only `system`, `task` and the number of calls (lines 442–471, 552–593), so the tests check exactly what they checked before. ForgeKit and its config were not changed.
