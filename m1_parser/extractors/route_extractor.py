"""
m1_parser/extractors/route_extractor.py

Extracts RouteNode and dispatches_to Edge objects from Laravel route files.
Handles: web.php, api.php, any file under routes/

Supported patterns:
  - Array syntax:  Route::get('/uri', [Controller::class, 'method'])
  - Chained:       ->name(...), ->middleware(...)
  - Route groups:  Route::prefix()->middleware()->group(function() { ... })
  - Closure routes: logged as UNRESOLVED (known limitation)

Not supported (logged as UNRESOLVED):
  - String syntax: Route::get('/uri', 'Controller@method')
  - app()->bind() / dynamic controller resolution
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import tree_sitter_php
from tree_sitter import Language, Node, Parser

from m2_kg_builder.schema import (
    Confidence, Edge, EdgeType, ExtractionResult, RouteNode,
)

# ---------------------------------------------------------------------------
# Parser singleton
# ---------------------------------------------------------------------------

_LANG = Language(tree_sitter_php.language_php())
_PARSER = Parser(_LANG)

HTTP_METHODS = {"get", "post", "put", "patch", "delete", "options", "any", "match"}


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


# ---------------------------------------------------------------------------
# use-statement map
# ---------------------------------------------------------------------------

def _extract_use_map(root: Node, code: bytes) -> dict[str, str]:
    """Build {ShortName: FQCN} from all use declarations."""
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


# ---------------------------------------------------------------------------
# Tree utilities
# ---------------------------------------------------------------------------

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
# Chain walkers
# ---------------------------------------------------------------------------

def _extract_middleware(call_chain: Node, code: bytes) -> list[str]:
    """Collect all ->middleware([...]) values by walking up the chain."""
    middlewares: list[str] = []
    node = call_chain
    while node is not None:
        if node.type == "member_call_expression":
            children = node.children
            name_nodes = [c for c in children if c.type == "name"]
            if name_nodes and _src(name_nodes[-1], code) == "middleware":
                args = next((c for c in children if c.type == "arguments"), None)
                if args:
                    for s in _find_all(args, "string_content"):
                        val = _src(s, code).strip()
                        if val:
                            middlewares.append(val)
            node = children[0] if children else None
        elif node.type == "scoped_call_expression":
            break
        else:
            node = node.children[0] if node.children else None
    return middlewares


def _extract_route_name(call_chain: Node, code: bytes) -> Optional[str]:
    """Find ->name('route.name') anywhere in the chain."""
    node = call_chain
    while node is not None:
        if node.type == "member_call_expression":
            children = node.children
            name_nodes = [c for c in children if c.type == "name"]
            if name_nodes and _src(name_nodes[-1], code) == "name":
                args = next((c for c in children if c.type == "arguments"), None)
                if args:
                    strings = _find_all(args, "string_content")
                    if strings:
                        return _src(strings[0], code).strip()
            node = children[0] if children else None
        elif node.type == "scoped_call_expression":
            break
        else:
            node = node.children[0] if node.children else None
    return None


def _extract_prefix(call_chain: Node, code: bytes) -> str:
    """Find Route::prefix('admin') anywhere in the chain and return '/admin'."""
    node = call_chain
    while node:
        if node.type == "scoped_call_expression":
            children = node.children
            name_nodes = [c for c in children if c.type == "name"]
            if len(name_nodes) >= 2 and _src(name_nodes[-1], code) == "prefix":
                args = next((c for c in children if c.type == "arguments"), None)
                if args:
                    strings = _find_all(args, "string_content")
                    if strings:
                        val = _src(strings[0], code).strip()
                        return "/" + val if not val.startswith("/") else val
            break
        node = node.children[0] if node.children else None
    return ""


# ---------------------------------------------------------------------------
# Argument extractors
# ---------------------------------------------------------------------------

def _extract_uri(args_node: Node, code: bytes) -> str:
    arg_nodes = [c for c in args_node.children if c.type == "argument"]
    if not arg_nodes:
        return ""
    return _strip_quotes(_src(arg_nodes[0], code).strip())


def _extract_controller_and_method(
    args_node: Node,
    code: bytes,
    use_map: dict[str, str],
) -> tuple[Optional[str], Optional[str], bool]:
    """
    Parse second argument: [Controller::class, 'method'] or function() {...}
    Also handles invokable controllers: Controller::class (single arg, no method).
    Returns (fqcn, method_name, is_closure).
    """
    arg_nodes = [c for c in args_node.children if c.type == "argument"]

    # --- Invokable controller: Route::get('/', IndexController::class) ---
    if len(arg_nodes) == 1:
        only_arg = arg_nodes[0]
        raw = _src(only_arg, code).strip()
        if "::class" in raw:
            class_ref = raw.replace("::class", "").strip()
            fqcn = use_map.get(class_ref, class_ref)
            return fqcn, "__invoke", False
        return None, None, False

    if len(arg_nodes) < 2:
        return None, None, False

    second_arg = arg_nodes[1]

    # Check for closure / anonymous function
    for child in second_arg.children:
        if child.type in ("anonymous_function", "arrow_function"):
            return None, None, True

    # Array syntax: [PostController::class, 'index']
    array_node = _find_first(second_arg, "array_creation_expression")
    if array_node:
        elements = [c for c in array_node.children
                    if c.type == "array_element_initializer"]
        if len(elements) >= 2:
            class_ref = _src(elements[0], code).strip().replace("::class", "").strip()
            method_ref = _strip_quotes(_src(elements[1], code).strip())
            fqcn = use_map.get(class_ref, class_ref)
            return fqcn, method_ref, False

    # Invokable as second arg: Route::post('/path', IndexController::class)
    second_raw = _src(second_arg, code).strip()
    if "::class" in second_raw:
        class_ref = second_raw.replace("::class", "").strip()
        fqcn = use_map.get(class_ref, class_ref)
        return fqcn, "__invoke", False

    return None, None, False


# ---------------------------------------------------------------------------
# Main per-statement extractor
# ---------------------------------------------------------------------------

def _extract_from_statement(
    stmt: Node,
    code: bytes,
    use_map: dict[str, str],
    source_file: str,
    prefix: str = "",
    group_middleware: list[str] | None = None,
) -> tuple[list[RouteNode], list[Edge], list[str]]:

    nodes: list[RouteNode] = []
    edges: list[Edge] = []
    unresolved: list[str] = []
    now = _now_iso()
    gm = group_middleware or []

    call_chain = stmt.children[0] if stmt.children else None
    if call_chain is None:
        return nodes, edges, unresolved

    # ----------------------------------------------------------------
    # Detect Route::group at the outermost member_call_expression level
    # Structure: member_call_expression [chain, ->, name('group'), arguments]
    # ----------------------------------------------------------------
    if call_chain.type == "member_call_expression":
        outer_children = call_chain.children
        outer_names = [c for c in outer_children if c.type == "name"]
        if outer_names and _src(outer_names[-1], code) == "group":
            inner_prefix = _extract_prefix(call_chain, code)
            inner_middleware = _extract_middleware(call_chain, code)
            outer_args = next(
                (c for c in outer_children if c.type == "arguments"), None
            )
            compound = _find_first(outer_args, "compound_statement") if outer_args else None
            if compound:
                for inner_stmt in compound.children:
                    if inner_stmt.type != "expression_statement":
                        continue
                    n, e, u = _extract_from_statement(
                        inner_stmt, code, use_map, source_file,
                        prefix=prefix + inner_prefix,
                        group_middleware=gm + inner_middleware,
                    )
                    nodes.extend(n)
                    edges.extend(e)
                    unresolved.extend(u)
            return nodes, edges, unresolved

    # ----------------------------------------------------------------
    # Standard route: find scoped_call_expression Route::METHOD
    # ----------------------------------------------------------------
    def _find_scoped(node: Node) -> Optional[Node]:
        if node.type == "scoped_call_expression":
            return node
        for child in node.children:
            r = _find_scoped(child)
            if r:
                return r
        return None

    scoped = _find_scoped(call_chain)
    if scoped is None:
        return nodes, edges, unresolved

    sc = scoped.children
    name_nodes = [c for c in sc if c.type == "name"]
    if len(name_nodes) < 2 or _src(name_nodes[0], code) != "Route":
        return nodes, edges, unresolved

    http_method_raw = _src(name_nodes[1], code).lower()

    if http_method_raw in ("prefix", "middleware", "name", "where", "group"):
        return nodes, edges, unresolved
    if http_method_raw not in HTTP_METHODS:
        return nodes, edges, unresolved

    args_node = next((c for c in sc if c.type == "arguments"), None)
    if args_node is None:
        return nodes, edges, unresolved

    uri_raw = _extract_uri(args_node, code)
    full_uri = (prefix + uri_raw) if uri_raw.startswith("/") else (prefix + "/" + uri_raw)
    http_method = http_method_raw.upper()
    pk = f"{http_method}:{full_uri}"

    controller_fqcn, action_method, is_closure = _extract_controller_and_method(
        args_node, code, use_map
    )
    chain_middleware = _extract_middleware(call_chain, code)
    all_middleware = list(dict.fromkeys(gm + chain_middleware))
    route_name = _extract_route_name(call_chain, code)

    if is_closure:
        unresolved.append(
            f"UNRESOLVED [closure-route] {http_method} {full_uri}"
            + (f" name={route_name}" if route_name else "")
            + f" in {source_file}"
        )
        nodes.append(RouteNode(
            node_id=pk, source_file=source_file,
            http_method=http_method, uri=full_uri,
            middleware=all_middleware, route_name=route_name,
            is_closure=True, is_resolvable=False, last_parsed_at=now,
        ))
        return nodes, edges, unresolved

    nodes.append(RouteNode(
        node_id=pk, source_file=source_file,
        http_method=http_method, uri=full_uri,
        controller_class=controller_fqcn, action_method=action_method,
        middleware=all_middleware, route_name=route_name,
        is_closure=False, is_resolvable=controller_fqcn is not None,
        last_parsed_at=now,
    ))

    if controller_fqcn:
        edges.append(Edge(
            edge_type=EdgeType.DISPATCHES_TO,
            source_node_id=pk,
            target_node_id=controller_fqcn,
            confidence=Confidence.HIGH,
            extracted_at=now,
        ))

    return nodes, edges, unresolved


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def extract_routes(file_path: str) -> ExtractionResult:
    """
    Parse a single Laravel route file and return an ExtractionResult
    containing RouteNode objects and dispatches_to Edge objects.
    """
    with open(file_path, "rb") as f:
        code = f.read()

    tree = _PARSER.parse(code)
    root = tree.root_node
    use_map = _extract_use_map(root, code)

    all_nodes: list[RouteNode] = []
    all_edges: list[Edge] = []
    all_unresolved: list[str] = []

    for stmt in root.children:
        if stmt.type != "expression_statement":
            continue
        n, e, u = _extract_from_statement(
            stmt, code, use_map, source_file=file_path
        )
        all_nodes.extend(n)
        all_edges.extend(e)
        all_unresolved.extend(u)

    return ExtractionResult(
        nodes=all_nodes,
        edges=all_edges,
        unresolved_log=all_unresolved,
    )