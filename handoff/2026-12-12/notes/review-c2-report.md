# Review C2: re-review of 386c3d3 (fixes for review C, items 1-12)

VERDICT: BLOCK

The 12 findings are fixed in code. Two of the three open items must still be fixed before open
sign-up is safe in the shipped deployment: the forgeable client address (M1) and the Qwen3 routes
(M2, if QWEN3_ENABLED is on in production).

Ran (worktree /home/user/wt/review-cfix @ 386c3d3): tests/test_accounts.py, test_account_deletion.py,
test_iqtisad.py, test_consent.py, test_runtime_settings.py: 148 passed, and 148 passed again with
MIZAN_DATA_DIR=/proc/mizan-nope. I did NOT run the builder's 31 suites, so its "870 passed,
7 skipped" claim is not verified. Probes (scripts in scratchpad/c2probe/) used throwaway data dirs.

## The 12 findings

| # | Finding | Status | Evidence |
|---|---------|--------|----------|
| 1 | Money: accounts nearly free | PASS in code, OPEN in deployment (M1) | (a) 3/day cap main.py:1514-1520, counted 1542-1543 with no await between. (b) ceiling iqtisad.py:457-472, 792-796, reservations 834-838 (race S1). (c) `totals` table iqtisad.py:232-235, 274-280; erasure.py:244-247 never touches it; test_erasing_an_account_never_lowers_todays_server_total |
| 2 | Sign-up 500, codes lost | PASS | pattern main.py:1166-1172 (probe: "a@b.c\nBcc: x@y.z", "a@b.c\n", "a@b.c\r" all refused); message built inside try accounts.py:87-98; mail failure gives `email_problem` main.py:1546-1560. Remaining 500 path: S4 |
| 3 | Stale confirm/reset links | PASS | set_email deletes every link and stores the address sha accounts.py:227-244; links used only through the emails join `_VALID` :292-301; confirm :265-286; unique confirmed index :134-141. Both review scenarios have tests |
| 4 | API keys survive recover/reset/change | PASS | auth.py:341-354, refused before revoke_all :477-478; called at main.py:1610, 1652, 1773. These are the only `set_password` call sites (grep) |
| 5 | Deletion races | PASS (a), PASS for credentials (b) | lock main.py:1848-1853, 1866-1890; get_user re-check inside the lock; verify_token/verify_api_key refuse auth.py:426-427, 474; WebSocket re-checks per message main.py:12445. Unattended/Bab gap: S3 |
| 6 | Unsalted 48-bit codes | PASS (as briefed) | HMAC under sealed key accounts.py:151-171. Residual: S4, S6 |
| 7 | Mail flooding | PASS | 3/h per person and per address main.py:1394, 1415-1426; add_email :1689-1695, forgot (silent) :1745-1748, sign-up :1551 |
| 8 | Relative mail links | PASS | `_mail_ready` needs an http(s) public_url main.py:1465-1472; signup_info, `_need_mail` and register use it |
| 9 | Recovery lock-out by name | PASS | per client address only main.py:1590-1607. With M1 this has no limit, but 8 codes of 48 bits make online guessing take years |
| 10 | Built-in day skipped under monthly-only | PASS | iqtisad.py:502-506, test. Side effect: an admin can no longer lift one person's day by leaving it empty (must set a number) |
| 11 | Qwen3 provider unadmitted | PASS for the provider | providers.py:1446-1486, test. The routes still bypass Iqtisad: M2 |
| 12 | Stores not erased; recovery_failed name | PASS | erasure.py `_audit`, `_session_state` (per-user folder, checked session_state.py:23-27), `_voice_counter`, `_owned_reviews`; STEPS :334-352; STORES tests; hashed name main.py:1604-1605. login_failed still open: S5 |

Questions asked:
- Ceiling 0/off/empty: unset gives $20; "" or "off" gives none; "0" refuses every non-admin; negative, NaN
  or non-numeric give $20 (fails safe). In the settings UI an emptied value is saved as "" (allow_empty
  defaults to True, runtime_settings.py:47, 636-639) and reset restores the baseline. "off" works only
  through the environment, because the float check refuses it.
- Erasure never lowers the day's total: confirmed. Nothing else deletes from `spend` or `totals` (grep).
- Per-person fallback per period: correct.
- Deletion lock and credential refusal: correct for Bearer, API key and WebSocket. `credential_owner`
  verifies the JWT signature, so a forged token cannot learn that an account is being deleted.
- HMAC key lost or unreadable: it fails loudly rather than being silently replaced (good), but see S4.
- Links bound to the address digest: correct. Links made before the upgrade (sha '') can never be used.
- One confirmed account per address: correct. The startup migration quietly un-confirms later duplicates.
- API keys: ended on recover, reset and password change. Side effect: `logout everywhere` now also kills
  every older key, and keys with no time (made before this change) die after any revoke_all.

## Open items left by the builder

- Qwen3 routes: confirmed. Any signed-in person may call them. `/api/v1/qwen3` is not in
  `_ADMIN_PREFIXES` (main.py:683-715), and `enforce_api_access` (:722-745) only requires a credential.
  The routes call `get_client().generate_sync/generate_stream` directly (qwen3.py:137, 229, 336, 450,
  503-510), and so does the rerank in `POST /api/v1/disambiguate` (ruh_disambiguate.py:228-230). Neither
  goes through `iqtisad.admit`, so both the $1 limit and the $20 ceiling are bypassed. This is live only
  with QWEN3_ENABLED, which prod compose passes through (docker-compose.prod.yml:99). Out of the fix
  brief's literal scope, but must-fix (M2).
- Client address: confirmed forgeable. The backend reads `request.client.host` (main.py:1356, 1434-1435).
  Prod runs uvicorn `--proxy-headers --forwarded-allow-ips *` (docker/Dockerfile.backend.prod:107), and
  with "*" uvicorn 0.54 takes the LEFTMOST X-Forwarded-For entry (probe:
  `_TrustedHosts('*').get_trusted_client_address('6.6.6.6, 203.0.113.9')` gives `('6.6.6.6', 0)`).
  nginx appends (`$proxy_add_x_forwarded_for`, nginx.conf:58, 74, 92; nginx-nossl.conf:30, 44, 61).
  Bypassed: the sign-up cap and 5/min limit, the per-IP login key (the per-name key still holds),
  the recovery count, and the confirm/forgot per-address limits. Still holding: the per-name login
  limit, the per-address mail limit (keyed by the mail address), and the $20 ceiling.
  docs/accounts.md:32-38 documents the hole but does not fix it. Must-fix (M1).
- login_failed: confirmed, main.py:1369. Not blocking (it is on main too); S5.

## New findings, most severe first

M1 (must-fix). A forged X-Forwarded-For defeats every per-address limit (evidence above).
  Scenario: a loop sends `POST /api/auth/register` with `X-Forwarded-For: 198.51.100.<n>` and gets
  unlimited accounts and sign-ups per minute. 20 accounts at $1 use up the $20 ceiling early in the day,
  after which every non-admin is refused every model, free ones included (S2).
  Smallest fix: `proxy_set_header X-Forwarded-For $remote_addr;` at all six places in the two nginx
  confs (or `--forwarded-allow-ips` set to nginx's address only). Add a test that a client-sent
  X-Forwarded-For does not change the key.

M2 (must-fix if QWEN3_ENABLED is or may be on in production). The Qwen3 routes bypass Iqtisad.
  Scenario: an account made a minute ago loops `POST /api/v1/qwen3/chat` and runs up RunPod GPU time
  with no limit. Smallest fix: admit and settle inside `Qwen3Client.generate_sync/generate_stream`,
  which covers the routes, the rerank and the provider. Or make `/api/v1/qwen3` AND `/v1/qwen3` admin-only.
  `/v1/...` paths do not match `_ADMIN_PREFIXES`, which all start with `/api/`, and the disambiguate
  rerank needs its own gate.

S1 (should-fix). The ceiling's check and reservation are not atomic: iqtisad.py:780-782 reads in-flight
  spend under the lock, but :792-833 compute outside it and :834-838 reserve. Provider calls run in
  `asyncio.to_thread` (agents/base.py:2871), so admissions really are concurrent. Probe
  (c2probe/ceiling_race.py, 16 people at once, ceiling $0.05): 2 of 6 bursts admitted two calls and
  recorded $0.1004. The overshoot per day is at most (concurrent admissions - 1) x min($1, what is left),
  so roughly up to $31 with the default thread pool. The per-person limit has the same pattern from
  before. Fix: re-check `_INFLIGHT_ALL` (and `_INFLIGHT`) under `_INFLIGHT_LOCK` while reserving, and
  shrink the cap or refuse.

S2 (should-fix). A used-up ceiling refuses $0 models. With remaining <= 0, `remaining <= cost_in` is
  0 <= 0 and refuses (iqtisad.py:792-796, 821-822). Probe (c2probe/free_model.py): bob, who spent nothing,
  is refused `local/llama3` (priced (0.0, 0.0)) with scope server. docs/admin-settings.md says "0: nobody
  but administrators may use a *paid* model". Fix: when both of the call's rates are 0, return the ticket
  before the limits.

S3 (should-fix, rest of finding 5b). Runs that need no credential ignore `being_deleted`:
  `_owner_token` (main.py:6212-6223) and `_unattended_principal` (:6226-6235). A Telegram, Slack or email
  message (`_bab_turn` saves it at :6450-6451), or a scheduled job, trigger or queue task, can fire between
  the "chats" step and the "channels and devices" / "jobs and webhooks" steps (erasure.py:336-346). It then
  writes a chat after its step ran, so the person's words stay after "deleted". Fix: in `_owner_token`,
  `if record is None or auth.being_deleted(owner_id): return None`.

S4 (should-fix). With connectors.key lost or changed, the sealed code key raises `SecretsUnreadable`
  (probe c2probe/lost_key.py: both new_recovery_codes and use_recovery_code raise). register calls
  `create_user` (main.py:1541) before `new_recovery_codes` (:1545), so the answer is 500 with the account
  made, the address's daily count spent and no codes shown: finding 2's failure through another cause.
  recover (:1601) answers 500 for a real name and 400 for an unknown one, which tells an attacker the name
  exists. Fix: get the key (or the codes) before `create_user`, and hash the code before looking up the
  name (or give one 503 for every name).

S5 (should-fix, also on main). `login_failed` logs the typed username (main.py:1369). It is a warning,
  so wali.py:192-193 also writes it to the process log: a password typed in the name field reaches the
  container logs and the admin audit view. Fix: `{"name_sha256": accounts.digest(name.casefold())[:16]}`,
  as recovery_failed now does.

S6 (should-fix, low). The HMAC helps only when accounts.db leaks without connectors.key. Both sit in
  $MIZAN_DATA_DIR unless MIZAN_CONNECTORS_KEY is set, the codes are still 48 bits, and there is no
  per-user input, so a leaked volume or backup is searched in one 2^48 pass for every user.
  Fix: put user_id into the HMAC input and lengthen the codes, or tell operators to keep
  MIZAN_CONNECTORS_KEY outside the volume.

Nits: `.env.example:62` suggests setting MIZAN_BUDGET_ALL_DAILY_USD in .env, but docker-compose.prod.yml
passes an explicit env list without it (the default $20 still holds, which is the safe direction).
`_signup_days` is in memory and resets on every restart or deploy.

## Flip to ALLOW
Fix M1 (nginx X-Forwarded-For, with a test) and M2 (admit Qwen3 at the client, or gate both path forms).
If the owner confirms QWEN3_ENABLED stays off, M2 may follow in its own PR.

---

## Re-review of eaee9e2

**VERDICT: BLOCK.** One must-fix is left (M2b). M1, S1-S6 and the regression are fixed.
- To flip to ALLOW: price every Qwen3 call by the server's own model, whatever name the caller sends. Alternatively, the owner confirms `QWEN3_ENABLED` stays off and M2b becomes a tracked follow-up (the same condition as M2 in round 1).
- Scope: `git diff 386c3d3..eaee9e2`, exported to `scratchpad/c3probe/tree`. Probes are in `scratchpad/c3probe/scripts/` and `c3probe/storeless/`.
- Tests on the export (5 files: test_client_address, test_qwen3_router, test_iqtisad, test_accounts, test_account_deletion):
  - normal data dir: **179 passed**;
  - `MIZAN_DATA_DIR=/proc/mizan-nope`: **179 passed**.
- No `assert` line was removed or loosened in `tests/`; the removed lines are only the old fake Qwen3 clients.
- The two e2e edits are outside the backend scope and not loosened:
  - `frontend/e2e/calendar.spec.ts` now asserts that the PATCH returned `ok()` with `{done:true}`, and keeps the row-gone check;
  - `frontend/e2e/automation.spec.ts` waits for opacity 1 before running axe.

### Earlier findings

| # | Status | Evidence |
|---|---|---|
| M1 forgeable client address | **Fixed for prod compose** | See the M1 notes below. |
| M2 Qwen3 unmetered | **Fixed, except M2b** | `generate_sync`/`generate`/`stream`/SSE fallback/`health(probe)` all admit first (`backend/api/qwen3_client.py:277-290`); the 402 is answered before sending (`backend/api/qwen3.py`); `ruh_disambiguate` falls back. The tests assert a refused call is never sent. |
| S1 ceiling race | **Fixed** | See the S1 notes below. |
| S2 "$0" from the client | **Fixed** | See the S2 notes below. |
| S3 deleted owner's tokens | **Fixed** | `_owner_token` (main.py:6238) returns None when `being_deleted`. It is the only `TokenPayload(` in main.py and has 10 call sites (Bab, watchers, unattended runs, held decisions). |
| S4 codes with the store unavailable | **Fixed** | `_need_codes()` returns 503 before any change: register main.py:1544 (before `use_invite`/`create_user`), recover main.py:1619 (before the lookup, so every name gets the same answer), new codes main.py:1689. |
| S5 username in the audit log | **Fixed** | `name_hmac` at main.py:1374 and main.py:1626; `accounts.name_tag` (accounts.py:200/395) never raises. |
| S6 code strength | **Fixed** | `CODE_BYTES=10`, 80 bits (accounts.py:33); `user_id` is inside the HMAC (accounts.py:195). |
| Regression: wrong password gave 500 in /proc mode | **Fixed** | Storeless probe: login wrong → 401, login right → 200. |

**M1 notes.**
- `ClientAddress` is outermost (main.py:13115). It trusts only `127.0.0.0/8, ::1, 172.16.0.0/12`. From a trusted peer it takes X-Real-IP, else the rightmost X-Forwarded-For entry. The prod uvicorn runs with `--no-proxy-headers`.
- nginx sets `X-Real-IP $remote_addr` and `X-Forwarded-For $remote_addr` in all 6 locations, so a client's own values are replaced.
- Probe `client_address_probe.py`:
  - an untrusted peer sending X-Real-IP or XFF is counted by its own address;
  - through nginx, a forged leftmost XFF is ignored;
  - spaces, `::ffff:` mapped addresses, empty values, garbage and trailing commas behave correctly (invalid values fall back to the peer);
  - `MIZAN_TRUSTED_PROXIES=none` or a garbage value trusts nothing.
- Every address-keyed limit reads the middleware value: login main.py:1359, `_client_key` main.py:1440, `_open_rate_limit` main.py:10640.
- Other peers on `mizan-net` cannot forge the header. The SPA nginx, workspace-runner, ollama and chroma send no user-driven requests to the backend. Sandbox sessions sit on `--internal` networks that reach only the egress proxy, and `net_guard` refuses private hosts by default.

**S1 notes.**
- `_ADMIT_LOCK` covers the check and the reservation (iqtisad.py:785) and `charge_fee` (iqtisad.py:883).
- `ceiling_race.py` against a $0.05 ceiling: 8 of 8 runs at 16 threads and 1 run at 32 threads gave `admitted=1`, `recorded=$0.0500`.
- At 386c3d3 the same probe double-admitted in 2 of 6 runs.

**S2 notes.**
- Free status comes from the server's price list: `_rates` takes the maximum over the model and its fallbacks.
- The early return `rates == (0.0, 0.0)` (iqtisad.py:764) is reached only for models the server prices at zero. An unpriced model is still refused.
- M2b below shows the remaining hole: the caller can choose a name that the price list prices at zero.

### Must-fix

**M2b. A caller-chosen Qwen3 model name is priced as a free local model, so the call is sent with no limit.**
- The path:
  - `ChatRequest.model: str | None` is chosen by the client (backend/api/qwen3.py:72) and passed through at qwen3.py:511 and qwen3.py:556.
  - `_admitted` prices the call as `f"qwen3/{model}"` (qwen3_client.py:285-287).
  - `prices._normalize` drops everything up to the last `/` (prices.py:121-122), so `qwen3/llama3.2`, `qwen3/qwen3.8` and `qwen3/ruh-local` match the local $0 rows (prices.py:52-54).
  - iqtisad.py:764 then returns the ticket before any per-person or server limit.
- Probe `qwen3_free_name.py`, run as a non-admin with `MIZAN_BUDGET_ALL_DAILY_USD=0`:
  - the default model and `qwen3-0.6b-quran` were refused (scope server);
  - `llama3.2`, `qwen3.8` and `ruh-local` were **sent**; the endpoint received `['llama3.2','qwen3.8','ruh-local']`.
- With open sign-up, any new account can do this. A personal agent on provider qwen3 with a chosen model takes the same path.
- Cost on the paid RunPod endpoint:
  - if the endpoint ignores or aliases the model field, whole generations run unmetered;
  - if it rejects unknown names with a 4xx, the client releases the ticket (qwen3_client.py:293), but each call still wakes a paid serverless worker that Iqtisad never sees.
- This is live only with `QWEN3_ENABLED`.
- Smallest fix:
  - price every Qwen3 call as `qwen3/{self.config.model}`, or refuse any `model` other than the configured one for non-admins;
  - make `_normalize` keep the provider prefix for the $0 local rows (for example, match them only as `local/<name>` or bare), so no `<provider>/llama3.2` can be free.
- Test to add: a non-admin with ceiling 0 and `model="llama3.2"` gets 402, and the endpoint is not called.

### Should-fix (new or still open; none blocks)

1. **The trusted default depends on Docker's subnet** (security/client_address.py default; docker-compose.prod.yml:194-196 has no IPAM).
   - Scenario: Docker gives `mizan-net` an address in 192.168.x/20, because the 172.17-31 pools are used up or the daemon has a custom pool. nginx is then untrusted, and every request is counted as nginx's address.
   - Effect: 5 wrong logins a minute from anyone lock out all logins, and sign-ups are capped at 3 a day for the whole server.
   - Fix: pin `ipam.config.subnet` on `mizan-net` and set `MIZAN_TRUSTED_PROXIES` to that subnet (docker-compose.prod.yml:56 currently passes an empty value). Also log once when an untrusted private peer sends X-Real-IP.
2. **Deleting an account returns 500 when the store is unavailable** (pre-existing since d0975a6, not a regression).
   - `_erase_account` builds `private=await _own_memory(user)` (main.py:1923), whose `mkdir` (main.py:2784) raises FileNotFoundError in /proc mode.
   - Storeless probe: delete with the right password → 500. It fails before any erasure, so the account remains.
   - The 2a brief asks for a 503 naming the steps. Build the targets inside the `try`, or map the error to 503.
3. The dev compose trusts Docker's gateway (docker-compose.yml:21 with the default range) while publishing `8000:8000`. Default it to `none` there, or publish `127.0.0.1:8000:8000`. docs/accounts.md:41-46 warns about this, so it is acceptable for merge.
4. `MIZAN_BUDGET_ALL_DAILY_USD`, `MIZAN_SIGNUP` and `MIZAN_BUDGET_DAILY_USD` are not passed in docker-compose.prod.yml. This fails safe (built-in $20 ceiling and $1/day per person, and the settings UI works). Add the lines so the owner can set them in `.env`.
5. IPv6 clients are keyed per /128, so one /64 has unlimited keys. Low risk: nginx listens on IPv4 only.

### Builder's open items

1. **Bare `/v1` body read before the 401: acceptable.** nginx routes no `/v1`, and the prod backend only `expose`s 8000.
2. **Dev compose trusts the gateway: acceptable.** It is not the production path; see should-fix 3.
3. **Ceiling not passed in the prod compose: acceptable.** It fails safe at the $20 default; see should-fix 4.
4. **Disabled accounts not refused: acceptable.** No route disables an account (only a hand-edited `users.json` can), and `verify_token` never checked `enabled` (pre-existing). Track it before an admin "disable" button ships.

---

## Re-review of d940137

**VERDICT: BLOCK.**

M2b and 720601e are closed. Should-fix 2, 4 and 5 are closed, and should-fix 1 is closed in part. One new must-fix remains, N1: the RunPod providers send paid jobs that Iqtisad never admits, and any signed-in account can reach them.
- N1 was already in the code before PR C. I missed it in both earlier passes. It is the same class as M2, so it gets the same rule.
- **To flip to ALLOW**, do either of these:
  - admit or refuse RunPod calls for non-admins (see N1);
  - or the owner confirms that `RUNPOD_ENDPOINT_ID` and `MINIMIND_ENDPOINT_ID` stay empty in production, and N1 becomes a tracked follow-up.

Scope: `git diff eaee9e2..d940137` (720601e + d940137), exported to `scratchpad/c3probe/tree4`.

### Earlier findings

| Item | Status | Evidence |
|---|---|---|
| **M2b** (a caller-chosen Qwen3 name was priced at $0) | **Closed** | See the M2b notes below. |
| **D-0099** ("the other name is ignored") | **Safe** | See the D-0099 notes below. |
| **720601e** (preferences, private agents, provider addresses) | **Closed** | See the 720601e notes below. |
| **SF2** (delete with the store down) | **Closed** | `_erase_account` builds the targets inside a `try` and answers `failed=["chats"]` on OSError or sqlite3.Error (`main.py:1916-1940`). Storeless probe in /proc mode: delete with the right password → **503** "Could not erase: chats. Your account is kept…", where it gave 500 before. The other ten routes are unchanged (wrong login 401, register/recover/new codes 503). The new test asserts nothing was erased and that a retry finishes. |
| **SF4** (compose settings; is `off` a safe word?) | **Closed** | See the SF4 notes below. |
| **SF5** (IPv6 /64) | **Closed for sign-up, sign-in and recovery** | See the SF5 notes below. |
| **SF1** (untrusted proxy) | **Partly closed** | One warning per process, naming only the peer, and only for private peers (`client_address.py:90,99`). The test asserts the forwarded client's address is not in the message. The `/api/doctor` WARN is admin-only (`/api/doctor` is in `_ADMIN_PREFIXES`, `main.py:703`). The subnet pin was not done; the step is in docs/runbook.md. |

**M2b notes.**
- Every Qwen3 call is priced as `qwen3/{configured}` (`qwen3_client.py:295`).
- The $0 rows now match only a bare local name or the prefixes `local/`, `ollama/`, `ruh/` (`prices.py:60-61,133`).
- A paid provider sent such a name is admitted as `remote/<name>` (`providers.py:231`).
- `m2b_paths.py` with the server ceiling at 0, as a non-admin:
  - Qwen3: all 7 names were refused (scope server) and none reached the endpoint;
  - 14 local-looking names on OpenRouter, xAI and OpenAI were all refused as unpriced, including `OLLAMA/Llama3.2` and `x/ollama/llama3.2`;
  - only vLLM (a local runtime the admin configured) and Ollama's `llama3.2` were sent, which is correct.

**D-0099 notes.**
- `_admitted` returns the options with `"model"` replaced (`qwen3_client.py:292,297`). Every send path reassigns `opts` from that return value before building the payload: `_metered_sync`, `_metered`, and `stream()` including its SSE fallback (`:309,319,443,468`).
- The request carries no caller-controlled `extra`, because `ChatRequest` (`qwen3.py:66-75`) has no such field.
- With no principal bound, the roles are `()`, so the call is treated as a non-admin's (`auth.py:70,78-81`).
- Probe with money left: a non-admin asking for `qwen3-72b-dear` or `llama3.2` sent `qwen3-0.6b-quran` in the request body. An admin asking for `qwen3-72b-dear` sent `qwen3-72b-dear`, charged at the server model's price. That under-charge is a documented limit, admins only.

**720601e notes.**
- `GET /api/preferences` returns only the caller's own `default_agent:<id>` (`main.py:9041`).
- `GET /api/ruh/{agent_id}` uses `_visible_agent`, so another person's private agent is 404 (`:12330`).
- `GET /api/ruh/status`: chat models only from visible agents, `model_path` empty for non-admins (`:11541`).
- `GET /api/providers` drops `base_url` for non-admins (`:8492`).
- `GET /api/providers/{name}/health` gives non-admins `{provider, healthy}` only (`:8562`).
- Three new tests in `test_review_repairs.py` cover bob, alice, admin and anonymous.

**SF4 notes.**
- The prod compose passes `MIZAN_SIGNUP` (default `open`), `MIZAN_BUDGET_DAILY_USD` (empty, which means the built-in $1) and `MIZAN_BUDGET_ALL_DAILY_USD` (`:-20`, so an empty value also becomes 20).
- `off` is acceptable. It is an explicit word the owner must write, the production default is 20, and a typo or other non-numeric value falls back to $20 (`iqtisad.py:461-473`).
- Remaining nit, see N4: outside compose, an *empty* value means no ceiling.

**SF5 notes.**
- `limit_key` is used by the login `ip:` key (`main.py:1359`) and by `_client_key` (`:1440`).
- Probe:
  - `::ffff:1.2.3.4` → `1.2.3.4`;
  - `2001:db8:1:2:3::9` and `2001:db8:1:2:ffff::1` → the same `/64`;
  - `2001:db8:1:3::1` → a different `/64`;
  - garbage is kept as it is.
- `_open_rate_limit` (`:10683`) still keys public routes by the full address; see the documented limits below.

### Must-fix

**N1. RunPod-backed providers are never admitted, so any account spends the owner's GPU money with no limit.**
- **Why there is no admission.** `RuhRemoteProvider.create` goes straight to `_run_job`, which POSTs to api.runpod.ai with no `_admit` (`providers_ruh_remote.py:74-85,97-118`; the same at 61873f6). It is reached through:
  - `MiniMindRemoteProvider`, which subclasses it (`providers_minimind.py:25`);
  - `mizan-hybrid` when its base is `mizan-minimind` (`mizan_hybrid/provider.py:204-206`).
- **How a non-admin reaches it:**
  - The chat's `model_override: "ruh-remote"`:
    - `main.py:1060,3500` → `agents/base.py:4643` → `providers.py:1757` (`model.startswith("ruh")`) → `:1861`;
    - this branch is taken before the `RUH_ENABLED` check.
  - `POST /api/compare` with `"ruh-remote"` among `models` (`modes.py:181,290-298,69`). Deep research takes the chat path.
  - The person's own agent: `POST /api/agents/{id}/model` with provider `ruh-remote`, `mizan-minimind` or `mizan-hybrid` (pattern at `main.py:1008`, route at `:2635-2647`).
  - `POST /api/ruh/generate` (`main.py:11572-11597`). `/api/ruh` is not in `_ADMIN_PREFIXES`; this route needs `RUH_ENABLED`, which `.env.example:83` ships as `true`.
- **Probe `runpod_paths.py`** (fresh non-admin, `MIZAN_BUDGET_ALL_DAILY_USD=0`, RunPod faked at `_run_job`):
  - `/api/ruh/generate` returned **200**, and one job was submitted with `max_tokens` 2048;
  - `/api/compare ["ruh-remote","gpt-unknown-x"]` returned **200**, and a second job was submitted (1500).
  - `m2b_paths.py`: `create_provider(model="ruh-remote")` and `create_provider("ruh-remote")` both returned a `RuhRemoteProvider`, which sent with no admission.
- **Why this is live in production, not hypothetical:**
  - the prod compose passes `RUNPOD_API_KEY`, `RUNPOD_ENDPOINT_ID` and `MINIMIND_ENDPOINT_ID` (`docker-compose.prod.yml:100-103`);
  - `docs/iqtisad.md:5` lists "Ruh" among the free local models.
- **Smallest fix** (either of):
  - when the bound principal is not an admin, refuse `ruh-remote`, `mizan-minimind`, and hybrid over RunPod in `create_provider`, and add `/api/ruh/generate` to the admin list;
  - or admit each job with `_admit("runpod/<endpoint>", max_tokens, …)`, priced by an override and refused while unpriced.
- **Test to add:** a non-admin with ceiling 0 sends `model_override: "ruh-remote"`, a compare that includes it, and `/api/ruh/generate`. Each must be refused, and `_run_job` must never be called.

### Should-fix / low (none blocks)

- **N2.** `GET /api/v1/qwen3/health` still gives every signed-in person `endpoint_host`, `model` and the timeouts (`qwen3.py:496-502`, `qwen3_client.py:504-512`). This is the class 720601e trimmed from provider health. Trim it for non-admins (builder open item 4). It may ship as a documented limit: the host alone cannot spend.
- **N3 (functional, pre-existing).** Ollama's "stays free" holds only for the table's names:
  - `ollama anything` was refused as unpriced for non-admins;
  - `ollama gpt-4o` was charged at the gpt-4o price (`m2b_paths.py`).
  This is not a money hole.
- **N4.** Outside compose, an empty `MIZAN_BUDGET_ALL_DAILY_USD` means no ceiling (`iqtisad.py:465`), while garbage means $20. It is documented (`.env.example:62`, `runtime_settings.py:326`). It would be safer if only `off` lifted the ceiling.

### Assertions

- `git diff eaee9e2..d940137 -- tests/ frontend/` has **no removed lines**: tests were only added, and the frontend is untouched.
- The new tests exercise the changed behaviour, not stubs:
  - the M2b tests subclass the real `Qwen3Client` and check what was sent;
  - the SF2 test checks the counts before and after;
  - the SF1 test checks the log text.

### What I ran

- **Export:** `git archive d940137` into `c3probe/tree4`.
- **pytest, normal data dir** (fresh dir under the scratchpad):
  - review_repairs, iqtisad, qwen3_router, client_address, chat_usage: **150 passed**;
  - accounts, account_deletion: **94 passed**.
- **pytest, `MIZAN_DATA_DIR=/proc/mizan-nope`:** the same groups, **150 passed** and **94 passed**.
- **Probes** in `c3probe/scripts/`:
  - `m2b_paths.py`;
  - `runpod_paths.py`;
  - `get_routes.py`, which lists the non-admin GETs;
  - the `storeless` probe;
  - an inline `limit_key` check.
- **GET sweep.** `get_routes.py` found 103 non-admin GET routes in `api.main`; each is owner-scoped or admin-checked inside. The included routers did not appear in `app.routes` when imported here. I read their GET handlers by grep (artifacts, modes/compare, sandbox status, ruh_* readers, qwen3, connectors, agent-skills, workspaces); only N2 leaks.

### Open items: may they ship as documented limits?

| Item | Ship as documented limit? |
|---|---|
| SF1 subnet pin | Yes. The warning and the doctor detect the problem, and the runbook has the step. |
| SF3 dev compose trusts the gateway | Yes. |
| Public-route limit keyed by the full IPv6 address | Yes. nginx listens on IPv4 only, and those routes are read-only. |
| The CLI `mizan doctor` cannot see the warning | Yes. |
| An admin's other Qwen3 model is charged at the server model's price | Yes. |
| Commit 3 open items 1-3 (typecheck baseline, active provider visible, non-admin health checks) | Yes. The health checks are free GETs (`/v1/models`, `/auth/key`; `providers.py:2551-2600`). |
| Commit 3 open item 4 (`/v1/qwen3/health` host) | Yes, but trim it (N2). |
| Bare `/v1` body read before the 401; disabled accounts | Yes, unchanged from earlier. |
| **N1** | **No.** Fix it, or the owner confirms RunPod is off in production. |

---

# Re-review of b8e4dd9

**VERDICT: ALLOW.**

N1, N2 and N4 are closed, and nothing found in this pass blocks. Every finding left is a should-fix or a low item that may ship as a documented limit.
- Scope: `git diff d940137..b8e4dd9`, exported to `scratchpad/c3probe/tree5`.
- This is the same report file as the earlier rounds.

## Earlier findings

**N1 (RunPod jobs never admitted): closed.**

The one gate is `RuhRemoteProvider.create`:
- `iqtisad.admit("runpod/<provider>", bound, …, priced_only=True)` runs before the job (`providers_ruh_remote.py:118`).
- The job is then settled exactly once (`:128,130,133,135`).

Every other RunPod path reaches that gate:
- MiniMind's `create` calls `super().create`.
- The hybrid's retries each call `base.create` (`mizan_hybrid/provider.py:149`).
- Streaming is `_BufferedStreamWrapper.__enter__` → `create` (`providers.py:1086`).
- Nothing else calls `_run_job` (grep).
- A cancelled stream or request leaves the thread running; the thread finishes and settles the job.

Probe `n1_runpod.py`, with no price set and no limits for anyone (`UNPRICED=allow`, ceiling `off`, built-in day `off`):

| Caller and path | Result |
|---|---|
| Non-admin, `ruh-remote` | refused (unpriced), 0 jobs |
| Non-admin, `mizan-minimind` | refused (unpriced), 0 jobs |
| Non-admin, buffered stream | refused (unpriced), 0 jobs |
| Admin | sent |
| No principal (the server's own call) | sent, by design |

Probe `n1_runpod.py`, priced at 10/40 per million tokens:

| Job outcome | Charged |
|---|---|
| Finished, usage 10/20 reported | $0.0009, once |
| Finished, no usage reported | the whole bound |
| Rejected: 400 or 408 | nothing (released) |
| Failed: 429, 500, timeout, FAILED | the bound, once each |

- MiniMind was sent with a bound of 256.
- No reservation was left in flight after any job.

Probe `runpod_paths.py` (fresh non-admin, ceiling 0):
- `/api/ruh/generate` → 402 `budget_exhausted`;
- `/api/compare [ruh-remote, …]` → 402;
- no job was sent by either.

**Who counts as signed in** (question 2):
- The unpriced refusal applies when `ticket.everyone`, meaning there is an owner who is not an administrator (`iqtisad.py:768,773`).
- Every non-admin path binds the owner:
  - Bearer tokens and API keys: `main.py:747`;
  - chat: `:3605`;
  - unattended runs and watchers: `:6308,6388`;
  - Bab: `:6503`;
  - WebSocket: `:12488`.
- Background tasks keep that binding because `create_task` copies the context. I found no non-admin path that runs with no principal.
- An administrator is refused only under the old rule: they set a limit of their own and `UNPRICED=refuse`. That is not new.

**N2 (Qwen3 health showed the endpoint to everyone): closed.**
- Non-admins get only `enabled`, `configured` and `reachable` (`qwen3.py:497,511-513`).
- The new test (2 params) asserts the host and model are absent from the answer.

**N4 (empty ceiling meant no limit): closed.**

Probe `n4_voice.py`. "Env" is what the ceiling becomes when the variable holds the value; "settings page" is what saving it there does.

| Value | Env | Settings page |
|---|---|---|
| unset, `""`, `"   "` | $20 | saved as `""` (= $20) |
| `0` | $0 | saved |
| `-1` | $20 | rejected |
| `Off`, ` off `, `OFF` | no ceiling | saved as `off` |
| `junk`, `nan`, `inf`, `1e309`, `20 # comment` | $20, with a warning | rejected |

- A hand-edited saved file with `junk`, `""`, `-5` or a dict loads at start-up as $20, with no crash.
- Code: `iqtisad.py:464-466`, `runtime_settings.py:72,643`.
- The Spending page shows only personal limits (`/api/iqtisad` summary). The ceiling appears only in System settings, as the saved text.

**The two changed tests: each change is forced, and no assertion was lost.**
- `test_qwen3_router.py::test_health_no_probe` now signs in as an administrator. Its three assertions are kept, because only administrators now see `endpoint_host`.
- `test_iqtisad.py::test_the_server_ceiling_is_a_setting_with_a_default` drops `""` from its "off" loop, because empty now means $20. The new test asserts `""` and `"  "` → 20.
- No other removed lines in `tests/`.

## New findings (none blocks)

1. **Should-fix: a non-admin's audio attachment in chat now silently returns nothing.**
   - Attaching an audio file sends a WS `multimodal` message (`ChatProvider.tsx:1445,1499-1513`) → `NutqEngine.listen` → `speech_to_text`. For a non-admin that now returns None (`voice.py:48`), and the chat shows "Perception analysis complete" with no text.
   - Probe `n4_voice.py`: a non-admin's `listen` → `''` with 0 paid calls; an admin's → `'words'`.
   - Sama' itself is unaffected: the mic button (`VoiceInput.tsx:65` → `/api/voice/transcribe`) and Telegram voice notes are untouched by this diff.
   - Fix: for non-admins, fall back to `sama.hear` within their daily seconds allowance, or say that transcription of attached audio is not available.
2. **Low, documented limit: Mem0 recall spends the server's embedding key outside Iqtisad** (`mem0_store.py:88-106`, `agents/base.py:4253-4261`).
   - When `MEM0_ENABLED`, every chat turn embeds the query on the server's OpenAI or OpenRouter key.
   - Probe `mem0_probe.py` (mem0 stubbed, non-admin, ceiling 0): the search ran with the `openai text-embedding-3-small` embedder, and the ledger stayed at 0.
   - It is off by default and `mem0ai` is not a dependency, and each query costs a fraction of a cent. Document it, or gate it to administrators.
3. **Low, documented limit: a refused Compare round still charges the answers already given** (`modes.py:311-322`).
   - Probe `compare_refused.py` `[gpt-4o, ruh-remote]`: three rounds, each 402, each charging $0.0125 for an answer that was thrown away, with 0 RunPod jobs.
   - This is not spending past the limit: each call was admitted under the person's limit and the ceiling. It is the person's own money wasted.
   - Better: price-check every arm before fanning out.
4. **Low: a refused Compare judge returns 500, not 402** (`modes.py:339-340` → `reveal` → `_run_judge`). Nothing is spent. It may ship as a documented limit.
5. **Low: a 429 or 5xx on submission is charged the whole bound, though RunPod probably ran nothing** (`providers_ruh_remote.py:127-133`). This overcharges the person and fails safe. 408 is released.

Sweep (question 3), beyond the builder's list:
- Grep for paid hosts and key variables outside `providers.py` finds only Mem0 (finding 2).
- These spend nothing or are already covered: the Linode skill (admin only), `mizan_owned/support` (admitted), Telegram, GitHub, OSV, alquran.cloud, `ruh_*` routers (local or Qwen3-admitted).

Builder's open items: all acceptable as documented limits. The Compare refused round and the judge are findings 3 and 4. "The owner must set a `runpod/…` price first" is by design.

## What I ran

- pytest on `tree5`:
  - paid_endpoints, iqtisad, qwen3_router, runtime_settings, minimind_integration: **131 passed**, in both the normal and `/proc/mizan-nope` modes;
  - compare_votes, mizan_hybrid_provider, providers_ruh: **40 passed, 8 skipped**, in both modes.
- Probes in `c3probe/scripts/`:
  - `n1_runpod.py` (the unpriced and priced modes);
  - `runpod_paths.py`;
  - `compare_refused.py`;
  - `n4_voice.py`;
  - `mem0_probe.py`.

## What would change this

- **To BLOCK:** a non-admin path that reaches RunPod or another paid service with no principal bound, or with admission skipped. None was found.
- **To finish clean:** fix finding 1 (the silent audio), and document findings 2-5.

# Last look: stack, account screens, deletion

Tip 1b1910b (526071b, d9331d2, merge 2c9bc26 = main b591748 + share links, 1b1910b). Export: c3probe/tree6.

**VERDICT: BLOCK**: one finding (B1). The merge, the account screens and 526071b hold.

## BLOCK

**B1. Deleting one account rewrites every shared database inside the request, which stalls the whole server.**
- Where: backend/security/erasure.py:373-392 (`_rewrite`, `_freed_pages`) is the last STEP (erasure.py:449). It runs inside DELETE /api/auth/account (main.py:1917-1951 → `_erase_account` 1954).
- The VACUUM itself runs in a thread. But Dhikr opens sqlite synchronously on the event loop (memory/dhikr.py:509-513: default 5 s timeout, rollback journal, no busy_timeout; save_message 1429 does not catch errors). So the single uvicorn worker waits while the VACUUM holds the write lock.
- Who can trigger it: sign-up is `open` by default (main.py:1473) and allows 3 accounts a day per address (main.py:1431). So any visitor can cause this, and a retry after a failed step runs the rewrite again. Deletions are serialized by `_deletion_lock` (main.py:1909) but run back to back.
- Probe: c3probe/scripts/vacuum_stall.py.
  - 411 MB database: VACUUM 3.2 s, event loop frozen 3.14 s.
  - 1.54 GB database: VACUUM 12.9 s, three 5.0 s freezes, and 2 other people's writes failed with "database is locked" (c3probe/vacuum/big.log).
- Fix:
  - Take the rewrite off the request. Either open the erasing connections with `PRAGMA secure_delete=ON` (freed pages are zeroed) and checkpoint only the touched files, or run one coalesced VACUUM in the background at most once a day, with the docs saying "within a day".
  - Give Dhikr a busy_timeout (or WAL) as well.

## SHOULD-FIX

**S1. The person's own words survive deletion in the Sakk chain that deletion keeps.**
- waqf.py:281-292 records the pause `reason` in plain text. Any person can set it through POST /api/me/pause (main.py:5684), up to 300 characters.
- shahid.py:143-157 records every browsed `url`, in the receipt body and in its display text.
- What the PR says instead:
  - erasure.py:395-398: the chain "holds digests and no content";
  - docs/accounts.md:271-274: the chain keeps only the id and its hash;
  - the account page: "Erase everything of yours on this server".
- Probe: c3probe/scripts/real_sweep.py. Sign up, set a pause reason containing a marker word, delete (200). sakk.db still holds the marker.
- Why the builder's sweep test misses it: `seed_pause` (tests/test_account_deletion.py:449-452) pauses the person as "admin" with the reason "test", so the receipt lands in the admin's chain, not the person's.
- Fix: store a digest (`sakk.store().mac(owner, …)`) instead of the text, and seed a self-pause containing the word in seed_words.

**S2. The live reset/confirm token is written to the nginx access log.**
- main.py:1524 builds the link as `/login?{kind}=1&k=<token>`. The log masks in docker/nginx.conf:18-20 (same in nginx-nossl.conf) cover only `/s/`, `/panel/`, the share and preview paths.
- So the browser's GET of /login writes a 128-bit token to the log, and it stays usable for 30 minutes until spent.
- Fix: mask `k=` in the log, or carry the token in the fragment (`#k=`).

## NOTE

- **N1.** An administrator deleting their own account (allowed while another admin remains) leaves their hifz/taallum/talaqqi/tajriba/qasd keys in the shared mizan_memory.db. erasure never calls `forget` for these (e.g. hifz.py:181, taallum.py:172).
  - Probe: c3probe/scripts/admin_learned.py. It wrote the state directly, so the realistic leftover after Mahw is the hash-named key.
- **N2.** The delete dialog (AccountPage.tsx:370-371) does not say that the receipt chain, the deletion record and the revocation are kept, although docs/accounts.md lists all three. So the spec's "says what is kept" is only partly met.

## Holds

**Merge (2c9bc26).**
- Routes: 376 → 396. Each new route is in the right class and matches docs/api-reference.md (c3probe/scripts/route_classes.py).
- merged_access.py checked shares, jobs, watcher runs, skill drafts, preferences, providers, and sign-up in the closed and invite modes. Every probe gave 404, 401 or 403 where it should.
- The earlier probes still hold:
  - client address (ClientAddress outermost);
  - Qwen3 name and pricing;
  - N1 RunPod admission (402);
  - name_hmac in the audit log;
  - `_visible_agent` on the Ruh routes.

**Account screens.**
- No code is kept in localStorage or sessionStorage.
- LoginPage.tsx:110-127 removes `k` from the address with `replace`.
- Error messages are the server's own words.
- Links are 128 bits, stored hashed, valid 30 minutes and single use. A reset needs a confirmed email.

**Deletion.** The real-use sweep on 10 stores left only the KEPT files, apart from S1. After deletion the account can no longer sign in (401).

**526071b.**
- `_hear_attached` (main.py:7248) checks the 2 MB bound before decoding, applies the per-person rate limit, and calls `sama.hear` with `limited=True` by default, so a person's daily seconds are counted and checked.
- The paid voice path stays admin-only (main.py:14084).

**Tests.**
- test_account_deletion, accounts, sama, paid_endpoints, stream_overload: 142 passed, 1 skipped.
- With `MIZAN_DATA_DIR=/proc/mizan-nope`: test_account_deletion, sharing, thinking_liveness, sama, paid_endpoints: 197 passed, 1 skipped.
- Between b8e4dd9 and 1b1910b, the lines removed from tests equal main's own removals in 69 of 71 files. The two that differ:
  - mock-server.mjs: the auth routes were moved, and the password is still "secret";
  - one deletion seed's place key changed from `name` to `label`.
- The two placeholder changes (`"t" * 16`) are the only edits to test_stream_overload.py and test_thinking_liveness.py.

**Flips to ALLOW:** B1 fixed (no full-database rewrite inside the request, or one rate-limited, coalesced background rewrite) with a test showing that the deletion request does not run VACUUM. S1 and S2 should come in the same change.

# Re-review of 7c4debf

Range 1b1910b..7c4debf (11b4992 B1, ab30ba3 S1, a516e49 S2, 4beeeb1 N1, 538da6a N2, 7c4debf N3). Worktree untouched; scratch worktree for item 7 removed. Probes: c4probe/late_receipt.py; c3probe real_sweep.py and admin_learned.py rerun on the new tree.

**VERDICT: ALLOW.** All six findings are closed. No block. Three should-fix/notes below; none needs to hold the merge.

## Per finding

- **B1 closed.** No VACUUM left in the request path: the only `VACUUM` in backend is inbox/accounts.py:269 (not a deletion step). erasure.py:395-430 replaces `_rewrite` with `_checkpoint` (WAL TRUNCATE, 2 s busy timeout, in `asyncio.to_thread`); every erasing connection sets `secure_delete` (mahw.py:68-71, adaptive.py, approvals.py, dhikr.py, sakk.py, and the other stores in the diff); Dhikr now has a 5 s busy timeout (dhikr.py:513-521). Tests: test_account_deletion.py:997 (no VACUUM in the request), :1025 (never holds the server or other people's writes), :1096, :1128 (retry repeats no heavy work). 188 passed (test_account_deletion, test_sakk, test_accounts, test_cookbook, test_unattended_approvals).
- **S1 closed.** real_sweep.py: person sets a pause reason with a marker, deletes (200): sakk.db holds only the id, no marker (the old probe printed a SAKK row; now nothing). New receipts keep pause reason, browsed url/held/approved/page digests, connector names, held-action fingerprint and Ollama tag only as `mac()` digests (`keyed` list). Old receipts are closed by `Sakk.close` (sakk.py `close`, `old_words`, `walk`): words plus the unguessable id/digest beside them removed, every `display` cleared, closing receipt counts what went, key deleted.
  - Key destroyed: yes. `retire_key` deletes the row and the cache entry; export gives `digest_key: null`; sakk.db is `secure_delete` and the WAL is checkpointed (erasure.py `_write_ahead_logs` includes sakk.db).
  - verify_sakk.py: it calls `verify_export`, which now uses `walk`; test_sakk.py (closing a chain...) verifies online and offline, `included` true after `sign_day`, signed checkpoint still valid, and that marking one more receipt "erased" fails ("more receipts erased than the chain closed"). Tampering inside a receipt already marked erased is not detectable, but that is bounded by the closing count and is the stated cost.
  - Residual guessability (the builder's point): an old Ollama-pull receipt (`system`/`tag`) and a browse step with no page digests keep a hash that confirms a guessed tag or address (everything else in the body is known: owner, seq, at, prev). Judgment: acceptable, not a block. Rewriting would break published checkpoints, the exposure needs the sakk.db file plus a guess, the tag/URL space is small only for the Ollama case, and docs/accounts.md:357-359 and docs/sakk.md:52 say so plainly. A keyed digest cannot fix old rows (the key is the thing destroyed). It would be a should-fix only if the product claim were "no address ever", which the dialog avoids by saying "holds no word you typed and no address you browsed" (see S-b below).
- **S2 closed for new links.** main.py:1524 builds `/login?{kind}=1#k=<token>`; the fragment is never in a request line or Referer. LoginPage.tsx:115-129 reads it, then `navigate(... hash: "")` with replace; logic.ts `readMailLink(search, hash)` prefers the fragment, still reads `?k=`. Vitest (adminOnly, adminParts, account logic): 31 passed.
  - nginx mask: both docker/nginx.conf:20-22 and nginx-nossl.conf map `/login?...k=` to `k=[code]` in `$mizan_logged_uri`; the port-80 server also uses `mizan_masked`, and `$request` is not logged. The regex handles `?k=`, `?reset=1&k=`. Gaps (old links only, valid 30 min after the deploy): (a) the frontend container's own nginx (frontend/nginx-spa.conf, `location /`) uses the default access log with the full `$request`, so `docker logs frontend` holds `GET /login?reset=1&k=<code>` for old links; (b) nginx `error_log` prints the request line on upstream errors and is not masked. See S-a.
- **N1 closed.** erasure.py `_learned` deletes the hash-named keys of hifz, taallum, talaqqi, tajriba, qasd, ahl_dhikr from the memory DB. admin_learned.py: "learned state left for the deleted admin: []". Other per-person stores (episodes, Tadrib lessons, Khatimah, azm, learner.sqlite3, writing) live in `private/<sha256(owner)>` which the "private folder" step removes for everyone; Iqtisad ledger, held, escalations, receipts, spending have their own steps. Majlis/Wazn/Martaba/Tajdid keys are per agent/task, not per person. I found no per-person adaptive_state key outside the six.
- **N2 closed.** DELETE_ERASES / DELETE_KEPT (sakk.db, mahw.db, revocations.json with why) / DELETE_NOT_ERASED in logic.ts, rendered in AccountPage.tsx; test_account_deletion.py:1582 holds the dialog to docs/accounts.md.
- **N3 closed.** adminOnly.tsx `RequireAdminPage` on tasks, queue, knowledge, notebooks; Channels and Majlis draw `AdminOnly` for non-admins and stop fetching admin routes; `ADMIN_ONLY_PAGES` is checked against the router by adminOnly.spec.tsx.

## 7. /proc/mizan-nope
`tests/test_sakk.py::test_a_new_checkpoint_is_signed_when_a_chain_moves` fails identically on the merge base with main (b591748, `git merge-base HEAD origin/main` = b5917482b6ad74d8f090d1bc94c14a589fed408e): `FileNotFoundError: '/proc/mizan-nope'` from connectors/secrets.py:59 (`mkdir`), because the test does not take a tmp data dir. Pre-existing, not caused by this branch.

## 6. Decision numbers
D-0264 to D-0269 were recorded (D-0264 too, not only 0265-0269). main's file ends at D-0263. Note only; renumber at merge if another branch claims the range.

## New findings

- **S-a (note): old mail-link code reaches two logs unmasked.** frontend/nginx-spa.conf (default access log, `location /`) and nginx error_log. Only links mailed before the deploy, good 30 minutes. Repro: `curl 'http://frontend:3000/login?reset=1&k=ABC'` then `docker logs frontend` shows the query. Fix: `access_log off;` (or the masked format) in a `location = /login` of nginx-spa.conf.
- **S-b (should-fix, small): a late receipt after the chain is closed re-creates the key and keeps plain words.** Probe c4probe/late_receipt.py: `close("zed")` (key deleted), then `sakk.record("zed","browse",{...url...},"Shahid goto https://secret.example/x",keyed=("url",))` gives keys row count 1 for the deleted owner, a receipt 3 after `account_erased`, chain still verifies, and the plain URL sits in the `display` column. Needs a run finishing after deletion (tool already past the `being_deleted` checks), so low probability, but it breaks "key destroyed, display cleared". Fix: in `Sakk.append`, refuse an owner whose last receipt is `account_erased` (or check `auth.being_deleted`/tombstone).
- **S-c (note): flash of "Only an administrator can open this" for administrators.** ChannelsPage.tsx and MajlisPage.tsx use `useIsAdmin()`, false while `/me` loads, so an admin briefly sees the notice (RequireAdminPage handles loading, these do not). Cosmetic.
- **Note: checkpoint wait.** `_checkpoint` waits up to 2 s per WAL database in a worker thread; busy fails the step with 503 and the account is kept (retry works). Under constant readers a deletion could need retries; no event-loop stall.
- Authorization: no new route; deletion still requires password, refuses API keys, serialized by `_deletion_lock`. `_check_current` now verifies the password in a thread. No cross-person read/delete path found. Migration of existing receipts: only at close, per chain, idempotent on retry (test asserts `{"erased":0,"keys":0}` second time).

**Flips to BLOCK:** none found; S-b would become a block only if a straggler run were shown to survive `drop_live` in practice.
