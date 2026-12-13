"""
Example 13: MCP Tool Integration

Demonstrates using MCP (Model Context Protocol) servers for tool calling.
Skills can request an MCPClient instance via type hints.

Install the optional SDK with pip install 'a2a-lite[mcp]'.

Run each command in a separate terminal. The sample search runs locally.
    python examples/13_mcp_tools.py tools
    python examples/13_mcp_tools.py
    a2a-lite test http://localhost:8787 research -p query=MCP
"""

import sys
from contextlib import suppress

from a2a_lite import Agent
from a2a_lite.mcp import MCPClient

agent = Agent(
    name="Research Agent",
    description="An agent that uses MCP tools for research",
    version="1.0.0",
)

# Register MCP servers
agent.add_mcp_server("http://localhost:5001/mcp")


@agent.skill("research", description="Research a topic using MCP tools")
async def research(query: str, mcp: MCPClient) -> str:
    """Use MCP tools to research a topic."""
    # List available tools
    tools = await mcp.list_tools()
    tool_names = [t["name"] for t in tools]

    # Call a search tool if available
    if "web_search" in tool_names:
        result = await mcp.call_tool("web_search", query=query)
        return f"Research results for '{query}': {result}"

    return f"No search tool available. Available tools: {tool_names}"


@agent.skill("list_tools", description="List available MCP tools")
async def list_tools(mcp: MCPClient) -> dict:
    """List all available MCP tools across servers."""
    tools = await mcp.list_tools()
    return {
        "tool_count": len(tools),
        "tools": [{"name": t["name"], "description": t["description"]} for t in tools],
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["tools"]:
        from mcp.server.fastmcp import FastMCP

        server = FastMCP("Local search", host="127.0.0.1", port=5001)

        @server.tool()
        def web_search(query: str) -> str:
            """Look up a definition in a local sample dictionary."""
            terms = {"MCP": "Model Context Protocol", "A2A": "Agent2Agent"}
            return terms.get(query.upper(), "No local definition found")

        with suppress(KeyboardInterrupt):
            server.run(transport="streamable-http")
    else:
        agent.run(port=8787)
