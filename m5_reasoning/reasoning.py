"""
m5_reasoning/reasoning.py

M5 Reasoning Engine — orchestrates prompt construction, LLM call,
response parsing, and hallucination mitigation.

Hallucination mitigation (all 4 layers from RESEARCH_CONTEXT.md):
  L1 — Closed-world system prompt (in prompt.py)
  L2 — Structured JSON output schema (in prompt.py)
  L3 — Post-LLM programmatic validation: remove node_ids not in valid_node_ids
       THIS IS THE MOST CRITICAL LAYER — deterministic, not LLM-dependent
  L4 — Confidence + source tagging per output item

Output: ImpactReport dataclass — JSON-serializable, used by CLI and evaluation.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Optional

from m4_retriever.fusion import MergedContext
from m5_reasoning.provider import LLMProvider, LLMCallLog, StubProvider
from m5_reasoning.prompt import (
    SYSTEM_PROMPT, RETRY_SYSTEM_ADDENDUM,
    build_user_message, build_retry_message,
)


# ---------------------------------------------------------------------------
# ImpactReport data structures
# ---------------------------------------------------------------------------

@dataclass
class ImpactItem:
    """Single impacted component with full context."""
    node_id:          str
    node_type:        str
    reason:           str
    dependency_chain: list[str]
    confidence:       str   = "MEDIUM"
    source:           str   = "structural"   # structural | semantic | both

    def to_dict(self) -> dict:
        return {
            "node_id":          self.node_id,
            "node_type":        self.node_type,
            "reason":           self.reason,
            "dependency_chain": self.dependency_chain,
            "confidence":       self.confidence,
            "source":           self.source,
        }


@dataclass
class ImpactReport:
    """
    Final output of M5 Reasoning Engine.
    JSON-serializable — used by CLI, evaluation runner, and thesis analysis.
    """
    query:          str
    source_node_id: str
    provider:       str
    model:          str

    direct:         list[ImpactItem] = field(default_factory=list)
    indirect:       list[ImpactItem] = field(default_factory=list)
    potential:      list[ImpactItem] = field(default_factory=list)

    reasoning_text: str = ""
    summary:        str = ""

    # Metadata
    hallucinations_removed: int = 0   # L3 count
    llm_call_log:   Optional[LLMCallLog] = None
    parse_attempts: int = 1

    def all_items(self) -> list[ImpactItem]:
        return self.direct + self.indirect + self.potential

    def all_node_ids(self) -> list[str]:
        return [item.node_id for item in self.all_items()]

    def to_dict(self) -> dict:
        return {
            "query":           self.query,
            "source_node_id":  self.source_node_id,
            "provider":        self.provider,
            "model":           self.model,
            "direct":          [i.to_dict() for i in self.direct],
            "indirect":        [i.to_dict() for i in self.indirect],
            "potential":       [i.to_dict() for i in self.potential],
            "reasoning_text":  self.reasoning_text,
            "summary":         self.summary,
            "hallucinations_removed": self.hallucinations_removed,
            "parse_attempts":  self.parse_attempts,
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)

    def summary_str(self) -> str:
        return (
            f"ImpactReport: {self.source_node_id}\n"
            f"  Direct  : {len(self.direct)}\n"
            f"  Indirect: {len(self.indirect)}\n"
            f"  Potential: {len(self.potential)}\n"
            f"  Total   : {len(self.all_items())}\n"
            f"  Hallucinations removed (L3): {self.hallucinations_removed}\n"
            f"  Model   : {self.model}\n"
            f"  Summary : {self.summary}"
        )


# ---------------------------------------------------------------------------
# JSON parsing helpers
# ---------------------------------------------------------------------------

def _extract_json(text: str) -> Optional[dict]:
    """
    Try to extract JSON from LLM response.
    Handles: pure JSON, JSON in markdown code blocks, JSON with preamble text.
    """
    # Strip markdown code fences
    text = re.sub(r"```(?:json)?\s*", "", text)
    text = re.sub(r"```\s*$", "", text, flags=re.MULTILINE)
    text = text.strip()

    # Try direct parse
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Try to find JSON object in text
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass

    return None


def _parse_impact_items(raw_list: list, category: str) -> list[ImpactItem]:
    """Parse a list of raw dicts into ImpactItem objects."""
    items = []
    for raw in raw_list:
        if not isinstance(raw, dict):
            continue
        node_id = raw.get("node_id", "").strip()
        if not node_id:
            continue
        items.append(ImpactItem(
            node_id=node_id,
            node_type=raw.get("node_type", "Unknown"),
            reason=raw.get("reason", ""),
            dependency_chain=raw.get("dependency_chain", [node_id]),
            confidence=raw.get("confidence", "MEDIUM"),
            source=raw.get("source", "structural"),
        ))
    return items


# ---------------------------------------------------------------------------
# L3 — Programmatic validation (most critical layer)
# ---------------------------------------------------------------------------

def _apply_l3_validation(
    report: ImpactReport,
    valid_node_ids: set[str],
) -> ImpactReport:
    """
    L3: Remove any ImpactItem whose node_id is NOT in valid_node_ids.
    Also clean dependency_chains — remove invalid node_ids from chains.

    This is deterministic and does not depend on LLM behavior.
    All removed items are counted in hallucinations_removed.
    """
    removed = 0

    def filter_items(items: list[ImpactItem]) -> list[ImpactItem]:
        nonlocal removed
        valid = []
        for item in items:
            if item.node_id not in valid_node_ids:
                removed += 1
                continue
            # Clean dependency_chain — keep only valid node_ids in chain
            item.dependency_chain = [
                nid for nid in item.dependency_chain
                if nid in valid_node_ids or nid == report.source_node_id
            ]
            valid.append(item)
        return valid

    report.direct   = filter_items(report.direct)
    report.indirect = filter_items(report.indirect)
    report.potential= filter_items(report.potential)
    report.hallucinations_removed = removed

    return report


# ---------------------------------------------------------------------------
# L4 — Source tagging
# ---------------------------------------------------------------------------

def _apply_l4_tagging(
    report: ImpactReport,
    structural_node_ids: set[str],
    semantic_node_ids: set[str],
) -> ImpactReport:
    """
    L4: Tag each item with source=structural|semantic|both
    based on which retrieval lane surfaced it.
    """
    for item in report.all_items():
        in_structural = item.node_id in structural_node_ids
        in_semantic   = item.node_id in semantic_node_ids
        if in_structural and in_semantic:
            item.source = "both"
        elif in_structural:
            item.source = "structural"
        else:
            item.source = "semantic"
    return report


# ---------------------------------------------------------------------------
# Reasoning Engine
# ---------------------------------------------------------------------------

class ReasoningEngine:
    """
    M5 Reasoning Engine.

    Orchestrates:
      1. Prompt construction (L1 + L2)
      2. LLM call (with retry on invalid JSON)
      3. L3 post-LLM validation (programmatic, deterministic)
      4. L4 source tagging
      5. ImpactReport construction

    Usage:
        engine = ReasoningEngine(provider=OllamaProvider())
        report = engine.analyze(query, source_node_id, merged_context)
    """

    MAX_RETRIES = 2

    def __init__(self, provider: LLMProvider) -> None:
        self._provider = provider

    def analyze(
        self,
        query: str,
        source_node_id: str,
        context: MergedContext,
    ) -> ImpactReport:
        """
        Run full impact analysis pipeline.

        Args:
            query          : natural language change description
            source_node_id : KG node_id of the changed component
            context        : MergedContext from M4 ContextRetriever

        Returns:
            ImpactReport with L3-validated, L4-tagged results
        """
        # Build prompts
        user_message = build_user_message(query, source_node_id, context)
        system_prompt = SYSTEM_PROMPT

        # LLM call with retry
        raw_response = ""
        last_log: Optional[LLMCallLog] = None
        parse_attempts = 0
        parsed: Optional[dict] = None

        for attempt in range(self.MAX_RETRIES + 1):
            parse_attempts = attempt + 1
            try:
                if attempt == 0:
                    raw_response, last_log = self._provider.complete(
                        system_prompt=system_prompt,
                        user_message=user_message,
                        temperature=0.0,
                    )
                else:
                    # Retry with schema reminder (L2 reinforcement)
                    retry_system = system_prompt + RETRY_SYSTEM_ADDENDUM
                    retry_user = build_retry_message(user_message, raw_response)
                    raw_response, last_log = self._provider.complete(
                        system_prompt=retry_system,
                        user_message=retry_user,
                        temperature=0.0,
                    )

                parsed = _extract_json(raw_response)
                if parsed is not None:
                    break

            except Exception as e:
                if attempt == self.MAX_RETRIES:
                    # Return empty report with error logged
                    return self._empty_report(
                        query, source_node_id, context, str(e), parse_attempts
                    )

        if parsed is None:
            return self._empty_report(
                query, source_node_id, context,
                "Failed to parse JSON after retries", parse_attempts
            )

        # Build ImpactReport from parsed JSON
        report = ImpactReport(
            query=query,
            source_node_id=source_node_id,
            provider=self._provider.model_name().split("/")[0],
            model=self._provider.model_name(),
            direct=_parse_impact_items(parsed.get("direct", []), "direct"),
            indirect=_parse_impact_items(parsed.get("indirect", []), "indirect"),
            potential=_parse_impact_items(parsed.get("potential", []), "potential"),
            reasoning_text=parsed.get("reasoning_text", ""),
            summary=parsed.get("summary", ""),
            llm_call_log=last_log,
            parse_attempts=parse_attempts,
        )

        # L3 — programmatic validation (most critical)
        valid_ids = context.valid_node_ids()
        valid_ids.add(source_node_id)
        report = _apply_l3_validation(report, valid_ids)

        # L4 — source tagging
        structural_ids = {c.node_id for c in context.lane_a_chunks}
        semantic_ids   = {c.node_id for c in context.lane_b_chunks}
        report = _apply_l4_tagging(report, structural_ids, semantic_ids)

        return report

    def _empty_report(
        self,
        query: str,
        source_node_id: str,
        context: MergedContext,
        error: str,
        attempts: int,
    ) -> ImpactReport:
        return ImpactReport(
            query=query,
            source_node_id=source_node_id,
            provider=self._provider.model_name().split("/")[0],
            model=self._provider.model_name(),
            reasoning_text=f"Analysis failed: {error}",
            summary="Analysis could not be completed.",
            parse_attempts=attempts,
        )