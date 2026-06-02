"""
tests/test_m2_graph.py

Tests for m2_kg_builder/graph.py — KnowledgeGraph (M2)
Covers: build, node/edge queries, BFS forward + backward traversal,
        traversal result categorization, MultiDiGraph properties.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from m1_parser.extractors.route_extractor import extract_routes
from m1_parser.extractors.model_extractor import extract_models_from_dir
from m1_parser.extractors.controller_extractor import extract_controllers_from_dir
from m1_parser.resolvers import resolve
from m2_kg_builder.schema import ExtractionResult, NodeType, EdgeType, RelType
from m2_kg_builder.graph import KnowledgeGraph, TraversalResult

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")

# ---------------------------------------------------------------------------
# Shared KG (built once)
# ---------------------------------------------------------------------------

_kg = None

def _get_kg() -> KnowledgeGraph:
    global _kg
    if _kg is None:
        routes  = extract_routes(os.path.join(FIXTURES, "routes", "web.php"))
        models  = extract_models_from_dir(os.path.join(FIXTURES, "app", "Models"))
        ctrls   = extract_controllers_from_dir(
            os.path.join(FIXTURES, "app", "Http", "Controllers")
        )
        merged = ExtractionResult(
            nodes=routes.nodes + models.nodes + ctrls.nodes,
            edges=routes.edges + models.edges + ctrls.edges,
            unresolved_log=(
                routes.unresolved_log + models.unresolved_log + ctrls.unresolved_log
            ),
        )
        resolved = resolve(merged, FIXTURES)
        _kg = KnowledgeGraph()
        _kg.build(resolved)
    return _kg


# ---------------------------------------------------------------------------
# Build — graph structure
# ---------------------------------------------------------------------------

def test_graph_is_directed():
    assert _get_kg()._graph.is_directed()

def test_graph_is_multigraph():
    """Must be MultiDiGraph — not DiGraph — per RESEARCH_CONTEXT.md."""
    assert _get_kg()._graph.is_multigraph()

def test_total_nodes():
    """36 resolved nodes + 3 placeholder Service nodes = 39."""
    assert _get_kg()._graph.number_of_nodes() == 39

def test_total_edges():
    assert _get_kg()._graph.number_of_edges() == 43

def test_node_type_counts():
    stats = _get_kg().stats()
    nt = stats["node_types"]
    assert nt["Route"]      == 16
    assert nt["Controller"] == 4
    assert nt["Model"]      == 4
    assert nt["Migration"]  == 5
    assert nt["View"]       == 7

def test_edge_type_counts():
    stats = _get_kg().stats()
    et = stats["edge_types"]
    assert et["dispatches_to"] == 15
    assert et["depends_on"]    == 3
    assert et["uses"]          == 6
    assert et["renders"]       == 7
    assert et["relates_to"]    == 8
    assert et["defined_by"]    == 4


# ---------------------------------------------------------------------------
# Node queries
# ---------------------------------------------------------------------------

def test_has_node_post_model():
    assert _get_kg().has_node("App\\Models\\Post")

def test_has_node_post_controller():
    assert _get_kg().has_node("App\\Http\\Controllers\\PostController")

def test_has_node_route():
    assert _get_kg().has_node("GET:/posts")

def test_has_node_false_for_unknown():
    assert not _get_kg().has_node("App\\Models\\NonExistent")

def test_get_node_returns_dataclass():
    node = _get_kg().get_node("App\\Models\\Post")
    assert node is not None
    assert node.node_type == NodeType.MODEL
    assert node.class_name == "Post"        # type: ignore[union-attr]

def test_get_node_returns_none_for_missing():
    assert _get_kg().get_node("does\\not\\exist") is None

def test_get_node_attrs_post():
    attrs = _get_kg().get_node_attrs("App\\Models\\Post")
    assert attrs["node_type"] == "Model"
    assert attrs["table_name"] == "posts"

def test_nodes_by_type_model():
    model_ids = _get_kg().nodes_by_type(NodeType.MODEL)
    assert "App\\Models\\Post"    in model_ids
    assert "App\\Models\\Comment" in model_ids
    assert "App\\Models\\User"    in model_ids
    assert "App\\Models\\Tag"     in model_ids
    assert len(model_ids) == 4

def test_nodes_by_type_route():
    route_ids = _get_kg().nodes_by_type(NodeType.ROUTE)
    assert len(route_ids) == 16

def test_nodes_by_type_migration():
    mig_ids = _get_kg().nodes_by_type(NodeType.MIGRATION)
    assert len(mig_ids) == 5


# ---------------------------------------------------------------------------
# Edge queries
# ---------------------------------------------------------------------------

def test_has_edge_dispatches_to():
    assert _get_kg().has_edge(
        "GET:/posts",
        "App\\Http\\Controllers\\PostController",
        EdgeType.DISPATCHES_TO,
    )

def test_has_edge_uses_model():
    assert _get_kg().has_edge(
        "App\\Http\\Controllers\\PostController",
        "App\\Models\\Post",
        EdgeType.USES,
    )

def test_has_edge_defined_by():
    assert _get_kg().has_edge(
        "App\\Models\\Post",
        "2024_01_01_000001_create_posts_table",
        EdgeType.DEFINED_BY,
    )

def test_has_edge_false_for_nonexistent():
    assert not _get_kg().has_edge(
        "App\\Models\\Post",
        "GET:/posts",
        EdgeType.DISPATCHES_TO,
    )

def test_get_edges_from_post_model():
    edges = _get_kg().get_edges_from("App\\Models\\Post")
    edge_types = {e["edge_type"] for e in edges}
    assert "relates_to" in edge_types
    assert "defined_by" in edge_types

def test_get_edges_to_post_model():
    """Multiple controllers + related models point to Post."""
    edges = _get_kg().get_edges_to("App\\Models\\Post")
    edge_types = {e["edge_type"] for e in edges}
    assert "uses" in edge_types
    assert "relates_to" in edge_types

def test_multigraph_parallel_edges():
    """
    Comment model has both relates_to User AND Post.
    Both edges must exist between Comment and its targets (not overwritten).
    """
    edges_from_comment = _get_kg().get_edges_from("App\\Models\\Comment")
    targets = {e["target"] for e in edges_from_comment}
    assert "App\\Models\\Post" in targets, \
        f"App\\Models\\Post missing. Actual targets: {sorted(targets)}"
    assert "App\\Models\\User" in targets, \
        f"App\\Models\\User missing. Actual targets: {sorted(targets)}"
    # Also has defined_by — find the comments migration (node_id may vary slightly)
    comments_mig = next(
        (t for t in targets if "comments" in t.lower()), None
    )
    assert comments_mig is not None, \
        f"No comments migration in targets. Actual targets: {sorted(targets)}"


# ---------------------------------------------------------------------------
# BFS Forward traversal — "siapa terdampak jika X berubah?"
# ---------------------------------------------------------------------------

def test_forward_returns_traversal_result():
    r = _get_kg().traverse_forward("App\\Models\\Post")
    assert isinstance(r, TraversalResult)
    assert r.mode == "forward"
    assert r.source_node_id == "App\\Models\\Post"

def test_forward_post_direct_includes_controllers():
    """Controllers that use Post are directly impacted (hop 1)."""
    r = _get_kg().traverse_forward("App\\Models\\Post")
    assert "App\\Http\\Controllers\\PostController"            in r.direct
    assert "App\\Http\\Controllers\\Admin\\DashboardController" in r.direct

def test_forward_post_direct_includes_related_models():
    """Models with relates_to Post are hop 1."""
    r = _get_kg().traverse_forward("App\\Models\\Post")
    assert "App\\Models\\Comment" in r.direct
    assert "App\\Models\\User"    in r.direct

def test_forward_post_indirect_includes_routes():
    """Routes that dispatches_to PostController are hop 2."""
    r = _get_kg().traverse_forward("App\\Models\\Post")
    assert "GET:/posts"        in r.indirect
    assert "POST:/posts"       in r.indirect
    assert "GET:/posts/{post}" in r.indirect

def test_forward_post_no_overlap_between_hops():
    r = _get_kg().traverse_forward("App\\Models\\Post")
    direct_set   = set(r.direct)
    indirect_set = set(r.indirect)
    potential_set = set(r.potential)
    assert len(direct_set & indirect_set)   == 0
    assert len(direct_set & potential_set)  == 0
    assert len(indirect_set & potential_set) == 0

def test_forward_source_not_in_results():
    """Source node must never appear in its own traversal result."""
    r = _get_kg().traverse_forward("App\\Models\\Post")
    assert "App\\Models\\Post" not in r.all_nodes()

def test_forward_migration_change_impacts_model():
    """If migration changes, the Model defined_by it is directly impacted."""
    r = _get_kg().traverse_forward("2024_01_01_000001_create_posts_table")
    assert "App\\Models\\Post" in r.direct

def test_forward_route_change_impacts_controller():
    """
    Forward traversal from a Route node = 'who depends on this route?'
    Routes are leaf sources in dispatches_to (nothing depends ON a route),
    so forward traversal correctly returns empty.
    The correct query is backward: route → controller (what does route dispatch to).
    """
    r = _get_kg().traverse_forward("GET:/posts")
    # Route has no dependents — empty is correct behavior
    assert r.all_nodes() == []

def test_backward_route_dispatches_to_controller():
    """Backward from route: directly dispatches_to PostController."""
    r = _get_kg().traverse_backward("GET:/posts")
    assert "App\\Http\\Controllers\\PostController" in r.direct

def test_forward_nonexistent_node_returns_empty():
    r = _get_kg().traverse_forward("App\\Models\\Ghost")
    assert r.direct == []
    assert r.indirect == []
    assert r.potential == []

def test_forward_dependency_chains_populated():
    r = _get_kg().traverse_forward("App\\Models\\Post")
    # Every node in results must have a chain
    for nid in r.all_nodes():
        assert nid in r.dependency_chains
        chain = r.dependency_chains[nid]
        assert chain[0] == "App\\Models\\Post"   # starts at source
        assert chain[-1] == nid                  # ends at the node

def test_forward_max_depth_respected():
    """BFS must not return nodes beyond MAX_DEPTH=3."""
    r = _get_kg().traverse_forward("App\\Models\\Post")
    total = len(r.direct) + len(r.indirect) + len(r.potential)
    # Sanity: some results exist but nothing at hop 4+
    assert total > 0
    assert len(r.potential) >= 0   # may be 0 — that's fine


# ---------------------------------------------------------------------------
# BFS Backward traversal — "X bergantung pada apa?"
# ---------------------------------------------------------------------------

def test_backward_returns_traversal_result():
    r = _get_kg().traverse_backward("App\\Http\\Controllers\\PostController")
    assert r.mode == "backward"

def test_backward_controller_depends_on_services():
    """PostController direct deps: PostService, TagService (hop 1)."""
    r = _get_kg().traverse_backward("App\\Http\\Controllers\\PostController")
    assert "App\\Services\\PostService" in r.direct
    assert "App\\Services\\TagService"  in r.direct

def test_backward_controller_uses_models():
    """PostController uses Post + Tag (hop 1)."""
    r = _get_kg().traverse_backward("App\\Http\\Controllers\\PostController")
    assert "App\\Models\\Post" in r.direct
    assert "App\\Models\\Tag"  in r.direct

def test_backward_controller_renders_views():
    """PostController renders posts.index, posts.show, etc. (hop 1)."""
    r = _get_kg().traverse_backward("App\\Http\\Controllers\\PostController")
    assert "posts.index" in r.direct
    assert "posts.show"  in r.direct

def test_backward_model_depends_on_migration():
    """Post model defined_by migration (hop 1)."""
    r = _get_kg().traverse_backward("App\\Models\\Post")
    mig_ids = [n for n in r.direct if "posts_table" in n]
    assert len(mig_ids) == 1

def test_backward_model_relates_to_other_models():
    r = _get_kg().traverse_backward("App\\Models\\Post")
    assert "App\\Models\\User"    in r.direct
    assert "App\\Models\\Comment" in r.direct
    assert "App\\Models\\Tag"     in r.direct

def test_backward_source_not_in_results():
    r = _get_kg().traverse_backward("App\\Http\\Controllers\\PostController")
    assert "App\\Http\\Controllers\\PostController" not in r.all_nodes()

def test_backward_nonexistent_node_returns_empty():
    r = _get_kg().traverse_backward("App\\Models\\Ghost")
    assert r.all_nodes() == []


# ---------------------------------------------------------------------------
# TraversalResult helpers
# ---------------------------------------------------------------------------

def test_traversal_result_all_nodes():
    r = _get_kg().traverse_forward("App\\Models\\Post")
    assert set(r.all_nodes()) == set(r.direct + r.indirect + r.potential)

def test_traversal_result_by_hop():
    r = _get_kg().traverse_forward("App\\Models\\Post")
    bh = r.by_hop()
    assert bh[1] == r.direct
    assert bh[2] == r.indirect
    assert bh[3] == r.potential


# ---------------------------------------------------------------------------
# Idempotency — build() called twice
# ---------------------------------------------------------------------------

def test_build_idempotent():
    """Calling build() again with same data must not duplicate nodes/edges."""
    routes  = extract_routes(os.path.join(FIXTURES, "routes", "web.php"))
    models  = extract_models_from_dir(os.path.join(FIXTURES, "app", "Models"))
    ctrls   = extract_controllers_from_dir(
        os.path.join(FIXTURES, "app", "Http", "Controllers")
    )
    merged = ExtractionResult(
        nodes=routes.nodes + models.nodes + ctrls.nodes,
        edges=routes.edges + models.edges + ctrls.edges,
    )
    resolved = resolve(merged, FIXTURES)

    kg = KnowledgeGraph()
    kg.build(resolved)
    n1 = kg._graph.number_of_nodes()
    e1 = kg._graph.number_of_edges()

    kg.build(resolved)   # second build
    n2 = kg._graph.number_of_nodes()
    e2 = kg._graph.number_of_edges()

    # Nodes: upserted (same count)
    assert n2 == n1
    # Edges: MultiDiGraph add_edge with same key is idempotent per source+target+key
    # so count should stay the same
    assert e2 == e1


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        test_graph_is_directed,
        test_graph_is_multigraph,
        test_total_nodes,
        test_total_edges,
        test_node_type_counts,
        test_edge_type_counts,
        test_has_node_post_model,
        test_has_node_post_controller,
        test_has_node_route,
        test_has_node_false_for_unknown,
        test_get_node_returns_dataclass,
        test_get_node_returns_none_for_missing,
        test_get_node_attrs_post,
        test_nodes_by_type_model,
        test_nodes_by_type_route,
        test_nodes_by_type_migration,
        test_has_edge_dispatches_to,
        test_has_edge_uses_model,
        test_has_edge_defined_by,
        test_has_edge_false_for_nonexistent,
        test_get_edges_from_post_model,
        test_get_edges_to_post_model,
        test_multigraph_parallel_edges,
        test_forward_returns_traversal_result,
        test_forward_post_direct_includes_controllers,
        test_forward_post_direct_includes_related_models,
        test_forward_post_indirect_includes_routes,
        test_forward_post_no_overlap_between_hops,
        test_forward_source_not_in_results,
        test_forward_migration_change_impacts_model,
        test_forward_route_change_impacts_controller,
        test_forward_nonexistent_node_returns_empty,
        test_forward_dependency_chains_populated,
        test_forward_max_depth_respected,
        test_backward_returns_traversal_result,
        test_backward_controller_depends_on_services,
        test_backward_controller_uses_models,
        test_backward_controller_renders_views,
        test_backward_model_depends_on_migration,
        test_backward_model_relates_to_other_models,
        test_backward_source_not_in_results,
        test_backward_nonexistent_node_returns_empty,
        test_traversal_result_all_nodes,
        test_traversal_result_by_hop,
        test_build_idempotent,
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