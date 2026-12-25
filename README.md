# ContextForge

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini-gemini--3.5--flash--lite-4285F4?logo=google&logoColor=white)
![Meko MCP](https://img.shields.io/badge/Meko-MCP%202.4.1-6E56CF)
![pytest](https://img.shields.io/badge/pytest-25%20passed-0A9EDC?logo=pytest&logoColor=white)
![matplotlib](https://img.shields.io/badge/matplotlib-3.11.2-11557C)
![HackerEarth](https://img.shields.io/badge/HackerEarth-ContextCon-2C3454?logo=hackerearth&logoColor=white)
![Benchmark](https://img.shields.io/badge/Benchmark-12%20tasks%20%7C%2024%20runs-2ea44f)
![Token Delta](https://img.shields.io/badge/Token%20Delta--4.08%25%20overall-0969da)



Built for the **ContextCon Hackathon**, **ContextForge** is a reproducible, 12-task Software Engineering Intelligence benchmark evaluating whether externalized MCP memory (Meko Context Engine) reduces token usage and preserves factual accuracy across multi-agent handoffs compared to a standard in-process verbatim history baseline. Rather than claiming memory always wins, this project measures the real-world trade-offs across token efficiency, latency overhead, and strict task reliability.

## Demo Video

[![Watch the ContextForge Demo Video](https://img.youtube.com/vi/Gl8a5pLIm9w/maxresdefault.jpg)](https://youtu.be/Gl8a5pLIm9w)

Watch the 3:38 walkthrough covering the 4-stage pipeline, the `run_id` isolation fix (`CF-PROBE-001`), the full 12-task benchmark results, latency and reliability trade-offs, and offline reproducibility.


---

## Overview & Experimental Setup

ContextForge runs a 4-stage sequential agent pipeline—**`Research` → `Analysis` → `Execution` → `Verification`**—across two isolated execution modes:

1. **`baseline` mode**: Passes the initial task brief plus the full verbatim accumulated outputs of all preceding stages into each handoff (`meko_calls = 0`).
2. **`meko` mode**: Creates a fresh Meko conversation per run with a unique `session_id`, stores each non-final stage output via `memory_add`, and retrieves up to `limit=3` memories per downstream handoff using `run_id`-scoped `memory_search` (`run_id=conversation_id`), deduplicated and bounded to a **6,000-character** combined retrieved-context cap.

### Benchmark Design
- **12 paired tasks** across 3 horizon tiers (`4 short`, `4 medium`, `4 long`; `24` total runs) covering API contracts, numeric SLA budgets, security policies, incident postmortems, evolving specifications, and distractor context.
- **Strict fairness**: Both modes use the same `GeminiClient` (`gemini-3.5-flash-lite`), identical stage system prompts (including plain-text unit formatting rules), and the same deterministic regex/literal evaluator (`benchmarks/evaluator.py`) without an LLM judge.
- **Persistence & safety**: `run_benchmark.py` writes incrementally after every task/mode via atomic `os.replace` writes and enforces `--resume` / `--overwrite` guards so existing results cannot be silently overwritten.

---

## Architecture & Repository Layout

```text
ContextForge/
├── assets/                     # Generated matplotlib charts (PNG)
├── benchmarks/
│   ├── evaluator.py            # Deterministic case/whitespace-normalized & regex evaluator
│   ├── schema.py               # Pydantic v2 models (BenchmarkTask, EvaluationResult, RunMetrics)
│   └── tasks.py                # 12 Software Engineering Intelligence tasks (4/4/4)
├── clients/
│   ├── gemini_client.py        # google-genai wrapper extracting usage_metadata tokens
│   └── meko_client.py          # Async mcp==2.4.1 Streamable HTTP client with call/latency tracking
├── orchestrator/
│   └── runner.py               # 4-stage pipeline runner (baseline vs. meko)
├── results/
│   ├── benchmark_results.json  # Complete 12-task paired results & stage outputs
│   └── smoke_test_se_short_01.json
├── tests/
│   ├── test_benchmark_runner.py
│   ├── test_benchmarks.py
│   └── test_orchestrator.py
├── discover_meko.py            # Phase 1 read-only MCP tool & schema discovery
├── inspect_conversation_schema.py
├── verify_meko_roundtrip.py    # Phase 1 write/read roundtrip verification
├── run_smoke_test.py           # Single-task (se-short-01) smoke test
├── run_benchmark.py            # 12-task benchmark runner with --resume / --overwrite / --tasks
└── generate_charts.py          # Generates charts in assets/ from results/benchmark_results.json
```

---

## Key Benchmark Results

All metrics below are measured directly from [`results/benchmark_results.json`](results/benchmark_results.json) (`metadata.is_complete_12_task_run: true`, `12/12` paired tasks completed, `0` API/transport errors):

- **Overall token reduction**: **-4.08%** (`51,408` Meko vs. `53,593` Baseline total tokens). The strongest savings occurred in **medium** tasks (**-10.45%**, with all 4/4 medium tasks saving tokens), **-2.72%** in **short** tasks, and a **+1.59% increase** in **long** tasks.
- **Quality & pass rates**: Assertion pass rate was **95.06%** (Meko) vs. **96.30%** (Baseline); task pass rate was **8/12 (66.67%)** (Meko) vs. **10/12 (83.33%)** (Baseline).
- **Latency trade-off**: Meko's mean measured MCP latency was **13,614.24 ms (~13.61s)** across `7.0` MCP calls/task, while the actual end-to-end wall-clock increase was **+14,258.53 ms (~14.26s)** (`29,199.13 ms` vs. `14,940.60 ms`, **+95.4%**).

### Overall Summary (12 Paired Tasks)

| Metric | Baseline | Meko | Delta / Notes |
| :--- | ---: | ---: | :--- |
| **Mean / Total `input_tokens`** | 2,874.58 / 34,495 | 2,725.00 / 32,700 | -1,795 (-5.20%) |
| **Mean / Total `output_tokens`** | 1,591.50 / 19,098 | 1,559.00 / 18,708 | -390 (-2.04%) |
| **Mean / Total `total_tokens`** | 4,466.08 / 53,593 | 4,284.00 / 51,408 | **-4.08%** (-2,185) |
| **Assertion Pass Rate** | 96.30% | 95.06% | -1.24 pp |
| **Task Pass Rate** | 83.33% (10/12) | 66.67% (8/12) | -16.66 pp |
| **Mean `gemini_latency_ms`** | 14,850.47 ms | 15,583.89 ms | +733.42 ms |
| **Mean `meko_latency_ms`** | 0.00 ms | 13,614.24 ms | +13,614.24 ms |
| **Mean `total_wall_clock_ms`** | 14,940.60 ms | 29,199.13 ms | **+14,258.53 ms (+95.4%)** |
| **Mean `meko_calls`** | 0.0 | 7.0 | 7 calls/task |

### Summary by Tier

| Tier (4 tasks each) | Baseline Total Tokens (Mean) | Meko Total Tokens (Mean) | Token Delta | Baseline Pass (Assertions) | Meko Pass (Assertions) | Baseline Wall (ms) | Meko Wall (ms) |
| :--- | ---: | ---: | ---: | :--- | :--- | ---: | ---: |
| **short** | 13,655 (3,413.75) | 13,283 (3,320.75) | **-2.72%** | 100.0% (100.0%) | 100.0% (100.0%) | 11,149.80 | 27,623.02 |
| **medium** | 20,327 (5,081.75) | 18,203 (4,550.75) | **-10.45%** | 75.0% (96.15%) | 50.0% (92.31%) | 16,985.74 | 35,052.00 |
| **long** | 19,611 (4,902.75) | 19,922 (4,980.50) | **+1.59%** | 75.0% (93.10%) | 50.0% (93.10%) | 16,686.26 | 24,922.37 |

### Visualizations

![Tokens by Tier](assets/tokens_by_tier.png)

![Latency Breakdown](assets/latency_breakdown.png)

![Per-Task Token Delta](assets/task_token_delta.png)

### Complete 12-Task Results

| `task_id` | Tier | Baseline Tokens | Meko Tokens | Token Delta | Baseline Pass | Meko Pass | Baseline Wall (s) | Meko Wall (s) |
| :--- | :--- | ---: | ---: | ---: | :--- | :--- | ---: | ---: |
| `se-short-01` | short | 5,486 | 4,993 | -8.99% | ✅ (7/7) | ✅ (7/7) | 17.94 | 35.98 |
| `se-short-02` | short | 3,023 | 3,001 | -0.73% | ✅ (6/6) | ✅ (6/6) | 7.18 | 23.57 |
| `se-short-03` | short | 2,336 | 2,723 | +16.57% | ✅ (6/6) | ✅ (6/6) | 9.89 | 33.33 |
| `se-short-04` | short | 2,810 | 2,566 | -8.68% | ✅ (7/7) | ✅ (7/7) | 9.59 | 17.61 |
| `se-medium-01` | medium | 3,984 | 3,556 | -10.74% | ✅ (6/6) | ✅ (6/6) | 17.41 | 40.54 |
| `se-medium-02` | medium | 5,539 | 4,658 | -15.91% | ✅ (6/6) | ✅ (6/6) | 18.63 | 33.46 |
| `se-medium-03` | medium | 3,978 | 3,920 | -1.46% | ✅ (7/7) | ❌ (6/7) | 16.94 | 35.37 |
| `se-medium-04` | medium | 6,826 | 6,069 | -11.09% | ❌ (6/7) | ❌ (6/7) | 14.96 | 30.84 |
| `se-long-01` | long | 4,985 | 4,621 | -7.30% | ❌ (5/7) | ❌ (6/7) | 18.24 | 25.76 |
| `se-long-02` | long | 3,834 | 4,292 | +11.95% | ✅ (7/7) | ✅ (7/7) | 17.55 | 26.07 |
| `se-long-03` | long | 6,061 | 5,163 | -14.82% | ✅ (8/8) | ✅ (8/8) | 20.38 | 25.16 |
| `se-long-04` | long | 4,731 | 5,846 | +23.57% | ✅ (7/7) | ❌ (6/7) | 10.57 | 22.70 |

---

## Failure Analysis (All 7 Assertion Misses)

Inspecting the saved `stage_outputs` across all 24 runs shows **0/7** misses were complete conceptual omissions:

- **6/7 were unit or formatting mismatches**:
  - `se-medium-03` (Meko): wrote `300s` instead of `300 seconds` (`re:\b300\s*seconds?\b`).
  - `se-medium-04` (Baseline): split `Method: GET` and `Path: /v1/inventory/{sku_id}` into separate fields instead of `GET /v1/inventory/{sku_id}`.
  - `se-long-01` (Baseline): wrote `50.0 percent` instead of `50%` (`re:\b50%`) and `30s` instead of `30 seconds` (`re:\b30[-\s]*seconds?\b`).
  - `se-long-01` (Meko): wrote `30s` instead of `30 seconds`.
  - `se-long-04` (Meko): wrote hyphenated `24-hour` instead of space-separated `24 hours` (`re:\b24\s*hours?\b`).
- **1/7 was a true handoff regression**:
  - `se-medium-04` (Meko): `Research` hallucinated `available_quantity` before Stage 2 introduced `available_qty`; `Analysis` correctly stated `available_qty`, but `Execution` and `Verification` reverted to `available_quantity`.

---

## Engineering Findings & Trade-Offs

- **Where Meko helped**: All 4 `medium` tasks reduced token usage (**-10.45%** tier delta, peaking at **-15.91%** on `se-medium-02`) and `se-long-03` saved **-14.82%** tokens while maintaining `8/8` assertions.
- **Where Meko hurt**: `long` tasks showed a net **+1.59%** token increase (driven by `se-long-04` at **+23.57%** and `se-long-02` at **+11.95%**), and 7 sequential MCP round-trips added **~13.6s** of MCP latency per task, nearly doubling end-to-end wall-clock time (`29.20s` vs. `14.94s`).
- **Cross-run contamination fix**: During Phase 4 smoke testing, `context_search` retrieved prior-run probe memories (`CF-PROBE-001`) from the shared datapack because `context_search` does not support `run_id` filtering. Switching `orchestrator/runner.py` to `memory_search` with `run_id=conversation_id` and `limit=3` eliminated cross-run leakage (verified in both the final smoke test and the 12-task run).

---

## Reproducing Offline & Live

### Offline Verification (No API Calls)
```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -v
# 25 passed
```

### Regenerate Charts from Saved Results
```powershell
.\.venv\Scripts\python.exe generate_charts.py
```

### Run or Resume Live Benchmark
Ensure `.env` contains valid `MEKO_API_KEY`, `MEKO_DATAPACK_ID`, and `GEMINI_API_KEY` (see `.env.example`):

```powershell
# Run full 12-task benchmark (fails safely if results/benchmark_results.json exists)
.\.venv\Scripts\python.exe run_benchmark.py

# Resume an interrupted or partially failed run
.\.venv\Scripts\python.exe run_benchmark.py --resume

# Replace an existing results file from scratch
.\.venv\Scripts\python.exe run_benchmark.py --overwrite
```
