# SPDX-License-Identifier: Apache-2.0
"""The flow's MCP servers, and one's tool called by a step.

A run connects to each once, and keeps it to its end. Outside a run, and in a LangGraph
graph of one's own, which may stop and go on elsewhere, each call connects anew: a server
started by a command is started each time, and keeps nothing between calls.
"""

import asyncio
import os
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from mcp import Client, StdioServerParameters
from mcp.types import CallToolResult, ContentBlock, TextContent
from pydantic import JsonValue

from .kept import KEPT
from .parts import read_json
from .templates import as_text

#: Where a command is started: the flow's folder.
FOLDER = Path(__file__).resolve().parent.parent
#: How long a server has to answer, after a call that broke, before it is connected to again.
ANSWERS_S = 5.0
#: The most characters of a tool's result that are kept.
RESULT_CHARS = 200_000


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
        """A client of it: the run's, when one is going on, else connected meanwhile."""
        kept = KEPT.get()
        if kept is None:
            async with self._connected() as client:
                yield client
            return
        client = cast("Client", await kept.get(self, self._connected))
        try:
            yield client
        except ServerError:  # what its tool says
            raise
        except Exception:
            if not await _answers(client):
                await kept.drop(self)
            raise

    @asynccontextmanager
    async def _connected(self) -> AsyncGenerator[Client]:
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


async def _answers(client: Client) -> bool:
    """Whether its server still answers, asked past the client's own cache."""
    try:
        async with asyncio.timeout(ANSWERS_S):
            _ = await client.session.list_tools()
    except Exception:  # noqa: BLE001  # whatever it raises, the server does not answer
        return False
    return True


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
        return shortened(structured)
    try:
        return shortened(read_json(text))
    except ValueError:
        return shortened(text)


def offered_name(name: str) -> str:
    """The name a server's tool is offered under: some models refuse the dots MCP allows."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", name)


def shortened(value: JsonValue) -> JsonValue:
    """``value``, or as much of its text as a model is sent again at each round of its turn."""
    text = as_text(value)
    if len(text) <= RESULT_CHARS:
        return value
    left_out = len(text) - RESULT_CHARS
    return f"{text[:RESULT_CHARS]}\n\n(cut here: {left_out:,} more characters are not shown)"


__all__ = ["FOLDER", "Server", "ServerError", "offered_name", "returned"]
