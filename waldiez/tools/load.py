# SPDX-License-Identifier: Apache-2.0
"""A flow's tools, found and made ready to call.

- **registered:** an entry point of the group ``waldiez.tools`` whose name is
  the tool's ``name``, from a package the deployment allows: the same
  ``WACTORZ_EXTENSIONS`` rule wactorz applies to agents and extensions
  (`wactorz.installed`), so an installed package's code is never imported
  unless the deployment named it.
- **module:** ``module:function`` imported from the flow's own folder (a
  ``tools.py`` beside ``flow.waldiez``). Export only: the flow runner refuses
  module tools when it loads a flow, and is given no folder here.
- **mcp:** a server's tools (`waldiez.tools.mcp`): one the deployment names
  (``server``, `waldiez.tools.servers`), one at a ``url``, or one started by
  ``command`` in the flow's folder (export only, as module tools are). Its tools
  are known once it is connected: `open_tools`, when the agent starts, which
  checks their names as `resolve` checks the others'.

A registered or a module tool is offered to a model under its id in the flow,
which the format keeps to the names providers accept; an MCP server's tools
under the names the server gives them. A name one participant would be offered
twice, or one the engine keeps for itself, refuses the flow (`clashes`).
"""

import asyncio
import hashlib
import importlib
import importlib.machinery
import importlib.util
import sys
import threading
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from typing import Protocol, cast

from wactorz import installed

from waldiez.engine.tools import ENGINE_TOOL_NAMES, Toolset
from waldiez.flow.errors import FlowError, Problem
from waldiez.flow.model import Flow, LlmParticipant, McpTool, ModuleTool, RegisteredTool

from .beside import module_beside
from .function import FunctionTool, SignatureError
from .mcp import McpConnectError, McpPart, McpToolset, available, by_command, by_server, by_url
from .servers import ENV_VAR as SERVERS_ENV_VAR
from .servers import Server, ServerFileError, servers

#: The entry-point group registered tools come from.
ENTRY_POINT_GROUP = "waldiez.tools"


class EntryPoint(Protocol):
    """An entry point as `importlib.metadata` has one."""

    @property
    def name(self) -> str:
        """Its name: a registered tool's ``name``."""
        ...

    @property
    def value(self) -> str:
        """What it points to, as ``module:attribute``."""
        ...

    def load(self) -> object:
        """Import what it points to."""
        ...


#: The allowed entry points of a group (`wactorz.installed.entry_points`).
EntryPoints = Callable[[str], Iterable[EntryPoint]]


#: One `resolve` at a time: each forgets a folder's modules and imports them again, and two at
#: once (an export and a run, in threads of their own) would forget each other's half-way.
_IMPORTING = threading.RLock()


def resolve(
    flow: Flow,
    *,
    folder: Path | None = None,
    entry_points: EntryPoints = installed.entry_points,
    named: Mapping[str, Server] | None = None,
) -> dict[str, Toolset]:
    """Every tool ``flow`` defines, by id, ready to call (an MCP server's once opened).

    ``folder`` is where module tools are imported from and MCP commands start
    (an export's folder); without one, module tools are refused. ``named`` is
    the deployment's MCP servers; by default, those ``WALDIEZ_MCP_SERVERS``
    lists. Raises `FlowError` listing every tool that cannot be made.
    """
    with _IMPORTING:
        return _resolved(flow, folder, _Registry(entry_points), _Deployment(named))


def _resolved(
    flow: Flow, folder: Path | None, registry: "_Registry", deployment: "_Deployment"
) -> dict[str, Toolset]:
    problems: list[Problem] = []
    made: dict[str, Toolset] = {}
    modules = None if folder is None else _Modules(folder)
    shared = _shared(flow)
    whole: dict[_ServerKey, McpToolset] = {}
    for tid, tool in flow.tools.items():
        at = f"/tools/{tid}"
        if isinstance(tool, McpTool):
            toolset = _mcp(tid, tool, folder, deployment)
            if isinstance(toolset, Problem):
                problems.append(toolset)
            elif _server_key(tool) in shared:
                one = whole.setdefault(_server_key(tool), replace(toolset, include=None))
                made[tid] = McpPart(tid, one, tool.include)
            else:
                made[tid] = toolset
            continue
        try:
            function = _load(tool, at, modules, registry)
        except (Exception, SystemExit) as problem:  # noqa: BLE001  # importing runs its own code
            function = Problem(at, f"cannot be loaded: {type(problem).__name__}: {problem}")
        if isinstance(function, Problem):
            problems.append(function)
        elif not callable(function):
            problems.append(Problem(at, f"{type(function).__name__} is not a function"))
        else:
            try:
                made[tid] = FunctionTool.of(function, tid, tool.description)
            except SignatureError as problem:
                problems.append(Problem(at, str(problem)))
    problems += clashes(flow, made)
    if problems != []:
        raise FlowError(problems, "some of this flow's tools cannot be made")
    return made


class _Registry:
    """The allowed registered tools by name, looked up once and only if a flow uses one."""

    def __init__(self, entry_points: EntryPoints) -> None:
        self._entry_points: EntryPoints = entry_points
        self._found: dict[str, EntryPoint] | None = None

    def get(self, name: str) -> EntryPoint | None:
        if self._found is None:
            self._found = {ep.name: ep for ep in self._entry_points(ENTRY_POINT_GROUP)}
        return self._found.get(name)


def _load(
    tool: RegisteredTool | ModuleTool, at: str, modules: "_Modules | None", registry: _Registry
) -> object:
    """What ``tool`` names, imported; a `Problem` when it cannot be."""
    if isinstance(tool, RegisteredTool):
        found = registry.get(tool.name)
        if found is None:
            return Problem(f"{at}/name", _not_registered(tool.name))
        return found.load()
    if modules is None:
        return Problem(f"{at}/ref", "a module tool needs the flow's folder to import from")
    module_name, _, attribute = tool.ref.partition(":")
    return cast("object", getattr(modules.get(module_name), attribute))


class _Deployment:
    """The deployment's named MCP servers, read once and only if a flow names one."""

    def __init__(self, named: Mapping[str, Server] | None) -> None:
        self._named: Mapping[str, Server] | None = named

    def get(self, name: str) -> Server | None:
        if self._named is None:
            self._named = servers()
        return self._named.get(name)


def _mcp(
    tid: str, tool: McpTool, folder: Path | None, deployment: _Deployment
) -> McpToolset | Problem:
    """The toolset of an MCP tool, not yet connected; a `Problem` when it cannot be made."""
    at = f"/tools/{tid}"
    if not available():
        return Problem(at, "MCP tools need the mcp package: pip install 'waldiez[mcp]'")
    if tool.server is not None:
        try:
            server = deployment.get(tool.server)
        except ServerFileError as problem:
            return Problem(f"{at}/server", str(problem))
        if server is None:
            return Problem(f"{at}/server", unnamed_server(tool.server))
        connect = by_server(server, folder)
    elif tool.command is not None:
        connect = by_command(tool.command, tool.env, folder)
    else:
        connect = by_url(cast("str", tool.url))
    return McpToolset(tid, connect, tool.include)


#: What makes two of a flow's MCP tools name the same server.
_ServerKey = tuple[str | None, str | None, tuple[str, ...] | None, tuple[str, ...]]


def _server_key(tool: McpTool) -> _ServerKey:
    command = None if tool.command is None else tuple(tool.command)
    return tool.server, tool.url, command, tuple(tool.env)


def _shared(flow: Flow) -> set[_ServerKey]:
    """The servers that more than one of the flow's tools name: each is connected once."""
    named = Counter(_server_key(t) for t in flow.tools.values() if isinstance(t, McpTool))
    return {key for key, times in named.items() if times > 1}


def _connections(toolsets: Iterable[Toolset]) -> list[McpToolset]:
    """The connections of the MCP servers among ``toolsets``, each once."""
    found: dict[int, McpToolset] = {}
    for toolset in toolsets:
        one = toolset.whole if isinstance(toolset, McpPart) else toolset
        if isinstance(one, McpToolset):
            found[id(one)] = one
    return list(found.values())


def _used(flow: Flow, toolsets: Mapping[str, Toolset]) -> dict[str, Toolset]:
    """The ``toolsets`` some participant has: a server no one calls is not connected."""
    used = {
        tid for p in flow.participants.values() if isinstance(p, LlmParticipant) for tid in p.tools
    }
    return {tid: toolset for tid, toolset in toolsets.items() if tid in used}


def _lacking(toolsets: Iterable[Toolset]) -> Iterator[Problem]:
    """The tools included of a server several name that it does not list."""
    for part in toolsets:
        if isinstance(part, McpPart) and part.whole.specs != []:
            try:
                part.check()
            except McpConnectError as problem:
                yield Problem(f"/tools/{part.tid}", str(problem))


async def open_tools(flow: Flow, toolsets: Mapping[str, Toolset]) -> None:
    """Connect the MCP servers a participant uses among ``toolsets``, and check the names offered.

    Raises `FlowError` naming every server that could not be connected (or
    lacks an included tool) and every name clash; nothing is left connected
    then.
    """
    used = _used(flow, toolsets)
    servers_ = _connections(used.values())
    results = await asyncio.gather(*(t.open() for t in servers_), return_exceptions=True)
    problems = [
        Problem(f"/tools/{t.tid}", str(r))
        for t, r in zip(servers_, results, strict=True)
        if isinstance(r, McpConnectError)
    ]
    for result in results:
        if isinstance(result, BaseException) and not isinstance(result, McpConnectError):
            await close_tools(toolsets)
            raise result
    problems += [*_lacking(used.values()), *clashes(flow, toolsets)]
    if problems != []:
        await close_tools(toolsets)
        raise FlowError(problems, "some of this flow's tools cannot be used")


async def close_tools(toolsets: Mapping[str, Toolset]) -> None:
    """Disconnect the MCP servers among ``toolsets``."""
    for connection in _connections(toolsets.values()):
        await connection.close()


def clashes(flow: Flow, toolsets: Mapping[str, Toolset]) -> list[Problem]:
    """Names one participant would be offered twice, or that the engine keeps for itself."""
    problems: list[Problem] = []
    for pid, part in flow.participants.items():
        if not isinstance(part, LlmParticipant):
            continue
        seen: dict[str, str] = {}
        for i, tid in enumerate(part.tools):
            toolset = toolsets.get(tid)
            if toolset is None:
                continue
            for spec in toolset.specs:
                name = str(spec["name"])
                at = f"/participants/{pid}/tools/{i}"
                if name in ENGINE_TOOL_NAMES:
                    problems.append(Problem(at, f"{name!r} is the engine's own tool name"))
                elif name in seen:
                    problems.append(Problem(at, f"{name!r} is offered by {seen[name]!r} too"))
                else:
                    seen[name] = tid
    return problems


def unnamed_server(name: str) -> str:
    """What to say of a server the deployment does not name."""
    return (
        f"no MCP server {name!r} here: the deployment names its servers in the"
        f" file {SERVERS_ENV_VAR} points to"
    )


def _not_registered(name: str) -> str:
    return (
        f"no tool {name!r} is registered: a package registers it in the entry-point group"
        f" {ENTRY_POINT_GROUP!r}, and the deployment names that package in"
        f" {installed.ENV_VAR}"
    )


class _Modules:
    """The flow folder's modules as one `resolve` imports them: read afresh, once each.

    They are imported as a package of their own (``_waldiez_flow_`` and a hash
    of the folder), so a module's relative imports work and nothing the process
    imported is shadowed. The first import of a `resolve` forgets what an
    earlier one read, so a module changed since (between two runs in
    `waldiez edit`) is read as it is now; a tool already made keeps its own.
    """

    def __init__(self, folder: Path) -> None:
        self._root: Path = folder.resolve()
        digest = hashlib.sha256(str(self._root).encode()).hexdigest()[:12]
        self._package: str = f"_waldiez_flow_{digest}"
        self._fresh: bool = False

    def get(self, dotted: str) -> ModuleType:
        if not self._fresh:
            self._forget()
            self._fresh = True
        name = f"{self._package}.{dotted}"
        try:
            return importlib.import_module(name)
        except ModuleNotFoundError as missing:
            # The module named, or a package on its way: not in the folder. Anything
            # else missing is the module's own import, said as it is.
            if missing.name is not None and f"{name}.".startswith(f"{missing.name}."):
                msg = f"no module {dotted!r} in {self._root}"
                raise ImportError(msg) from None
            top = "" if missing.name is None else missing.name.partition(".")[0]
            if module_beside(self._root, top) is not None:
                msg = f"{top!r} is beside the flow: import it as .{top} (from .{top} import ...)"
                raise ImportError(msg) from None
            raise

    def _forget(self) -> None:
        for key in [k for k in sys.modules if k.partition(".")[0] == self._package]:
            del sys.modules[key]
        spec = importlib.machinery.ModuleSpec(self._package, None, is_package=True)
        spec.submodule_search_locations = [str(self._root)]
        sys.modules[self._package] = importlib.util.module_from_spec(spec)
        importlib.invalidate_caches()  # files added since are found


__all__ = [
    "ENGINE_TOOL_NAMES",
    "ENTRY_POINT_GROUP",
    "EntryPoint",
    "EntryPoints",
    "clashes",
    "close_tools",
    "open_tools",
    "resolve",
]
