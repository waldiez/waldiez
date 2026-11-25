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
- **mcp:** not made yet; a flow that uses one is refused when it is built.

Each tool is offered to a model under its id in the flow, which the format
already keeps to the names providers accept.
"""

import hashlib
import importlib.util
import sys
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Protocol, cast

from wactorz import installed

from waldiez.flow.errors import FlowError, Problem
from waldiez.flow.model import Flow, LlmParticipant, ModuleTool, RegisteredTool, Tool

from .function import FunctionTool, SignatureError, Toolset

#: The entry-point group registered tools come from.
ENTRY_POINT_GROUP = "waldiez.tools"
#: The names the engine gives its own tools (`waldiez.engine.native`), which no
#: tool offered beside them may take.
ENGINE_TOOL_NAMES = frozenset({"handoff", "finish"})


class EntryPoint(Protocol):
    """An entry point as `importlib.metadata` has one."""

    @property
    def name(self) -> str:
        """Its name: a registered tool's ``name``."""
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
) -> dict[str, Toolset]:
    """Every tool ``flow`` defines, by id, ready to call.

    ``folder`` is where module tools are imported from (an export's folder);
    without one they are refused. Raises `FlowError` listing every tool that
    cannot be made.
    """
    problems: list[Problem] = []
    made: dict[str, Toolset] = {}
    registry = _Registry(entry_points)
    for tid, tool in flow.tools.items():
        at = f"/tools/{tid}"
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


def _load(tool: Tool, at: str, folder: Path | None, registry: _Registry) -> object:
    """What ``tool`` names, imported; a `Problem` when it cannot be."""
    if isinstance(tool, RegisteredTool):
        found = registry.get(tool.name)
        if found is None:
            return Problem(f"{at}/name", _not_registered(tool.name))
        return found.load()
    if isinstance(tool, ModuleTool):
        if folder is None:
            return Problem(f"{at}/ref", "a module tool needs the flow's folder to import from")
        module_name, _, attribute = tool.ref.partition(":")
        return cast("object", getattr(_module(folder, module_name), attribute))
    return Problem(at, "MCP tools are not supported yet")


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
    "resolve",
]
