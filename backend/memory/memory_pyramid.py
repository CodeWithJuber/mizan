"""
Memory Pyramid (هرم الذاكرة) — Unified 5-Layer Memory Query
=============================================================

"And We have certainly created man and We know what his soul (nafs)
 whispers to him, and We are closer to him than his jugular vein." — Quran 50:16

Unifies all five memory systems into a single query interface.
Each layer contributes what it does best:

  Layer 1 — Masalik       : Spreading activation → associative concepts
  Layer 2 — DhikrMemory   : Keyword SQL search → episodic/semantic records
  Layer 3 — VectorStore   : Semantic embedding search (if available)
  Layer 4 — KnowledgeGraph: Entity + relationship lookup
  Layer 5 — LawhMahfuz    : Immutable fact lookup

Results are merged, deduplicated, and ranked by (relevance × certainty × recency).
"""

import asyncio
import inspect
import logging
import re
import time
from dataclasses import dataclass, field
from typing import cast

from core.adaptive import bm25_scores, normalise

# What a run writes beside a long tool result it shortened (agents/siyaq.py, the excerpts
# in agents/base.py): a ref such as "r6" that read_result reads only within that run.
# Recalled in a later chat it names nothing, and the model told the person about it.
_RUN_REFS = re.compile(
    r'\s*"(?:ref": "r\d+|whole": "read_result[^"]*|more": "call read_result[^"]*'
    r'|shown": "the first \d+ characters)",?'
)


def recalled_text(content: str, limit: int = 150) -> str:
    """A memory as the prompt shows it: no run-scoped result refs, at most ``limit`` chars."""
    return _RUN_REFS.sub("", content).replace("\n", " ")[:limit]


logger = logging.getLogger("mizan.memory_pyramid")


@dataclass
class MemoryHit:
    """A single result from any memory layer."""

    content: str
    source_layer: str  # "masalik" | "dhikr" | "vector" | "graph" | "lawh"
    relevance: float  # 0-1 (how well it matches query)
    certainty: float  # 0-1 (how reliable the memory is)
    recency_score: float  # 0-1 (1 = very recent)
    tags: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    @property
    def rank_score(self) -> float:
        """Combined ranking score: relevance × certainty × recency."""
        return self.relevance * self.certainty * (0.5 + 0.5 * self.recency_score)

    def to_dict(self) -> dict:
        return {
            "content": self.content[:400],
            "source": self.source_layer,
            "relevance": round(self.relevance, 3),
            "certainty": round(self.certainty, 3),
            "rank": round(self.rank_score, 3),
            "tags": self.tags[:5],
        }


def _recency_score(last_access_ts: float, now: float | None = None, accesses: int = 0) -> float:
    """0-1 retrievability from ACT-R activation (age and number of accesses).

    Replaces a single fixed half-life: memories recalled often stay strong
    for longer, rarely used ones fade.
    """
    from memory.dhikr import memory_activation_weight

    now = now or time.time()
    return cast(float, memory_activation_weight(max(1.0, now - last_access_ts), accesses))


class MemoryPyramid:
    """
    Unified query across all five memory systems.

    Usage:
        pyramid = MemoryPyramid(dhikr, masalik, lawh_mahfuz, vector_store, knowledge_graph)
        hits = pyramid.query("zaheer khan", top_k=10)
        for hit in hits:
            print(f"[{hit.source_layer}] {hit.content[:100]} (rank={hit.rank_score:.2f})")
    """

    def __init__(
        self,
        dhikr=None,
        masalik=None,
        lawh_mahfuz=None,
        vector_store=None,
        knowledge_graph=None,
    ):
        self.dhikr = dhikr
        self.masalik = masalik
        self.lawh_mahfuz = lawh_mahfuz
        self.vector_store = vector_store
        self.knowledge_graph = knowledge_graph

    def query(self, text: str, top_k: int = 10) -> list[MemoryHit]:
        """Sync compatibility API; async runtime callers must use query_async."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.query_async(text, top_k))
        raise RuntimeError("Use await query_async() inside an event loop")

    async def query_async(self, text: str, top_k: int = 10) -> list[MemoryHit]:
        """
        Query all available layers and return merged, ranked results.
        Layers that are unavailable are silently skipped.
        """
        hits: list[MemoryHit] = []
        now = time.time()

        # ── Layer 1: Masalik (neural pathway spreading activation) ──
        if self.masalik:
            try:
                pathway_results = self.masalik.recall(text, top_k=top_k)
                for concept, activation in pathway_results:
                    node = self.masalik.concepts.get(concept)
                    certainty = node.resting_level if node else 0.3
                    hits.append(
                        MemoryHit(
                            content=f"Associated concept: {concept}",
                            source_layer="masalik",
                            relevance=float(activation),
                            certainty=certainty,
                            recency_score=_recency_score(
                                node.last_activated if node else now - 3600, now
                            ),
                            tags=["concept", "association"],
                        )
                    )
            except Exception as e:
                logger.warning("[PYRAMID] Masalik query failed: %s", e)

        # ── Layer 2: DhikrMemory (SQL keyword search) ──
        if self.dhikr:
            try:
                memories = await self.dhikr.recall(text, limit=top_k)
                for mem in memories:
                    content_str = str(mem.content)
                    recency = _recency_score(mem.recency.timestamp(), now, mem.access_count)
                    # Certainty: posterior mean with importance as a 2-observation
                    # prior and each successful recall as evidence.
                    certainty = (2 * float(mem.importance) + mem.access_count) / (
                        2 + mem.access_count
                    )
                    hits.append(
                        MemoryHit(
                            content=content_str,
                            source_layer="dhikr",
                            relevance=float(mem.importance),
                            certainty=min(0.95, certainty),
                            recency_score=recency,
                            tags=mem.tags or [],
                            metadata={"type": mem.memory_type},
                        )
                    )
            except Exception as e:
                logger.warning("[PYRAMID] Dhikr query failed: %s", e)

        # ── Layer 3: VectorStore (semantic embedding search) ──
        if self.vector_store and getattr(self.vector_store, "_available", False):
            try:
                vector_results = self.vector_store.search(text, limit=top_k)
                if inspect.isawaitable(vector_results):
                    vector_results = await vector_results
                for result in vector_results:
                    hits.append(
                        MemoryHit(
                            content=result.get("content", ""),
                            source_layer="vector",
                            relevance=float(result.get("score", 0.5)),
                            certainty=0.7,  # Vector search has good precision
                            recency_score=0.5,  # Unknown recency
                            tags=result.get("tags", []),
                        )
                    )
            except Exception as e:
                logger.warning("[PYRAMID] VectorStore query failed: %s", e)

        # ── Layer 4: KnowledgeGraph (entity + relationship lookup) ──
        if self.knowledge_graph:
            try:
                entities = self.knowledge_graph.search_entities(text, limit=top_k)
                if inspect.isawaitable(entities):
                    entities = await entities
                for entity in entities:
                    props = entity.get("properties", {})
                    content = f"{entity.get('name', '')} ({entity.get('type', 'entity')})"
                    if props:
                        content += f": {list(props.items())[:3]}"
                    hits.append(
                        MemoryHit(
                            content=content,
                            source_layer="graph",
                            relevance=0.7,  # Entity match is high relevance
                            certainty=0.6,
                            recency_score=0.4,
                            tags=["entity", entity.get("type", "concept")],
                        )
                    )
            except Exception as e:
                logger.warning("[PYRAMID] KnowledgeGraph query failed: %s", e)

        # ── Layer 5: LawhMahfuz (immutable facts) ──
        if self.lawh_mahfuz:
            try:
                lawh_results = self.lawh_mahfuz.search(text, top_k=top_k)
                for entry in lawh_results:
                    hits.append(
                        MemoryHit(
                            content=entry.content,
                            source_layer="lawh",
                            relevance=0.9,  # Immutable facts are highly reliable
                            certainty=entry.certainty,
                            recency_score=1.0,  # Immutable facts never decay
                            tags=["immutable", entry.category],
                            metadata={"source": entry.source},
                        )
                    )
            except Exception as e:
                logger.warning("[PYRAMID] LawhMahfuz query failed: %s", e)

        # ── Merge, deduplicate, rank ──
        deduplicated = self._deduplicate(hits)
        # Blend each layer's own signal with BM25 relevance to this query, so
        # layers are compared on the same footing.
        lexical = normalise(bm25_scores(text, [h.content for h in deduplicated]))
        for hit, score in zip(deduplicated, lexical, strict=True):
            hit.relevance = 0.5 * hit.relevance + 0.5 * score
        deduplicated.sort(key=lambda h: -h.rank_score)
        return deduplicated[:top_k]

    def _deduplicate(self, hits: list[MemoryHit]) -> list[MemoryHit]:
        """Remove near-duplicate hits (same content prefix from different layers)."""
        seen_prefixes: set[str] = set()
        unique: list[MemoryHit] = []
        for hit in hits:
            prefix = hit.content[:80].lower().strip()
            if prefix not in seen_prefixes:
                seen_prefixes.add(prefix)
                unique.append(hit)
        return unique

    def _dhikr_sync_recall(self, query: str, limit: int) -> list:
        """Synchronous fallback for dhikr recall when inside async context."""
        try:
            import asyncio
            import concurrent.futures

            # Run the coroutine in a separate thread with its own event loop
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(asyncio.run, self.dhikr.recall(query, limit=limit))
                return cast(list, future.result(timeout=5))
        except Exception:
            return []

    def format_for_prompt(self, text: str, top_k: int = 5) -> str:
        """
        Query and format results for injection into an agent system prompt.
        Returns empty string if nothing relevant found.
        """
        hits = self.query(text, top_k=top_k)
        if not hits:
            return ""

        # No layer names: the model repeated them to the person ("Lawh memory").
        return "Unified Memory Recall:\n" + "\n".join(
            f"  - {recalled_text(hit.content)}" for hit in hits
        )

    async def format_for_prompt_async(self, text: str, top_k: int = 5) -> str:
        hits = await self.query_async(text, top_k)
        if not hits:
            return ""
        return "Unified Memory Recall:\n" + "\n".join(
            f"  - {recalled_text(hit.content)}" for hit in hits
        )

    def stats(self) -> dict:
        """Return availability status of each memory layer."""
        return {
            "masalik": self.masalik is not None,
            "dhikr": self.dhikr is not None,
            "vector_store": self.vector_store is not None
            and getattr(self.vector_store, "_available", False),
            "knowledge_graph": self.knowledge_graph is not None,
            "lawh_mahfuz": self.lawh_mahfuz is not None,
        }
