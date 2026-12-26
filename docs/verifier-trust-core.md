# Verifier trust core (Loop 2, slice 1)

Deterministic core of the checkpoint/child-history/namespaced-SSE spec,
proven by `tests/test_verifier_trust_core.py`,
`tests/test_verifier_slice11_fixes.py` and
`tests/test_verifier_store_api.py`. No LLM calls.

## What landed

- `backend/verifier/claims.py` — claim layer. Every claim carries an
  honesty tag (`verified` / `from-earlier` / `could-not-verify`), pinned
  source refs (kind + ref + edition), and an epistemic label (observation /
  reason / verified-transmission / intuition / private-inspiration).
  A `verified`/`from-earlier` claim without sources is rejected in code.
  Claims are immutable and content-addressed (`claim_id` = canonical hash).
- `backend/verifier/chain.py` — append-only hash-chain checkpoint log.
  Each checkpoint hashes `prev_hash` + canonical-JSON payload;
  `verify()` detects mutation, reorder and deletion and names the first
  broken seq. Corrections append a `supersedes` checkpoint; there is no
  update/delete API. `to_dict()` emits the spec §6.2 audit-bundle shape.
- `backend/verifier/judge.py` — independent-verifier interface. Claim +
  evidence + named decision rule in, typed verdict
  (`pass` / `fail` / `could-not-verify`) out. The generator cannot grade
  itself: equal actor ids raise `SelfGradingError`. Pass/fail verdicts
  must carry `rationale_refs` (spec §4 guard). `ThresholdRule` is the
  first rule: any contradiction fails, support below threshold is
  could-not-verify, never a soft pass.

Imports are container-canonical (`from verifier...`), never `backend.`.

## Slice 1.1 hardening (independent-verifier fixes)

- Actor ids are normalized (strip + casefold; zero-width/control and
  internal whitespace rejected), so spelling variants cannot bypass the
  self-grading ban.
- Bundle import verifies before trusting: `bundle_version`, chain
  integrity and `chain_head` are checked, and the genesis hash commits
  to `run_id`, so a truncated or re-labelled bundle is rejected. A fully
  re-forged bundle with a recomputed head still passes without an
  external anchor (published head/signature) — documented boundary.
- Evidence `excerpt_hash` must be `sha256:<64 hex>`; duplicate evidence
  counts once toward thresholds. Verified/from-earlier claims require
  pinned source refs (edition + content hash, spec §3.1);
  intuition/private-inspiration cannot wear a verified tag.

## Slice 2: persistence + inspect API

- `backend/verifier/store.py` — SQLite append-only store
  (runs/checkpoints/claims/verdicts), chain verified on load, tampered
  rows raise, concurrent appends serialize into one valid chain.
  DB path: `MIZAN_VERIFIER_DB`, else `$MIZAN_DATA_DIR/verifier.db`, else
  relative `data/verifier.db` (never `/data` by default; CI-safe).
  Execution-tree fields (`parent_checkpoint_id`, `execution_id`,
  `namespace`) are inside the hashed checkpoint content; orphan parents
  are rejected. Run ownership is immutable.
- `backend/api/verifier_inspect.py` — read-only, auth-gated,
  owner-scoped inspect routes: list checkpoints, verify chain,
  claim + verdicts. Other users' runs/claims return 404.

## Deliberately not yet

- Namespaced SSE + resume (spec §5), replay engine, audit-bundle
  export/`verify_bundle.py` endpoint, HITL approval gate.
- Morphology/retrieval pipeline steps, BYO-key, UI — later slices.
- Verdict vocabulary mapping: pass → `supported`, fail → `contradicted`,
  could-not-verify → `insufficient_evidence` (spec §3.1). `unsupported`
  is a retrieval outcome, not a judge outcome.

## Honest boundary

The chain proves a trail was not altered after the fact and that a
distinct actor issued each verdict under a named rule. It does not prove
the verdict is correct — that claim belongs to the frozen eval set.

## Slice 3: demo flow + page

- `backend/verifier/demo.py` — one deterministic offline run:
  question -> [root_extract] -> evidence -> claim -> verdict_issue,
  through the same store/chain/judge. Evidence excerpts are hashed
  server-side; a verified/from-earlier claim's refs pin only against a
  matching evidence excerpt; self-grading and unpinned evidence are
  rejected before anything is recorded; duplicate evidence is deduped
  and reported. Run ids are content hashes, so retries are idempotent.
- Morphology uses the existing `qca.morphology_api.analyze_word`
  (deterministic, offline); root provenance may be `verified`, pattern
  stays `heuristic`, and an unavailable analyzer yields a labelled
  could-not-verify annotation, never a guessed root.
- `POST /api/verifier/demo/run` (auth, owner-scoped, 422 with reason)
  and the `/agents/verifier` page: one next action, verdict first, claims with
  honesty tags, evidence, morphology, chain status.
- Sealed mini-eval fixture (`tests/fixtures/verifier_mini_eval.json`,
  10 cases, sha256-frozen in the test) scores the flow against the
  plain citations-present baseline. It is builder-authored kill-test
  data, not independent gold; the correctness claim still belongs to a
  frozen, independently labelled eval set.
