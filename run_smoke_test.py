import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from benchmarks.schema import RunMetrics
from benchmarks.tasks import get_task_by_id
from clients.gemini_client import GeminiClient
from clients.meko_client import MekoClient
from orchestrator.runner import run_task

TASK_ID = "se-short-01"
OUTPUT_PATH = Path("results") / "smoke_test_se_short_01.json"


def _summary_row(metrics: RunMetrics) -> dict[str, Any]:
    return {
        "input_tokens": metrics.input_tokens,
        "output_tokens": metrics.output_tokens,
        "total_tokens": metrics.total_tokens,
        "gemini_latency_ms": round(metrics.gemini_latency_ms, 2),
        "meko_latency_ms": round(metrics.meko_latency_ms, 2),
        "total_wall_clock_ms": round(metrics.total_wall_clock_ms, 2),
        "meko_calls": metrics.meko_calls,
        "assertions": f"{metrics.assertions_passed}/{metrics.assertions_total}",
        "passed": metrics.passed,
        "failure_reasons": metrics.failure_reasons,
    }


def _print_comparison_table(baseline: RunMetrics, meko: RunMetrics) -> None:
    rows = [
        ("input_tokens", str(baseline.input_tokens), str(meko.input_tokens)),
        ("output_tokens", str(baseline.output_tokens), str(meko.output_tokens)),
        ("total_tokens", str(baseline.total_tokens), str(meko.total_tokens)),
        ("gemini_latency_ms", f"{baseline.gemini_latency_ms:.2f}", f"{meko.gemini_latency_ms:.2f}"),
        ("meko_latency_ms", f"{baseline.meko_latency_ms:.2f}", f"{meko.meko_latency_ms:.2f}"),
        ("total_wall_clock_ms", f"{baseline.total_wall_clock_ms:.2f}", f"{meko.total_wall_clock_ms:.2f}"),
        ("meko_calls", str(baseline.meko_calls), str(meko.meko_calls)),
        (
            "assertions_passed/total",
            f"{baseline.assertions_passed}/{baseline.assertions_total}",
            f"{meko.assertions_passed}/{meko.assertions_total}",
        ),
        ("passed", str(baseline.passed), str(meko.passed)),
    ]

    print(f"\nSmoke Test Comparison ({TASK_ID})")
    print("-" * 64)
    print(f"{'Metric':<26} | {'baseline':>16} | {'meko':>16}")
    print("-" * 64)
    for label, b_val, m_val in rows:
        print(f"{label:<26} | {b_val:>16} | {m_val:>16}")
    print("-" * 64)

    if baseline.failure_reasons:
        print(f"baseline failure_reasons: {baseline.failure_reasons}")
    if meko.failure_reasons:
        print(f"meko failure_reasons: {meko.failure_reasons}")


async def main_async() -> int:
    task = get_task_by_id(TASK_ID)
    gemini = GeminiClient()

    print(f"Running smoke test for task '{task.id}' (model={gemini.model})...")
    print("1/2 Executing baseline mode...")
    baseline_stages: dict[str, str] = {}
    baseline_metrics = await run_task(
        task, mode="baseline", gemini=gemini, meko=None, stage_outputs=baseline_stages
    )
    print("    baseline mode completed.")

    print("2/2 Executing meko mode...")
    meko_stages: dict[str, str] = {}
    async with MekoClient() as meko:
        meko_metrics = await run_task(
            task, mode="meko", gemini=gemini, meko=meko, stage_outputs=meko_stages
        )
    print("    meko mode completed.")

    payload = {
        "task_id": task.id,
        "model": gemini.model,
        "baseline": baseline_metrics.model_dump(),
        "meko": meko_metrics.model_dump(),
        "summary": {
            "baseline": _summary_row(baseline_metrics),
            "meko": _summary_row(meko_metrics),
        },
        "stage_outputs": {
            "baseline": baseline_stages,
            "meko": meko_stages,
        },
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Saved smoke test results to: {OUTPUT_PATH}")

    _print_comparison_table(baseline_metrics, meko_metrics)
    return 0


def main() -> None:
    try:
        sys.exit(asyncio.run(main_async()))
    except Exception as exc:
        print(f"ERROR: Smoke test failed ({type(exc).__name__}): {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
