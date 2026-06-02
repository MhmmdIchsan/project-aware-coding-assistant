"""
m1_parser/resolvers.py

Cross-file resolution pass — Pass 3 and Pass 4 of the extraction pipeline.
Run AFTER all individual extractors have completed (Pass 2).

Responsibilities:
  R1 — Build table_name → migration_node_id index from migration files
  R2 — Emit defined_by edges: Model → Migration (via table_name match)
  R3 — Validate controller FQCNs in dispatches_to edges exist as nodes
  R4 — Build view dot-notation → file path index from resources/views/
  R5 — Flag unresolved edges (target node doesn't exist in node map)
  R6 — Emit reverse relates_to edges (KG requires both directions per schema)

Input:  ExtractionResult (merged from all extractors)
Output: ExtractionResult (enriched with resolved edges + unresolved flags)

Ref: RESEARCH_CONTEXT.md > Static Dependency Extraction > Cross-file resolution
     RESEARCH_CONTEXT.md > Simplifikasi S5: Model-Migration link via $table
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from typing import Optional

import tree_sitter_php
from tree_sitter import Language, Node, Parser

from m2_kg_builder.schema import (
    Confidence, Edge, EdgeType, ExtractionResult,
    MigrationNode, ColumnDef, RelType, ViewNode, AnyNode,
)

# ---------------------------------------------------------------------------
# Parser singleton
# ---------------------------------------------------------------------------

_LANG = Language(tree_sitter_php.language_php())
_PARSER = Parser(_LANG)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _src(node: Node, code: bytes) -> str:
    return code[node.start_byte:node.end_byte].decode(errors="replace")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _find_all(node: Node, node_type: str) -> list[Node]:
    results = []
    queue = list(node.children)
    while queue:
        cur = queue.pop(0)
        if cur.type == node_type:
            results.append(cur)
        queue.extend(cur.children)
    return results


def _find_first(node: Node, node_type: str) -> Optional[Node]:
    r = _find_all(node, node_type)
    return r[0] if r else None


def _strip_quotes(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] in ('"', "'") and s[-1] == s[0]:
        return s[1:-1]
    return s


# ---------------------------------------------------------------------------
# R1 — Migration index builder
# ---------------------------------------------------------------------------

def _parse_migration_file(file_path: str) -> list[MigrationNode]:
    """
    Parse a single migration file and return MigrationNode(s).
    One file can define multiple tables (e.g. tags + post_tag pivot).
    Node PK = filename without .php extension.
    """
    with open(file_path, "rb") as f:
        code = f.read()

    tree = _PARSER.parse(code)
    root = tree.root_node
    now = _now_iso()
    from compat import file_stem
    filename = file_stem(file_path)  # cross-platform via compat.py

    nodes: list[MigrationNode] = []

    # Find all Schema::create('table') calls
    scoped_calls = _find_all(root, "scoped_call_expression")
    for call in scoped_calls:
        children = call.children
        name_nodes = [c for c in children if c.type == "name"]
        if len(name_nodes) < 2:
            continue
        if _src(name_nodes[0], code) != "Schema":
            continue

        operation = _src(name_nodes[1], code)  # create | table (alter) | drop
        if operation not in ("create", "table"):
            continue

        args = next((c for c in children if c.type == "arguments"), None)
        if args is None:
            continue

        string_contents = _find_all(args, "string_content")
        if not string_contents:
            continue

        table_name = _src(string_contents[0], code).strip()

        # Extract columns from Blueprint closure
        columns: list[ColumnDef] = []
        foreign_keys: list[str] = []

        compound = _find_first(args, "compound_statement")
        if compound:
            # Each $table->columnType('name') call is a column definition
            member_calls = _find_all(compound, "member_call_expression")
            for mcall in member_calls:
                mcall_children = mcall.children
                mcall_names = [c for c in mcall_children if c.type == "name"]
                if not mcall_names:
                    continue

                col_type = _src(mcall_names[-1], code).strip()

                # foreignId / foreign key
                if col_type in ("foreignId", "foreign"):
                    mcall_args = next(
                        (c for c in mcall_children if c.type == "arguments"), None
                    )
                    if mcall_args:
                        sc = _find_all(mcall_args, "string_content")
                        if sc:
                            col_name = _src(sc[0], code).strip()
                            # e.g. post_id → posts table
                            ref_table = col_name.replace("_id", "") + "s"
                            if ref_table not in foreign_keys:
                                foreign_keys.append(ref_table)
                            columns.append(ColumnDef(
                                name=col_name,
                                col_type=col_type,
                            ))
                    continue

                # Skip non-column helpers
                if col_type in ("constrained", "cascadeOnDelete", "primary",
                                "unique", "index", "nullable", "default",
                                "unsigned", "after", "change"):
                    continue

                # Regular column: $table->string('title')
                mcall_args = next(
                    (c for c in mcall_children if c.type == "arguments"), None
                )
                if mcall_args:
                    sc = _find_all(mcall_args, "string_content")
                    if sc:
                        col_name = _src(sc[0], code).strip()
                        columns.append(ColumnDef(name=col_name, col_type=col_type))

        # If this file defines multiple tables, use table_name as suffix for PK
        if len(nodes) == 0:
            node_id = filename
        else:
            node_id = f"{filename}__{table_name}"

        nodes.append(MigrationNode(
            node_id=node_id,
            source_file=file_path,
            table_name=table_name,
            operation=operation,
            columns=columns,
            foreign_keys=foreign_keys,
            last_parsed_at=now,
            is_resolvable=True,
        ))

    return nodes


def build_migration_index(migrations_dir: str) -> tuple[list[MigrationNode], dict[str, str]]:
    """
    Scan migrations directory, parse all files.
    Returns:
      - list of MigrationNode
      - dict {table_name: migration_node_id}  ← used for defined_by edge construction
    """
    all_nodes: list[MigrationNode] = []
    table_to_migration: dict[str, str] = {}

    for root_dir, _, files in os.walk(migrations_dir):
        for fname in sorted(files):  # sorted = chronological order
            if not fname.endswith(".php"):
                continue
            fpath = os.path.join(root_dir, fname)
            migration_nodes = _parse_migration_file(fpath)
            for mnode in migration_nodes:
                all_nodes.append(mnode)
                table_to_migration[mnode.table_name] = mnode.node_id

    return all_nodes, table_to_migration


# ---------------------------------------------------------------------------
# R2 — defined_by edge builder
# ---------------------------------------------------------------------------

def build_defined_by_edges(
    model_nodes: list,
    table_to_migration: dict[str, str],
    unresolved: list[str],
) -> list[Edge]:
    """
    For each Model with a table_name, emit defined_by edge → Migration node.
    Ref: RESEARCH_CONTEXT.md S5 — Model-Migration link via $table property.
    """
    edges: list[Edge] = []
    now = _now_iso()

    for model in model_nodes:
        if not hasattr(model, "table_name") or model.table_name is None:
            unresolved.append(
                f"UNRESOLVED [no-table] {model.node_id} has no $table property "
                f"— defined_by edge skipped"
            )
            continue

        migration_id = table_to_migration.get(model.table_name)
        if migration_id is None:
            unresolved.append(
                f"UNRESOLVED [no-migration] {model.node_id} table='{model.table_name}' "
                f"— no matching Schema::create() found"
            )
            continue

        edges.append(Edge(
            edge_type=EdgeType.DEFINED_BY,
            source_node_id=model.node_id,
            target_node_id=migration_id,
            confidence=Confidence.HIGH,
            extracted_at=now,
        ))

    return edges


# ---------------------------------------------------------------------------
# R3 — Controller FQCN validation
# ---------------------------------------------------------------------------

def validate_dispatches_to_edges(
    edges: list[Edge],
    node_map: dict[str, AnyNode],
    unresolved: list[str],
) -> list[Edge]:
    """
    Check each dispatches_to edge: does the target controller FQCN exist as a node?
    Mark source route node as is_resolvable=False if not found.
    Returns only edges where target exists.
    """
    valid: list[Edge] = []
    for edge in edges:
        if edge.edge_type != EdgeType.DISPATCHES_TO:
            valid.append(edge)
            continue
        if edge.target_node_id in node_map:
            valid.append(edge)
        else:
            unresolved.append(
                f"UNRESOLVED [dispatches-to-missing-ctrl] "
                f"{edge.source_node_id} → {edge.target_node_id} "
                f"— controller node not found in graph"
            )
    return valid


# ---------------------------------------------------------------------------
# R4 — View file index builder
# ---------------------------------------------------------------------------

def build_view_index(views_dir: str) -> dict[str, str]:
    """
    Scan resources/views/ and build {dot.notation: absolute_file_path}.
    e.g. 'posts.index' → 'resources/views/posts/index.blade.php'

    Also builds stubs for view names referenced by controllers
    that don't have a physical file yet (returns None for those).
    """
    view_index: dict[str, str] = {}

    if not os.path.isdir(views_dir):
        return view_index

    for root_dir, _, files in os.walk(views_dir):
        for fname in files:
            if not fname.endswith(".blade.php"):
                continue
            fpath = os.path.join(root_dir, fname)
            # Convert path to dot-notation
            from compat import to_dot_notation
            dot_name = to_dot_notation(fpath, views_dir, ".blade.php")
            view_index[dot_name] = fpath

    return view_index


def build_view_nodes(
    rendered_view_names: list[str],
    view_index: dict[str, str],
    unresolved: list[str],
) -> list[ViewNode]:
    """
    Create ViewNode stubs for all view names referenced by controllers.
    If a physical file exists in view_index, set file_path and is_resolvable=True.
    Otherwise create a stub with is_resolvable=False (view file not yet created).
    """
    nodes: list[ViewNode] = []
    seen: set[str] = set()
    now = _now_iso()

    for view_name in rendered_view_names:
        if view_name in seen:
            continue
        seen.add(view_name)

        file_path = view_index.get(view_name, "")
        is_resolvable = bool(file_path)

        if not is_resolvable:
            unresolved.append(
                f"UNRESOLVED [view-file-missing] view='{view_name}' "
                f"— no matching .blade.php file found"
            )

        nodes.append(ViewNode(
            node_id=view_name,
            source_file=file_path,
            blade_name=view_name,
            file_path=file_path,
            is_resolvable=is_resolvable,
            last_parsed_at=now,
        ))

    return nodes


# ---------------------------------------------------------------------------
# R6 — Reverse relates_to edges
# ---------------------------------------------------------------------------

def build_reverse_relates_to_edges(forward_edges: list[Edge]) -> list[Edge]:
    """
    For every relates_to edge A→B, emit the reverse edge B→A with the
    inverse rel_type (hasMany ↔ belongsTo, belongsToMany ↔ belongsToMany).

    Ref: RESEARCH_CONTEXT.md — relates_to is the only bidirectional edge.
    Store two edges so BFS traversal works from both directions.
    """
    INVERSE: dict[RelType, RelType] = {
        RelType.HAS_MANY:        RelType.BELONGS_TO,
        RelType.BELONGS_TO:      RelType.HAS_MANY,
        RelType.HAS_ONE:         RelType.BELONGS_TO,
        RelType.BELONGS_TO_MANY: RelType.BELONGS_TO_MANY,  # symmetric
        RelType.HAS_MANY_THROUGH: RelType.BELONGS_TO,
        RelType.HAS_ONE_THROUGH:  RelType.BELONGS_TO,
        RelType.MORPH_MANY:      RelType.MORPH_TO,
        RelType.MORPH_TO:        RelType.MORPH_MANY,
    }

    reverse_edges: list[Edge] = []
    now = _now_iso()

    # Track existing pairs to avoid duplicating when both sides define the rel
    existing_pairs: set[tuple[str, str]] = {
        (e.source_node_id, e.target_node_id)
        for e in forward_edges
        if e.edge_type == EdgeType.RELATES_TO
    }

    for edge in forward_edges:
        if edge.edge_type != EdgeType.RELATES_TO:
            continue

        reverse_pair = (edge.target_node_id, edge.source_node_id)
        if reverse_pair in existing_pairs:
            continue  # Already has explicit forward edge from the other model

        inv_rel = INVERSE.get(edge.rel_type) if edge.rel_type else None

        reverse_edges.append(Edge(
            edge_type=EdgeType.RELATES_TO,
            source_node_id=edge.target_node_id,
            target_node_id=edge.source_node_id,
            confidence=Confidence.MEDIUM,   # inferred, not explicitly declared
            rel_type=inv_rel,
            extracted_at=now,
        ))

    return reverse_edges


# ---------------------------------------------------------------------------
# Main resolver — orchestrates R1–R6
# ---------------------------------------------------------------------------

def resolve(
    raw_result: ExtractionResult,
    project_root: str,
) -> ExtractionResult:
    """
    Cross-file resolution pass.
    Takes the merged ExtractionResult from all extractors and returns
    an enriched ExtractionResult with:
      - MigrationNode objects added
      - ViewNode stubs added
      - defined_by edges added (Model → Migration)
      - dispatches_to edges validated against controller nodes
      - reverse relates_to edges added
      - unresolved_log updated with all cross-file failures

    Args:
        raw_result : merged output of route + model + controller extractors
        project_root: root path of the Laravel project (for locating dirs)
    """
    now = _now_iso()
    unresolved = list(raw_result.unresolved_log)

    # Build working copies
    all_nodes: list = list(raw_result.nodes)
    all_edges: list[Edge] = list(raw_result.edges)

    # ----------------------------------------------------------------
    # R1 — Parse migrations, build table→migration index
    # ----------------------------------------------------------------
    migrations_dir = os.path.join(project_root, "database", "migrations")
    migration_nodes: list[MigrationNode] = []
    table_to_migration: dict[str, str] = {}

    if os.path.isdir(migrations_dir):
        migration_nodes, table_to_migration = build_migration_index(migrations_dir)
        all_nodes.extend(migration_nodes)
    else:
        unresolved.append(
            f"UNRESOLVED [no-migrations-dir] {migrations_dir} not found"
        )

    # ----------------------------------------------------------------
    # R2 — defined_by edges: Model → Migration
    # ----------------------------------------------------------------
    from m2_kg_builder.schema import NodeType
    model_nodes = [n for n in all_nodes if n.node_type == NodeType.MODEL]
    defined_by_edges = build_defined_by_edges(
        model_nodes, table_to_migration, unresolved
    )
    all_edges.extend(defined_by_edges)

    # ----------------------------------------------------------------
    # R2B — REVERSE defined_by edges: Migration → Model (for forward traversal)
    # --------  When analyzing impact of migration changes, we need to find
    #           models that depend on it. Create reverse edges for impact analysis.
    # ----------------------------------------------------------------
    reverse_defined_by_edges = []
    now_iso = _now_iso()
    for edge in defined_by_edges:
        # Create reverse: Migration → Model
        # (so forward traversal from migration finds dependent models)
        reverse_edge = Edge(
            edge_type=EdgeType.DEFINED_BY,  # Keep same type for semantics
            source_node_id=edge.target_node_id,  # Migration source
            target_node_id=edge.source_node_id,  # Model target
            confidence=Confidence.HIGH,
            extracted_at=now_iso,
        )
        reverse_defined_by_edges.append(reverse_edge)
    all_edges.extend(reverse_defined_by_edges)

    # ----------------------------------------------------------------
    # R3 — Validate dispatches_to edges
    # ----------------------------------------------------------------
    node_map = {n.node_id: n for n in all_nodes}
    all_edges = validate_dispatches_to_edges(all_edges, node_map, unresolved)

    # ----------------------------------------------------------------
    # R4 — Build view index + ViewNode stubs
    # ----------------------------------------------------------------
    views_dir = os.path.join(project_root, "resources", "views")
    view_index = build_view_index(views_dir)

    # Collect all view names referenced by renders edges
    rendered_views = list({
        e.target_node_id
        for e in all_edges
        if e.edge_type == EdgeType.RENDERS
    })
    view_nodes = build_view_nodes(rendered_views, view_index, unresolved)
    all_nodes.extend(view_nodes)

    # ----------------------------------------------------------------
    # R6 — Reverse relates_to edges
    # ----------------------------------------------------------------
    relates_to_forward = [e for e in all_edges if e.edge_type == EdgeType.RELATES_TO]
    reverse_edges = build_reverse_relates_to_edges(relates_to_forward)
    all_edges.extend(reverse_edges)

    return ExtractionResult(
        nodes=all_nodes,
        edges=all_edges,
        unresolved_log=unresolved,
    )