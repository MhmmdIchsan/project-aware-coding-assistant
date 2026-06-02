"""
tests/test_m1_controller.py

Tests for m1_parser/extractors/controller_extractor.py
Verifies extraction from tests/fixtures/app/Http/Controllers/
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from m1_parser.extractors.controller_extractor import (
    extract_controller, extract_controllers_from_dir
)
from m2_kg_builder.schema import EdgeType, NodeType, Confidence

FIXTURES_DIR   = os.path.join(os.path.dirname(__file__), "fixtures")
CTRL_DIR       = os.path.join(FIXTURES_DIR, "app", "Http", "Controllers")
POST_CTRL      = os.path.join(CTRL_DIR, "PostController.php")
COMMENT_CTRL   = os.path.join(CTRL_DIR, "CommentController.php")
USER_CTRL      = os.path.join(CTRL_DIR, "UserController.php")
DASHBOARD_CTRL = os.path.join(CTRL_DIR, "DashboardController.php")

_post = _comment = _user = _dashboard = _all = None

def _get_post():
    global _post
    if _post is None: _post = extract_controller(POST_CTRL)
    return _post

def _get_comment():
    global _comment
    if _comment is None: _comment = extract_controller(COMMENT_CTRL)
    return _comment

def _get_user():
    global _user
    if _user is None: _user = extract_controller(USER_CTRL)
    return _user

def _get_dashboard():
    global _dashboard
    if _dashboard is None: _dashboard = extract_controller(DASHBOARD_CTRL)
    return _dashboard

def _get_all():
    global _all
    if _all is None: _all = extract_controllers_from_dir(CTRL_DIR)
    return _all


# ---------------------------------------------------------------------------
# PostController — node fields
# ---------------------------------------------------------------------------

def test_post_ctrl_node_type():
    assert _get_post().nodes[0].node_type == NodeType.CONTROLLER

def test_post_ctrl_fqcn():
    assert _get_post().nodes[0].node_id == "App\\Http\\Controllers\\PostController"

def test_post_ctrl_class_name():
    assert _get_post().nodes[0].class_name == "PostController"

def test_post_ctrl_namespace():
    assert _get_post().nodes[0].namespace == "App\\Http\\Controllers"

def test_post_ctrl_source_file_set():
    assert "PostController.php" in _get_post().nodes[0].source_file

def test_post_ctrl_last_parsed_at():
    assert _get_post().nodes[0].last_parsed_at is not None

def test_post_ctrl_is_resolvable():
    assert _get_post().nodes[0].is_resolvable is True


# ---------------------------------------------------------------------------
# PostController — methods
# ---------------------------------------------------------------------------

def test_post_ctrl_method_count():
    """7 public methods: index, create, store, show, edit, update, destroy."""
    node = _get_post().nodes[0]
    assert len(node.methods) == 7

def test_post_ctrl_method_names():
    node = _get_post().nodes[0]
    names = {m.name for m in node.methods}
    assert names == {"index", "create", "store", "show", "edit", "update", "destroy"}

def test_post_ctrl_construct_not_in_methods():
    node = _get_post().nodes[0]
    names = [m.name for m in node.methods]
    assert "__construct" not in names


# ---------------------------------------------------------------------------
# PostController — constructor deps
# ---------------------------------------------------------------------------

def test_post_ctrl_injected_deps():
    node = _get_post().nodes[0]
    assert "App\\Services\\PostService" in node.injected_deps
    assert "App\\Services\\TagService" in node.injected_deps
    assert len(node.injected_deps) == 2

def test_post_ctrl_depends_on_edges():
    edges = [e for e in _get_post().edges if e.edge_type == EdgeType.DEPENDS_ON]
    targets = {e.target_node_id for e in edges}
    assert "App\\Services\\PostService" in targets
    assert "App\\Services\\TagService" in targets
    assert len(edges) == 2

def test_post_ctrl_depends_on_confidence():
    for e in _get_post().edges:
        if e.edge_type == EdgeType.DEPENDS_ON:
            assert e.confidence == Confidence.HIGH
            assert e.hop_cost == 1


# ---------------------------------------------------------------------------
# PostController — model usage
# ---------------------------------------------------------------------------

def test_post_ctrl_uses_post_model():
    edges = [e for e in _get_post().edges if e.edge_type == EdgeType.USES]
    targets = {e.target_node_id for e in edges}
    assert "App\\Models\\Post" in targets

def test_post_ctrl_uses_tag_model():
    edges = [e for e in _get_post().edges if e.edge_type == EdgeType.USES]
    targets = {e.target_node_id for e in edges}
    assert "App\\Models\\Tag" in targets

def test_post_ctrl_uses_edge_count():
    edges = [e for e in _get_post().edges if e.edge_type == EdgeType.USES]
    assert len(edges) == 2


# ---------------------------------------------------------------------------
# PostController — view renders
# ---------------------------------------------------------------------------

def test_post_ctrl_renders_posts_index():
    edges = [e for e in _get_post().edges if e.edge_type == EdgeType.RENDERS]
    targets = {e.target_node_id for e in edges}
    assert "posts.index" in targets

def test_post_ctrl_renders_posts_show():
    edges = [e for e in _get_post().edges if e.edge_type == EdgeType.RENDERS]
    targets = {e.target_node_id for e in edges}
    assert "posts.show" in targets

def test_post_ctrl_renders_posts_create():
    edges = [e for e in _get_post().edges if e.edge_type == EdgeType.RENDERS]
    targets = {e.target_node_id for e in edges}
    assert "posts.create" in targets

def test_post_ctrl_renders_posts_edit():
    edges = [e for e in _get_post().edges if e.edge_type == EdgeType.RENDERS]
    targets = {e.target_node_id for e in edges}
    assert "posts.edit" in targets

def test_post_ctrl_renders_count():
    """index, create, show, edit → 4 render edges (store/update redirect, destroy redirect)."""
    edges = [e for e in _get_post().edges if e.edge_type == EdgeType.RENDERS]
    assert len(edges) == 4

def test_post_ctrl_total_edges():
    """2 depends_on + 2 uses + 4 renders = 8."""
    assert len(_get_post().edges) == 8

def test_post_ctrl_no_unresolved():
    assert _get_post().unresolved_log == []


# ---------------------------------------------------------------------------
# CommentController
# ---------------------------------------------------------------------------

def test_comment_ctrl_fqcn():
    assert _get_comment().nodes[0].node_id == "App\\Http\\Controllers\\CommentController"

def test_comment_ctrl_depends_on_comment_service():
    edges = [e for e in _get_comment().edges if e.edge_type == EdgeType.DEPENDS_ON]
    assert len(edges) == 1
    assert edges[0].target_node_id == "App\\Services\\CommentService"

def test_comment_ctrl_uses_post_and_comment():
    edges = [e for e in _get_comment().edges if e.edge_type == EdgeType.USES]
    targets = {e.target_node_id for e in edges}
    assert "App\\Models\\Post" in targets
    assert "App\\Models\\Comment" in targets

def test_comment_ctrl_no_renders():
    """CommentController returns JSON, no view() calls."""
    edges = [e for e in _get_comment().edges if e.edge_type == EdgeType.RENDERS]
    assert len(edges) == 0

def test_comment_ctrl_methods():
    node = _get_comment().nodes[0]
    names = {m.name for m in node.methods}
    assert names == {"index", "store", "destroy"}


# ---------------------------------------------------------------------------
# UserController — no service injection
# ---------------------------------------------------------------------------

def test_user_ctrl_fqcn():
    assert _get_user().nodes[0].node_id == "App\\Http\\Controllers\\UserController"

def test_user_ctrl_no_constructor_deps():
    node = _get_user().nodes[0]
    assert node.injected_deps == []

def test_user_ctrl_no_depends_on_edges():
    edges = [e for e in _get_user().edges if e.edge_type == EdgeType.DEPENDS_ON]
    assert len(edges) == 0

def test_user_ctrl_renders_profile_show():
    edges = [e for e in _get_user().edges if e.edge_type == EdgeType.RENDERS]
    targets = {e.target_node_id for e in edges}
    assert "profile.show" in targets

def test_user_ctrl_methods():
    node = _get_user().nodes[0]
    names = {m.name for m in node.methods}
    assert names == {"show", "update"}


# ---------------------------------------------------------------------------
# DashboardController — nested namespace, no service
# ---------------------------------------------------------------------------

def test_dashboard_ctrl_fqcn():
    """Nested namespace Admin\ must be fully captured."""
    node = _get_dashboard().nodes[0]
    assert node.node_id == "App\\Http\\Controllers\\Admin\\DashboardController"

def test_dashboard_ctrl_namespace():
    node = _get_dashboard().nodes[0]
    assert node.namespace == "App\\Http\\Controllers\\Admin"

def test_dashboard_ctrl_uses_user_and_post():
    edges = [e for e in _get_dashboard().edges if e.edge_type == EdgeType.USES]
    targets = {e.target_node_id for e in edges}
    assert "App\\Models\\User" in targets
    assert "App\\Models\\Post" in targets

def test_dashboard_ctrl_renders_admin_views():
    edges = [e for e in _get_dashboard().edges if e.edge_type == EdgeType.RENDERS]
    targets = {e.target_node_id for e in edges}
    assert "admin.dashboard" in targets
    assert "admin.users" in targets

def test_dashboard_ctrl_no_depends_on():
    edges = [e for e in _get_dashboard().edges if e.edge_type == EdgeType.DEPENDS_ON]
    assert len(edges) == 0


# ---------------------------------------------------------------------------
# Directory scan — all controllers
# ---------------------------------------------------------------------------

def test_all_ctrl_count():
    assert len(_get_all().nodes) == 4

def test_all_ctrl_are_controller_type():
    for n in _get_all().nodes:
        assert n.node_type == NodeType.CONTROLLER

def test_all_ctrl_fqcns_present():
    ids = {n.node_id for n in _get_all().nodes}
    assert "App\\Http\\Controllers\\PostController"    in ids
    assert "App\\Http\\Controllers\\CommentController" in ids
    assert "App\\Http\\Controllers\\UserController"    in ids
    assert "App\\Http\\Controllers\\Admin\\DashboardController" in ids

def test_all_ctrl_total_edges():
    """3 depends_on + 6 uses + 7 renders = 16."""
    assert len(_get_all().edges) == 16

def test_all_ctrl_depends_on_count():
    edges = [e for e in _get_all().edges if e.edge_type == EdgeType.DEPENDS_ON]
    assert len(edges) == 3   # PostService, TagService, CommentService

def test_all_ctrl_uses_count():
    edges = [e for e in _get_all().edges if e.edge_type == EdgeType.USES]
    assert len(edges) == 6   # Post+Tag, Post+Comment, User+Post

def test_all_ctrl_renders_count():
    edges = [e for e in _get_all().edges if e.edge_type == EdgeType.RENDERS]
    assert len(edges) == 7   # 4+0+1+2

def test_all_ctrl_no_unresolved():
    assert _get_all().unresolved_log == []

def test_all_ctrl_edges_hop_cost_one():
    for e in _get_all().edges:
        assert e.hop_cost == 1


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        test_post_ctrl_node_type,
        test_post_ctrl_fqcn,
        test_post_ctrl_class_name,
        test_post_ctrl_namespace,
        test_post_ctrl_source_file_set,
        test_post_ctrl_last_parsed_at,
        test_post_ctrl_is_resolvable,
        test_post_ctrl_method_count,
        test_post_ctrl_method_names,
        test_post_ctrl_construct_not_in_methods,
        test_post_ctrl_injected_deps,
        test_post_ctrl_depends_on_edges,
        test_post_ctrl_depends_on_confidence,
        test_post_ctrl_uses_post_model,
        test_post_ctrl_uses_tag_model,
        test_post_ctrl_uses_edge_count,
        test_post_ctrl_renders_posts_index,
        test_post_ctrl_renders_posts_show,
        test_post_ctrl_renders_posts_create,
        test_post_ctrl_renders_posts_edit,
        test_post_ctrl_renders_count,
        test_post_ctrl_total_edges,
        test_post_ctrl_no_unresolved,
        test_comment_ctrl_fqcn,
        test_comment_ctrl_depends_on_comment_service,
        test_comment_ctrl_uses_post_and_comment,
        test_comment_ctrl_no_renders,
        test_comment_ctrl_methods,
        test_user_ctrl_fqcn,
        test_user_ctrl_no_constructor_deps,
        test_user_ctrl_no_depends_on_edges,
        test_user_ctrl_renders_profile_show,
        test_user_ctrl_methods,
        test_dashboard_ctrl_fqcn,
        test_dashboard_ctrl_namespace,
        test_dashboard_ctrl_uses_user_and_post,
        test_dashboard_ctrl_renders_admin_views,
        test_dashboard_ctrl_no_depends_on,
        test_all_ctrl_count,
        test_all_ctrl_are_controller_type,
        test_all_ctrl_fqcns_present,
        test_all_ctrl_total_edges,
        test_all_ctrl_depends_on_count,
        test_all_ctrl_uses_count,
        test_all_ctrl_renders_count,
        test_all_ctrl_no_unresolved,
        test_all_ctrl_edges_hop_cost_one,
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