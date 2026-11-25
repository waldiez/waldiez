# SPDX-License-Identifier: Apache-2.0
"""A small MCP server for the tests: in-process, over stdio (run as a script), or over HTTP."""

import os
from typing import TYPE_CHECKING, cast

from mcp.server.mcpserver import Context, MCPServer

if TYPE_CHECKING:
    from collections.abc import Mapping

server = MCPServer("kb")


@server.tool()
def search_articles(query: str) -> dict[str, list[str]]:
    """Search the knowledge base."""
    return {"hits": [f"about {query}"]}


@server.tool()
def shout(text: str) -> str:
    return text.upper()


@server.tool()
def broken() -> str:
    """Always fails."""
    msg = "the index is down"
    raise RuntimeError(msg)


@server.tool()
def token() -> str:
    """The token this server was started with, as a started server sees its environment."""
    return os.environ.get("KB_TOKEN", "(none)")


@server.tool()
def authorization(ctx: Context) -> str:
    """The Authorization header of the request, as a server reached by url sees it."""
    request = cast("object", ctx.request_context.request)
    headers = cast("Mapping[str, str]", getattr(request, "headers", {}))
    return headers.get("authorization", "(none)")


if __name__ == "__main__":
    server.run()
