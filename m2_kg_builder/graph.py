"""
m2_kg_builder/graph.py

Knowledge Graph Builder (M2) — NetworkX MultiDiGraph wrapper.

Responsibilities:
  - Ingest ExtractionResult (from M1 + resolvers) into a NetworkX MultiDiGraph
  - Enforce node PK uniqueness (upsert pattern)
  - Expose BFS traversal: forward (impact) and backward (dependency) modes
  - Expose query helpers used by M4 retriever

Design decisions (from RESEARCH_CONTEXT.md):
  - Graph type: nx.MultiDiGraph — NOT DiGraph.
    DiGraph silently overwrites edges with same source+target.
    MultiDiGraph handles multiple edges (e.g. two 'uses' edges from
    Controller and Service to the same Model).
  - BFS max_depth = 3 (fixed, GS2 — deterministic + reproducible)
  - Forward traversal = graph.reverse(copy=False) — zero-cost built-in
  - hop_cost = 1 for all edges (GS3 — unweighted)

Traversal modes (per RESEARCH_CONTEXT.md):
  Mode A — Forward:  "who is impacted if X changes?"
    → reversed edge traversal (reverse graph, then BFS from X)
    → hop 1 = direct impact, hop 2 = indirect, hop 3 = potential
  Mode B — Backward: "what does X depend on?"
    → direct edge traversal (BFS from X on original graph)

Result categories:
  hop 1 → direct   (pasti terdampak)
  hop 2 → indirect (sangat mungkin terdampak)
  hop 3 → potential (perlu dikonfirmasi)
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Optional

import networkx as nx

from m2_kg_builder.schema import (
    AnyNode, Edge, EdgeType, ExtractionResult, NodeType,
)

# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class TraversalResult:
    """
    Output of a single BFS traversal pass.
    Nodes are grouped by hop depth (1, 2, 3).
    """
    source_node_id: str
    mode: str                          # "forward" or "backward"
    direct:   list[str] = field(default_factory=list)   # hop 1
    indirect: list[str] = field(default_factory=list)   # hop 2
    potential: list[str] = field(default_factory=list)  # hop 3
    dependency_chains: dict[str, list[str]] = field(default_factory=dict)
    # {node_id: [source → ... → node_id]}  path from source to each found node

    def all_nodes(self) -> list[str]:
        return self.direct + self.indirect + self.potential

    def by_hop(self) -> dict[int, list[str]]:
        return {1: self.direct, 2: self.indirect, 3: self.potential}


# ---------------------------------------------------------------------------
# KnowledgeGraph
# ---------------------------------------------------------------------------

class KnowledgeGraph:
    """
    Wraps a NetworkX MultiDiGraph.
    Nodes carry all attributes from AnyNode dataclasses.
    Edges carry all attributes from Edge dataclass + a 'key' for MultiDiGraph.

    Usage:
        kg = KnowledgeGraph()
        kg.build(resolved_extraction_result)
        result = kg.traverse_forward("App\\Models\\Post")
    """

    MAX_DEPTH: int = 3   # GS2 — fixed, not adaptive

    def __init__(self) -> None:
        self._graph: nx.MultiDiGraph = nx.MultiDiGraph()
        self._node_map: dict[str, AnyNode] = {}   # PK → AnyNode dataclass

    # ------------------------------------------------------------------
    # Build
    # ------------------------------------------------------------------

    def build(self, result: ExtractionResult) -> None:
        """
        Ingest an ExtractionResult into the graph.
        Idempotent — calling build() again merges (upserts) new data.
        """
        for node in result.nodes:
            self._add_node(node)
        for edge in result.edges:
            self._add_edge(edge)

    def _add_node(self, node: AnyNode) -> None:
        """Upsert a node. If PK exists, update attributes."""
        attrs = self._node_to_attrs(node)
        if self._graph.has_node(node.node_id):
            self._graph.nodes[node.node_id].update(attrs)
        else:
            self._graph.add_node(node.node_id, **attrs)
        self._node_map[node.node_id] = node

    def _add_edge(self, edge: Edge) -> None:
        """
        Add an edge. MultiDiGraph allows parallel edges between same nodes.
        Uses edge_type as part of key to avoid accidental deduplication.
        """
        # Ensure both endpoint nodes exist (as placeholder if needed)
        for nid in (edge.source_node_id, edge.target_node_id):
            if not self._graph.has_node(nid):
                self._graph.add_node(nid, node_id=nid, _placeholder=True)

        attrs = self._edge_to_attrs(edge)
        # Key = edge_type value so we can have:
        #   Controller --[uses]--> Model  AND  Service --[uses]--> same Model
        # on separate edge keys
        key = f"{edge.edge_type.value}"
        self._graph.add_edge(
            edge.source_node_id,
            edge.target_node_id,
            key=key,
            **attrs,
        )

    # ------------------------------------------------------------------
    # Attribute serializers
    # ------------------------------------------------------------------

    @staticmethod
    def _node_to_attrs(node: AnyNode) -> dict[str, Any]:
        attrs: dict[str, Any] = {
            "node_id":       node.node_id,
            "node_type":     node.node_type.value,
            "source_file":   node.source_file,
            "is_resolvable": node.is_resolvable,
            "chunk_id":      node.chunk_id,
            "last_parsed_at": node.last_parsed_at,
        }
        # Type-specific extras (stored flat for easy Cypher-style queries)
        if node.node_type == NodeType.ROUTE:
            attrs.update({
                "http_method":      node.http_method,       # type: ignore[union-attr]
                "uri":              node.uri,               # type: ignore[union-attr]
                "controller_class": node.controller_class,  # type: ignore[union-attr]
                "action_method":    node.action_method,     # type: ignore[union-attr]
                "route_name":       node.route_name,        # type: ignore[union-attr]
                "is_closure":       node.is_closure,        # type: ignore[union-attr]
            })
        elif node.node_type == NodeType.CONTROLLER:
            attrs.update({
                "class_name":    node.class_name,       # type: ignore[union-attr]
                "namespace":     node.namespace,        # type: ignore[union-attr]
                "file_path":     node.file_path,        # type: ignore[union-attr]
                "injected_deps": node.injected_deps,    # type: ignore[union-attr]
            })
        elif node.node_type == NodeType.MODEL:
            attrs.update({
                "class_name": node.class_name,   # type: ignore[union-attr]
                "namespace":  node.namespace,    # type: ignore[union-attr]
                "table_name": node.table_name,   # type: ignore[union-attr]
                "fillable":   node.fillable,     # type: ignore[union-attr]
            })
        elif node.node_type == NodeType.MIGRATION:
            attrs.update({
                "table_name": node.table_name,  # type: ignore[union-attr]
                "operation":  node.operation,   # type: ignore[union-attr]
            })
        elif node.node_type == NodeType.VIEW:
            attrs.update({
                "blade_name": node.blade_name,  # type: ignore[union-attr]
                "file_path":  node.file_path,   # type: ignore[union-attr]
            })
        elif node.node_type == NodeType.SERVICE:
            attrs.update({
                "class_name": node.class_name,  # type: ignore[union-attr]
                "namespace":  node.namespace,   # type: ignore[union-attr]
                "file_path":  node.file_path,   # type: ignore[union-attr]
            })
        return attrs

    @staticmethod
    def _edge_to_attrs(edge: Edge) -> dict[str, Any]:
        return {
            "edge_type":  edge.edge_type.value,
            "confidence": edge.confidence.value,
            "hop_cost":   edge.hop_cost,
            "rel_type":   edge.rel_type.value if edge.rel_type else None,
            "extracted_at": edge.extracted_at,
        }

    # ------------------------------------------------------------------
    # BFS Traversal
    # ------------------------------------------------------------------

    def traverse_forward(
        self,
        node_id: str,
        max_depth: int = MAX_DEPTH,
    ) -> TraversalResult:
        """
        Forward traversal: "who is impacted if node_id changes?"
        Uses reversed graph so edges point from dependents back to dependency.

        Ref: RESEARCH_CONTEXT.md — Mode A Forward:
          reversed edge traversal (graph.reverse(copy=False))
        """
        if not self._graph.has_node(node_id):
            return TraversalResult(source_node_id=node_id, mode="forward")

        reversed_graph = self._graph.reverse(copy=False)
        return self._bfs(
            graph=reversed_graph,
            source=node_id,
            mode="forward",
            max_depth=max_depth,
        )

    def traverse_backward(
        self,
        node_id: str,
        max_depth: int = MAX_DEPTH,
    ) -> TraversalResult:
        """
        Backward traversal: "what does node_id depend on?"
        Uses original graph edges.

        Ref: RESEARCH_CONTEXT.md — Mode B Backward: direct edge traversal
        """
        if not self._graph.has_node(node_id):
            return TraversalResult(source_node_id=node_id, mode="backward")

        return self._bfs(
            graph=self._graph,
            source=node_id,
            mode="backward",
            max_depth=max_depth,
        )

    def _bfs(
        self,
        graph: nx.MultiDiGraph,
        source: str,
        mode: str,
        max_depth: int,
    ) -> TraversalResult:
        """
        BFS from source up to max_depth.
        Returns TraversalResult with nodes bucketed by hop depth.

        queue entries: (node_id, depth, path)
        """
        result = TraversalResult(source_node_id=source, mode=mode)
        visited: set[str] = {source}
        # (node_id, current_depth, path_from_source)
        queue: deque[tuple[str, int, list[str]]] = deque()
        queue.append((source, 0, [source]))

        while queue:
            current, depth, path = queue.popleft()

            if depth >= max_depth:
                continue

            for neighbor in graph.successors(current):
                if neighbor in visited:
                    continue
                visited.add(neighbor)
                hop = depth + 1
                new_path = path + [neighbor]

                if hop == 1:
                    result.direct.append(neighbor)
                elif hop == 2:
                    result.indirect.append(neighbor)
                elif hop == 3:
                    result.potential.append(neighbor)

                result.dependency_chains[neighbor] = new_path
                queue.append((neighbor, hop, new_path))

        return result

    # ------------------------------------------------------------------
    # Query helpers
    # ------------------------------------------------------------------

    def get_node(self, node_id: str) -> Optional[AnyNode]:
        """Return the AnyNode dataclass for a given node_id, or None."""
        return self._node_map.get(node_id)

    def get_node_attrs(self, node_id: str) -> dict[str, Any]:
        """Return raw NetworkX node attribute dict."""
        if not self._graph.has_node(node_id):
            return {}
        return dict(self._graph.nodes[node_id])

    def get_edges_from(self, node_id: str) -> list[dict[str, Any]]:
        """All outgoing edges from node_id as list of attribute dicts."""
        if not self._graph.has_node(node_id):
            return []
        edges = []
        for u, v, key, attrs in self._graph.out_edges(node_id, keys=True, data=True):
            edges.append({"source": u, "target": v, "key": key, **attrs})
        return edges

    def get_edges_to(self, node_id: str) -> list[dict[str, Any]]:
        """All incoming edges to node_id as list of attribute dicts."""
        if not self._graph.has_node(node_id):
            return []
        edges = []
        for u, v, key, attrs in self._graph.in_edges(node_id, keys=True, data=True):
            edges.append({"source": u, "target": v, "key": key, **attrs})
        return edges

    def nodes_by_type(self, node_type: NodeType) -> list[str]:
        """Return list of node_ids for a given NodeType."""
        return [
            nid for nid, attrs in self._graph.nodes(data=True)
            if attrs.get("node_type") == node_type.value
        ]

    def has_node(self, node_id: str) -> bool:
        return self._graph.has_node(node_id)

    def has_edge(
        self,
        source: str,
        target: str,
        edge_type: Optional[EdgeType] = None,
    ) -> bool:
        """Check if edge exists. If edge_type given, checks for that specific type."""
        if not self._graph.has_edge(source, target):
            return False
        if edge_type is None:
            return True
        # Check across all parallel edges
        edges = self._graph[source][target]
        return any(
            attrs.get("edge_type") == edge_type.value
            for attrs in edges.values()
        )

    # ------------------------------------------------------------------
    # Stats
    # ------------------------------------------------------------------

    def stats(self) -> dict[str, Any]:
        """Return graph statistics dict."""
        from collections import Counter
        node_type_counts = Counter(
            attrs.get("node_type", "unknown")
            for _, attrs in self._graph.nodes(data=True)
        )
        edge_type_counts = Counter(
            attrs.get("edge_type", "unknown")
            for _, _, attrs in self._graph.edges(data=True)
        )
        return {
            "total_nodes": self._graph.number_of_nodes(),
            "total_edges": self._graph.number_of_edges(),
            "node_types":  dict(node_type_counts),
            "edge_types":  dict(edge_type_counts),
            "is_directed": self._graph.is_directed(),
            "is_multigraph": self._graph.is_multigraph(),
        }

    def summary(self) -> str:
        s = self.stats()
        lines = ["=== KnowledgeGraph Summary ==="]
        lines.append(f"Nodes: {s['total_nodes']}  Edges: {s['total_edges']}")
        lines.append("Node types:")
        for k, v in sorted(s["node_types"].items()):
            lines.append(f"  {k:<15} {v}")
        lines.append("Edge types:")
        for k, v in sorted(s["edge_types"].items()):
            lines.append(f"  {k:<15} {v}")
        return "\n".join(lines)