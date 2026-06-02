# project-aware-assistant

**Intelligent Laravel Code Change Impact Analysis**  
Powered by Knowledge Graph + RAG + Llama (via Ollama)

> Thesis research: *Pengembangan Intelligent Project-Aware Coding Assistant Menggunakan
> Retrieval-Augmented Generation dan Knowledge Graph Untuk Analisis Dampak Perubahan
> Kode Pada Aplikasi MVC*

---

## Quick Start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Setup Llama (local, free)

```bash
# Download Ollama: https://ollama.com/download (Windows/Mac/Linux)
# Start server (keep this terminal open)
ollama serve

# Pull Llama model (in a new terminal)
ollama pull llama3.2
```

### 3. Index your Laravel project

```bash
python cli.py index /path/to/laravel-project
```

### 4. Analyze a code change

```bash
python cli.py analyze /path/to/laravel-project \
  --query "I want to rename the 'posts' table to 'articles'" \
  --node-id "App\Models\Post" \
  --provider ollama \
  --model llama3.2
```

---

## CLI Commands

```bash
# Index (offline pipeline — run once)
python cli.py index <project_path> [--db-dir <dir>] [--verbose]

# Analyze (online pipeline — per query)
python cli.py analyze <project_path> \
  --query "..." \
  --node-id "App\Models\Post" \
  --provider ollama           # ollama | claude | stub
  --model llama3.2            # any model pulled in Ollama
  --ablation hybrid           # hybrid | kg_only | rag_only
  --mode forward              # forward (impact) | backward (dependency)
  --output results/report.json

# Info (show index stats)
python cli.py info <project_path>

# Evaluate (run against ground truth scenarios)
python cli.py evaluate <project_path> \
  --scenarios evaluation/scenarios/ \
  --ablation hybrid \
  --output results/eval.json
```

---

## Project Structure

```
project-aware-assistant/
│
├── m1_parser/               # M1: Static analyzer (PHP AST → entities + edges)
│   ├── base.py              # Abstract MVCParser
│   ├── laravel.py           # LaravelParser — 4-pass orchestrator
│   ├── resolvers.py         # Cross-file resolution (table→migration, FQCN, etc.)
│   └── extractors/
│       ├── route_extractor.py
│       ├── model_extractor.py
│       └── controller_extractor.py
│
├── m2_kg_builder/           # M2: Knowledge Graph (NetworkX MultiDiGraph)
│   ├── schema.py            # Dataclasses: RouteNode, ModelNode, Edge, etc.
│   └── graph.py             # KnowledgeGraph + BFS traversal
│
├── m3_indexer/              # M3: RAG Indexer (chunker + ChromaDB)
│   ├── chunker.py           # Method-level chunking
│   └── embedder.py          # VectorStore (ChromaDB + OpenAI/stub embedding)
│
├── m4_retriever/            # M4: Context Retriever (dual-lane fusion)
│   └── fusion.py            # Lane A (graph) + Lane B (semantic) + ranking
│
├── m5_reasoning/            # M5: Reasoning Engine (LLM + hallucination mitigation)
│   ├── provider.py          # OllamaProvider, ClaudeProvider, StubProvider
│   ├── prompt.py            # L1 closed-world + L2 JSON schema prompts
│   └── reasoning.py         # ReasoningEngine + L3/L4 validation + ImpactReport
│
├── evaluation/              # P5/P6: Evaluation framework
│   ├── scorer.py            # P/R/F1, weighted F1, hallucination rate
│   ├── runner.py            # Scenario runner with logging
│   ├── comparison.py        # B1/B2/B3/B4 baselines + A1/A4 ablations
│   └── scenarios/           # 25 ground-truth scenarios (SC-01..SC-25)
│
├── tests/                   # 14 test files, 475 tests total
├── cli.py                   # Entry point
├── compat.py                # Cross-platform path utilities
├── config.yaml              # Default configuration
└── requirements.txt
```

---

## Architecture

```
Laravel Project
      │
      ▼
┌─────────────────────────────────────┐  OFFLINE PIPELINE
│  M1 Static Analyzer                 │  (run once / on file change)
│  Route → Model → Controller → ...   │
└─────────────┬───────────────────────┘
              │
      ┌───────┴────────┐
      ▼                ▼
┌──────────┐    ┌──────────────┐
│ M2 KG    │    │ M3 Indexer   │
│ Builder  │    │ (ChromaDB)   │
│ NetworkX │    │ chunk_id_map │
└──────────┘    └──────────────┘
      │                │
      └───────┬────────┘
              │
              ▼                         ONLINE PIPELINE
┌─────────────────────────────────────┐  (per query)
│  M4 Context Retriever               │
│  Lane A: BFS graph-seeded chunks    │
│  Lane B: cosine similarity search   │
│  Fusion: rank + token budget        │
└─────────────┬───────────────────────┘
              │
              ▼
┌─────────────────────────────────────┐
│  M5 Reasoning Engine (Llama/Ollama) │
│  L1: closed-world prompt            │
│  L2: JSON schema enforcement        │
│  L3: programmatic validation        │
│  L4: source tagging                 │
└─────────────┬───────────────────────┘
              │
              ▼
         ImpactReport
    (direct / indirect / potential)
```

---

## Configuration

Edit `config.yaml`:

```yaml
llm:
  provider: ollama      # ollama | claude | stub
  model: llama3.2       # any Ollama model
  base_url: http://localhost:11434

kg:
  max_depth: 3          # BFS depth (frozen per GS2)

ablation: hybrid        # hybrid | kg_only | rag_only
```

---

## Running Experiments (P6)

```python
from evaluation.comparison import run_all_baselines, run_ablation_a1

# Run B1/B2/B3/B4 baselines
report = run_all_baselines(
    db_dir="tests/fixtures/.paassist",
    scenarios_dir="evaluation/scenarios",
    provider_name="ollama",
    model_name="llama3.2",
    runs_per_scenario=3,        # ≥3 for variance measurement
    results_dir="results/",
)
print(report.hypothesis_report())

# A1 ablation: max_depth sensitivity
from evaluation.comparison import run_ablation_a1
run_ablation_a1(
    db_dir="tests/fixtures/.paassist",
    scenarios_dir="evaluation/scenarios",
    provider_name="ollama",
    depth_values=[1, 2, 3, 4],
    results_dir="results/",
)
```

---

## Running Tests

```bash
# All tests (offline, no API keys needed)
python -m pytest tests/ -v

# Or run individually
python tests/test_schema.py
python tests/test_m1_route.py
python tests/test_evaluation.py
python tests/test_comparison.py
```

**Total: 475 tests, all offline (StubProvider + stub embedding)**

---

## LLM Providers

| Provider | Setup | Cost | Use case |
|---|---|---|---|
| **Ollama (Llama)** | Install Ollama + `ollama pull llama3.2` | Free, local | Primary |
| Claude (Anthropic) | Set `ANTHROPIC_API_KEY` | Paid API | Ablation |
| Stub | None | Free | Testing |

Switch via `--provider` flag or `config.yaml`.

---

## Known Limitations

- Only conventional Laravel directory structure (S1)
- Class resolution via `use` statement only (S2)
- Service extractor not implemented (MVP scope)
- Dynamic patterns not resolved: closure routes, `app()->make()`, interface bindings
- `@component` / `<x-*>` Blade components not in scope (S4)

See `RESEARCH_CONTEXT.md` for full list of design decisions and limitations.