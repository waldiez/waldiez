# SPDX-License-Identifier: Apache-2.0
"""An MCP server that remembers: how often it was asked, for as long as it runs."""

import os

from mcp.server.mcpserver import MCPServer

server = MCPServer("counting")
asked: list[str] = []


@server.tool()
def count() -> dict[str, int]:
    """How often it was asked, and which process it is."""
    asked.append("count")
    return {"count": len(asked), "pid": os.getpid()}


@server.tool()
def leave() -> str:
    """End the server, with no answer."""
    os._exit(3)


if __name__ == "__main__":
    server.run()
