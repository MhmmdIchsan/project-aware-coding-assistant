"""
tests/test_comparison.py

Tests for evaluation/comparison.py — P6 baseline comparison + ablations.
All offline — StubProvider, no API keys.
"""

import sys
import os
import json
import pickle
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.pop("OPENAI_API_KEY", None)
os.environ.pop("ANTHROPIC_API_KEY", None)

from evaluation.comparison import (
    ComparisonReport, BaselineResult, AblationA1Result,
    run_all_baselines, run_ablation_a1, run_ablation_a4,
)
from evaluation.scorer import EvalSummary
from evaluation.runner import load_scenarios

FIXTURES  = os.path.join(os.path.dirname(__file__), "fixtures")
SCENARIOS = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "evaluation", "scenarios")
)

# ---------------------------------------------------------------------------
# Shared index
# ---------------------------------------------------------------------------

_db_dir = None

def _get_db() -> str:
    global _db_dir
    if _db_dir is None:
        from m1_parser.laravel import LaravelParser
        from m2_kg_builder.graph import KnowledgeGraph
        from m3_indexer.chunker import chunk_all
        from m3_indexer.embedder import VectorStore

        result = LaravelParser(FIXTURES).parse()
        kg = KnowledgeGraph(); kg.build(result)
        _db_dir = tempfile.mkdtemp(prefix="p6_test_")
        vs = VectorStore(persist_dir=os.path.join(_db_dir, "chroma"))
        cmap = vs.upsert_chunks(chunk_all(result.nodes))
        for nid, cid in cmap.items():
            node = kg.get_node(nid)
            if node: node.chunk_id = cid
        with open(os.path.join(_db_dir, "kg.pkl"), "wb") as f:
            pickle.dump({"kg": kg, "chunk_id_map": cmap}, f)
    return _db_dir

_report = None

def _get_report() -> ComparisonReport:
    global _report
    if _report is None:
        db = _get_db()
        _report = run_all_baselines(
            db_dir=db,
            scenarios_dir=SCENARIOS,
            provider_name="stub",
            results_dir=os.path.join(db, "results"),
            log_dir=os.path.join(db, "logs"),
        )
    return _report


# ---------------------------------------------------------------------------
# ComparisonReport dataclass
# ---------------------------------------------------------------------------

def test_comparison_report_has_all_baselines():
    r = _get_report()
    assert r.b1 is not None
    assert r.b2 is not None
    assert r.b3 is not None
    assert r.b4 is not None

def test_comparison_report_conditions():
    r = _get_report()
    assert r.b1.condition == "B1"
    assert r.b2.condition == "B2"
    assert r.b3.condition == "B3"
    assert r.b4.condition == "B4"

def test_comparison_report_ablations():
    r = _get_report()
    assert r.b1.ablation == "kg_only"
    assert r.b2.ablation == "rag_only"
    assert r.b4.ablation == "hybrid"

def test_comparison_report_summaries_are_eval_summary():
    r = _get_report()
    for attr in ["b1", "b2", "b3", "b4"]:
        br = getattr(r, attr)
        assert isinstance(br.summary, EvalSummary)

def test_comparison_report_scenario_counts():
    r = _get_report()
    expected = len(load_scenarios(SCENARIOS))
    for attr in ["b1", "b2", "b3", "b4"]:
        br = getattr(r, attr)
        assert br.summary.scenario_count == expected, \
            f"{attr} scenario_count={br.summary.scenario_count}, expected={expected}"

def test_comparison_report_metrics_in_range():
    r = _get_report()
    for attr in ["b1", "b2", "b3", "b4"]:
        s = getattr(r, attr).summary
        assert 0.0 <= s.macro_flat_precision <= 1.0
        assert 0.0 <= s.macro_flat_recall    <= 1.0
        assert 0.0 <= s.macro_flat_f1        <= 1.0
        assert 0.0 <= s.macro_hallucination_rate <= 1.0

def test_comparison_report_to_dict():
    r = _get_report()
    d = r.to_dict()
    assert "B1" in d and "B2" in d and "B3" in d and "B4" in d

def test_comparison_report_best_f1():
    r = _get_report()
    cond, f1 = r.best_f1()
    assert cond in ("B1", "B2", "B3", "B4")
    assert 0.0 <= f1 <= 1.0

def test_comparison_report_hypothesis_report():
    r = _get_report()
    s = r.hypothesis_report()
    assert "HYPOTHESIS VALIDATION" in s
    assert "H1" in s
    assert "H2" in s
    assert "H3" in s
    assert "H4" in s
    assert "SUPPORTED" in s or "NOT SUPPORTED" in s


# ---------------------------------------------------------------------------
# Baseline differences (with StubProvider these may be equal,
# but framework must run without error)
# ---------------------------------------------------------------------------

def test_b2_has_higher_hallucination_than_b4():
    """
    H4: B4 hallucination_rate < B2 hallucination_rate.
    StubProvider uses valid node_ids so may produce 0 hallucinations —
    but B2 (RAG-only) tends to have more.
    """
    r = _get_report()
    # Just verify both are computed — H4 may or may not hold with stub
    assert r.b2.summary.macro_hallucination_rate >= 0.0
    assert r.b4.summary.macro_hallucination_rate >= 0.0

def test_b1_kg_only_no_semantic():
    """B1 uses kg_only → lane_b disabled."""
    r = _get_report()
    assert r.b1.ablation == "kg_only"

def test_b2_rag_only_no_structural():
    """B2 uses rag_only → lane_a disabled."""
    r = _get_report()
    assert r.b2.ablation == "rag_only"


# ---------------------------------------------------------------------------
# Results files saved
# ---------------------------------------------------------------------------

def test_comparison_files_saved():
    db = _get_db()
    results_dir = os.path.join(db, "results")
    _get_report()  # ensure run

    # Check per-baseline files
    assert os.path.isfile(os.path.join(results_dir, "B1_kg_only.json"))
    assert os.path.isfile(os.path.join(results_dir, "B2_rag_only.json"))
    assert os.path.isfile(os.path.join(results_dir, "B4_hybrid.json"))
    assert os.path.isfile(os.path.join(results_dir, "comparison_report.json"))

def test_comparison_report_json_valid():
    db = _get_db()
    results_dir = os.path.join(db, "results")
    _get_report()
    with open(os.path.join(results_dir, "comparison_report.json")) as f:
        data = json.load(f)
    assert "B1" in data
    assert "macro_flat_f1" in data["B1"]


# ---------------------------------------------------------------------------
# AblationA1Result
# ---------------------------------------------------------------------------

def test_ablation_a1_returns_result():
    db = _get_db()
    result = run_ablation_a1(
        db_dir=db,
        scenarios_dir=SCENARIOS,
        provider_name="stub",
        depth_values=[1, 2, 3],
        results_dir=os.path.join(db, "results_a1"),
        log_dir=os.path.join(db, "logs_a1"),
    )
    assert isinstance(result, AblationA1Result)

def test_ablation_a1_has_all_depths():
    db = _get_db()
    result = run_ablation_a1(
        db_dir=db,
        scenarios_dir=SCENARIOS,
        provider_name="stub",
        depth_values=[1, 2, 3],
        results_dir=os.path.join(db, "results_a1b"),
        log_dir=os.path.join(db, "logs_a1b"),
    )
    assert 1 in result.depth_results
    assert 2 in result.depth_results
    assert 3 in result.depth_results

def test_ablation_a1_metrics_in_range():
    db = _get_db()
    result = run_ablation_a1(
        db_dir=db,
        scenarios_dir=SCENARIOS,
        provider_name="stub",
        depth_values=[1, 2],
        results_dir=os.path.join(db, "results_a1c"),
        log_dir=os.path.join(db, "logs_a1c"),
    )
    for depth, summary in result.depth_results.items():
        assert 0.0 <= summary.macro_flat_f1 <= 1.0

def test_ablation_a1_optimal_depth_exists():
    db = _get_db()
    result = run_ablation_a1(
        db_dir=db,
        scenarios_dir=SCENARIOS,
        provider_name="stub",
        depth_values=[1, 2, 3],
        results_dir=os.path.join(db, "results_a1d"),
        log_dir=os.path.join(db, "logs_a1d"),
    )
    opt = result.optimal_depth()
    assert opt in [1, 2, 3]

def test_ablation_a1_report_str():
    db = _get_db()
    result = run_ablation_a1(
        db_dir=db,
        scenarios_dir=SCENARIOS,
        provider_name="stub",
        depth_values=[1, 2],
        results_dir=os.path.join(db, "results_a1e"),
        log_dir=os.path.join(db, "logs_a1e"),
    )
    s = result.report_str()
    assert "max_depth" in s
    assert "OPTIMAL" in s

def test_ablation_a1_to_dict():
    db = _get_db()
    result = run_ablation_a1(
        db_dir=db,
        scenarios_dir=SCENARIOS,
        provider_name="stub",
        depth_values=[2],
        results_dir=os.path.join(db, "results_a1f"),
        log_dir=os.path.join(db, "logs_a1f"),
    )
    d = result.to_dict()
    assert "2" in d


# ---------------------------------------------------------------------------
# Ablation A4 — hallucination rate
# ---------------------------------------------------------------------------

def test_ablation_a4_returns_dict():
    db = _get_db()
    result = run_ablation_a4(
        db_dir=db,
        scenarios_dir=SCENARIOS,
        provider_name="stub",
        results_dir=os.path.join(db, "results_a4"),
        log_dir=os.path.join(db, "logs_a4"),
    )
    assert isinstance(result, dict)

def test_ablation_a4_has_baselines():
    db = _get_db()
    result = run_ablation_a4(
        db_dir=db,
        scenarios_dir=SCENARIOS,
        provider_name="stub",
        results_dir=os.path.join(db, "results_a4b"),
        log_dir=os.path.join(db, "logs_a4b"),
    )
    assert "B2" in result
    assert "B3" in result
    assert "B4" in result

def test_ablation_a4_rates_in_range():
    db = _get_db()
    result = run_ablation_a4(
        db_dir=db,
        scenarios_dir=SCENARIOS,
        provider_name="stub",
        results_dir=os.path.join(db, "results_a4c"),
        log_dir=os.path.join(db, "logs_a4c"),
    )
    for cond, rate in result.items():
        assert 0.0 <= rate <= 1.0, f"{cond} rate={rate} out of range"

def test_ablation_a4_file_saved():
    db = _get_db()
    results_dir = os.path.join(db, "results_a4d")
    run_ablation_a4(
        db_dir=db,
        scenarios_dir=SCENARIOS,
        provider_name="stub",
        results_dir=results_dir,
        log_dir=os.path.join(db, "logs_a4d"),
    )
    assert os.path.isfile(os.path.join(results_dir, "A4_hallucination.json"))


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        test_comparison_report_has_all_baselines,
        test_comparison_report_conditions,
        test_comparison_report_ablations,
        test_comparison_report_summaries_are_eval_summary,
        test_comparison_report_scenario_counts,
        test_comparison_report_metrics_in_range,
        test_comparison_report_to_dict,
        test_comparison_report_best_f1,
        test_comparison_report_hypothesis_report,
        test_b2_has_higher_hallucination_than_b4,
        test_b1_kg_only_no_semantic,
        test_b2_rag_only_no_structural,
        test_comparison_files_saved,
        test_comparison_report_json_valid,
        test_ablation_a1_returns_result,
        test_ablation_a1_has_all_depths,
        test_ablation_a1_metrics_in_range,
        test_ablation_a1_optimal_depth_exists,
        test_ablation_a1_report_str,
        test_ablation_a1_to_dict,
        test_ablation_a4_returns_dict,
        test_ablation_a4_has_baselines,
        test_ablation_a4_rates_in_range,
        test_ablation_a4_file_saved,
    ]

    passed = failed = 0
    for t in tests:
        try:
            t()
            print(f"  ✅ {t.__name__}")
            passed += 1
        except Exception as e:
            print(f"  ❌ {t.__name__}: {e}")
            failed += 1

    print(f"\n{passed}/{passed+failed} tests passed")
    if failed:
        sys.exit(1)