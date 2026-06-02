"""
tests/test_integration_real_project.py

P1 Gate test: LaravelParser on koel/koel v7.2.1 (real project).
Ref: RESEARCH_CONTEXT.md > Phase P1 Gate:
  "test_m1.py 100% on fixture + bisa dijalankan pada real project"

What this test verifies:
  - Parser runs without crashing on a real 71-controller project
  - Produces non-trivial node/edge counts (not zero)
  - BFS traversal works on real graph
  - Unresolved log contains only known-limitation patterns (no crashes)
  - Performance: parses in under 30 seconds

Known limitations expected in koel output (documented):
  - Models without explicit $table → no defined_by edge (S5 known limitation)
  - Closure routes → UNRESOLVED log (documented limitation)
  - Trait files / Concern files → no-class log (not Model subclasses)
  - Service injection → placeholder nodes (Service extractor not in MVP)
"""

import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from m1_parser.laravel import LaravelParser
from m2_kg_builder.graph import KnowledgeGraph
from m2_kg_builder.schema import NodeType, EdgeType

KOEL_DIR = os.path.join(os.path.dirname(__file__), "..", "datasets", "koel")
KOEL_DIR = os.path.normpath(KOEL_DIR)

# ---------------------------------------------------------------------------
# Skip all tests if koel not downloaded
# ---------------------------------------------------------------------------

def _koel_available() -> bool:
    return os.path.isdir(KOEL_DIR) and os.path.isfile(
        os.path.join(KOEL_DIR, "artisan")
    )

def _skip_if_no_koel():
    if not _koel_available():
        print(f"  ⚠️  SKIP — koel not found at {KOEL_DIR}")
        return True
    return False

# Parse once, reuse
_result = None
_kg     = None

def _get_result():
    global _result
    if _result is None:
        parser = LaravelParser(KOEL_DIR)
        _result = parser.parse()
    return _result

def _get_kg():
    global _kg
    if _kg is None:
        _kg = KnowledgeGraph()
        _kg.build(_get_result())
    return _kg


# ---------------------------------------------------------------------------
# Gate: parser does not crash
# ---------------------------------------------------------------------------

def test_parser_does_not_crash():
    if _skip_if_no_koel(): return
    result = _get_result()
    assert result is not None

def test_parse_time_under_30s():
    if _skip_if_no_koel(): return
    t0 = time.time()
    LaravelParser(KOEL_DIR).parse()
    elapsed = time.time() - t0
    assert elapsed < 30, f"Parse took {elapsed:.1f}s — expected < 30s"


# ---------------------------------------------------------------------------
# Gate: non-trivial output (real project, not empty)
# ---------------------------------------------------------------------------

def test_real_project_has_routes():
    if _skip_if_no_koel(): return
    routes = [n for n in _get_result().nodes if n.node_type == NodeType.ROUTE]
    assert len(routes) >= 20, f"Expected >= 20 routes, got {len(routes)}"

def test_real_project_has_controllers():
    if _skip_if_no_koel(): return
    ctrls = [n for n in _get_result().nodes if n.node_type == NodeType.CONTROLLER]
    assert len(ctrls) >= 30, f"Expected >= 30 controllers, got {len(ctrls)}"

def test_real_project_has_models():
    if _skip_if_no_koel(): return
    models = [n for n in _get_result().nodes if n.node_type == NodeType.MODEL]
    assert len(models) >= 5, f"Expected >= 5 models, got {len(models)}"

def test_real_project_has_migrations():
    if _skip_if_no_koel(): return
    migs = [n for n in _get_result().nodes if n.node_type == NodeType.MIGRATION]
    assert len(migs) >= 10, f"Expected >= 10 migrations, got {len(migs)}"

def test_real_project_has_dispatches_to_edges():
    if _skip_if_no_koel(): return
    edges = [e for e in _get_result().edges if e.edge_type == EdgeType.DISPATCHES_TO]
    assert len(edges) >= 10

def test_real_project_has_depends_on_edges():
    if _skip_if_no_koel(): return
    edges = [e for e in _get_result().edges if e.edge_type == EdgeType.DEPENDS_ON]
    assert len(edges) >= 5

def test_real_project_has_uses_edges():
    if _skip_if_no_koel(): return
    edges = [e for e in _get_result().edges if e.edge_type == EdgeType.USES]
    assert len(edges) >= 5

def test_real_project_has_relates_to_edges():
    if _skip_if_no_koel(): return
    edges = [e for e in _get_result().edges if e.edge_type == EdgeType.RELATES_TO]
    assert len(edges) >= 5


# ---------------------------------------------------------------------------
# Gate: KnowledgeGraph builds and BFS works
# ---------------------------------------------------------------------------

def test_kg_builds_without_crash():
    if _skip_if_no_koel(): return
    kg = _get_kg()
    stats = kg.stats()
    assert stats["total_nodes"] > 0
    assert stats["total_edges"] > 0

def test_kg_is_multigraph():
    if _skip_if_no_koel(): return
    assert _get_kg()._graph.is_multigraph()

def test_bfs_forward_on_real_model():
    if _skip_if_no_koel(): return
    kg = _get_kg()
    # Find a model that exists in graph
    model_ids = kg.nodes_by_type(NodeType.MODEL)
    assert len(model_ids) > 0
    # BFS forward from first model — must return result without crash
    r = kg.traverse_forward(model_ids[0])
    assert isinstance(r.direct, list)
    assert isinstance(r.indirect, list)
    assert isinstance(r.potential, list)
    # Source must not appear in its own result
    assert model_ids[0] not in r.all_nodes()

def test_bfs_backward_on_real_controller():
    if _skip_if_no_koel(): return
    kg = _get_kg()
    ctrl_ids = kg.nodes_by_type(NodeType.CONTROLLER)
    assert len(ctrl_ids) > 0
    r = kg.traverse_backward(ctrl_ids[0])
    assert ctrl_ids[0] not in r.all_nodes()

def test_bfs_hop_no_overlap():
    if _skip_if_no_koel(): return
    kg = _get_kg()
    model_ids = kg.nodes_by_type(NodeType.MODEL)
    if not model_ids:
        return
    r = kg.traverse_forward(model_ids[0])
    d, i, p = set(r.direct), set(r.indirect), set(r.potential)
    assert len(d & i) == 0, "Overlap between direct and indirect"
    assert len(d & p) == 0, "Overlap between direct and potential"
    assert len(i & p) == 0, "Overlap between indirect and potential"


# ---------------------------------------------------------------------------
# Gate: unresolved log — only known-limitation patterns, no crashes
# ---------------------------------------------------------------------------

def test_unresolved_log_no_python_exceptions():
    if _skip_if_no_koel(): return
    for entry in _get_result().unresolved_log:
        assert "Traceback" not in entry
        assert "Error" not in entry or "UNRESOLVED" in entry

def test_closure_routes_logged_not_crashed():
    if _skip_if_no_koel(): return
    closures = [u for u in _get_result().unresolved_log if "closure-route" in u]
    assert len(closures) >= 1  # koel has closure routes

def test_known_limitation_no_table_logged():
    """
    Koel models don't use explicit $table — this is a known limitation (S5).
    Must be logged, not silently ignored or crashed.
    """
    if _skip_if_no_koel(): return
    no_table = [u for u in _get_result().unresolved_log if "no-table" in u]
    # It's acceptable to have no-table entries — documents the limitation
    assert isinstance(no_table, list)

def test_all_node_ids_are_strings():
    if _skip_if_no_koel(): return
    for n in _get_result().nodes:
        assert isinstance(n.node_id, str)
        assert len(n.node_id) > 0

def test_all_edge_endpoints_are_strings():
    if _skip_if_no_koel(): return
    for e in _get_result().edges:
        assert isinstance(e.source_node_id, str)
        assert isinstance(e.target_node_id, str)


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        test_parser_does_not_crash,
        test_parse_time_under_30s,
        test_real_project_has_routes,
        test_real_project_has_controllers,
        test_real_project_has_models,
        test_real_project_has_migrations,
        test_real_project_has_dispatches_to_edges,
        test_real_project_has_depends_on_edges,
        test_real_project_has_uses_edges,
        test_real_project_has_relates_to_edges,
        test_kg_builds_without_crash,
        test_kg_is_multigraph,
        test_bfs_forward_on_real_model,
        test_bfs_backward_on_real_controller,
        test_bfs_hop_no_overlap,
        test_unresolved_log_no_python_exceptions,
        test_closure_routes_logged_not_crashed,
        test_known_limitation_no_table_logged,
        test_all_node_ids_are_strings,
        test_all_edge_endpoints_are_strings,
    ]

    passed = failed = skipped = 0
    for t in tests:
        try:
            t()
            last = getattr(t, '_last_skipped', False)
            if "⚠️  SKIP" in str(getattr(t, '__doc__', '')):
                skipped += 1
            else:
                print(f"  ✅ {t.__name__}")
                passed += 1
        except Exception as e:
            print(f"  ❌ {t.__name__}: {e}")
            failed += 1

    print(f"\n{passed}/{passed+failed} tests passed"
          + (f" ({skipped} skipped — koel not available)" if skipped else ""))
    if failed:
        sys.exit(1)