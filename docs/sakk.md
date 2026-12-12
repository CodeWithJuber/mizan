# Sakk (صَكّ): signed receipts for everything MIZAN does

A *sakk* is a written deed. Every action MIZAN takes or holds for you is written as a receipt in **your own chain**, and the chains are signed in checkpoints, at least once a day. Nobody can change, remove or reorder a receipt later, not even an administrator with the database, without the chain showing it.

Code: `backend/security/sakk.py`, the `/api/sakk*` and `/api/public/*` routes in `backend/api/main.py`, `scripts/verify_sakk.py`, `frontend/src/components/SakkPanel.tsx`.

## What is written

| Receipt | When |
|---|---|
| `tool` | every tool call through `_execute_tool_safe`, whatever happened: done, held, declined, error or raised (not in a turn where no tool may run at all, a words-only answer or a Shura council evaluation, since nothing ran, and not in an evaluation: see below) |
| `held_decision` | you allowed or denied a held action: the SHA-256 fingerprint of its exact parameters as a keyed digest (`params`) and where you decided (`web`, `telegram`) |
| `setting` | an administrator changed system settings (in the `system` chain): which keys, by whom, and an HMAC of the new values, never the values. Channel tokens and allowlists change only this way; no agent tool can reach it |
| `approval` | you answered a live approval prompt |
| `erase` | you deleted a chat (Mahw), with how much was removed and how many traces were found |
| `scorecard` | an administrator published an AGI-test result (owner `system`) |
| `talim` | an administrator kept or undid a Ta'lim batch (owner `system`): the batch, the model taught, how many examples, by whom, and its P(worse) |
| `share`, `share_update`, `share_revoke` | you made, updated or turned off a share link: its id and chat as keyed digests, its kind and expiry, never the code or any words ([sharing.md](sharing.md)) |
| `browse` | each step of a Shahid browser run: the step, and as keyed digests its URL, the SHA-256 of the page snapshot, text and screenshot, the requests held and those the person allowed (the readable address is in the display line) |
| `waqf` | a pause or resume (Oversight): its scope and target, whether the breaker set it, and its reason as a keyed digest |
| `system` | an administrator pulled an Ollama model (Cookbook): the tag as a keyed digest |
| `account_erased` | the account was deleted and its chain closed: how many older receipts had words taken out (below) |

**Evaluations write no receipt.** An AGI-test run and a debug comparison are bound as evaluations (`memory/stateless.py` `evaluation`), and Sakk's `record_tool` and `record` write nothing inside one. What an evaluation's tools do in their sandbox is not an action of the administrator who started it, so it is kept out of their chain. The check is `stateless.evaluating()`, not `stateless.active()`: a person's own chat sent with `stateless: true` is not an evaluation, it acts for them, and every one of its tool calls keeps its receipt.

**What a receipt holds:**
- **Every receipt:** version, owner, sequence number, time, kind, and `prev` (the previous receipt's hash).
- **Tool receipts also:** the tool name, the outcome, and **HMAC-SHA256 digests** of the parameters and the result. A tool you connected (`mcp__<server>__<tool>`, a name you chose) is written `connector`, its name as a keyed digest in `named`; MIZAN's own tool names stay as they are.
- **Your words and addresses** that a receipt names (a pause's reason, a browsed address and what a page showed or held, a held action's fingerprint, an Ollama tag) are in its hashed body only as keyed digests; `keyed` lists those fields (D-0411).

Its `hash` is SHA-256 over the receipt's RFC 8785 canonical JSON ([`rfc8785`](https://github.com/trailofbits/rfc8785.py), Apache-2.0).

**No content is kept** in the hashed body. The digests use a key of your own, sealed with the data key, so:
- you can export the key and show that a receipt matches what you hold;
- nobody else can test a guess against a receipt.

Deleting a chat (Mahw) leaves its receipts: they say which tools ran and how they ended, with no words from the chat. The Mahw receipt says so under *kept*.

The short display line ("bash · held", "Shahid goto https://…") is outside the hashed fields: it carries the readable words for you, and can be cleared without breaking the chain.

## When an account is deleted

The chain stays, because signed checkpoints cover it (D-0217), but it is closed (`Sakk.close`, D-0411):

- receipts written before keyed digests (D-0411) held the words above in plain text. Those fields are taken out, with the id or digest beside them that nobody could guess (a pause's id, a held action's id, a tool's keyed digests, a page's digests); without it the hash kept for the chain cannot be used to test a guess of the words. The receipt keeps `erased`, the names of the fields that went;
- every display line of the chain is cleared;
- one last `account_erased` receipt counts the receipts erased;
- the digest key is deleted, so no keyed digest can be tested against a guess again, and an export gives `digest_key: null` (it never makes a key again).

An erased receipt can no longer be recomputed, so it is checked by its links: its place, its owner and the previous hash. Its own hash is pinned by the next receipt's link and by the signed head. The chain may hold no more erased receipts than the closing receipt counts, so nothing else can be hidden as "erased". `GET /api/sakk/verify` and `scripts/verify_sakk.py` report them (`erased with their owner: N`).

A closed chain takes no more receipts: one from a run that finishes after the deletion is refused (`ChainClosed`; no row, no new key, a log line with no content), so the deleted key is never made again.

What a closed chain still holds: the account id, each receipt's kind, time, outcome and sequence, tool names of MIZAN's own tools, ids, fixed words (`pause`, `allow`, `web`), and digests under a key that no longer exists. Two kinds of receipt written before keyed digests hold nothing unguessable beside the erased words: an Ollama pull (the tag) and a browse step that recorded no page (a refused or failed address). For those, the kept hash still lets someone with the database confirm a guessed tag or address together with the receipt's time. Rewriting the chain to remove that would break checkpoints already published, so it is not done.

Bytes that a version before `secure_delete` (D-0410) freed or moved can stay in a page that no later delete reaches. The runbook's one-time compaction after upgrading ([runbook.md](runbook.md), Data and backups) removes them from `sakk.db` too.

## Checking

**What the chain catches.** Each receipt names the hash of the one before it. Each of these is caught at the first receipt it affects:
- changing a receipt changes its hash;
- removing or reordering one breaks the sequence;
- rewriting one and recomputing its hash breaks the next receipt's link.

`GET /api/sakk/verify` (Settings → Receipts → **Verify my chain**) recomputes the whole chain and names the first receipt that fails.

**The signed checkpoints.** MIZAN signs, with an Ed25519 key of its own, the Merkle root of every chain's latest receipt: at least once a day (UTC), and again within ten minutes of any chain moving (and at once when an AGI test result is published), so the public root never lags the receipts. Nothing is signed when nothing changed:
- leaves and nodes are hashed as in RFC 6962;
- a leaf names its owner only as a SHA-256 digest;
- the roots and the public key are public: `/api/public/sakk`, and the reliability page.

A history therefore cannot be rewritten after it was signed, even by recomputing every hash, without the signed root changing.

**Checking it yourself, offline.** **Export to check elsewhere** gives you `mizan-sakk.json`: your chain, your digest key, MIZAN's public key and the Merkle proof of your chain in the latest signed root. Then:

```
pip install rfc8785 cryptography
python scripts/verify_sakk.py mizan-sakk.json --public-key <key from the reliability page>
```

It recomputes every hash and link, checks your chain's head is in the signed root, and checks the signature.

## Public reliability page

`/reliability` needs no sign-in. It shows:
- the latest published AGI-test result ([Imtihan](imtihan.md)), with the same aggregate charts as the admin page: per-block pass rates with 95% Wilson intervals, the weighted index, the cognitive-faculty profile (Quwa), agentic dimensions, games, Isnad support, calibration, consistency and work done;
- the published history;
- the signed Sakk roots and the public key.

**What is never published:** prompts, answers and per-task rows. The locked evaluation appears only as its block score.

**Publishing:** an administrator publishes a finished run from Settings → Developer → AGI test (**Publish on the public page**), and can remove it again. Publishing writes the report's SHA-256 into a `scorecard` receipt (`backend/imtihan/scorecard.py`).

## API

| Route | |
|---|---|
| `GET /api/sakk?limit=&before=` | your receipts, newest first |
| `GET /api/sakk/verify` | your chain checked: `{ok, receipts, head}` or `{ok: false, broken_at, problem}` |
| `GET /api/sakk/export` | your chain with your digest key and the signed proof |
| `GET /api/sakk/verify/all` | admin: every chain checked |
| `POST`/`DELETE /api/imtihan/runs/{id}/publish` | admin: publish or remove a run |
| `GET /api/public/reliability`, `/api/public/reliability/{run_id}` | public, rate-limited |
| `GET /api/public/sakk` | public key and the last 30 signed roots |

Back up `sakk.db` with the data volume. Its signing key is sealed with the data key, like connector secrets.
