import asyncio
import json
import os
import sys
import uuid
from typing import Any

import httpx2
from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

DEFAULT_MEKO_MCP_URL = "https://mcp.mekodata.ai/mcp"
PROBE_MARKER = "CF-PROBE-001"
PROBE_TEXT = (
    "ContextForge probe marker CF-PROBE-001: Target latency budget is 450ms p95."
)
PROBE_QUERY = "ContextForge probe marker latency budget"
AGENT_ID = "contextforge:probe"


def _print_error(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)


def _extract_payloads(result: Any) -> tuple[dict[str, Any], list[Any], bool]:
    """Serialize a CallToolResult, parse any JSON text blocks, and detect app errors."""
    raw_dump: dict[str, Any] = (
        result.model_dump(by_alias=True, exclude_none=True)
        if hasattr(result, "model_dump")
        else {"result": str(result)}
    )
    parsed_items: list[Any] = []

    structured = raw_dump.get("structuredContent")
    if structured is not None:
        parsed_items.append(structured)

    for item in raw_dump.get("content", []) or []:
        if isinstance(item, dict) and item.get("type") == "text":
            text = item.get("text", "")
            try:
                parsed_items.append(json.loads(text))
            except (json.JSONDecodeError, TypeError):
                parsed_items.append(text)

    is_mcp_error = bool(raw_dump.get("isError", False))
    has_app_error = any(
        isinstance(p, dict) and ("error" in p and p["error"] is not None)
        for p in parsed_items
    )
    return raw_dump, parsed_items, (is_mcp_error or has_app_error)


def _extract_conversation_id(parsed_items: list[Any]) -> str | None:
    """Extract conversation UUID/ID from parsed tool response payloads."""
    for item in parsed_items:
        if isinstance(item, dict):
            for key in ("conversation_id", "id", "uuid"):
                val = item.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
            # Check nested data/result dict if present
            for nested_key in ("data", "result", "conversation"):
                nested = item.get(nested_key)
                if isinstance(nested, dict):
                    for key in ("conversation_id", "id", "uuid"):
                        val = nested.get(key)
                        if isinstance(val, str) and val.strip():
                            return val.strip()
    return None


def _contains_marker(raw_dump: dict[str, Any], marker: str) -> bool:
    """Check whether the probe marker appears anywhere in the returned response."""
    serialized = json.dumps(raw_dump, ensure_ascii=False)
    return marker in serialized


async def run_roundtrip_probe() -> int:
    """Run a single write-then-read Meko MCP roundtrip verification."""
    load_dotenv()

    api_key = os.getenv("MEKO_API_KEY", "").strip()
    if not api_key:
        _print_error("MEKO_API_KEY is missing or empty in .env.")
        return 1

    datapack_id = os.getenv("MEKO_DATAPACK_ID", "").strip()
    if not datapack_id:
        _print_error("MEKO_DATAPACK_ID is missing or empty in .env.")
        return 1

    mcp_url = os.getenv("MEKO_MCP_URL", "").strip() or DEFAULT_MEKO_MCP_URL
    headers: dict[str, str] = {
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "contextforge/1.0",
    }

    session_id = f"contextforge-probe-{uuid.uuid4()}"
    print(f"Connecting to Meko MCP server at: {mcp_url}")
    print(f"Probe session_id: {session_id}")

    try:
        async with httpx2.AsyncClient(
            headers=headers,
            timeout=httpx2.Timeout(30.0, read=300.0),
        ) as http_client:
            async with streamable_http_client(
                url=mcp_url,
                http_client=http_client,
            ) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    print("MCP initialization succeeded.")

                    # 1. Create conversation
                    print("\n=== 1. conversation_create ===")
                    conv_res = await session.call_tool(
                        "conversation_create",
                        arguments={
                            "datapack_id": datapack_id,
                            "agent_id": AGENT_ID,
                            "title": "ContextForge Roundtrip Probe",
                            "session_id": session_id,
                        },
                    )
                    conv_raw, conv_parsed, conv_err = _extract_payloads(conv_res)
                    print(json.dumps(conv_raw, indent=2, ensure_ascii=False))

                    if conv_err:
                        _print_error("conversation_create returned an error. Aborting.")
                        return 1

                    conversation_id = _extract_conversation_id(conv_parsed)
                    if not conversation_id:
                        _print_error(
                            "Could not extract conversation_id from conversation_create response. Aborting."
                        )
                        return 1
                    print(f"Returned conversation_id: {conversation_id}")

                    # 2. Store test memory (exactly once)
                    print("\n=== 2. memory_add ===")
                    mem_add_res = await session.call_tool(
                        "memory_add",
                        arguments={
                            "text": PROBE_TEXT,
                            "conversation_id": conversation_id,
                            "datapack_id": datapack_id,
                            "agent_id": AGENT_ID,
                        },
                    )
                    mem_add_raw, _, mem_add_err = _extract_payloads(mem_add_res)
                    print(json.dumps(mem_add_raw, indent=2, ensure_ascii=False))

                    if mem_add_err:
                        _print_error(
                            "memory_add returned an MCP or application-level error. "
                            "Not retrying write."
                        )
                        return 1

                    # 3. Wait 3 seconds, then verify memory retrieval
                    print("\nWaiting 3 seconds before retrieval...")
                    await asyncio.sleep(3)

                    print("\n=== 3. memory_search ===")
                    mem_search_res = await session.call_tool(
                        "memory_search",
                        arguments={
                            "query": PROBE_QUERY,
                            "conversation_id": conversation_id,
                            "datapack_id": datapack_id,
                            "run_id": conversation_id,
                            "limit": 5,
                        },
                    )
                    mem_search_raw, _, mem_search_err = _extract_payloads(mem_search_res)
                    print(json.dumps(mem_search_raw, indent=2, ensure_ascii=False))
                    mem_marker_found = (not mem_search_err) and _contains_marker(
                        mem_search_raw, PROBE_MARKER
                    )
                    print(
                        f"memory_search error={mem_search_err}, "
                        f"marker '{PROBE_MARKER}' found={mem_marker_found}"
                    )

                    # 4. Verify unified context retrieval
                    print("\n=== 4. context_search ===")
                    ctx_search_res = await session.call_tool(
                        "context_search",
                        arguments={
                            "query": PROBE_QUERY,
                            "conversation_id": conversation_id,
                            "datapack_id": datapack_id,
                            "agent_id": AGENT_ID,
                            "force_source": "memory",
                            "limit": 5,
                        },
                    )
                    ctx_search_raw, _, ctx_search_err = _extract_payloads(ctx_search_res)
                    print(json.dumps(ctx_search_raw, indent=2, ensure_ascii=False))
                    ctx_marker_found = (not ctx_search_err) and _contains_marker(
                        ctx_search_raw, PROBE_MARKER
                    )
                    print(
                        f"context_search error={ctx_search_err}, "
                        f"marker '{PROBE_MARKER}' found={ctx_marker_found}"
                    )

                    if mem_search_err or ctx_search_err or not (mem_marker_found and ctx_marker_found):
                        _print_error(
                            "Roundtrip verification incomplete: one or more retrieval checks "
                            "failed or did not return the probe marker."
                        )
                        return 1

                    print("\nRoundtrip verification SUCCEEDED for both memory_search and context_search.")
                    return 0

    except MCPError as exc:
        _print_error(f"MCP protocol error: {exc}")
        return 1
    except Exception as exc:
        _print_error(f"Connection or client error ({type(exc).__name__}): {exc}")
        return 1


def main() -> None:
    sys.exit(asyncio.run(run_roundtrip_probe()))


if __name__ == "__main__":
    main()
