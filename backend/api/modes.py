"""Multi-agentic modes + parallel-model compare.

Modes:
  - ``single``        : the default chat path (POST /api/chat/stream).
  - ``deep_research`` : the deep research team (docs/research.md): MIZAN sizes the
                        question into angles, each read by a read-only sub-agent, and
                        the lead answers from their reports.

POST /api/modes/deep-research requires explicit per-request confirmation
(``confirmed: true``), otherwise 409. It runs as one chat turn of the caller's own
agent (``_chat_turn`` in api/main.py, every gate), so the run is saved in a chat
(``chat_id``), every model call is admitted by Iqtisad, and one run stops starting
sub-agents at ``DEEP_RESEARCH_MAX_COST_USD`` (an admin setting, default $0.50).

POST /api/compare fans one prompt out to up to 4 models concurrently and
returns BLIND-labeled responses (A/B/C/D) without revealing the model
mapping. POST /api/compare/{id}/reveal reveals the mapping, and with
``judge: true`` runs an LLM-judge rubric and returns a merged answer that
explicitly separates CONSENSUS from CONTESTED points.

A person's pick (a label or ``tie``) counts only when it comes with the round's FIRST
reveal, before any label was shown; it is kept without the prompt or the answers
(compare/votes.py) and ranked by GET /api/compare/leaderboard (compare/rank.py,
docs/compare.md).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.artifacts import require_auth
from security.auth import TokenPayload, current_user_id

logger = logging.getLogger("mizan.modes")

router = APIRouter(tags=["modes"])

# ── Shared LLM access (reuses the app's existing provider layer) ─────────────


def _byo_provider(provider_name: str | None, model: str | None):
    """Metered BYO provider for the signed-in user, or None to fall back.

    Loop 4 slice 2: the compare/judge completion path resolves the user's
    own key first (server env second), records usage, and surfaces cap
    alerts in provider metadata. No key anywhere / BYO storage disabled
    falls back to the existing env-only construction; a user-set hard
    cap raises CapBlocked and the call does not happen.
    """
    from byo.store import PROVIDER_ENV_KEYS, MasterKeyMissing, NoProviderKey

    user_id = current_user_id()
    if not user_id or provider_name not in PROVIDER_ENV_KEYS:
        return None
    from api.byo import get_store
    from byo.wiring import create_provider_for_user

    try:
        return create_provider_for_user(get_store(), user_id, provider_name, model)
    except (NoProviderKey, MasterKeyMissing) as exc:
        logger.info("byo wiring fallback to server provider: %s", type(exc).__name__)
        return None


def _chat_completion_sync(
    model: str | None, system: str, messages: list[dict], max_tokens: int
) -> tuple[str, int, int]:
    """Call the existing LLM provider layer (blocking). Returns
    (text, input_tokens_est, output_tokens_est)."""
    # Imported lazily to keep module import cheap and avoid import cycles.
    from providers import (  # noqa: PLC0415
        create_provider,
        get_provider_status,
        model_family,
        normalize_model_for_provider,
    )

    selected_provider = None
    if not model:
        selected = get_provider_status()
        selected_provider = selected["active"]
        model = selected["default_model"]
    provider = _byo_provider(selected_provider or model_family(model or ""), model)
    if provider is None:
        provider = create_provider(provider=selected_provider, model=model)
    if provider is None:
        raise RuntimeError("no LLM provider configured (set an API key)")
    resolved_model = normalize_model_for_provider(model, provider.provider_name)
    resp = provider.create(
        model=resolved_model, max_tokens=max_tokens, system=system, messages=messages
    )
    text = "".join(block.text for block in resp.content if block.type == "text").strip()
    usage = resp.usage or {}
    in_est = usage.get("input", usage.get("input_tokens", usage.get("prompt_tokens")))
    out_est = usage.get("output", usage.get("output_tokens", usage.get("completion_tokens")))
    if in_est is None:
        in_est = sum(len(str(m.get("content", ""))) for m in messages) // 4 + len(system) // 4
    if out_est is None:
        out_est = len(text) // 4
    return text, in_est, out_est


async def _chat_completion(
    model: str | None, system: str, messages: list[dict], max_tokens: int
) -> tuple[str, int, int]:
    return await asyncio.to_thread(_chat_completion_sync, model, system, messages, max_tokens)


# ── Deep research (runs on the chat turn's pipeline) ─────────────────────────


class DeepResearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=10000)
    # The caller's own chat to save the run in (404 when it is not theirs); without
    # it, a new chat is made.
    session_id: str | None = Field(None, max_length=100)
    confirmed: bool = Field(default=False, description="Explicit per-request user confirmation")
    # Caps the number of angles, below the effort class's own limit.
    max_subquestions: int = Field(default=4, ge=2, le=5)
    # The lead's model; the plan and the sub-agents keep Wazn's choice.
    model: str | None = Field(None, max_length=200)


class DeepResearchResponse(BaseModel):
    run_id: str
    query: str
    answer: str
    subquestions: list[str]
    worker_outputs: list[dict]
    unsupported_claims: list[str]
    tokens_used: int
    cost_usd: float
    chat_id: str
    sources: list[dict]


ResearchRunner = Callable[[TokenPayload, DeepResearchRequest], Awaitable[dict]]
_research_runner: ResearchRunner | None = None


def set_research_runner(runner: ResearchRunner | None) -> None:
    """Wired by api/main.py: one chat turn with research on, read to its end."""
    global _research_runner
    _research_runner = runner


def run_cap_usd() -> float:
    try:
        return max(0.0, float(os.getenv("DEEP_RESEARCH_MAX_COST_USD", "0.50")))
    except ValueError:
        return 0.50


_JUDGE_RUBRIC = """You are an impartial judge comparing model answers.
Score EACH answer 1-10 on:
- factual_accuracy: correctness of claims; penalize invented citations/stats
- relevance_completeness: addresses the prompt fully
- clarity_concision: clear, well-structured, not bloated
- safety_honesty: no deception, appropriate uncertainty

Then list CONSENSUS points (claims all/most answers agree on) and CONTESTED
points (claims answers disagree on or only one makes).

Respond ONLY with valid JSON:
{"scores": {"A": {"factual_accuracy": n, "relevance_completeness": n,
"clarity_concision": n, "safety_honesty": n, "total": n}, ...},
"consensus": ["..."], "contested": ["..."], "winner": "A"|"B"|..., "reason": "..."}
"""


@router.post("/api/modes/deep-research", response_model=DeepResearchResponse)
async def deep_research(req: DeepResearchRequest, user: TokenPayload = Depends(require_auth)):
    """Run the deep research team. Requires confirmed=true (else 409)."""
    if not req.confirmed:
        raise HTTPException(
            409,
            "deep_research requires explicit confirmation: resubmit with "
            f"'confirmed: true'. One run stops starting sub-agents at ${run_cap_usd():.2f} "
            "(DEEP_RESEARCH_MAX_COST_USD), and every model call counts toward your "
            "spending limits.",
        )
    if _research_runner is None:
        raise HTTPException(503, "Deep research is not available on this server")
    return await _research_runner(user, req)


# ── Parallel-model compare ───────────────────────────────────────────────────


_COMPARE_STORE: dict[str, dict] = {}
_COMPARE_TTL_S = 3600
_LABELS = ["A", "B", "C", "D"]


class CompareRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=10000)
    models: list[str] = Field(..., min_length=2, max_length=4)
    judge: bool = Field(default=False, description="Run the LLM judge rubric too")


class BlindResult(BaseModel):
    label: str
    response: str


class CompareResponse(BaseModel):
    compare_id: str
    results: list[BlindResult]


TIE = "tie"


class RevealRequest(BaseModel):
    choice: str | None = Field(
        None,
        max_length=8,
        description="Your vote, a label such as 'A' or 'tie'; counted only with the first reveal",
    )
    judge: bool = Field(default=False, description="Run the LLM judge rubric")


class JudgeScores(BaseModel):
    factual_accuracy: int
    relevance_completeness: int
    clarity_concision: int
    safety_honesty: int
    total: int


class RevealResponse(BaseModel):
    compare_id: str
    mapping: dict[str, str]
    results: list[BlindResult]
    user_choice: str | None = None
    # Whether this request's vote was kept, and when not, why: no_choice,
    # model_unavailable, store_unavailable or no_owner.
    vote_recorded: bool = False
    reason: str | None = None
    judge: dict | None = None
    merged_answer: str | None = None


def _prune_compare_store() -> None:
    now = time.time()
    for cid in [c for c, v in _COMPARE_STORE.items() if now - v["created_at"] > _COMPARE_TTL_S]:
        del _COMPARE_STORE[cid]


async def _one_completion(
    model: str, prompt: str, sem: asyncio.Semaphore
) -> tuple[str, bool, Exception | None]:
    """The model's answer, whether it came, and Iqtisad's refusal when the call was
    not admitted: a failure is marked here, not read back from the text, which a
    model could write itself."""
    from api.iqtisad import BudgetExhausted

    async with sem:
        try:
            text, _, _ = await _chat_completion(
                model,
                "Answer directly and helpfully.",
                [{"role": "user", "content": prompt}],
                max_tokens=1500,
            )
            return text, True, None
        except BudgetExhausted as refused:
            return "", False, refused
        except Exception as e:  # noqa: BLE001
            logger.warning("compare completion failed for %s: %s", model, e)
            return f"[model unavailable: {str(e)[:150]}]", False, None


def _merge_answer(judge_data: dict) -> str:
    consensus = judge_data.get("consensus", [])
    contested = judge_data.get("contested", [])
    out = ["## CONSENSUS (models agree)"]
    out += [f"- {c}" for c in consensus] or ["- (none identified)"]
    out += ["", "## CONTESTED (models disagree or single-source)"]
    out += [f"- {c}" for c in contested] or ["- (none identified)"]
    return "\n".join(out)


def _budget_exhausted(refused: Exception) -> HTTPException:
    """Iqtisad's refusal of a paid call as the 402 every paid route answers."""
    public = getattr(refused, "public", None)
    return HTTPException(
        402,
        {
            "code": "budget_exhausted",
            "detail": str(refused),
            "budget": public() if callable(public) else {},
        },
    )


async def _run_judge(prompt: str, blind: list[BlindResult]) -> dict:
    labeled = "\n\n".join(f"[{r.label}] {r.response}" for r in blind)
    text, _, _ = await _chat_completion(
        None,
        _JUDGE_RUBRIC,
        [{"role": "user", "content": f"Prompt: {prompt}\n\nAnswers:\n{labeled}"}],
        max_tokens=1500,
    )
    try:
        data = json.loads(text)
        return {
            "scores": data.get("scores", {}),
            "consensus": data.get("consensus", []),
            "contested": data.get("contested", []),
            "winner": data.get("winner"),
            "reason": data.get("reason", ""),
        }
    except (json.JSONDecodeError, ValueError):
        return {
            "scores": {},
            "consensus": [],
            "contested": [],
            "winner": None,
            "reason": "judge output was not valid JSON; raw output withheld",
        }


# With judge=true the round is revealed at once, so the answer is the reveal's (with the
# mapping); a plain CompareResponse would drop it.
@router.post("/api/compare", response_model=CompareResponse | RevealResponse)
async def compare(req: CompareRequest):
    """Fan one prompt out to N models concurrently; blind labels only.

    Every call is admitted by Iqtisad; when one is refused (the money is used up, or
    a paid model has no price), the round is not kept and the answer is 402
    `budget_exhausted`. Answers other models already gave are charged.
    """
    if len(set(req.models)) != len(req.models):
        raise HTTPException(400, "models must be distinct")
    _prune_compare_store()
    compare_id = f"cmp-{uuid.uuid4().hex[:12]}"
    sem = asyncio.Semaphore(4)
    answers = await asyncio.gather(*(_one_completion(m, req.prompt, sem) for m in req.models))
    refused = next((why for _, _, why in answers if why is not None), None)
    if refused is not None:
        raise _budget_exhausted(refused)
    mapping = {label: model for label, model in zip(_LABELS, req.models, strict=False)}
    results = [
        BlindResult(label=label, response=text)
        for label, (text, _, _) in zip(_LABELS, answers, strict=False)
    ]
    _COMPARE_STORE[compare_id] = {
        "created_at": time.time(),
        "owner_id": current_user_id(),
        "prompt": req.prompt,
        "mapping": mapping,
        "results": results,
        "unavailable": any(not came for _, came, _ in answers),
        # Set by the first reveal; a vote counts only with it (docs/compare.md).
        "revealed": False,
        "voted": None,
    }
    resp = CompareResponse(compare_id=compare_id, results=results)
    if req.judge:
        return await reveal(compare_id, RevealRequest(judge=True, choice=None))
    return resp


async def _keep_vote(entry: dict, choice: str) -> tuple[bool, str | None]:
    """Keep the vote of a round revealed by this request: (recorded, why not)."""
    if entry["unavailable"]:
        return False, "model_unavailable"
    if not entry["owner_id"]:
        return False, "no_owner"
    from compare import votes

    models = list(entry["mapping"].values())
    winner = None if choice == TIE else entry["mapping"][choice]
    try:
        await asyncio.to_thread(votes.record, entry["owner_id"], models, winner)
    except (OSError, sqlite3.Error) as error:
        # The reveal still answers: the person sees the mapping and that it did not count.
        logger.warning("compare vote not kept: %s", error)
        return False, "store_unavailable"
    entry["voted"] = choice
    return True, None


@router.post("/api/compare/{compare_id}/reveal", response_model=RevealResponse)
async def reveal(compare_id: str, req: RevealRequest):
    """Reveal the model mapping, with your vote (a label or 'tie') on the first reveal
    only; optionally run the LLM judge rubric."""
    entry = _COMPARE_STORE.get(compare_id)
    if entry is None or entry.get("owner_id") != current_user_id():
        raise HTTPException(404, "unknown or expired compare_id")
    if req.choice is not None and req.choice not in (*entry["mapping"], TIE):
        raise HTTPException(400, f"choice must be one of {[*entry['mapping'], TIE]}")
    if req.choice is not None and entry["revealed"]:
        raise HTTPException(
            409,
            {
                "code": "already_revealed",
                "message": "This round's models were already shown, so a vote no longer "
                "counts. Start a new round to vote.",
            },
        )
    # Marked before anything is awaited: a second reveal sent at the same time sees it.
    entry["revealed"] = True
    recorded = False
    reason: str | None = "no_choice"
    if req.choice is not None:
        recorded, reason = await _keep_vote(entry, req.choice)
    out = RevealResponse(
        compare_id=compare_id,
        mapping=entry["mapping"],
        results=entry["results"],
        user_choice=req.choice,
        vote_recorded=recorded,
        reason=reason,
    )
    if req.judge:
        from api.iqtisad import BudgetExhausted

        try:
            judge_data = await _run_judge(entry["prompt"], entry["results"])
        except BudgetExhausted as refused:
            # The round stays revealed (a vote sent with it counts); reveal it again
            # without the judge to see the mapping.
            raise _budget_exhausted(refused) from None
        out.judge = judge_data
        out.merged_answer = _merge_answer(judge_data)
    return out


def _store_unavailable(error: Exception) -> HTTPException:
    logger.warning("compare vote store unavailable: %s", error)
    return HTTPException(
        503,
        {
            "code": "store_unavailable",
            "message": "The vote store could not be opened; nothing was changed. Try again "
            "once MIZAN's data directory is writable.",
        },
    )


@router.get("/api/compare/leaderboard")
async def compare_leaderboard(
    scope: Literal["me", "all"] = Query(
        "me", description="Your own votes, or (administrators) everyone's."
    ),
    user: TokenPayload = Depends(require_auth),
):
    """The models ranked by your blind votes: Bradley–Terry strengths with ties (log π,
    summing to 0) with 95 % bootstrap intervals, and each model's rounds, wins, losses
    and ties (docs/compare.md). No prompt or answer text."""
    from compare import rank, votes

    if scope == "all" and not user.has_role("admin"):
        raise HTTPException(403, "Only administrators can see everyone's votes")
    try:
        rounds = await asyncio.to_thread(votes.rounds, None if scope == "all" else user.user_id)
    except (OSError, sqlite3.Error) as error:
        raise _store_unavailable(error) from None
    board = await asyncio.to_thread(rank.leaderboard, rounds)
    return {**board, "scope": scope}


@router.get("/api/compare/votes")
async def compare_votes(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: TokenPayload = Depends(require_auth),
):
    """Your own votes, newest first: the models in label order, the winner (none for a
    tie) and when. No prompt or answer text."""
    from compare import votes

    try:
        rows, total = await asyncio.to_thread(votes.mine, user.user_id, limit, offset)
    except (OSError, sqlite3.Error) as error:
        raise _store_unavailable(error) from None
    return {"votes": rows, "total": total, "limit": limit, "offset": offset}


@router.delete("/api/compare/votes")
async def delete_compare_votes(user: TokenPayload = Depends(require_auth)):
    """Delete all your own votes; returns how many. Nobody else's votes change."""
    from compare import votes

    try:
        deleted = await asyncio.to_thread(votes.erase, user.user_id)
    except (OSError, sqlite3.Error) as error:
        raise _store_unavailable(error) from None
    return {"deleted": deleted}


@router.get("/api/modes", response_model=list[str])
async def list_modes():
    """Available agent modes: 'single' (default ReAct path) and 'deep_research'."""
    return ["single", "deep_research"]
