"""
m3_indexer/chunker.py

Method-level chunker for the RAG Indexer (M3).

Design decisions (RESEARCH_CONTEXT.md AD3 + RAG Pipeline section):
  - Strategy: Method-level chunking — 1 PHP method = 1 chunk
  - Boundary: Deterministic via PHP AST (tree-sitter), NOT character count
  - Class context prepend: every chunk gets a header
      // [TYPE] node_id
      // [METHOD] method_name
    This prevents method store() from two different controllers
    producing near-identical embeddings.

Fallback per node type (when method-level is not applicable):
  Controller / Service → method-level (multiple independent methods)
  Model               → method-level + property chunk
                        (relationships + $table/$fillable/$casts)
  Migration           → file-level (up() method as single chunk)
  Route               → file-level per route file (declarative, no body)
  View                → file-level per Blade file
                        (strip PHP tags, preserve {{ $var }})

Output: list[Chunk] — each chunk has:
  chunk_id   : deterministic "{node_id}::{method_name}" or "{node_id}::properties"
  node_id    : FK back to KG node
  node_type  : string for context
  method_name: name of the method (or "properties", "file")
  content    : text to embed (header + source code)
  source_file: path to PHP file
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field
from typing import Optional

import tree_sitter_php
from tree_sitter import Language, Node, Parser
from compat import is_valid_path

from m2_kg_builder.schema import AnyNode, NodeType

# ---------------------------------------------------------------------------
# Parser singleton
# ---------------------------------------------------------------------------

_LANG = Language(tree_sitter_php.language_php())
_PARSER = Parser(_LANG)


# ---------------------------------------------------------------------------
# Data structure
# ---------------------------------------------------------------------------

@dataclass
class Chunk:
    """
    A single embeddable text chunk from the codebase.

    chunk_id is deterministic: "{node_id}::{method_name}"
    This allows the KG Builder to write chunk_id back to the node
    without needing to store the full Chunk object.
    """
    chunk_id:    str
    node_id:     str
    node_type:   str
    method_name: str          # "properties" | "file" | actual method name
    content:     str          # text sent to embedding model
    source_file: str
    start_line:  int = 0
    end_line:    int = 0

    @staticmethod
    def make_id(node_id: str, method_name: str) -> str:
        """Deterministic chunk_id — same input always produces same ID."""
        raw = f"{node_id}::{method_name}"
        # Truncate long IDs to keep them manageable
        if len(raw) <= 200:
            return raw
        return raw[:160] + "::" + hashlib.md5(raw.encode()).hexdigest()[:8]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _src(node: Node, code: bytes) -> str:
    return code[node.start_byte:node.end_byte].decode(errors="replace")


def _line_number(code: bytes, byte_offset: int) -> int:
    return code[:byte_offset].count(b"\n") + 1


def _find_all(node: Node, node_type: str) -> list[Node]:
    results = []
    queue = list(node.children)
    while queue:
        cur = queue.pop(0)
        if cur.type == node_type:
            results.append(cur)
        queue.extend(cur.children)
    return results


def _make_header(node_type: str, node_id: str, method_name: str) -> str:
    """
    Prepend class context header before each chunk content.
    Ref: RESEARCH_CONTEXT.md — class context prepend mandatory.
    """
    return f"// [{node_type}] {node_id}\n// [METHOD] {method_name}\n"


# ---------------------------------------------------------------------------
# Method-level chunker (Controller, Service, Model methods)
# ---------------------------------------------------------------------------

def _chunk_php_methods(
    node: AnyNode,
    code: bytes,
) -> list[Chunk]:
    """
    Parse PHP source and extract one Chunk per method declaration.
    """
    tree = _PARSER.parse(code)
    root = tree.root_node
    chunks: list[Chunk] = []

    # Find class body
    class_node = next(
        (c for c in root.children if c.type == "class_declaration"), None
    )
    if class_node is None:
        return chunks

    body = next(
        (c for c in class_node.children if c.type == "declaration_list"), None
    )
    if body is None:
        return chunks

    node_type = node.node_type.value
    node_id = node.node_id

    for member in body.children:
        if member.type != "method_declaration":
            continue

        name_node = next((c for c in member.children if c.type == "name"), None)
        if name_node is None:
            continue
        method_name = _src(name_node, code).strip()

        method_src = _src(member, code)
        header = _make_header(node_type, node_id, method_name)
        content = header + method_src

        chunks.append(Chunk(
            chunk_id=Chunk.make_id(node_id, method_name),
            node_id=node_id,
            node_type=node_type,
            method_name=method_name,
            content=content,
            source_file=node.source_file,
            start_line=_line_number(code, member.start_byte),
            end_line=_line_number(code, member.end_byte),
        ))

    return chunks


# ---------------------------------------------------------------------------
# Property chunk (Model: $table, $fillable, $casts)
# ---------------------------------------------------------------------------

def _chunk_model_properties(node: AnyNode, code: bytes) -> Optional[Chunk]:
    """
    Create a single chunk for Model property declarations:
    $table, $fillable, $casts, $hidden.
    This captures schema info that isn't in any method.
    """
    tree = _PARSER.parse(code)
    root = tree.root_node

    class_node = next(
        (c for c in root.children if c.type == "class_declaration"), None
    )
    if class_node is None:
        return None

    body = next(
        (c for c in class_node.children if c.type == "declaration_list"), None
    )
    if body is None:
        return None

    prop_lines: list[str] = []
    for member in body.children:
        if member.type != "property_declaration":
            continue
        prop_src = _src(member, code).strip()
        # Only include schema-relevant properties
        if any(kw in prop_src for kw in ("$table", "$fillable", "$casts", "$hidden", "$guarded")):
            prop_lines.append(prop_src)

    if not prop_lines:
        return None

    header = _make_header(node.node_type.value, node.node_id, "properties")
    content = header + "\n".join(prop_lines)

    return Chunk(
        chunk_id=Chunk.make_id(node.node_id, "properties"),
        node_id=node.node_id,
        node_type=node.node_type.value,
        method_name="properties",
        content=content,
        source_file=node.source_file,
    )


# ---------------------------------------------------------------------------
# File-level chunkers (Migration, Route, View)
# ---------------------------------------------------------------------------

def _chunk_migration_file(node: AnyNode) -> list[Chunk]:
    """
    Migration: single chunk = entire up() method body.
    Fallback: entire file if up() not found.
    """
    if not node.source_file or not os.path.isfile(node.source_file):
        return []

    with open(node.source_file, "rb") as f:
        code = f.read()

    tree = _PARSER.parse(code)
    root = tree.root_node

    # Find up() method
    for method in _find_all(root, "method_declaration"):
        name_node = next((c for c in method.children if c.type == "name"), None)
        if name_node and _src(name_node, code).strip() == "up":
            method_src = _src(method, code)
            header = _make_header(node.node_type.value, node.node_id, "up")
            return [Chunk(
                chunk_id=Chunk.make_id(node.node_id, "up"),
                node_id=node.node_id,
                node_type=node.node_type.value,
                method_name="up",
                content=header + method_src,
                source_file=node.source_file,
                start_line=_line_number(code, method.start_byte),
                end_line=_line_number(code, method.end_byte),
            )]

    # Fallback: entire file
    file_content = code.decode(errors="replace")
    header = _make_header(node.node_type.value, node.node_id, "file")
    return [Chunk(
        chunk_id=Chunk.make_id(node.node_id, "file"),
        node_id=node.node_id,
        node_type=node.node_type.value,
        method_name="file",
        content=header + file_content,
        source_file=node.source_file,
    )]


def _chunk_route_file(node: AnyNode) -> list[Chunk]:
    """
    Route: single chunk per route file — declarative, no body.
    Content: the entire route file stripped of comments.
    """
    if not node.source_file or not os.path.isfile(node.source_file):
        # Route nodes point to the route file via source_file
        # For individual RouteNode, source_file = route file path
        return []

    with open(node.source_file, "rb") as f:
        code = f.read()

    file_content = code.decode(errors="replace")
    header = _make_header(node.node_type.value, node.node_id, "file")

    return [Chunk(
        chunk_id=Chunk.make_id(node.node_id, "file"),
        node_id=node.node_id,
        node_type=node.node_type.value,
        method_name="file",
        content=header + file_content,
        source_file=node.source_file,
    )]


def _chunk_view_file(node: AnyNode) -> list[Chunk]:
    """
    View: single chunk per Blade file.
    Strip PHP tags but preserve {{ $var }} and @directives for context.
    """
    if not node.source_file or not os.path.isfile(node.source_file):
        # View stub — file doesn't exist yet
        header = _make_header(node.node_type.value, node.node_id, "file")
        content = header + f"[View stub — {node.node_id} — file not yet created]"
        return [Chunk(
            chunk_id=Chunk.make_id(node.node_id, "file"),
            node_id=node.node_id,
            node_type=node.node_type.value,
            method_name="file",
            content=content,
            source_file="",
        )]

    with open(node.source_file, "r", encoding="utf-8", errors="replace") as f:
        raw = f.read()

    # Strip PHP blocks but keep Blade expressions
    cleaned = re.sub(r"<\?php.*?\?>", "", raw, flags=re.DOTALL)
    cleaned = re.sub(r"<\?=.*?\?>", "", cleaned, flags=re.DOTALL)
    # Collapse excess whitespace
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()

    header = _make_header(node.node_type.value, node.node_id, "file")
    return [Chunk(
        chunk_id=Chunk.make_id(node.node_id, "file"),
        node_id=node.node_id,
        node_type=node.node_type.value,
        method_name="file",
        content=header + cleaned,
        source_file=node.source_file,
    )]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def chunk_node(node: AnyNode) -> list[Chunk]:
    """
    Produce chunks for a single KG node according to its type.

    Returns a list of Chunk objects — usually 1, but may be multiple
    for Controller/Service (one per method) or Model (methods + properties).

    Note: View nodes may have empty source_file (stub) — handled by _chunk_view_file.
    Other node types with empty source_file return [] safely.
    """
    nt = node.node_type

    # Controller / Service → method-level
    if nt in (NodeType.CONTROLLER, NodeType.SERVICE):
        if not is_valid_path(node.source_file):
            return []
        with open(node.source_file, "rb") as f:
            code = f.read()
        return _chunk_php_methods(node, code)

    # Model → method-level + property chunk
    elif nt == NodeType.MODEL:
        if not is_valid_path(node.source_file):
            return []
        with open(node.source_file, "rb") as f:
            code = f.read()
        chunks = _chunk_php_methods(node, code)
        prop_chunk = _chunk_model_properties(node, code)
        if prop_chunk:
            chunks.insert(0, prop_chunk)  # properties first
        return chunks

    # Migration → file-level (up() method)
    elif nt == NodeType.MIGRATION:
        return _chunk_migration_file(node)

    # Route → file-level per route file
    elif nt == NodeType.ROUTE:
        return _chunk_route_file(node)

    # View → file-level per Blade file
    elif nt == NodeType.VIEW:
        return _chunk_view_file(node)

    return []


def chunk_all(nodes: list[AnyNode]) -> list[Chunk]:
    """
    Chunk all nodes from an ExtractionResult.
    Deduplicates by chunk_id — if multiple Route nodes share the same
    source_file, only one file-level chunk is produced per file.

    Returns deduplicated list of Chunk objects.
    """
    seen_chunk_ids: set[str] = set()
    all_chunks: list[Chunk] = []

    # For Route nodes: deduplicate by source_file (many routes → same file)
    seen_route_files: set[str] = set()

    for node in nodes:
        if node.node_type == NodeType.ROUTE:
            if node.source_file in seen_route_files:
                continue
            seen_route_files.add(node.source_file)
            # Use the file path as a synthetic node_id for route file chunks
            # so chunk_id is consistent regardless of which Route node triggers it
            from m2_kg_builder.schema import RouteNode
            # Create a file-level chunk with source_file as reference
            chunks = _chunk_route_file(node)
            for chunk in chunks:
                # Normalize route file chunk_id to be file-based
                file_key = os.path.basename(node.source_file).replace(".php", "")
                chunk.chunk_id = Chunk.make_id(f"routes::{file_key}", "file")
                if chunk.chunk_id not in seen_chunk_ids:
                    seen_chunk_ids.add(chunk.chunk_id)
                    all_chunks.append(chunk)
        else:
            chunks = chunk_node(node)
            for chunk in chunks:
                if chunk.chunk_id not in seen_chunk_ids:
                    seen_chunk_ids.add(chunk.chunk_id)
                    all_chunks.append(chunk)

    return all_chunks