import asyncio
import json
import os
import sys
from typing import Any

import httpx2
from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

DEFAULT_MEKO_MCP_URL = "https://mcp.mekodata.ai/mcp"
TARGET_TOOL = "conversation_create"


def _print_error(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)


async def inspect_conversation_create() -> int:
    """Connect to Meko MCP in read-only mode and inspect the conversation_create schema."""
    load_dotenv()

    api_key = os.getenv("MEKO_API_KEY", "").strip()
    if not api_key:
        _print_error(
            "MEKO_API_KEY is missing or empty. Set MEKO_API_KEY in .env before running."
        )
        return 1

    mcp_url = os.getenv("MEKO_MCP_URL", "").strip() or DEFAULT_MEKO_MCP_URL
    headers: dict[str, str] = {
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "contextforge/1.0",
    }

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
                    tools_result = await session.list_tools()
                    tools = getattr(tools_result, "tools", []) or []

                    tool: Any = next((t for t in tools if t.name == TARGET_TOOL), None)
                    if tool is None:
                        _print_error(f"Tool '{TARGET_TOOL}' was not found on the server.")
                        return 1

                    model_fields = list(getattr(type(tool), "model_fields", {}).keys())
                    dump_alias = tool.model_dump(by_alias=True, exclude_none=True)

                    print(f"=== {TARGET_TOOL} ===")
                    print(f"model_fields: {model_fields}")
                    print("\nComplete serialized Tool model (by_alias=True, exclude_none=True):")
                    print(json.dumps(dump_alias, indent=2, default=str))

                    input_schema = dump_alias.get("inputSchema") or dump_alias.get("input_schema")
                    if input_schema is None:
                        print("\nSTATUS: inputSchema is missing.")
                        return 1

                    print("\nInput Schema JSON:")
                    print(json.dumps(input_schema, indent=2))

                    properties: dict[str, Any] = input_schema.get("properties", {})
                    required: set[str] = set(input_schema.get("required", []))

                    print("\nArgument Breakdown:")
                    print("Required arguments:")
                    for name, spec in properties.items():
                        if name in required:
                            print(
                                f"  - {name} ({spec.get('type', 'any')}): "
                                f"{spec.get('description', '')!r}"
                            )

                    print("Optional arguments:")
                    for name, spec in properties.items():
                        if name not in required:
                            default_val = spec.get("default", "<no default>")
                            type_info = spec.get("type") or spec.get("anyOf")
                            print(
                                f"  - {name} (type={type_info}, default={default_val!r}): "
                                f"{spec.get('description', '')!r}"
                            )

                    return 0

    except MCPError as exc:
        _print_error(f"MCP protocol error: {exc}")
        return 1
    except Exception as exc:
        _print_error(f"Connection or client error ({type(exc).__name__}): {exc}")
        return 1


def main() -> None:
    sys.exit(asyncio.run(inspect_conversation_create()))


if __name__ == "__main__":
    main()
