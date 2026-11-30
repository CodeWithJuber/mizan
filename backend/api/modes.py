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
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.artifacts import require_auth
from security.auth import TokenPayload, current_user_id

logger = logging.getLogger("mizan.modes")

router = APIRouter(tags=["modes"])

# ── Shared LLM access (reuses the app's existing provider layer) ─────────────


def _chat_completion_sync(
    model: str | None, system: str, messages: list[dict], max_tokens: int
) -> tuple[str, int, int]:
    """Call the existing LLM provider layer (blocking). Returns
    (text, input_tokens_est, output_tokens_est)."""
    # Imported lazily to keep module import cheap and avoid import cycles.
    from providers import (  # noqa: PLC0415
        create_provider,
        get_provider_status,
        normalize_model_for_provider,
    )

    selected_provider = None
    if not model:
        selected = get_provider_status()
        selected_provider = selected["active"]
        model = selected["default_model"]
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


class RevealRequest(BaseModel):
    choice: str | None = Field(None, description="User's pick, e.g. 'A'")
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
    judge: dict | None = None
    merged_answer: str | None = None


def _prune_compare_store() -> None:
    now = time.time()
    for cid in [c for c, v in _COMPARE_STORE.items() if now - v["created_at"] > _COMPARE_TTL_S]:
        del _COMPARE_STORE[cid]


async def _one_completion(model: str, prompt: str, sem: asyncio.Semaphore) -> str:
    async with sem:
        try:
            text, _, _ = await _chat_completion(
                model,
                "Answer directly and helpfully.",
                [{"role": "user", "content": prompt}],
                max_tokens=1500,
            )
            return text
        except Exception as e:  # noqa: BLE001
            logger.warning("compare completion failed for %s: %s", model, e)
            return f"[model unavailable: {str(e)[:150]}]"


def _merge_answer(judge_data: dict) -> str:
    consensus = judge_data.get("consensus", [])
    contested = judge_data.get("contested", [])
    out = ["## CONSENSUS (models agree)"]
    out += [f"- {c}" for c in consensus] or ["- (none identified)"]
    out += ["", "## CONTESTED (models disagree or single-source)"]
    out += [f"- {c}" for c in contested] or ["- (none identified)"]
    return "\n".join(out)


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


@router.post("/api/compare", response_model=CompareResponse)
async def compare(req: CompareRequest):
    """Fan one prompt out to N models concurrently; blind labels only."""
    if len(set(req.models)) != len(req.models):
        raise HTTPException(400, "models must be distinct")
    _prune_compare_store()
    compare_id = f"cmp-{uuid.uuid4().hex[:12]}"
    sem = asyncio.Semaphore(4)
    texts = await asyncio.gather(*(_one_completion(m, req.prompt, sem) for m in req.models))
    mapping = {label: model for label, model in zip(_LABELS, req.models, strict=False)}
    results = [
        BlindResult(label=label, response=text) for label, text in zip(_LABELS, texts, strict=False)
    ]
    _COMPARE_STORE[compare_id] = {
        "created_at": time.time(),
        "owner_id": current_user_id(),
        "prompt": req.prompt,
        "mapping": mapping,
        "results": results,
    }
    resp = CompareResponse(compare_id=compare_id, results=results)
    if req.judge:
        return await reveal(compare_id, RevealRequest(judge=True, choice=None))
    return resp


@router.post("/api/compare/{compare_id}/reveal", response_model=RevealResponse)
async def reveal(compare_id: str, req: RevealRequest):
    """Reveal the model mapping; optionally run the LLM judge rubric."""
    entry = _COMPARE_STORE.get(compare_id)
    from security.auth import current_user_id

    if entry is None or entry.get("owner_id") != current_user_id():
        raise HTTPException(404, "unknown or expired compare_id")
    if req.choice is not None and req.choice not in entry["mapping"]:
        raise HTTPException(400, f"choice must be one of {list(entry['mapping'])}")
    out = RevealResponse(
        compare_id=compare_id,
        mapping=entry["mapping"],
        results=entry["results"],
        user_choice=req.choice,
    )
    if req.judge:
        judge_data = await _run_judge(entry["prompt"], entry["results"])
        out.judge = judge_data
        out.merged_answer = _merge_answer(judge_data)
    return out


@router.get("/api/modes", response_model=list[str])
async def list_modes():
    """Available agent modes: 'single' (default ReAct path) and 'deep_research'."""
    return ["single", "deep_research"]
