"""
evaluation/scorer.py

Evaluation metrics for impact analysis results.

Metrics (RESEARCH_CONTEXT.md — Evaluation Plan):
  Flat P/R/F1    : Set-based, ignore category — PRIMARY metric
  Category-weighted F1 : direct=3, indirect=2, potential=1 — SECONDARY
  Lenient matching : Correct if found in ANY category — PRIMARY
  Strict matching  : Correct only if category matches — ADDITIONAL
  Hallucination rate: items removed by L3 / total LLM output — per baseline
  Macro-average   : Average across all scenarios — FINAL reported number

Ground truth format:
  {
    "direct":   ["node_id_1", ...],
    "indirect": ["node_id_2", ...],
    "potential":["node_id_3", ...]
  }

Prediction format (from ImpactReport):
  Same structure — direct/indirect/potential lists of node_ids
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# Per-scenario score
# ---------------------------------------------------------------------------

@dataclass
class ScenarioScore:
    """Evaluation metrics for one scenario."""
    scenario_id: str

    # Flat (lenient) — PRIMARY
    flat_precision:     float = 0.0
    flat_recall:        float = 0.0
    flat_f1:            float = 0.0

    # Strict (category must match)
    strict_precision:   float = 0.0
    strict_recall:      float = 0.0
    strict_f1:          float = 0.0

    # Category-weighted F1 (direct=3, indirect=2, potential=1)
    weighted_f1:        float = 0.0

    # Hallucination
    hallucinations_removed: int = 0
    total_predicted:        int = 0
    hallucination_rate:     float = 0.0

    # Counts
    gt_total:   int = 0
    pred_total: int = 0
    tp_flat:    int = 0
    fp_flat:    int = 0
    fn_flat:    int = 0

    def to_dict(self) -> dict:
        return {
            "scenario_id":        self.scenario_id,
            "flat_precision":     round(self.flat_precision, 4),
            "flat_recall":        round(self.flat_recall, 4),
            "flat_f1":            round(self.flat_f1, 4),
            "strict_precision":   round(self.strict_precision, 4),
            "strict_recall":      round(self.strict_recall, 4),
            "strict_f1":          round(self.strict_f1, 4),
            "weighted_f1":        round(self.weighted_f1, 4),
            "hallucinations_removed": self.hallucinations_removed,
            "hallucination_rate": round(self.hallucination_rate, 4),
            "gt_total":           self.gt_total,
            "pred_total":         self.pred_total,
            "tp_flat":            self.tp_flat,
            "fp_flat":            self.fp_flat,
            "fn_flat":            self.fn_flat,
        }


# ---------------------------------------------------------------------------
# Macro average
# ---------------------------------------------------------------------------

@dataclass
class EvalSummary:
    """Macro-averaged metrics across all scenarios."""
    ablation:       str = "hybrid"
    model:          str = ""
    scenario_count: int = 0

    macro_flat_precision:   float = 0.0
    macro_flat_recall:      float = 0.0
    macro_flat_f1:          float = 0.0
    macro_strict_f1:        float = 0.0
    macro_weighted_f1:      float = 0.0
    macro_hallucination_rate: float = 0.0

    per_scenario: list[ScenarioScore] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "ablation":               self.ablation,
            "model":                  self.model,
            "scenario_count":         self.scenario_count,
            "macro_flat_precision":   round(self.macro_flat_precision, 4),
            "macro_flat_recall":      round(self.macro_flat_recall, 4),
            "macro_flat_f1":          round(self.macro_flat_f1, 4),
            "macro_strict_f1":        round(self.macro_strict_f1, 4),
            "macro_weighted_f1":      round(self.macro_weighted_f1, 4),
            "macro_hallucination_rate": round(self.macro_hallucination_rate, 4),
            "per_scenario":           [s.to_dict() for s in self.per_scenario],
        }

    def report_str(self) -> str:
        lines = [
            f"{'='*55}",
            f"EVALUATION SUMMARY — {self.ablation.upper()} ({self.model})",
            f"{'='*55}",
            f"Scenarios: {self.scenario_count}",
            f"",
            f"PRIMARY METRICS (flat / lenient):",
            f"  Macro Precision : {self.macro_flat_precision:.4f}",
            f"  Macro Recall    : {self.macro_flat_recall:.4f}",
            f"  Macro F1        : {self.macro_flat_f1:.4f}  ← MAIN RESULT",
            f"",
            f"SECONDARY METRICS:",
            f"  Strict F1       : {self.macro_strict_f1:.4f}",
            f"  Weighted F1     : {self.macro_weighted_f1:.4f}",
            f"  Hallucination   : {self.macro_hallucination_rate:.4f}",
            f"{'='*55}",
        ]
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Scoring functions
# ---------------------------------------------------------------------------

CATEGORY_WEIGHTS = {"direct": 3, "indirect": 2, "potential": 1}


def _prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    """Compute precision, recall, F1 from TP/FP/FN counts."""
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall    = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1        = (2 * precision * recall / (precision + recall)) \
                if (precision + recall) > 0 else 0.0
    return precision, recall, f1


def score_scenario(
    scenario_id: str,
    ground_truth: dict[str, list[str]],
    prediction:   dict[str, list[str]],
    hallucinations_removed: int = 0,
    total_llm_output: int = 0,
) -> ScenarioScore:
    """
    Compute all metrics for a single scenario.

    Args:
        ground_truth: {"direct": [...], "indirect": [...], "potential": [...]}
        prediction:   same structure from ImpactReport
        hallucinations_removed: count from L3 validation
        total_llm_output: total items before L3 (for hallucination rate)
    """
    gt_direct   = set(ground_truth.get("direct", []))
    gt_indirect = set(ground_truth.get("indirect", []))
    gt_potential= set(ground_truth.get("potential", []))
    gt_flat     = gt_direct | gt_indirect | gt_potential

    pred_direct   = set(prediction.get("direct", []))
    pred_indirect = set(prediction.get("indirect", []))
    pred_potential= set(prediction.get("potential", []))
    pred_flat     = pred_direct | pred_indirect | pred_potential

    # --- Flat (lenient) metrics ---
    tp_flat = len(pred_flat & gt_flat)
    fp_flat = len(pred_flat - gt_flat)
    fn_flat = len(gt_flat - pred_flat)
    flat_p, flat_r, flat_f1 = _prf(tp_flat, fp_flat, fn_flat)

    # --- Strict metrics (category must match) ---
    strict_tp = (
        len(pred_direct   & gt_direct)   +
        len(pred_indirect & gt_indirect) +
        len(pred_potential & gt_potential)
    )
    strict_fp = (
        len(pred_direct   - gt_direct)   +
        len(pred_indirect - gt_indirect) +
        len(pred_potential - gt_potential)
    )
    strict_fn = (
        len(gt_direct   - pred_direct)   +
        len(gt_indirect - pred_indirect) +
        len(gt_potential - pred_potential)
    )
    strict_p, strict_r, strict_f1 = _prf(strict_tp, strict_fp, strict_fn)

    # --- Category-weighted F1 ---
    weighted_f1 = _compute_weighted_f1(
        {
            "direct":   (pred_direct,   gt_direct),
            "indirect": (pred_indirect, gt_indirect),
            "potential":(pred_potential,gt_potential),
        }
    )

    # --- Hallucination rate ---
    hall_rate = (hallucinations_removed / total_llm_output
                 if total_llm_output > 0 else 0.0)

    return ScenarioScore(
        scenario_id=scenario_id,
        flat_precision=flat_p,
        flat_recall=flat_r,
        flat_f1=flat_f1,
        strict_precision=strict_p,
        strict_recall=strict_r,
        strict_f1=strict_f1,
        weighted_f1=weighted_f1,
        hallucinations_removed=hallucinations_removed,
        total_predicted=len(pred_flat),
        hallucination_rate=hall_rate,
        gt_total=len(gt_flat),
        pred_total=len(pred_flat),
        tp_flat=tp_flat,
        fp_flat=fp_flat,
        fn_flat=fn_flat,
    )


def _compute_weighted_f1(
    category_pairs: dict[str, tuple[set, set]]
) -> float:
    """
    Weighted F1 across categories.
    weight = CATEGORY_WEIGHTS[cat] / sum(weights)
    """
    total_weight = sum(CATEGORY_WEIGHTS.values())  # 3+2+1 = 6
    weighted_sum = 0.0

    for cat, (pred_set, gt_set) in category_pairs.items():
        w = CATEGORY_WEIGHTS.get(cat, 1)
        tp = len(pred_set & gt_set)
        fp = len(pred_set - gt_set)
        fn = len(gt_set - pred_set)
        _, _, f1 = _prf(tp, fp, fn)
        weighted_sum += (w / total_weight) * f1

    return weighted_sum


def compute_macro_average(
    scores: list[ScenarioScore],
    ablation: str = "hybrid",
    model: str = "",
) -> EvalSummary:
    """Compute macro-averaged metrics across all scenario scores."""
    n = len(scores)
    if n == 0:
        return EvalSummary(ablation=ablation, model=model)

    summary = EvalSummary(
        ablation=ablation,
        model=model,
        scenario_count=n,
        per_scenario=scores,
    )

    summary.macro_flat_precision   = sum(s.flat_precision   for s in scores) / n
    summary.macro_flat_recall      = sum(s.flat_recall      for s in scores) / n
    summary.macro_flat_f1          = sum(s.flat_f1          for s in scores) / n
    summary.macro_strict_f1        = sum(s.strict_f1        for s in scores) / n
    summary.macro_weighted_f1      = sum(s.weighted_f1      for s in scores) / n
    summary.macro_hallucination_rate = sum(s.hallucination_rate for s in scores) / n

    return summary