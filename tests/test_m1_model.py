"""
tests/test_m1_model.py

Tests for m1_parser/extractors/model_extractor.py
Verifies extraction from tests/fixtures/app/Models/
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from m1_parser.extractors.model_extractor import extract_model, extract_models_from_dir
from m2_kg_builder.schema import EdgeType, NodeType, Confidence, RelType

FIXTURES_DIR  = os.path.join(os.path.dirname(__file__), "fixtures")
MODELS_DIR    = os.path.join(FIXTURES_DIR, "app", "Models")
POST_FILE     = os.path.join(MODELS_DIR, "Post.php")
COMMENT_FILE  = os.path.join(MODELS_DIR, "Comment.php")
USER_FILE     = os.path.join(MODELS_DIR, "User.php")
TAG_FILE      = os.path.join(MODELS_DIR, "Tag.php")

# Run once, reuse
_post    = None
_comment = None
_user    = None
_tag     = None
_all     = None

def _get_post():
    global _post
    if _post is None: _post = extract_model(POST_FILE)
    return _post

def _get_comment():
    global _comment
    if _comment is None: _comment = extract_model(COMMENT_FILE)
    return _comment

def _get_user():
    global _user
    if _user is None: _user = extract_model(USER_FILE)
    return _user

def _get_tag():
    global _tag
    if _tag is None: _tag = extract_model(TAG_FILE)
    return _tag

def _get_all():
    global _all
    if _all is None: _all = extract_models_from_dir(MODELS_DIR)
    return _all


# ---------------------------------------------------------------------------
# Post model — basic node fields
# ---------------------------------------------------------------------------

def test_post_node_type():
    node = _get_post().nodes[0]
    assert node.node_type == NodeType.MODEL

def test_post_fqcn():
    node = _get_post().nodes[0]
    assert node.node_id == "App\\Models\\Post"

def test_post_class_name():
    node = _get_post().nodes[0]
    assert node.class_name == "Post"

def test_post_namespace():
    node = _get_post().nodes[0]
    assert node.namespace == "App\\Models"

def test_post_table_name():
    node = _get_post().nodes[0]
    assert node.table_name == "posts"

def test_post_fillable():
    node = _get_post().nodes[0]
    assert "title" in node.fillable
    assert "body" in node.fillable
    assert "user_id" in node.fillable
    assert "published_at" in node.fillable
    assert "is_featured" in node.fillable
    assert len(node.fillable) == 5

def test_post_casts():
    node = _get_post().nodes[0]
    assert node.casts["published_at"] == "datetime"
    assert node.casts["is_featured"] == "boolean"

def test_post_is_resolvable():
    node = _get_post().nodes[0]
    assert node.is_resolvable is True

def test_post_source_file_set():
    node = _get_post().nodes[0]
    assert "Post.php" in node.source_file

def test_post_last_parsed_at_set():
    node = _get_post().nodes[0]
    assert node.last_parsed_at is not None


# ---------------------------------------------------------------------------
# Post model — relationships
# ---------------------------------------------------------------------------

def test_post_relationship_count():
    node = _get_post().nodes[0]
    assert len(node.relationships) == 3

def test_post_belongs_to_user():
    node = _get_post().nodes[0]
    rel = next((r for r in node.relationships if r.method_name == "user"), None)
    assert rel is not None
    assert rel.rel_type == RelType.BELONGS_TO
    assert rel.related_model == "App\\Models\\User"
    assert rel.is_resolved is True

def test_post_has_many_comments():
    node = _get_post().nodes[0]
    rel = next((r for r in node.relationships if r.method_name == "comments"), None)
    assert rel is not None
    assert rel.rel_type == RelType.HAS_MANY
    assert rel.related_model == "App\\Models\\Comment"

def test_post_belongs_to_many_tags():
    node = _get_post().nodes[0]
    rel = next((r for r in node.relationships if r.method_name == "tags"), None)
    assert rel is not None
    assert rel.rel_type == RelType.BELONGS_TO_MANY
    assert rel.related_model == "App\\Models\\Tag"

def test_post_scope_methods_not_in_relationships():
    """scopePublished and scopeFeatured must NOT appear as relationships."""
    node = _get_post().nodes[0]
    names = [r.method_name for r in node.relationships]
    assert "scopePublished" not in names
    assert "scopeFeatured" not in names


# ---------------------------------------------------------------------------
# Post model — edges
# ---------------------------------------------------------------------------

def test_post_edge_count():
    """3 relationships → 3 forward edges."""
    assert len(_get_post().edges) == 3

def test_post_all_edges_are_relates_to():
    for e in _get_post().edges:
        assert e.edge_type == EdgeType.RELATES_TO

def test_post_all_edges_confidence_high():
    for e in _get_post().edges:
        assert e.confidence == Confidence.HIGH

def test_post_all_edges_hop_cost_one():
    for e in _get_post().edges:
        assert e.hop_cost == 1

def test_post_edge_belongs_to_user():
    edges = [e for e in _get_post().edges if e.target_node_id == "App\\Models\\User"]
    assert len(edges) == 1
    assert edges[0].rel_type == RelType.BELONGS_TO
    assert edges[0].source_node_id == "App\\Models\\Post"

def test_post_edge_has_many_comments():
    edges = [e for e in _get_post().edges if e.target_node_id == "App\\Models\\Comment"]
    assert len(edges) == 1
    assert edges[0].rel_type == RelType.HAS_MANY

def test_post_edge_belongs_to_many_tags():
    edges = [e for e in _get_post().edges if e.target_node_id == "App\\Models\\Tag"]
    assert len(edges) == 1
    assert edges[0].rel_type == RelType.BELONGS_TO_MANY

def test_post_no_unresolved():
    assert _get_post().unresolved_log == []


# ---------------------------------------------------------------------------
# Comment model
# ---------------------------------------------------------------------------

def test_comment_fqcn():
    node = _get_comment().nodes[0]
    assert node.node_id == "App\\Models\\Comment"

def test_comment_table():
    node = _get_comment().nodes[0]
    assert node.table_name == "comments"

def test_comment_fillable():
    node = _get_comment().nodes[0]
    assert set(node.fillable) == {"body", "post_id", "user_id"}

def test_comment_relationships():
    node = _get_comment().nodes[0]
    names = {r.method_name: r for r in node.relationships}
    assert "post" in names
    assert names["post"].rel_type == RelType.BELONGS_TO
    assert names["post"].related_model == "App\\Models\\Post"
    assert "user" in names
    assert names["user"].rel_type == RelType.BELONGS_TO
    assert names["user"].related_model == "App\\Models\\User"

def test_comment_edge_count():
    assert len(_get_comment().edges) == 2


# ---------------------------------------------------------------------------
# User model — extends Authenticatable (not Model)
# ---------------------------------------------------------------------------

def test_user_fqcn():
    node = _get_user().nodes[0]
    assert node.node_id == "App\\Models\\User"

def test_user_table():
    node = _get_user().nodes[0]
    assert node.table_name == "users"

def test_user_fillable():
    node = _get_user().nodes[0]
    assert "name" in node.fillable
    assert "email" in node.fillable
    assert "password" in node.fillable

def test_user_casts():
    node = _get_user().nodes[0]
    assert "email_verified_at" in node.casts
    assert "password" in node.casts

def test_user_has_many_posts():
    node = _get_user().nodes[0]
    rel = next((r for r in node.relationships if r.method_name == "posts"), None)
    assert rel is not None
    assert rel.rel_type == RelType.HAS_MANY
    assert rel.related_model == "App\\Models\\Post"

def test_user_has_many_comments():
    node = _get_user().nodes[0]
    rel = next((r for r in node.relationships if r.method_name == "comments"), None)
    assert rel is not None
    assert rel.rel_type == RelType.HAS_MANY


# ---------------------------------------------------------------------------
# Tag model
# ---------------------------------------------------------------------------

def test_tag_fqcn():
    node = _get_tag().nodes[0]
    assert node.node_id == "App\\Models\\Tag"

def test_tag_table():
    node = _get_tag().nodes[0]
    assert node.table_name == "tags"

def test_tag_belongs_to_many_post():
    node = _get_tag().nodes[0]
    rel = next((r for r in node.relationships if r.method_name == "posts"), None)
    assert rel is not None
    assert rel.rel_type == RelType.BELONGS_TO_MANY
    assert rel.related_model == "App\\Models\\Post"


# ---------------------------------------------------------------------------
# Directory scan — all models
# ---------------------------------------------------------------------------

def test_all_models_count():
    """4 model files → 4 nodes."""
    assert len(_get_all().nodes) == 4

def test_all_models_are_model_type():
    for n in _get_all().nodes:
        assert n.node_type == NodeType.MODEL

def test_all_fqcns_present():
    ids = {n.node_id for n in _get_all().nodes}
    assert "App\\Models\\Post"    in ids
    assert "App\\Models\\Comment" in ids
    assert "App\\Models\\User"    in ids
    assert "App\\Models\\Tag"     in ids

def test_all_models_total_edges():
    """
    Post: 3 edges + Comment: 2 + User: 2 + Tag: 1 = 8 forward edges.
    (Reverse edges are added by KG Builder, not here.)
    """
    assert len(_get_all().edges) == 8

def test_all_models_no_unresolved():
    assert _get_all().unresolved_log == []

def test_all_edge_types_are_relates_to():
    for e in _get_all().edges:
        assert e.edge_type == EdgeType.RELATES_TO

def test_all_edges_have_rel_type():
    """Every relates_to edge must have rel_type set."""
    for e in _get_all().edges:
        assert e.rel_type is not None


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        test_post_node_type,
        test_post_fqcn,
        test_post_class_name,
        test_post_namespace,
        test_post_table_name,
        test_post_fillable,
        test_post_casts,
        test_post_is_resolvable,
        test_post_source_file_set,
        test_post_last_parsed_at_set,
        test_post_relationship_count,
        test_post_belongs_to_user,
        test_post_has_many_comments,
        test_post_belongs_to_many_tags,
        test_post_scope_methods_not_in_relationships,
        test_post_edge_count,
        test_post_all_edges_are_relates_to,
        test_post_all_edges_confidence_high,
        test_post_all_edges_hop_cost_one,
        test_post_edge_belongs_to_user,
        test_post_edge_has_many_comments,
        test_post_edge_belongs_to_many_tags,
        test_post_no_unresolved,
        test_comment_fqcn,
        test_comment_table,
        test_comment_fillable,
        test_comment_relationships,
        test_comment_edge_count,
        test_user_fqcn,
        test_user_table,
        test_user_fillable,
        test_user_casts,
        test_user_has_many_posts,
        test_user_has_many_comments,
        test_tag_fqcn,
        test_tag_table,
        test_tag_belongs_to_many_post,
        test_all_models_count,
        test_all_models_are_model_type,
        test_all_fqcns_present,
        test_all_models_total_edges,
        test_all_models_no_unresolved,
        test_all_edge_types_are_relates_to,
        test_all_edges_have_rel_type,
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