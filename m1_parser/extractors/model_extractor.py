"""
m1_parser/extractors/model_extractor.py

Extracts ModelNode, defined_by Edge, and relates_to Edge objects
from Laravel Eloquent model files (app/Models/**/*.php).

What is extracted per model:
  - namespace + class_name → FQCN (PK)
  - $table property → table_name (used later for defined_by → Migration)
  - $fillable array → fillable[]
  - $casts array → casts{}
  - Relationship methods (hasMany, belongsTo, belongsToMany, etc.)
    → RelationshipDef list + relates_to edges

Relates_to note (from RESEARCH_CONTEXT.md):
  relates_to is bidirectional — store two Edge objects (A→B and B→A)
  so BFS traversal works from both directions.
  BUT: we only emit the FORWARD edge here (source model → related model).
  The KG builder will add the reverse edge when both models are loaded.
  This avoids duplicating logic in the extractor.

Known limitations (logged to unresolved_log):
  - Related model string concatenation: belongsTo($variable) → UNRESOLVED
  - Interface type hints in relationship return types → ignored (not needed)
  - Models not in app/Models/ (custom paths) → not discovered by file scanner
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Optional

import tree_sitter_php
from tree_sitter import Language, Node, Parser

from m2_kg_builder.schema import (
    Confidence, ColumnDef, Edge, EdgeType,
    ExtractionResult, ModelNode, RelationshipDef, RelType,
)

# ---------------------------------------------------------------------------
# Parser singleton
# ---------------------------------------------------------------------------

_LANG = Language(tree_sitter_php.language_php())
_PARSER = Parser(_LANG)

# Eloquent relationship method names → RelType enum
RELATIONSHIP_METHODS: dict[str, RelType] = {
    "hasMany":         RelType.HAS_MANY,
    "hasOne":          RelType.HAS_ONE,
    "belongsTo":       RelType.BELONGS_TO,
    "belongsToMany":   RelType.BELONGS_TO_MANY,
    "hasManyThrough":  RelType.HAS_MANY_THROUGH,
    "hasOneThrough":   RelType.HAS_ONE_THROUGH,
    "morphMany":       RelType.MORPH_MANY,
    "morphTo":         RelType.MORPH_TO,
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _src(node: Node, code: bytes) -> str:
    return code[node.start_byte:node.end_byte].decode(errors="replace")


def _strip_quotes(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] in ('"', "'") and s[-1] == s[0]:
        return s[1:-1]
    return s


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


# ---------------------------------------------------------------------------
# Namespace / class extraction
# ---------------------------------------------------------------------------

def _extract_namespace(root: Node, code: bytes) -> str:
    """Extract declared namespace, e.g. 'App\\Models'."""
    for child in root.children:
        if child.type == "namespace_definition":
            name_node = next(
                (c for c in child.children if c.type == "namespace_name"), None
            )
            if name_node:
                return _src(name_node, code).strip()
    return ""


def _extract_use_map(root: Node, code: bytes) -> dict[str, str]:
    """Build {ShortName: FQCN} from use declarations."""
    use_map: dict[str, str] = {}
    for node in root.children:
        if node.type != "namespace_use_declaration":
            continue
        for clause in node.children:
            if clause.type != "namespace_use_clause":
                continue
            fqcn_raw = _src(clause, code).strip()
            if " as " in fqcn_raw:
                fqcn_part, alias = fqcn_raw.split(" as ", 1)
                use_map[alias.strip()] = fqcn_part.strip()
            else:
                short = fqcn_raw.split("\\")[-1]
                use_map[short] = fqcn_raw
    return use_map


def _extract_class_name(root: Node, code: bytes) -> Optional[str]:
    """Get the declared class name (not FQCN)."""
    for child in root.children:
        if child.type == "class_declaration":
            name_node = next(
                (c for c in child.children if c.type == "name"), None
            )
            if name_node:
                return _src(name_node, code).strip()
    return None


def _get_class_body(root: Node) -> Optional[Node]:
    """Return the declaration_list (class body) node."""
    for child in root.children:
        if child.type == "class_declaration":
            return next(
                (c for c in child.children if c.type == "declaration_list"), None
            )
    return None


# ---------------------------------------------------------------------------
# Property extractors
# ---------------------------------------------------------------------------

def _extract_table(body: Node, code: bytes) -> Optional[str]:
    """Extract value of protected $table = 'posts';"""
    for member in body.children:
        if member.type != "property_declaration":
            continue
        prop_element = next(
            (c for c in member.children if c.type == "property_element"), None
        )
        if prop_element is None:
            continue
        var_node = next(
            (c for c in prop_element.children if c.type == "variable_name"), None
        )
        if var_node is None:
            continue
        var_name = _src(var_node, code).strip().lstrip("$")
        if var_name != "table":
            continue
        # Value is the node after '='
        value_node = next(
            (c for c in prop_element.children
             if c.type not in ("variable_name", "=", "comment")), None
        )
        if value_node:
            string_content = _find_first(value_node, "string_content")
            if string_content:
                return _src(string_content, code).strip()
    return None


def _extract_string_array_property(body: Node, code: bytes, prop_name: str) -> list[str]:
    """
    Extract a string array property like $fillable = ['title', 'body', ...].
    Returns list of string values.
    """
    for member in body.children:
        if member.type != "property_declaration":
            continue
        prop_element = next(
            (c for c in member.children if c.type == "property_element"), None
        )
        if prop_element is None:
            continue
        var_node = next(
            (c for c in prop_element.children if c.type == "variable_name"), None
        )
        if var_node is None:
            continue
        if _src(var_node, code).strip().lstrip("$") != prop_name:
            continue
        array_node = _find_first(prop_element, "array_creation_expression")
        if array_node is None:
            return []
        result = []
        for elem in array_node.children:
            if elem.type != "array_element_initializer":
                continue
            # Simple string value (no => key)
            sc = _find_first(elem, "string_content")
            if sc:
                result.append(_src(sc, code).strip())
        return result
    return []


def _extract_casts(body: Node, code: bytes) -> dict[str, str]:
    """
    Extract $casts = ['published_at' => 'datetime', ...].
    Returns {column: cast_type} dict.
    """
    for member in body.children:
        if member.type != "property_declaration":
            continue
        prop_element = next(
            (c for c in member.children if c.type == "property_element"), None
        )
        if prop_element is None:
            continue
        var_node = next(
            (c for c in prop_element.children if c.type == "variable_name"), None
        )
        if var_node is None:
            continue
        if _src(var_node, code).strip().lstrip("$") != "casts":
            continue
        array_node = _find_first(prop_element, "array_creation_expression")
        if array_node is None:
            return {}
        result = {}
        for elem in array_node.children:
            if elem.type != "array_element_initializer":
                continue
            # Key => Value pattern
            children = [c for c in elem.children if c.type not in ("=>",)]
            string_contents = _find_all(elem, "string_content")
            if len(string_contents) >= 2:
                key = _src(string_contents[0], code).strip()
                val = _src(string_contents[1], code).strip()
                result[key] = val
        return result
    return {}


# ---------------------------------------------------------------------------
# Relationship extractor
# ---------------------------------------------------------------------------

def _extract_relationships(
    body: Node,
    code: bytes,
    use_map: dict[str, str],
    namespace: str,
    unresolved: list[str],
    source_file: str,
) -> list[RelationshipDef]:
    """
    Find all relationship methods and extract RelationshipDef objects.

    Pattern:
      public function comments(): HasMany
      {
          return $this->hasMany(Comment::class);
      }
    """
    relationships: list[RelationshipDef] = []

    for member in body.children:
        if member.type != "method_declaration":
            continue

        method_name_node = next(
            (c for c in member.children if c.type == "name"), None
        )
        if method_name_node is None:
            continue
        method_name = _src(method_name_node, code).strip()

        # Skip scope methods (scopePublished, scopeFeatured, etc.)
        if method_name.startswith("scope"):
            continue

        # Find $this->relationshipMethod(...) inside method body
        compound = next(
            (c for c in member.children if c.type == "compound_statement"), None
        )
        if compound is None:
            continue

        # Find return statement → member_call_expression
        return_stmts = _find_all(compound, "return_statement")
        for ret in return_stmts:
            # Find the method call: $this->hasMany(Comment::class)
            member_calls = _find_all(ret, "member_call_expression")
            for call in member_calls:
                call_children = call.children
                call_name_nodes = [c for c in call_children if c.type == "name"]
                if not call_name_nodes:
                    continue

                rel_method = _src(call_name_nodes[-1], code).strip()
                if rel_method not in RELATIONSHIP_METHODS:
                    continue

                rel_type = RELATIONSHIP_METHODS[rel_method]

                # Get first argument: Comment::class or User::class
                args_node = next(
                    (c for c in call_children if c.type == "arguments"), None
                )
                if args_node is None:
                    unresolved.append(
                        f"UNRESOLVED [relationship-no-args] {method_name}() in {source_file}"
                    )
                    continue

                arg_nodes = [c for c in args_node.children if c.type == "argument"]
                if not arg_nodes:
                    unresolved.append(
                        f"UNRESOLVED [relationship-no-args] {method_name}() in {source_file}"
                    )
                    continue

                first_arg = _src(arg_nodes[0], code).strip()

                # Handle: Comment::class
                if "::class" in first_arg:
                    short = first_arg.replace("::class", "").strip()
                    # Try use_map first, then assume same namespace
                    if short in use_map:
                        related_fqcn = use_map[short]
                    else:
                        related_fqcn = namespace + "\\" + short
                    relationships.append(RelationshipDef(
                        method_name=method_name,
                        rel_type=rel_type,
                        related_model=related_fqcn,
                        is_resolved=True,
                    ))
                else:
                    # Dynamic / variable argument — UNRESOLVED
                    unresolved.append(
                        f"UNRESOLVED [relationship-dynamic-arg] "
                        f"{method_name}({first_arg}) in {source_file}"
                    )
                    relationships.append(RelationshipDef(
                        method_name=method_name,
                        rel_type=rel_type,
                        related_model=first_arg,
                        is_resolved=False,
                    ))
                break  # Only first return statement per method matters

    return relationships


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def extract_model(file_path: str) -> ExtractionResult:
    """
    Parse a single Laravel Model file and return an ExtractionResult
    containing one ModelNode and relates_to Edge objects.

    The defined_by edge (Model → Migration) is NOT emitted here —
    it requires the Migration table_name index built by migration_extractor,
    so it is constructed in the KG Builder (M2) cross-file resolution pass.

    Args:
        file_path: Absolute or relative path to app/Models/*.php file.
    """
    with open(file_path, "rb") as f:
        code = f.read()

    tree = _PARSER.parse(code)
    root = tree.root_node
    now = _now_iso()

    namespace = _extract_namespace(root, code)
    use_map = _extract_use_map(root, code)
    class_name = _extract_class_name(root, code)

    if class_name is None:
        return ExtractionResult(
            unresolved_log=[f"UNRESOLVED [no-class] Could not find class in {file_path}"]
        )

    fqcn = f"{namespace}\\{class_name}" if namespace else class_name
    body = _get_class_body(root)

    if body is None:
        return ExtractionResult(
            unresolved_log=[f"UNRESOLVED [no-body] Class {fqcn} has no body in {file_path}"]
        )

    unresolved: list[str] = []

    table_name = _extract_table(body, code)
    fillable = _extract_string_array_property(body, code, "fillable")
    casts = _extract_casts(body, code)
    relationships = _extract_relationships(
        body, code, use_map, namespace, unresolved, file_path
    )

    node = ModelNode(
        node_id=fqcn,
        source_file=file_path,
        class_name=class_name,
        namespace=namespace,
        file_path=file_path,
        table_name=table_name,
        fillable=fillable,
        casts=casts,
        relationships=relationships,
        last_parsed_at=now,
        is_resolvable=True,
    )

    # Build relates_to edges for all resolved relationships
    # Forward edge only: source model → related model
    # Reverse edge is added by KG Builder after all models are loaded
    edges: list[Edge] = []
    for rel in relationships:
        if not rel.is_resolved:
            continue
        edges.append(Edge(
            edge_type=EdgeType.RELATES_TO,
            source_node_id=fqcn,
            target_node_id=rel.related_model,
            confidence=Confidence.HIGH,
            rel_type=rel.rel_type,
            extracted_at=now,
        ))

    return ExtractionResult(
        nodes=[node],
        edges=edges,
        unresolved_log=unresolved,
    )


def extract_models_from_dir(directory: str) -> ExtractionResult:
    """
    Scan a directory recursively for PHP files and extract all models.
    Merges results into a single ExtractionResult.

    Args:
        directory: Path to app/Models/ directory.
    """
    merged = ExtractionResult()
    for root_dir, _, files in os.walk(directory):
        for fname in files:
            if not fname.endswith(".php"):
                continue
            fpath = os.path.join(root_dir, fname)
            result = extract_model(fpath)
            merged.nodes.extend(result.nodes)
            merged.edges.extend(result.edges)
            merged.unresolved_log.extend(result.unresolved_log)
    return merged