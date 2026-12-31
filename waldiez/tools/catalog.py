# SPDX-License-Identifier: Apache-2.0
"""What a runner offers flows: its registered tools and the MCP servers it names.

The editor picks tools from it, the hub checks a flow against it before a run,
and the dashboard tab and ``waldiez tools`` show it. Each entry says what it
needs set (`waldiez.tools.needs`) and whether that is set here, and carries the
tools as a model is offered them. A server's tools are the ones it lists when
it is connected for the catalog; one that cannot be reached is listed with the
reason, and so is a tool that cannot be loaded.

Registered tools come from the allowed packages only, as `resolve` takes them.
"""

import asyncio
import os
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from wactorz import installed

from waldiez.engine.tools import ToolSpec
from waldiez.flow.model import JsonObject
from waldiez.flow.needs import Need

from .function import FunctionTool, SignatureError
from .load import ENTRY_POINT_GROUP, EntryPoints
from .mcp import McpConnectError, McpToolset, available, by_server
from .needs import declared
from .servers import Server, ServerFileError, servers

if TYPE_CHECKING:
    from pydantic import JsonValue

#: How long a catalog is kept before it is listed again (`CachedCatalog`).
CATALOG_TTL_S = 300.0
#: How long a server has to connect and list its tools.
LIST_TIMEOUT_S = 10.0
#: Lists a named server's tools, or raises with the reason it cannot.
Lister = Callable[[str, Server], Awaitable[list[ToolSpec]]]


@dataclass(frozen=True)
class Requirement:
    """One variable to set (any one of ``variables``), and whether it is set here."""

    variables: tuple[str, ...]
    set: bool

    def to_json(self) -> JsonObject:
        """As the catalog's JSON has it."""
        return {"variables": list(self.variables), "set": self.set}


@dataclass(frozen=True)
class Entry:
    """A registered tool or a named server: its tools, its needs, or why it cannot be used."""

    name: str
    description: str | None = None
    tools: list[ToolSpec] = field(default_factory=list[ToolSpec])
    needs: list[Requirement] = field(default_factory=list[Requirement])
    problem: str | None = None

    def to_json(self) -> JsonObject:
        """As the catalog's JSON has it."""
        tools = cast("list[JsonValue]", [dict(spec) for spec in self.tools])
        return {
            "name": self.name,
            "description": self.description,
            "tools": tools,
            "needs": [n.to_json() for n in self.needs],
            "problem": self.problem,
        }


@dataclass(frozen=True)
class Catalog:
    """Everything a runner offers; ``problem`` when its server file cannot be read."""

    tools: list[Entry]
    servers: list[Entry]
    problem: str | None = None

    def to_json(self) -> JsonObject:
        """``{"tools": [...], "servers": [...], "problem": ...}``."""
        return {
            "tools": [e.to_json() for e in self.tools],
            "servers": [e.to_json() for e in self.servers],
            "problem": self.problem,
        }


async def catalog(
    *,
    entry_points: EntryPoints = installed.entry_points,
    named: Mapping[str, Server] | None = None,
    environ: Mapping[str, str] | None = None,
    lister: Lister | None = None,
) -> Catalog:
    """The catalog of this runner; ``named`` defaults to its server file, ``environ`` to its own.

    ``lister`` lists a server's tools (by default, connecting to it); servers are
    listed together, each within `LIST_TIMEOUT_S`.
    """
    env = os.environ if environ is None else environ
    tools = [_registered(ep.name, ep.load, env) for ep in entry_points(ENTRY_POINT_GROUP)]
    problem = None
    if named is None:
        try:
            named = servers(env)
        except ServerFileError as unreadable:
            named, problem = dict[str, Server](), str(unreadable)
    listed = await asyncio.gather(
        *(_server(name, server, env, lister) for name, server in named.items())
    )
    return Catalog(sorted(tools, key=_by_name), sorted(listed, key=_by_name), problem)


def _by_name(entry: Entry) -> str:
    return entry.name


def _registered(name: str, load: Callable[[], object], env: Mapping[str, str]) -> Entry:
    try:
        function = load()
    except (Exception, SystemExit) as problem:  # noqa: BLE001  # importing runs its own code
        return Entry(name, problem=f"cannot be loaded: {type(problem).__name__}: {problem}")
    if not callable(function):
        return Entry(name, problem=f"{type(function).__name__} is not a function")
    try:
        tool = FunctionTool.of(function, name)
        needs = [_requirement(choice, env) for choice in dict.fromkeys(declared(function))]
    except SignatureError as problem:
        return Entry(name, problem=str(problem))
    except ValueError as problem:
        return Entry(name, problem=f"declares its needs wrong: {problem}")
    return Entry(name, tool.description, tool.specs, needs)


async def _server(
    name: str, server: Server, env: Mapping[str, str], lister: Lister | None
) -> Entry:
    needs = [_requirement((v,), env) for v in dict.fromkeys(server.secrets)]
    if lister is None:
        if not available():
            problem = "MCP servers need the mcp package: pip install 'waldiez[mcp]'"
            return Entry(name, server.description, needs=needs, problem=problem)
        lister = list_tools
    try:
        tools = await asyncio.wait_for(lister(name, server), LIST_TIMEOUT_S)
    except TimeoutError:
        problem = f"did not list its tools within {LIST_TIMEOUT_S:g}s"
        return Entry(name, server.description, needs=needs, problem=problem)
    except Exception as problem:  # noqa: BLE001  # said in the catalog, as the server's
        return Entry(name, server.description, needs=needs, problem=str(problem))
    return Entry(name, server.description, tools, needs)


def _requirement(variables: tuple[str, ...], env: Mapping[str, str]) -> Requirement:
    return Requirement(variables, Need("", variables).met(env))


async def list_tools(name: str, server: Server) -> list[ToolSpec]:
    """The tools ``server`` lists, connecting to it and leaving it closed."""
    toolset = McpToolset(name, by_server(server))
    try:
        await toolset.open()
    except McpConnectError as problem:
        raise RuntimeError(str(problem).removeprefix(f"MCP tool {name!r}: ")) from None
    try:
        return toolset.specs
    finally:
        await toolset.close()


class CachedCatalog:
    """The catalog, listed once per `CATALOG_TTL_S`, and once for requests that wait together."""

    def __init__(
        self,
        make: Callable[[], Awaitable[Catalog]] = catalog,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Keep what ``make`` lists, timed by ``clock``."""
        self._make: Callable[[], Awaitable[Catalog]] = make
        self._clock: Callable[[], float] = clock
        self._kept: tuple[float, Catalog] | None = None
        self._lock: asyncio.Lock = asyncio.Lock()

    async def get(self, *, refresh: bool = False) -> Catalog:
        """The kept catalog, or a new one when it is older than the TTL or ``refresh``."""
        asked = self._clock()
        async with self._lock:
            kept = self._kept
            # listed after this request arrived: as new as a refresh would make it
            if kept is not None and (
                kept[0] >= asked or (not refresh and asked - kept[0] < CATALOG_TTL_S)
            ):
                return kept[1]
            started = self._clock()
            made = await self._make()
            self._kept = (started, made)
            return made


__all__ = [
    "CATALOG_TTL_S",
    "LIST_TIMEOUT_S",
    "CachedCatalog",
    "Catalog",
    "Entry",
    "Lister",
    "Requirement",
    "catalog",
    "list_tools",
]
