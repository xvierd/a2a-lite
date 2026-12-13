"""Exercise real MCP transports locally when the optional SDK is installed."""

import asyncio
import socket
from collections import Counter
from contextlib import asynccontextmanager, nullcontext
from unittest.mock import AsyncMock

import pytest
import uvicorn
from starlette.responses import PlainTextResponse

from a2a_lite import Agent, MCPClient
from a2a_lite.executor import LiteAgentExecutor
from a2a_lite.mcp import MCPError, ToolNotFoundError
from a2a_lite.testing import AsyncAgentTestClient

pytest.importorskip("mcp")


@asynccontextmanager
async def local_server(*, legacy=False, post_status=None):
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("fixture", json_response=True, log_level="ERROR")

    @server.tool()
    def echo(message: str) -> str:
        """Echo a message."""
        return message

    @server.resource("docs://greeting")
    def greeting() -> str:
        return "hello"

    app = server.sse_app() if legacy else server.streamable_http_app()
    stats = Counter()

    async def observe(scope, receive, send):
        if scope["type"] == "http":
            stats[scope["method"]] += 1
            if post_status and scope["path"] == "/sse" and scope["method"] == "POST":
                await PlainTextResponse("Rejected", post_status)(scope, receive, send)
                return
            if scope["method"] == "POST" and b"mcp-session-id" not in dict(scope["headers"]):
                stats["initialize"] += 1
        await app(scope, receive, send)

    config = uvicorn.Config(observe, log_config=None, access_log=False, ws="none", timeout_graceful_shutdown=1)
    runtime = uvicorn.Server(config)
    # Embedded servers must not signal process-wide SSE shutdown on teardown.
    runtime.capture_signals = nullcontext
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        worker = asyncio.create_task(runtime.serve(sockets=[sock]))

        async def wait_started():
            while not runtime.started:
                if worker.done():
                    worker.result()
                    raise RuntimeError("MCP server failed to start")
                await asyncio.sleep(0.01)

        try:
            await asyncio.wait_for(wait_started(), 5)
            path = "/sse" if legacy else "/mcp"
            yield f"http://127.0.0.1:{sock.getsockname()[1]}{path}", stats
        finally:
            runtime.should_exit = True
            await asyncio.wait_for(worker, 5)


async def test_shared_http_session_and_cross_task_cleanup():
    async with local_server() as (url, stats):
        client = MCPClient([url, url])
        try:
            tools, text, resource = await asyncio.wait_for(
                asyncio.gather(
                    client.list_tools(),
                    client.call_tool("echo", message="A2A"),
                    client.read_resource("docs://greeting"),
                ),
                timeout=5,
            )
            assert [tool["name"] for tool in tools] == ["echo"]
            assert tools[0]["server_url"] == url
            assert text == "A2A"
            assert resource.contents[0].text == "hello"
            with pytest.raises(ToolNotFoundError):
                await client.call_tool("absent")
            with pytest.raises(MCPError):
                await client.call_tool("echo", invalid=True)
            assert stats["initialize"] == 1
        finally:
            await asyncio.wait_for(client.close(), 5)
        await client.close()
        assert not client._sessions and not client._owners
        assert stats["DELETE"] == 1


@pytest.mark.parametrize("status", [404, 405])
async def test_legacy_sse_after_rejected_initialization_post(status):
    async with local_server(legacy=True, post_status=status) as (url, stats):
        async with MCPClient([url]) as client:
            assert await asyncio.wait_for(client.call_tool("echo", message="legacy"), 5) == "legacy"
        assert stats["GET"] == 1
        assert not client._sessions and not client._owners


async def test_forbidden_initialization_does_not_switch_transports():
    async with local_server(legacy=True, post_status=403) as (url, stats):
        async with MCPClient([url]) as client:
            assert await asyncio.wait_for(client.list_tools(), 5) == []
        assert stats["POST"] == 1 and stats["GET"] == 0


async def test_discovery_uses_sdk_cursor_params_and_stops_on_repeated_cursor():
    from mcp.types import ListToolsResult, PaginatedRequestParams, Tool

    url = "https://unused.invalid/mcp"
    async with MCPClient([url]) as client:
        session = AsyncMock()
        client._sessions[url] = session
        session.list_tools.side_effect = [
            ListToolsResult(tools=[Tool(name=name, inputSchema={"type": "object"})], nextCursor="next")
            for name in ("a", "b")
        ]
        assert [tool["name"] for tool in await client.list_tools()] == ["a", "b"]
        session.list_tools.assert_awaited_with(params=PaginatedRequestParams(cursor="next"))
        assert session.list_tools.await_count == 2


async def test_agent_injection_closes_the_sdk_session_on_success():
    async with local_server() as (url, stats):
        agent = Agent(name="Relay", description="Test MCP")
        agent.add_mcp_server(url)

        @agent.skill("relay")
        async def relay(message: str, tools: MCPClient) -> str:
            return await tools.call_tool("echo", message=message)

        async with AsyncAgentTestClient(agent) as test:
            result = await test.call("relay", message="via agent", tools="spoof")
            assert result.text == "via agent"
        assert stats["DELETE"] == 1


async def test_streaming_skill_reuses_one_session_until_the_last_chunk():
    async with local_server() as (url, stats):
        agent = Agent(name="Stream", description="Test MCP")

        @agent.skill("stream", streaming=True)
        async def stream(mcp: MCPClient):
            for value in ("first", "second"):
                yield await mcp.call_tool("echo", message=value)

        queue = AsyncMock()
        executor = LiteAgentExecutor(skills=agent._skills, mcp_servers=[url])
        await executor._execute_skill("stream", {}, queue, {})
        assert [call.args[0].parts[0].text for call in queue.enqueue_event.await_args_list] == ["first", "second"]
        assert stats["initialize"] == stats["DELETE"] == 1


@pytest.mark.parametrize("cancel", [False, True])
async def test_executor_closes_session_on_exception_or_cancellation(cancel):
    async with local_server() as (url, stats):
        agent = Agent(name="Relay", description="Test MCP")
        connected = asyncio.Event()

        @agent.skill("relay")
        async def relay(tools: MCPClient) -> str:
            await tools.call_tool("echo", message="hello")
            connected.set()
            if cancel:
                await asyncio.Event().wait()
            raise RuntimeError("handler failed")

        executor = LiteAgentExecutor(skills=agent._skills, mcp_servers=[url])
        worker = asyncio.create_task(executor._execute_skill("relay", {}, None, {}))
        if cancel:
            await asyncio.wait_for(connected.wait(), 5)
            worker.cancel()
        with pytest.raises(asyncio.CancelledError if cancel else RuntimeError):
            await asyncio.wait_for(worker, 5)
        assert stats["DELETE"] == 1


async def test_close_interrupts_pending_transport_start(monkeypatch):
    started = asyncio.Event()
    stopped = asyncio.Event()

    @asynccontextmanager
    async def stalled_transport(_url):
        try:
            started.set()
            await asyncio.Event().wait()
            yield
        finally:
            stopped.set()

    monkeypatch.setattr("mcp.client.streamable_http.streamable_http_client", stalled_transport)
    client = MCPClient(["https://unused.invalid/mcp"])
    pending = asyncio.create_task(client.call_tool("echo"))
    await asyncio.wait_for(started.wait(), 2)
    await asyncio.wait_for(client.close(), 2)
    with pytest.raises(MCPError, match="closed"):
        await pending
    assert stopped.is_set()
    assert not client._sessions and not client._owners
