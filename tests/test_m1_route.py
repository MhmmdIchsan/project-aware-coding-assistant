"""
tests/test_m1_route.py

Tests for m1_parser/extractors/route_extractor.py
Verifies extraction from tests/fixtures/routes/web.php
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from m1_parser.extractors.route_extractor import extract_routes
from m2_kg_builder.schema import EdgeType, NodeType, Confidence

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "routes", "web.php")

# Run once, reuse across tests
_result = None

def _get_result():
    global _result
    if _result is None:
        _result = extract_routes(FIXTURE)
    return _result


def _nodes():
    return _get_result().nodes

def _edges():
    return _get_result().edges

def _unresolved():
    return _get_result().unresolved_log

def _node(pk: str):
    nm = _get_result().node_map()
    return nm.get(pk)


# ---------------------------------------------------------------------------
# Count checks
# ---------------------------------------------------------------------------

def test_total_route_nodes():
    """16 routes total: 7 posts + 3 comments + 2 profile + 2 admin + 1 invokable + 1 closure."""
    assert len(_nodes()) == 16

def test_total_dispatches_to_edges():
    """15 edges — closure has no dispatches_to (invokable does have one)."""
    assert len(_edges()) == 15

def test_all_nodes_are_route_type():
    for n in _nodes():
        assert n.node_type == NodeType.ROUTE

def test_all_edges_are_dispatches_to():
    for e in _edges():
        assert e.edge_type == EdgeType.DISPATCHES_TO

def test_all_edges_confidence_high():
    for e in _edges():
        assert e.confidence == Confidence.HIGH

def test_all_edges_hop_cost_one():
    for e in _edges():
        assert e.hop_cost == 1


# ---------------------------------------------------------------------------
# Basic route extraction
# ---------------------------------------------------------------------------

def test_posts_index_route():
    n = _node("GET:/posts")
    assert n is not None
    assert n.http_method == "GET"
    assert n.uri == "/posts"
    assert n.controller_class == "App\\Http\\Controllers\\PostController"
    assert n.action_method == "index"
    assert n.route_name == "posts.index"
    assert n.is_closure is False
    assert n.is_resolvable is True

def test_posts_store_route():
    n = _node("POST:/posts")
    assert n is not None
    assert n.http_method == "POST"
    assert n.controller_class == "App\\Http\\Controllers\\PostController"
    assert n.action_method == "store"
    assert n.route_name == "posts.store"

def test_posts_update_put():
    n = _node("PUT:/posts/{post}")
    assert n is not None
    assert n.http_method == "PUT"
    assert n.action_method == "update"

def test_posts_destroy_delete():
    n = _node("DELETE:/posts/{post}")
    assert n is not None
    assert n.action_method == "destroy"


# ---------------------------------------------------------------------------
# Nested resource routes (CommentController)
# ---------------------------------------------------------------------------

def test_comments_index_route():
    n = _node("GET:/posts/{post}/comments")
    assert n is not None
    assert n.controller_class == "App\\Http\\Controllers\\CommentController"
    assert n.action_method == "index"
    assert n.route_name == "comments.index"

def test_comments_destroy_route():
    n = _node("DELETE:/posts/{post}/comments/{comment}")
    assert n is not None
    assert n.controller_class == "App\\Http\\Controllers\\CommentController"
    assert n.action_method == "destroy"


# ---------------------------------------------------------------------------
# Middleware extraction
# ---------------------------------------------------------------------------

def test_profile_show_middleware():
    n = _node("GET:/profile")
    assert n is not None
    assert "auth" in n.middleware

def test_profile_update_multiple_middleware():
    n = _node("PUT:/profile")
    assert n is not None
    assert "auth" in n.middleware
    assert "verified" in n.middleware

def test_basic_routes_have_no_middleware():
    n = _node("GET:/posts")
    assert n is not None
    assert n.middleware == []


# ---------------------------------------------------------------------------
# Route groups (prefix + middleware inheritance)
# ---------------------------------------------------------------------------

def test_admin_dashboard_prefix():
    n = _node("GET:/admin/dashboard")
    assert n is not None
    assert n.uri == "/admin/dashboard"
    assert n.controller_class == "App\\Http\\Controllers\\Admin\\DashboardController"
    assert n.action_method == "index"
    assert n.route_name == "admin.dashboard"

def test_admin_users_prefix():
    n = _node("GET:/admin/users")
    assert n is not None
    assert n.uri == "/admin/users"
    assert n.action_method == "users"
    assert n.route_name == "admin.users"

def test_admin_routes_inherit_group_middleware():
    dashboard = _node("GET:/admin/dashboard")
    users = _node("GET:/admin/users")
    assert dashboard is not None and users is not None
    assert "auth" in dashboard.middleware
    assert "admin" in dashboard.middleware
    assert "auth" in users.middleware
    assert "admin" in users.middleware


# ---------------------------------------------------------------------------
# Closure route (UNRESOLVED)
# ---------------------------------------------------------------------------

def test_closure_route_node_exists():
    n = _node("GET:/health")
    assert n is not None

def test_closure_route_is_closure_flag():
    n = _node("GET:/health")
    assert n.is_closure is True

def test_closure_route_is_not_resolvable():
    n = _node("GET:/health")
    assert n.is_resolvable is False

def test_closure_route_no_controller():
    n = _node("GET:/health")
    assert n.controller_class is None
    assert n.action_method is None

def test_closure_route_name_still_extracted():
    n = _node("GET:/health")
    assert n.route_name == "health.check"

def test_closure_route_no_dispatches_to_edge():
    edge_sources = {e.source_node_id for e in _edges()}
    assert "GET:/health" not in edge_sources

def test_unresolved_log_has_closure_entry():
    assert len(_unresolved()) == 1
    assert "closure-route" in _unresolved()[0]
    assert "GET" in _unresolved()[0]
    assert "/health" in _unresolved()[0]


# ---------------------------------------------------------------------------
# Edge → target FQCN resolution
# ---------------------------------------------------------------------------

def test_dispatches_to_edge_post_controller():
    edges_from_posts_index = [
        e for e in _edges() if e.source_node_id == "GET:/posts"
    ]
    assert len(edges_from_posts_index) == 1
    assert edges_from_posts_index[0].target_node_id == \
        "App\\Http\\Controllers\\PostController"

def test_dispatches_to_edge_admin_dashboard():
    edges_from_admin = [
        e for e in _edges() if e.source_node_id == "GET:/admin/dashboard"
    ]
    assert len(edges_from_admin) == 1
    assert edges_from_admin[0].target_node_id == \
        "App\\Http\\Controllers\\Admin\\DashboardController"

def test_each_resolvable_route_has_exactly_one_edge():
    """Every non-closure route must have exactly one dispatches_to edge."""
    for n in _nodes():
        if n.is_closure:
            continue
        outgoing = [e for e in _edges() if e.source_node_id == n.node_id]
        assert len(outgoing) == 1, f"Expected 1 edge for {n.node_id}, got {len(outgoing)}"

def test_source_file_set():
    for n in _nodes():
        assert n.source_file != ""
        assert "web.php" in n.source_file

def test_last_parsed_at_set():
    for n in _nodes():
        assert n.last_parsed_at is not None


# ---------------------------------------------------------------------------
# Invokable controller route
# ---------------------------------------------------------------------------

def test_invokable_route_extracted():
    n = _node("GET:/about")
    assert n is not None
    assert n.controller_class == "App\\Http\\Controllers\\UserController"
    assert n.action_method == "__invoke"
    assert n.is_closure is False
    assert n.is_resolvable is True

def test_invokable_route_has_dispatches_to_edge():
    edges = [e for e in _edges() if e.source_node_id == "GET:/about"]
    assert len(edges) == 1
    assert edges[0].target_node_id == "App\\Http\\Controllers\\UserController"

# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        test_total_route_nodes,
        test_total_dispatches_to_edges,
        test_all_nodes_are_route_type,
        test_all_edges_are_dispatches_to,
        test_all_edges_confidence_high,
        test_all_edges_hop_cost_one,
        test_posts_index_route,
        test_posts_store_route,
        test_posts_update_put,
        test_posts_destroy_delete,
        test_comments_index_route,
        test_comments_destroy_route,
        test_profile_show_middleware,
        test_profile_update_multiple_middleware,
        test_basic_routes_have_no_middleware,
        test_admin_dashboard_prefix,
        test_admin_users_prefix,
        test_admin_routes_inherit_group_middleware,
        test_closure_route_node_exists,
        test_closure_route_is_closure_flag,
        test_closure_route_is_not_resolvable,
        test_closure_route_no_controller,
        test_closure_route_name_still_extracted,
        test_closure_route_no_dispatches_to_edge,
        test_unresolved_log_has_closure_entry,
        test_dispatches_to_edge_post_controller,
        test_dispatches_to_edge_admin_dashboard,
        test_each_resolvable_route_has_exactly_one_edge,
        test_source_file_set,
        test_last_parsed_at_set,
        test_invokable_route_extracted,
        test_invokable_route_has_dispatches_to_edge,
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