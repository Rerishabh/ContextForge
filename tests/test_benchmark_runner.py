import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from benchmarks.tasks import BENCHMARK_TASKS, get_task_by_id
from clients.gemini_client import GeminiResponse
from run_benchmark import (
    atomic_write_json,
    compute_summary,
    is_record_completed,
    run_benchmark,
    select_tasks,
)


class MockGemini:
    def __init__(self, fail_on_call_index: int | None = None) -> None:
        self.model = "gemini-mock-test"
        self.call_index = 0
        self.fail_on_call_index = fail_on_call_index

    def generate(self, system_prompt: str, user_prompt: str) -> GeminiResponse:
        self.call_index += 1
        if self.fail_on_call_index is not None and self.call_index == self.fail_on_call_index:
            raise RuntimeError("Simulated transient Gemini error")
        return GeminiResponse(
            text="GET /v2/orders uses cursor pagination, default 25, max 100, <= 180ms p95.",
            input_tokens=100,
            output_tokens=25,
            total_tokens=125,
            latency_ms=10.0,
        )


class MockMeko:
    def __init__(self) -> None:
        self.call_count = 0
        self.total_latency_ms = 0.0

    async def create_conversation(self, agent_id: str, title: str, session_id: str) -> str:
        self.call_count += 1
        self.total_latency_ms += 5.0
        return f"conv-{self.call_count}"

    async def add_memory(
        self, text: str, conversation_id: str, agent_id: str
    ) -> dict[str, Any]:
        self.call_count += 1
        self.total_latency_ms += 5.0
        return {"results": [{"id": "m1", "event": "ADD"}]}

    async def search_memory(
        self, query: str, conversation_id: str, run_id: str, limit: int = 3
    ) -> dict[str, Any]:
        self.call_count += 1
        self.total_latency_ms += 5.0
        return {"results": [{"memory": "GET /v2/orders cursor 25 100 180ms"}]}


def test_task_selection_and_ordering() -> None:
    all_tasks = select_tasks(None)
    assert [t.id for t in all_tasks] == [t.id for t in BENCHMARK_TASKS]

    # Out-of-order input should still preserve canonical short -> medium -> long order
    subset = select_tasks("se-long-01, se-short-01")
    assert [t.id for t in subset] == ["se-short-01", "se-long-01"]

    with pytest.raises(ValueError, match="Invalid task ID"):
        select_tasks("se-short-01,does-not-exist")


def test_atomic_write_json_creates_valid_file(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "benchmark_results.json"
    atomic_write_json(target, {"ok": True, "count": 2})
    assert target.exists()
    assert json.loads(target.read_text(encoding="utf-8")) == {"ok": True, "count": 2}
    # Ensure no leftover .tmp files
    assert [p.name for p in target.parent.iterdir()] == ["benchmark_results.json"]


def test_incremental_persistence_and_metrics_stage_separation(tmp_path: Path) -> None:
    output_path = tmp_path / "benchmark_results.json"
    tasks = [get_task_by_id("se-short-01")]
    gemini = MockGemini()
    meko = MockMeko()

    doc = asyncio.run(
        run_benchmark(tasks=tasks, gemini=gemini, meko=meko, output_path=output_path, resume=False)
    )

    assert output_path.exists()
    saved = json.loads(output_path.read_text(encoding="utf-8"))
    assert saved["metadata"]["is_complete_12_task_run"] is False
    assert saved["metadata"]["expected_total_tasks"] == 12

    b_rec = saved["results"]["se-short-01"]["baseline"]
    m_rec = saved["results"]["se-short-01"]["meko"]
    assert b_rec["error"] is None
    assert m_rec["error"] is None
    assert isinstance(b_rec["metrics"], dict)
    assert "stage_outputs" not in b_rec["metrics"]
    assert set(b_rec["stage_outputs"].keys()) == {
        "Research",
        "Analysis",
        "Execution",
        "Verification",
    }
    assert set(m_rec["stage_outputs"].keys()) == {
        "Research",
        "Analysis",
        "Execution",
        "Verification",
    }
    assert doc["summary"]["overall"]["paired_tasks_completed"] == 1


def test_failed_run_recorded_and_retried_on_resume(tmp_path: Path) -> None:
    output_path = tmp_path / "benchmark_results.json"
    tasks = [get_task_by_id("se-short-01")]

    # Fail on 5th Gemini call (1st call of meko mode, after all 4 baseline calls succeed)
    failing_gemini = MockGemini(fail_on_call_index=5)
    meko = MockMeko()

    doc_after_failure = asyncio.run(
        run_benchmark(
            tasks=tasks,
            gemini=failing_gemini,
            meko=meko,
            output_path=output_path,
            resume=False,
        )
    )

    b_rec = doc_after_failure["results"]["se-short-01"]["baseline"]
    m_rec = doc_after_failure["results"]["se-short-01"]["meko"]
    assert is_record_completed(b_rec) is True
    assert is_record_completed(m_rec) is False
    assert m_rec["metrics"] is None
    assert m_rec["error"]["type"] == "RuntimeError"
    assert "Simulated transient Gemini error" in m_rec["error"]["message"]
    assert doc_after_failure["summary"]["overall"]["paired_tasks_completed"] == 0
    assert (
        doc_after_failure["summary"]["overall"]["paired_comparison"][
            "meko_vs_baseline_token_delta_pct"
        ]
        is None
    )

    # Resume with healthy Gemini: baseline should be skipped (0 new calls), meko should be retried (4 calls)
    healthy_gemini = MockGemini()
    doc_resumed = asyncio.run(
        run_benchmark(
            tasks=tasks,
            gemini=healthy_gemini,
            meko=meko,
            output_path=output_path,
            resume=True,
        )
    )

    assert healthy_gemini.call_index == 4
    assert is_record_completed(doc_resumed["results"]["se-short-01"]["meko"]) is True
    assert doc_resumed["summary"]["overall"]["paired_tasks_completed"] == 1
    assert (
        doc_resumed["summary"]["overall"]["paired_comparison"][
            "meko_vs_baseline_token_delta_pct"
        ]
        == 0.0
    )


def test_summary_aggregation_paired_and_missing_results() -> None:
    t1 = get_task_by_id("se-short-01")
    t2 = get_task_by_id("se-medium-01")

    results = {
        "se-short-01": {
            "tier": "short",
            "baseline": {
                "error": None,
                "metrics": {
                    "input_tokens": 800,
                    "output_tokens": 200,
                    "total_tokens": 1000,
                    "gemini_latency_ms": 100.0,
                    "meko_latency_ms": 0.0,
                    "total_wall_clock_ms": 110.0,
                    "meko_calls": 0,
                    "assertions_passed": 7,
                    "assertions_total": 7,
                    "passed": True,
                },
            },
            "meko": {
                "error": None,
                "metrics": {
                    "input_tokens": 500,
                    "output_tokens": 150,
                    "total_tokens": 650,
                    "gemini_latency_ms": 80.0,
                    "meko_latency_ms": 40.0,
                    "total_wall_clock_ms": 125.0,
                    "meko_calls": 7,
                    "assertions_passed": 7,
                    "assertions_total": 7,
                    "passed": True,
                },
            },
        },
        "se-medium-01": {
            "tier": "medium",
            "baseline": {
                "error": None,
                "metrics": {
                    "input_tokens": 900,
                    "output_tokens": 100,
                    "total_tokens": 1000,
                    "gemini_latency_ms": 120.0,
                    "meko_latency_ms": 0.0,
                    "total_wall_clock_ms": 130.0,
                    "meko_calls": 0,
                    "assertions_passed": 5,
                    "assertions_total": 6,
                    "passed": False,
                },
            },
            # Missing meko run for se-medium-01
            "meko": None,
        },
    }

    summary = compute_summary([t1, t2], results)
    overall = summary["overall"]
    assert overall["tasks_in_scope"] == 2
    assert overall["paired_tasks_completed"] == 1
    assert overall["is_complete"] is False
    assert overall["baseline"]["completed_runs"] == 2
    assert overall["meko"]["completed_runs"] == 1
    assert overall["meko"]["missing_runs"] == 1
    # Paired delta uses ONLY se-short-01 (650 vs 1000 => -35.0%)
    assert overall["paired_comparison"]["meko_vs_baseline_token_delta_pct"] == -35.0

    # Medium tier has 0 paired tasks and 0 completed meko runs -> None instead of 0.0
    medium = summary["by_tier"]["medium"]
    assert medium["meko"]["mean_total_tokens"] is None
    assert medium["paired_comparison"]["meko_vs_baseline_token_delta_pct"] is None


def test_existing_output_without_resume_or_overwrite_raises_and_preserves_file(
    tmp_path: Path,
) -> None:
    output_path = tmp_path / "benchmark_results.json"
    original_content = '{"sentinel": "do-not-overwrite"}'
    output_path.write_text(original_content, encoding="utf-8")

    tasks = [get_task_by_id("se-short-01")]
    gemini = MockGemini()
    meko = MockMeko()

    with pytest.raises(FileExistsError, match="--resume.*--overwrite"):
        asyncio.run(
            run_benchmark(
                tasks=tasks,
                gemini=gemini,
                meko=meko,
                output_path=output_path,
                resume=False,
                overwrite=False,
            )
        )

    assert output_path.read_text(encoding="utf-8") == original_content
    assert gemini.call_index == 0
    assert meko.call_count == 0


def test_overwrite_true_replaces_existing_file(tmp_path: Path) -> None:
    output_path = tmp_path / "benchmark_results.json"
    output_path.write_text('{"sentinel": "old-data"}', encoding="utf-8")

    tasks = [get_task_by_id("se-short-01")]
    gemini = MockGemini()
    meko = MockMeko()

    doc = asyncio.run(
        run_benchmark(
            tasks=tasks,
            gemini=gemini,
            meko=meko,
            output_path=output_path,
            resume=False,
            overwrite=True,
        )
    )

    assert doc["summary"]["overall"]["paired_tasks_completed"] == 1
    saved = json.loads(output_path.read_text(encoding="utf-8"))
    assert "sentinel" not in saved
    assert is_record_completed(saved["results"]["se-short-01"]["baseline"]) is True
    assert is_record_completed(saved["results"]["se-short-01"]["meko"]) is True


def test_resume_and_overwrite_mutually_exclusive(tmp_path: Path) -> None:
    output_path = tmp_path / "benchmark_results.json"
    tasks = [get_task_by_id("se-short-01")]
    gemini = MockGemini()
    meko = MockMeko()

    with pytest.raises(ValueError, match="mutually exclusive"):
        asyncio.run(
            run_benchmark(
                tasks=tasks,
                gemini=gemini,
                meko=meko,
                output_path=output_path,
                resume=True,
                overwrite=True,
            )
        )
