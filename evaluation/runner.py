"""
evaluation/runner.py

Evaluation runner — orchestrates running all scenarios against the pipeline
and computing metrics using scorer.py.

Supports:
  - Single ablation run (B1/B2/B3/B4)
  - Multiple runs per scenario (LLM variance measurement)
  - Per-scenario logging (full prompt + response)
  - Output: EvalSummary JSON

Ref: RESEARCH_CONTEXT.md — Evaluation Plan
  Baselines: B1 KG-only, B2 RAG-only, B3 KG+LLM, B4 Hybrid
  Ablations: A1 max_depth, A4 hallucination rate
  Reproducibility: temperature=0, run each condition 3x
"""

from __future__ import annotations

import json
import os
import time
import pickle
from pathlib import Path
from typing import Optional

from m3_indexer.embedder import VectorStore
from m4_retriever.fusion import ContextRetriever, RetrieverConfig
from m5_reasoning.provider import LLMProvider, make_provider
from m5_reasoning.reasoning import ReasoningEngine, ImpactReport
from evaluation.scorer import score_scenario, compute_macro_average, EvalSummary


# ---------------------------------------------------------------------------
# Runner config
# ---------------------------------------------------------------------------

class RunnerConfig:
    """Configuration for a single evaluation run."""

    def __init__(
        self,
        ablation:        str = "hybrid",      # hybrid|kg_only|rag_only
        provider_name:   str = "stub",        # ollama|claude|stub
        model_name:      Optional[str] = None,
        runs_per_scenario: int = 1,           # ≥3 for variance measurement
        max_depth:       int = 3,
        log_dir:         str = "logs/eval/",
        results_dir:     str = "results/",
        ollama_base_url: str = "http://localhost:11434",
    ) -> None:
        self.ablation          = ablation
        self.provider_name     = provider_name
        self.model_name        = model_name
        self.runs_per_scenario = runs_per_scenario
        self.max_depth         = max_depth
        self.log_dir           = log_dir
        self.results_dir       = results_dir
        self.ollama_base_url   = ollama_base_url

    def retriever_config(self) -> RetrieverConfig:
        cfg = {
            "hybrid":  RetrieverConfig.hybrid(),
            "kg_only": RetrieverConfig.kg_only(),
            "rag_only":RetrieverConfig.rag_only(),
        }.get(self.ablation, RetrieverConfig.hybrid())
        cfg.max_depth = self.max_depth
        return cfg

    def make_provider(self) -> LLMProvider:
        kwargs = {}
        if self.provider_name == "ollama":
            kwargs["base_url"] = self.ollama_base_url
        provider = make_provider(
            self.provider_name,
            model=self.model_name,
            **kwargs,
        )
        # Fallback to stub if Ollama unavailable
        if self.provider_name == "ollama" and not provider.is_available():
            print(f"  ⚠ Ollama unavailable — falling back to StubProvider")
            provider = make_provider("stub")
        return provider


# ---------------------------------------------------------------------------
# Scenario loader
# ---------------------------------------------------------------------------

def load_scenarios(scenarios_dir: str) -> list[dict]:
    """Load all scenario JSON files from directory, sorted by scenario_id."""
    path = Path(scenarios_dir)
    files = sorted(path.glob("*.json"))
    scenarios = []
    for f in files:
        with open(f) as fp:
            sc = json.load(fp)
        scenarios.append(sc)
    return scenarios


# ---------------------------------------------------------------------------
# Single scenario runner
# ---------------------------------------------------------------------------

def run_scenario(
    scenario:   dict,
    retriever:  ContextRetriever,
    engine:     ReasoningEngine,
    log_dir:    str,
    run_index:  int = 0,
) -> ImpactReport:
    """
    Run a single scenario and return ImpactReport.
    Logs full prompt + response to log_dir.
    """
    query    = scenario.get("query", "")
    node_id  = scenario.get("source_node_id", "")
    sc_id    = scenario.get("scenario_id", "unknown")

    ctx = retriever.retrieve(query=query, source_node_id=node_id)
    report = engine.analyze(query=query, source_node_id=node_id, context=ctx)

    # Log full prompt + response (reproducibility requirement)
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(
            log_dir, f"{sc_id}_run{run_index:02d}.json"
        )
        log_data = {
            "scenario_id": sc_id,
            "run_index":   run_index,
            "query":       query,
            "node_id":     node_id,
            "report":      report.to_dict(),
        }
        if report.llm_call_log:
            log_data["llm_prompt"]   = report.llm_call_log.prompt
            log_data["llm_response"] = report.llm_call_log.response
            log_data["llm_duration"] = report.llm_call_log.duration_s
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump(log_data, f, indent=2, ensure_ascii=False)

    return report


# ---------------------------------------------------------------------------
# Main evaluation runner
# ---------------------------------------------------------------------------

def run_evaluation(
    db_dir:         str,
    scenarios_dir:  str,
    config:         RunnerConfig,
    verbose:        bool = False,
) -> EvalSummary:
    """
    Run full evaluation against all scenarios.

    Args:
        db_dir        : directory containing kg.pkl + chroma/ (from cli index)
        scenarios_dir : directory containing scenario JSON files
        config        : RunnerConfig
        verbose       : print per-scenario details

    Returns:
        EvalSummary with macro-averaged metrics
    """
    # Load KG + VectorStore
    with open(os.path.join(db_dir, "kg.pkl"), "rb") as f:
        saved = pickle.load(f)
    kg           = saved["kg"]
    chunk_id_map = saved["chunk_id_map"]

    vs = VectorStore(persist_dir=os.path.join(db_dir, "chroma"))

    # Build pipeline
    retriever_cfg = config.retriever_config()
    retriever     = ContextRetriever(kg, vs, chunk_id_map, retriever_cfg)
    provider      = config.make_provider()
    engine        = ReasoningEngine(provider)

    # Load scenarios
    scenarios = load_scenarios(scenarios_dir)
    if not scenarios:
        print(f"No scenarios found in {scenarios_dir}")
        return EvalSummary(ablation=config.ablation)

    print(f"Running {len(scenarios)} scenarios × {config.runs_per_scenario} runs")
    print(f"Ablation: {config.ablation} | Provider: {provider.model_name()}")
    print()

    from evaluation.scorer import ScenarioScore
    all_scores: list[ScenarioScore] = []

    for sc in scenarios:
        sc_id   = sc.get("scenario_id", "?")
        gt      = sc.get("ground_truth", {})

        run_reports: list[ImpactReport] = []
        t0 = time.time()

        for run_i in range(config.runs_per_scenario):
            if config.runs_per_scenario > 1:
                print(f"  → {sc_id} run {run_i+1}/{config.runs_per_scenario}...",
                      end="", flush=True)
            else:
                print(f"  → {sc_id}...", end="", flush=True)
            report = run_scenario(
                scenario=sc,
                retriever=retriever,
                engine=engine,
                log_dir=config.log_dir,
                run_index=run_i,
            )
            run_reports.append(report)
            print(" done", flush=True)

        elapsed = time.time() - t0

        # Average metrics across runs
        run_scores = []
        for report in run_reports:
            pred = {
                "direct":   report.all_node_ids()[:len(report.direct)],
                "indirect": [i.node_id for i in report.indirect],
                "potential":[i.node_id for i in report.potential],
            }
            # Rebuild properly
            pred = {
                "direct":    [i.node_id for i in report.direct],
                "indirect":  [i.node_id for i in report.indirect],
                "potential": [i.node_id for i in report.potential],
            }
            sc_score = score_scenario(
                scenario_id=sc_id,
                ground_truth=gt,
                prediction=pred,
                hallucinations_removed=report.hallucinations_removed,
                total_llm_output=(
                    len(report.direct) + len(report.indirect) +
                    len(report.potential) + report.hallucinations_removed
                ),
            )
            run_scores.append(sc_score)

        # Average across runs
        avg_score = _average_scores(sc_id, run_scores)
        all_scores.append(avg_score)

        # Print per-scenario result
        status = "✅" if avg_score.flat_f1 >= 0.5 else "⚠️ "
        print(
            f"{status} {sc_id:<8} "
            f"P={avg_score.flat_precision:.3f} "
            f"R={avg_score.flat_recall:.3f} "
            f"F1={avg_score.flat_f1:.3f} "
            f"Hall={avg_score.hallucinations_removed} "
            f"({elapsed:.1f}s)"
        )

        if verbose:
            last = run_reports[-1]
            print(f"   GT:   direct={len(gt.get('direct',[]))} indirect={len(gt.get('indirect',[]))} potential={len(gt.get('potential',[]))}")
            print(f"   Pred: direct={len(last.direct)} indirect={len(last.indirect)} potential={len(last.potential)}")

    # Compute macro average
    summary = compute_macro_average(
        scores=all_scores,
        ablation=config.ablation,
        model=provider.model_name(),
    )

    print()
    print(summary.report_str())

    # Save results
    os.makedirs(config.results_dir, exist_ok=True)
    out_path = os.path.join(
        config.results_dir,
        f"eval_{config.ablation}_{int(time.time())}.json"
    )
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary.to_dict(), f, indent=2)
    print(f"\n💾 Results saved: {out_path}")

    return summary


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _average_scores(
    scenario_id: str,
    scores: list,
) -> object:
    """Average multiple run scores into one ScenarioScore."""
    from evaluation.scorer import ScenarioScore
    n = len(scores)
    if n == 0:
        return ScenarioScore(scenario_id=scenario_id)
    if n == 1:
        return scores[0]

    return ScenarioScore(
        scenario_id=scenario_id,
        flat_precision=    sum(s.flat_precision    for s in scores) / n,
        flat_recall=       sum(s.flat_recall       for s in scores) / n,
        flat_f1=           sum(s.flat_f1           for s in scores) / n,
        strict_precision=  sum(s.strict_precision  for s in scores) / n,
        strict_recall=     sum(s.strict_recall     for s in scores) / n,
        strict_f1=         sum(s.strict_f1         for s in scores) / n,
        weighted_f1=       sum(s.weighted_f1       for s in scores) / n,
        hallucinations_removed=int(sum(s.hallucinations_removed for s in scores) / n),
        total_predicted=   int(sum(s.total_predicted for s in scores) / n),
        hallucination_rate=sum(s.hallucination_rate for s in scores) / n,
        gt_total=          scores[0].gt_total,
        pred_total=        int(sum(s.pred_total    for s in scores) / n),
        tp_flat=           int(sum(s.tp_flat       for s in scores) / n),
        fp_flat=           int(sum(s.fp_flat       for s in scores) / n),
        fn_flat=           int(sum(s.fn_flat       for s in scores) / n),
    )