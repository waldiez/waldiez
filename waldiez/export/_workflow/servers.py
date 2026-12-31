# SPDX-License-Identifier: Apache-2.0
"""The flow's MCP servers, and one's tool called by a step.

A step connects to the server for each call: one started by a command is started each
time, and keeps nothing between calls.
"""

import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from mcp import Client, StdioServerParameters
from mcp.types import CallToolResult, ContentBlock, TextContent
from pydantic import JsonValue

from .parts import read_json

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
    def passed(self) -> dict[str, str]:
        """Those of ``env`` that are set, and what to."""
        return {name: os.environ[name] for name in self.env if name in os.environ}

    @asynccontextmanager
    async def connected(self) -> AsyncGenerator[Client]:
        """A client of it, connected meanwhile. What goes wrong is raised as it is.

        The client itself raises it inside an ``ExceptionGroup``, even what is not its own.
        """
        failed: Exception | None = None
        try:
            async with self._client() as client:
                try:
                    yield client
                except Exception as problem:  # noqa: BLE001  # raised below, out of the client
                    failed = problem
        except ExceptionGroup as group:
            failed = _innermost(group)
        if failed is not None:
            raise failed

    def _client(self) -> Client:
        if self.command == ():
            return Client(self.url)
        program, *args = self.command
        return Client(
            StdioServerParameters(command=program, args=args, env=self.passed, cwd=FOLDER)
        )

    async def call(self, **arguments: JsonValue) -> JsonValue:
        """What its one tool returns."""
        [name] = cast("tuple[str]", self.include)
        async with self.connected() as client:
            return returned(await client.call_tool(name, arguments))


def _innermost(problem: Exception) -> Exception:
    """The first error inside an ``ExceptionGroup``."""
    while isinstance(problem, ExceptionGroup):
        problem = cast("tuple[Exception, ...]", problem.exceptions)[0]
    return problem


def _told(block: ContentBlock) -> str:
    """One part of a result, in words: what cannot be told so is named."""
    if block.type == "text":
        return block.text
    if block.type == "resource_link":
        return f"{block.name}: {block.uri}"
    if block.type == "resource":
        inside = block.resource
        text = cast("str | None", getattr(inside, "text", None))
        return f"(a file that is not text, not shown: {inside.uri})" if text is None else text
    return f"(an {block.type}, not shown)"


def returned(result: CallToolResult) -> JsonValue:
    """What a tool returned: what it says, read as JSON when it is, else its structure."""
    text = "\n".join(_told(block) for block in result.content)
    if result.is_error:
        raise ServerError(text)
    structured = cast("JsonValue", cast("object", result.structured_content))
    says = any(isinstance(block, TextContent) for block in result.content)
    if result.content == [] or (structured is not None and not says):
        return structured
    try:
        return read_json(text)
    except ValueError:
        return text


__all__ = ["FOLDER", "Server", "ServerError", "returned"]
