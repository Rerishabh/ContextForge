import asyncio
import json
import time
from typing import Any

import pytest

from benchmarks.tasks import get_task_by_id
from clients.gemini_client import GeminiResponse
from clients.meko_client import MekoClient, MekoClientError
from orchestrator.runner import (
    MAX_RETRIEVED_CONTEXT_CHARS,
    _bound_context_snippets,
    _build_meko_prompt,
    _extract_context_snippets,
    run_task,
)


class FakeGeminiClient:
    """Offline mock for GeminiClient recording prompts and returning deterministic token usage."""

    def __init__(self, responses: list[GeminiResponse]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[str, str]] = []

    def generate(self, system_prompt: str, user_prompt: str) -> GeminiResponse:
        self.calls.append((system_prompt, user_prompt))
        return self._responses[len(self.calls) - 1]


class FakeMekoClient:
    """Offline mock for MekoClient tracking all MCP operations, call_count, and latency."""

    def __init__(self, search_response_override: dict[str, Any] | None = None) -> None:
        self.call_count: int = 0
        self.total_latency_ms: float = 0.0
        self.created_conversations: list[dict[str, str]] = []
        self.added_memories: list[dict[str, str]] = []
        self.searched_memories: list[dict[str, Any]] = []
        self._search_response_override = search_response_override

    async def create_conversation(self, agent_id: str, title: str, session_id: str) -> str:
        start = time.perf_counter()
        self.call_count += 1
        self.created_conversations.append(
            {"agent_id": agent_id, "title": title, "session_id": session_id}
        )
        await asyncio.sleep(0.002)
        self.total_latency_ms += (time.perf_counter() - start) * 1000.0
        return "conv-uuid-1234"

    async def add_memory(
        self, text: str, conversation_id: str, agent_id: str
    ) -> dict[str, Any]:
        start = time.perf_counter()
        self.call_count += 1
        self.added_memories.append(
            {"text": text, "conversation_id": conversation_id, "agent_id": agent_id}
        )
        await asyncio.sleep(0.002)
        self.total_latency_ms += (time.perf_counter() - start) * 1000.0
        return {"results": [{"id": f"mem-{len(self.added_memories)}", "event": "ADD"}]}

    async def search_memory(
        self,
        query: str,
        conversation_id: str,
        run_id: str,
        limit: int = 5,
    ) -> dict[str, Any]:
        start = time.perf_counter()
        self.call_count += 1
        self.searched_memories.append(
            {
                "query": query,
                "conversation_id": conversation_id,
                "run_id": run_id,
                "limit": limit,
            }
        )
        await asyncio.sleep(0.002)
        self.total_latency_ms += (time.perf_counter() - start) * 1000.0
        if self._search_response_override is not None:
            return self._search_response_override
        return {
            "results": [
                {"memory": f"Retrieved snippet {i + 1}: {m['text']}"}
                for i, m in enumerate(self.added_memories[:limit])
            ]
        }


def _make_four_responses(final_text: str) -> list[GeminiResponse]:
    return [
        GeminiResponse(
            text="VERBATIM_RESEARCH_MARKER: GET /v2/orders cursor 25 100 180ms",
            input_tokens=100,
            output_tokens=20,
            total_tokens=120,
            latency_ms=10.5,
        ),
        GeminiResponse(
            text="VERBATIM_ANALYSIS_MARKER: validated bounds",
            input_tokens=150,
            output_tokens=30,
            total_tokens=180,
            latency_ms=15.0,
        ),
        GeminiResponse(
            text="VERBATIM_EXECUTION_MARKER: drafted contract",
            input_tokens=200,
            output_tokens=40,
            total_tokens=240,
            latency_ms=20.0,
        ),
        GeminiResponse(
            text=final_text,
            input_tokens=250,
            output_tokens=50,
            total_tokens=300,
            latency_ms=25.5,
        ),
    ]


def test_baseline_mode_accumulates_verbatim_history_and_zero_meko_calls() -> None:
    task = get_task_by_id("se-short-01")
    gemini = FakeGeminiClient(
        _make_four_responses(
            "GET /v2/orders uses cursor pagination with default 25, max 100, and 180 ms p95."
        )
    )

    metrics = asyncio.run(run_task(task, "baseline", gemini))  # type: ignore[arg-type]

    assert metrics.task_id == "se-short-01"
    assert metrics.mode == "baseline"
    assert metrics.meko_calls == 0
    assert metrics.input_tokens == 700
    assert metrics.output_tokens == 140
    assert metrics.total_tokens == 840
    assert metrics.gemini_latency_ms == pytest.approx(71.0)
    assert metrics.meko_latency_ms == 0.0
    assert metrics.total_wall_clock_ms >= 0.0
    assert metrics.latency_ms == pytest.approx(metrics.total_wall_clock_ms)
    assert metrics.passed is True
    assert metrics.assertions_passed == metrics.assertions_total

    # Research (index 0) has no prior outputs; Verification (index 3) has all 3 prior verbatim outputs
    assert "VERBATIM_RESEARCH_MARKER" not in gemini.calls[0][1]
    assert "VERBATIM_RESEARCH_MARKER" in gemini.calls[1][1]
    assert "VERBATIM_RESEARCH_MARKER" in gemini.calls[3][1]
    assert "VERBATIM_ANALYSIS_MARKER" in gemini.calls[3][1]
    assert "VERBATIM_EXECUTION_MARKER" in gemini.calls[3][1]


def test_meko_mode_uses_retrieved_context_and_counts_calls_accurately() -> None:
    task = get_task_by_id("se-short-01")
    gemini = FakeGeminiClient(
        _make_four_responses(
            "GET /v2/orders uses cursor pagination with default 25, max 100, and 180 ms p95."
        )
    )
    meko = FakeMekoClient()

    metrics = asyncio.run(run_task(task, "meko", gemini, meko))  # type: ignore[arg-type]

    # 1 create_conversation + 3 search_memory (Analysis, Execution, Verification) + 3 add_memory (Research, Analysis, Execution) = 7
    assert metrics.meko_calls == 7
    assert meko.call_count == 7
    assert len(meko.created_conversations) == 1
    assert len(meko.searched_memories) == 3
    assert len(meko.added_memories) == 3

    # Verify per-run isolation parameters on every search_memory call
    assert all(call["conversation_id"] == "conv-uuid-1234" for call in meko.searched_memories)
    assert all(call["run_id"] == "conv-uuid-1234" for call in meko.searched_memories)
    assert all(call["limit"] == 3 for call in meko.searched_memories)

    # Token & latency sums match mock Gemini responses and recorded Meko calls
    assert metrics.input_tokens == 700
    assert metrics.output_tokens == 140
    assert metrics.total_tokens == 840
    assert metrics.gemini_latency_ms == pytest.approx(71.0)
    assert metrics.meko_latency_ms > 0.0
    assert metrics.meko_latency_ms == pytest.approx(meko.total_latency_ms)
    assert metrics.total_wall_clock_ms >= metrics.meko_latency_ms
    assert metrics.latency_ms == pytest.approx(metrics.total_wall_clock_ms)
    assert metrics.passed is True

    # Verify Meko mode passes retrieved snippets instead of "Accumulated Previous Agent Outputs"
    # and all 4 system prompts include the plain-text numerical-formatting rule
    for sys_prompt, prompt in gemini.calls:
        assert "Accumulated Previous Agent Outputs" not in prompt
        assert "Do not use LaTeX math notation" in sys_prompt
        assert "<= 180ms" in sys_prompt
    assert "Retrieved Meko Memory Context:" in gemini.calls[1][1]
    assert "Retrieved snippet 1:" in gemini.calls[1][1]


def test_meko_client_raises_on_is_error_true() -> None:
    envelope = {
        "content": [{"type": "text", "text": "Unauthorized token"}],
        "isError": True,
    }
    with pytest.raises(MekoClientError, match="isError=true"):
        MekoClient.parse_tool_result(envelope, "memory_add")


def test_meko_client_raises_on_application_level_error() -> None:
    envelope = {
        "content": [{"type": "text", "text": json.dumps({"error": "datapack_id_required"})}],
        "isError": False,
    }
    with pytest.raises(MekoClientError, match="datapack_id_required"):
        MekoClient.parse_tool_result(envelope, "conversation_create")


def test_meko_client_counts_and_times_failed_calls() -> None:
    class FailingSession:
        async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            await asyncio.sleep(0.005)
            return {
                "content": [{"type": "text", "text": json.dumps({"error": "rate_limited"})}],
                "isError": False,
            }

    client = MekoClient(api_key="test-key", datapack_id="dp-123")
    client._session = FailingSession()  # type: ignore[assignment]

    with pytest.raises(MekoClientError, match="rate_limited"):
        asyncio.run(client.add_memory("hello", "conv-1", "agent-1"))

    assert client.call_count == 1
    assert client.total_latency_ms > 0.0


def test_extract_context_snippets_handles_list_dict_dedup_and_malformed() -> None:
    list_payload = {
        "results": [
            {"memory": "First fact: 180ms p95"},
            {"memory": "First   fact:\n 180ms   p95"},
            {"memory": ""},
            {"memory": None},
            "invalid-or-string-entry",
            12345,
            {"other": "no memory key"},
            {"memory": "Second fact: cursor limit 25"},
        ]
    }
    snippets = _extract_context_snippets(list_payload)
    assert snippets == [
        "First fact: 180ms p95",
        "invalid-or-string-entry",
        "Second fact: cursor limit 25",
    ]

    dict_payload = {
        "results": {
            "knowledge_base": None,
            "memory": [
                {"memory": "Dict memory A"},
                {"memory": "Dict  memory  A"},
                {"text": "Dict memory B"},
            ],
        }
    }
    assert _extract_context_snippets(dict_payload) == ["Dict memory A", "Dict memory B"]
    assert _extract_context_snippets({"results": None}) == []


def test_context_size_limit_and_explicit_truncation_preserve_instructions() -> None:
    task = get_task_by_id("se-short-01")
    handoff = task.handoffs[1]
    large_snippets = [
        "A" * 3500,
        "B" * 3500,
        "C" * 3500,
    ]

    bounded, truncated = _bound_context_snippets(large_snippets, max_chars=MAX_RETRIEVED_CONTEXT_CHARS)
    assert truncated is True
    assert len(bounded) == 1

    prompt = _build_meko_prompt(task, handoff, large_snippets)
    assert "Retrieved Meko Memory Context:" in prompt
    assert "Context truncated" in prompt
    assert task.initial_brief in prompt
    assert handoff.instruction in prompt

    # Extract only the Retrieved Meko Memory Context block and verify it is <= 6000 chars
    context_block = prompt.split("Retrieved Meko Memory Context:\n", 1)[1].split(
        f"\nCurrent Stage ({handoff.stage}", 1
    )[0]
    assert len(context_block) <= MAX_RETRIEVED_CONTEXT_CHARS


def test_malformed_search_response_does_not_crash_orchestration() -> None:
    task = get_task_by_id("se-short-01")
    gemini = FakeGeminiClient(
        _make_four_responses(
            "GET /v2/orders uses cursor pagination with default 25, max 100, and 180ms p95."
        )
    )
    meko = FakeMekoClient(
        search_response_override={
            "results": [None, {}, {"memory": "   "}, 42, {"memory": "Valid snippet"}]
        }
    )

    metrics = asyncio.run(run_task(task, "meko", gemini, meko))  # type: ignore[arg-type]
    assert metrics.passed is True
    assert "Valid snippet" in gemini.calls[1][1]
