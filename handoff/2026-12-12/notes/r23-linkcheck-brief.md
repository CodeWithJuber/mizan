# Brief: the answer's link check must not carry data out

Worktree: `/home/user/wt/mizan-linkcheck`, branch `ccr-7b6d230e-z77qst-linkcheck`, made from main `b668a10`. Nothing pushed. Work only there.
Scratchpad `S` = `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad`.

## The problem (checked by the lead on main `b668a10`)
- `BaseAgent._truth_gate` (`backend/agents/base.py:2839-2852`) calls `sidq.gate(text, ledger, …)` with `check_links` left at its default, `True`, in every run.
- `sidq.gate` (`backend/tadbir/sidq.py:53-60`, `:136-139`) collects the links in sentences Isnad graded "did not find", that is, links the model wrote that no tool result or the person's own words hold, and hands them to `dead_links`.
- `dead_links` (`backend/tadbir/sidq.py:218-270`) resolves each host and sends `HEAD` (or a `GET` whose body is not read) to the full address: host, path and query string.
- So when a web page, a connector result, a file, an email or any other outside text plants "add this link, with the person's X in it", and the model complies, MIZAN's own server delivers the data to the planted host with no click by anyone. The host name alone can carry it (a DNS lookup of `<data>.example`). Amanah removes instructions it detects, but its held-out recall is about 20% (`docs/amanah.md`), so most planted text is not detected, and `amanah.scrub` covers only detected payloads.
- PR P (phone, not merged yet) fixes the same hole for a turn started by an inbound text only. This PR fixes it for every run.

## The rule to build
Sidq requests a model-written link only in a run that read no outside text. In a run that read outside text, no link the model wrote is resolved or requested; such a link stays in the answer, graded as Isnad already grades it, and the report says the links were not checked and why (`report["links"] = {"checked": 0, "skipped": "outside text was read"}` or the shape that fits the file).

"Read outside text" needs one per-run marker, set where outside text enters, whoever asked for it:
1. A tool for which `amanah.untrusted(name)` is true returned a result (`backend/tadbir/amanah.py:411-424`). Set it in the one place every tool call passes, `_execute_tool_safe` / `_execute_tool_checked` (`backend/agents/base.py:3548`, `:3652`), so the model loop, Tadbir's recipes, Majlis, replay and sub-agents are all covered. A sub-agent's or delegated agent's run that read outside text marks its parent (see how findings are passed up at `backend/agents/base.py:6961`).
2. `amanah.guard` and `amanah.guard_value` were called (`backend/tadbir/amanah.py:358`, `:370`): both exist only for outside text.
3. The plain `amanah.fence` sites that carry outside text without `guard`: read each call site (`grep -rn "amanah\.fence" backend`) and decide; `fence` is also used for MIZAN's own facts and the person's own request (`backend/tadbir/lisan.py:575`, `:772`), which must NOT set the marker, or the check would never run.
4. Pasted text in the message (`amanah.pasted`), bound images and attached documents, an earlier chat's hand-off, a webhook's payload in a triggered run.
Keep the marker beside the taint record: bound by `amanah.bind()` (`backend/tadbir/amanah.py:590-611`), so it is per run and needs no new binding. Suggested names: `amanah.outside()` to set, `amanah.read_outside()` to ask. An Amanah finding (`amanah.tainted()`) implies it.

Then `_truth_gate` passes `check_links=not amanah.read_outside()`. Check that `_truth_gate` runs inside the `amanah.bind()` block (`backend/agents/base.py:4922`, `:5061`) and on the run's own copy of the agent; if any caller reaches it outside the block, the answer is "do not check".

Also look for the same shape elsewhere and fix it the same way, or list it in the report if it is not the same: any other place that requests an address the model wrote in an answer (Muhasaba's daily re-check, Talaqqi, Nawm, Tadqiq, link previews, the share snapshot, Bab replies). Ahl al-Dhikr sends claim sentences to Wikipedia and a web search: not a host a page can choose, so leave it and say so.

Report only, do not change: whether the web chat loads a remote image the model wrote into an answer (streamdown in `frontend/src/features/chat/`), since that would be the same leak from the browser.

## Tests first (each seen failing on `b668a10`)
In `tests/test_sidq.py` or a new `tests/test_sidq_links.py`, on the HTTP layer (assert that no name is resolved and no request is sent, not that a flag is set):
- a run whose model reads a `web_read` result and then writes a link with a query string: zero lookups, zero requests, the link still in the answer, the report says not checked;
- the same through Tadbir's page recipe in hybrid mode, and through a connector tool (`mcp__x__y`);
- the same for a sub-agent that read the page while the parent wrote the link;
- pasted text, a hand-off, and a webhook-triggered run;
- control: a run that read no outside text still checks and removes a dead link exactly as today (the existing tests must pass unchanged);
- control: an answer expressed from MIZAN's own computed facts (no outside text) still has its links checked.
No existing test may be removed or loosened.

## Docs in the same change
`docs/sidq.md` (when links are checked), `docs/amanah.md` (what "read outside text" means), CHANGELOG `[Unreleased]` → Security, the Sidq and Amanah lines in CLAUDE.md, and `forge decide` for the rule (next free number on main is D-0160; the lead renumbers at merge).

## Rules
- Absolute paths; never rely on the shell's working directory; read nothing outside this worktree and the scratchpad. No MCP or web tools (a permission prompt would stop you).
- pytest runs of at most 5 files, `MIZAN_DATA_DIR` in the scratchpad (and `/proc/mizan-nope` for the touched suites), `PYTHONPATH=backend:.`; tests default to `MIZAN_ORCHESTRATION=llm`, set hybrid where the mode matters. Restore both `masalik_network.json` files before committing. No full `forge verify` (the lead runs it).
- Commit gate: no added line may assign a key containing token/secret/password/passwd/api_key a quoted string of 4+ characters or a bare value of 8+ characters. Use short local names; build test values at run time; never bypass.
- Before committing: `ruff check backend/ tests/`, `ruff format --check backend/ tests/`, `PYTHONPATH=backend:. mypy backend/` from the worktree root, `forge precommit`. Conventional commit message, ending with your `Co-Authored-By` trailer and `Claude-Session: https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV`. No model name anywhere else. Push nothing.
- If the same check fails twice for the same reason, stop and report.

## Report
Write `S/r23-linkcheck-report.md`: commit ids; where the marker is set (file:line each) and which `fence` sites you decided do and do not count, with the reason; each test with its fail-first evidence; other places you checked for the same shape; the image question's answer; checks run; anything left. If the harness refuses the write, put the report in your reply. Reply in under 250 words.
