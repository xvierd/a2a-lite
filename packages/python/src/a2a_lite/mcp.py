"""
MCP (Model Context Protocol) tool integration for A2A Lite.

Wraps the official ``mcp`` Python SDK to let skills call MCP tools.

Requires: pip install a2a-lite[mcp]

Example:
    agent.add_mcp_server("http://localhost:5001/mcp")

    @agent.skill("research")
    async def research(query: str, mcp: MCPClient) -> str:
        result = await mcp.call_tool("web_search", query=query)
        return result
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class MCPError(Exception):
    """Base exception for MCP-related errors."""

    pass


class ToolNotFoundError(MCPError, ValueError):
    """Raised when a tool is not found on any MCP server."""

    pass


def _legacy_endpoint(error: Exception) -> bool:
    """Recognize rejected initialization POSTs, including AnyIO exception groups."""
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code in (404, 405)
    # The SDK translates HTTP 404 into a session-terminated protocol error.
    if getattr(getattr(error, "error", None), "code", None) == 32600 and str(error) == "Session terminated":
        return True
    return any(_legacy_endpoint(exc) for exc in getattr(error, "exceptions", ()))


class MCPClient:
    """Client for interacting with MCP servers.

    Provides a simplified interface to call tools, list tools, and
    read resources from one or more MCP servers.

    Args:
        server_urls: List of MCP server URLs to connect to.

    Example:
        async with MCPClient(server_urls=["http://localhost:5001/mcp"]) as mcp:
            result = await mcp.call_tool("web_search", query="A2A protocol")
            tools = await mcp.list_tools()
    """

    def __init__(self, server_urls: list[str] | None = None) -> None:
        self._server_urls = list(dict.fromkeys(server_urls or []))
        self._sessions: dict[str, Any] = {}
        self._owners: dict[str, tuple[asyncio.Event, asyncio.Task[None]]] = {}
        self._closing = asyncio.Event()

    def add_server(self, url: str) -> None:
        """Add an MCP server URL.

        Args:
            url: The MCP server URL.
        """
        if url not in self._server_urls:
            self._server_urls.append(url)

    async def _get_session(self, url: str) -> Any:
        """Get or create an MCP client session for a server URL.

        Args:
            url: The MCP server URL.

        Returns:
            An MCP ClientSession instance.

        Raises:
            ImportError: If the ``mcp`` package is not installed.
        """
        if self._closing.is_set():
            raise MCPError("MCP client closed")
        if url in self._sessions:
            return self._sessions[url]

        if url not in self._owners:
            # AnyIO requires transport and ClientSession contexts to enter and
            # exit in the same task, even when different callers use close().
            ready = asyncio.Event()
            owner = asyncio.create_task(self._serve_session(url, ready))
            self._owners[url] = ready, owner

            def finished(task: asyncio.Task[None]) -> None:
                self._owners.pop(url, None)
                self._sessions.pop(url, None)
                if not task.cancelled():
                    error = task.exception()
                    if error and ready.is_set():
                        logger.warning("Error closing MCP session for %s", url, exc_info=error)
                ready.set()

            owner.add_done_callback(finished)

        ready, owner = self._owners[url]
        await ready.wait()
        if self._closing.is_set() or owner.cancelled():
            raise MCPError("MCP client closed")
        if owner.done():
            owner.result()  # Propagate initialization failures to every waiter.
            raise MCPError("MCP session closed")
        return self._sessions[url]

    async def _serve_session(self, url: str, ready: asyncio.Event) -> None:
        try:
            from mcp import ClientSession
            from mcp.client.sse import sse_client
            from mcp.client.streamable_http import streamable_http_client
        except ImportError:
            raise ImportError("MCP integration requires the 'mcp' package. Install it with: pip install a2a-lite[mcp]")

        async def connect(transport: Any) -> None:
            async with transport as streams, ClientSession(streams[0], streams[1]) as session:
                await session.initialize()
                self._sessions[url] = session
                ready.set()
                await self._closing.wait()

        try:
            await connect(streamable_http_client(url))
        except Exception as error:
            if ready.is_set() or not _legacy_endpoint(error):
                raise
            await connect(sse_client(url))

    async def call_tool(
        self,
        tool_name: str,
        server_url: str | None = None,
        **kwargs: Any,
    ) -> Any:
        """Call an MCP tool by name.

        If ``server_url`` is provided, calls that specific server.
        Otherwise searches all registered servers for the tool.

        Args:
            tool_name: The name of the MCP tool to call.
            server_url: Optional specific server URL to use.
            **kwargs: Arguments to pass to the tool.

        Returns:
            The tool's result content.

        Raises:
            ValueError: If the tool is not found on any server.
            ImportError: If the ``mcp`` package is not installed.
        """
        urls = [server_url] if server_url else self._server_urls
        last_error: Exception | None = None

        for url in urls:
            try:
                session = await self._get_session(url)
                result = await session.call_tool(tool_name, arguments=kwargs)
                return _extract_mcp_content(result)
            except Exception as e:
                if self._is_tool_not_found_error(e, tool_name):
                    last_error = e
                    continue
                raise

        # Tool not found on any server
        raise ToolNotFoundError(f"Tool '{tool_name}' not found on any MCP server. Servers: {urls}") from last_error

    def _is_tool_not_found_error(self, error: Exception, tool_name: str | None = None) -> bool:
        """Allow a retry only when the requested tool is missing."""
        error_type = type(error).__name__.lower()
        if "tool" in error_type and ("notfound" in error_type or "missing" in error_type):
            return True

        code = getattr(error, "code", getattr(getattr(error, "error", None), "code", None))
        if code in ("TOOL_NOT_FOUND", "METHOD_NOT_FOUND", -32601):
            return True

        match = re.fullmatch(
            r"(?:unknown tool|tool not found|no tool named)(?:[:\s]+(\S+))?"
            r"|tool(?: (\S+))? (?:not found|does not exist|is missing)",
            str(error),
            flags=re.IGNORECASE,
        )
        if not match:
            return False
        missing = match[1] or match[2]
        return not missing or not tool_name or missing.strip("'\"") == tool_name

    async def list_tools(
        self,
        server_url: str | None = None,
    ) -> list[dict[str, Any]]:
        """List available tools from MCP servers.

        Args:
            server_url: If provided, list tools from this server only.

        Returns:
            List of tool descriptors with name, description, and input schema.
        """
        urls = [server_url] if server_url else self._server_urls
        all_tools: list[dict[str, Any]] = []

        for url in urls:
            try:
                session = await self._get_session(url)
                response = await session.list_tools()
                seen: set[str] = set()
                while True:
                    for tool in response.tools:
                        all_tools.append(
                            {
                                "name": tool.name,
                                "description": getattr(tool, "description", ""),
                                "input_schema": getattr(tool, "inputSchema", {}),
                                "server_url": url,
                            }
                        )
                    cursor = getattr(response, "nextCursor", None)
                    if not isinstance(cursor, str) or not cursor or cursor in seen:
                        break
                    from mcp.types import PaginatedRequestParams

                    seen.add(cursor)
                    response = await session.list_tools(params=PaginatedRequestParams(cursor=cursor))
            except ImportError:
                raise
            except Exception:
                if self._closing.is_set():
                    raise
                logger.warning("Failed to list tools from %s", url, exc_info=True)

        return all_tools

    async def read_resource(
        self,
        uri: str,
        server_url: str | None = None,
    ) -> Any:
        """Read a resource from an MCP server.

        Args:
            uri: The resource URI to read.
            server_url: If provided, read from this server only.

        Returns:
            The resource content.
        """
        url = server_url or (self._server_urls[0] if self._server_urls else None)
        if url is None:
            raise ValueError("No MCP server URLs configured")

        session = await self._get_session(url)
        return await session.read_resource(uri)

    async def close(self) -> None:
        """Stop pending handshakes and let the SDK terminate open sessions."""
        self._closing.set()
        owners = list(self._owners.values())
        for ready, owner in owners:
            if not ready.is_set():
                owner.cancel()
        if owners:
            await asyncio.gather(*(owner for _, owner in owners), return_exceptions=True)

        # Sessions supplied directly, outside the SDK context managers.
        for url, session in list(self._sessions.items()):
            try:
                await session.close()
            except Exception:
                logger.warning("Error closing MCP session for %s", url, exc_info=True)
        self._sessions.clear()

    async def __aenter__(self) -> MCPClient:
        """Enter async context manager."""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Exit async context manager, ensuring cleanup."""
        await self.close()

    def __repr__(self) -> str:
        return f"MCPClient(servers={self._server_urls})"


def _extract_mcp_content(result: Any) -> Any:
    """Extract content from an MCP tool result.

    Args:
        result: The raw MCP CallToolResult.

    Returns:
        The extracted content as a string or list.
    """
    if hasattr(result, "content"):
        contents = result.content
        if getattr(result, "isError", False) is True:
            message = next((item.text for item in contents if hasattr(item, "text")), "MCP tool failed")
            raise MCPError(message)
        if not contents and isinstance(getattr(result, "structuredContent", None), dict):
            return result.structuredContent
        if len(contents) == 1:
            item = contents[0]
            if hasattr(item, "text"):
                return item.text
            return item
        return [c.text if hasattr(c, "text") else c for c in contents]
    return result
