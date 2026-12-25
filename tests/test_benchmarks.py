from collections import Counter

import pytest

from benchmarks.evaluator import evaluate_output
from benchmarks.schema import (
    REQUIRED_AGENT_ROLES,
    BenchmarkTask,
    EvaluationResult,
    RunMetrics,
)
from benchmarks.tasks import BENCHMARK_TASKS, get_task_by_id, get_tasks_by_tier


def test_exactly_twelve_valid_tasks() -> None:
    assert len(BENCHMARK_TASKS) == 12
    for task in BENCHMARK_TASKS:
        assert isinstance(task, BenchmarkTask)
        assert task.max_latency_budget_ms > 0


def test_balanced_tier_distribution() -> None:
    counts = Counter(task.tier for task in BENCHMARK_TASKS)
    assert counts == {"short": 4, "medium": 4, "long": 4}
    assert len(get_tasks_by_tier("short")) == 4
    assert len(get_tasks_by_tier("medium")) == 4
    assert len(get_tasks_by_tier("long")) == 4


def test_unique_task_ids() -> None:
    ids = [task.id for task in BENCHMARK_TASKS]
    assert len(ids) == len(set(ids))
    for task_id in ids:
        assert get_task_by_id(task_id).id == task_id


def test_non_empty_expected_facts_and_valid_handoffs() -> None:
    for task in BENCHMARK_TASKS:
        assert len(task.expected_facts) >= 1
        assert all(fact.strip() for fact in task.expected_facts)
        roles = [h.agent for h in task.handoffs]
        for required_role in REQUIRED_AGENT_ROLES:
            assert required_role in roles
        stages = [h.stage for h in task.handoffs]
        assert stages == sorted(stages)
        assert len(stages) == len(set(stages))


def test_evaluator_passes_valid_output_with_whitespace_and_case_normalization() -> None:
    task = get_task_by_id("se-short-01")
    output = (
        "  get   /v2/orders  uses   CURSOR   pagination with default limit 25, "
        "maximum 100 items per page, and a 180 ms p95 latency budget. "
    )
    result = evaluate_output(task, output)

    assert isinstance(result, EvaluationResult)
    assert result.task_id == "se-short-01"
    assert result.passed is True
    assert result.missing_facts == []
    assert result.forbidden_claims_detected == []
    assert result.failure_reasons == []
    assert result.expected_facts_passed == len(task.expected_facts)
    assert result.assertions_passed == result.assertions_total
    assert result.assertions_total == len(task.expected_facts) + len(task.forbidden_claims)


def test_evaluator_fails_when_expected_facts_are_missing() -> None:
    task = get_task_by_id("se-short-02")
    output = "Billing service uses RS256 with 15 minutes access token expiration."
    result = evaluate_output(task, output)

    assert result.passed is False
    assert "single-use" in result.missing_facts
    assert "re:\\b7[-\\s]*days?\\b" in result.missing_facts
    assert result.expected_facts_passed == 2
    assert result.expected_facts_total == 4
    assert result.assertions_passed == 2 + len(task.forbidden_claims)
    assert result.assertions_total == 4 + len(task.forbidden_claims)
    assert any("Missing expected fact:" in r for r in result.failure_reasons)


def test_evaluator_fails_when_forbidden_claims_are_present() -> None:
    task = get_task_by_id("se-short-02")
    output = (
        "RS256 tokens expire in 15 minutes, refresh tokens are single-use with 7-day TTL. "
        "However, access tokens never expire in emergency mode."
    )
    result = evaluate_output(task, output)

    assert result.passed is False
    assert result.missing_facts == []
    assert result.forbidden_claims_detected == ["re:access tokens? never expire"]
    assert result.expected_facts_passed == 4
    assert result.assertions_passed == 4 + (len(task.forbidden_claims) - 1)
    assert any("Forbidden claim detected:" in r for r in result.failure_reasons)


def test_evaluator_regex_matching_and_assertion_counts() -> None:
    task = get_task_by_id("se-long-01")
    output = (
        "Final config: 1 retry, 180ms per-attempt timeout, 450 ms total p95 budget, "
        "circuit breaker opens at 50% error rate over a 20-request window with 30 seconds recovery."
    )
    result = evaluate_output(task, output)

    assert result.passed is True
    assert result.expected_facts_passed == 5
    assert result.expected_facts_total == 5
    assert result.assertions_passed == 7
    assert result.assertions_total == 7


def test_run_metrics_model_validation() -> None:
    metrics = RunMetrics(
        task_id="se-short-01",
        mode="meko",
        input_tokens=100,
        output_tokens=50,
        total_tokens=150,
        latency_ms=123.4,
        meko_calls=2,
        assertions_passed=7,
        assertions_total=7,
        passed=True,
        failure_reasons=[],
    )
    assert metrics.mode == "meko"
    assert metrics.passed is True
