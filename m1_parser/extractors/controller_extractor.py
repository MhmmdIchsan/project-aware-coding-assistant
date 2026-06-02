"""
m1_parser/extractors/controller_extractor.py

Extracts ControllerNode and edges from Laravel Controller files:
  app/Http/Controllers/**/*.php

Edges emitted per controller:
  - depends_on  : Controller → Service  (constructor injection, S3: only constructor)
  - uses        : Controller → Model    (use stmt present + referenced in method body)
  - renders     : Controller → View     (return view('name', ...) calls)

What is NOT emitted here (deferred to KG Builder cross-file resolution):
  - dispatches_to (Route → Controller) — built in route_extractor
  - Interface type-hints without concrete class → logged UNRESOLVED

Known limitations (per RESEARCH_CONTEXT.md S2, S3):
  - Only constructor injection (not method injection)
  - Class resolution only via `use` statement
  - Direct FQCN usage without `use` stmt → logged UNRESOLVED
  - app()->make() / resolve() → logged UNRESOLVED
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Optional

import tree_sitter_php
from tree_sitter import Language, Node, Parser

from m2_kg_builder.schema import (
    Confidence, Edge, EdgeType, ExtractionResult,
    ControllerNode, MethodSignature,
)

# ---------------------------------------------------------------------------
# Parser singleton
# ---------------------------------------------------------------------------

_LANG = Language(tree_sitter_php.language_php())
_PARSER = Parser(_LANG)

# Laravel framework classes we never want as dependency edges
_FRAMEWORK_SKIP = {
    "Request", "Response", "JsonResponse", "RedirectResponse",
    "Illuminate", "Controller", "Model", "Collection",
    "Carbon", "Auth", "Gate", "DB", "Log", "Cache", "Queue",
}

# Model namespace hints — for deciding depends_on vs uses edge
_MODEL_NAMESPACES = {"App\\Models", "App\\Model"}
_SERVICE_NAMESPACES = {"App\\Services", "App\\Service", "App\\Repositories", "App\\Repository"}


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
# File-level extraction
# ---------------------------------------------------------------------------

def _extract_namespace(root: Node, code: bytes) -> str:
    for child in root.children:
        if child.type == "namespace_definition":
            n = next((c for c in child.children if c.type == "namespace_name"), None)
            if n:
                return _src(n, code).strip()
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
    for child in root.children:
        if child.type == "class_declaration":
            n = next((c for c in child.children if c.type == "name"), None)
            if n:
                return _src(n, code).strip()
    return None


def _get_class_body(root: Node) -> Optional[Node]:
    for child in root.children:
        if child.type == "class_declaration":
            return next(
                (c for c in child.children if c.type == "declaration_list"), None
            )
    return None


# ---------------------------------------------------------------------------
# Constructor injection extraction
# ---------------------------------------------------------------------------

def _extract_constructor_deps(
    body: Node,
    code: bytes,
    use_map: dict[str, str],
    namespace: str,
    unresolved: list[str],
    source_file: str,
) -> list[str]:
    """
    Find __construct() and extract type-hinted parameters → FQCNs.
    Handles both:
      - property promotion:  private PostService $postService
      - classic parameter:   PostService $postService
    Returns list of resolved FQCNs (Services and Models).
    """
    deps: list[str] = []

    for member in body.children:
        if member.type != "method_declaration":
            continue
        name_node = next((c for c in member.children if c.type == "name"), None)
        if name_node is None or _src(name_node, code) != "__construct":
            continue

        formal_params = next(
            (c for c in member.children if c.type == "formal_parameters"), None
        )
        if formal_params is None:
            break

        for param in formal_params.children:
            if param.type not in ("property_promotion_parameter", "simple_parameter"):
                continue

            # Type hint is a named_type child
            type_node = next(
                (c for c in param.children if c.type == "named_type"), None
            )
            if type_node is None:
                continue

            type_name = _src(type_node, code).strip()

            # Skip framework base classes
            if type_name in _FRAMEWORK_SKIP:
                continue

            # Resolve via use map
            if type_name in use_map:
                deps.append(use_map[type_name])
            elif "\\" in type_name:
                # Already FQCN
                deps.append(type_name)
            else:
                # Unknown short name — log as unresolved
                unresolved.append(
                    f"UNRESOLVED [constructor-dep-no-use] {type_name} "
                    f"in __construct() of {source_file}"
                )

        break  # Only one constructor

    return deps


# ---------------------------------------------------------------------------
# Method signature extraction
# ---------------------------------------------------------------------------

def _extract_methods(body: Node, code: bytes) -> list[MethodSignature]:
    """Extract public method signatures (skip __construct, private/protected)."""
    methods: list[MethodSignature] = []

    for member in body.children:
        if member.type != "method_declaration":
            continue

        # Visibility check — include public only (and methods without explicit visibility)
        vis_node = next(
            (c for c in member.children if c.type == "visibility_modifier"), None
        )
        if vis_node:
            vis = _src(vis_node, code).strip()
            if vis in ("private", "protected"):
                continue

        name_node = next((c for c in member.children if c.type == "name"), None)
        if name_node is None:
            continue
        method_name = _src(name_node, code).strip()
        if method_name == "__construct":
            continue

        # Parameters
        formal = next(
            (c for c in member.children if c.type == "formal_parameters"), None
        )
        params: list[str] = []
        if formal:
            for param in formal.children:
                if param.type in ("simple_parameter", "property_promotion_parameter"):
                    params.append(_src(param, code).strip())

        # Return type
        ret_type: Optional[str] = None
        named_type = next(
            (c for c in member.children if c.type == "named_type"), None
        )
        if named_type:
            ret_type = _src(named_type, code).strip()

        methods.append(MethodSignature(
            name=method_name,
            parameters=params,
            return_type=ret_type,
        ))

    return methods


# ---------------------------------------------------------------------------
# Model usage detection
# ---------------------------------------------------------------------------

def _extract_used_models(
    body: Node,
    code: bytes,
    use_map: dict[str, str],
    constructor_deps: list[str],
) -> list[str]:
    """
    Find Model FQCNs that are directly used in method bodies.
    Strategy: any FQCN from use_map that resolves to App\\Models\\*
    AND appears as a scoped_call_expression (Model::all(), Model::find())
    OR is type-hinted in a method parameter (Post $post).

    We only emit `uses` for Models, not Services (those get `depends_on`).
    """
    # Candidate model FQCNs from use map
    model_fqcns = {
        fqcn for short, fqcn in use_map.items()
        if any(fqcn.startswith(ns) for ns in _MODEL_NAMESPACES)
    }

    # Also check constructor deps that are models (unlikely but possible)
    model_fqcns |= {
        dep for dep in constructor_deps
        if any(dep.startswith(ns) for ns in _MODEL_NAMESPACES)
    }

    if not model_fqcns:
        return []

    # Check which models are actually referenced in method bodies
    # Strategy: look for scoped_call_expression (Model::method) or
    # simple_parameter type hints matching model short names
    used: set[str] = set()
    model_short_to_fqcn = {fqcn.split("\\")[-1]: fqcn for fqcn in model_fqcns}

    # 1) Scoped calls: Post::all(), Tag::all(), User::count()
    scoped_calls = _find_all(body, "scoped_call_expression")
    for call in scoped_calls:
        children = call.children
        name_nodes = [c for c in children if c.type == "name"]
        if name_nodes:
            class_name = _src(name_nodes[0], code).strip()
            if class_name in model_short_to_fqcn:
                used.add(model_short_to_fqcn[class_name])

    # 2) Method parameter type hints: show(Post $post)
    for member in body.children:
        if member.type != "method_declaration":
            continue
        formal = next(
            (c for c in member.children if c.type == "formal_parameters"), None
        )
        if formal is None:
            continue
        for param in formal.children:
            if param.type not in ("simple_parameter", "property_promotion_parameter"):
                continue
            type_node = next(
                (c for c in param.children if c.type == "named_type"), None
            )
            if type_node is None:
                continue
            type_name = _src(type_node, code).strip()
            if type_name in model_short_to_fqcn:
                used.add(model_short_to_fqcn[type_name])

    return sorted(used)


# ---------------------------------------------------------------------------
# View render detection
# ---------------------------------------------------------------------------

def _extract_rendered_views(body: Node, code: bytes) -> list[str]:
    """
    Find all return view('name', ...) calls across all methods.
    Returns list of view dot-notation names (e.g. 'posts.index').
    """
    views: list[str] = []

    # Find all function_call_expression nodes
    fn_calls = _find_all(body, "function_call_expression")
    for call in fn_calls:
        children = call.children
        name_node = next((c for c in children if c.type == "name"), None)
        if name_node is None:
            continue
        if _src(name_node, code).strip() != "view":
            continue

        args_node = next((c for c in children if c.type == "arguments"), None)
        if args_node is None:
            continue

        arg_nodes = [c for c in args_node.children if c.type == "argument"]
        if not arg_nodes:
            continue

        first_arg = _src(arg_nodes[0], code).strip()
        view_name = _strip_quotes(first_arg)

        # Skip dynamic view names (variable concatenation)
        if "$" in view_name or "." not in view_name and "'" not in first_arg:
            continue

        if view_name and view_name not in views:
            views.append(view_name)

    return views


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def extract_controller(file_path: str) -> ExtractionResult:
    """
    Parse a single Laravel Controller file and return an ExtractionResult
    containing one ControllerNode and dependency edges.

    Edges emitted:
      - depends_on : Controller → Service  (constructor injection)
      - uses       : Controller → Model    (static calls + method param type hints)
      - renders    : Controller → View     (return view(...))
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
            unresolved_log=[f"UNRESOLVED [no-class] {file_path}"]
        )

    fqcn = f"{namespace}\\{class_name}" if namespace else class_name
    body = _get_class_body(root)

    if body is None:
        return ExtractionResult(
            unresolved_log=[f"UNRESOLVED [no-body] {fqcn} in {file_path}"]
        )

    unresolved: list[str] = []

    # Extract components
    constructor_deps = _extract_constructor_deps(
        body, code, use_map, namespace, unresolved, file_path
    )
    methods = _extract_methods(body, code)
    used_models = _extract_used_models(body, code, use_map, constructor_deps)
    rendered_views = _extract_rendered_views(body, code)

    node = ControllerNode(
        node_id=fqcn,
        source_file=file_path,
        class_name=class_name,
        namespace=namespace,
        file_path=file_path,
        methods=methods,
        injected_deps=constructor_deps,
        last_parsed_at=now,
        is_resolvable=True,
    )

    # Build edges
    edges: list[Edge] = []

    # depends_on: Controller → Service (constructor deps that are Services)
    for dep_fqcn in constructor_deps:
        is_model = any(dep_fqcn.startswith(ns) for ns in _MODEL_NAMESPACES)
        if is_model:
            continue  # Model deps handled via `uses` edge
        edges.append(Edge(
            edge_type=EdgeType.DEPENDS_ON,
            source_node_id=fqcn,
            target_node_id=dep_fqcn,
            confidence=Confidence.HIGH,
            extracted_at=now,
        ))

    # uses: Controller → Model
    for model_fqcn in used_models:
        edges.append(Edge(
            edge_type=EdgeType.USES,
            source_node_id=fqcn,
            target_node_id=model_fqcn,
            confidence=Confidence.HIGH,
            extracted_at=now,
        ))

    # renders: Controller → View
    for view_name in rendered_views:
        edges.append(Edge(
            edge_type=EdgeType.RENDERS,
            source_node_id=fqcn,
            target_node_id=view_name,
            confidence=Confidence.HIGH,
            extracted_at=now,
        ))

    return ExtractionResult(
        nodes=[node],
        edges=edges,
        unresolved_log=unresolved,
    )


def extract_controllers_from_dir(directory: str) -> ExtractionResult:
    """
    Scan a directory recursively for PHP files and extract all controllers.
    """
    merged = ExtractionResult()
    for root_dir, _, files in os.walk(directory):
        for fname in files:
            if not fname.endswith(".php"):
                continue
            fpath = os.path.join(root_dir, fname)
            result = extract_controller(fpath)
            merged.nodes.extend(result.nodes)
            merged.edges.extend(result.edges)
            merged.unresolved_log.extend(result.unresolved_log)
    return merged