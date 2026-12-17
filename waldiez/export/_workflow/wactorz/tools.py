# SPDX-License-Identifier: Apache-2.0
"""What an agent may call: a function, or an MCP server's tools."""

import inspect
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, cast

from pydantic import JsonValue, TypeAdapter, ValidationError

from waldiez.export._workflow.parts import call
from waldiez.export._workflow.wactorz.models import Spec

if TYPE_CHECKING:
    from mcp import Client

    from waldiez.export._workflow.servers import Server


@dataclass(frozen=True)
class Tool:
    """A function a model may call, as it is told of it."""

    function: Callable[..., object]
    name: str
    description: str


def tool(
    function: Callable[..., object], *, name: str | None = None, description: str | None = None
) -> Tool:
    """``function`` as a tool; its own name, and the first lines of its docstring, by default."""
    called = cast("str", getattr(function, "__name__", "tool")) if name is None else name
    if description is None:
        doc = inspect.getdoc(function)
        first = "" if doc is None else doc.partition("\n\n")[0].replace("\n", " ").strip()
        description = called if first == "" else first
    return Tool(function, called, description)


@dataclass(frozen=True)
class Offered:
    """One of the tools a turn's model is offered."""

    #: The flow's name for the tool it is of.
    tool: str
    spec: Spec
    call: Callable[[Mapping[str, object]], Awaitable[JsonValue]]


@asynccontextmanager
async def offered(tools: "Sequence[Tool | Server]") -> AsyncGenerator[dict[str, Offered]]:
    """What a model is offered of ``tools``, by name; their servers connected meanwhile."""
    found: dict[str, Offered] = {}
    async with AsyncExitStack() as held:
        for each in tools:
            if isinstance(each, Tool):
                spec: Spec = {
                    "name": each.name,
                    "description": each.description,
                    "parameters": _arguments(each.function),
                }
                found[each.name] = Offered(each.name, spec, partial(call, each.function))
            else:
                client = await held.enter_async_context(each.connected())
                found |= await _of_server(each, client)
        yield found


def _arguments(function: Callable[..., object]) -> dict[str, object]:
    """The JSON Schema of the arguments ``function`` takes."""
    schema = cast("dict[str, object]", TypeAdapter(cast("type[object]", function)).json_schema())
    for argument in cast("dict[str, dict[str, object]]", schema.get("properties", {})).values():
        _ = argument.pop("title", None)
    return schema


class MissingToolError(LookupError):
    """A tool the flow takes from a server, which the server does not have."""

    def __init__(self, server: str, name: str) -> None:
        """The error for the tool ``name``."""
        super().__init__(f"the MCP server {server} has no tool {name!r}")


async def _of_server(server: "Server", client: "Client") -> dict[str, Offered]:
    """The tools a connected ``server`` has, those the flow takes."""
    from waldiez.export._workflow.servers import returned  # noqa: PLC0415  # there if one is used

    listed = {each.name: each for each in (await client.list_tools()).tools}
    found: dict[str, Offered] = {}
    for name in listed if server.include is None else server.include:
        if name not in listed:
            raise MissingToolError(server.tool, name)
        about = listed[name].description

        async def call_it(arguments: Mapping[str, object], name: str = name) -> JsonValue:
            return returned(await client.call_tool(name, dict(arguments)))

        spec: Spec = {
            "name": name,
            "description": name if about is None else about,
            "parameters": dict(listed[name].input_schema),
        }
        found[name] = Offered(server.tool, spec, call_it)
    return found


def failure(problem: Exception) -> str:
    """What a model is told of a call that failed."""
    if not isinstance(problem, ValidationError):
        return f"{type(problem).__name__}: {problem}"
    wrong = [
        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
        for error in problem.errors(include_url=False, include_input=False)
    ]
    return f"the arguments do not fit: {'; '.join(wrong)}"


__all__ = ["MissingToolError", "Offered", "Tool", "failure", "offered", "tool"]
