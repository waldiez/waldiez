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
import importlib.util
import sys
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Protocol, cast

from wactorz import installed

from waldiez.engine.tools import ENGINE_TOOL_NAMES, Toolset
from waldiez.flow.errors import FlowError, Problem
from waldiez.flow.model import Flow, LlmParticipant, McpTool, ModuleTool, RegisteredTool

from .function import FunctionTool, SignatureError
from .mcp import McpConnectError, McpToolset, available, by_command, by_server, by_url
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
    problems: list[Problem] = []
    made: dict[str, Toolset] = {}
    registry = _Registry(entry_points)
    deployment = _Deployment(named)
    for tid, tool in flow.tools.items():
        at = f"/tools/{tid}"
        if isinstance(tool, McpTool):
            toolset = _mcp(tid, tool, folder, deployment)
            if isinstance(toolset, Problem):
                problems.append(toolset)
            else:
                made[tid] = toolset
            continue
        try:
            function = _load(tool, at, folder, registry)
        except Exception as problem:  # noqa: BLE001  # importing runs the tool's own code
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
    tool: RegisteredTool | ModuleTool, at: str, folder: Path | None, registry: _Registry
) -> object:
    """What ``tool`` names, imported; a `Problem` when it cannot be."""
    if isinstance(tool, RegisteredTool):
        found = registry.get(tool.name)
        if found is None:
            return Problem(f"{at}/name", _not_registered(tool.name))
        return found.load()
    if folder is None:
        return Problem(f"{at}/ref", "a module tool needs the flow's folder to import from")
    module_name, _, attribute = tool.ref.partition(":")
    return cast("object", getattr(_module(folder, module_name), attribute))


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


async def open_tools(flow: Flow, toolsets: Mapping[str, Toolset]) -> None:
    """Connect the MCP servers among ``toolsets``, and check the names they offer.

    Raises `FlowError` naming every server that could not be connected (or
    lacks an included tool) and every name clash; nothing is left connected
    then.
    """
    servers_ = [t for t in toolsets.values() if isinstance(t, McpToolset)]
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
    problems += clashes(flow, toolsets)
    if problems != []:
        await close_tools(toolsets)
        raise FlowError(problems, "some of this flow's tools cannot be used")


async def close_tools(toolsets: Mapping[str, Toolset]) -> None:
    """Disconnect the MCP servers among ``toolsets``."""
    for toolset in toolsets.values():
        if isinstance(toolset, McpToolset):
            await toolset.close()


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


def _module(folder: Path, dotted: str) -> ModuleType:
    """``dotted`` imported from ``folder``, under a name of its own (one per folder)."""
    root = folder.resolve()
    unique = f"_waldiez_flow_{hashlib.sha256(str(root).encode()).hexdigest()[:12]}.{dotted}"
    loaded: ModuleType | None = sys.modules.get(unique)
    if loaded is not None:
        return loaded
    base = root.joinpath(*dotted.split("."))
    file = base.with_suffix(".py")
    if not file.is_file():
        file = base / "__init__.py"
    spec = importlib.util.spec_from_file_location(unique, file)
    if spec is None or spec.loader is None or not file.is_file():
        msg = f"no module {dotted!r} in {root}"
        raise ImportError(msg)
    module = importlib.util.module_from_spec(spec)
    sys.modules[unique] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[unique]
        raise
    return module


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
