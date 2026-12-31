# SPDX-License-Identifier: Apache-2.0
"""The variables a flow's tools read their keys from.

A registered or module tool says which with `needs`::

    from waldiez.tools import needs

    @needs("TAVILY_API_KEY")
    def web_search(query: str) -> str: ...

Each argument is one variable to set; a tuple is a choice of them
(``@needs(("GEMINI_API_KEY", "GOOGLE_API_KEY"))``). The decorator only marks the
function, which works the same without waldiez. An MCP server the deployment
names says it in its entry (`waldiez.tools.servers`), and one a flow starts by
``command`` in its ``env``. One reached by ``url`` takes no key from a flow.

Knowing a registered tool's needs means importing it, as `resolve` does, and
from the same allowed packages only.
"""

import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TypeVar, cast

from wactorz import installed

from waldiez.flow.errors import FlowError, Problem
from waldiez.flow.model import Flow, McpTool
from waldiez.flow.needs import Need

from .load import EntryPoints, _Deployment, _load, _Modules, _Registry, unnamed_server  # pyright: ignore[reportPrivateUsage]
from .servers import Server, ServerFileError

#: The attribute `needs` sets: a tuple of tuples of variable names.
ATTRIBUTE = "__waldiez_needs__"
_VARIABLE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

F = TypeVar("F", bound=Callable[..., object])


def needs(*variables: str | tuple[str, ...]) -> Callable[[F], F]:
    """Mark a tool as reading each of ``variables`` (a tuple: any one of them)."""
    declared = tuple(_choice(v) for v in variables)

    def mark(function: F) -> F:
        setattr(function, ATTRIBUTE, declared)
        return function

    return mark


def _choice(value: str | tuple[str, ...]) -> tuple[str, ...]:
    choice = (value,) if isinstance(value, str) else value
    bad = [v for v in choice if _VARIABLE.fullmatch(v) is None]
    if choice == () or bad != []:
        msg = f"needs: {value!r} is not an environment variable name, or a tuple of them"
        raise ValueError(msg)
    return choice


def declared(function: object) -> tuple[tuple[str, ...], ...]:
    """What ``function`` says it needs; ValueError when what it says is not that."""
    value: object = getattr(function, ATTRIBUTE, ())
    if not isinstance(value, tuple):
        msg = f"{ATTRIBUTE} is a {type(value).__name__}, not a tuple"
        raise ValueError(msg)  # noqa: TRY004  # a bad declaration, reported as one
    return tuple(_choice(_entry(v)) for v in cast("tuple[object, ...]", value))


def _entry(value: object) -> str | tuple[str, ...]:
    """One entry of a declaration, as `needs` writes them."""
    if isinstance(value, str):
        return value
    if isinstance(value, tuple) and all(
        isinstance(v, str) for v in cast("tuple[object, ...]", value)
    ):
        return cast("tuple[str, ...]", value)
    msg = f"{value!r} is not an environment variable name, or a tuple of them"
    raise ValueError(msg)


def tool_needs(
    flow: Flow,
    *,
    folder: Path | None = None,
    entry_points: EntryPoints = installed.entry_points,
    named: Mapping[str, Server] | None = None,
) -> list[Need]:
    """The variables ``flow``'s tools need, as `resolve` takes ``folder`` and the rest.

    Raises `FlowError` naming every tool whose needs cannot be told: one that
    cannot be found or loaded, or that declares them wrong.
    """
    found: list[Need] = []
    problems: list[Problem] = []
    registry = _Registry(entry_points)
    deployment = _Deployment(named)
    modules = None if folder is None else _Modules(folder)
    for tid, tool in flow.tools.items():
        at = f"/tools/{tid}"
        if isinstance(tool, McpTool):
            got = _mcp(at, tool, deployment)
        else:
            try:
                function = _load(tool, at, modules, registry)
                got = function if isinstance(function, Problem) else _function(at, function)
            except (Exception, SystemExit) as problem:  # noqa: BLE001  # importing runs its code
                got = Problem(at, f"cannot be loaded: {type(problem).__name__}: {problem}")
        if isinstance(got, Problem):
            problems.append(got)
        else:
            found += got
    if problems != []:
        raise FlowError(problems, "what some of this flow's tools need cannot be told")
    return found


def _function(at: str, function: object) -> list[Need] | Problem:
    try:
        return [Need(at, choice) for choice in dict.fromkeys(declared(function))]
    except ValueError as problem:
        return Problem(at, f"declares its needs wrong: {problem}")


def _mcp(at: str, tool: McpTool, deployment: _Deployment) -> list[Need] | Problem:
    if tool.server is not None:
        try:
            server = deployment.get(tool.server)
        except ServerFileError as problem:
            return Problem(f"{at}/server", str(problem))
        if server is None:
            return Problem(f"{at}/server", unnamed_server(tool.server))
        return [Need(f"{at}/server", (v,)) for v in dict.fromkeys(server.secrets)]
    return [Need(f"{at}/env", (v,)) for v in dict.fromkeys(tool.env)]


__all__ = ["ATTRIBUTE", "declared", "needs", "tool_needs"]
