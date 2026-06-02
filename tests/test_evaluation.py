"""
tests/test_evaluation.py

Tests for evaluation/scorer.py and evaluation/runner.py.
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

from evaluation.scorer import (
    score_scenario, compute_macro_average,
    ScenarioScore, EvalSummary,
    CATEGORY_WEIGHTS,
)
from evaluation.runner import (
    RunnerConfig, load_scenarios, run_evaluation,
)

FIXTURES   = os.path.join(os.path.dirname(__file__), "fixtures")
SCENARIOS  = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "evaluation", "scenarios")
)

# ---------------------------------------------------------------------------
# Shared: pre-built index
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

        _db_dir = tempfile.mkdtemp(prefix="eval_test_")
        vs = VectorStore(persist_dir=os.path.join(_db_dir, "chroma"))
        cmap = vs.upsert_chunks(chunk_all(result.nodes))
        for nid, cid in cmap.items():
            node = kg.get_node(nid)
            if node: node.chunk_id = cid
        with open(os.path.join(_db_dir, "kg.pkl"), "wb") as f:
            pickle.dump({"kg": kg, "chunk_id_map": cmap}, f)
    return _db_dir


# ---------------------------------------------------------------------------
# scorer.py — score_scenario
# ---------------------------------------------------------------------------

def test_perfect_score():
    """Perfect prediction → P=R=F1=1.0."""
    gt   = {"direct": ["A", "B"], "indirect": ["C"], "potential": []}
    pred = {"direct": ["A", "B"], "indirect": ["C"], "potential": []}
    sc = score_scenario("X", gt, pred)
    assert sc.flat_precision == 1.0
    assert sc.flat_recall    == 1.0
    assert sc.flat_f1        == 1.0
    assert sc.tp_flat        == 3
    assert sc.fp_flat        == 0
    assert sc.fn_flat        == 0

def test_zero_score():
    """Completely wrong prediction → P=R=F1=0.0."""
    gt   = {"direct": ["A", "B"], "indirect": ["C"], "potential": []}
    pred = {"direct": ["X", "Y"], "indirect": [],    "potential": []}
    sc = score_scenario("X", gt, pred)
    assert sc.flat_precision == 0.0
    assert sc.flat_recall    == 0.0
    assert sc.flat_f1        == 0.0

def test_empty_prediction():
    """Empty prediction → precision undefined (0), recall=0."""
    gt   = {"direct": ["A"], "indirect": [], "potential": []}
    pred = {"direct": [], "indirect": [], "potential": []}
    sc = score_scenario("X", gt, pred)
    assert sc.flat_precision == 0.0
    assert sc.flat_recall    == 0.0
    assert sc.flat_f1        == 0.0

def test_empty_ground_truth():
    """Empty GT → tp=0 fp=1 fn=0 → precision=0, recall=0/0=0, f1=0."""
    gt   = {"direct": [], "indirect": [], "potential": []}
    pred = {"direct": ["A"], "indirect": [], "potential": []}
    sc = score_scenario("X", gt, pred)
    assert sc.tp_flat == 0
    assert sc.fp_flat == 1
    assert sc.fn_flat == 0
    assert sc.flat_precision == 0.0
    assert sc.flat_recall    == 0.0   # 0/(0+0) → defined as 0
    assert sc.flat_f1        == 0.0

def test_lenient_matching():
    """
    Lenient: correct if in ANY category.
    'A' in pred.indirect but gt.direct → still counts as TP.
    """
    gt   = {"direct": ["A"], "indirect": [],  "potential": []}
    pred = {"direct": [],    "indirect": ["A"], "potential": []}
    sc = score_scenario("X", gt, pred)
    # Flat: A is in both pred_flat and gt_flat → TP
    assert sc.tp_flat == 1
    assert sc.flat_f1 > 0.0

def test_strict_matching():
    """
    Strict: must be in correct category.
    Same A in wrong category → strict TP=0.
    """
    gt   = {"direct": ["A"], "indirect": [],  "potential": []}
    pred = {"direct": [],    "indirect": ["A"], "potential": []}
    sc = score_scenario("X", gt, pred)
    # Strict: A in pred.indirect but gt.direct → strict FP + FN
    assert sc.strict_f1 == 0.0

def test_partial_recall():
    """Predict half of GT → recall=0.5."""
    gt   = {"direct": ["A", "B", "C", "D"], "indirect": [], "potential": []}
    pred = {"direct": ["A", "B"],            "indirect": [], "potential": []}
    sc = score_scenario("X", gt, pred)
    assert abs(sc.flat_recall - 0.5) < 1e-9
    assert sc.flat_precision == 1.0

def test_hallucination_rate():
    """hallucinations_removed / total_output = rate."""
    gt   = {"direct": ["A"], "indirect": [], "potential": []}
    pred = {"direct": ["A"], "indirect": [], "potential": []}
    sc = score_scenario(
        "X", gt, pred,
        hallucinations_removed=2,
        total_llm_output=4,
    )
    assert abs(sc.hallucination_rate - 0.5) < 1e-9

def test_zero_hallucination_rate():
    sc = score_scenario("X", {}, {}, hallucinations_removed=0, total_llm_output=0)
    assert sc.hallucination_rate == 0.0

def test_weighted_f1_nonzero_when_direct_correct():
    """Direct category has weight=3 — even partial direct match gives weighted_f1 > 0."""
    gt   = {"direct": ["A"],         "indirect": ["B", "C"], "potential": ["D"]}
    pred = {"direct": ["A"],         "indirect": [],          "potential": []}
    sc = score_scenario("X", gt, pred)
    assert sc.weighted_f1 > 0.0

def test_category_weights_values():
    assert CATEGORY_WEIGHTS["direct"]   == 3
    assert CATEGORY_WEIGHTS["indirect"] == 2
    assert CATEGORY_WEIGHTS["potential"]== 1

def test_scenario_score_to_dict():
    sc = score_scenario("SC-01", {"direct":["A"]}, {"direct":["A"]})
    d = sc.to_dict()
    assert d["scenario_id"]    == "SC-01"
    assert "flat_f1"           in d
    assert "strict_f1"         in d
    assert "weighted_f1"       in d
    assert "hallucination_rate" in d


# ---------------------------------------------------------------------------
# scorer.py — compute_macro_average
# ---------------------------------------------------------------------------

def test_macro_average_single():
    sc = score_scenario("A", {"direct":["X"]}, {"direct":["X"]})
    summary = compute_macro_average([sc], ablation="hybrid", model="test")
    assert abs(summary.macro_flat_f1 - 1.0) < 1e-9

def test_macro_average_multiple():
    sc1 = score_scenario("A", {"direct":["X"]}, {"direct":["X"]})   # F1=1.0
    sc2 = score_scenario("B", {"direct":["X"]}, {"direct":["Y"]})   # F1=0.0
    summary = compute_macro_average([sc1, sc2])
    assert abs(summary.macro_flat_f1 - 0.5) < 1e-9

def test_macro_average_empty():
    summary = compute_macro_average([])
    assert summary.scenario_count == 0
    assert summary.macro_flat_f1  == 0.0

def test_eval_summary_to_dict():
    sc = score_scenario("A", {}, {})
    summary = compute_macro_average([sc], ablation="kg_only", model="stub")
    d = summary.to_dict()
    assert d["ablation"]             == "kg_only"
    assert "macro_flat_f1"           in d
    assert "macro_hallucination_rate" in d
    assert "per_scenario"            in d

def test_eval_summary_report_str():
    sc = score_scenario("A", {"direct":["X"]}, {"direct":["X"]})
    summary = compute_macro_average([sc])
    s = summary.report_str()
    assert "EVALUATION SUMMARY" in s
    assert "Macro F1" in s
    assert "MAIN RESULT" in s


# ---------------------------------------------------------------------------
# runner.py — load_scenarios
# ---------------------------------------------------------------------------

def test_load_scenarios_count():
    scenarios = load_scenarios(SCENARIOS)
    assert len(scenarios) == 25

def test_load_scenarios_have_required_keys():
    scenarios = load_scenarios(SCENARIOS)
    for sc in scenarios:
        assert "scenario_id"    in sc
        assert "query"          in sc
        assert "source_node_id" in sc
        assert "ground_truth"   in sc

def test_load_scenarios_ground_truth_structure():
    scenarios = load_scenarios(SCENARIOS)
    for sc in scenarios:
        gt = sc["ground_truth"]
        assert "direct"   in gt
        assert "indirect" in gt
        assert "potential" in gt

def test_load_scenarios_types_covered():
    scenarios = load_scenarios(SCENARIOS)
    types = {sc.get("type") for sc in scenarios}
    assert "T1" in types
    assert "T2" in types
    assert "T3" in types
    assert "T4" in types
    assert "T5" in types
    assert "T6" in types

def test_load_scenarios_sorted():
    scenarios = load_scenarios(SCENARIOS)
    ids = [sc["scenario_id"] for sc in scenarios]
    assert ids == sorted(ids)


# ---------------------------------------------------------------------------
# runner.py — RunnerConfig
# ---------------------------------------------------------------------------

def test_runner_config_hybrid():
    cfg = RunnerConfig(ablation="hybrid")
    rc = cfg.retriever_config()
    assert rc.lane_a_enabled is True
    assert rc.lane_b_enabled is True

def test_runner_config_kg_only():
    cfg = RunnerConfig(ablation="kg_only")
    rc = cfg.retriever_config()
    assert rc.lane_a_enabled is True
    assert rc.lane_b_enabled is False

def test_runner_config_rag_only():
    cfg = RunnerConfig(ablation="rag_only")
    rc = cfg.retriever_config()
    assert rc.lane_a_enabled is False
    assert rc.lane_b_enabled is True

def test_runner_config_stub_provider():
    cfg = RunnerConfig(provider_name="stub")
    p = cfg.make_provider()
    assert "stub" in p.model_name()

def test_runner_config_max_depth():
    cfg = RunnerConfig(max_depth=2)
    rc = cfg.retriever_config()
    assert rc.max_depth == 2


# ---------------------------------------------------------------------------
# runner.py — run_evaluation (full integration, offline)
# ---------------------------------------------------------------------------

def test_run_evaluation_returns_summary():
    db = _get_db()
    cfg = RunnerConfig(
        ablation="hybrid",
        provider_name="stub",
        log_dir=os.path.join(db, "logs"),
        results_dir=os.path.join(db, "results"),
    )
    summary = run_evaluation(
        db_dir=db,
        scenarios_dir=SCENARIOS,
        config=cfg,
        verbose=False,
    )
    assert isinstance(summary, EvalSummary)

def test_run_evaluation_25_scenarios():
    db = _get_db()
    cfg = RunnerConfig(provider_name="stub",
                       log_dir=os.path.join(db,"logs"),
                       results_dir=os.path.join(db,"results"))
    summary = run_evaluation(db_dir=db, scenarios_dir=SCENARIOS, config=cfg)
    assert summary.scenario_count == 25

def test_run_evaluation_metrics_in_range():
    db = _get_db()
    cfg = RunnerConfig(provider_name="stub",
                       log_dir=os.path.join(db,"logs"),
                       results_dir=os.path.join(db,"results"))
    summary = run_evaluation(db_dir=db, scenarios_dir=SCENARIOS, config=cfg)
    assert 0.0 <= summary.macro_flat_precision <= 1.0
    assert 0.0 <= summary.macro_flat_recall    <= 1.0
    assert 0.0 <= summary.macro_flat_f1        <= 1.0

def test_run_evaluation_logs_created():
    db = _get_db()
    log_dir = os.path.join(db, "logs_test")
    cfg = RunnerConfig(provider_name="stub",
                       log_dir=log_dir,
                       results_dir=os.path.join(db,"results"))
    run_evaluation(db_dir=db, scenarios_dir=SCENARIOS, config=cfg)
    log_files = list(os.listdir(log_dir)) if os.path.isdir(log_dir) else []
    assert len(log_files) == 25   # one per scenario

def test_run_evaluation_results_saved():
    db = _get_db()
    results_dir = os.path.join(db, "results_test")
    cfg = RunnerConfig(provider_name="stub",
                       log_dir=os.path.join(db,"logs"),
                       results_dir=results_dir)
    run_evaluation(db_dir=db, scenarios_dir=SCENARIOS, config=cfg)
    result_files = list(os.listdir(results_dir)) if os.path.isdir(results_dir) else []
    assert len(result_files) >= 1

def test_run_evaluation_kg_only_ablation():
    db = _get_db()
    cfg = RunnerConfig(ablation="kg_only", provider_name="stub",
                       log_dir=os.path.join(db,"logs"),
                       results_dir=os.path.join(db,"results"))
    summary = run_evaluation(db_dir=db, scenarios_dir=SCENARIOS, config=cfg)
    assert summary.ablation == "kg_only"

def test_run_evaluation_per_scenario_scores():
    db = _get_db()
    cfg = RunnerConfig(provider_name="stub",
                       log_dir=os.path.join(db,"logs"),
                       results_dir=os.path.join(db,"results"))
    summary = run_evaluation(db_dir=db, scenarios_dir=SCENARIOS, config=cfg)
    assert len(summary.per_scenario) == 25
    for sc in summary.per_scenario:
        assert hasattr(sc, "flat_f1")
        assert hasattr(sc, "scenario_id")


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        test_perfect_score,
        test_zero_score,
        test_empty_prediction,
        test_empty_ground_truth,
        test_lenient_matching,
        test_strict_matching,
        test_partial_recall,
        test_hallucination_rate,
        test_zero_hallucination_rate,
        test_weighted_f1_nonzero_when_direct_correct,
        test_category_weights_values,
        test_scenario_score_to_dict,
        test_macro_average_single,
        test_macro_average_multiple,
        test_macro_average_empty,
        test_eval_summary_to_dict,
        test_eval_summary_report_str,
        test_load_scenarios_count,
        test_load_scenarios_have_required_keys,
        test_load_scenarios_ground_truth_structure,
        test_load_scenarios_types_covered,
        test_load_scenarios_sorted,
        test_runner_config_hybrid,
        test_runner_config_kg_only,
        test_runner_config_rag_only,
        test_runner_config_stub_provider,
        test_runner_config_max_depth,
        test_run_evaluation_returns_summary,
        test_run_evaluation_25_scenarios,
        test_run_evaluation_metrics_in_range,
        test_run_evaluation_logs_created,
        test_run_evaluation_results_saved,
        test_run_evaluation_kg_only_ablation,
        test_run_evaluation_per_scenario_scores,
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