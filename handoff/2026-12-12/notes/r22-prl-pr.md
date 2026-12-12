## What and why

Connectors were all or nothing. Every connector a person added was on in every chat. The model for a message was a free text box, and a wrong name failed only after the chat had started. MIZAN listed only a few official apps. An API without an MCP server could not be connected at all.

- **Switch connectors per chat.** A plug button beside "+" in the composer lists this chat's connectors, each with a switch. It also has two shortcuts: **Add connectors** and **Manage connectors**. A connector switched off is neither offered nor run in that chat. The server enforces this, including for sub-agents. Other chats are not affected. Before the first message the panel says to send one first.
- **Pick the model.** The "+" menu and the coding status bar list the models this server can call, with search and the price in words ("Price unknown" when it is not known). The server checks the chosen model, and a project's default model, before anything is saved. A name that is not a model, a model its provider does not list, or a provider not set up here is refused with a plain message (422 `model_invalid`, `model_unknown`, `model_not_configured`).
- **More official apps.** Ten more apps are offered: Gmail, Google Calendar, Google Drive, Slack, Asana, Zapier, Canva, HubSpot, Box and Dropbox. Each says how MIZAN signs in: "signs in by itself" (the vendor registers MIZAN as a client) or "needs a client you make first". Each address was checked against the vendor's own documentation on 11 Dec 2026. Microsoft 365 and Instagram are left out: neither has an official server MIZAN can point at.
- **APIs from an OpenAPI document.** In Add connector → API, a person gives an OpenAPI 3.0 or 3.1 document, by address or as a file (up to 2 MB), and an optional key. Each operation becomes a tool, up to 100. **Read again** re-reads the document, holds what changed and shows "What changed".
- **One search.** Settings → Connectors has one search over your own connectors, the official apps and the MCP Registry. Each card says in plain words which tools look things up, which change something and which are held. **Set up** opens the form already filled in.

### What always asks
- Every API operation other than GET or HEAD asks before it runs. When nobody is watching (a schedule or a watcher) it is held. With no one to ask it is refused.
- A tool whose description, schema or request mapping changed is held until the person trusts it again. That includes what **Read again** finds changed.

### What a connector's document can never do
- **Change where calls go.** The server address is fixed when the connector is made, and Read again keeps it. Every path stays under that address. `..`, `..;x` and their encoded forms are refused, in the document and in the model's values.
- **Reach a private address or plain http.** Every fetch and call is https to a public address through MIZAN's pinned transport. A redirect is reported, not followed.
- **Pull in anything else.** A `$ref` is followed only inside the document. YAML anchors, aliases and tags are refused.
- **See or replace the key.** The key header is set last. An argument named like it, `Authorization` or an `apiKey` scheme is never offered. The API sees exactly one key.
- **Steer the request.** The model may not set routing headers: `X-Forwarded-*`, `Forwarded`, the method-override headers, `X-Amz-Security-Token`, or framing headers.
- **Pass a change off as a read.** Whether a tool is a read comes only from its HTTP method.
- **Stall the server.** The document is read in a separate process: 5 s of CPU, 1 GiB of memory and 15 s of wall time. Two documents are read at a time, one per person. A document that is too big, too deep or too slow gets a typed 422 (`too_large`, `too_deep`, `too_many_operations`, `too_slow`, `too_costly`). A busy reader answers 429 `reader_busy`.
- **Give instructions.** Tool descriptions are scanned by Amanah, and what an API answers is treated as outside text.

### What the owner must do
- **OAuth clients.** These apps need a client you make first: Gmail, Google Calendar, Google Drive, Slack, Asana, Canva, HubSpot, Box and Dropbox. Before people can use one, create its OAuth client at the vendor.
  - Use the return address `<MIZAN's address>/api/connectors/oauth/callback` and the scopes the preset lists. A person then enters the client ID and secret in the form.
  - Google: a Cloud project with the Gmail, Calendar or Drive MCP APIs turned on.
  - Slack: an internal app.
  - Box: an administrator turns on the Box MCP server.
- **https for Vercel.** Signing in by client metadata (Vercel) needs MIZAN on https.
- **Code page budget.** The Code page is at 34.55 kB of its 35 kB budget. The next change there needs a budget decision.

### Known gaps left open
- **OpenAPI tools:**
  - Request bodies that are not JSON are left out of the tools, and so are cookie parameters.
  - The approval card for an API call shows the general connector reason, not "POST /pets on Pet store".
  - Below a schema that refers to itself, MIZAN accepts any value and leaves the check to the API.
  - A header the document declares twice, in different case, reaches the model as two arguments. The sealed key still replaces either.
- **Switches and models:**
  - A held action decided later runs outside its chat, so that chat's switches do not apply to it. The person allowed that exact call.
  - A project's default model is checked after the chat row is created. So a new chat whose first message is refused that way stays in the list, empty.
  - A model with no known price may be picked. Charging it follows Iqtisad's existing rule.
- **Account deletion.** It does not yet erase a person's switches file (`private/<sha256(owner)>/chat_connectors.json`). That lands with the account screens.
- **Untested live.** The "needs a client you make first" apps have not been tested live, because they need the owner's clients first.
- **Not from this change:**
  - `tests/test_chat_sse.py::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools` depends on test order. It stubs the `workspace` package without a path, so it fails when run alone, and with `MIZAN_DATA_DIR=/proc/mizan-nope`. It fails the same way on the base branch.
  - `tests/test_workspace_forgekit.py::test_the_command_runs_the_real_forgekit_and_changes_no_file` fails under `pytest -n 2` on main too.

### Libraries and data sources
- **No new dependency.** The OpenAPI reader is MIZAN's own code on libraries the project already uses. Versions were read from the installed packages on 11 Dec 2026:
  - PyYAML 6.0.3 (MIT), safe loader only;
  - jsonschema 4.26.0 (MIT);
  - Pydantic 2.14.4 (MIT);
  - httpx2 2.13.1 (BSD-3-Clause), the pinned transport;
  - mcp 2.3.0 (MIT).
- **Libraries considered and not used** (checked on PyPI on 11 Dec 2026, D-0246):
  - openapi-spec-validator 0.9.0 (Apache-2.0) and prance 26.7.19.0 (MIT-like) both fetch remote references;
  - openapi-pydantic 0.6.0 (MIT) has no resolver.
- **Frontend.** No new package. The browser test uses @axe-core/playwright 4.14.0 (MPL-2.0), already a dev dependency.
- **Data.** Each app's address and sign-in method was read on 11 Dec 2026 from the vendor's documentation and its `/.well-known/oauth-authorization-server`. Only addresses and scope names are kept, with the date in each preset's `checked` field (`docs/connectors.md`). The MCP Registry (v0.1) is searched live, as before.

Decisions: D-0242 to D-0248 in `.forge/decisions.md`.

## How it was checked

**Independent review, three passes.** A review agent saw only the diff, the brief and the test results, and probed with no network.
1. `0f9f4fb` (the feature, `415ec59`…`0f9f4fb`): **BLOCK.**
   - The block: reading an OpenAPI document was CPU work on the server's only event loop. A 15 KB document took 13 s and a 2 MB YAML document 14.5 s, and in that time no chat, approval or health check answered.
   - Two should-fix items: a deeply nested schema gave a 500, and the model could send its own value for the key header by writing its name in another case.
   - Fixed test-first in `a492b1d`. The document is now read in a separate, bounded process. A deep document gives `too_deep`. The key header is set last, and an argument named like it is never offered.
   - The same commit fixed the five notes: a path leaving the base path, routing headers, a pin that now covers the request mapping, the project's default model being checked, and description sizes.
2. `a492b1d`: **ALLOW.**
   - During both hostile reads the event loop never paused more than 0.051 s.
   - The process limits held, and 20 stuck readers ended `too_slow` with nothing left behind.
   - Five notes, each closed:
     - `..;` path segments: fixed in `bf7ef54`;
     - a few `x-` headers still settable: fixed in `bf7ef54`;
     - a reader's own child processes outliving it: fixed in `bf7ef54`, which now stops the whole process group;
     - an empty chat row after a refused project default: documented as a known limit;
     - a self-referencing schema left unchecked: documented as a known limit.
3. `e808534` (stacked on share links), `bf7ef54` (the notes) and `dbc3730` (the composer): **ALLOW.**
   - `..;` was refused in seven forms, and the header list holds in any case.
   - After a kill no child process was left (40 before).
   - The switch is enforced on the server, per chat and per owner.
   - The picker cannot get past the server's model check.
   - No connector name is rendered as HTML.

`a8dd86c` only renumbers decisions. `1c35cc2` merges the share-links branch's final tip and resolves one CHANGELOG conflict, keeping both sides. The reviewer did not see either; the builder's checks below cover them.

**Tests, and what failed first:**
- **Backend:**
  - `tests/test_connector_switches.py` (8 tests) failed first on the missing module, then with 404s for the missing routes, then on the missing Mahw hook.
  - `tests/test_model_choice.py` (14) failed first on the missing module. The stream then answered 200 instead of 422 until the check was added.
  - `tests/test_connector_presets.py` (6) all failed first.
  - One new test in `tests/test_dynamic_tool_catalog.py` fails when the switch filter is removed. An ordinary chat still sends only `mizan_discover_tools`.
- **`tests/test_openapi_connector.py` (70):**
  - The first 16 cases were written after the reader, so they were never seen failing.
  - The review fixes were test-first, with 38 failing before the fix. For example, "another request waited 13.8 s behind the document", and an API that answered 401 because two keys were sent.
  - The last notes were test-first too: 10 failed first, including "a process the reader started outlived it".
- **Changed setup only.** Two existing tests now set up a provider for the model they send, because the model is now checked. Their assertions are unchanged.
- **Vitest.** These failed first before their code: the catalogue, OpenAPI form, model logic, model picker, connectors search and composer specs. The composer specs failed on a missing plug button, a missing model list and unnamed dialogs. Two exceptions: the connector menu spec was written first but not run red, and one model-picker test was written after the code.
- **Playwright**, desktop and phone, with axe:
  - 3 new connectors tests, 1 new coding-home test and 2 new composer tests.
  - The composer tests failed against the old composer.
  - The "+" menu then ran off a desktop screen, which was fixed.
  - The connectors tests' first run found two bugs, both now checked: Read again left the changed tools folded, and an API offered Disconnect.

**Builder's checks after the last merge:**
- **Backend:**
  - `ruff check backend/ tests/` is clean, and `ruff format --check backend/ tests/` reports 654 files formatted.
  - `PYTHONPATH=backend:. mypy backend/`: no issues in 383 files.
  - The connector, switch, OpenAPI, model-choice and sharing suites: 194 passed, and 194 passed again with `MIZAN_DATA_DIR=/proc/mizan-nope`. `tests/test_api_reference.py`: 3 passed (twice).
- **Frontend:**
  - Typecheck and lint exit 0, with the colour ratchet at 1491 of 1491.
  - Vitest for the connectors, models, composer and share specs: 99 passed.
  - On `dbc3730`, all of Vitest passed (787), and the build and size budgets passed.
- **Commit gate.** `forge precommit` passed on each of the builder's commits.

**Lead's full run on `945fb19` (main `4193516` merged in), after a fresh `npm ci`:**
- **Types:** `PYTHONPATH=backend:. mypy backend/` found no issues in 383 files.
- **Browser tests:** Playwright on desktop and phone, with axe, every spec: 165 passed, 17 skipped (the usual skips), 9.0 min.
- **`forge verify --base` main:** every suite passed (`pytest -q`, frontend `npm test`, vscode-extension `npm test`). The verdict is **SUSPECT**, and only for one reason: a new test in `tests/test_openapi_connector.py:610` carries `@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="reads /proc")`. That test is new, not an existing one skipped. It reads `/proc` to prove the reader's whole process group was stopped, so it runs on Linux, CI included.
- **Secret scan** over the range: 0 hits.

**After merging main `bf67abd` (the link fix, #86) as `49cf40a`:**
- **Conflict:** only `.forge/decisions.md`, with both sides kept: D-0242..D-0248, then D-0260..D-0263.
- **Lint:** `ruff check` and `ruff format --check` are clean.
- **Types:** mypy, no issues in 383 files.
- **Backend tests:** `test_sidq.py`, `test_sidq_links.py`, `test_openapi_connector.py`, `test_mcp_connectors.py` and `test_api_reference.py`: 144 passed.
- **Frontend:** `tsc --noEmit` is clean. Vitest for chat, connectors and share: 192 passed in 27 files.

**CI fix after opening (`2accd3d`):** the first CI run failed one test, `test_a_deeply_nested_document_is_a_typed_422_never_a_500[yaml-5000]`: it got `openapi_invalid` where `too_deep` was expected.
- **Cause:** CI installs PyYAML 6.0.4, whose wheel bundles libyaml 0.2.6. That libyaml's scanner refuses 1,000 levels of flow nesting before MIZAN counts the first event. Locally, PyYAML 6.0.3 with libyaml 0.2.5 has no such limit.
- **Reproduced in-process:** the old code gives `openapi_invalid` on 6.0.4 and `too_deep` on 6.0.3. The fixed code gives `too_deep` on both.
- **The fix:** that scanner error now answers `too_deep`, and any other YAML error stays `openapi_invalid`.
- **Tests:** two new tests simulate both cases whatever PyYAML is installed. Both failed on the old code. With the fix, `test_openapi_connector.py` and `test_mcp_connectors.py` give 91 passed.

## Checklist

- [x] The tests, lint and typecheck pass locally (`make check`; `cd frontend && npm run typecheck && npm run lint && npm test` for frontend changes). The builder ran the touched suites, ruff, mypy, typecheck, lint, Vitest, the build and the size budgets; the full run is the line above.
- [x] A change in behaviour updates its document under `docs/` (and `docs/diagrams/` for an architecture change).
  - Updated: `docs/connectors.md`, `docs/agentic-coding.md`, `docs/amanah.md` and `DESIGN.md`.
  - Regenerated: `docs/api-reference.md` and `docs/openapi.json` (463 routes).
  - No diagram changed: connectors keep their place in the architecture.
- [x] No secrets, personal data, private links or data whose licence forbids redistribution. Test keys are built at run time, and the presets ship no client ID or secret.
- [x] New third-party code or data is listed with its licence (`NOTICE`, `REUSE.toml`, the data directory's `LICENSES.md`). None is added.
- [ ] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request). An AI tool cannot sign it; the person who opens this pull request does.
- [x] If an AI tool wrote part of this, the description says which. Claude Code wrote this change, and an independent review agent reviewed the diff in three passes.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
