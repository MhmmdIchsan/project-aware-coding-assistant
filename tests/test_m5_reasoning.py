"""
tests/test_m5_reasoning.py

Tests for m5_reasoning/ — provider, prompt, reasoning engine.
All offline — StubProvider used, no API calls.

Covers:
  - LLMProvider abstract contract
  - StubProvider behavior
  - OllamaProvider factory (no actual call)
  - make_provider factory
  - Prompt construction (L1 + L2)
  - JSON parsing helpers
  - ImpactReport dataclass
  - L3 hallucination validation
  - L4 source tagging
  - ReasoningEngine end-to-end with StubProvider
"""

import sys
import os
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.pop("OPENAI_API_KEY", None)
os.environ.pop("ANTHROPIC_API_KEY", None)

from m1_parser.laravel import LaravelParser
from m2_kg_builder.graph import KnowledgeGraph
from m3_indexer.chunker import chunk_all
from m3_indexer.embedder import VectorStore
from m4_retriever.fusion import ContextRetriever
from m5_reasoning.provider import (
    LLMProvider, StubProvider, OllamaProvider, ClaudeProvider, make_provider,
)
from m5_reasoning.prompt import (
    SYSTEM_PROMPT, build_user_message, build_retry_message,
)
from m5_reasoning.reasoning import (
    ReasoningEngine, ImpactReport, ImpactItem,
    _extract_json, _apply_l3_validation, _apply_l4_tagging,
)

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")

# ---------------------------------------------------------------------------
# Shared pipeline setup
# ---------------------------------------------------------------------------

_ctx = None
_engine = None

def _setup():
    global _ctx, _engine
    if _ctx is None:
        result = LaravelParser(FIXTURES).parse()
        kg = KnowledgeGraph()
        kg.build(result)

        tmp = tempfile.mkdtemp()
        vs = VectorStore(persist_dir=tmp)
        chunk_id_map = vs.upsert_chunks(chunk_all(result.nodes))
        for nid, cid in chunk_id_map.items():
            node = kg.get_node(nid)
            if node:
                node.chunk_id = cid

        retriever = ContextRetriever(kg, vs, chunk_id_map)
        _ctx = retriever.retrieve(
            query="What happens if I rename the posts table?",
            source_node_id="App\\Models\\Post",
        )
        _engine = ReasoningEngine(StubProvider())

def _get_ctx():
    _setup(); return _ctx

def _get_engine():
    _setup(); return _engine


# ---------------------------------------------------------------------------
# LLMProvider abstract contract
# ---------------------------------------------------------------------------

def test_llmprovider_is_abstract():
    try:
        LLMProvider()
        assert False, "Should have raised TypeError"
    except TypeError:
        pass

def test_stub_provider_is_available():
    assert StubProvider().is_available() is True

def test_stub_provider_model_name():
    assert "stub" in StubProvider().model_name()

def test_stub_provider_complete_returns_tuple():
    provider = StubProvider()
    response, log = provider.complete("system", "user")
    assert isinstance(response, str)
    assert log is not None

def test_stub_provider_response_is_valid_json():
    provider = StubProvider()
    response, _ = provider.complete(
        "system",
        "Query: change App\\Models\\Post and App\\Http\\Controllers\\PostController",
    )
    parsed = json.loads(response)
    assert "direct" in parsed
    assert "indirect" in parsed
    assert "potential" in parsed
    assert "reasoning_text" in parsed

def test_stub_provider_log_has_fields():
    provider = StubProvider()
    _, log = provider.complete("sys", "user msg")
    assert log.provider == "stub"
    assert log.model == "stub"
    assert len(log.prompt) > 0
    assert len(log.response) > 0
    assert log.error is None

def test_ollama_provider_model_name():
    p = OllamaProvider(model="llama3.2")
    assert "ollama" in p.model_name()
    assert "llama3.2" in p.model_name()

def test_claude_provider_not_available_without_key():
    p = ClaudeProvider()
    # ANTHROPIC_API_KEY was removed from env at top
    assert p.is_available() is False


# ---------------------------------------------------------------------------
# make_provider factory
# ---------------------------------------------------------------------------

def test_make_provider_stub():
    p = make_provider("stub")
    assert isinstance(p, StubProvider)

def test_make_provider_ollama():
    p = make_provider("ollama", model="llama3.2")
    assert isinstance(p, OllamaProvider)

def test_make_provider_claude():
    p = make_provider("claude")
    assert isinstance(p, ClaudeProvider)

def test_make_provider_invalid():
    try:
        make_provider("gpt99")
        assert False, "Should have raised ValueError"
    except ValueError:
        pass


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------

def test_system_prompt_contains_l1_closed_world():
    """L1: prompt must constrain LLM to provided context only."""
    assert "Only use node_ids" in SYSTEM_PROMPT or "ONLY" in SYSTEM_PROMPT or "Only" in SYSTEM_PROMPT

def test_system_prompt_contains_l2_schema():
    assert "node_id" in SYSTEM_PROMPT
    assert "dependency_chain" in SYSTEM_PROMPT
    assert "confidence" in SYSTEM_PROMPT

def test_system_prompt_contains_categories():
    assert "direct" in SYSTEM_PROMPT
    assert "indirect" in SYSTEM_PROMPT
    assert "potential" in SYSTEM_PROMPT

def test_build_user_message_contains_query():
    ctx = _get_ctx()
    msg = build_user_message("rename posts table", "App\\Models\\Post", ctx)
    assert "rename posts table" in msg

def test_build_user_message_contains_source():
    ctx = _get_ctx()
    msg = build_user_message("change query", "App\\Models\\Post", ctx)
    assert "App\\Models\\Post" in msg

def test_build_user_message_contains_valid_node_ids():
    ctx = _get_ctx()
    msg = build_user_message("q", "App\\Models\\Post", ctx)
    assert "VALID NODE IDs" in msg
    for nid in ctx.valid_node_ids():
        assert nid in msg

def test_build_user_message_contains_context():
    ctx = _get_ctx()
    msg = build_user_message("q", "App\\Models\\Post", ctx)
    assert "CODE CONTEXT" in msg or "CONTEXT" in msg

def test_build_retry_message_contains_original():
    ctx = _get_ctx()
    original = build_user_message("q", "App\\Models\\Post", ctx)
    retry = build_retry_message(original, "bad response")
    assert "PREVIOUS RESPONSE" in retry
    assert "bad response" in retry


# ---------------------------------------------------------------------------
# JSON parsing helpers
# ---------------------------------------------------------------------------

def test_extract_json_pure():
    data = {"a": 1, "b": [1, 2]}
    result = _extract_json(json.dumps(data))
    assert result == data

def test_extract_json_with_markdown_fence():
    data = {"direct": [], "indirect": []}
    text = f"```json\n{json.dumps(data)}\n```"
    result = _extract_json(text)
    assert result == data

def test_extract_json_with_preamble():
    data = {"key": "value"}
    text = f"Here is the analysis:\n{json.dumps(data)}\nDone."
    result = _extract_json(text)
    assert result is not None
    assert result["key"] == "value"

def test_extract_json_invalid_returns_none():
    result = _extract_json("this is not json at all")
    assert result is None

def test_extract_json_empty_returns_none():
    result = _extract_json("")
    assert result is None


# ---------------------------------------------------------------------------
# ImpactReport dataclass
# ---------------------------------------------------------------------------

def test_impact_item_to_dict():
    item = ImpactItem(
        node_id="App\\Models\\Post",
        node_type="Model",
        reason="Table renamed",
        dependency_chain=["App\\Models\\Post", "App\\Http\\Controllers\\PostController"],
        confidence="HIGH",
        source="structural",
    )
    d = item.to_dict()
    assert d["node_id"] == "App\\Models\\Post"
    assert d["confidence"] == "HIGH"
    assert len(d["dependency_chain"]) == 2

def test_impact_report_all_items():
    report = ImpactReport(
        query="q", source_node_id="n", provider="stub", model="stub/stub",
        direct=[ImpactItem("A", "Model", "r", ["n", "A"])],
        indirect=[ImpactItem("B", "Controller", "r", ["n", "A", "B"])],
        potential=[ImpactItem("C", "Route", "r", ["n", "A", "B", "C"])],
    )
    assert len(report.all_items()) == 3
    assert len(report.all_node_ids()) == 3

def test_impact_report_to_json():
    report = ImpactReport(
        query="test", source_node_id="App\\Models\\Post",
        provider="stub", model="stub/stub",
    )
    j = report.to_json()
    parsed = json.loads(j)
    assert parsed["source_node_id"] == "App\\Models\\Post"
    assert "direct" in parsed
    assert "hallucinations_removed" in parsed


# ---------------------------------------------------------------------------
# L3 Hallucination validation
# ---------------------------------------------------------------------------

def test_l3_removes_invalid_node_ids():
    report = ImpactReport(
        query="q", source_node_id="source", provider="stub", model="stub",
        direct=[
            ImpactItem("valid_node", "Model", "r", ["source", "valid_node"]),
            ImpactItem("HALLUCINATED_NODE", "Model", "r", ["source", "HALLUCINATED"]),
        ],
    )
    valid_ids = {"valid_node", "source"}
    result = _apply_l3_validation(report, valid_ids)
    assert len(result.direct) == 1
    assert result.direct[0].node_id == "valid_node"
    assert result.hallucinations_removed == 1

def test_l3_clean_dependency_chains():
    report = ImpactReport(
        query="q", source_node_id="source", provider="stub", model="stub",
        direct=[ImpactItem(
            "valid_node", "Model", "r",
            ["source", "INVALID_INTERMEDIATE", "valid_node"]
        )],
    )
    valid_ids = {"valid_node", "source"}
    result = _apply_l3_validation(report, valid_ids)
    chain = result.direct[0].dependency_chain
    assert "INVALID_INTERMEDIATE" not in chain

def test_l3_keeps_source_in_chain():
    report = ImpactReport(
        query="q", source_node_id="source_node", provider="stub", model="stub",
        direct=[ImpactItem("target", "Model", "r", ["source_node", "target"])],
    )
    result = _apply_l3_validation(report, {"target", "source_node"})
    assert "source_node" in result.direct[0].dependency_chain

def test_l3_empty_report_no_crash():
    report = ImpactReport(query="q", source_node_id="s", provider="p", model="m")
    result = _apply_l3_validation(report, {"s"})
    assert result.hallucinations_removed == 0

def test_l3_zero_hallucinations_when_all_valid():
    report = ImpactReport(
        query="q", source_node_id="s", provider="p", model="m",
        direct=[ImpactItem("a", "Model", "r", ["s", "a"])],
        indirect=[ImpactItem("b", "Controller", "r", ["s", "a", "b"])],
    )
    result = _apply_l3_validation(report, {"a", "b", "s"})
    assert result.hallucinations_removed == 0
    assert len(result.direct) == 1
    assert len(result.indirect) == 1


# ---------------------------------------------------------------------------
# L4 Source tagging
# ---------------------------------------------------------------------------

def test_l4_tags_structural():
    report = ImpactReport(
        query="q", source_node_id="s", provider="p", model="m",
        direct=[ImpactItem("a", "Model", "r", ["s", "a"])],
    )
    result = _apply_l4_tagging(report, structural_node_ids={"a"}, semantic_node_ids=set())
    assert result.direct[0].source == "structural"

def test_l4_tags_semantic():
    report = ImpactReport(
        query="q", source_node_id="s", provider="p", model="m",
        direct=[ImpactItem("b", "Controller", "r", ["s", "b"])],
    )
    result = _apply_l4_tagging(report, structural_node_ids=set(), semantic_node_ids={"b"})
    assert result.direct[0].source == "semantic"

def test_l4_tags_both():
    report = ImpactReport(
        query="q", source_node_id="s", provider="p", model="m",
        direct=[ImpactItem("c", "Route", "r", ["s", "c"])],
    )
    result = _apply_l4_tagging(report, structural_node_ids={"c"}, semantic_node_ids={"c"})
    assert result.direct[0].source == "both"


# ---------------------------------------------------------------------------
# ReasoningEngine — end-to-end with StubProvider
# ---------------------------------------------------------------------------

def test_engine_returns_impact_report():
    ctx = _get_ctx()
    report = _get_engine().analyze(
        query="Rename the posts table",
        source_node_id="App\\Models\\Post",
        context=ctx,
    )
    assert isinstance(report, ImpactReport)

def test_engine_report_has_source_node():
    ctx = _get_ctx()
    report = _get_engine().analyze("q", "App\\Models\\Post", ctx)
    assert report.source_node_id == "App\\Models\\Post"

def test_engine_report_provider_set():
    ctx = _get_ctx()
    report = _get_engine().analyze("q", "App\\Models\\Post", ctx)
    assert report.provider == "stub"

def test_engine_l3_applied():
    """L3 must run — hallucinations_removed field must be set (even if 0)."""
    ctx = _get_ctx()
    report = _get_engine().analyze("q", "App\\Models\\Post", ctx)
    assert isinstance(report.hallucinations_removed, int)

def test_engine_all_node_ids_in_valid_set():
    """After L3, all reported node_ids must be in context.valid_node_ids."""
    ctx = _get_ctx()
    report = _get_engine().analyze("q", "App\\Models\\Post", ctx)
    valid = ctx.valid_node_ids()
    valid.add("App\\Models\\Post")
    for nid in report.all_node_ids():
        assert nid in valid, f"Hallucinated node_id passed L3: {nid!r}"

def test_engine_to_json_valid():
    ctx = _get_ctx()
    report = _get_engine().analyze("q", "App\\Models\\Post", ctx)
    j = report.to_json()
    parsed = json.loads(j)
    assert "direct" in parsed
    assert "reasoning_text" in parsed

def test_engine_summary_str():
    ctx = _get_ctx()
    report = _get_engine().analyze("q", "App\\Models\\Post", ctx)
    s = report.summary_str()
    assert "ImpactReport" in s
    assert "Direct" in s

def test_engine_handles_nonexistent_source():
    """
    Nonexistent source: BFS traversal empty but Lane B (semantic) may still
    return chunks. Result must be a valid ImpactReport without crashing.
    L3 ensures all reported node_ids are in valid_node_ids.
    """
    _setup()
    from m4_retriever.fusion import ContextRetriever, RetrieverConfig
    from m1_parser.laravel import LaravelParser
    from m2_kg_builder.graph import KnowledgeGraph
    from m3_indexer.chunker import chunk_all
    from m3_indexer.embedder import VectorStore
    import tempfile

    result = LaravelParser(FIXTURES).parse()
    kg = KnowledgeGraph(); kg.build(result)
    tmp = tempfile.mkdtemp()
    vs = VectorStore(persist_dir=tmp)
    cmap = vs.upsert_chunks(chunk_all(result.nodes))
    for nid, cid in cmap.items():
        node = kg.get_node(nid)
        if node: node.chunk_id = cid
    retriever = ContextRetriever(kg, vs, cmap)
    ctx = retriever.retrieve("q", "App\\Models\\Ghost")

    engine = ReasoningEngine(StubProvider())
    report = engine.analyze("q", "App\\Models\\Ghost", ctx)
    assert isinstance(report, ImpactReport)
    # L3 ensures all node_ids are valid — nothing from hallucinated source
    valid = ctx.valid_node_ids()
    valid.add("App\\Models\\Ghost")
    for nid in report.all_node_ids():
        assert nid in valid, f"L3 failed: {nid!r} not in valid_node_ids"


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        test_llmprovider_is_abstract,
        test_stub_provider_is_available,
        test_stub_provider_model_name,
        test_stub_provider_complete_returns_tuple,
        test_stub_provider_response_is_valid_json,
        test_stub_provider_log_has_fields,
        test_ollama_provider_model_name,
        test_claude_provider_not_available_without_key,
        test_make_provider_stub,
        test_make_provider_ollama,
        test_make_provider_claude,
        test_make_provider_invalid,
        test_system_prompt_contains_l1_closed_world,
        test_system_prompt_contains_l2_schema,
        test_system_prompt_contains_categories,
        test_build_user_message_contains_query,
        test_build_user_message_contains_source,
        test_build_user_message_contains_valid_node_ids,
        test_build_user_message_contains_context,
        test_build_retry_message_contains_original,
        test_extract_json_pure,
        test_extract_json_with_markdown_fence,
        test_extract_json_with_preamble,
        test_extract_json_invalid_returns_none,
        test_extract_json_empty_returns_none,
        test_impact_item_to_dict,
        test_impact_report_all_items,
        test_impact_report_to_json,
        test_l3_removes_invalid_node_ids,
        test_l3_clean_dependency_chains,
        test_l3_keeps_source_in_chain,
        test_l3_empty_report_no_crash,
        test_l3_zero_hallucinations_when_all_valid,
        test_l4_tags_structural,
        test_l4_tags_semantic,
        test_l4_tags_both,
        test_engine_returns_impact_report,
        test_engine_report_has_source_node,
        test_engine_report_provider_set,
        test_engine_l3_applied,
        test_engine_all_node_ids_in_valid_set,
        test_engine_to_json_valid,
        test_engine_summary_str,
        test_engine_handles_nonexistent_source,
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