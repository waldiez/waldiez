# SPDX-License-Identifier: Apache-2.0
"""An MCP server's tools, as AG2 offers them to a model.

AG2's ``MCPToolkit`` connects to the server for each call: one started by a command is
started each time, and keeps nothing between calls.
"""

from ag2.tools.tool import Tool
from ag2.tools.toolkits.mcp_server import MCPServerConfig, MCPStdioServerConfig, MCPToolkit

from waldiez.export._workflow.ag2.speaking import noted
from waldiez.export._workflow.servers import FOLDER, Server


def toolkit(server: Server) -> Tool:
    """The tools of ``server``, for a model."""
    allowed = None if server.include is None else list(server.include)
    config: MCPServerConfig | MCPStdioServerConfig
    if server.command == ():
        config = MCPServerConfig(server_url=server.url, allowed_tools=allowed)
    else:
        program, *args = server.command
        config = MCPStdioServerConfig(
            command=program, args=args, env=server.passed, cwd=FOLDER, allowed_tools=allowed
        )
    return MCPToolkit(config, middleware=[noted(server.tool)])


__all__ = ["toolkit"]
