"""
evaluation/comparison.py

P6 Experiment framework — runs all baseline comparisons and ablation studies.

Baselines (RESEARCH_CONTEXT.md):
  B1 · KG only    : lane_a=True,  lane_b=False, llm=False
  B2 · RAG only   : lane_a=False, lane_b=True,  llm=True
  B3 · KG + LLM   : lane_a=True,  lane_b=False, llm=True
  B4 · Hybrid     : lane_a=True,  lane_b=True,  llm=True  ← proposed

Hypotheses to validate:
  H1: B4 recall    > B1 recall
  H2: B4 precision > B2 precision
  H3: B4 recall    > B3 recall
  H4: B4 hallucination_rate < B2 hallucination_rate

Ablations:
  A1: max_depth ∈ {1, 2, 3, 4}      — validates GS2: depth=3 optimal
  A4: hallucination_rate per baseline — validates L3 effectiveness

Usage:
  from evaluation.comparison import run_all_baselines, run_ablation_a1
  results = run_all_baselines(db_dir, scenarios_dir, provider_name="ollama")
  print(results.hypothesis_report())
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Optional

from evaluation.runner import RunnerConfig, run_evaluation
from evaluation.scorer import EvalSummary


# ---------------------------------------------------------------------------
# Comparison result
# ---------------------------------------------------------------------------

@dataclass
class BaselineResult:
    """Result for one baseline condition."""
    condition:  str          # B1 | B2 | B3 | B4
    ablation:   str
    summary:    EvalSummary


@dataclass
class ComparisonReport:
    """Full comparison across all baselines + hypothesis test results."""
    b1: Optional[BaselineResult] = None  # KG only
    b2: Optional[BaselineResult] = None  # RAG only
    b3: Optional[BaselineResult] = None  # KG + LLM
    b4: Optional[BaselineResult] = None  # Hybrid (proposed)

    def hypothesis_report(self) -> str:
        """
        Print hypothesis validation results.
        H1: B4 recall > B1 recall
        H2: B4 precision > B2 precision
        H3: B4 recall > B3 recall
        H4: B4 hallucination_rate < B2 hallucination_rate
        """
        lines = ["=" * 60, "HYPOTHESIS VALIDATION", "=" * 60]

        def _fmt(br: Optional[BaselineResult]) -> str:
            if br is None: return "NOT RUN"
            s = br.summary
            return (f"P={s.macro_flat_precision:.4f} "
                    f"R={s.macro_flat_recall:.4f} "
                    f"F1={s.macro_flat_f1:.4f} "
                    f"Hall={s.macro_hallucination_rate:.4f}")

        lines.append(f"B1 KG-only  : {_fmt(self.b1)}")
        lines.append(f"B2 RAG-only : {_fmt(self.b2)}")
        lines.append(f"B3 KG+LLM   : {_fmt(self.b3)}")
        lines.append(f"B4 Hybrid   : {_fmt(self.b4)}")
        lines.append("")

        if self.b4 and self.b1:
            h1 = self.b4.summary.macro_flat_recall > self.b1.summary.macro_flat_recall
            lines.append(f"H1 B4 recall > B1 recall : {'✅ SUPPORTED' if h1 else '❌ NOT SUPPORTED'}")
            lines.append(f"   B4={self.b4.summary.macro_flat_recall:.4f} vs B1={self.b1.summary.macro_flat_recall:.4f}")

        if self.b4 and self.b2:
            h2 = self.b4.summary.macro_flat_precision > self.b2.summary.macro_flat_precision
            lines.append(f"H2 B4 precision > B2 precision : {'✅ SUPPORTED' if h2 else '❌ NOT SUPPORTED'}")
            lines.append(f"   B4={self.b4.summary.macro_flat_precision:.4f} vs B2={self.b2.summary.macro_flat_precision:.4f}")

        if self.b4 and self.b3:
            h3 = self.b4.summary.macro_flat_recall > self.b3.summary.macro_flat_recall
            lines.append(f"H3 B4 recall > B3 recall : {'✅ SUPPORTED' if h3 else '❌ NOT SUPPORTED'}")
            lines.append(f"   B4={self.b4.summary.macro_flat_recall:.4f} vs B3={self.b3.summary.macro_flat_recall:.4f}")

        if self.b4 and self.b2:
            h4 = self.b4.summary.macro_hallucination_rate < self.b2.summary.macro_hallucination_rate
            lines.append(f"H4 B4 hallucination < B2 hallucination : {'✅ SUPPORTED' if h4 else '❌ NOT SUPPORTED'}")
            lines.append(f"   B4={self.b4.summary.macro_hallucination_rate:.4f} vs B2={self.b2.summary.macro_hallucination_rate:.4f}")

        lines.append("=" * 60)
        return "\n".join(lines)

    def to_dict(self) -> dict:
        out = {}
        for cond, attr in [("B1","b1"),("B2","b2"),("B3","b3"),("B4","b4")]:
            br = getattr(self, attr)
            if br:
                out[cond] = br.summary.to_dict()
        return out

    def best_f1(self) -> tuple[str, float]:
        """Return (condition_name, f1) for best F1 baseline."""
        candidates = [
            (c, getattr(self, a))
            for c, a in [("B1","b1"),("B2","b2"),("B3","b3"),("B4","b4")]
            if getattr(self, a) is not None
        ]
        best = max(candidates, key=lambda x: x[1].summary.macro_flat_f1)
        return best[0], best[1].summary.macro_flat_f1


@dataclass
class AblationA1Result:
    """Results for A1 ablation: max_depth ∈ {1,2,3,4}."""
    depth_results: dict[int, EvalSummary] = field(default_factory=dict)

    def optimal_depth(self) -> int:
        """Return depth with highest macro F1."""
        return max(self.depth_results, key=lambda d: self.depth_results[d].macro_flat_f1)

    def report_str(self) -> str:
        lines = ["=" * 55, "ABLATION A1 — max_depth sensitivity", "=" * 55]
        for depth in sorted(self.depth_results):
            s = self.depth_results[depth]
            marker = " ← OPTIMAL" if depth == self.optimal_depth() else ""
            lines.append(
                f"  depth={depth}  F1={s.macro_flat_f1:.4f}  "
                f"P={s.macro_flat_precision:.4f}  R={s.macro_flat_recall:.4f}{marker}"
            )
        lines.append("=" * 55)
        return "\n".join(lines)

    def to_dict(self) -> dict:
        return {
            str(d): s.to_dict()
            for d, s in self.depth_results.items()
        }


# ---------------------------------------------------------------------------
# B3 config helper (KG + LLM, no RAG)
# ---------------------------------------------------------------------------

class _B3Config(RunnerConfig):
    """B3: KG traversal + LLM, but no semantic retrieval (Lane B disabled)."""
    def retriever_config(self):
        from m4_retriever.fusion import RetrieverConfig
        cfg = RetrieverConfig.kg_only()
        cfg.max_depth = self.max_depth
        return cfg


# ---------------------------------------------------------------------------
# Main functions
# ---------------------------------------------------------------------------

def run_all_baselines(
    db_dir:         str,
    scenarios_dir:  str,
    provider_name:  str = "stub",
    model_name:     Optional[str] = None,
    runs_per_scenario: int = 1,
    results_dir:    str = "results/",
    log_dir:        str = "logs/",
    ollama_base_url: str = "http://localhost:11434",
    verbose:        bool = False,
) -> ComparisonReport:
    """
    Run all 4 baseline conditions and return ComparisonReport.

    Args:
        db_dir        : indexed project directory (.paassist/)
        scenarios_dir : evaluation scenarios directory
        provider_name : ollama | claude | stub
        runs_per_scenario: ≥3 for variance measurement (RESEARCH_CONTEXT.md)
        results_dir   : save per-baseline JSON results
    """
    report = ComparisonReport()
    os.makedirs(results_dir, exist_ok=True)

    baselines = [
        # (condition, ablation, use_llm, label)
        ("B1", "kg_only",  False, "KG only"),
        ("B2", "rag_only", True,  "RAG only"),
        ("B3", "kg_only",  True,  "KG + LLM"),
        ("B4", "hybrid",   True,  "Hybrid (proposed)"),
    ]

    for condition, ablation, use_llm, label in baselines:
        print(f"\n{'='*55}")
        print(f"Running {condition} — {label}")
        print(f"{'='*55}")

        # B1 uses stub provider (no LLM call, just KG traversal output)
        prov = provider_name if use_llm else "stub"

        cfg = RunnerConfig(
            ablation=ablation,
            provider_name=prov,
            model_name=model_name,
            runs_per_scenario=runs_per_scenario,
            log_dir=os.path.join(log_dir, condition.lower()),
            results_dir=results_dir,
            ollama_base_url=ollama_base_url,
        )
        # B3: override to KG+LLM (no Lane B)
        if condition == "B3":
            cfg.__class__ = _B3Config

        summary = run_evaluation(
            db_dir=db_dir,
            scenarios_dir=scenarios_dir,
            config=cfg,
            verbose=verbose,
        )

        br = BaselineResult(condition=condition, ablation=ablation, summary=summary)
        setattr(report, condition.lower(), br)

        # Save per-baseline JSON
        out_path = os.path.join(results_dir, f"{condition}_{ablation}.json")
        with open(out_path, "w") as f:
            json.dump(summary.to_dict(), f, indent=2)

    # Save comparison report
    comp_path = os.path.join(results_dir, "comparison_report.json")
    with open(comp_path, "w") as f:
        json.dump(report.to_dict(), f, indent=2)

    print("\n" + report.hypothesis_report())
    best_cond, best_f1 = report.best_f1()
    print(f"\n🏆 Best F1: {best_cond} = {best_f1:.4f}")
    print(f"💾 Comparison report: {comp_path}")

    return report


def run_ablation_a1(
    db_dir:         str,
    scenarios_dir:  str,
    provider_name:  str = "stub",
    model_name:     Optional[str] = None,
    depth_values:   list[int] = None,
    results_dir:    str = "results/",
    log_dir:        str = "logs/",
    ollama_base_url: str = "http://localhost:11434",
) -> AblationA1Result:
    """
    A1 Ablation: test max_depth ∈ {1,2,3,4}.
    Validates GS2: depth=3 is optimal.

    Uses hybrid retrieval for all depth values.
    """
    if depth_values is None:
        depth_values = [1, 2, 3, 4]

    result = AblationA1Result()
    os.makedirs(results_dir, exist_ok=True)

    for depth in depth_values:
        print(f"\n--- A1: max_depth={depth} ---")
        cfg = RunnerConfig(
            ablation="hybrid",
            provider_name=provider_name,
            model_name=model_name,
            max_depth=depth,
            log_dir=os.path.join(log_dir, f"a1_depth{depth}"),
            results_dir=results_dir,
            ollama_base_url=ollama_base_url,
        )
        summary = run_evaluation(
            db_dir=db_dir,
            scenarios_dir=scenarios_dir,
            config=cfg,
            verbose=False,
        )
        result.depth_results[depth] = summary

        out_path = os.path.join(results_dir, f"A1_depth{depth}.json")
        with open(out_path, "w") as f:
            json.dump(summary.to_dict(), f, indent=2)

    print("\n" + result.report_str())

    # Save aggregated A1 result
    a1_path = os.path.join(results_dir, "A1_ablation.json")
    with open(a1_path, "w") as f:
        json.dump(result.to_dict(), f, indent=2)
    print(f"💾 A1 ablation: {a1_path}")

    return result


def run_ablation_a4(
    db_dir:         str,
    scenarios_dir:  str,
    provider_name:  str = "stub",
    model_name:     Optional[str] = None,
    results_dir:    str = "results/",
    log_dir:        str = "logs/",
    ollama_base_url: str = "http://localhost:11434",
) -> dict:
    """
    A4 Ablation: hallucination rate per baseline (B2, B3, B4).
    Validates L3 effectiveness.
    Returns {condition: hallucination_rate}.
    """
    print("\n--- A4: Hallucination rate per baseline ---")

    a4_results = {}
    for condition, ablation, use_llm in [
        ("B2", "rag_only", True),
        ("B3", "kg_only",  True),
        ("B4", "hybrid",   True),
    ]:
        prov = provider_name if use_llm else "stub"
        cfg = RunnerConfig(
            ablation=ablation,
            provider_name=prov,
            model_name=model_name,
            log_dir=os.path.join(log_dir, f"a4_{condition.lower()}"),
            results_dir=results_dir,
            ollama_base_url=ollama_base_url,
        )
        if condition == "B3":
            cfg.__class__ = _B3Config

        summary = run_evaluation(
            db_dir=db_dir,
            scenarios_dir=scenarios_dir,
            config=cfg,
            verbose=False,
        )
        a4_results[condition] = summary.macro_hallucination_rate

    # Report
    print("\n--- A4 Hallucination rates ---")
    for cond, rate in a4_results.items():
        print(f"  {cond}: {rate:.4f}")

    h4_supported = a4_results.get("B4", 1.0) < a4_results.get("B2", 0.0)
    print(f"  H4 (B4 < B2): {'✅ SUPPORTED' if h4_supported else '❌ NOT SUPPORTED'}")

    out_path = os.path.join(results_dir, "A4_hallucination.json")
    with open(out_path, "w") as f:
        json.dump(a4_results, f, indent=2)
    print(f"💾 A4 result: {out_path}")

    return a4_results