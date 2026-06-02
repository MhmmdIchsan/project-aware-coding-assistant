"""
m2_kg_builder/schema.py

Dataclass definitions for all KG node types and edges.
Schema is FROZEN — do not modify without supervisor approval.
Ref: RESEARCH_CONTEXT.md > Knowledge Graph Schema (Final — Frozen)

Node PKs:
  - Route      : "{METHOD}:{uri}"            e.g. "GET:/posts"
  - Controller : FQCN                        e.g. "App\\Http\\Controllers\\PostController"
  - Model      : FQCN                        e.g. "App\\Models\\Post"
  - Migration  : filename without .php       e.g. "2024_01_01_000001_create_posts_table"
  - Service    : FQCN                        e.g. "App\\Services\\PostService"
  - View       : dot-notation path           e.g. "posts.index"

Edge types (10, fixed):
  dispatches_to | uses (×2) | depends_on (×2) | renders |
  defined_by    | relates_to | extends | includes
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class NodeType(str, Enum):
    ROUTE      = "Route"
    CONTROLLER = "Controller"
    MODEL      = "Model"
    MIGRATION  = "Migration"
    SERVICE    = "Service"
    VIEW       = "View"


class EdgeType(str, Enum):
    DISPATCHES_TO = "dispatches_to"  # Route → Controller
    USES          = "uses"           # Controller/Service → Model
    DEPENDS_ON    = "depends_on"     # Controller/Service → Service
    RENDERS       = "renders"        # Controller → View
    DEFINED_BY    = "defined_by"     # Model → Migration
    RELATES_TO    = "relates_to"     # Model ↔ Model (bidirectional)
    EXTENDS       = "extends"        # View → View
    INCLUDES      = "includes"       # View → View


class Confidence(str, Enum):
    HIGH   = "HIGH"
    MEDIUM = "MEDIUM"
    LOW    = "LOW"


class RelType(str, Enum):
    """Eloquent relationship types — used on relates_to edges."""
    HAS_MANY         = "hasMany"
    HAS_ONE          = "hasOne"
    BELONGS_TO       = "belongsTo"
    BELONGS_TO_MANY  = "belongsToMany"
    HAS_MANY_THROUGH = "hasManyThrough"
    HAS_ONE_THROUGH  = "hasOneThrough"
    MORPH_MANY       = "morphMany"
    MORPH_TO         = "morphTo"


# ---------------------------------------------------------------------------
# Shared base
# ---------------------------------------------------------------------------

@dataclass
class BaseNode:
    """
    Shared attributes for all node types.
    Ref: RESEARCH_CONTEXT.md > Node Types > Shared attributes
    """
    node_id:       str            # Primary key — format depends on node type
    node_type:     NodeType
    source_file:   str            # Absolute path to source file
    last_parsed_at: Optional[str] = None   # ISO timestamp; filled on parse
    is_resolvable: bool           = True   # False if FQCN/path could not be resolved
    chunk_id:      Optional[str]  = None   # Bridge to vector DB; filled by M3 indexer


# ---------------------------------------------------------------------------
# Node types
# ---------------------------------------------------------------------------

@dataclass
class RouteNode(BaseNode):
    """
    PK format: "{METHOD}:{uri}"  e.g. "GET:/posts"
    Source:    routes/web.php, routes/api.php
    """
    node_type:         NodeType = field(default=NodeType.ROUTE, init=False)
    http_method:       str      = ""          # GET | POST | PUT | PATCH | DELETE
    uri:               str      = ""          # /posts, /posts/{post}, etc.
    controller_class:  Optional[str] = None   # FQCN of controller class
    action_method:     Optional[str] = None   # method name e.g. "index"
    middleware:        list[str] = field(default_factory=list)
    route_name:        Optional[str] = None   # ->name('posts.index')
    is_closure:        bool     = False        # True → UNRESOLVED, log it


@dataclass
class MethodSignature:
    """Lightweight method descriptor used inside Controller and Service nodes."""
    name:       str
    parameters: list[str] = field(default_factory=list)   # raw param strings
    return_type: Optional[str] = None


@dataclass
class ControllerNode(BaseNode):
    """
    PK format: FQCN  e.g. "App\\Http\\Controllers\\PostController"
    Source:    app/Http/Controllers/**/*.php
    """
    node_type:     NodeType = field(default=NodeType.CONTROLLER, init=False)
    class_name:    str      = ""
    namespace:     str      = ""
    file_path:     str      = ""
    methods:       list[MethodSignature] = field(default_factory=list)
    injected_deps: list[str]             = field(default_factory=list)  # FQCNs from constructor


@dataclass
class RelationshipDef:
    """Eloquent relationship found in a Model file."""
    method_name:   str
    rel_type:      RelType
    related_model: str           # FQCN of related model (resolved or raw)
    is_resolved:   bool = True   # False if related class could not be resolved


@dataclass
class ModelNode(BaseNode):
    """
    PK format: FQCN  e.g. "App\\Models\\Post"
    Source:    app/Models/**/*.php
    """
    node_type:     NodeType = field(default=NodeType.MODEL, init=False)
    class_name:    str      = ""
    namespace:     str      = ""
    file_path:     str      = ""
    table_name:    Optional[str]      = None   # from $table property; None if implicit
    fillable:      list[str]          = field(default_factory=list)
    casts:         dict[str, str]     = field(default_factory=dict)
    relationships: list[RelationshipDef] = field(default_factory=list)


@dataclass
class ColumnDef:
    """Single column definition extracted from a migration."""
    name:        str
    col_type:    str           # string, text, integer, foreignId, etc.
    nullable:    bool  = False
    default:     Optional[str] = None


@dataclass
class MigrationNode(BaseNode):
    """
    PK format: filename without .php
      e.g. "2024_01_01_000001_create_posts_table"
    Source:    database/migrations/**/*.php
    """
    node_type:   NodeType = field(default=NodeType.MIGRATION, init=False)
    table_name:  str      = ""         # from Schema::create('table_name')
    operation:   str      = "create"   # create | alter | drop
    columns:     list[ColumnDef] = field(default_factory=list)
    foreign_keys: list[str]      = field(default_factory=list)  # referenced table names


@dataclass
class ServiceNode(BaseNode):
    """
    PK format: FQCN  e.g. "App\\Services\\PostService"
    Source:    app/Services/**/*.php
    """
    node_type:       NodeType = field(default=NodeType.SERVICE, init=False)
    class_name:      str      = ""
    namespace:       str      = ""
    file_path:       str      = ""
    constructor_deps: list[str]             = field(default_factory=list)  # FQCNs
    public_methods:  list[MethodSignature]  = field(default_factory=list)


@dataclass
class ViewNode(BaseNode):
    """
    PK format: dot-notation path  e.g. "posts.index"
    Source:    resources/views/**/*.blade.php
    """
    node_type:  NodeType = field(default=NodeType.VIEW, init=False)
    blade_name: str      = ""   # dot-notation e.g. "posts.index"
    file_path:  str      = ""
    extends:    Optional[str] = None        # @extends('layouts.app') → "layouts.app"
    includes:   list[str]     = field(default_factory=list)  # @include(...) targets
    variables:  list[str]     = field(default_factory=list)  # {{ $var }} extracted names


# Union type alias — useful for type hints throughout the pipeline
AnyNode = RouteNode | ControllerNode | ModelNode | MigrationNode | ServiceNode | ViewNode


# ---------------------------------------------------------------------------
# Edge
# ---------------------------------------------------------------------------

@dataclass
class Edge:
    """
    Represents a directed edge in the Knowledge Graph.

    Properties (frozen schema):
      confidence   : HIGH / MEDIUM / LOW — based on extraction signal strength
      hop_cost     : always 1 (unweighted per GS3)
      rel_type     : only for relates_to edges (Eloquent relationship type)
      extracted_at : ISO timestamp

    Notes:
      - relates_to is the only bidirectional edge.
        Store TWO Edge objects (A→B and B→A) so BFS works from both directions.
      - source_node_id and target_node_id reference node_id (PK) of their nodes.
    """
    edge_type:      EdgeType
    source_node_id: str
    target_node_id: str
    confidence:     Confidence    = Confidence.HIGH
    hop_cost:       int           = 1           # fixed per GS3
    rel_type:       Optional[RelType] = None    # only for EdgeType.RELATES_TO
    extracted_at:   Optional[str] = None        # ISO timestamp


# ---------------------------------------------------------------------------
# Extraction result container
# ---------------------------------------------------------------------------

@dataclass
class ExtractionResult:
    """
    Output of M1 Static Analyzer (a single parse pass over a project).
    Passed to both M2 (KG Builder) and M3 (RAG Indexer).

    unresolved_log: list of human-readable strings describing what could not
                    be resolved (closure routes, app()->make(), interface
                    type-hints, etc.) — written to a separate log file.
    """
    nodes:          list[AnyNode] = field(default_factory=list)
    edges:          list[Edge]    = field(default_factory=list)
    unresolved_log: list[str]     = field(default_factory=list)

    def node_map(self) -> dict[str, AnyNode]:
        """Return {node_id: node} dict for fast lookup."""
        return {n.node_id: n for n in self.nodes}

    def edges_from(self, node_id: str) -> list[Edge]:
        """All edges where source_node_id == node_id."""
        return [e for e in self.edges if e.source_node_id == node_id]

    def edges_to(self, node_id: str) -> list[Edge]:
        """All edges where target_node_id == node_id."""
        return [e for e in self.edges if e.target_node_id == node_id]

    def summary(self) -> str:
        from collections import Counter
        node_counts = Counter(n.node_type.value for n in self.nodes)
        edge_counts = Counter(e.edge_type.value for e in self.edges)
        lines = ["=== Extraction Summary ==="]
        lines.append("Nodes:")
        for k, v in sorted(node_counts.items()):
            lines.append(f"  {k:<15} {v}")
        lines.append(f"  {'TOTAL':<15} {len(self.nodes)}")
        lines.append("Edges:")
        for k, v in sorted(edge_counts.items()):
            lines.append(f"  {k:<15} {v}")
        lines.append(f"  {'TOTAL':<15} {len(self.edges)}")
        lines.append(f"Unresolved: {len(self.unresolved_log)}")
        return "\n".join(lines)