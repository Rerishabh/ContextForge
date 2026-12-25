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

TARGET_TOOLS: list[str] = [
    "context_search",
    "memory_add",
    "memory_search",
    "knowledgebase_search",
    "conversation_add_message",
    "track_token_usage",
    "datapack_list",
]


def _serialize_tool(tool: Any) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """Inspect a Pydantic/MCP Tool object and return serialized views and field names."""
    dump_default: dict[str, Any] = {}
    dump_alias: dict[str, Any] = {}
    field_names: list[str] = []

    model_fields = getattr(type(tool), "model_fields", None)
    if isinstance(model_fields, dict):
        field_names = list(model_fields.keys())

    if hasattr(tool, "model_dump"):
        try:
            dump_default = tool.model_dump(exclude_none=True)
        except TypeError:
            dump_default = tool.model_dump()
        try:
            dump_alias = tool.model_dump(by_alias=True, exclude_none=True)
        except TypeError:
            dump_alias = dict(dump_default)

    return dump_default, dump_alias, field_names


def _extract_input_schema(
    tool: Any,
    dump_default: dict[str, Any],
    dump_alias: dict[str, Any],
) -> tuple[str | None, Any]:
    """Identify the actual input schema field and value from a Tool object."""
    for key in ("inputSchema", "input_schema", "parameters", "schema"):
        if key in dump_alias and dump_alias[key] is not None:
            return key, dump_alias[key]
        if key in dump_default and dump_default[key] is not None:
            return key, dump_default[key]
        val = getattr(tool, key, None)
        if val is not None:
            return key, val
    return None, None


def _print_error(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)


async def discover_meko_tools() -> int:
    """Connect to the Meko MCP server in read-only mode and inspect tool schemas."""
    load_dotenv()

    api_key = os.getenv("MEKO_API_KEY", "").strip()
    if not api_key:
        _print_error(
            "MEKO_API_KEY is missing or empty. Set MEKO_API_KEY in .env before running discovery."
        )
        return 1

    mcp_url = os.getenv("MEKO_MCP_URL", "").strip() or DEFAULT_MEKO_MCP_URL
    headers: dict[str, str] = {
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "contextforge/1.0",
    }

    print(f"Connecting to Meko MCP server at: {mcp_url}")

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
                    init_result = await session.initialize()

                    server_info = getattr(init_result, "serverInfo", None)
                    server_name = getattr(server_info, "name", "unknown") if server_info else "unknown"
                    server_version = (
                        getattr(server_info, "version", "unknown") if server_info else "unknown"
                    )

                    print("MCP initialization succeeded.")
                    print(f"Server Name: {server_name}")
                    print(f"Server Version: {server_version}")

                    tools_result = await session.list_tools()
                    tools = getattr(tools_result, "tools", []) or []

                    tools_by_name: dict[str, Any] = {tool.name: tool for tool in tools}
                    sorted_names = sorted(tools_by_name.keys())

                    print(f"\nTotal Discovered Tools: {len(sorted_names)}")
                    print("\nDiscovered Tools (alphabetical):")
                    for name in sorted_names:
                        print(f"  - {name}")

                    print("\nRequested Target Tool Schemas:")
                    missing_tools: list[str] = []
                    missing_schemas: list[str] = []
                    for target in TARGET_TOOLS:
                        print(f"\n=== {target} ===")
                        tool = tools_by_name.get(target)
                        if tool is None:
                            print("STATUS: NOT FOUND")
                            missing_tools.append(target)
                            continue

                        dump_default, dump_alias, field_names = _serialize_tool(tool)
                        schema_field, input_schema = _extract_input_schema(
                            tool, dump_default, dump_alias
                        )

                        if field_names:
                            print(f"model_fields: {field_names}")

                        if input_schema is not None:
                            print(f"schema_field: {schema_field}")
                            print(json.dumps(input_schema, indent=2, sort_keys=False))
                        else:
                            print("STATUS: SCHEMA MISSING")
                            missing_schemas.append(target)
                            print("model_dump(exclude_none=True):")
                            print(json.dumps(dump_default, indent=2, default=str))
                            print("model_dump(by_alias=True, exclude_none=True):")
                            print(json.dumps(dump_alias, indent=2, default=str))

                    if missing_tools:
                        print(
                            f"\nMissing requested tools ({len(missing_tools)}): "
                            + ", ".join(missing_tools)
                        )
                    elif missing_schemas:
                        print(
                            f"\nRequested tools missing input schema ({len(missing_schemas)}): "
                            + ", ".join(missing_schemas)
                        )
                    else:
                        print("\nAll 7 requested target tools and schemas were found.")

                    return 0

    except MCPError as exc:
        _print_error(f"MCP protocol error: {exc}")
        return 1
    except PermissionError as exc:
        _print_error(f"Authentication/permission error: {exc}")
        return 1
    except Exception as exc:
        # Handle HTTP/connection/ExceptionGroup errors without printing headers or secrets.
        exc_name = type(exc).__name__
        _print_error(f"Connection or client error ({exc_name}): {exc}")
        return 1


def main() -> None:
    exit_code = asyncio.run(discover_meko_tools())
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
