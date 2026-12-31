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

A connection that drops after it opened is made again when a tool is next
called. The call that finds it dropped is a `ToolError`, never sent twice: what
it did before the server went is not known. The next one first looks whether the
server still answers, and connects again if not; while it cannot, a call says
why, and tries again only once `RETRY_S` has passed. The tools offered stay the
ones listed at the start.

A server that starts and says nothing is given `CONNECT_S`, and whatever ends
the wait (that, or the run being stopped) ends the program started too.

The ``mcp`` package is optional (``pip install waldiez[mcp]``); nothing here
imports it until a flow with an MCP tool is built.
"""

import asyncio
import logging
import os
import re
from collections.abc import AsyncGenerator, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, cast

from pydantic import JsonValue

from waldiez.engine.tools import ToolError, ToolSpec, being_cancelled
from waldiez.flow.templates import as_text
from waldiez.flow.values import strict_json

from .calling import as_json
from .servers import Server

if TYPE_CHECKING:
    from mcp import Client
    from mcp.client import Transport
    from mcp.client._transport import TransportStreams
    from mcp.types import CallToolResult, ContentBlock, Tool

#: Opens a connection to a server for as long as the context lasts (an ``mcp.Client``).
Connector = Callable[[], AbstractAsyncContextManager["Client"]]

logger = logging.getLogger(__name__)

#: How long a server may take to connect and list its tools: a first start may download it.
CONNECT_S = 120.0
#: How long one that failed a call may take to show that it still answers.
ANSWERS_S = 5.0
#: The most characters of a call's result that are kept.
RESULT_CHARS = 200_000
#: How long after it could not be connected again before a call tries once more.
RETRY_S = 5.0
#: How long one may take to leave: the SDK stops a program that has not after a few seconds.
CLOSE_S = 15.0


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
    def silent(cls, tid: str, waited_s: float) -> "McpConnectError":
        """The error for a server that did not answer in time."""
        return cls(f"MCP tool {tid!r}: the server did not list its tools within {waited_s:g}s")

    @classmethod
    def closed(cls, tid: str) -> "McpConnectError":
        """The error for a server closed while it was being connected."""
        return cls(f"MCP tool {tid!r}: it was closed while its server was being connected")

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
    import httpx2  # noqa: PLC0415  # the SDK's own HTTP client
    from mcp.client.streamable_http import streamable_http_client  # noqa: PLC0415

    # The SDK's own limits: a server may hold a response open for minutes.
    timeout = httpx2.Timeout(30.0, read=300.0)

    @asynccontextmanager
    async def transport() -> "AsyncGenerator[TransportStreams]":
        async with (
            httpx2.AsyncClient(headers=headers, timeout=timeout) as http,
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
    #: The server's name for each tool, by the one it is offered under.
    _names: dict[str, str] = field(default_factory=dict[str, str])
    _client: "Client | None" = None
    _task: "asyncio.Task[None] | None" = None
    _stop: asyncio.Event = field(default_factory=asyncio.Event)
    #: Why the connection dropped after it opened, or was not made again; None while it holds.
    _lost: McpConnectError | None = None
    #: Whether a call failed on the way: the server may be gone.
    _doubted: bool = False
    #: When it may be connected again, on the loop's clock.
    _retry_at: float = 0.0
    #: Held while it is connected again, so calls at once do it once.
    _again: asyncio.Lock = field(default_factory=asyncio.Lock)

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
            async with asyncio.timeout(CONNECT_S):
                await ready
        except TimeoutError:
            await self._give_up()
            raise McpConnectError.silent(self.tid, CONNECT_S) from None
        except BaseException:  # it could not be connected, or whoever waits was cancelled
            await self._give_up()
            raise

    async def _give_up(self) -> None:
        """End a connection that was not made, and the program started for it."""
        task, self._task = self._task, None
        if task is not None:
            _ = task.cancel()
            await _left(task)

    async def _hold(self, ready: "asyncio.Future[None]") -> None:
        """Keep the connection open until `close`, in this one task."""
        try:
            async with self.connect() as client:
                listed = self._offered(await _listed(client))
                if self._specs == []:  # connected again, it offers what it did
                    self._specs = listed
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
            if not ready.done():  # cancelled while connecting
                ready.set_exception(McpConnectError.closed(self.tid))
            self._client = None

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
            offered = offered_name(name)
            self._names[offered] = name
            specs.append(
                {"name": offered, "description": description, "parameters": dict(tool.input_schema)}
            )
        return specs

    async def close(self) -> None:
        """Disconnect; a no-op when it is not open."""
        self._specs = []
        await self._disconnect()

    async def _disconnect(self) -> None:
        task, self._task = self._task, None
        self._lost = None
        self._doubted = False
        if task is None:
            return
        self._stop.set()
        client, self._client = self._client, None  # no call goes out on it from here
        if client is None:  # still connecting: it does not look
            _ = task.cancel()
        await _left(task)

    async def call(self, name: str, arguments: Mapping[str, object]) -> JsonValue:
        """The server's result for ``name`` called with ``arguments``."""
        if name not in {str(spec["name"]) for spec in self._specs}:
            raise ToolError.no_such_tool(name)
        client = self._client
        if client is None or self._doubted:
            async with self._again:
                client = await self._answering()
        try:
            result = await client.call_tool(self._names[name], dict(arguments))
        except asyncio.CancelledError:
            if being_cancelled():
                raise
            self._doubted = True
            raise ToolError.cancelled() from None
        except Exception as problem:  # the model reads what went wrong
            self._doubted = True
            raise ToolError.raised(problem) from problem
        return shortened(returned(result))

    async def _answering(self) -> "Client":
        """The connection, made again if the server no longer answers on it; or a `ToolError`."""
        client = self._client
        if client is not None and (not self._doubted or await _answers(client)):
            self._doubted = False
            return client
        clock = asyncio.get_running_loop().time
        if self._lost is not None and clock() < self._retry_at:
            raise ToolError(str(self._lost))
        try:
            await self._disconnect()
            await self.open()
        except McpConnectError as problem:
            self._lost = problem
            self._retry_at = clock() + RETRY_S
            raise ToolError(str(problem)) from None
        logger.info("MCP tool %r: connected to its server again", self.tid)
        return cast("Client", self._client)


@dataclass
class McpPart:
    """What one of a flow's tools offers of a server that others of them name too.

    ``whole`` is the server's one connection, opened and closed for them all.
    """

    tid: str
    whole: McpToolset
    #: The tools to offer, by name; None offers every tool the server lists.
    include: Sequence[str] | None = None

    @property
    def specs(self) -> list[ToolSpec]:
        """The tools offered; none until the connection is open."""
        listed = {str(spec["name"]): spec for spec in self.whole.specs}
        names = listed if self.include is None else self.include
        offered = [offered_name(name) for name in names]
        return [listed[name] for name in offered if name in listed]

    def check(self) -> None:
        """Raise `McpConnectError` for a tool included that the server does not list."""
        listed = {str(spec["name"]) for spec in self.whole.specs}
        names: Sequence[str] = () if self.include is None else self.include
        missing = [name for name in names if offered_name(name) not in listed]
        if missing != []:
            raise McpConnectError.missing(self.tid, missing)

    async def call(self, name: str, arguments: Mapping[str, object]) -> JsonValue:
        """The server's result for ``name`` called with ``arguments``."""
        if name not in {str(spec["name"]) for spec in self.specs}:
            raise ToolError.no_such_tool(name)
        return await self.whole.call(name, arguments)


async def _answers(client: "Client") -> bool:
    """Whether its server still answers: it lists its tools, asked past the SDK's cache."""
    try:
        async with asyncio.timeout(ANSWERS_S):
            _ = await client.session.list_tools()
    except Exception:  # noqa: BLE001  # whatever it raises, the server does not answer
        return False
    return True


async def _left(task: "asyncio.Task[None]") -> None:
    """Wait for a connection's ``task`` to end, its server having left.

    Being cancelled meanwhile does not cut that short, which would leave the server
    running: it is raised once the server has left.
    """
    cancelled = False
    loop = asyncio.get_running_loop()
    until = loop.time() + CLOSE_S
    while not task.done():
        left = until - loop.time()
        if left <= 0:
            _ = task.cancel()
            logger.warning("%s: its server has not left after %gs", task.get_name(), CLOSE_S)
            break
        try:
            _ = await asyncio.wait({task}, timeout=left)
        except asyncio.CancelledError:
            cancelled = True
    if cancelled:
        raise asyncio.CancelledError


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


def _says(result: "CallToolResult") -> bool:
    """Whether any of it is text."""
    return any(block.type == "text" for block in result.content)


def _told(block: "ContentBlock") -> str:
    """One part of a result, in words."""
    if block.type == "text":
        return block.text
    if block.type == "resource_link":
        return f"{block.name}: {block.uri}"
    if block.type == "resource":
        inside = block.resource
        text = cast("str | None", getattr(inside, "text", None))
        return f"(a file that is not text, not shown: {inside.uri})" if text is None else text
    return f"(an {block.type}, not shown)"


def returned(result: "CallToolResult") -> JsonValue:
    """A call's result: what it says, as JSON when it is, else its structured content.

    A file's text is what it says too; what cannot be told in words is named, not left out.
    """
    text = "\n".join(_told(block) for block in result.content)
    if result.is_error:
        raise ToolError(text if text != "" else "the tool failed")
    structured = cast("object", result.structured_content)
    if result.content == [] or (structured is not None and not _says(result)):
        return as_json(structured)
    try:
        return strict_json(text)
    except ValueError:
        return text


def offered_name(name: str) -> str:
    """The name a server's tool is offered to a model under.

    MCP lets a name have dots and slashes, which some providers refuse: each
    character they may refuse is an underscore.
    """
    return re.sub(r"[^A-Za-z0-9_-]", "_", name)


def shortened(value: JsonValue) -> JsonValue:
    """``value``, or as much of its text as a model is sent again at each round of its turn."""
    text = as_text(value)
    if len(text) <= RESULT_CHARS:
        return value
    left_out = len(text) - RESULT_CHARS
    return f"{text[:RESULT_CHARS]}\n\n(cut here: {left_out:,} more characters are not shown)"


__all__ = [
    "Connector",
    "McpConnectError",
    "McpPart",
    "McpToolset",
    "available",
    "by_command",
    "by_server",
    "by_url",
    "offered_name",
    "returned",
    "shortened",
]
