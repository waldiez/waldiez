# SPDX-License-Identifier: Apache-2.0
"""A small MCP server whose tools have names some models refuse, and one that says too much."""

from mcp.server.mcpserver import MCPServer

server = MCPServer("dotted")


@server.tool(name="web.search")
def search(query: str) -> str:
    """Search the web."""
    return f"about {query}"


@server.tool(name="web.dump")
def dump() -> str:
    """Return far more than a model should be sent."""
    return "x" * 200_005


if __name__ == "__main__":
    server.run()
