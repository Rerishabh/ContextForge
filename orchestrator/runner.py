import time
import uuid
from typing import Any, Literal

from benchmarks.evaluator import evaluate_output
from benchmarks.schema import AgentHandoff, BenchmarkTask, RunMetrics
from clients.gemini_client import GeminiClient
from clients.meko_client import MekoClient

BENCHMARK_AGENT_ID = "contextforge:benchmark"
DEFAULT_MEMORY_LIMIT = 3
MAX_RETRIEVED_CONTEXT_CHARS = 6000
TRUNCATION_NOTICE = "- [Context truncated: additional retrieved memories omitted to stay within 6000-character limit]"


def _format_context_updates(handoff: AgentHandoff) -> str:
    if not handoff.context_updates:
        return ""
    lines = "\n".join(f"- {item}" for item in handoff.context_updates)
    return f"\n\nStage Context Updates:\n{lines}"


def _extract_from_items(items: Any) -> list[str]:
    """Extract non-empty text strings from a list of memory items."""
    extracted: list[str] = []
    if not isinstance(items, list):
        return extracted
    for item in items:
        if isinstance(item, dict):
            text = item.get("memory") or item.get("text") or item.get("content")
            if isinstance(text, str) and text.strip():
                extracted.append(text.strip())
        elif isinstance(item, str) and item.strip():
            extracted.append(item.strip())
    return extracted


def _extract_context_snippets(search_payload: dict[str, Any]) -> list[str]:
    """Extract and deduplicate memory text snippets from a Meko search response."""
    if not isinstance(search_payload, dict):
        return []

    raw_snippets: list[str] = []
    results = search_payload.get("results")
    if isinstance(results, list):
        raw_snippets.extend(_extract_from_items(results))
    elif isinstance(results, dict):
        for key in ("memory", "results", "items"):
            if key in results:
                raw_snippets.extend(_extract_from_items(results.get(key)))

    deduped: list[str] = []
    seen_normalized: set[str] = set()
    for snippet in raw_snippets:
        normalized = " ".join(snippet.split())
        if not normalized or normalized in seen_normalized:
            continue
        seen_normalized.add(normalized)
        deduped.append(snippet)
    return deduped


def _bound_context_snippets(
    snippets: list[str],
    max_chars: int = MAX_RETRIEVED_CONTEXT_CHARS,
) -> tuple[list[str], bool]:
    """Bound combined retrieved context size while preserving order and signaling truncation."""
    if not snippets or max_chars <= 0:
        return [], bool(snippets)

    selected: list[str] = []
    used_chars = 0
    truncated = False
    reserve_for_notice = len(TRUNCATION_NOTICE) + 1

    for idx, snippet in enumerate(snippets):
        bullet = f"- {snippet}"
        separator = 1 if selected else 0
        has_more = idx < len(snippets) - 1
        budget = max_chars - (reserve_for_notice if has_more else 0)

        if used_chars + separator + len(bullet) <= budget:
            selected.append(bullet)
            used_chars += separator + len(bullet)
        else:
            truncated = True
            if not selected:
                # First snippet alone exceeds max_chars: fit truncated prefix + explicit marker
                suffix = "... [truncated]"
                avail = max(0, max_chars - reserve_for_notice - len("- ") - len(suffix))
                if avail > 0:
                    selected.append(f"- {snippet[:avail].rstrip()}{suffix}")
            break

    return selected, truncated


def _build_system_prompt(role: str) -> str:
    formatting_rule = (
        "Write numerical values, units, and comparisons in plain text. "
        "Use formats such as <= 180ms, 512MiB, and p95 latency: 180ms. "
        "Do not use LaTeX math notation or wrappers such as \\text{...}, $\\le$, or mathematical delimiters."
    )
    base = (
        f"You are the {role} agent in a 4-stage Software Engineering Intelligence pipeline "
        "(Research -> Analysis -> Execution -> Verification). "
        "Be precise, preserve exact numbers, constraints, and identifiers, and avoid unsupported claims. "
        f"{formatting_rule}"
    )
    if role == "Verification":
        return (
            f"{base} Produce a complete final specification covering every requirement relevant to the task, "
            "including endpoints, numeric limits, latency SLAs, pagination, version constraints, and security rules "
            "where applicable. Use only information supported by the original task brief and preceding agent outputs. "
            "Explicitly flag missing or contradictory information instead of guessing or inventing values."
        )
    return base


def _build_baseline_prompt(
    task: BenchmarkTask,
    handoff: AgentHandoff,
    prior_outputs: list[tuple[str, str]],
) -> str:
    parts = [
        f"Task: {task.title} ({task.id})",
        f"Domain: {task.domain}",
        f"\nInitial Brief:\n{task.initial_brief}",
    ]
    if prior_outputs:
        history_blocks = [f"[{agent}]\n{text}" for agent, text in prior_outputs]
        parts.append("\nAccumulated Previous Agent Outputs:\n" + "\n\n".join(history_blocks))
    parts.append(
        f"\nCurrent Stage ({handoff.stage} - {handoff.agent}) Instruction:\n"
        f"{handoff.instruction}{_format_context_updates(handoff)}"
    )
    return "\n".join(parts)


def _build_meko_prompt(
    task: BenchmarkTask,
    handoff: AgentHandoff,
    retrieved_snippets: list[str],
    max_context_chars: int = MAX_RETRIEVED_CONTEXT_CHARS,
) -> str:
    parts = [
        f"Task: {task.title} ({task.id})",
        f"Domain: {task.domain}",
        f"\nInitial Brief:\n{task.initial_brief}",
    ]
    bounded_lines, truncated = _bound_context_snippets(
        retrieved_snippets, max_chars=max_context_chars
    )
    if bounded_lines or truncated:
        lines = list(bounded_lines)
        if truncated:
            lines.append(TRUNCATION_NOTICE)
        formatted = "\n".join(lines)
        parts.append(f"\nRetrieved Meko Memory Context:\n{formatted}")
    parts.append(
        f"\nCurrent Stage ({handoff.stage} - {handoff.agent}) Instruction:\n"
        f"{handoff.instruction}{_format_context_updates(handoff)}"
    )
    return "\n".join(parts)


async def run_task(
    task: BenchmarkTask,
    mode: Literal["baseline", "meko"],
    gemini: GeminiClient,
    meko: MekoClient | None = None,
    stage_outputs: dict[str, str] | None = None,
    max_context_chars: int = MAX_RETRIEVED_CONTEXT_CHARS,
) -> RunMetrics:
    """Execute a 4-agent BenchmarkTask in either 'baseline' or 'meko' mode."""
    if mode == "meko" and meko is None:
        raise ValueError("MekoClient instance is required when mode='meko'.")

    ordered_handoffs = sorted(task.handoffs, key=lambda h: h.stage)

    run_start = time.perf_counter()
    total_input_tokens = 0
    total_output_tokens = 0
    total_tokens = 0
    gemini_latency_ms = 0.0

    initial_meko_calls = meko.call_count if meko is not None else 0
    initial_meko_latency_ms = getattr(meko, "total_latency_ms", 0.0) if meko is not None else 0.0
    conversation_id: str | None = None

    if mode == "meko":
        assert meko is not None
        session_id = f"contextforge-{task.id}-{uuid.uuid4()}"
        conversation_id = await meko.create_conversation(
            agent_id=BENCHMARK_AGENT_ID,
            title=f"{task.id}: {task.title}",
            session_id=session_id,
        )

    prior_outputs: list[tuple[str, str]] = []
    verification_output = ""

    for handoff in ordered_handoffs:
        if mode == "baseline":
            user_prompt = _build_baseline_prompt(task, handoff, prior_outputs)
        else:
            assert meko is not None and conversation_id is not None
            retrieved_snippets: list[str] = []
            if handoff.agent != "Research":
                query = f"{task.title}: {handoff.instruction}"
                search_res = await meko.search_memory(
                    query=query,
                    conversation_id=conversation_id,
                    run_id=conversation_id,
                    limit=DEFAULT_MEMORY_LIMIT,
                )
                retrieved_snippets = _extract_context_snippets(search_res)
            user_prompt = _build_meko_prompt(
                task, handoff, retrieved_snippets, max_context_chars=max_context_chars
            )

        response = gemini.generate(_build_system_prompt(handoff.agent), user_prompt)
        total_input_tokens += response.input_tokens
        total_output_tokens += response.output_tokens
        total_tokens += response.total_tokens
        gemini_latency_ms += response.latency_ms

        if stage_outputs is not None:
            stage_outputs[handoff.agent] = response.text

        if mode == "baseline":
            prior_outputs.append((handoff.agent, response.text))
        else:
            assert meko is not None and conversation_id is not None
            if handoff.agent != "Verification":
                await meko.add_memory(
                    text=f"[{handoff.agent}] {response.text}",
                    conversation_id=conversation_id,
                    agent_id=BENCHMARK_AGENT_ID,
                )

        if handoff.agent == "Verification":
            verification_output = response.text

    total_wall_clock_ms = (time.perf_counter() - run_start) * 1000.0
    meko_calls = (meko.call_count - initial_meko_calls) if (mode == "meko" and meko is not None) else 0
    meko_latency_ms = (
        (getattr(meko, "total_latency_ms", 0.0) - initial_meko_latency_ms)
        if (mode == "meko" and meko is not None)
        else 0.0
    )
    evaluation = evaluate_output(task, verification_output)

    return RunMetrics(
        task_id=task.id,
        mode=mode,
        input_tokens=total_input_tokens,
        output_tokens=total_output_tokens,
        total_tokens=total_tokens,
        latency_ms=total_wall_clock_ms,
        gemini_latency_ms=gemini_latency_ms,
        meko_latency_ms=meko_latency_ms,
        total_wall_clock_ms=total_wall_clock_ms,
        meko_calls=meko_calls,
        assertions_passed=evaluation.assertions_passed,
        assertions_total=evaluation.assertions_total,
        passed=evaluation.passed,
        failure_reasons=evaluation.failure_reasons,
    )
