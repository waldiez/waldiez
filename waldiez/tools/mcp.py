# SPDX-License-Identifier: Apache-2.0
"""An MCP server's tools as one of a flow's toolsets.

Written for the MCP Python SDK 2 (its ``Client``). A server is connected when
its agent starts (`McpToolset.open`) and stays connected until it stops
(`close`); the tools it offers are the ones it lists then, narrowed to the
flow's ``include``. Each connection lives in a task of its own, since the
SDK's transports must be opened and closed in one task.

A call's result is its text, read as JSON when it is JSON (servers write
structured results as JSON text too), else its structured content when it has
no text. A result the server marks as an error, or a call that fails on the
way, is a `ToolError`, for the model to read.

A connection that drops after it opened is not reopened; the agent's next
start connects again. Until then the server's tools stay offered, and a call
to one is a `ToolError` with the reason, so a model reads why and a `function`
turn fails its run with it. When the server goes away, the SDK keeps the
connection and fails each call ("Connection closed"); when the connection
itself raises, that is logged and every call says the server disconnected.

The ``mcp`` package is optional (``pip install waldiez[mcp]``); nothing here
imports it until a flow with an MCP tool is built.
"""

import asyncio
import logging
import os
from collections.abc import AsyncGenerator, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, cast

from pydantic import JsonValue

from waldiez.engine.tools import ToolError, ToolSpec
from waldiez.flow.values import strict_json

from .servers import Server

if TYPE_CHECKING:
    from mcp import Client
    from mcp.client import Transport
    from mcp.client._transport import TransportStreams
    from mcp.types import CallToolResult, Tool

#: Opens a connection to a server for as long as the context lasts (an ``mcp.Client``).
Connector = Callable[[], AbstractAsyncContextManager["Client"]]

logger = logging.getLogger(__name__)


class McpConnectError(RuntimeError):
    """A server that could not be connected, or that lacks a tool the flow includes."""

    @classmethod
    def failed(cls, tid: str, problem: BaseException) -> "McpConnectError":
        """The error for a connection that failed."""
        return cls(f"MCP tool {tid!r}: cannot connect: {type(problem).__name__}: {problem}")

    @classmethod
    def missing(cls, tid: str, names: Sequence[str]) -> "McpConnectError":
        """The error for included names the server does not list."""
        return cls(f"MCP tool {tid!r}: the server has no tool {', '.join(map(repr, names))}")

    @classmethod
    def dropped(cls, tid: str, problem: BaseException) -> "McpConnectError":
        """The error for a connection that was open and dropped."""
        return cls(
            f"MCP tool {tid!r}: the server disconnected: {type(problem).__name__}: {problem}"
        )


def available() -> bool:
    """Whether the ``mcp`` package is installed."""
    try:
        import mcp  # noqa: F401, PLC0415  # pyright: ignore[reportUnusedImport]
    except ImportError:
        return False
    return True


def by_url(url: str, headers: Mapping[str, str] | None = None) -> Connector:
    """A server reached over streamable HTTP, sent ``headers`` with every request."""
    from mcp import Client  # noqa: PLC0415  # optional dependency

    if headers is None or len(headers) == 0:
        return lambda: Client(url)
    sent = dict(headers)
    return lambda: Client(_with_headers(url, sent))


def _with_headers(url: str, headers: dict[str, str]) -> "Transport":
    """Streamable HTTP through a client of our own, which is how the SDK takes headers."""
    from mcp.client.streamable_http import streamable_http_client  # noqa: PLC0415
    from mcp.shared._httpx_utils import (  # noqa: PLC0415
        create_mcp_http_client,
    )

    @asynccontextmanager
    async def transport() -> "AsyncGenerator[TransportStreams]":
        async with (
            create_mcp_http_client(headers=headers) as http,
            streamable_http_client(url, http_client=http) as streams,
        ):
            yield streams

    return transport()


def by_command(
    command: Sequence[str], env: Sequence[str] = (), cwd: Path | None = None
) -> Connector:
    """A server started as a program, also passed the environment variables ``env`` names."""
    from mcp import Client, StdioServerParameters  # noqa: PLC0415  # optional dependency

    params = StdioServerParameters(
        command=command[0],
        args=list(command[1:]),
        env={name: os.environ[name] for name in env if name in os.environ},
        cwd=cwd,
    )
    return lambda: Client(params)


def by_server(server: Server, cwd: Path | None = None) -> Connector:
    """A server the deployment names; its headers' secrets are read when it is connected."""
    if server.command is not None:
        return by_command(server.command, server.env, cwd)
    url = cast("str", server.url)

    def connect() -> AbstractAsyncContextManager["Client"]:
        return by_url(url, server.resolved_headers(os.environ))()

    return connect


@dataclass
class McpToolset:
    """The tools of one MCP server, as the flow's tool ``tid`` offers them."""

    tid: str
    connect: Connector
    #: The tools to offer, by name; None offers every tool the server lists.
    include: Sequence[str] | None = None
    _specs: list[ToolSpec] = field(default_factory=list[ToolSpec])
    _client: "Client | None" = None
    _task: "asyncio.Task[None] | None" = None
    _stop: asyncio.Event = field(default_factory=asyncio.Event)
    #: Why the connection dropped after it opened; None while it holds.
    _lost: McpConnectError | None = None

    @property
    def specs(self) -> list[ToolSpec]:
        """The tools offered; none until it is open."""
        return list(self._specs)

    async def open(self) -> None:
        """Connect, and list the server's tools; `McpConnectError` if either fails."""
        if self._task is not None:
            return
        ready: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._stop = asyncio.Event()
        self._lost = None
        self._task = asyncio.create_task(self._hold(ready), name=f"mcp:{self.tid}")
        try:
            await ready
        except McpConnectError:
            await self._task
            self._task = None
            raise

    async def _hold(self, ready: "asyncio.Future[None]") -> None:
        """Keep the connection open until `close`, in this one task."""
        try:
            async with self.connect() as client:
                self._specs = self._offered(await _listed(client))
                self._client = client
                ready.set_result(None)
                _ = await self._stop.wait()
        except Exception as raised:  # noqa: BLE001  # said to whoever opened it, or logged
            problem = _innermost(raised)
            if not ready.done():
                error = (
                    problem
                    if isinstance(problem, McpConnectError)
                    else McpConnectError.failed(self.tid, problem)
                )
                ready.set_exception(error)
            elif not self._stop.is_set():
                self._lost = McpConnectError.dropped(self.tid, problem)
                logger.warning("%s", self._lost)
        finally:
            self._client = None
            if self._lost is None:  # closed, or never opened: nothing is offered
                self._specs = []

    def _offered(self, listed: Sequence["Tool"]) -> list[ToolSpec]:
        by_name = {tool.name: tool for tool in listed}
        names = list(by_name) if self.include is None else list(self.include)
        missing = [name for name in names if name not in by_name]
        if missing != []:
            raise McpConnectError.missing(self.tid, missing)
        specs: list[ToolSpec] = []
        for name in names:
            tool = by_name[name]
            given = tool.description
            description = name if given is None or given == "" else given
            specs.append(
                {"name": name, "description": description, "parameters": dict(tool.input_schema)}
            )
        return specs

    async def close(self) -> None:
        """Disconnect; a no-op when it is not open."""
        task, self._task = self._task, None
        if task is None:
            return
        self._stop.set()
        await task
        self._lost = None
        self._specs = []

    async def call(self, name: str, arguments: Mapping[str, object]) -> JsonValue:
        """The server's result for ``name`` called with ``arguments``."""
        if self._lost is not None and name in {str(spec["name"]) for spec in self._specs}:
            raise ToolError(str(self._lost))
        client = self._client
        if client is None or name not in {str(spec["name"]) for spec in self._specs}:
            raise ToolError.no_such_tool(name)
        try:
            result = await client.call_tool(name, dict(arguments))
        except Exception as problem:  # the model reads what went wrong
            raise ToolError.raised(problem) from problem
        return _value(result)


def _innermost(problem: BaseException) -> BaseException:
    """The one error inside the SDK's task groups' exception groups, when there is one."""
    while isinstance(problem, BaseExceptionGroup):
        inner = cast("tuple[BaseException, ...]", problem.exceptions)
        if len(inner) != 1:
            break
        problem = inner[0]
    return problem


async def _listed(client: "Client") -> list["Tool"]:
    """Every tool the server lists, across its pages."""
    tools: list[Tool] = []
    cursor: str | None = None
    while True:
        page = await client.list_tools(cursor=cursor)
        tools += page.tools
        cursor = page.next_cursor
        if cursor is None:
            return tools


def _value(result: "CallToolResult") -> JsonValue:
    """A call's result: its text (as JSON when it is), else its structured content."""
    texts = [
        cast("str", getattr(block, "text", "")) for block in result.content if block.type == "text"
    ]
    text = "\n".join(texts)
    if result.is_error:
        raise ToolError(text if text != "" else "the tool failed")
    if texts == []:
        return cast("JsonValue", cast("object", result.structured_content))
    try:
        return strict_json(text)
    except ValueError:
        return text


__all__ = [
    "Connector",
    "McpConnectError",
    "McpToolset",
    "available",
    "by_command",
    "by_server",
    "by_url",
]
