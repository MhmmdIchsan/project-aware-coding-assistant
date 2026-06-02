"""
tests/test_schema.py

Unit tests for m2_kg_builder/schema.py.
Verifies:
  - All node types instantiate correctly with defaults
  - Edge instantiates correctly
  - ExtractionResult helpers work (node_map, edges_from, edges_to, summary)
  - Enum values match RESEARCH_CONTEXT.md frozen schema
  - PK format conventions (documented, not enforced by dataclass)
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime, timezone
from m2_kg_builder.schema import (
    NodeType, EdgeType, Confidence, RelType,
    RouteNode, ControllerNode, ModelNode, MigrationNode,
    ServiceNode, ViewNode,
    MethodSignature, RelationshipDef, ColumnDef,
    Edge, ExtractionResult,
)


NOW = datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Enum sanity checks
# ---------------------------------------------------------------------------

def test_node_types_count():
    """Exactly 6 node types — frozen in RESEARCH_CONTEXT.md."""
    assert len(NodeType) == 6

def test_edge_types_count():
    """Exactly 8 distinct edge type values — frozen in RESEARCH_CONTEXT.md.
    (uses and depends_on each appear twice in the schema table but are single enum values)
    """
    assert len(EdgeType) == 8

def test_edge_type_values():
    expected = {
        "dispatches_to", "uses", "depends_on", "renders",
        "defined_by", "relates_to", "extends", "includes",
    }
    assert {e.value for e in EdgeType} == expected

def test_confidence_values():
    assert {c.value for c in Confidence} == {"HIGH", "MEDIUM", "LOW"}

def test_rel_type_values():
    assert RelType.HAS_MANY.value == "hasMany"
    assert RelType.BELONGS_TO.value == "belongsTo"
    assert RelType.BELONGS_TO_MANY.value == "belongsToMany"


# ---------------------------------------------------------------------------
# Node instantiation
# ---------------------------------------------------------------------------

def test_route_node_defaults():
    node = RouteNode(
        node_id="GET:/posts",
        source_file="routes/web.php",
    )
    assert node.node_type == NodeType.ROUTE
    assert node.http_method == ""
    assert node.is_closure is False
    assert node.chunk_id is None
    assert node.is_resolvable is True
    assert node.middleware == []

def test_route_node_full():
    node = RouteNode(
        node_id="GET:/posts",
        source_file="routes/web.php",
        http_method="GET",
        uri="/posts",
        controller_class="App\\Http\\Controllers\\PostController",
        action_method="index",
        middleware=["auth"],
        route_name="posts.index",
        last_parsed_at=NOW,
    )
    assert node.node_id == "GET:/posts"
    assert node.controller_class == "App\\Http\\Controllers\\PostController"
    assert node.route_name == "posts.index"

def test_route_node_closure():
    node = RouteNode(
        node_id="GET:/health",
        source_file="routes/web.php",
        http_method="GET",
        uri="/health",
        is_closure=True,
        is_resolvable=False,
        route_name="health.check",
    )
    assert node.is_closure is True
    assert node.is_resolvable is False
    assert node.controller_class is None

def test_controller_node():
    node = ControllerNode(
        node_id="App\\Http\\Controllers\\PostController",
        source_file="app/Http/Controllers/PostController.php",
        class_name="PostController",
        namespace="App\\Http\\Controllers",
        file_path="app/Http/Controllers/PostController.php",
        methods=[
            MethodSignature(name="index"),
            MethodSignature(name="store", parameters=["Request $request"]),
        ],
        injected_deps=[
            "App\\Services\\PostService",
            "App\\Services\\TagService",
        ],
    )
    assert node.node_type == NodeType.CONTROLLER
    assert len(node.methods) == 2
    assert node.methods[0].name == "index"
    assert len(node.injected_deps) == 2

def test_model_node():
    rel = RelationshipDef(
        method_name="comments",
        rel_type=RelType.HAS_MANY,
        related_model="App\\Models\\Comment",
    )
    node = ModelNode(
        node_id="App\\Models\\Post",
        source_file="app/Models/Post.php",
        class_name="Post",
        namespace="App\\Models",
        file_path="app/Models/Post.php",
        table_name="posts",
        fillable=["title", "body", "user_id"],
        casts={"published_at": "datetime", "is_featured": "boolean"},
        relationships=[rel],
    )
    assert node.node_type == NodeType.MODEL
    assert node.table_name == "posts"
    assert "title" in node.fillable
    assert node.casts["published_at"] == "datetime"
    assert node.relationships[0].rel_type == RelType.HAS_MANY

def test_migration_node():
    col = ColumnDef(name="title", col_type="string")
    node = MigrationNode(
        node_id="2024_01_01_000001_create_posts_table",
        source_file="database/migrations/2024_01_01_000001_create_posts_table.php",
        table_name="posts",
        operation="create",
        columns=[col],
        foreign_keys=["users"],
    )
    assert node.node_type == NodeType.MIGRATION
    assert node.table_name == "posts"
    assert node.columns[0].name == "title"

def test_service_node():
    node = ServiceNode(
        node_id="App\\Services\\PostService",
        source_file="app/Services/PostService.php",
        class_name="PostService",
        namespace="App\\Services",
        file_path="app/Services/PostService.php",
        constructor_deps=["App\\Models\\Post"],
        public_methods=[MethodSignature(name="getAllPaginated")],
    )
    assert node.node_type == NodeType.SERVICE
    assert "App\\Models\\Post" in node.constructor_deps

def test_view_node():
    node = ViewNode(
        node_id="posts.index",
        source_file="resources/views/posts/index.blade.php",
        blade_name="posts.index",
        file_path="resources/views/posts/index.blade.php",
        extends="layouts.app",
        includes=["partials.navbar"],
        variables=["posts"],
    )
    assert node.node_type == NodeType.VIEW
    assert node.extends == "layouts.app"
    assert "partials.navbar" in node.includes


# ---------------------------------------------------------------------------
# Edge
# ---------------------------------------------------------------------------

def test_edge_defaults():
    edge = Edge(
        edge_type=EdgeType.DISPATCHES_TO,
        source_node_id="GET:/posts",
        target_node_id="App\\Http\\Controllers\\PostController",
    )
    assert edge.confidence == Confidence.HIGH
    assert edge.hop_cost == 1
    assert edge.rel_type is None

def test_edge_relates_to():
    edge = Edge(
        edge_type=EdgeType.RELATES_TO,
        source_node_id="App\\Models\\Post",
        target_node_id="App\\Models\\Comment",
        rel_type=RelType.HAS_MANY,
        confidence=Confidence.HIGH,
    )
    assert edge.rel_type == RelType.HAS_MANY
    assert edge.edge_type == EdgeType.RELATES_TO

def test_edge_hop_cost_is_one():
    """GS3: all edges hop_cost = 1, unweighted."""
    edge = Edge(
        edge_type=EdgeType.USES,
        source_node_id="App\\Http\\Controllers\\PostController",
        target_node_id="App\\Models\\Post",
    )
    assert edge.hop_cost == 1


# ---------------------------------------------------------------------------
# ExtractionResult helpers
# ---------------------------------------------------------------------------

def _make_sample_result() -> ExtractionResult:
    route = RouteNode(
        node_id="GET:/posts",
        source_file="routes/web.php",
        http_method="GET",
        uri="/posts",
        controller_class="App\\Http\\Controllers\\PostController",
        action_method="index",
    )
    controller = ControllerNode(
        node_id="App\\Http\\Controllers\\PostController",
        source_file="app/Http/Controllers/PostController.php",
        class_name="PostController",
        namespace="App\\Http\\Controllers",
        file_path="app/Http/Controllers/PostController.php",
    )
    model = ModelNode(
        node_id="App\\Models\\Post",
        source_file="app/Models/Post.php",
        class_name="Post",
        namespace="App\\Models",
        file_path="app/Models/Post.php",
        table_name="posts",
    )
    edge1 = Edge(
        edge_type=EdgeType.DISPATCHES_TO,
        source_node_id="GET:/posts",
        target_node_id="App\\Http\\Controllers\\PostController",
    )
    edge2 = Edge(
        edge_type=EdgeType.USES,
        source_node_id="App\\Http\\Controllers\\PostController",
        target_node_id="App\\Models\\Post",
    )
    return ExtractionResult(
        nodes=[route, controller, model],
        edges=[edge1, edge2],
        unresolved_log=["UNRESOLVED: closure route GET:/health"],
    )

def test_extraction_result_node_map():
    result = _make_sample_result()
    nm = result.node_map()
    assert "GET:/posts" in nm
    assert "App\\Http\\Controllers\\PostController" in nm
    assert nm["App\\Models\\Post"].node_type == NodeType.MODEL

def test_extraction_result_edges_from():
    result = _make_sample_result()
    edges = result.edges_from("GET:/posts")
    assert len(edges) == 1
    assert edges[0].edge_type == EdgeType.DISPATCHES_TO

def test_extraction_result_edges_to():
    result = _make_sample_result()
    edges = result.edges_to("App\\Models\\Post")
    assert len(edges) == 1
    assert edges[0].edge_type == EdgeType.USES

def test_extraction_result_summary():
    result = _make_sample_result()
    summary = result.summary()
    assert "Route" in summary
    assert "Controller" in summary
    assert "Model" in summary
    assert "dispatches_to" in summary
    assert "uses" in summary
    assert "Unresolved: 1" in summary

def test_extraction_result_empty():
    result = ExtractionResult()
    assert result.nodes == []
    assert result.edges == []
    assert result.node_map() == {}
    assert result.edges_from("anything") == []


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        test_node_types_count,
        test_edge_types_count,
        test_edge_type_values,
        test_confidence_values,
        test_rel_type_values,
        test_route_node_defaults,
        test_route_node_full,
        test_route_node_closure,
        test_controller_node,
        test_model_node,
        test_migration_node,
        test_service_node,
        test_view_node,
        test_edge_defaults,
        test_edge_relates_to,
        test_edge_hop_cost_is_one,
        test_extraction_result_node_map,
        test_extraction_result_edges_from,
        test_extraction_result_edges_to,
        test_extraction_result_summary,
        test_extraction_result_empty,
    ]

    passed = 0
    failed = 0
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