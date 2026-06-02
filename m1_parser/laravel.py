"""
m1_parser/laravel.py

LaravelParser — concrete implementation of MVCParser for Laravel projects.

Orchestrates the 4-pass extraction pipeline (RESEARCH_CONTEXT.md order):
  Pass 1: File discovery — classify files by Laravel directory conventions (S1)
  Pass 2: AST parsing — Route → Migration → Model → Controller → Service → View
  Pass 3: Cross-file resolution — FQCN, $table→migration, view string→file
  Pass 4: Edge construction — dispatches_to, uses, depends_on, renders,
                              defined_by, relates_to, extends, includes

Parser order rationale (from RESEARCH_CONTEXT.md):
  Route      — simplest, no dependencies on other parsers
  Migration  — most isolated, no cross-references needed
  Model      — anchor to Migration via $table; relationships need FQCN map
  Controller — most complex: 3 edge types, needs Model + Service FQCNs
  Service    — needs Model FQCNs (not implemented in MVP — logged as stub)
  View       — regex-based, uses @extends/@include (not in MVP scope)

Simplifications in effect (RESEARCH_CONTEXT.md S1–S5):
  S1: Only conventional Laravel directory structure
  S2: Class resolution only via `use` statement
  S3: Service: constructor injection only
  S4: View: only @extends + @include (out of MVP scope)
  S5: Model-Migration link via $table property, not filename pattern
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

from m1_parser.base import MVCParser
from m1_parser.extractors.route_extractor import extract_routes
from m1_parser.extractors.model_extractor import extract_models_from_dir
from m1_parser.extractors.controller_extractor import extract_controllers_from_dir
from m1_parser.resolvers import resolve
from m2_kg_builder.schema import ExtractionResult


class LaravelParser(MVCParser):
    """
    Parses a Laravel project and returns a fully resolved ExtractionResult.

    Directory conventions expected (S1):
      routes/          → web.php, api.php
      app/Models/      → Eloquent model files
      app/Http/Controllers/ → controller files
      app/Services/    → service files (stub — not extracted in MVP)
      database/migrations/  → migration files
      resources/views/ → Blade templates (stub — not in MVP scope)

    Usage:
        parser = LaravelParser('/path/to/laravel/project')
        result = parser.parse()
        # result is ExtractionResult ready for KG Builder
    """

    # Laravel conventional directories (S1)
    ROUTES_DIR      = "routes"
    MODELS_DIR      = "app/Models"
    CONTROLLERS_DIR = "app/Http/Controllers"
    SERVICES_DIR    = "app/Services"        # stub — not in MVP
    MIGRATIONS_DIR  = "database/migrations" # handled by resolver
    VIEWS_DIR       = "resources/views"     # handled by resolver

    def supported_framework(self) -> str:
        return "Laravel"

    def parse(self) -> ExtractionResult:
        """
        Run 4-pass extraction on self.project_root.

        Pass 1: File discovery (implicit — each extractor scans its own dir)
        Pass 2: AST parsing per component type
        Pass 3: Cross-file resolution via resolvers.resolve()
        Pass 4: Edge construction (done inside extractors + resolvers)

        Returns:
            Fully resolved ExtractionResult with all nodes, edges,
            and unresolved_log populated.
        """
        now = datetime.now(timezone.utc).isoformat()
        all_nodes = []
        all_edges = []
        all_unresolved = []

        # ------------------------------------------------------------------
        # Pass 2A — Routes (auto-discover all .php files in routes/)
        # ------------------------------------------------------------------
        routes_dir = os.path.join(self.project_root, self.ROUTES_DIR)
        if os.path.isdir(routes_dir):
            route_files = [
                os.path.join(routes_dir, f)
                for f in sorted(os.listdir(routes_dir))
                if f.endswith(".php") and f not in ("channels.php", "console.php")
            ]
            if not route_files:
                all_unresolved.append(f"SKIP [no-route-files] {routes_dir}")
            for fpath in route_files:
                result = extract_routes(fpath)
                all_nodes.extend(result.nodes)
                all_edges.extend(result.edges)
                all_unresolved.extend(result.unresolved_log)
        else:
            all_unresolved.append(f"SKIP [routes-dir-missing] {routes_dir}")

        # ------------------------------------------------------------------
        # Pass 2B — Models
        # ------------------------------------------------------------------
        models_dir = os.path.join(self.project_root, self.MODELS_DIR)
        if os.path.isdir(models_dir):
            result = extract_models_from_dir(models_dir)
            all_nodes.extend(result.nodes)
            all_edges.extend(result.edges)
            all_unresolved.extend(result.unresolved_log)
        else:
            all_unresolved.append(
                f"SKIP [models-dir-missing] {models_dir}"
            )

        # ------------------------------------------------------------------
        # Pass 2C — Controllers
        # ------------------------------------------------------------------
        controllers_dir = os.path.join(self.project_root, self.CONTROLLERS_DIR)
        if os.path.isdir(controllers_dir):
            result = extract_controllers_from_dir(controllers_dir)
            all_nodes.extend(result.nodes)
            all_edges.extend(result.edges)
            all_unresolved.extend(result.unresolved_log)
        else:
            all_unresolved.append(
                f"SKIP [controllers-dir-missing] {controllers_dir}"
            )

        # ------------------------------------------------------------------
        # Pass 2D — Services (stub — not in MVP scope)
        # ------------------------------------------------------------------
        services_dir = os.path.join(self.project_root, self.SERVICES_DIR)
        if os.path.isdir(services_dir):
            all_unresolved.append(
                f"SKIP [services-not-implemented] {services_dir} "
                f"— Service extractor is out of MVP scope"
            )

        # ------------------------------------------------------------------
        # Pass 3 + 4 — Cross-file resolution + edge construction
        # (Migration parsing + defined_by + reverse relates_to +
        #  view node stubs + dispatches_to validation)
        # ------------------------------------------------------------------
        raw = ExtractionResult(
            nodes=all_nodes,
            edges=all_edges,
            unresolved_log=all_unresolved,
        )
        resolved = resolve(raw, self.project_root)

        return resolved

    def parse_summary(self) -> str:
        """Parse and return a human-readable summary string."""
        result = self.parse()
        from collections import Counter
        nc = Counter(n.node_type.value for n in result.nodes)
        ec = Counter(e.edge_type.value for e in result.edges)
        lines = [
            f"LaravelParser — {self.project_root}",
            f"Nodes ({sum(nc.values())}):",
        ]
        for k, v in sorted(nc.items()):
            lines.append(f"  {k:<15} {v}")
        lines.append(f"Edges ({sum(ec.values())}):")
        for k, v in sorted(ec.items()):
            lines.append(f"  {k:<15} {v}")
        lines.append(f"Unresolved: {len(result.unresolved_log)}")
        return "\n".join(lines)