"""
tests/test_m1_resolvers.py

Tests for m1_parser/resolvers.py
Covers: migration parsing, defined_by edges, view index,
        view node stubs, dispatches_to validation, reverse relates_to,
        and full end-to-end resolve() pass.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from m1_parser.extractors.route_extractor import extract_routes
from m1_parser.extractors.model_extractor import extract_models_from_dir
from m1_parser.extractors.controller_extractor import extract_controllers_from_dir
from m1_parser.resolvers import (
    build_migration_index,
    build_defined_by_edges,
    build_view_index,
    build_view_nodes,
    build_reverse_relates_to_edges,
    validate_dispatches_to_edges,
    resolve,
)
from m2_kg_builder.schema import (
    Edge, EdgeType, Confidence, RelType, ExtractionResult, NodeType,
)

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
MIGRATIONS_DIR = os.path.join(FIXTURES, "database", "migrations")
VIEWS_DIR      = os.path.join(FIXTURES, "resources", "views")

# ---------------------------------------------------------------------------
# Shared resolved result (built once)
# ---------------------------------------------------------------------------

_resolved = None

def _get_resolved() -> ExtractionResult:
    global _resolved
    if _resolved is None:
        routes  = extract_routes(os.path.join(FIXTURES, "routes", "web.php"))
        models  = extract_models_from_dir(os.path.join(FIXTURES, "app", "Models"))
        ctrls   = extract_controllers_from_dir(
            os.path.join(FIXTURES, "app", "Http", "Controllers")
        )
        merged = ExtractionResult(
            nodes  = routes.nodes + models.nodes + ctrls.nodes,
            edges  = routes.edges + models.edges + ctrls.edges,
            unresolved_log = (
                routes.unresolved_log + models.unresolved_log + ctrls.unresolved_log
            ),
        )
        _resolved = resolve(merged, FIXTURES)
    return _resolved


# ---------------------------------------------------------------------------
# R1 — Migration index
# ---------------------------------------------------------------------------

def test_migration_index_count():
    """5 Schema::create calls: users, posts, comments, tags, post_tag."""
    nodes, index = build_migration_index(MIGRATIONS_DIR)
    assert len(nodes) == 5

def test_migration_index_tables():
    _, index = build_migration_index(MIGRATIONS_DIR)
    assert "users"    in index
    assert "posts"    in index
    assert "comments" in index
    assert "tags"     in index
    assert "post_tag" in index

def test_migration_node_table_name():
    nodes, _ = build_migration_index(MIGRATIONS_DIR)
    posts_mig = next(n for n in nodes if n.table_name == "posts")
    assert posts_mig.table_name == "posts"
    assert posts_mig.node_type == NodeType.MIGRATION

def test_migration_node_pk_format():
    """PK = filename without .php."""
    nodes, _ = build_migration_index(MIGRATIONS_DIR)
    for n in nodes:
        assert not n.node_id.endswith(".php")
        assert "_create_" in n.node_id or "_table" in n.node_id

def test_migration_users_columns():
    nodes, _ = build_migration_index(MIGRATIONS_DIR)
    users_mig = next(n for n in nodes if n.table_name == "users")
    col_names = [c.name for c in users_mig.columns]
    assert "name"  in col_names
    assert "email" in col_names

def test_migration_posts_foreign_key():
    nodes, _ = build_migration_index(MIGRATIONS_DIR)
    posts_mig = next(n for n in nodes if n.table_name == "posts")
    assert len(posts_mig.foreign_keys) >= 1

def test_migration_is_resolvable():
    nodes, _ = build_migration_index(MIGRATIONS_DIR)
    for n in nodes:
        assert n.is_resolvable is True

def test_migration_last_parsed_at():
    nodes, _ = build_migration_index(MIGRATIONS_DIR)
    for n in nodes:
        assert n.last_parsed_at is not None


# ---------------------------------------------------------------------------
# R2 — defined_by edges
# ---------------------------------------------------------------------------

def test_defined_by_edges_in_resolved():
    edges = [e for e in _get_resolved().edges if e.edge_type == EdgeType.DEFINED_BY]
    assert len(edges) == 4   # Post, Comment, User, Tag

def test_defined_by_post_to_migration():
    edges = [e for e in _get_resolved().edges if e.edge_type == EdgeType.DEFINED_BY]
    post_edge = next(
        (e for e in edges if e.source_node_id == "App\\Models\\Post"), None
    )
    assert post_edge is not None
    assert "posts" in post_edge.target_node_id

def test_defined_by_all_models_covered():
    edges = [e for e in _get_resolved().edges if e.edge_type == EdgeType.DEFINED_BY]
    sources = {e.source_node_id for e in edges}
    assert "App\\Models\\Post"    in sources
    assert "App\\Models\\Comment" in sources
    assert "App\\Models\\User"    in sources
    assert "App\\Models\\Tag"     in sources

def test_defined_by_confidence_high():
    for e in _get_resolved().edges:
        if e.edge_type == EdgeType.DEFINED_BY:
            assert e.confidence == Confidence.HIGH

def test_defined_by_hop_cost_one():
    for e in _get_resolved().edges:
        if e.edge_type == EdgeType.DEFINED_BY:
            assert e.hop_cost == 1

def test_defined_by_target_is_migration_node():
    """All defined_by targets must resolve to actual migration node_ids."""
    resolved = _get_resolved()
    migration_ids = {
        n.node_id for n in resolved.nodes if n.node_type == NodeType.MIGRATION
    }
    for e in resolved.edges:
        if e.edge_type == EdgeType.DEFINED_BY:
            assert e.target_node_id in migration_ids, \
                f"{e.target_node_id} not in migration nodes"


# ---------------------------------------------------------------------------
# R3 — dispatches_to validation
# ---------------------------------------------------------------------------

def test_dispatches_to_all_valid_in_resolved():
    """All dispatches_to targets must exist as controller nodes."""
    resolved = _get_resolved()
    ctrl_ids = {
        n.node_id for n in resolved.nodes if n.node_type == NodeType.CONTROLLER
    }
    for e in resolved.edges:
        if e.edge_type == EdgeType.DISPATCHES_TO:
            assert e.target_node_id in ctrl_ids, \
                f"dispatches_to target {e.target_node_id} not in controllers"

def test_dispatches_to_invalid_edge_removed():
    """An edge pointing to a non-existent controller must be dropped."""
    fake_edge = Edge(
        edge_type=EdgeType.DISPATCHES_TO,
        source_node_id="GET:/fake",
        target_node_id="App\\Http\\Controllers\\NonExistentController",
    )
    unresolved: list[str] = []
    valid = validate_dispatches_to_edges([fake_edge], node_map={}, unresolved=unresolved)
    assert len(valid) == 0
    assert len(unresolved) == 1
    assert "NonExistentController" in unresolved[0]


# ---------------------------------------------------------------------------
# R4 — View index + ViewNode stubs
# ---------------------------------------------------------------------------

def test_view_index_empty_when_dir_missing():
    """No resources/views/ in fixtures → empty index, not an error."""
    index = build_view_index(VIEWS_DIR)
    assert isinstance(index, dict)

def test_view_nodes_created_for_all_rendered_views():
    """7 unique view names rendered by controllers → 7 ViewNode stubs."""
    resolved = _get_resolved()
    view_nodes = [n for n in resolved.nodes if n.node_type == NodeType.VIEW]
    assert len(view_nodes) == 7

def test_view_nodes_are_unresolvable_without_blade_files():
    """Since fixtures has no .blade.php files, all view stubs are is_resolvable=False."""
    resolved = _get_resolved()
    view_nodes = [n for n in resolved.nodes if n.node_type == NodeType.VIEW]
    for n in view_nodes:
        assert n.is_resolvable is False

def test_view_node_ids_match_dot_notation():
    resolved = _get_resolved()
    view_ids = {n.node_id for n in resolved.nodes if n.node_type == NodeType.VIEW}
    assert "posts.index"      in view_ids
    assert "posts.show"       in view_ids
    assert "posts.create"     in view_ids
    assert "posts.edit"       in view_ids
    assert "profile.show"     in view_ids
    assert "admin.dashboard"  in view_ids
    assert "admin.users"      in view_ids

def test_view_missing_logged_in_unresolved():
    resolved = _get_resolved()
    view_unresolve = [
        u for u in resolved.unresolved_log if "view-file-missing" in u
    ]
    assert len(view_unresolve) == 7

def test_view_node_blade_name_equals_node_id():
    resolved = _get_resolved()
    for n in resolved.nodes:
        if n.node_type == NodeType.VIEW:
            assert n.blade_name == n.node_id


# ---------------------------------------------------------------------------
# R6 — Reverse relates_to edges
# ---------------------------------------------------------------------------

def test_reverse_relates_to_one_way():
    """Simulate one-way relationship → reverse edge generated."""
    one_way = [Edge(
        edge_type=EdgeType.RELATES_TO,
        source_node_id="App\\Models\\Post",
        target_node_id="App\\Models\\Comment",
        rel_type=RelType.HAS_MANY,
        confidence=Confidence.HIGH,
    )]
    reverse = build_reverse_relates_to_edges(one_way)
    assert len(reverse) == 1
    assert reverse[0].source_node_id == "App\\Models\\Comment"
    assert reverse[0].target_node_id == "App\\Models\\Post"
    assert reverse[0].rel_type == RelType.BELONGS_TO
    assert reverse[0].confidence == Confidence.MEDIUM

def test_reverse_not_duplicated_when_both_sides_declared():
    """Fixtures declare all relationships on both sides → 0 reverse added."""
    routes  = extract_routes(os.path.join(FIXTURES, "routes", "web.php"))
    models  = extract_models_from_dir(os.path.join(FIXTURES, "app", "Models"))
    ctrls   = extract_controllers_from_dir(
        os.path.join(FIXTURES, "app", "Http", "Controllers")
    )
    merged = ExtractionResult(
        nodes=routes.nodes + models.nodes + ctrls.nodes,
        edges=routes.edges + models.edges + ctrls.edges,
    )
    forward = [e for e in merged.edges if e.edge_type == EdgeType.RELATES_TO]
    reverse = build_reverse_relates_to_edges(forward)
    assert len(reverse) == 0

def test_reverse_belongs_to_many_is_symmetric():
    """belongsToMany reverse should also be belongsToMany."""
    one_way = [Edge(
        edge_type=EdgeType.RELATES_TO,
        source_node_id="App\\Models\\Post",
        target_node_id="App\\Models\\Tag",
        rel_type=RelType.BELONGS_TO_MANY,
        confidence=Confidence.HIGH,
    )]
    reverse = build_reverse_relates_to_edges(one_way)
    assert len(reverse) == 1
    assert reverse[0].rel_type == RelType.BELONGS_TO_MANY


# ---------------------------------------------------------------------------
# Full resolve() — node and edge totals
# ---------------------------------------------------------------------------

def test_resolved_total_nodes():
    """16 routes + 4 models + 4 controllers + 5 migrations + 7 views = 36."""
    assert len(_get_resolved().nodes) == 36

def test_resolved_node_type_counts():
    resolved = _get_resolved()
    counts = {}
    for n in resolved.nodes:
        counts[n.node_type] = counts.get(n.node_type, 0) + 1
    assert counts[NodeType.ROUTE]      == 16
    assert counts[NodeType.MODEL]      == 4
    assert counts[NodeType.CONTROLLER] == 4
    assert counts[NodeType.MIGRATION]  == 5
    assert counts[NodeType.VIEW]       == 7

def test_resolved_total_edges():
    """15 dispatches_to + 3 depends_on + 6 uses + 7 renders + 8 relates_to + 4 defined_by = 43."""
    assert len(_get_resolved().edges) == 43

def test_resolved_edge_type_counts():
    resolved = _get_resolved()
    counts = {}
    for e in resolved.edges:
        counts[e.edge_type] = counts.get(e.edge_type, 0) + 1
    assert counts[EdgeType.DISPATCHES_TO] == 15
    assert counts[EdgeType.DEPENDS_ON]    == 3
    assert counts[EdgeType.USES]          == 6
    assert counts[EdgeType.RENDERS]       == 7
    assert counts[EdgeType.RELATES_TO]    == 8
    assert counts[EdgeType.DEFINED_BY]    == 4

def test_resolved_closure_still_in_unresolved():
    unresolved = _get_resolved().unresolved_log
    closure_entries = [u for u in unresolved if "closure-route" in u]
    assert len(closure_entries) == 1


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        test_migration_index_count,
        test_migration_index_tables,
        test_migration_node_table_name,
        test_migration_node_pk_format,
        test_migration_users_columns,
        test_migration_posts_foreign_key,
        test_migration_is_resolvable,
        test_migration_last_parsed_at,
        test_defined_by_edges_in_resolved,
        test_defined_by_post_to_migration,
        test_defined_by_all_models_covered,
        test_defined_by_confidence_high,
        test_defined_by_hop_cost_one,
        test_defined_by_target_is_migration_node,
        test_dispatches_to_all_valid_in_resolved,
        test_dispatches_to_invalid_edge_removed,
        test_view_index_empty_when_dir_missing,
        test_view_nodes_created_for_all_rendered_views,
        test_view_nodes_are_unresolvable_without_blade_files,
        test_view_node_ids_match_dot_notation,
        test_view_missing_logged_in_unresolved,
        test_view_node_blade_name_equals_node_id,
        test_reverse_relates_to_one_way,
        test_reverse_not_duplicated_when_both_sides_declared,
        test_reverse_belongs_to_many_is_symmetric,
        test_resolved_total_nodes,
        test_resolved_node_type_counts,
        test_resolved_total_edges,
        test_resolved_edge_type_counts,
        test_resolved_closure_still_in_unresolved,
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