# Title
Pengembangan Intelligent Project-Aware Coding Assistant Menggunakan Retrieval-Augmented Generation dan Knowledge Graph Untuk Analisis Dampak Perubahan Kode Pada Aplikasi MVC

---

# Brief

Penelitian ini bertujuan untuk mengembangkan sebuah intelligent project-aware coding assistant berbasis Retrieval-Augmented Generation dan Knowledge Graph yang mampu melakukan analisis dampak perubahan kode (code change impact analysis) pada aplikasi berbasis MVC menggunakan bahasa PHP, dengan fokus implementasi utama pada framework Laravel. Latar belakang penelitian ini didasarkan pada permasalahan umum dalam pengembangan perangkat lunak modern, yaitu sulitnya mengidentifikasi komponen-komponen sistem yang terdampak ketika terjadi perubahan pada source code, struktur basis data, route, maupun service tertentu, terutama pada aplikasi dengan kompleksitas dan dependency yang tinggi. Sebagian besar pendekatan existing masih mengandalkan static analysis tradisional atau semantic reasoning secara terpisah, sehingga penelitian ini mengusulkan pendekatan hybrid yang menggabungkan analisis struktural melalui knowledge graph dan semantic retrieval melalui RAG untuk meningkatkan akurasi identifikasi dependency dan reasoning terhadap dampak perubahan kode.

Pengembangan sistem dimulai dengan proses static code analysis terhadap struktur aplikasi MVC untuk mengekstraksi komponen-komponen penting seperti route, controller, model, migration, service, dan view beserta relasinya. Informasi dependency yang berhasil diekstraksi kemudian direpresentasikan dalam bentuk knowledge graph sehingga hubungan antar komponen aplikasi dapat dipetakan secara terstruktur. Selanjutnya source code akan diproses menggunakan mekanisme chunking dan embedding untuk membangun basis retrieval pada vector database yang mendukung proses Retrieval-Augmented Generation. Ketika pengguna memberikan skenario perubahan kode, sistem akan melakukan kombinasi graph traversal dan semantic retrieval untuk memperoleh context yang relevan sebelum diproses oleh Large Language Model guna menghasilkan analisis dampak perubahan secara lebih kontekstual dan explainable. Output utama dari sistem ini berupa rekomendasi komponen aplikasi yang diperkirakan terdampak oleh suatu perubahan kode, disertai penjelasan dependency dan reasoning yang mendukung hasil analisis tersebut.

Penelitian ini difokuskan pada pengembangan arsitektur yang extensible terhadap framework PHP MVC lainnya, namun implementasi dan evaluasi utama dilakukan pada Laravel agar kompleksitas penelitian tetap terkontrol dan kontribusi ilmiah dapat lebih terfokus. Sistem yang dikembangkan tidak diarahkan untuk melakukan automatic code generation maupun autonomous refactoring, melainkan berperan sebagai intelligent assistant yang membantu developer memahami dependency project dan potensi dampak perubahan kode secara lebih cepat dan akurat.

Proses pengujian penelitian dilakukan melalui beberapa tahapan evaluasi. Pertama, dilakukan pengujian fungsional untuk memastikan seluruh komponen sistem seperti parser, knowledge graph builder, retrieval module, dan reasoning engine berjalan dengan baik. Kedua, dilakukan evaluasi utama terhadap akurasi impact analysis menggunakan sejumlah skenario perubahan kode yang telah diberi ground truth secara manual oleh developer. Pengujian ini akan mengukur performa sistem menggunakan metrik precision, recall, dan F1-score untuk mengetahui sejauh mana sistem mampu mengidentifikasi komponen terdampak secara tepat. Selain itu, dilakukan comparative evaluation dengan membandingkan performa pendekatan hybrid yang diusulkan terhadap beberapa baseline seperti static analysis only, RAG only, maupun knowledge graph only. Penelitian juga dapat dilengkapi dengan expert evaluation untuk menilai relevansi, kelengkapan, dan explainability hasil analisis yang diberikan oleh sistem. Dengan pendekatan tersebut, penelitian ini diharapkan dapat memberikan kontribusi pada bidang Software Engineering dan Artificial Intelligence, khususnya dalam pengembangan AI-assisted software maintenance dan intelligent dependency analysis pada aplikasi berbasis MVC.

---

# Scope Constraints & Research Guardrails
> Ditambahkan berdasarkan hasil analisis feasibility. Bagian ini berfungsi sebagai panduan selama penelitian berlangsung.

## Batasan Scope yang Ditetapkan

| Dimensi | Dalam Scope | Di Luar Scope |
|---------|-------------|---------------|
| Bahasa | PHP | Multi-language |
| Framework | Laravel (implementasi & evaluasi utama) | CodeIgniter, Symfony, dll. (future work saja) |
| Analisis | Static analysis | Dynamic / runtime analysis |
| Output sistem | Impact analysis + dependency reasoning | Code generation, auto-refactoring, autonomous agent |
| Dynamic patterns | — | Laravel facades, runtime bindings, macro, dynamic route registration (known limitation) |
| Evaluasi | Functional test, P/R/F1, ablation/baseline comparison | Expert evaluation formal (future work) |

## Risiko Utama yang Harus Dikelola

- **R1 · Ground truth bias** — Libatkan minimal 1 annotator lain; hitung inter-annotator agreement.
- **R2 · Dynamic PHP patterns** — Dokumentasikan sebagai known limitation secara eksplisit di thesis.
- **R3 · LLM hallucination** — Rancang pipeline agar LLM hanya merujuk retrieved context, bukan general knowledge.
- **R4 · Evaluation scope creep** — Maksimal 3 jenis evaluasi; hapus expert evaluation dari scope utama.

## Keputusan Desain yang Harus Diambil Lebih Awal

1. **Freeze KG schema** (node types, edge types, kardinalitas) sebelum implementasi parser dimulai.
2. **Tentukan chunking strategy** (file-level vs. method-level vs. class-level) di fase desain, bukan implementasi.
3. **Pilih dataset evaluasi** dari proyek Laravel open-source nyata (kandidat: `invoiceninja/invoiceninja`, `monicahq/monica`, `koel/koel`).
4. **Buat dataset skenario perubahan** (target 20–30 skenario) dengan ground truth yang diverifikasi sebelum evaluasi dimulai.

## Hal yang Harus Dihindari

- Klaim "extensible ke framework lain" tanpa bukti implementasi → pindahkan ke future work.
- Melabeli ground truth sendirian tanpa peer-review → bias annotator.
- Mengubah KG schema setelah parser dibangun → ripple effect ke seluruh pipeline.
- Proyek sintetis sebagai dataset evaluasi → tidak representatif.
- Menjalankan lebih dari 3 jenis evaluasi → tidak ada yang bisa dikerjakan mendalam.

---

# Research Gap
> Tiga gap yang dapat diklaim dan dibuktikan melalui literature review.

**Gap 1 — Static analysis tidak menghasilkan reasoning, hanya list.**
Tools seperti call graph analysis, dependency graph traversal, phpstan, dan psalm mengidentifikasi dependency secara struktural, tetapi outputnya adalah daftar komponen tanpa penjelasan kontekstual. Tidak ada mekanisme reasoning yang menjelaskan jalur kausalitas dampak dalam bahasa yang dapat dipahami developer.

**Gap 2 — RAG untuk code analysis tidak mempertimbangkan struktur relasional.**
Sistem code assistant berbasis RAG memperlakukan source code sebagai kumpulan dokumen teks dan melakukan retrieval berdasarkan similarity. Relasi antar komponen (siapa memanggil siapa, tabel mana yang diakses model mana) tidak tersimpan eksplisit dalam vektor — tersebar implisit dalam teks. Akibatnya, retrieval berbasis similarity sering melewatkan dependency yang relevan secara struktural tetapi tidak mirip secara tekstual.

**Gap 3 — Belum ada sistem impact analysis domain-spesifik untuk PHP MVC / Laravel.**
Mayoritas penelitian code change impact analysis menarget Java atau Python. Tidak ada penelitian yang secara khusus merepresentasikan relasi khas PHP MVC Laravel — Eloquent ORM relationship, route-to-controller binding, migration-to-model dependency — dalam struktur yang dapat ditelusuri secara otomatis. PHP digunakan oleh lebih dari 77% web server di dunia (W3Techs), sehingga gap ini relevan secara praktis.

---

# Research Contribution

## Main Contribution
Pengembangan sistem hybrid pertama yang mengintegrasikan Knowledge Graph berbasis MVC-schema dengan pipeline Retrieval-Augmented Generation untuk tugas code change impact analysis pada aplikasi PHP Laravel, dengan mekanisme koordinasi graph traversal dan semantic retrieval sebagai strategi akuisisi konteks bersama sebelum LLM reasoning.

## Technical Contributions

**TC1 — MVC-aware Knowledge Graph Schema.**
Definisi schema KG domain-spesifik untuk PHP MVC Laravel mencakup node type (Route, Controller, Model, Migration, Service, View) dan edge type (calls, depends_on, uses_table, dispatches, listens_to) yang dapat diekstraksi otomatis dari static analysis mengikuti konvensi Laravel.

**TC2 — Hybrid context-retrieval pipeline.**
Arsitektur yang mengombinasikan graph traversal (structural path) dan semantic retrieval (behavioral context) sebagai mekanisme akuisisi konteks bersama sebelum LLM reasoning — berbeda dari pendekatan RAG konvensional yang mengandalkan similarity search saja.

**TC3 — Change scenario dataset sebagai reusable evaluation benchmark.**
Dataset ground truth 20–30 skenario perubahan kode terverifikasi pada proyek Laravel open-source nyata. Tidak ada benchmark serupa yang tersedia secara publik untuk domain ini.

## Scientific Contributions

**SC1 — Software Engineering (AI-assisted software maintenance).**
Memperluas cakupan change impact analysis dari static dependency graph ke pendekatan hybrid yang menghasilkan explainable reasoning — menjawab kritik black box terhadap pendekatan ML-based impact analysis.

**SC2 — Information Retrieval applied to code.**
Mendemonstrasikan bahwa RAG yang diperkaya graph-structured context menghasilkan retrieval precision lebih tinggi untuk query relasional pada domain code, dibanding flat document chunk retrieval.

---

# Novelty (Final)

Novelty penelitian ini terletak pada tiga lapisan:

**N1 — Novelty pada level schema.**
KG schema yang secara eksplisit merepresentasikan entitas dan relasi khas MVC-PHP Laravel, dengan edge type domain-spesifik (`dispatches`, `listens_to`, `uses_table`) yang belum pernah didefinisikan dalam penelitian sebelumnya.

**N2 — Novelty pada level pipeline.**
Koordinasi dua jalur retrieval paralel — graph traversal untuk structural path dan semantic retrieval untuk behavioral context — yang hasilnya digabung sebagai context tunggal untuk LLM reasoning. Bukan sekadar penggunaan keduanya secara terpisah, melainkan integrasi terkoordinasi.

**N3 — Novelty pada level output.**
Impact analysis yang bersifat explainable: bukan hanya daftar komponen terdampak, melainkan penjelasan dependency chain yang mendasari setiap rekomendasi, grounded pada retrieved context — bukan general knowledge LLM.

## Justifikasi Hybrid Method (ringkasan)

| Pendekatan | Precision struktural | Recall semantik | Explainable output |
|---|:---:|:---:|:---:|
| Static analysis / KG only | ✓ | ✗ | ✗ |
| RAG only | ✗ | ✓ | Parsial |
| LLM only | ✗ | ✗ | ✓ (tapi halusinasi) |
| **KG + RAG hybrid** | **✓** | **✓** | **✓** |

KG memberikan *precision* (dependency eksplisit tidak terlewat), RAG memberikan *recall* (dependency implisit tertangkap), LLM menghasilkan *explainability* yang grounded. Ketiganya hanya bisa dicapai bersamaan melalui pendekatan hybrid.

---

# Static Dependency Extraction — Design Decisions
> Ditambahkan berdasarkan sesi desain sistem. Keputusan di bagian ini bersifat final dan tidak boleh diubah setelah implementasi parser dimulai.

## KG Node Types (frozen)

| Node | Source path | Key attributes |
|---|---|---|
| Route | `routes/web.php`, `api.php` | http_method, uri, controller_class, controller_method, middleware, name |
| Controller | `app/Http/Controllers/` | class_name, namespace, methods[], injected_deps[] |
| Model | `app/Models/` | class_name, table, fillable[], relationships[] |
| Migration | `database/migrations/` | table_name, columns[], foreign_keys[], timestamp |
| Service | `app/Services/` | class_name, constructor_deps[], method_signatures[] |
| View | `resources/views/` | template_path, extends, includes[] |

## KG Edge Types (frozen)

| Edge | Direction | Signal |
|---|---|---|
| `dispatches_to` | Route → Controller::method | Route::get/post() argument |
| `uses` | Controller → Model | `use` stmt + method call |
| `depends_on` | Controller → Service | Constructor type-hint |
| `renders` | Controller → View | `return view('name')` |
| `uses` | Service → Model | `use` stmt + method call |
| `depends_on` | Service → Service | Constructor type-hint |
| `defined_by` | Model → Migration | `$table` matched to `Schema::create()` |
| `relates_to` | Model → Model | hasMany / belongsTo / hasOne / etc. |
| `extends` | View → View | `@extends('layout')` |
| `includes` | View → View | `@include('partial')` |

## Parsing Tool Decision

**Pilihan: `tree-sitter-php` via `py-tree-sitter`** jika pipeline ditulis Python.
**Pilihan: `nikic/php-parser`** jika pipeline ditulis PHP native.
Blade directives (`@extends`, `@include`) diparsing dengan regex — bukan AST, karena Blade bukan PHP valid.

## Extraction Pass Order (wajib sequential)

1. File discovery → klasifikasi berdasarkan path convention
2. Intra-file AST parsing → ekstrak entitas dan atribut
3. Cross-file resolution → class name → FQCN → file path; `$table` → migration; view string → template file
4. Edge construction → bangun semua edge dari hasil resolusi

## Simplifikasi yang Disetujui (design decisions, bukan workaround)

- **S1** Hanya conventional Laravel directory structure — semua dataset evaluasi mengikuti ini
- **S2** Class resolution hanya lewat `use` statement — pola dominan, kasus edge di-log
- **S3** Service: hanya constructor injection — method injection out of scope
- **S4** View: hanya `@extends` + `@include` — `@component` / `<x-*>` out of scope
- **S5** Model-Migration link via `$table` property, bukan filename pattern

## Known Limitations (wajib ada di bab thesis)

Pola berikut tidak bisa di-resolve secara static dan harus didokumentasikan eksplisit:

- Closure routes: `Route::get('/', function() {...})` → tidak ada class reference
- Service container binding: `app()->bind(Interface::class, Concrete::class)` → **limitation paling signifikan**
- `app()->make()` / `resolve()` calls → runtime resolution
- Dynamic view names: `view('prefix.' . $variable)` → string concatenation
- `@component` dan `<x-component>` Blade → file naming convention kompleks
- Interface type hints tanpa binding registry → concrete class tidak diketahui

Semua unresolved reference di-log ke file terpisah selama parsing. Log ini digunakan saat pembuatan ground truth untuk mengidentifikasi skenario yang berada di luar kemampuan sistem.

---

# Knowledge Graph Schema (Final — Frozen)
> Ditambahkan berdasarkan sesi desain KG. Schema ini bersifat final.
> Perubahan apapun pada bagian ini harus melalui persetujuan supervisor dan berdampak ke seluruh pipeline.

## Node Types (6 — fixed)

| Node | PK format | Key attributes |
|---|---|---|
| Route | `"{METHOD}:{uri}"` | http_method, uri, controller_class, action_method, middleware[], route_name |
| Controller | FQCN | class_name, namespace, file_path, methods[], injected_deps[] |
| Model | FQCN | class_name, table_name, fillable[], casts{}, relationships[] |
| Migration | filename (tanpa .php) | table_name, operation, columns[], foreign_keys[] |
| Service | FQCN | class_name, namespace, file_path, constructor_deps[], public_methods[] |
| View | dot-notation path | blade_name, file_path, extends, includes[], variables[] |

**Shared attributes (semua node):** `source_file`, `last_parsed_at`, `is_resolvable`, `chunk_id`

`chunk_id` adalah bridge attribute — FK ke vector DB chunk. Wajib ada dan diisi saat indexing. Digunakan untuk fetch semantic context dari RAG setelah graph traversal selesai tanpa re-run similarity search.

## Edge Types (10 — fixed)

| Edge | Direction | Cardinality | Signal |
|---|---|:---:|---|
| `dispatches_to` | Route → Controller | N:1 | Route::get/post() argument |
| `uses` | Controller → Model | N:M | `use` stmt + method call |
| `depends_on` | Controller → Service | N:M | Constructor type-hint |
| `renders` | Controller → View | N:M | `return view('name')` |
| `uses` | Service → Model | N:M | `use` stmt + method call |
| `depends_on` | Service → Service | N:M | Constructor type-hint |
| `defined_by` | Model → Migration | 1:1 | `$table` matched ke `Schema::create()` |
| `relates_to` | Model ↔ Model | N:M bidirec. | hasMany / belongsTo / hasOne / etc. |
| `extends` | View → View | N:1 | `@extends('layout')` |
| `includes` | View → View | N:M | `@include('partial')` |

**Edge properties (semua):** `confidence` (HIGH/MEDIUM/LOW), `hop_cost` (default: 1), `rel_type` (khusus `relates_to`), `extracted_at`

`relates_to` adalah satu-satunya bidirectional edge — simpan dua edge (hasMany + belongsTo) agar traversal dari kedua arah benar.

## Traversal Strategy (Final)

**Algoritma:** BFS dengan depth limit — bukan DFS.
**Max depth:** 3 (fixed, tidak adaptive).
**Mode A — Forward:** reversed edge traversal → "siapa yang terdampak jika X berubah?"
**Mode B — Backward:** direct edge traversal → "apa yang digunakan oleh X?"

Kategorisasi hasil traversal untuk LLM:
- Hop 1 → **Direct impact**: pasti terdampak, laporkan tanpa qualification
- Hop 2 → **Indirect impact**: sangat mungkin terdampak, laporkan dengan dependency path
- Hop 3 → **Potential impact**: mungkin terdampak, laporkan sebagai "perlu dikonfirmasi"

## Graph Simplifications (Final)

| ID | Keputusan | Justifikasi |
|---|---|---|
| GS1 | Hanya 6 node type — Event, Job, Listener, Middleware, FormRequest di-exclude | 6 type mencakup 90%+ dependency path relevan pada aplikasi CRUD |
| GS2 | max_depth = 3, tidak adaptive | Deterministik dan reproducible — penting untuk evaluasi konsisten |
| GS3 | Semua edge hop_cost = 1, unweighted | Weighted butuh data runtime; unweighted cukup untuk menentukan terdampak/tidak |
| GS4 | Tidak ada node versioning | Snapshot current state; diff antar versi adalah future work |
| GS5 | Single project graph, tidak multi-project | Multi-project federation di luar scope penelitian |

## Implementation Notes

- **Graph DB:** Neo4j atau Memgraph (Cypher) untuk production; NetworkX (Python in-memory) untuk development dan testing
- **Uniqueness:** enforce PK uniqueness constraint di level database
- **Incremental update:** gunakan `last_parsed_at` — re-parse hanya file yang berubah
- **Test fixture:** buat mini Laravel project (10–15 file) yang mencakup semua 10 edge type sebagai unit test KG builder

---

# System Architecture (Final)
> Ditambahkan berdasarkan sesi desain arsitektur. Keputusan di bagian ini bersifat final untuk implementasi thesis.

## Five Main Modules

| Module | Responsibility | Input | Output |
|---|---|---|---|
| **M1 · Static Analyzer** | PHP AST parsing, entity + edge extraction | Laravel project root path | `list[Entity]` + `list[RawEdge]` |
| **M2 · KG Builder** | FQCN resolution, node/edge upsert, chunk_id write-back | M1 output + chunk_id_map dari M3 | Populated Graph DB |
| **M3 · RAG Indexer** | Chunking, embedding, vector store | M1 output (parallel dengan M2) | `chunk_id_map` + populated Vector DB |
| **M4 · Context Retriever** | BFS traversal + semantic retrieval + context fusion | User query + project_id | `merged_context` (structural + semantic, token-budgeted) |
| **M5 · Reasoning Engine** | Prompt construction, LLM call, response parsing | `merged_context` + query | `ImpactReport` (JSON + NL explanation) |

## Two Pipelines

**Offline (run once / on file change):**
`Laravel project → M1 → [M2 ‖ M3] → Graph DB + Vector DB`

M2 dan M3 berjalan paralel setelah M1. M2 melakukan chunk_id write-back setelah M3 selesai.

**Online (per user request):**
`User query → M4A (BFS traversal) + M4B (semantic retrieval) → M4 fusion → M5 (LLM) → ImpactReport`

Output dikategorikan: `direct[]` (hop 1), `indirect[]` (hop 2), `potential[]` (hop 3), disertai `dependency_chains[]` dan `reasoning_text`.

## Technology Stack (Final)

| Component | Chosen tool | Justification |
|---|---|---|
| PHP / Blade parser | `tree-sitter-php` + regex (Blade) | Python native, no PHP runtime needed |
| Graph DB | **NetworkX** (in-memory) | Zero config, sufficient for thesis-scale evaluation |
| Vector DB | **ChromaDB** (local) | Single install, no server |
| Embedding | **text-embedding-3-small** (OpenAI) | Reproducible, cost-effective |
| LLM | **Claude Sonnet / GPT-4o** (API) | Reproducible, loggable; swappable via LLMProvider interface |
| Interface | **Python CLI** (Click / Typer) | No UI needed for thesis evaluation |
| Language | **Python 3.11+** (entire pipeline) | Full ecosystem support for all components |

## Architecture Decisions (Final)

| ID | Decision | Justification |
|---|---|---|
| AD1 | Offline / online pipeline separation | Indexing is expensive; must not run per query |
| AD2 | NetworkX instead of Neo4j for thesis | Zero config; handles Laravel project scale without issue |
| AD3 | Method-level chunking (fixed) | Atomically meaningful unit; deterministic via AST boundary |
| AD4 | LLM as abstract `LLMProvider` interface | Ablation across models; no vendor lock-in |
| AD5 | Context budget: 40% structural / 40% semantic / 20% prompt | Equal weight to both retrieval paths; matches research hypothesis |
| AD6 | Parser adapter pattern (`MVCParser` abstract class) | Proves extensibility without implementing a second parser |
| AD7 | CLI only — no web UI or REST API | UI has no scientific contribution; resources go to pipeline + evaluation |

## Project Structure (skeleton)

```
├── m1_parser/       # base.py (abstract) + laravel.py (concrete) + resolvers.py
├── m2_kg_builder/   # graph.py (NetworkX wrapper) + schema.py (dataclasses)
├── m3_indexer/      # chunker.py (method-level) + embedder.py (ChromaDB)
├── m4_retriever/    # traversal.py (BFS) + retrieval.py (Chroma query) + fusion.py
├── m5_reasoning/    # provider.py (abstract) + claude.py + openai.py + prompt.py
├── evaluation/      # scorer.py + runner.py + scenarios/ (20–30 JSON + ground truth)
├── tests/           # fixtures/ (mini Laravel project) + test_m1..m5.py
├── cli.py           # entry point: index | analyze | evaluate
└── config.yaml      # model, DB paths, max_depth, token_budget
```

# RAG Pipeline — Final Decisions
> Ditambahkan berdasarkan sesi desain RAG pipeline. Keputusan di bagian ini bersifat final untuk implementasi M3 dan M4.

## Chunking (Final)

**Strategy: Method-level chunking** — 1 method PHP = 1 chunk. Boundary deterministik via PHP AST (tree-sitter), bukan karakter count.

**Class context prepend:** setiap chunk di-prepend header programatik `// [TYPE] node_id // [METHOD] name` sebelum embedding. Tanpa ini, method `store()` dari dua controller berbeda menghasilkan embedding yang hampir identik.

**Fallback per node type:**

| Node type | Strategy | Alasan |
|---|---|---|
| Controller / Service | Method-level | Multiple independent methods |
| Model | Method-level + property chunk | Relationships + `$table`/`$fillable`/`$casts` |
| Migration | File-level (`up()` method) | Tidak ada method structure relevan |
| Route | File-level per route file | Deklaratif, tidak punya body |
| View | File-level per Blade file | Strip tag, preserve `{{ $var }}` |

## Embedding (Final)

**Model: `text-embedding-3-small`** (OpenAI, 1536-dim).

Alasan memilih general-purpose di atas code-specific model (CodeBERT, UniXcoder): query user adalah natural language description, bukan potongan kode. Ada NL→code domain gap yang lebih baik di-bridge oleh mixed-corpora model.

**Similarity metric:** cosine similarity. Min threshold: 0.30 (configurable). Batch embedding untuk efisiensi — seluruh project chunks dalam satu/beberapa API call.

## Retrieval (Final)

**Architecture: Dual-lane, sequential.**

| Lane | Method | Tujuan |
|---|---|---|
| **Lane A — Graph-seeded** | Fetch by `chunk_id` dari BFS traversal results | Structural precision |
| **Lane B — Query-similarity** | Cosine search top-k=10 | Semantic recall |

**Ranking formula (context fusion):**
```
rank = (1/hop_depth × 0.6 + similarity_score × 0.4) × lane_weight
lane_weight: 1.2 (both lanes) | 1.0 (Lane A only) | 0.8 (Lane B only)
```

Chunk yang muncul di kedua lane mendapat bonus `1.2` — konfirmasi structural + semantic = prioritas tertinggi.

**Context budget:** 4000 token total — 40% structural (Lane A), 40% semantic (Lane B), 20% system prompt + query.

## Hallucination Mitigation (Final — 4 lapisan)

| Lapisan | Mekanisme | Sifat |
|---|---|---|
| L1 | Closed-world system prompt: LLM hanya boleh merujuk context yang dikirim | Preventif |
| L2 | Structured JSON output schema dengan field `dependency_chain` wajib diisi | Preventif |
| L3 | Post-LLM programmatic validation: hapus node_id yang tidak ada di `valid_node_ids` | **Korektif — paling kritis** |
| L4 | Confidence + source tagging per item output (`structural`/`semantic`/`both`) | Informatif |

L3 adalah lapisan terpenting — bersifat deterministik, tidak bergantung pada perilaku LLM. Semua hallucination yang lolos dari L1–L2 ditangkap di L3 dan di-log untuk analisis evaluasi.

## Ablation Configuration (untuk evaluasi)

Tiga baseline dijalankan dengan flag di `config.yaml`, tanpa membuat sistem baru:
- **KG only:** aktifkan Lane A, matikan Lane B
- **RAG only:** aktifkan Lane B, matikan Lane A
- **Hybrid (full):** kedua lane aktif

Log per run: chunks yang masuk context, hallucinations detected, token count actual.

---

# Evaluation Plan (Final)
> Ditambahkan berdasarkan sesi desain evaluasi. Maksimal 3 jenis evaluasi sesuai guardrail R4.
> Tiga jenis yang dipilih: (1) Functional test, (2) P/R/F1 + baseline comparison, (3) Ablation study.

## Ground Truth Protocol

**Annotator:** 2 orang (researcher + 1 peer developer Laravel).
**Target:** κ ≥ 0.70 (Cohen's Kappa per kategori direct/indirect/potential).
**Format:** JSON per skenario — ground truth dibagi tiga kategori, bukan flat list.
**Projects:** `invoiceninja/invoiceninja` + `monicahq/monica` — versi pinned (specific commit tag).

Ground truth wajib tiga kategori agar evaluasi bisa mengukur kategorisasi, bukan hanya detection:
```
ground_truth = { "direct": [...], "indirect": [...], "potential": [...] }
```

## Metrics (Final)

| Variant | Cara hitung | Digunakan untuk |
|---|---|---|
| Flat P/R/F1 | Set-based, abaikan kategori | **Metrik utama** — baseline comparison |
| Category-weighted F1 | Bobot direct=3, indirect=2, potential=1 | Metrik sekunder — kategorisasi |
| Macro-average | Rata-rata 25 skenario | **Angka final yang dilaporkan di thesis** |
| Lenient matching | Benar jika ditemukan di kategori manapun | Metrik utama |
| Strict matching | Benar hanya jika kategori cocok | Metrik tambahan |
| Hallucination rate | Items dihapus L3 / total LLM output | Per baseline |

## Evaluation Scenarios (25 total)

| Type | Count | Complexity | Focus |
|---|:---:|---|---|
| T1 · Migration change | 6 | Medium–High | Schema change, dependency chain terpanjang |
| T2 · Model change | 5 | Medium | ORM relationship, fillable, scope |
| T3 · Controller change | 4 | Low–Medium | Method, injection, view rendering |
| T4 · Service change | 4 | Medium | Method rename, model dependency |
| T5 · Route change | 3 | Low | URI, middleware, deprecation |
| T6 · Cross-cutting | 3 | High | Stress test, multi-component changes |

5 skenario pertama (SC-01 s.d. SC-05) harus ditulis sebelum implementasi dimulai — berfungsi ganda sebagai test case unit testing parser dan KG builder.

## Baseline Comparison (4 conditions — 1 codebase, dikontrol via config.yaml)

| Condition | KG | RAG | LLM | Hipotesis |
|---|:---:|:---:|:---:|---|
| B1 · KG only | ✓ | ✗ | ✗ | Precision tinggi, recall terbatas |
| B2 · RAG only | ✗ | ✓ | ✓ | Recall lebih tinggi, precision lebih rendah |
| B3 · KG + LLM | ✓ | ✗ | ✓ | Isolasi kontribusi RAG |
| **B4 · Hybrid** | ✓ | ✓ | ✓ | **Hipotesis: F1 tertinggi** |

Hipotesis utama: H1 (B4 recall > B1), H2 (B4 precision > B2), H3 (B4 recall > B3), H4 (B4 hallucination rate < B2).

## Ablation Study (4 ablations — prioritas A1 dan A4)

| ID | Variabel | Range | Memvalidasi | Prioritas |
|---|---|---|---|---|
| A1 | max_depth | {1, 2, 3, 4} | GS2: depth=3 optimal | **Tertinggi** |
| A2 | lane_a:lane_b ratio | {70:10, 40:40, 10:70} | AD5: 40/40 budget | Medium |
| A3 | chunking strategy | file-level vs method-level | AD3: method chunking | Medium |
| A4 | hallucination rate per baseline | B2, B3, B4 | L3 effectiveness | **Tertinggi (novelty)** |

## Expert Evaluation (Opsional)

Tidak dalam scope utama (guardrail R4). Hanya dilakukan jika:
- Ada ≥ 2 developer Laravel berpengalaman (≥2 tahun) yang tersedia sebelum deadline
- Waktu ≥ 2 minggu untuk pelaksanaan + analisis

Format minimal: 5 skenario, kuesioner 3 pertanyaan (relevance Q1, explainability Q2, missed components Q3 open-ended), satu sesi 30 menit per partisipan. Jika tidak feasible → Future Work.

## Reproducibility Requirements

- `temperature: 0` atau fix seed untuk semua LLM calls
- Log full prompt + response per skenario per run
- Jalankan setiap kondisi minimal 3× untuk mengukur LLM variance
- Semua dependency di-pin dengan version hash di `requirements.txt`

---

# Implementation Roadmap (Final)
> Ditambahkan berdasarkan sesi desain roadmap. Total estimasi: 12–18 minggu.
> Critical path: P0 → P1 → P2 → P3 → P4 → P6. P5 paralel dengan P4.

## Phase Summary

| Phase | Focus | Duration | Gate |
|---|---|---|---|
| P0 · Preparation | Env + fixture + 5 scenarios + FROZEN_DECISIONS.md | 1–2 wk | Schema frozen, supervisor approval |
| P1 · Static Analysis | M1 parser — Route→Migration→Model→Controller→Service→View | 2–3 wk | test_m1.py 100% on fixture + real projects |
| P2 · Knowledge Graph | M2 KG Builder (NetworkX MultiDiGraph) + M4A BFS traversal | 2 wk | All 10 edge types confirmed, BFS correct on SC-01–02 |
| P3 · RAG Pipeline | M3 chunker + embedder + M4B retrieval + context fusion | 2 wk | KG↔VectorDB bridge confirmed, idempotent chunks |
| P4 · LLM Integration | M5 prompt + LLMProvider + L1–L4 hallucination mitigation | 1–2 wk | E2E valid ImpactReport on SC-01–05 |
| P5 · Eval Preparation | 25 scenarios + κ ≥ 0.70 + runner.py + config B1–B4 | 2 wk | All gates ready before P6 |
| P6 · Experiments | B1–B4 baseline runs + A1/A4 ablation + analysis + Ch4 | 2–3 wk | H1–H4 answered empirically |

## Key Implementation Decisions

**Parser order (P1):** Route → Migration → Model → Controller → Service → View.
Alasan: Route paling sederhana; Migration paling isolated; Model adalah anchor ke Migration; Controller paling kompleks (3 edge types); View menggunakan regex bukan AST.

**Graph type:** `nx.MultiDiGraph` — bukan `DiGraph`. DiGraph silently overwrites edge jika source + target sama (bug sulit di-debug ketika ada dua `uses` edges dari Controller dan Service ke Model yang sama).

**BFS implementation:** `graph.reverse(copy=False)` untuk forward traversal — zero-cost NetworkX built-in.

**Prompt engineering order (P4):** system prompt tanpa constraint dulu → tambah L1 (closed-world) → tambah L2 (JSON schema) → implementasi L3 (programmatic validation). Jangan mulai prompt engineering sebelum M4 fusion output sempurna.

**P5 paralel dengan P4:** scenario writing tidak bergantung pada implementasi — bisa dimulai sejak P0 selesai.

## Critical Path

```
P0 → P1 → P2 → P3 → P4 ──→ P6
                        ↑
                   P5 ──┘  (paralel dengan P4)

Writing track: mulai W6 (setelah P2)
Ch1–Ch2 → Ch3 → Ch4 → Ch5
```

## Risk Register per Phase

| Phase | Risiko terbesar | Mitigasi |
|---|---|---|
| P0 | tree-sitter-php tidak bisa parse semua pola PHP | Test pada real project file sebelum commit ke toolchain |
| P1 | Cross-file FQCN resolution gagal untuk edge cases | Log UNRESOLVED, jangan crash; cover edge cases di unit test |
| P2 | KG schema berubah karena edge type terlewat | FROZEN_DECISIONS.md — perubahan perlu approval supervisor |
| P3 | chunk_id mismatch antara KG dan ChromaDB | Integration test wajib: setiap node_id di KG harus punya chunk_id valid |
| P4 | LLM tidak mematuhi JSON schema secara konsisten | Retry logic dengan explicit schema reminder di retry prompt |
| P5 | κ < 0.70 setelah anotasi selesai | Mulai 5 skenario, hitung κ awal, adjust ambiguity rules sebelum lanjut |
| P6 | B4 tidak lebih baik dari semua baseline | Analisis error case per skenario — tetap kontribusi ilmiah yang valid |

---

# All Final Decisions — Quick Reference

## Research
- **Gap diklaim:** static analysis tanpa reasoning · RAG tanpa graph structure · tidak ada sistem PHP MVC impact analysis
- **Novelty:** schema (MVC KG) + pipeline (dual-lane retrieval) + output (explainable dependency chain)
- **Scope:** PHP · Laravel only · static analysis · impact analysis output only

## System Architecture
- **Modules:** M1 Parser → M2 KG Builder → M3 Indexer → M4 Retriever → M5 LLM
- **Pipelines:** offline (M1→M2→M3, run once) · online (M4→M5, per query)
- **Stack:** Python 3.11 · tree-sitter-php · NetworkX MultiDiGraph · ChromaDB · text-embedding-3-small · Claude/GPT-4o API · CLI only

## Knowledge Graph (frozen — do not change)
- **Nodes (6):** Route · Controller · Model · Migration · Service · View
- **Edges (10):** dispatches_to · uses(×2) · depends_on(×2) · renders · defined_by · relates_to · extends · includes
- **PK:** FQCN for class nodes · `{METHOD}:{uri}` for Route · dot-notation for View
- **chunk_id** on every node = bridge to vector DB (mandatory)
- **Traversal:** BFS max_depth=3 · forward = `graph.reverse(copy=False)`

## RAG Pipeline (frozen)
- **Chunking:** method-level + class context header prepend · fallback file-level for Migration/Route/View
- **Retrieval:** Lane A graph-seeded (chunk_id fetch) + Lane B cosine top-k=10
- **Ranking:** `(1/hop_depth × 0.6 + sim_score × 0.4) × lane_weight` · bonus 1.2 if both lanes
- **Budget:** 4000 tok · 40% structural / 40% semantic / 20% prompt

## Hallucination Mitigation (frozen)
- **L1** closed-world system prompt · **L2** structured JSON schema · **L3** post-LLM validation (most critical) · **L4** source tagging

## Evaluation (frozen)
- **Ground truth:** 2 annotators · 3 categories (direct/indirect/potential) · κ ≥ 0.70 · 25 scenarios · pinned project versions
- **Metrics:** flat P/R/F1 lenient (primary) · weighted F1 · macro-average · hallucination rate
- **Baselines:** B1 KG-only · B2 RAG-only · B3 KG+LLM · B4 Hybrid (proposed)
- **Ablation:** A1 max_depth · A4 hallucination rate (both highest priority)

## Implementation Order
`P0 (freeze) → P1 (parser) → P2 (KG+BFS) → P3 (RAG) → P4 (LLM) → P6 (experiments)` · P5 parallel with P4