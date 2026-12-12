# Iqtisad (اقتصاد): hard spending limits

Every paid model call is checked against its user's remaining budget **before it is sent**. Its answer length is capped to what the money left can pay for. A limit is therefore a hard stop that no single call can cross, not a warning after the fact. Spending is held to a measure (al-Furqan 25:67).

The code is in `backend/api/iqtisad.py`. It is called from the paid providers in `backend/providers.py` (Anthropic, OpenAI and OpenRouter, for both normal and streamed calls) and from the Qwen3 serverless client (`backend/api/qwen3_client.py`, RunPod), priced as `qwen3/<QWEN3_MODEL>`, the server's own model, whatever model a caller names, and from the RunPod job providers (`backend/providers_ruh_remote.py`: Ruh remote and MiniMind, and the hybrid over either), priced as `runpod/<provider>`. Every caller (chat, Lisan, debug mode, the AGI test, summaries, deep research, the Qwen3 routes, Compare, `/api/ruh/generate`) goes through those. Local models (Ollama, the local Ruh checkpoint, the owned model) cost nothing and are not metered: a model whose price is zero (`local/…`) is admitted even when every limit is used up. A $0 row is read only under its own bare name (`llama3.2`, `qwen3.8`, `ruh-local`) or a local runtime's prefix (`local/`, `ollama/`, `ruh/`), never under another provider's prefix: `qwen3/llama3.2` or `openrouter/llama3.2` is unpriced, not free (`prices.LOCAL_PREFIXES`). A paid provider sent such a name (an OpenAI-compatible endpoint, OpenRouter, xAI, a personal agent's chosen model) is admitted as `remote/<name>`, unpriced unless an override names it (`prices.local_only`, `providers._admit`); Ollama and the servers you run (llama.cpp, vLLM, LM Studio) stay free.

Qwen3 has no list price: until an administrator adds one to `MIZAN_PRICE_OVERRIDES` (for example `qwen3/qwen3-0.6b-quran:0.2/0.2`), a person under a limit is refused it like any unpriced model. The model field of a `/v1/qwen3/*` request does not choose the price: someone who is not an administrator is sent the server's own model whatever they name (the field is ignored, not refused, so the answer is the same 402 when the money is used up), and an administrator may name another model, still charged as the server's own. The client admits and settles every call itself (`generate`, `generate_sync`, `stream`/`generate_stream`, the health probe), so the provider, the `/api/v1/qwen3/*` routes (also served as `/v1/qwen3/*`; both need a credential) and the sense rerank of `/v1/disambiguate` cannot reach the endpoint unmetered. A refusal is HTTP 402 `{"code": "budget_exhausted", "budget": {…}}` before anything is sent; `/v1/disambiguate`'s best-effort rerank keeps its deterministic answer instead, while `/v1/qwen3/disambiguate` answers 402. A streamed answer is admitted before its first byte and settled when the response ends, however it ends (the endpoint reports no usage for a stream, so it is charged at its bound for what it streamed). A 4xx from the endpoint, or Qwen3 switched off or not configured, charges nothing; a failure after the request may have run (timeouts, retries used up, an unreadable answer) is charged at its bound. The client's retries (up to `QWEN3_MAX_RETRIES`) are one admitted call. Only the endpoint's token counts are charged, never a cost it reports for itself.

A RunPod job (`ruh-remote`, `mizan-minimind`, and `mizan-hybrid` when its base is one of them) runs on the server's RunPod account, so it is admitted in `RuhRemoteProvider.create`, the one place every such job passes, whoever sends it: the chat's model field, a personal agent on that provider, `/api/compare`, `/api/ruh/generate`. It is priced per token as `runpod/ruh-remote` or `runpod/mizan-minimind` from `MIZAN_PRICE_OVERRIDES` (for example `runpod/ruh-remote:0.5/2`: work out what a GPU second costs you and how many tokens the worker writes in one). A job with no price is refused for anyone signed in who is not an administrator, whatever `MIZAN_BUDGET_UNPRICED` or the limits say: it is never free. The job is sent with the bound it was admitted for (MiniMind's at most 256 tokens), counts toward the person's limits and the server-wide day, and is charged once: a job the endpoint refuses (a 4xx other than 429) costs nothing; a job that ran is charged the worker's reported tokens, or its whole bound when it reported none or failed after it was accepted. A refusal is HTTP 402 `budget_exhausted` on `/api/ruh/generate` and `/api/compare` (a Compare round with one refused model is not kept; answers other models already gave are charged) and `error_code: budget_exhausted` in a chat.

## How a call is admitted

| Part of the call | How MIZAN bounds it |
|---|---|
| Input | **Hard bound:** a byte-level tokenizer makes at most one token per UTF-8 byte of the request, so the byte count is an upper bound.<br>**Learned estimate:** once a model has been seen at least three times, MIZAN uses its learned tokens-per-byte ratio (exponentially weighted mean + 2σ), which is cheaper.<br>**Near the limit:** whenever the money left is within twice the learned estimate, MIZAN goes back to the hard bound.<br>**Images:** each counts at the provider's documented ceiling.<br>**Anthropic prompt-cache writes:** counted at 1.25× input. |
| Output | `max_tokens` is capped at what the money left buys. Providers enforce `max_tokens`, so this bound holds. If even this model's learned 10th-percentile answer no longer fits, the call is refused instead of being cut short. |
| Calls running at the same time | Each admitted call reserves its worst case until it is settled, so two calls in parallel cannot spend the same money. Reading what is spent and in flight and making the reservation are one step under one lock (`_ADMIT_LOCK`), so two calls admitted at the same moment cannot both fit into the same money. The same reservations count against the server-wide day below. |
| A model with no known price | Refused while a limit applies (`MIZAN_BUDGET_UNPRICED=refuse`, the default). With `allow` it runs and is charged what the provider reports. |
| OpenRouter fallback models | The request is priced at the most expensive model OpenRouter may serve it with. |

## How a call is settled

When a call ends, MIZAN records what it cost:

- **Provider-reported cost** (for example OpenRouter's `usage.cost`) is charged when it is sent.
- **Otherwise, the price table:** the reported token counts are priced from `api.prices`, including cache reads (0.1×) and cache writes (1.25×) on Anthropic.
- **Cut off before usage arrived:** a stream that broke or a request that timed out may still have run upstream. Whatever the provider did not report is charged from what MIZAN knows: the request's size (at the model's learned mean tokens per byte once it has three observations, else one token per byte, plus each image at its ceiling), plus the output that was visibly streamed. An unreported call is never free.
- **Rejected with an explicit HTTP error** (a status code, such as 429 or 5xx): nothing was generated, so nothing is charged and the reservation is freed.

Each settled call also updates the model's learned input ratio and output size.
The learned ratio also sizes the agent's prompts to the model's window
(`iqtisad.tokens_per_byte`, used by `providers.token_scale`). Each settled call
inside an agent run is counted for that run (`iqtisad.bind_run`: tokens, USD,
calls; a run started inside it adds to the same count), which an agent's own
`max_run_tokens` and `max_run_usd` settings are read against.

## Fixed-price actions

A paid action that is not a model call, such as a WhatsApp template message
([Bab](bab.md)), goes through `charge_fee`: it is sent only when the owner's
daily and monthly limits and the server-wide day (with what is in flight) leave
room for its price, and it is recorded in the same ledger (`source: fee`), checked and
recorded in one step under the same lock as a model call's reservation.

Texts and calls ([phone.md](phone.md)) are fees too. `fee_fits` answers whether
`charge_fee` would admit a price now, recording nothing, so the person is told
before they are asked to allow a text or call they could not pay for. `settle_fee`
lowers a fee row to what the action really cost, never above what was admitted:
0 when Twilio surely did not send a text, and for a call, admitted at its longest
length (`MIZAN_PHONE_CALL_MAX_MINUTES` × the minute price) before dialing, the
minutes Twilio reports once the call ends (`phone:text`, `phone:code`,
`phone:reply`, `phone:call`).

## Prices

`backend/api/prices.py` holds the list prices, in this order:

1. `MIZAN_PRICE_OVERRIDES`
2. the static table
3. live OpenRouter catalog prices, refreshed with the model limits and saved in `$MIZAN_DATA_DIR/prices_live.json`, so a restart without network still knows them. OpenRouter's negative "variable price" entries are treated as unknown.

## Limits

| Setting (System settings) | Meaning |
|---|---|
| `MIZAN_BUDGET_DAILY_USD` | Limit per user per local day. Empty means no limit. |
| `MIZAN_BUDGET_MONTHLY_USD` | Limit per user per calendar month. Empty means no limit. |
| `MIZAN_BUDGET_ALL_DAILY_USD` | What everyone who is not an administrator may spend **together** in one UTC day. Unset, empty or reset: $20 (a blank line in an env file is never a choice). `0`: nobody but administrators may use a paid model. Only the written word `off` removes the limit for everyone together, in `.env` and on the settings page. |
| `MIZAN_BUDGET_UNPRICED` | `refuse` (default) or `allow` for models with no known price. |

Who each limit applies to:

- **Server default:** the two server limits apply to every user who is not an administrator.
- **Per-user limit (administrator):** an administrator can set limits for any user, including another administrator, with `PUT /api/iqtisad/limits/{user_id}`. These replace the server default for that user, period by period: a period the administrator leaves empty keeps the server default for it (and for a person who is not an administrator, the built-in day), so setting only a monthly limit never lifts the daily one. Empty values for both return the user to the default.
- **Everyone together:** `MIZAN_BUDGET_ALL_DAILY_USD` bounds the sum over every person who is not an administrator, on top of each one's own limit. Each person's limit bounds one account; this ceiling bounds what many accounts made from one place can spend (sign-ups are limited too, see [accounts.md](accounts.md)). Every call of such a person counts toward the day's total, whether or not a ceiling is set, so a ceiling set at noon sees the morning; calls in flight are reserved against it like a person's own. Erasing an account removes its spend rows but never lowers the day's total.
- **Own limit (every user):** every user can set their own limits with `PUT /api/iqtisad/limits`. These only make the budget smaller: the lowest limit that applies wins.

The day is the user's local day. Its timezone is the place the user set for prayer times (Muraqabah), else the timezone remembered from the first chat that sent one, else UTC. A chat that later sends another timezone never moves the spending day, since that would renew the daily limit early.

## What the user sees

- **Settings → Spending:**
  - today and this month against the limits, with when each renews;
  - spend per day for the last 30 days;
  - spend per model this month;
  - the user's own limits.
  - Administrators also see every user's spend this month and can set their limits.
- **When the budget is used up:** the chat ends with "Your daily model budget of $X is used up … It renews at …" (error code `budget_exhausted`).
- **When everyone's day is used up:** "Today's model spending for everyone on this server is used up … It renews at midnight UTC, or an administrator can raise it." Same code `budget_exhausted`; the `budget` object names which limit with `scope`: `person` or `server`.
- **Work that needs no model:** MIZAN's own tools still answer. Quran and hadith quotes, calculations and dates need no model.
- **Tadbir recipes:** a recipe that needed the language model says why it stopped.

## Storage

`$MIZAN_DATA_DIR/iqtisad.db` has five tables:

- `spend`: one row per call, with the owner, local day and month, model, tokens, cost, whether the cost came from the provider, the table or a bound, the chat request it was made for (`request_id`) and the Lisan task that made it (`task`, empty when the model answered in words), so spend can be split by request and by kind of work ([teacher-calls.md](teacher-calls.md));
- `limits`
- `zones`
- `calibration`: the learned ratios;
- `totals`: what everyone who is not an administrator spent on each UTC day (no owner, so erasing an account leaves it).

If the data directory cannot be written and a limit applies, no paid call runs (fail closed). With no limit, calls run and are not recorded.

## API

- `GET /api/iqtisad`: your spend, limits, renewal times, history and per-model totals.
- `PUT /api/iqtisad/limits`: body `{"daily_usd": number | null, "monthly_usd": number | null}`, sets your own limits.
- `GET /api/iqtisad/all` (administrators): this month's spend for every user.
- `PUT /api/iqtisad/limits/{user_id}` (administrators): sets one user's limits.


## Known limits

- **Mem0 recall:** with `MEM0_ENABLED` and the `mem0ai` package (neither is on by default), every chat turn embeds its request with the server's OpenAI or OpenRouter key (`backend/memory/mem0_store.py`, recalled in `agents/base.py`). These embedding calls are not admitted or charged by Iqtisad, for anyone. Each costs a fraction of a cent; turn Mem0 off on a server where people who are not administrators must not spend the server's key at all.
- **A Compare round with one refused model:** the other models' answers were already admitted and are charged, though the round is not kept ([compare.md](compare.md)). Nothing goes past a limit.
- **A RunPod 429 or 5xx:** MIZAN cannot tell whether the job ran, so it is charged its whole bound (a 4xx other than 429 is given back). This charges a person too much, never too little.

## The built-in limit

A person who is not an administrator and has no limit set by one may spend **$1 a day**
from the server's model key (`MIZAN_BUDGET_BUILTIN`, Settings → Developer → System
settings, `on` by default). Setting `MIZAN_BUDGET_DAILY_USD` (or a per-person limit)
replaces it, `0` means nothing may be spent, and `off` removes the built-in limit
on purpose. Free local models (priced 0) are not blocked; a hosted model with no price
follows `MIZAN_BUDGET_UNPRICED` as before. When the limit is reached the chat says in
plain words when it renews and points to Settings → Spending.
