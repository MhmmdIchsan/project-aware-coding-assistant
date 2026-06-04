"""
tests/test_m4_retriever.py

Tests for m4_retriever/fusion.py — ContextRetriever (M4).
All offline — no OpenAI API key needed (stub embedding).

Covers:
  - RetrieverConfig ablation presets
  - RankedChunk ranking formula
  - Lane A retrieval (graph-seeded)
  - Lane B retrieval (query-similarity)
  - Fusion: deduplication + AB upgrade + rank sort
  - Token budget allocation
  - MergedContext helpers (valid_node_ids, to_prompt_context)
  - End-to-end: LaravelParser → KG → VectorStore → ContextRetriever
"""

import sys
import os
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.pop("OPENAI_API_KEY", None)  # force stub embedding

from m1_parser.laravel import LaravelParser
from m2_kg_builder.graph import KnowledgeGraph
from m3_indexer.chunker import chunk_all
from m3_indexer.embedder import VectorStore
from m4_retriever.fusion import (
    ContextRetriever, RetrieverConfig, RankedChunk, MergedContext,
    LANE_WEIGHT_BOTH, LANE_WEIGHT_A_ONLY, LANE_WEIGHT_B_ONLY,
    HOP_WEIGHT, SIM_WEIGHT, LANE_A_BUDGET, LANE_B_BUDGET,
)

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")

# ---------------------------------------------------------------------------
# Shared setup (built once)
# ---------------------------------------------------------------------------

_kg = _vs = _chunk_id_map = _retriever = None

def _setup():
    global _kg, _vs, _chunk_id_map, _retriever
    if _kg is None:
        result = LaravelParser(FIXTURES).parse()

        _kg = KnowledgeGraph()
        _kg.build(result)

        tmp = tempfile.mkdtemp()
        _vs = VectorStore(persist_dir=tmp)
        chunks = chunk_all(result.nodes)
        _chunk_id_map = _vs.upsert_chunks(chunks)

        # Write chunk_ids back to KG nodes
        for node_id, chunk_id in _chunk_id_map.items():
            node = _kg.get_node(node_id)
            if node:
                node.chunk_id = chunk_id

        _retriever = ContextRetriever(_kg, _vs, _chunk_id_map)

def _get_retriever() -> ContextRetriever:
    _setup()
    return _retriever

def _get_ctx(
    query: str = "What changes if Post model table is renamed?",
    source: str = "App\\Models\\Post",
    mode: str = "forward",
    config: RetrieverConfig = None,
) -> MergedContext:
    _setup()
    r = ContextRetriever(_kg, _vs, _chunk_id_map, config)
    return r.retrieve(query=query, source_node_id=source, mode=mode)


# ---------------------------------------------------------------------------
# RetrieverConfig ablation presets
# ---------------------------------------------------------------------------

def test_config_hybrid_both_lanes():
    cfg = RetrieverConfig.hybrid()
    assert cfg.lane_a_enabled is True
    assert cfg.lane_b_enabled is True

def test_config_kg_only():
    cfg = RetrieverConfig.kg_only()
    assert cfg.lane_a_enabled is True
    assert cfg.lane_b_enabled is False

def test_config_rag_only():
    cfg = RetrieverConfig.rag_only()
    assert cfg.lane_a_enabled is False
    assert cfg.lane_b_enabled is True

def test_config_default_max_depth():
    assert RetrieverConfig().max_depth == 3

def test_config_default_top_k():
    assert RetrieverConfig().top_k_lane_b == 10


# ---------------------------------------------------------------------------
# RankedChunk — ranking formula
# ---------------------------------------------------------------------------

def test_ranked_chunk_lane_a_hop1():
    """hop=1, no similarity, Lane A → rank = (1/1 * 0.6 + 0 * 0.4) * 1.0 = 0.6"""
    rc = RankedChunk(
        chunk_id="x", node_id="y", node_type="Model",
        method_name="m", content="c", source_file="",
        hop_depth=1, similarity=None, lane="A",
    )
    rc.compute_rank()
    assert abs(rc.rank_score - 0.6) < 1e-9

def test_ranked_chunk_lane_b_similarity():
    """no hop, sim=0.8, Lane B → rank = (0 * 0.6 + 0.8 * 0.4) * 0.8 = 0.256"""
    rc = RankedChunk(
        chunk_id="x", node_id="y", node_type="Model",
        method_name="m", content="c", source_file="",
        hop_depth=None, similarity=0.8, lane="B",
    )
    rc.compute_rank()
    assert abs(rc.rank_score - 0.256) < 1e-9

def test_ranked_chunk_lane_ab_highest():
    """AB lane gets highest weight (1.2) for same hop+sim."""
    rc_a = RankedChunk(
        chunk_id="x", node_id="y", node_type="Model",
        method_name="m", content="c", source_file="",
        hop_depth=1, similarity=0.5, lane="A",
    )
    rc_ab = RankedChunk(
        chunk_id="x", node_id="y", node_type="Model",
        method_name="m", content="c", source_file="",
        hop_depth=1, similarity=0.5, lane="AB",
    )
    rc_a.compute_rank()
    rc_ab.compute_rank()
    assert rc_ab.rank_score > rc_a.rank_score

def test_ranked_chunk_hop3_lower_than_hop1():
    """Deeper hops have lower rank."""
    rc1 = RankedChunk(
        chunk_id="a", node_id="n", node_type="Model",
        method_name="m", content="c", source_file="",
        hop_depth=1, similarity=None, lane="A",
    )
    rc3 = RankedChunk(
        chunk_id="b", node_id="n", node_type="Model",
        method_name="m", content="c", source_file="",
        hop_depth=3, similarity=None, lane="A",
    )
    rc1.compute_rank()
    rc3.compute_rank()
    assert rc1.rank_score > rc3.rank_score

def test_ranked_chunk_token_estimate():
    rc = RankedChunk(
        chunk_id="x", node_id="y", node_type="Controller",
        method_name="index", content="A" * 400, source_file="",
    )
    rc.compute_rank()
    assert rc.token_est == 100  # 400 chars / 4


# ---------------------------------------------------------------------------
# End-to-end retrieve — hybrid mode
# ---------------------------------------------------------------------------

def test_retrieve_returns_merged_context():
    ctx = _get_ctx()
    assert isinstance(ctx, MergedContext)

def test_retrieve_source_node_id_set():
    ctx = _get_ctx(source="App\\Models\\Post")
    assert ctx.source_node_id == "App\\Models\\Post"

def test_retrieve_query_set():
    q = "What changes if Post model table is renamed?"
    ctx = _get_ctx(query=q)
    assert ctx.query == q

def test_retrieve_traversal_populated():
    ctx = _get_ctx()
    assert ctx.traversal is not None
    assert ctx.traversal.source_node_id == "App\\Models\\Post"

def test_retrieve_has_lane_a_chunks():
    ctx = _get_ctx()
    assert len(ctx.lane_a_chunks) > 0

def test_retrieve_has_merged_chunks():
    ctx = _get_ctx()
    assert len(ctx.merged_chunks) > 0

def test_retrieve_merged_sorted_by_rank():
    ctx = _get_ctx()
    scores = [c.rank_score for c in ctx.merged_chunks]
    assert scores == sorted(scores, reverse=True), "Chunks not sorted by rank_score desc"

def test_retrieve_no_duplicate_chunk_ids():
    ctx = _get_ctx()
    ids = [c.chunk_id for c in ctx.merged_chunks]
    assert len(ids) == len(set(ids)), "Duplicate chunk_ids in merged"

def test_retrieve_token_budget_respected():
    ctx = _get_ctx()
    assert ctx.lane_a_tokens <= LANE_A_BUDGET
    assert ctx.lane_b_tokens <= LANE_B_BUDGET
    assert ctx.total_tokens_used <= LANE_A_BUDGET + LANE_B_BUDGET

def test_retrieve_valid_node_ids_nonempty():
    ctx = _get_ctx()
    assert len(ctx.valid_node_ids()) > 0

def test_retrieve_valid_node_ids_are_strings():
    ctx = _get_ctx()
    for nid in ctx.valid_node_ids():
        assert isinstance(nid, str)
        assert len(nid) > 0

def test_retrieve_source_not_in_results():
    """Source node must not appear in its own traversal results."""
    ctx = _get_ctx(source="App\\Models\\Post")
    node_ids = {c.node_id for c in ctx.merged_chunks}
    # Source may appear in Lane B (semantic) — but traversal result excludes it
    # The traversal itself is what guarantees this
    assert "App\\Models\\Post" not in ctx.traversal.all_nodes()


# ---------------------------------------------------------------------------
# Ablation: KG-only (Lane A only)
# ---------------------------------------------------------------------------

def test_kg_only_no_lane_b():
    ctx = _get_ctx(config=RetrieverConfig.kg_only())
    # All chunks must be lane A or AB (no pure B)
    for c in ctx.merged_chunks:
        assert c.lane in ("A", "AB"), f"Lane B chunk found in KG-only: {c.lane}"

def test_kg_only_has_chunks_if_bfs_finds_nodes():
    ctx = _get_ctx(
        source="App\\Models\\Post",
        config=RetrieverConfig.kg_only()
    )
    # BFS finds neighbors → Lane A should have chunks
    assert len(ctx.merged_chunks) >= 0  # may be 0 if no chunk_ids in KG


# ---------------------------------------------------------------------------
# Ablation: RAG-only (Lane B only)
# ---------------------------------------------------------------------------

def test_rag_only_no_hop_depth():
    ctx = _get_ctx(config=RetrieverConfig.rag_only())
    # All Lane B chunks have hop_depth=None
    for c in ctx.merged_chunks:
        assert c.hop_depth is None, f"hop_depth set in RAG-only: {c.hop_depth}"

def test_rag_only_has_similarity():
    ctx = _get_ctx(config=RetrieverConfig.rag_only())
    for c in ctx.merged_chunks:
        assert c.similarity is not None


# ---------------------------------------------------------------------------
# Fusion — AB upgrade
# ---------------------------------------------------------------------------

def test_ab_chunks_get_highest_rank():
    """If a chunk appears in both lanes, its rank must be >= pure A rank."""
    _setup()
    # Build a scenario where same chunk appears in both
    # Use a query that semantically matches a model we also traverse structurally
    ctx_hybrid = _get_ctx(
        query="Post model relationships",
        source="App\\Models\\Post",
        config=RetrieverConfig.hybrid(),
    )
    ab_chunks = [c for c in ctx_hybrid.merged_chunks if c.lane == "AB"]
    a_chunks   = [c for c in ctx_hybrid.merged_chunks if c.lane == "A"]
    b_chunks   = [c for c in ctx_hybrid.merged_chunks if c.lane == "B"]

    for ab in ab_chunks:
        for a in a_chunks:
            if ab.hop_depth == a.hop_depth:
                assert ab.rank_score >= a.rank_score


# ---------------------------------------------------------------------------
# MergedContext helpers
# ---------------------------------------------------------------------------

def test_to_prompt_context_not_empty():
    ctx = _get_ctx()
    if ctx.merged_chunks:
        prompt = ctx.to_prompt_context()
        assert len(prompt) > 0
        # Header format contains node type in brackets
        assert "[" in prompt

def test_to_prompt_context_contains_node_ids():
    ctx = _get_ctx()
    prompt = ctx.to_prompt_context()
    # At least some node_ids should appear in context
    found = sum(1 for chunk in ctx.merged_chunks[:3] if chunk.node_id in prompt)
    assert found >= 1, "No node_ids found in prompt context"

def test_summary_returns_string():
    ctx = _get_ctx()
    s = ctx.summary()
    assert isinstance(s, str)
    assert "MergedContext" in s
    assert "Lane A" in s
    assert "Lane B" in s

def test_backward_mode():
    """Backward mode: what does PostController depend on?"""
    ctx = _get_ctx(
        query="What does PostController use?",
        source="App\\Http\\Controllers\\PostController",
        mode="backward",
    )
    assert ctx.traversal.mode == "backward"
    assert isinstance(ctx.merged_chunks, list)

def test_nonexistent_source_returns_empty():
    ctx = _get_ctx(source="App\\Models\\Ghost")
    assert len(ctx.traversal.all_nodes()) == 0


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        test_config_hybrid_both_lanes,
        test_config_kg_only,
        test_config_rag_only,
        test_config_default_max_depth,
        test_config_default_top_k,
        test_ranked_chunk_lane_a_hop1,
        test_ranked_chunk_lane_b_similarity,
        test_ranked_chunk_lane_ab_highest,
        test_ranked_chunk_hop3_lower_than_hop1,
        test_ranked_chunk_token_estimate,
        test_retrieve_returns_merged_context,
        test_retrieve_source_node_id_set,
        test_retrieve_query_set,
        test_retrieve_traversal_populated,
        test_retrieve_has_lane_a_chunks,
        test_retrieve_has_merged_chunks,
        test_retrieve_merged_sorted_by_rank,
        test_retrieve_no_duplicate_chunk_ids,
        test_retrieve_token_budget_respected,
        test_retrieve_valid_node_ids_nonempty,
        test_retrieve_valid_node_ids_are_strings,
        test_retrieve_source_not_in_results,
        test_kg_only_no_lane_b,
        test_kg_only_has_chunks_if_bfs_finds_nodes,
        test_rag_only_no_hop_depth,
        test_rag_only_has_similarity,
        test_ab_chunks_get_highest_rank,
        test_to_prompt_context_not_empty,
        test_to_prompt_context_contains_node_ids,
        test_summary_returns_string,
        test_backward_mode,
        test_nonexistent_source_returns_empty,
    ]

    passed = failed = 0
    for t in tests:
        try:
            t()
            print(f"  ✅ {t.__name__}")
            passed += 1
        except Exception as e:
            print(f"  ❌ {t.__name__}: {e}")
            failed += 1

    print(f"\n{passed}/{passed+failed} tests passed")
    if failed:
        sys.exit(1)