import argparse
import asyncio
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from benchmarks.schema import BenchmarkTask, RunMetrics
from benchmarks.tasks import BENCHMARK_TASKS
from clients.gemini_client import GeminiClient
from clients.meko_client import MekoClient
from orchestrator.runner import (
    DEFAULT_MEMORY_LIMIT,
    MAX_RETRIEVED_CONTEXT_CHARS,
    run_task,
)

BENCHMARK_VERSION = "1.0"
DEFAULT_OUTPUT_PATH = Path("results") / "benchmark_results.json"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Atomically write JSON to `path` using a temporary file and os.replace()."""
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, indent=2, ensure_ascii=False)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            tmp_file.write(serialized)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def select_tasks(tasks_arg: str | None) -> list[BenchmarkTask]:
    """Select benchmark tasks in canonical short -> medium -> long order."""
    if not tasks_arg:
        return list(BENCHMARK_TASKS)

    requested_ids = [part.strip() for part in tasks_arg.split(",") if part.strip()]
    if not requested_ids:
        raise ValueError("--tasks was provided but no valid task IDs were found.")

    valid_ids = {task.id for task in BENCHMARK_TASKS}
    invalid_ids = [tid for tid in requested_ids if tid not in valid_ids]
    if invalid_ids:
        ordered_valid = ", ".join(task.id for task in BENCHMARK_TASKS)
        raise ValueError(
            f"Invalid task ID(s): {', '.join(invalid_ids)}. "
            f"Valid task IDs are: {ordered_valid}"
        )

    requested_set = set(requested_ids)
    return [task for task in BENCHMARK_TASKS if task.id in requested_set]


def is_record_completed(record: dict[str, Any] | None) -> bool:
    """Return True only when a saved task/mode record completed without error."""
    if not isinstance(record, dict):
        return False
    return record.get("error") is None and isinstance(record.get("metrics"), dict)


def _aggregate_mode_runs(
    records: list[dict[str, Any] | None],
) -> dict[str, Any]:
    completed_metrics = [
        r["metrics"]
        for r in records
        if is_record_completed(r) and r is not None
    ]
    failed_runs = sum(
        1 for r in records if isinstance(r, dict) and r.get("error") is not None
    )
    missing_runs = sum(1 for r in records if r is None)
    n = len(completed_metrics)

    if n == 0:
        return {
            "completed_runs": 0,
            "failed_runs": failed_runs,
            "missing_runs": missing_runs,
            "mean_input_tokens": None,
            "total_input_tokens": None,
            "mean_output_tokens": None,
            "total_output_tokens": None,
            "mean_total_tokens": None,
            "total_tokens": None,
            "mean_gemini_latency_ms": None,
            "mean_meko_latency_ms": None,
            "mean_total_wall_clock_ms": None,
            "mean_meko_calls": None,
            "assertion_pass_rate": None,
            "task_pass_rate": None,
        }

    total_in = sum(m["input_tokens"] for m in completed_metrics)
    total_out = sum(m["output_tokens"] for m in completed_metrics)
    total_tok = sum(m["total_tokens"] for m in completed_metrics)
    assertions_passed = sum(m["assertions_passed"] for m in completed_metrics)
    assertions_total = sum(m["assertions_total"] for m in completed_metrics)
    tasks_passed = sum(1 for m in completed_metrics if m["passed"])

    return {
        "completed_runs": n,
        "failed_runs": failed_runs,
        "missing_runs": missing_runs,
        "mean_input_tokens": round(total_in / n, 2),
        "total_input_tokens": total_in,
        "mean_output_tokens": round(total_out / n, 2),
        "total_output_tokens": total_out,
        "mean_total_tokens": round(total_tok / n, 2),
        "total_tokens": total_tok,
        "mean_gemini_latency_ms": round(
            sum(m["gemini_latency_ms"] for m in completed_metrics) / n, 2
        ),
        "mean_meko_latency_ms": round(
            sum(m["meko_latency_ms"] for m in completed_metrics) / n, 2
        ),
        "mean_total_wall_clock_ms": round(
            sum(m["total_wall_clock_ms"] for m in completed_metrics) / n, 2
        ),
        "mean_meko_calls": round(sum(m["meko_calls"] for m in completed_metrics) / n, 2),
        "assertion_pass_rate": (
            round(assertions_passed / assertions_total, 4) if assertions_total > 0 else None
        ),
        "task_pass_rate": round(tasks_passed / n, 4),
    }


def _compute_scope_summary(
    tasks: list[BenchmarkTask],
    results_by_task: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    baseline_records: list[dict[str, Any] | None] = []
    meko_records: list[dict[str, Any] | None] = []
    paired_baseline_tokens = 0
    paired_meko_tokens = 0
    paired_count = 0

    for task in tasks:
        task_entry = results_by_task.get(task.id, {})
        b_rec = task_entry.get("baseline")
        m_rec = task_entry.get("meko")
        baseline_records.append(b_rec)
        meko_records.append(m_rec)

        if is_record_completed(b_rec) and is_record_completed(m_rec):
            assert b_rec is not None and m_rec is not None
            paired_count += 1
            paired_baseline_tokens += b_rec["metrics"]["total_tokens"]
            paired_meko_tokens += m_rec["metrics"]["total_tokens"]

    token_delta_pct: float | None = None
    if paired_count > 0 and paired_baseline_tokens > 0:
        token_delta_pct = round(
            ((paired_meko_tokens - paired_baseline_tokens) / paired_baseline_tokens) * 100.0,
            2,
        )

    return {
        "tasks_in_scope": len(tasks),
        "paired_tasks_completed": paired_count,
        "is_complete": paired_count == len(tasks) and len(tasks) > 0,
        "baseline": _aggregate_mode_runs(baseline_records),
        "meko": _aggregate_mode_runs(meko_records),
        "paired_comparison": {
            "paired_tasks_count": paired_count,
            "paired_baseline_total_tokens": paired_baseline_tokens if paired_count > 0 else None,
            "paired_meko_total_tokens": paired_meko_tokens if paired_count > 0 else None,
            "meko_vs_baseline_token_delta_pct": token_delta_pct,
        },
    }


def compute_summary(
    tasks: list[BenchmarkTask],
    results_by_task: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compute overall and tier-level (short/medium/long) paired summaries."""
    by_tier: dict[str, Any] = {}
    for tier in ("short", "medium", "long"):
        tier_tasks = [t for t in tasks if t.tier == tier]
        if tier_tasks:
            by_tier[tier] = _compute_scope_summary(tier_tasks, results_by_task)

    return {
        "overall": _compute_scope_summary(tasks, results_by_task),
        "by_tier": by_tier,
    }


def _load_existing_results(output_path: Path) -> dict[str, Any]:
    if not output_path.exists():
        return {}
    raw = json.loads(output_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return {}
    return raw


def _build_document(
    selected_tasks: list[BenchmarkTask],
    results_by_task: dict[str, dict[str, Any]],
    model_name: str,
    started_at: str,
) -> dict[str, Any]:
    summary = compute_summary(selected_tasks, results_by_task)
    paired_completed = summary["overall"]["paired_tasks_completed"]
    is_full_12_task_complete = (
        len(selected_tasks) == len(BENCHMARK_TASKS)
        and paired_completed == len(BENCHMARK_TASKS)
    )
    return {
        "metadata": {
            "benchmark_version": BENCHMARK_VERSION,
            "model": model_name,
            "started_at": started_at,
            "updated_at": _utc_now_iso(),
            "task_ids": [t.id for t in selected_tasks],
            "expected_total_tasks": len(BENCHMARK_TASKS),
            "paired_tasks_completed": paired_completed,
            "is_complete_12_task_run": is_full_12_task_complete,
            "config": {
                "meko_memory_limit": DEFAULT_MEMORY_LIMIT,
                "max_retrieved_context_chars": MAX_RETRIEVED_CONTEXT_CHARS,
            },
        },
        "results": results_by_task,
        "summary": summary,
    }


def validate_output_mode(output_path: Path, resume: bool, overwrite: bool) -> None:
    """Validate output file safety and mutually exclusive resume/overwrite flags."""
    if resume and overwrite:
        raise ValueError("--resume and --overwrite are mutually exclusive; choose one.")
    if output_path.exists() and not resume and not overwrite:
        raise FileExistsError(
            f"Output file '{output_path}' already exists. "
            "Pass --resume to continue or --overwrite to replace it."
        )


async def run_benchmark(
    tasks: list[BenchmarkTask],
    gemini: Any,
    meko: Any,
    output_path: Path = DEFAULT_OUTPUT_PATH,
    resume: bool = False,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Execute benchmark tasks sequentially (baseline then meko) with atomic persistence."""
    validate_output_mode(output_path=output_path, resume=resume, overwrite=overwrite)
    existing = _load_existing_results(output_path) if resume else {}
    results_by_task: dict[str, dict[str, Any]] = (
        dict(existing.get("results", {})) if isinstance(existing.get("results"), dict) else {}
    )
    started_at = (
        existing.get("metadata", {}).get("started_at")
        if isinstance(existing.get("metadata"), dict) and existing.get("metadata", {}).get("started_at")
        else _utc_now_iso()
    )
    model_name = getattr(gemini, "model", "unknown")

    total = len(tasks)
    for idx, task in enumerate(tasks, start=1):
        task_entry = results_by_task.setdefault(task.id, {"tier": task.tier})
        task_entry["tier"] = task.tier

        for mode in ("baseline", "meko"):
            typed_mode: Literal["baseline", "meko"] = mode
            existing_rec = task_entry.get(mode)
            if resume and is_record_completed(existing_rec):
                print(f"[{idx}/{total}] {task.id} | {mode} (skipped - already completed)")
                continue

            print(f"[{idx}/{total}] {task.id} | {mode}")
            stage_outputs: dict[str, str] = {}
            metrics: RunMetrics | None = None
            error_info: dict[str, str] | None = None

            try:
                metrics = await run_task(
                    task=task,
                    mode=typed_mode,
                    gemini=gemini,
                    meko=meko if typed_mode == "meko" else None,
                    stage_outputs=stage_outputs,
                )
            except Exception as exc:
                error_info = {
                    "type": type(exc).__name__,
                    "message": str(exc),
                }
                print(
                    f"    ERROR in {task.id} ({mode}): {error_info['type']}: {error_info['message']}",
                    file=sys.stderr,
                )

            task_entry[mode] = {
                "task_id": task.id,
                "tier": task.tier,
                "mode": mode,
                "completed_at": _utc_now_iso(),
                "metrics": metrics.model_dump() if metrics is not None else None,
                "stage_outputs": stage_outputs,
                "error": error_info,
            }

            doc = _build_document(tasks, results_by_task, model_name, started_at)
            atomic_write_json(output_path, doc)

    final_doc = _build_document(tasks, results_by_task, model_name, started_at)
    atomic_write_json(output_path, final_doc)
    return final_doc


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="ContextForge 12-task Software Engineering Intelligence Benchmark Runner"
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Skip completed task/mode combinations already saved in the results file; retry failed or missing ones.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace an existing results file from scratch (mutually exclusive with --resume).",
    )
    parser.add_argument(
        "--tasks",
        type=str,
        default=None,
        help="Comma-separated list of task IDs to execute (e.g. se-short-01,se-medium-02).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="Output JSON path (default: results/benchmark_results.json).",
    )
    return parser.parse_args(argv)


async def _main_async(args: argparse.Namespace) -> int:
    selected_tasks = select_tasks(args.tasks)
    validate_output_mode(
        output_path=args.output, resume=args.resume, overwrite=args.overwrite
    )
    gemini = GeminiClient()
    async with MekoClient() as meko:
        doc = await run_benchmark(
            tasks=selected_tasks,
            gemini=gemini,
            meko=meko,
            output_path=args.output,
            resume=args.resume,
            overwrite=args.overwrite,
        )
    overall = doc["summary"]["overall"]
    print(
        f"\nBenchmark finished. Paired tasks completed: "
        f"{overall['paired_tasks_completed']}/{overall['tasks_in_scope']}. "
        f"Saved to {args.output}"
    )
    return 0


def main(argv: list[str] | None = None) -> None:
    try:
        args = parse_args(argv)
        sys.exit(asyncio.run(_main_async(args)))
    except (ValueError, FileExistsError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)
    except Exception as exc:
        print(f"ERROR: Benchmark runner failed ({type(exc).__name__}): {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
