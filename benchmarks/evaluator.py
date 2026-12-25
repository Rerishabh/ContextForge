import re

from benchmarks.schema import BenchmarkTask, EvaluationResult

REGEX_PREFIX = "re:"


def _normalize_whitespace(text: str) -> str:
    """Collapse all whitespace runs into single spaces and strip ends."""
    return " ".join(text.split())


def _normalize_text(text: str) -> str:
    """Normalize case and whitespace for deterministic literal matching."""
    return _normalize_whitespace(text).lower()


def _matches_pattern(output: str, normalized_output: str, collapsed_output: str, pattern: str) -> bool:
    """Match either an explicit 're:' regex or a normalized literal substring."""
    if pattern.startswith(REGEX_PREFIX):
        raw_regex = pattern[len(REGEX_PREFIX) :].strip()
        compiled = re.compile(raw_regex, flags=re.IGNORECASE)
        return bool(compiled.search(collapsed_output) or compiled.search(output))

    normalized_pattern = _normalize_text(pattern)
    if not normalized_pattern:
        return False
    return normalized_pattern in normalized_output


def evaluate_output(task: BenchmarkTask, output: str) -> EvaluationResult:
    """Deterministically evaluate an output against a BenchmarkTask's facts and forbidden claims."""
    collapsed_output = _normalize_whitespace(output)
    normalized_output = collapsed_output.lower()

    missing_facts: list[str] = []
    forbidden_claims_detected: list[str] = []
    failure_reasons: list[str] = []

    expected_facts_passed = 0
    for fact in task.expected_facts:
        if _matches_pattern(output, normalized_output, collapsed_output, fact):
            expected_facts_passed += 1
        else:
            missing_facts.append(fact)
            failure_reasons.append(f"Missing expected fact: {fact}")

    forbidden_passed = 0
    for claim in task.forbidden_claims:
        if _matches_pattern(output, normalized_output, collapsed_output, claim):
            forbidden_claims_detected.append(claim)
            failure_reasons.append(f"Forbidden claim detected: {claim}")
        else:
            forbidden_passed += 1

    assertions_total = len(task.expected_facts) + len(task.forbidden_claims)
    assertions_passed = expected_facts_passed + forbidden_passed
    passed = len(missing_facts) == 0 and len(forbidden_claims_detected) == 0

    return EvaluationResult(
        task_id=task.id,
        assertions_passed=assertions_passed,
        assertions_total=assertions_total,
        expected_facts_passed=expected_facts_passed,
        expected_facts_total=len(task.expected_facts),
        forbidden_claims_detected=forbidden_claims_detected,
        missing_facts=missing_facts,
        passed=passed,
        failure_reasons=failure_reasons,
    )
