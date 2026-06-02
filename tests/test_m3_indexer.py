"""
tests/test_m3_indexer.py

Tests for m3_indexer/chunker.py and m3_indexer/embedder.py.
All tests run offline — no OpenAI API key needed.
Stub embedding (hash-based) is used automatically when OPENAI_API_KEY not set.
"""

import sys
import os
import tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Ensure no API key leaks into tests
os.environ.pop("OPENAI_API_KEY", None)

from m1_parser.laravel import LaravelParser
from m3_indexer.chunker import Chunk, chunk_node, chunk_all
from m3_indexer.embedder import VectorStore, _stub_embedding
from m2_kg_builder.schema import NodeType

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")

# Parse once
_result = None
def _get_result():
    global _result
    if _result is None:
        _result = LaravelParser(FIXTURES).parse()
    return _result

def _node(node_id: str):
    return _get_result().node_map().get(node_id)


# ---------------------------------------------------------------------------
# Chunk.make_id — deterministic
# ---------------------------------------------------------------------------

def test_chunk_id_deterministic():
    id1 = Chunk.make_id("App\\Models\\Post", "index")
    id2 = Chunk.make_id("App\\Models\\Post", "index")
    assert id1 == id2

def test_chunk_id_different_for_different_methods():
    id1 = Chunk.make_id("App\\Models\\Post", "index")
    id2 = Chunk.make_id("App\\Models\\Post", "store")
    assert id1 != id2

def test_chunk_id_different_for_different_nodes():
    id1 = Chunk.make_id("App\\Models\\Post", "index")
    id2 = Chunk.make_id("App\\Models\\Comment", "index")
    assert id1 != id2

def test_chunk_id_max_length():
    long_id = "A" * 300
    cid = Chunk.make_id(long_id, "method")
    assert len(cid) <= 200


# ---------------------------------------------------------------------------
# chunk_node — Controller
# ---------------------------------------------------------------------------

def test_controller_chunk_count():
    """PostController has 8 methods (including __construct)."""
    node = _node("App\\Http\\Controllers\\PostController")
    chunks = chunk_node(node)
    assert len(chunks) == 8

def test_controller_chunk_node_type():
    node = _node("App\\Http\\Controllers\\PostController")
    for chunk in chunk_node(node):
        assert chunk.node_type == "Controller"

def test_controller_chunk_node_id():
    node = _node("App\\Http\\Controllers\\PostController")
    for chunk in chunk_node(node):
        assert chunk.node_id == "App\\Http\\Controllers\\PostController"

def test_controller_chunk_has_header():
    """Every chunk must have class context header."""
    node = _node("App\\Http\\Controllers\\PostController")
    for chunk in chunk_node(node):
        assert "// [Controller]" in chunk.content
        assert "// [METHOD]" in chunk.content

def test_controller_chunk_method_names():
    node = _node("App\\Http\\Controllers\\PostController")
    method_names = {c.method_name for c in chunk_node(node)}
    assert "__construct" in method_names
    assert "index" in method_names
    assert "store" in method_names
    assert "destroy" in method_names

def test_controller_chunk_contains_source():
    """Chunk content must contain actual PHP source."""
    node = _node("App\\Http\\Controllers\\PostController")
    index_chunk = next(c for c in chunk_node(node) if c.method_name == "index")
    assert "postService" in index_chunk.content
    assert "posts.index" in index_chunk.content

def test_controller_no_chunk_when_file_missing():
    """Controller node with missing source file returns empty list."""
    from m2_kg_builder.schema import ControllerNode
    ghost = ControllerNode(
        node_id="App\\Http\\Controllers\\Ghost",
        source_file="/nonexistent/Ghost.php",
        class_name="Ghost",
    )
    assert chunk_node(ghost) == []


# ---------------------------------------------------------------------------
# chunk_node — Model
# ---------------------------------------------------------------------------

def test_model_chunk_count_post():
    """Post: 1 properties + 5 methods (user, comments, tags, scopePublished, scopeFeatured)."""
    node = _node("App\\Models\\Post")
    chunks = chunk_node(node)
    assert len(chunks) == 6

def test_model_has_properties_chunk():
    node = _node("App\\Models\\Post")
    chunks = chunk_node(node)
    prop_chunks = [c for c in chunks if c.method_name == "properties"]
    assert len(prop_chunks) == 1

def test_model_properties_chunk_content():
    node = _node("App\\Models\\Post")
    prop_chunk = next(c for c in chunk_node(node) if c.method_name == "properties")
    assert "$table" in prop_chunk.content
    assert "$fillable" in prop_chunk.content
    assert "posts" in prop_chunk.content

def test_model_properties_chunk_first():
    """Properties chunk must be first in list."""
    node = _node("App\\Models\\Post")
    chunks = chunk_node(node)
    assert chunks[0].method_name == "properties"

def test_model_relationship_chunks():
    node = _node("App\\Models\\Post")
    method_names = {c.method_name for c in chunk_node(node)}
    assert "user" in method_names
    assert "comments" in method_names
    assert "tags" in method_names

def test_model_chunk_header_type():
    node = _node("App\\Models\\Post")
    for chunk in chunk_node(node):
        assert "// [Model]" in chunk.content


# ---------------------------------------------------------------------------
# chunk_node — Migration
# ---------------------------------------------------------------------------

def test_migration_chunk_count():
    """Each migration produces exactly 1 chunk (up() method)."""
    mig_nodes = [n for n in _get_result().nodes if n.node_type == NodeType.MIGRATION]
    for node in mig_nodes:
        chunks = chunk_node(node)
        assert len(chunks) == 1, f"{node.node_id} gave {len(chunks)} chunks"

def test_migration_chunk_method_name():
    mig = next(n for n in _get_result().nodes
               if n.node_type == NodeType.MIGRATION and "posts" in n.table_name)
    chunk = chunk_node(mig)[0]
    assert chunk.method_name == "up"

def test_migration_chunk_contains_schema():
    mig = next(n for n in _get_result().nodes
               if n.node_type == NodeType.MIGRATION and "posts" in n.table_name)
    chunk = chunk_node(mig)[0]
    assert "Schema::create" in chunk.content or "posts" in chunk.content

def test_migration_chunk_header():
    mig = next(n for n in _get_result().nodes if n.node_type == NodeType.MIGRATION)
    chunk = chunk_node(mig)[0]
    assert "// [Migration]" in chunk.content


# ---------------------------------------------------------------------------
# chunk_node — View (stub — no blade files in fixtures)
# ---------------------------------------------------------------------------

def test_view_stub_chunk_produced():
    """View nodes without blade files → stub chunks, not empty."""
    view_nodes = [n for n in _get_result().nodes if n.node_type == NodeType.VIEW]
    assert len(view_nodes) > 0, "No view nodes found"
    for node in view_nodes:
        chunks = chunk_node(node)
        assert len(chunks) == 1,             f"Expected 1 chunk for view {node.node_id}, got {len(chunks)}"
        # Either stub placeholder or proper Blade content — both valid
        content_lower = chunks[0].content.lower()
        assert "// [view]" in content_lower or "stub" in content_lower,             f"Missing view header in: {chunks[0].content[:100]!r}"


# ---------------------------------------------------------------------------
# chunk_all — deduplication
# ---------------------------------------------------------------------------

def test_chunk_all_no_duplicate_ids():
    chunks = chunk_all(_get_result().nodes)
    ids = [c.chunk_id for c in chunks]
    assert len(ids) == len(set(ids)), "Duplicate chunk_ids found"

def test_chunk_all_route_files_deduplicated():
    """Multiple Route nodes from same file → only 1 route file chunk."""
    chunks = chunk_all(_get_result().nodes)
    route_chunks = [c for c in chunks if c.node_type == "Route"]
    # fixtures has 1 route file (web.php) → 1 chunk
    assert len(route_chunks) == 1

def test_chunk_all_total_count():
    """
    Controller: 8+3+2+3 = 16
    Model: 6+3+3+2 = 14
    Migration: 5
    Route: 1 (deduplicated)
    View: 7 stubs
    Total: 43
    """
    chunks = chunk_all(_get_result().nodes)
    # Count by type for better error messages
    from collections import Counter
    by_type = Counter(c.node_type for c in chunks)
    assert by_type["Controller"] == 16, f"Controller: {by_type['Controller']}"
    assert by_type["Model"]      == 14, f"Model: {by_type['Model']}"
    assert by_type["Migration"]  == 5,  f"Migration: {by_type['Migration']}"
    assert by_type["Route"]      == 1,  f"Route: {by_type['Route']}"
    assert by_type["View"]       == 7,  f"View: {by_type['View']}"
    assert len(chunks) == 43, f"Total: {len(chunks)}, breakdown: {dict(by_type)}"


# ---------------------------------------------------------------------------
# Stub embedding
# ---------------------------------------------------------------------------

def test_stub_embedding_length():
    emb = _stub_embedding("hello world")
    assert len(emb) == 1536

def test_stub_embedding_normalized():
    emb = _stub_embedding("hello world")
    magnitude = sum(x * x for x in emb) ** 0.5
    assert abs(magnitude - 1.0) < 1e-6

def test_stub_embedding_deterministic():
    emb1 = _stub_embedding("test content")
    emb2 = _stub_embedding("test content")
    assert emb1 == emb2

def test_stub_embedding_different_texts():
    emb1 = _stub_embedding("hello")
    emb2 = _stub_embedding("world")
    assert emb1 != emb2


# ---------------------------------------------------------------------------
# VectorStore — upsert and retrieve
# ---------------------------------------------------------------------------

def _make_store():
    tmp = tempfile.mkdtemp()
    return VectorStore(persist_dir=tmp, collection_name="test_collection")

def test_vector_store_initially_empty():
    store = _make_store()
    assert store.count() == 0

def test_vector_store_upsert_returns_chunk_id_map():
    store = _make_store()
    chunks = chunk_all(_get_result().nodes)
    chunk_id_map = store.upsert_chunks(chunks)
    assert isinstance(chunk_id_map, dict)
    assert len(chunk_id_map) > 0

def test_vector_store_count_after_upsert():
    store = _make_store()
    chunks = chunk_all(_get_result().nodes)
    store.upsert_chunks(chunks)
    assert store.count() == len(chunks)

def test_vector_store_chunk_id_map_covers_main_nodes():
    store = _make_store()
    chunks = chunk_all(_get_result().nodes)
    chunk_id_map = store.upsert_chunks(chunks)
    # Every non-route, non-view, non-migration node should have a chunk_id
    for node in _get_result().nodes:
        if node.node_type in (NodeType.CONTROLLER, NodeType.MODEL):
            assert node.node_id in chunk_id_map, \
                f"{node.node_id} missing from chunk_id_map"

def test_vector_store_upsert_idempotent():
    """Upserting same chunks twice doesn't duplicate."""
    store = _make_store()
    chunks = chunk_all(_get_result().nodes)
    store.upsert_chunks(chunks)
    store.upsert_chunks(chunks)  # second time
    assert store.count() == len(chunks)

def test_vector_store_query_returns_results():
    store = _make_store()
    chunks = chunk_all(_get_result().nodes)
    store.upsert_chunks(chunks)
    results = store.query_similar("PostController index method", top_k=5)
    assert isinstance(results, list)
    assert len(results) > 0

def test_vector_store_query_result_fields():
    store = _make_store()
    chunks = chunk_all(_get_result().nodes)
    store.upsert_chunks(chunks)
    results = store.query_similar("post model table", top_k=3)
    for r in results:
        assert "chunk_id"    in r
        assert "node_id"     in r
        assert "node_type"   in r
        assert "method_name" in r
        assert "content"     in r
        assert "similarity"  in r

def test_vector_store_fetch_by_chunk_ids():
    store = _make_store()
    chunks = chunk_all(_get_result().nodes)
    store.upsert_chunks(chunks)
    # Fetch specific chunk by ID
    target_id = chunks[0].chunk_id
    results = store.fetch_by_chunk_ids([target_id])
    assert len(results) == 1
    assert results[0]["chunk_id"] == target_id
    assert results[0]["similarity"] is None  # Lane A has no similarity

def test_vector_store_fetch_nonexistent_ids():
    store = _make_store()
    chunks = chunk_all(_get_result().nodes)
    store.upsert_chunks(chunks)
    results = store.fetch_by_chunk_ids(["nonexistent::id"])
    assert results == []

def test_vector_store_get_all_chunk_ids():
    store = _make_store()
    chunks = chunk_all(_get_result().nodes)
    store.upsert_chunks(chunks)
    all_ids = store.get_all_chunk_ids()
    assert len(all_ids) == len(chunks)

def test_vector_store_reset():
    store = _make_store()
    chunks = chunk_all(_get_result().nodes)
    store.upsert_chunks(chunks)
    assert store.count() > 0
    store.reset()
    assert store.count() == 0

def test_vector_store_empty_query_returns_empty():
    store = _make_store()
    results = store.query_similar("anything")
    assert results == []


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        test_chunk_id_deterministic,
        test_chunk_id_different_for_different_methods,
        test_chunk_id_different_for_different_nodes,
        test_chunk_id_max_length,
        test_controller_chunk_count,
        test_controller_chunk_node_type,
        test_controller_chunk_node_id,
        test_controller_chunk_has_header,
        test_controller_chunk_method_names,
        test_controller_chunk_contains_source,
        test_controller_no_chunk_when_file_missing,
        test_model_chunk_count_post,
        test_model_has_properties_chunk,
        test_model_properties_chunk_content,
        test_model_properties_chunk_first,
        test_model_relationship_chunks,
        test_model_chunk_header_type,
        test_migration_chunk_count,
        test_migration_chunk_method_name,
        test_migration_chunk_contains_schema,
        test_migration_chunk_header,
        test_view_stub_chunk_produced,
        test_chunk_all_no_duplicate_ids,
        test_chunk_all_route_files_deduplicated,
        test_chunk_all_total_count,
        test_stub_embedding_length,
        test_stub_embedding_normalized,
        test_stub_embedding_deterministic,
        test_stub_embedding_different_texts,
        test_vector_store_initially_empty,
        test_vector_store_upsert_returns_chunk_id_map,
        test_vector_store_count_after_upsert,
        test_vector_store_chunk_id_map_covers_main_nodes,
        test_vector_store_upsert_idempotent,
        test_vector_store_query_returns_results,
        test_vector_store_query_result_fields,
        test_vector_store_fetch_by_chunk_ids,
        test_vector_store_fetch_nonexistent_ids,
        test_vector_store_get_all_chunk_ids,
        test_vector_store_reset,
        test_vector_store_empty_query_returns_empty,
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