import json
import os
import time
from contextlib import AsyncExitStack
from typing import Any

import httpx2
from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

DEFAULT_MEKO_MCP_URL = "https://mcp.mekodata.ai/mcp"


class MekoClientError(RuntimeError):
    """Raised when Meko MCP transport, protocol, or application-level call fails."""


class MekoClient:
    """Async MCP client wrapper for Meko Context Engine."""

    def __init__(
        self,
        api_key: str | None = None,
        datapack_id: str | None = None,
        mcp_url: str | None = None,
    ) -> None:
        load_dotenv()
        self._api_key = (api_key if api_key is not None else os.getenv("MEKO_API_KEY", "")).strip()
        self._datapack_id = (
            datapack_id if datapack_id is not None else os.getenv("MEKO_DATAPACK_ID", "")
        ).strip()
        self._mcp_url = (
            (mcp_url if mcp_url is not None else os.getenv("MEKO_MCP_URL", "")).strip()
            or DEFAULT_MEKO_MCP_URL
        )
        self.call_count: int = 0
        self.total_latency_ms: float = 0.0
        self._exit_stack: AsyncExitStack | None = None
        self._session: ClientSession | None = None

    @property
    def datapack_id(self) -> str:
        return self._datapack_id

    @property
    def mcp_url(self) -> str:
        return self._mcp_url

    def _validate_config(self) -> None:
        if not self._api_key:
            raise MekoClientError("MEKO_API_KEY is missing or empty.")
        if not self._datapack_id:
            raise MekoClientError("MEKO_DATAPACK_ID is missing or empty.")

    def _build_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "User-Agent": "contextforge/1.0",
        }

    async def __aenter__(self) -> "MekoClient":
        self._validate_config()
        stack = AsyncExitStack()
        try:
            http_client = await stack.enter_async_context(
                httpx2.AsyncClient(
                    headers=self._build_headers(),
                    timeout=httpx2.Timeout(30.0, read=300.0),
                )
            )
            read_stream, write_stream = await stack.enter_async_context(
                streamable_http_client(
                    url=self._mcp_url,
                    http_client=http_client,
                )
            )
            session = await stack.enter_async_context(
                ClientSession(read_stream, write_stream)
            )
            await session.initialize()
        except Exception as exc:
            await stack.aclose()
            raise MekoClientError(f"Failed to initialize Meko MCP session: {type(exc).__name__}: {exc}") from exc

        self._exit_stack = stack
        self._session = session
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._exit_stack is not None:
            await self._exit_stack.aclose()
            self._exit_stack = None
            self._session = None

    @staticmethod
    def parse_tool_result(result: Any, tool_name: str) -> dict[str, Any]:
        """Parse a CallToolResult envelope and raise MekoClientError on MCP or app errors."""
        if hasattr(result, "model_dump"):
            raw: dict[str, Any] = result.model_dump(by_alias=True, exclude_none=True)
        elif isinstance(result, dict):
            raw = result
        else:
            raise MekoClientError(f"Unexpected response type from '{tool_name}': {type(result).__name__}")

        content_items = raw.get("content", []) or []
        text_blocks: list[str] = [
            item.get("text", "")
            for item in content_items
            if isinstance(item, dict) and item.get("type") == "text"
        ]

        if raw.get("isError", False):
            detail = " | ".join(t for t in text_blocks if t) or "Unknown MCP tool error"
            raise MekoClientError(f"Meko MCP tool '{tool_name}' failed (isError=true): {detail}")

        parsed_payload: dict[str, Any] | None = None
        structured = raw.get("structuredContent")
        if isinstance(structured, dict):
            parsed_payload = structured
        elif text_blocks:
            first_text = text_blocks[0].strip()
            if first_text:
                try:
                    decoded = json.loads(first_text)
                    if isinstance(decoded, dict):
                        parsed_payload = decoded
                    else:
                        parsed_payload = {"data": decoded}
                except json.JSONDecodeError:
                    parsed_payload = {"text": first_text}

        if parsed_payload is None:
            parsed_payload = {}

        if "error" in parsed_payload and parsed_payload["error"] is not None:
            raise MekoClientError(
                f"Meko MCP tool '{tool_name}' returned application error: {parsed_payload['error']}"
            )

        return parsed_payload

    async def _call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Invoke an MCP tool, increment call_count, record elapsed time, and parse its response."""
        self._validate_config()
        self.call_count += 1
        start = time.perf_counter()

        try:
            if self._session is not None:
                result = await self._session.call_tool(tool_name, arguments=arguments)
                return self.parse_tool_result(result, tool_name)

            async with httpx2.AsyncClient(
                headers=self._build_headers(),
                timeout=httpx2.Timeout(30.0, read=300.0),
            ) as http_client:
                async with streamable_http_client(
                    url=self._mcp_url,
                    http_client=http_client,
                ) as (read_stream, write_stream):
                    async with ClientSession(read_stream, write_stream) as session:
                        await session.initialize()
                        result = await session.call_tool(tool_name, arguments=arguments)
                        return self.parse_tool_result(result, tool_name)
        except MekoClientError:
            raise
        except MCPError as exc:
            raise MekoClientError(f"Meko MCP protocol error in '{tool_name}': {exc}") from exc
        except Exception as exc:
            raise MekoClientError(
                f"Meko MCP call '{tool_name}' failed ({type(exc).__name__}): {exc}"
            ) from exc
        finally:
            self.total_latency_ms += (time.perf_counter() - start) * 1000.0

    async def create_conversation(self, agent_id: str, title: str, session_id: str) -> str:
        """Create a Meko conversation and return its conversation UUID."""
        payload = await self._call_tool(
            "conversation_create",
            {
                "datapack_id": self._datapack_id,
                "agent_id": agent_id,
                "title": title,
                "session_id": session_id,
            },
        )
        for key in ("id", "conversation_id", "uuid"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        raise MekoClientError(
            f"conversation_create response missing conversation id: {payload}"
        )

    async def add_memory(
        self, text: str, conversation_id: str, agent_id: str
    ) -> dict[str, Any]:
        """Store a memory row in Meko."""
        return await self._call_tool(
            "memory_add",
            {
                "text": text,
                "conversation_id": conversation_id,
                "datapack_id": self._datapack_id,
                "agent_id": agent_id,
            },
        )

    async def search_memory(
        self, query: str, conversation_id: str, run_id: str, limit: int = 5
    ) -> dict[str, Any]:
        """Search stored memories in Meko."""
        return await self._call_tool(
            "memory_search",
            {
                "query": query,
                "conversation_id": conversation_id,
                "datapack_id": self._datapack_id,
                "run_id": run_id,
                "limit": limit,
            },
        )

    async def search_context(
        self,
        query: str,
        conversation_id: str,
        agent_id: str,
        force_source: str = "memory",
        limit: int = 5,
    ) -> dict[str, Any]:
        """Search unified Meko context (defaulting to memory source)."""
        return await self._call_tool(
            "context_search",
            {
                "query": query,
                "conversation_id": conversation_id,
                "datapack_id": self._datapack_id,
                "agent_id": agent_id,
                "force_source": force_source,
                "limit": limit,
            },
        )
