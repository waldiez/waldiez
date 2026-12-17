# SPDX-License-Identifier: Apache-2.0
"""The flow's MCP servers: their tools, as AG2 offers them to a model, or one called by a step.

AG2's ``MCPToolkit`` connects to the server for each call, and so does a step: a
server started by a command is started each time, and keeps nothing between calls.
"""

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from ag2.tools.tool import Tool
from ag2.tools.toolkits.mcp_server import MCPServerConfig, MCPStdioServerConfig, MCPToolkit
from mcp import Client, StdioServerParameters
from mcp.types import TextContent
from pydantic import JsonValue

from .parts import noted

#: Where a command is started: the flow's folder.
FOLDER = Path(__file__).resolve().parent.parent


class ServerError(RuntimeError):
    """A tool that its MCP server says failed."""


@dataclass(frozen=True)
class Server:
    """An MCP server, at a ``url`` or started by ``command``."""

    #: The flow's name for it.
    tool: str
    url: str = ""
    command: tuple[str, ...] = ()
    #: The environment variables passed to the command.
    env: tuple[str, ...] = ()
    #: The tools taken from it; by default, all.
    include: tuple[str, ...] | None = None

    @property
    def _env(self) -> dict[str, str]:
        return {name: os.environ[name] for name in self.env if name in os.environ}

    def toolkit(self) -> Tool:
        """Its tools, for a model."""
        allowed = None if self.include is None else list(self.include)
        config: MCPServerConfig | MCPStdioServerConfig
        if self.command == ():
            config = MCPServerConfig(server_url=self.url, allowed_tools=allowed)
        else:
            program, *args = self.command
            config = MCPStdioServerConfig(
                command=program, args=args, env=self._env, cwd=FOLDER, allowed_tools=allowed
            )
        return MCPToolkit(config, middleware=[noted(self.tool)])

    async def call(self, **arguments: JsonValue) -> JsonValue:
        """What its one tool returns: its text, read as JSON when it is, else its structure."""
        [name] = cast("tuple[str]", self.include)
        server: str | StdioServerParameters = self.url
        if self.command != ():
            program, *args = self.command
            server = StdioServerParameters(command=program, args=args, env=self._env, cwd=FOLDER)
        async with Client(server) as client:
            result = await client.call_tool(name, arguments)
        texts = [block.text for block in result.content if isinstance(block, TextContent)]
        text = "\n".join(texts)
        if result.is_error:
            raise ServerError(text)
        if texts == []:
            return cast("JsonValue", cast("object", result.structured_content))
        try:
            return cast("JsonValue", json.loads(text))
        except ValueError:
            return text


__all__ = ["Server", "ServerError"]
