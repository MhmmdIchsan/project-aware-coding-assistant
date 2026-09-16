"""
m4_retriever/fusion.py

Context Retriever (M4) — dual-lane retrieval and context fusion.

Architecture: Dual-lane, sequential (RESEARCH_CONTEXT.md RAG Pipeline):
  Lane A — Graph-seeded  : fetch chunks by chunk_id from BFS traversal results
  Lane B — Query-similar : cosine search top-k=10 from ChromaDB

Ranking formula (RESEARCH_CONTEXT.md):
  rank = (1/hop_depth × 0.6 + similarity_score × 0.4) × lane_weight
  lane_weight:
    1.2 if chunk appears in BOTH lanes (structural + semantic confirmation)
    1.0 if Lane A only (structural path)
    0.8 if Lane B only (semantic recall)

Context budget (RESEARCH_CONTEXT.md AD5):
  Total : 4000 tokens
  Lane A : 40% = 1600 tokens
  Lane B : 40% = 1600 tokens
  Prompt : 20% = 800 tokens (reserved for M5 system prompt + query)

Token estimation: ~4 chars per token (rough but consistent).

Output: MergedContext dataclass — used directly by M5 Reasoning Engine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from m2_kg_builder.graph import KnowledgeGraph, TraversalResult
from m3_indexer.embedder import VectorStore

# ---------------------------------------------------------------------------
# Constants (per RESEARCH_CONTEXT.md)
# ---------------------------------------------------------------------------

TOTAL_TOKEN_BUDGET   = 3000   # balanced: enough context, fits in 4096 ctx window
LANE_A_BUDGET        = int(TOTAL_TOKEN_BUDGET * 0.40)   # 1200
LANE_B_BUDGET        = int(TOTAL_TOKEN_BUDGET * 0.40)   # 1200
PROMPT_BUDGET        = int(TOTAL_TOKEN_BUDGET * 0.20)   # 600  (reserved)

LANE_WEIGHT_BOTH     = 1.2   # chunk in both lanes → highest priority
LANE_WEIGHT_A_ONLY   = 1.0   # structural only
LANE_WEIGHT_B_ONLY   = 0.8   # semantic only

HOP_WEIGHT           = 0.6
SIM_WEIGHT           = 0.4

CHARS_PER_TOKEN      = 4     # rough estimation


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class RankedChunk:
    """A chunk with ranking metadata for context fusion."""
    chunk_id:    str
    node_id:     str
    node_type:   str
    method_name: str
    content:     str
    source_file: str
    hop_depth:   Optional[int]    = None   # None if Lane B only
    similarity:  Optional[float]  = None   # None if Lane A only
    lane:        str               = "A"   # "A", "B", or "AB"
    rank_score:  float             = 0.0
    token_est:   int               = 0

    def compute_rank(self) -> None:
        """Compute rank_score using formula from RESEARCH_CONTEXT.md."""
        hop_component = (1.0 / self.hop_depth) if self.hop_depth else 0.0
        sim_component = self.similarity if self.similarity is not None else 0.0

        lane_weight = {
            "AB": LANE_WEIGHT_BOTH,
            "A":  LANE_WEIGHT_A_ONLY,
            "B":  LANE_WEIGHT_B_ONLY,
        }.get(self.lane, LANE_WEIGHT_B_ONLY)

        self.rank_score = (
            hop_component * HOP_WEIGHT + sim_component * SIM_WEIGHT
        ) * lane_weight
        self.token_est = max(1, len(self.content) // CHARS_PER_TOKEN)


@dataclass
class MergedContext:
    """
    Output of M4 Context Retriever.
    Passed directly to M5 Reasoning Engine for prompt construction.
    """
    query:          str
    source_node_id: str
    traversal:      TraversalResult

    # Ranked chunks from both lanes (token-budgeted)
    lane_a_chunks:  list[RankedChunk] = field(default_factory=list)
    lane_b_chunks:  list[RankedChunk] = field(default_factory=list)

    # Merged + deduped list for LLM (sorted by rank_score desc)
    merged_chunks:  list[RankedChunk] = field(default_factory=list)

    # Metadata
    total_tokens_used: int = 0
    lane_a_tokens:     int = 0
    lane_b_tokens:     int = 0

    def valid_node_ids(self) -> set[str]:
        """
        All node_ids present in merged context.
        Used by M5 for L3 hallucination validation.
        """
        return {c.node_id for c in self.merged_chunks}

    def to_prompt_context(self, max_chunk_chars: int = 300) -> str:
        """
        Render merged chunks as a structured text block for the LLM prompt.
        Truncates each chunk to max_chunk_chars to avoid context overflow.
        """
        lines: list[str] = []
        for chunk in self.merged_chunks:
            header = (
                f"[{chunk.node_type}] {chunk.node_id}::{chunk.method_name}"
                f" (lane={chunk.lane})"
            )
            lines.append(header)
            content = chunk.content.strip()
            if len(content) > max_chunk_chars:
                content = content[:max_chunk_chars] + "..."
            lines.append(content)
            lines.append("")
        return "\n".join(lines)

    def summary(self) -> str:
        lines = [
            f"MergedContext for: {self.source_node_id!r}",
            f"Query: {self.query[:80]!r}",
            f"Lane A chunks : {len(self.lane_a_chunks)} ({self.lane_a_tokens} tokens)",
            f"Lane B chunks : {len(self.lane_b_chunks)} ({self.lane_b_tokens} tokens)",
            f"Merged total  : {len(self.merged_chunks)} chunks ({self.total_tokens_used} tokens)",
            f"Valid node IDs: {len(self.valid_node_ids())}",
        ]
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Ablation config (controlled via config.yaml / flags)
# ---------------------------------------------------------------------------

@dataclass
class RetrieverConfig:
    """
    Ablation configuration (RESEARCH_CONTEXT.md — evaluation baselines).
    Controls which lanes are active:
      B1 KG-only  : lane_a=True,  lane_b=False
      B2 RAG-only : lane_a=False, lane_b=True
      B4 Hybrid   : lane_a=True,  lane_b=True  (default)
    """
    lane_a_enabled:  bool  = True
    lane_b_enabled:  bool  = True
    max_depth:       int   = 3
    top_k_lane_b:    int   = 10
    min_similarity:  float = 0.30
    lane_a_budget:   int   = LANE_A_BUDGET
    lane_b_budget:   int   = LANE_B_BUDGET

    @classmethod
    def kg_only(cls) -> "RetrieverConfig":
        return cls(lane_a_enabled=True, lane_b_enabled=False)

    @classmethod
    def rag_only(cls) -> "RetrieverConfig":
        return cls(lane_a_enabled=False, lane_b_enabled=True)

    @classmethod
    def hybrid(cls) -> "RetrieverConfig":
        return cls(lane_a_enabled=True, lane_b_enabled=True)


# ---------------------------------------------------------------------------
# Context Retriever
# ---------------------------------------------------------------------------

class ContextRetriever:
    """
    M4 Context Retriever.

    Combines KnowledgeGraph (BFS traversal) with VectorStore (cosine search)
    to produce a token-budgeted MergedContext for the LLM.

    Usage:
        retriever = ContextRetriever(kg, vector_store, chunk_id_map)
        context = retriever.retrieve(
            query="What happens if I rename the Post model table?",
            source_node_id="App\\Models\\Post",
        )
    """

    def __init__(
        self,
        kg: KnowledgeGraph,
        vector_store: VectorStore,
        chunk_id_map: dict[str, str] | dict[str, list[str]],
        config: Optional[RetrieverConfig] = None,
    ) -> None:
        """
        Args:
            kg           : built KnowledgeGraph (M2)
            vector_store : populated VectorStore (M3)
            chunk_id_map : {node_id: chunk_id} from M3 upsert_chunks().
                          Supports both {node_id: str} (legacy) and
                          {node_id: [chunk_id, ...]} (all chunks per node).
            config       : ablation config (defaults to hybrid)
        """
        self._kg = kg
        self._vs = vector_store
        self._chunk_id_map = chunk_id_map
        self._config = config or RetrieverConfig.hybrid()

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    def retrieve(
        self,
        query: str,
        source_node_id: str,
        mode: str = "forward",
    ) -> MergedContext:
        """
        Run dual-lane retrieval and return MergedContext.

        Args:
            query          : natural language change description
            source_node_id : KG node_id of the changed component
            mode           : "forward" (impact) or "backward" (dependency)
        """
        cfg = self._config

        # BFS traversal
        if mode == "forward":
            traversal = self._kg.traverse_forward(
                source_node_id, max_depth=cfg.max_depth
            )
        else:
            traversal = self._kg.traverse_backward(
                source_node_id, max_depth=cfg.max_depth
            )

        # Lane A — graph-seeded
        lane_a_chunks: list[RankedChunk] = []
        if cfg.lane_a_enabled:
            lane_a_chunks = self._run_lane_a(traversal)

        # Lane B — query-similarity
        lane_b_chunks: list[RankedChunk] = []
        if cfg.lane_b_enabled:
            lane_b_chunks = self._run_lane_b(query, cfg)

        # Merge + deduplicate + rank
        merged = self._fuse(lane_a_chunks, lane_b_chunks, cfg)

        # Token-budget allocation
        final_a, final_b, final_merged = self._apply_budget(
            merged, cfg
        )

        ctx = MergedContext(
            query=query,
            source_node_id=source_node_id,
            traversal=traversal,
            lane_a_chunks=final_a,
            lane_b_chunks=final_b,
            merged_chunks=final_merged,
        )
        # Compute token stats
        ctx.lane_a_tokens = sum(c.token_est for c in final_a)
        ctx.lane_b_tokens = sum(c.token_est for c in final_b)
        ctx.total_tokens_used = sum(c.token_est for c in final_merged)

        return ctx

    # ------------------------------------------------------------------
    # Lane A — graph-seeded retrieval
    # ------------------------------------------------------------------

    def _run_lane_a(self, traversal: TraversalResult) -> list[RankedChunk]:
        """
        Fetch chunks for all nodes found in BFS traversal.
        hop_depth determines structural confidence.
        """
        chunks: list[RankedChunk] = []
        hop_map: dict[str, int] = {}  # node_id → hop_depth

        for nid in traversal.direct:
            hop_map[nid] = 1
        for nid in traversal.indirect:
            hop_map[nid] = 2
        for nid in traversal.potential:
            hop_map[nid] = 3

        # Collect ALL chunk_ids for all traversal nodes
        # (chunk_id_map now has dict[str, list[str]] format)
        chunk_ids_to_fetch: list[str] = []
        nid_for_chunk: dict[str, str] = {}  # chunk_id → node_id

        for nid, hop in hop_map.items():
            cids = self._chunk_id_map.get(nid)
            if not cids:
                continue
            # Handle both old format (single string) and new format (list)
            if isinstance(cids, list):
                for cid in cids:
                    if not cid:
                        continue
                    chunk_ids_to_fetch.append(cid)
                    nid_for_chunk[cid] = nid
            else:
                # Backward compatibility: if still a string, treat as single chunk
                chunk_ids_to_fetch.append(cids)
                nid_for_chunk[cids] = nid

        if not chunk_ids_to_fetch:
            return chunks

        # Fetch from vector store
        fetched = self._vs.fetch_by_chunk_ids(chunk_ids_to_fetch)

        for item in fetched:
            nid = item.get("node_id") or nid_for_chunk.get(item["chunk_id"], "")
            hop = hop_map.get(nid, 3)

            rc = RankedChunk(
                chunk_id=item["chunk_id"],
                node_id=nid,
                node_type=item.get("node_type", ""),
                method_name=item.get("method_name", ""),
                content=item.get("content", ""),
                source_file=item.get("source_file", ""),
                hop_depth=hop,
                similarity=None,
                lane="A",
            )
            rc.compute_rank()
            chunks.append(rc)

        return chunks

    # ------------------------------------------------------------------
    # Lane B — query-similarity retrieval
    # ------------------------------------------------------------------

    def _run_lane_b(
        self, query: str, cfg: RetrieverConfig
    ) -> list[RankedChunk]:
        """Cosine similarity search — semantic recall."""
        results = self._vs.query_similar(
            query_text=query,
            top_k=cfg.top_k_lane_b,
            min_similarity=cfg.min_similarity,
        )

        chunks: list[RankedChunk] = []
        for item in results:
            rc = RankedChunk(
                chunk_id=item["chunk_id"],
                node_id=item.get("node_id", ""),
                node_type=item.get("node_type", ""),
                method_name=item.get("method_name", ""),
                content=item.get("content", ""),
                source_file=item.get("source_file", ""),
                hop_depth=None,
                similarity=item.get("similarity", 0.0),
                lane="B",
            )
            rc.compute_rank()
            chunks.append(rc)

        return chunks

    # ------------------------------------------------------------------
    # Fusion — merge + deduplicate + re-rank
    # ------------------------------------------------------------------

    def _fuse(
        self,
        lane_a: list[RankedChunk],
        lane_b: list[RankedChunk],
        cfg: RetrieverConfig,
    ) -> list[RankedChunk]:
        """
        Merge Lane A and Lane B chunks.
        Chunks appearing in both lanes get lane='AB' and lane_weight=1.2.
        Deduplication by chunk_id.
        """
        # Index Lane A by chunk_id
        a_by_id: dict[str, RankedChunk] = {c.chunk_id: c for c in lane_a}
        b_by_id: dict[str, RankedChunk] = {c.chunk_id: c for c in lane_b}

        merged: dict[str, RankedChunk] = {}

        # Add Lane A chunks
        for cid, chunk in a_by_id.items():
            merged[cid] = chunk

        # Merge Lane B — upgrade lane to "AB" if already in A
        for cid, chunk_b in b_by_id.items():
            if cid in merged:
                chunk_a = merged[cid]
                # Upgrade to AB: combine metadata
                chunk_a.lane = "AB"
                chunk_a.similarity = chunk_b.similarity
                chunk_a.compute_rank()   # recompute with AB weight
            else:
                merged[cid] = chunk_b

        # Sort by rank_score descending
        result = sorted(merged.values(), key=lambda c: c.rank_score, reverse=True)
        return result

    # ------------------------------------------------------------------
    # Token budget allocation
    # ------------------------------------------------------------------

    def _apply_budget(
        self,
        merged: list[RankedChunk],
        cfg: RetrieverConfig,
    ) -> tuple[list[RankedChunk], list[RankedChunk], list[RankedChunk]]:
        """
        Apply token budget: Lane A gets 40%, Lane B gets 40%.
        Returns (lane_a_final, lane_b_final, merged_final).
        """
        lane_a_final: list[RankedChunk] = []
        lane_b_final:  list[RankedChunk] = []
        merged_final:  list[RankedChunk] = []

        a_tokens_used = 0
        b_tokens_used = 0

        for chunk in merged:
            tokens = chunk.token_est

            if chunk.lane in ("A", "AB"):
                if a_tokens_used + tokens <= cfg.lane_a_budget:
                    lane_a_final.append(chunk)
                    merged_final.append(chunk)
                    a_tokens_used += tokens
            else:
                if b_tokens_used + tokens <= cfg.lane_b_budget:
                    lane_b_final.append(chunk)
                    merged_final.append(chunk)
                    b_tokens_used += tokens

        return lane_a_final, lane_b_final, merged_final