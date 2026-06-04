"""
cli.py — project-aware-assistant CLI entry point

Commands:
  index    : Parse a Laravel project and build KG + vector index (offline pipeline)
  analyze  : Run impact analysis for a change scenario (online pipeline)
  evaluate : Run evaluation suite against ground truth scenarios
  info     : Show current index stats for a project

Usage:
  python cli.py index   <project_path> [--db-dir <dir>]
  python cli.py analyze <project_path> --query "..." --node-id "..." [--provider ollama]
  python cli.py evaluate <project_path> --scenarios <dir> [--ablation hybrid]
  python cli.py info    <project_path> [--db-dir <dir>]

Ref: RESEARCH_CONTEXT.md — AD7: CLI only, no web UI.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import click
import yaml

# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------

def _load_config(config_path: str = "config.yaml") -> dict:
    """Load config.yaml, return dict with defaults if file missing."""
    defaults = {
        "llm": {"provider": "ollama", "model": "llama3.2",
                "base_url": "http://localhost:11434"},
        "kg":  {"max_depth": 3},
        "rag": {"top_k": 10, "min_similarity": 0.30},
        "context": {"total_tokens": 4000},
        "ablation": "hybrid",
        "output": {"logs_dir": "logs/", "results_dir": "results/"},
    }
    if os.path.isfile(config_path):
        with open(config_path, "r") as f:
            loaded = yaml.safe_load(f) or {}
        # Deep merge: loaded overrides defaults
        for k, v in loaded.items():
            if isinstance(v, dict) and k in defaults:
                defaults[k].update(v)
            else:
                defaults[k] = v
    return defaults


def _db_dir(project_path: str, db_dir: str | None) -> str:
    """Determine database directory for a project."""
    if db_dir:
        return db_dir
    # Default: .paassist/ inside project root
    return os.path.join(project_path, ".paassist")


# ---------------------------------------------------------------------------
# Index state persistence
# ---------------------------------------------------------------------------

def _save_index_meta(db_dir: str, meta: dict) -> None:
    os.makedirs(db_dir, exist_ok=True)
    with open(os.path.join(db_dir, "index_meta.json"), "w") as f:
        json.dump(meta, f, indent=2)


def _load_index_meta(db_dir: str) -> dict | None:
    path = os.path.join(db_dir, "index_meta.json")
    if not os.path.isfile(path):
        return None
    with open(path) as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# CLI group
# ---------------------------------------------------------------------------

@click.group()
@click.version_option("0.1.0", prog_name="project-aware-assistant")
def cli():
    """
    project-aware-assistant — intelligent Laravel code change impact analysis.

    Powered by Knowledge Graph + RAG + Llama (via Ollama).
    """
    pass


# ---------------------------------------------------------------------------
# index command
# ---------------------------------------------------------------------------

@cli.command()
@click.argument("project_path", type=click.Path(exists=True, file_okay=False))
@click.option("--db-dir",   default=None, help="Directory to store KG + vector index")
@click.option("--config",   default="config.yaml", help="Config file path")
@click.option("--verbose",  is_flag=True, help="Show detailed progress")
def index(project_path: str, db_dir: str, config: str, verbose: bool):
    """
    Parse a Laravel project and build Knowledge Graph + vector index.

    PROJECT_PATH: root directory of the Laravel project.

    This runs the offline pipeline (M1 → M2 → M3) and saves the index
    to DB_DIR (default: PROJECT_PATH/.paassist/).
    Must be run before 'analyze'.
    """
    cfg = _load_config(config)
    db = _db_dir(project_path, db_dir)
    os.makedirs(db, exist_ok=True)

    click.echo(f"📂 Project  : {project_path}")
    click.echo(f"💾 Index dir: {db}")
    click.echo()

    t_start = time.time()

    # --- M1 + M2: Parse + build KG ---
    click.echo("⚙️  [1/3] Parsing project...")
    try:
        from m1_parser.laravel import LaravelParser
        from m2_kg_builder.graph import KnowledgeGraph

        parser = LaravelParser(project_path)
        result = parser.parse()

        kg = KnowledgeGraph()
        kg.build(result)

        stats = kg.stats()
        click.echo(f"     Nodes : {stats['total_nodes']}")
        click.echo(f"     Edges : {stats['total_edges']}")
        click.echo(f"     Unresolved: {len(result.unresolved_log)}")

        if verbose and result.unresolved_log:
            click.echo("     Unresolved entries (first 5):")
            for u in result.unresolved_log[:5]:
                click.echo(f"       {u}")

    except Exception as e:
        click.echo(f"❌ Parse failed: {e}", err=True)
        sys.exit(1)

    # --- M3: Chunk + embed + index ---
    click.echo("⚙️  [2/3] Building vector index...")

    # Check embedding setup
    has_openai_key = bool(os.environ.get("OPENAI_API_KEY", ""))
    if not has_openai_key:
        click.echo("     ⚠️  OPENAI_API_KEY not set — using stub embedding.")
        click.echo("        For real semantic search, set OPENAI_API_KEY.")

    try:
        from m3_indexer.chunker import chunk_all
        from m3_indexer.embedder import VectorStore

        chunks = chunk_all(result.nodes)
        click.echo(f"     Chunks: {len(chunks)}")

        chroma_dir = os.path.join(db, "chroma")
        vs = VectorStore(persist_dir=chroma_dir)
        chunk_id_map = vs.upsert_chunks(chunks)
        click.echo(f"     Indexed: {vs.count()} chunks")

    except Exception as e:
        click.echo(f"❌ Indexing failed: {e}", err=True)
        sys.exit(1)

    # --- Write chunk_ids back to KG nodes + save index meta ---
    click.echo("⚙️  [3/3] Saving index metadata...")
    for node_id, chunk_id in chunk_id_map.items():
        node = kg.get_node(node_id)
        if node and chunk_id:
            # Ensure chunk_id is always a string
            node.chunk_id = chunk_id[0] if isinstance(chunk_id, list) else str(chunk_id)

    # Persist KG as node list JSON (lightweight — no full graph serialization needed)
    import pickle
    with open(os.path.join(db, "kg.pkl"), "wb") as f:
        pickle.dump({"kg": kg, "chunk_id_map": chunk_id_map}, f)

    elapsed = time.time() - t_start
    meta = {
        "project_path":  project_path,
        "indexed_at":    time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "nodes":         stats["total_nodes"],
        "edges":         stats["total_edges"],
        "chunks":        len(chunks),
        "unresolved":    len(result.unresolved_log),
        "elapsed_s":     round(elapsed, 2),
        "embedding":     "text-embedding-3-small" if has_openai_key else "stub",
    }
    _save_index_meta(db, meta)

    click.echo()
    click.echo(f"✅ Index built in {elapsed:.1f}s")
    click.echo(f"   Run: python cli.py analyze {project_path} --query \"...\" --node-id \"...\"")


# ---------------------------------------------------------------------------
# analyze command
# ---------------------------------------------------------------------------

@cli.command()
@click.argument("project_path", type=click.Path(exists=True, file_okay=False))
@click.option("--query",    required=True, help="Change scenario description")
@click.option("--node-id",  required=True, help="FQCN of the changed component")
@click.option("--mode",     default="forward", type=click.Choice(["forward", "backward"]),
              help="forward=impact analysis, backward=dependency analysis")
@click.option("--provider", default=None, help="LLM provider (ollama|claude|stub)")
@click.option("--model",    default=None, help="Model name override")
@click.option("--ablation", default=None,
              type=click.Choice(["hybrid", "kg_only", "rag_only"]),
              help="Retrieval ablation mode")
@click.option("--db-dir",   default=None, help="Index directory (if not default)")
@click.option("--config",   default="config.yaml", help="Config file path")
@click.option("--output",   default=None, help="Save ImpactReport JSON to file")
@click.option("--verbose",  is_flag=True, help="Show retrieved context")
@click.option("--budget",   default=None, type=int,
              help="Token budget for context (default: 2000 for local models)")
def analyze(project_path, query, node_id, mode, provider, model,
            ablation, db_dir, config, output, verbose, budget):
    """
    Run impact analysis for a code change scenario.

    PROJECT_PATH: root directory of the Laravel project (must be indexed first).

    Example:
      python cli.py analyze ./my-laravel-app \\
        --query "I want to rename the 'posts' table to 'articles'" \\
        --node-id "App\\\\Models\\\\Post"
    """
    cfg = _load_config(config)
    db  = _db_dir(project_path, db_dir)

    # Check index exists
    meta = _load_index_meta(db)
    if meta is None:
        click.echo(f"❌ No index found at {db}", err=True)
        click.echo(f"   Run: python cli.py index {project_path}", err=True)
        sys.exit(1)

    click.echo(f"🔍 Query   : {query}")
    click.echo(f"🎯 Node    : {node_id}")
    click.echo(f"📊 Mode    : {mode}")
    click.echo()

    # Load KG + chunk_id_map
    import pickle
    with open(os.path.join(db, "kg.pkl"), "rb") as f:
        saved = pickle.load(f)
    kg: object = saved["kg"]
    chunk_id_map: dict = saved["chunk_id_map"]

    # Setup VectorStore
    from m3_indexer.embedder import VectorStore
    chroma_dir = os.path.join(db, "chroma")
    vs = VectorStore(persist_dir=chroma_dir)

    # Build retriever with ablation config
    from m4_retriever.fusion import ContextRetriever, RetrieverConfig
    abl = ablation or cfg.get("ablation", "hybrid")
    retriever_cfg = {
        "hybrid":  RetrieverConfig.hybrid(),
        "kg_only": RetrieverConfig.kg_only(),
        "rag_only":RetrieverConfig.rag_only(),
    }[abl]

    # Apply custom token budget if specified
    if budget:
        retriever_cfg.lane_a_budget = int(budget * 0.4)
        retriever_cfg.lane_b_budget = int(budget * 0.4)

    click.echo(f"⚙️  Retrieving context (ablation={abl})...")
    retriever = ContextRetriever(kg, vs, chunk_id_map, retriever_cfg)
    ctx = retriever.retrieve(query=query, source_node_id=node_id, mode=mode)

    click.echo(f"     Lane A: {len(ctx.lane_a_chunks)} chunks ({ctx.lane_a_tokens} tokens)")
    click.echo(f"     Lane B: {len(ctx.lane_b_chunks)} chunks ({ctx.lane_b_tokens} tokens)")

    if verbose:
        click.echo("\n--- Retrieved context preview ---")
        for chunk in ctx.merged_chunks[:3]:
            click.echo(f"  [{chunk.lane}] {chunk.node_id}::{chunk.method_name}")
            click.echo(f"    {chunk.content[:150].replace(chr(10),' ')}...")
        click.echo()

    # Build LLM provider
    from m5_reasoning.provider import make_provider
    prov_name = provider or cfg["llm"]["provider"]
    prov_model = model or cfg["llm"].get("model")
    prov_kwargs = {}
    if prov_name == "ollama":
        prov_kwargs["base_url"] = cfg["llm"].get("base_url", "http://localhost:11434")

    llm = make_provider(prov_name, model=prov_model, **prov_kwargs)

    if prov_name == "ollama" and not llm.is_available():
        click.echo(f"", err=True)
        click.echo(f"❌ Ollama not available!", err=True)
        click.echo(f"   Fix:", err=True)
        click.echo(f"   1. Open a NEW terminal: ollama serve", err=True)
        click.echo(f"   2. Pull model: ollama pull {prov_model}", err=True)
        click.echo(f"   3. Re-run this command", err=True)
        click.echo(f"", err=True)
        click.echo(f"   Falling back to StubProvider (no real LLM analysis)...", err=True)
        llm = make_provider("stub")

    click.echo(f"⚙️  Running LLM analysis ({llm.model_name()})...")
    t0 = time.time()

    from m5_reasoning.reasoning import ReasoningEngine
    engine = ReasoningEngine(llm)
    report = engine.analyze(query=query, source_node_id=node_id, context=ctx)

    elapsed = time.time() - t0

    # Display results
    click.echo()
    click.echo("=" * 60)
    click.echo(f"📋 IMPACT ANALYSIS REPORT")
    click.echo("=" * 60)
    click.echo(f"Changed: {node_id}")
    click.echo(f"Query  : {query}")
    click.echo()

    categories = [
        ("🔴 DIRECT impact (hop 1 — definite)", report.direct),
        ("🟡 INDIRECT impact (hop 2 — likely)", report.indirect),
        ("🟢 POTENTIAL impact (hop 3 — verify)", report.potential),
    ]
    for label, items in categories:
        if items:
            click.echo(f"{label}:")
            for item in items:
                click.echo(f"  • [{item.node_type}] {item.node_id}")
                click.echo(f"    Reason    : {item.reason}")
                click.echo(f"    Chain     : {' → '.join(item.dependency_chain)}")
                click.echo(f"    Confidence: {item.confidence} | Source: {item.source}")
            click.echo()

    if report.reasoning_text:
        click.echo(f"💬 Reasoning:\n  {report.reasoning_text}")
        click.echo()

    click.echo(f"📊 Summary: {report.summary}")
    click.echo(f"⏱️  LLM time: {elapsed:.1f}s | Hallucinations removed (L3): {report.hallucinations_removed}")
    click.echo("=" * 60)

    # Save output
    if output:
        out_path = output
    else:
        results_dir = cfg["output"]["results_dir"]
        os.makedirs(results_dir, exist_ok=True)
        safe_node = node_id.replace("\\", "_").replace("/", "_")
        out_path = os.path.join(results_dir, f"report_{safe_node}_{int(time.time())}.json")

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report.to_json())
    click.echo(f"\n💾 Report saved: {out_path}")


# ---------------------------------------------------------------------------
# info command
# ---------------------------------------------------------------------------

@cli.command()
@click.argument("project_path", type=click.Path(exists=True, file_okay=False))
@click.option("--db-dir", default=None)
def info(project_path: str, db_dir: str):
    """Show index stats for a project."""
    db = _db_dir(project_path, db_dir)
    meta = _load_index_meta(db)
    if meta is None:
        click.echo(f"❌ No index found at {db}")
        click.echo(f"   Run: python cli.py index {project_path}")
        sys.exit(1)

    click.echo(f"📂 Project  : {meta.get('project_path')}")
    click.echo(f"🕒 Indexed  : {meta.get('indexed_at')}")
    click.echo(f"📊 Nodes    : {meta.get('nodes')}")
    click.echo(f"🔗 Edges    : {meta.get('edges')}")
    click.echo(f"📦 Chunks   : {meta.get('chunks')}")
    click.echo(f"⚠️  Unresolved: {meta.get('unresolved')}")
    click.echo(f"⏱️  Index time: {meta.get('elapsed_s')}s")
    click.echo(f"🧠 Embedding: {meta.get('embedding')}")


# ---------------------------------------------------------------------------
# nodes command — list available nodes for a project
# ---------------------------------------------------------------------------

@cli.command()
@click.argument("project_path", type=click.Path(exists=True, file_okay=False))
@click.option("--db-dir",   default=None)
@click.option("--type",     "node_type", default=None,
              type=click.Choice(["Route","Controller","Model","Migration","Service","View"]),
              help="Filter by node type")
@click.option("--search",   default=None, help="Search string in node_id")
@click.option("--limit",    default=20, type=int, help="Max results to show")
def nodes(project_path: str, db_dir: str, node_type: str, search: str, limit: int):
    """
    List available node IDs in the project index.
    Use this to find the correct --node-id for the analyze command.

    Example:
      python cli.py nodes ./invoiceninja --type Model
      python cli.py nodes ./invoiceninja --search Invoice
    """
    db = _db_dir(project_path, db_dir)
    meta = _load_index_meta(db)
    if meta is None:
        click.echo(f"❌ No index found. Run: python cli.py index {project_path}", err=True)
        sys.exit(1)

    import pickle
    with open(os.path.join(db, "kg.pkl"), "rb") as f:
        saved = pickle.load(f)
    kg = saved["kg"]

    from m2_kg_builder.schema import NodeType as NT

    # Collect all nodes
    all_nodes = []
    type_map = {
        "Route": NT.ROUTE, "Controller": NT.CONTROLLER, "Model": NT.MODEL,
        "Migration": NT.MIGRATION, "Service": NT.SERVICE, "View": NT.VIEW,
    }

    if node_type:
        types_to_show = [type_map[node_type]]
    else:
        types_to_show = list(type_map.values())

    for nt in types_to_show:
        for nid in sorted(kg.nodes_by_type(nt)):
            if search is None or search.lower() in nid.lower():
                all_nodes.append((nt.value, nid))

    # Display
    click.echo(f"📊 {len(all_nodes)} nodes found" +
               (f" (showing first {limit})" if len(all_nodes) > limit else ""))
    click.echo()

    shown = 0
    current_type = None
    for nt_val, nid in all_nodes[:limit]:
        if nt_val != current_type:
            current_type = nt_val
            click.echo(f"[{nt_val}]")
        click.echo(f"  {nid}")
        shown += 1

    if len(all_nodes) > limit:
        click.echo(f"\n  ... and {len(all_nodes)-limit} more. Use --limit or --search to filter.")


# ---------------------------------------------------------------------------
# evaluate command
# ---------------------------------------------------------------------------

@cli.command()
@click.argument("project_path", type=click.Path(exists=True, file_okay=False))
@click.option("--scenarios", required=True,
              type=click.Path(exists=True, file_okay=False),
              help="Directory containing scenario JSON files")
@click.option("--ablation", default="hybrid",
              type=click.Choice(["hybrid", "kg_only", "rag_only"]),
              help="Retrieval ablation mode (for baseline comparison)")
@click.option("--provider", default=None, help="LLM provider override")
@click.option("--model",    default=None, help="Model override")
@click.option("--db-dir",   default=None)
@click.option("--config",   default="config.yaml")
@click.option("--output",   default="results/eval_results.json",
              help="Output file for evaluation results")
@click.option("--runs",     default=1, type=int,
              help="Number of runs per scenario (for LLM variance measurement)")
def evaluate(project_path, scenarios, ablation, provider, model,
             db_dir, config, output, runs):
    """
    Run evaluation against ground truth scenarios.

    Scenarios directory must contain JSON files with format:
      {
        "scenario_id": "SC-01",
        "query": "...",
        "source_node_id": "...",
        "ground_truth": {
          "direct":   ["node_id_1", ...],
          "indirect": ["node_id_2", ...],
          "potential":["node_id_3", ...]
        }
      }
    """
    cfg = _load_config(config)
    db  = _db_dir(project_path, db_dir)

    meta = _load_index_meta(db)
    if meta is None:
        click.echo(f"❌ No index found. Run: python cli.py index {project_path}", err=True)
        sys.exit(1)

    # Load scenarios
    scenario_files = sorted(Path(scenarios).glob("*.json"))
    if not scenario_files:
        click.echo(f"❌ No scenario JSON files found in {scenarios}", err=True)
        sys.exit(1)

    click.echo(f"📋 Scenarios: {len(scenario_files)}")
    click.echo(f"📊 Ablation : {ablation}")
    click.echo(f"🔁 Runs/sc  : {runs}")
    click.echo()

    # Pre-flight: check Ollama availability BEFORE loading anything
    prov_check = provider or cfg["llm"]["provider"]
    if prov_check == "ollama":
        from m5_reasoning.provider import OllamaProvider
        base_url = cfg["llm"].get("base_url", "http://localhost:11434")
        test_model = model or cfg["llm"].get("model", "llama3.2")
        check = OllamaProvider(model=test_model, base_url=base_url)
        if not check.is_available():
            click.echo(f"❌ Ollama is not running or model '{test_model}' not pulled!", err=True)
            click.echo(f"   Fix:", err=True)
            click.echo(f"   1. Open a NEW terminal and run: ollama serve", err=True)
            click.echo(f"   2. In another terminal: ollama pull {test_model}", err=True)
            click.echo(f"   3. Re-run this command", err=True)
            click.echo(f"", err=True)
            click.echo(f"   Or use stub provider for testing:", err=True)
            click.echo(f"   python cli.py evaluate ... --provider stub", err=True)
            sys.exit(1)
        else:
            click.echo(f"✅ Ollama running — model '{test_model}' ready")
            click.echo()

    # Load KG + VS
    import pickle
    from m3_indexer.embedder import VectorStore
    from m4_retriever.fusion import ContextRetriever, RetrieverConfig
    from m5_reasoning.provider import make_provider
    from m5_reasoning.reasoning import ReasoningEngine

    with open(os.path.join(db, "kg.pkl"), "rb") as f:
        saved = pickle.load(f)
    kg = saved["kg"]
    chunk_id_map = saved["chunk_id_map"]

    vs = VectorStore(persist_dir=os.path.join(db, "chroma"))

    retriever_cfg = {
        "hybrid":  RetrieverConfig.hybrid(),
        "kg_only": RetrieverConfig.kg_only(),
        "rag_only":RetrieverConfig.rag_only(),
    }[ablation]

    prov_name  = provider or cfg["llm"]["provider"]
    prov_model = model or cfg["llm"].get("model")
    prov_kwargs = {}
    if prov_name == "ollama":
        prov_kwargs["base_url"] = cfg["llm"].get("base_url", "http://localhost:11434")

    llm = make_provider(prov_name, model=prov_model, **prov_kwargs)
    if prov_name == "ollama" and not llm.is_available():
        click.echo("⚠️  Ollama unavailable — using StubProvider for evaluation.", err=True)
        llm = make_provider("stub")

    retriever = ContextRetriever(kg, vs, chunk_id_map, retriever_cfg)
    engine    = ReasoningEngine(llm)

    all_results = []
    total_p = total_r = total_f1 = 0.0
    count = 0

    for sc_file in scenario_files:
        with open(sc_file) as f:
            sc = json.load(f)

        sc_id    = sc.get("scenario_id", sc_file.stem)
        query    = sc.get("query", "")
        node_id  = sc.get("source_node_id", "")
        gt       = sc.get("ground_truth", {})
        gt_flat  = set(gt.get("direct", []) + gt.get("indirect", []) + gt.get("potential", []))

        run_reports = []
        for run_i in range(runs):
            ctx = retriever.retrieve(query=query, source_node_id=node_id)
            report = engine.analyze(query=query, source_node_id=node_id, context=ctx)
            run_reports.append(report)

        # Average metrics across runs
        run_metrics = []
        for report in run_reports:
            pred_flat = set(report.all_node_ids())
            tp = len(pred_flat & gt_flat)
            fp = len(pred_flat - gt_flat)
            fn = len(gt_flat - pred_flat)
            prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
            rec  = tp / (tp + fn) if (tp + fn) > 0 else 0.0
            f1   = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
            run_metrics.append({"precision": prec, "recall": rec, "f1": f1})

        avg_p  = sum(m["precision"] for m in run_metrics) / len(run_metrics)
        avg_r  = sum(m["recall"]    for m in run_metrics) / len(run_metrics)
        avg_f1 = sum(m["f1"]        for m in run_metrics) / len(run_metrics)

        total_p  += avg_p
        total_r  += avg_r
        total_f1 += avg_f1
        count    += 1

        status = "✅" if avg_f1 >= 0.5 else "⚠️ "
        click.echo(
            f"{status} {sc_id:<10} P={avg_p:.3f} R={avg_r:.3f} F1={avg_f1:.3f}"
            f" | gt={len(gt_flat)} pred={len(set(run_reports[-1].all_node_ids()))}"
        )

        all_results.append({
            "scenario_id":  sc_id,
            "query":        query,
            "source_node_id": node_id,
            "precision":    round(avg_p, 4),
            "recall":       round(avg_r, 4),
            "f1":           round(avg_f1, 4),
            "gt_count":     len(gt_flat),
            "pred_count":   len(set(run_reports[-1].all_node_ids())),
            "ablation":     ablation,
            "model":        llm.model_name(),
        })

    # Macro averages
    macro_p  = total_p  / count if count else 0.0
    macro_r  = total_r  / count if count else 0.0
    macro_f1 = total_f1 / count if count else 0.0

    click.echo()
    click.echo("=" * 50)
    click.echo(f"MACRO AVERAGE ({count} scenarios, ablation={ablation})")
    click.echo(f"  Precision : {macro_p:.4f}")
    click.echo(f"  Recall    : {macro_r:.4f}")
    click.echo(f"  F1        : {macro_f1:.4f}")
    click.echo("=" * 50)

    # Save results
    os.makedirs(os.path.dirname(output) or ".", exist_ok=True)
    eval_output = {
        "ablation":   ablation,
        "model":      llm.model_name(),
        "macro_precision": round(macro_p, 4),
        "macro_recall":    round(macro_r, 4),
        "macro_f1":        round(macro_f1, 4),
        "scenarios":  all_results,
    }
    with open(output, "w", encoding="utf-8") as f:
        json.dump(eval_output, f, indent=2)
    click.echo(f"\n💾 Results saved: {output}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    cli()