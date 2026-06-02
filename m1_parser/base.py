"""
m1_parser/base.py

Abstract base class for MVC parsers.
Implements the adapter pattern (AD6 from RESEARCH_CONTEXT.md) —
proves extensibility to other PHP MVC frameworks without implementing them.

Concrete implementations:
  - LaravelParser (laravel.py) — the only implementation in this thesis

Contract: subclasses must implement parse() which runs all 4 extraction passes
and returns a fully resolved ExtractionResult ready for KG Builder ingestion.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from m2_kg_builder.schema import ExtractionResult


class MVCParser(ABC):
    """
    Abstract parser for MVC PHP frameworks.

    Subclasses implement the 4-pass extraction pipeline:
      Pass 1: File discovery — classify files by path convention
      Pass 2: Intra-file AST parsing — extract entities and attributes
      Pass 3: Cross-file resolution — FQCN, $table, view string resolution
      Pass 4: Edge construction — build all edges from resolved references

    Args:
        project_root: Absolute path to the root of the Laravel/MVC project.
    """

    def __init__(self, project_root: str) -> None:
        self.project_root = project_root

    @abstractmethod
    def parse(self) -> ExtractionResult:
        """
        Run the full extraction pipeline on project_root.
        Returns a fully resolved ExtractionResult with all nodes and edges.
        """
        ...

    @abstractmethod
    def supported_framework(self) -> str:
        """Return the framework name this parser handles, e.g. 'Laravel'."""
        ...