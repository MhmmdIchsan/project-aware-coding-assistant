"""
tests/test_cli.py

Tests for cli.py — index, analyze, info, evaluate commands.
Uses Click's CliRunner for isolated testing without subprocess.
All offline — StubProvider + stub embedding (no API keys needed).
"""

import sys
import os
import json
import tempfile
import shutil

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.pop("OPENAI_API_KEY", None)
os.environ.pop("ANTHROPIC_API_KEY", None)

from click.testing import CliRunner
from cli import cli

FIXTURES  = os.path.join(os.path.dirname(__file__), "fixtures")
SCENARIOS = os.path.join(os.path.dirname(__file__), "..", "evaluation", "scenarios")
SCENARIOS = os.path.normpath(SCENARIOS)


# ---------------------------------------------------------------------------
# Shared: indexed project (built once per module)
# ---------------------------------------------------------------------------

_tmp_db = None

def _get_db() -> str:
    global _tmp_db
    if _tmp_db is None:
        _tmp_db = tempfile.mkdtemp(prefix="paassist_test_")
        runner = CliRunner()
        result = runner.invoke(cli, [
            "index", FIXTURES,
            "--db-dir", _tmp_db,
            "--config", "config.yaml",
        ])
        assert result.exit_code == 0, f"index failed:\n{result.output}"
    return _tmp_db


# ---------------------------------------------------------------------------
# index command
# ---------------------------------------------------------------------------

def test_index_exit_zero():
    db = tempfile.mkdtemp(prefix="paassist_idx_")
    runner = CliRunner()
    result = runner.invoke(cli, ["index", FIXTURES, "--db-dir", db])
    assert result.exit_code == 0, result.output

def test_index_creates_meta_file():
    db = tempfile.mkdtemp(prefix="paassist_idx_")
    runner = CliRunner()
    runner.invoke(cli, ["index", FIXTURES, "--db-dir", db])
    assert os.path.isfile(os.path.join(db, "index_meta.json"))

def test_index_creates_kg_pickle():
    db = tempfile.mkdtemp(prefix="paassist_idx_")
    runner = CliRunner()
    runner.invoke(cli, ["index", FIXTURES, "--db-dir", db])
    assert os.path.isfile(os.path.join(db, "kg.pkl"))

def test_index_meta_has_required_keys():
    db = tempfile.mkdtemp(prefix="paassist_idx_")
    runner = CliRunner()
    runner.invoke(cli, ["index", FIXTURES, "--db-dir", db])
    with open(os.path.join(db, "index_meta.json")) as f:
        meta = json.load(f)
    assert "nodes"     in meta
    assert "edges"     in meta
    assert "chunks"    in meta
    assert "indexed_at" in meta

def test_index_nonzero_nodes():
    db = tempfile.mkdtemp(prefix="paassist_idx_")
    runner = CliRunner()
    runner.invoke(cli, ["index", FIXTURES, "--db-dir", db])
    with open(os.path.join(db, "index_meta.json")) as f:
        meta = json.load(f)
    assert meta["nodes"] > 0
    assert meta["edges"] > 0
    assert meta["chunks"] > 0

def test_index_output_mentions_nodes_edges():
    db = tempfile.mkdtemp(prefix="paassist_idx_")
    runner = CliRunner()
    result = runner.invoke(cli, ["index", FIXTURES, "--db-dir", db])
    assert "Nodes" in result.output
    assert "Edges" in result.output

def test_index_verbose_shows_unresolved():
    db = tempfile.mkdtemp(prefix="paassist_idx_")
    runner = CliRunner()
    result = runner.invoke(cli, [
        "index", FIXTURES, "--db-dir", db, "--verbose"
    ])
    assert "Unresolved" in result.output

def test_index_stub_embedding_warning():
    """Without OPENAI_API_KEY, stub warning must appear."""
    db = tempfile.mkdtemp(prefix="paassist_idx_")
    runner = CliRunner(env={"OPENAI_API_KEY": ""})
    result = runner.invoke(cli, ["index", FIXTURES, "--db-dir", db])
    assert "stub embedding" in result.output.lower() or \
           "OPENAI_API_KEY" in result.output


# ---------------------------------------------------------------------------
# info command
# ---------------------------------------------------------------------------

def test_info_exit_zero():
    db = _get_db()
    runner = CliRunner()
    result = runner.invoke(cli, ["info", FIXTURES, "--db-dir", db])
    assert result.exit_code == 0, result.output

def test_info_shows_project_path():
    db = _get_db()
    runner = CliRunner()
    result = runner.invoke(cli, ["info", FIXTURES, "--db-dir", db])
    assert "fixtures" in result.output.lower() or FIXTURES in result.output

def test_info_shows_node_count():
    db = _get_db()
    runner = CliRunner()
    result = runner.invoke(cli, ["info", FIXTURES, "--db-dir", db])
    assert "Nodes" in result.output

def test_info_shows_chunk_count():
    db = _get_db()
    runner = CliRunner()
    result = runner.invoke(cli, ["info", FIXTURES, "--db-dir", db])
    assert "Chunks" in result.output

def test_info_no_index_exits_nonzero():
    runner = CliRunner()
    result = runner.invoke(cli, ["info", FIXTURES, "--db-dir", "/nonexistent/path"])
    assert result.exit_code != 0


# ---------------------------------------------------------------------------
# analyze command
# ---------------------------------------------------------------------------

def test_analyze_exit_zero():
    db = _get_db()
    runner = CliRunner()
    result = runner.invoke(cli, [
        "analyze", FIXTURES,
        "--query", "What happens if I rename the posts table?",
        "--node-id", "App\\Models\\Post",
        "--provider", "stub",
        "--db-dir", db,
    ])
    assert result.exit_code == 0, result.output

def test_analyze_shows_impact_report():
    db = _get_db()
    runner = CliRunner()
    result = runner.invoke(cli, [
        "analyze", FIXTURES,
        "--query", "Rename posts table",
        "--node-id", "App\\Models\\Post",
        "--provider", "stub",
        "--db-dir", db,
    ])
    assert "IMPACT ANALYSIS REPORT" in result.output

def test_analyze_shows_changed_node():
    db = _get_db()
    runner = CliRunner()
    result = runner.invoke(cli, [
        "analyze", FIXTURES,
        "--query", "q",
        "--node-id", "App\\Models\\Post",
        "--provider", "stub",
        "--db-dir", db,
    ])
    assert "App\\Models\\Post" in result.output

def test_analyze_saves_json_report():
    db = _get_db()
    tmp_out = os.path.join(tempfile.mkdtemp(), "report.json")
    runner = CliRunner()
    result = runner.invoke(cli, [
        "analyze", FIXTURES,
        "--query", "Test query",
        "--node-id", "App\\Models\\Post",
        "--provider", "stub",
        "--db-dir", db,
        "--output", tmp_out,
    ])
    assert result.exit_code == 0, result.output
    assert os.path.isfile(tmp_out)

def test_analyze_json_report_valid():
    db = _get_db()
    tmp_out = os.path.join(tempfile.mkdtemp(), "report.json")
    runner = CliRunner()
    runner.invoke(cli, [
        "analyze", FIXTURES,
        "--query", "Test query",
        "--node-id", "App\\Models\\Post",
        "--provider", "stub",
        "--db-dir", db,
        "--output", tmp_out,
    ])
    with open(tmp_out) as f:
        data = json.load(f)
    assert "direct"   in data
    assert "indirect" in data
    assert "potential" in data
    assert "reasoning_text" in data
    assert "hallucinations_removed" in data

def test_analyze_verbose_shows_context():
    db = _get_db()
    runner = CliRunner()
    result = runner.invoke(cli, [
        "analyze", FIXTURES,
        "--query", "q",
        "--node-id", "App\\Models\\Post",
        "--provider", "stub",
        "--db-dir", db,
        "--verbose",
    ])
    assert "Retrieved context" in result.output or "Lane A" in result.output

def test_analyze_ablation_kg_only():
    db = _get_db()
    runner = CliRunner()
    result = runner.invoke(cli, [
        "analyze", FIXTURES,
        "--query", "q",
        "--node-id", "App\\Models\\Post",
        "--provider", "stub",
        "--ablation", "kg_only",
        "--db-dir", db,
    ])
    assert result.exit_code == 0

def test_analyze_ablation_rag_only():
    db = _get_db()
    runner = CliRunner()
    result = runner.invoke(cli, [
        "analyze", FIXTURES,
        "--query", "q",
        "--node-id", "App\\Models\\Post",
        "--provider", "stub",
        "--ablation", "rag_only",
        "--db-dir", db,
    ])
    assert result.exit_code == 0

def test_analyze_no_index_exits_nonzero():
    runner = CliRunner()
    result = runner.invoke(cli, [
        "analyze", FIXTURES,
        "--query", "q",
        "--node-id", "App\\Models\\Post",
        "--provider", "stub",
        "--db-dir", "/nonexistent",
    ])
    assert result.exit_code != 0

def test_analyze_shows_hallucinations_count():
    db = _get_db()
    runner = CliRunner()
    result = runner.invoke(cli, [
        "analyze", FIXTURES,
        "--query", "q",
        "--node-id", "App\\Models\\Post",
        "--provider", "stub",
        "--db-dir", db,
    ])
    assert "Hallucinations removed" in result.output

def test_analyze_backward_mode():
    db = _get_db()
    runner = CliRunner()
    result = runner.invoke(cli, [
        "analyze", FIXTURES,
        "--query", "What does PostController depend on?",
        "--node-id", "App\\Http\\Controllers\\PostController",
        "--mode", "backward",
        "--provider", "stub",
        "--db-dir", db,
    ])
    assert result.exit_code == 0
    assert "backward" in result.output


# ---------------------------------------------------------------------------
# evaluate command
# ---------------------------------------------------------------------------

def test_evaluate_exit_zero():
    if not os.path.isdir(SCENARIOS):
        return  # skip if no scenarios
    db = _get_db()
    runner = CliRunner()
    tmp_out = os.path.join(tempfile.mkdtemp(), "eval.json")
    result = runner.invoke(cli, [
        "evaluate", FIXTURES,
        "--scenarios", SCENARIOS,
        "--ablation", "hybrid",
        "--provider", "stub",
        "--db-dir", db,
        "--output", tmp_out,
    ])
    assert result.exit_code == 0, result.output

def test_evaluate_shows_macro_average():
    if not os.path.isdir(SCENARIOS):
        return
    db = _get_db()
    runner = CliRunner()
    tmp_out = os.path.join(tempfile.mkdtemp(), "eval.json")
    result = runner.invoke(cli, [
        "evaluate", FIXTURES,
        "--scenarios", SCENARIOS,
        "--provider", "stub",
        "--db-dir", db,
        "--output", tmp_out,
    ])
    assert "MACRO AVERAGE" in result.output

def test_evaluate_json_output_has_required_keys():
    if not os.path.isdir(SCENARIOS):
        return
    db = _get_db()
    runner = CliRunner()
    tmp_out = os.path.join(tempfile.mkdtemp(), "eval.json")
    runner.invoke(cli, [
        "evaluate", FIXTURES,
        "--scenarios", SCENARIOS,
        "--provider", "stub",
        "--db-dir", db,
        "--output", tmp_out,
    ])
    with open(tmp_out) as f:
        data = json.load(f)
    assert "macro_f1"       in data
    assert "macro_precision" in data
    assert "macro_recall"   in data
    assert "scenarios"      in data
    assert len(data["scenarios"]) >= 1

def test_evaluate_scenario_has_metrics():
    if not os.path.isdir(SCENARIOS):
        return
    db = _get_db()
    runner = CliRunner()
    tmp_out = os.path.join(tempfile.mkdtemp(), "eval.json")
    runner.invoke(cli, [
        "evaluate", FIXTURES,
        "--scenarios", SCENARIOS,
        "--provider", "stub",
        "--db-dir", db,
        "--output", tmp_out,
    ])
    with open(tmp_out) as f:
        data = json.load(f)
    sc = data["scenarios"][0]
    assert "precision" in sc
    assert "recall"    in sc
    assert "f1"        in sc
    assert "gt_count"  in sc


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        test_index_exit_zero,
        test_index_creates_meta_file,
        test_index_creates_kg_pickle,
        test_index_meta_has_required_keys,
        test_index_nonzero_nodes,
        test_index_output_mentions_nodes_edges,
        test_index_verbose_shows_unresolved,
        test_index_stub_embedding_warning,
        test_info_exit_zero,
        test_info_shows_project_path,
        test_info_shows_node_count,
        test_info_shows_chunk_count,
        test_info_no_index_exits_nonzero,
        test_analyze_exit_zero,
        test_analyze_shows_impact_report,
        test_analyze_shows_changed_node,
        test_analyze_saves_json_report,
        test_analyze_json_report_valid,
        test_analyze_verbose_shows_context,
        test_analyze_ablation_kg_only,
        test_analyze_ablation_rag_only,
        test_analyze_no_index_exits_nonzero,
        test_analyze_shows_hallucinations_count,
        test_analyze_backward_mode,
        test_evaluate_exit_zero,
        test_evaluate_shows_macro_average,
        test_evaluate_json_output_has_required_keys,
        test_evaluate_scenario_has_metrics,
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