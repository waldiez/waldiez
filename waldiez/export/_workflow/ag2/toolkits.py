# SPDX-License-Identifier: Apache-2.0
"""An MCP server's tools, as AG2 offers them to a model.

They are listed once, when an agent's model is first asked. In a run of the flow the
server is connected to once (`workflow.servers`); AG2's own ``MCPToolkit`` connects for
each call, so a server started by a command would keep nothing between them.
"""

from collections.abc import Iterable
from contextlib import AsyncExitStack, ExitStack
from functools import partial
from typing import TYPE_CHECKING, cast

from ag2 import Context
from ag2.events import ToolCallEvent, ToolErrorEvent, ToolResultEvent
from ag2.middleware import BaseMiddleware
from ag2.middleware.base import ToolExecution, ToolResultType
from ag2.stream import EventHandler
from ag2.tools import Toolkit
from ag2.tools.final.function_tool import FunctionDefinition, FunctionToolSchema
from ag2.tools.schemas import ToolSchema
from ag2.tools.tool import Tool
from typing_extensions import override

from waldiez.export._workflow.ag2.speaking import noted
from waldiez.export._workflow.servers import Server, offered_name, returned
from waldiez.export._workflow.templates import as_text

if TYPE_CHECKING:
    from mcp.types import Tool as Listed

    from waldiez.export._workflow.parts import JsonObject


class MissingToolError(LookupError):
    """A tool the flow takes from a server, which the server does not have."""

    def __init__(self, server: str, name: str) -> None:
        """The error for the tool ``name``."""
        super().__init__(f"the MCP server {server} has no tool {name!r}")


class ServerTool(Tool):
    """One of a server's tools."""

    def __init__(self, server: Server, listed: "Listed") -> None:
        """The tool ``listed``, of ``server``."""
        super().__init__()
        self.name: str = offered_name(listed.name)
        self.listed: str = listed.name
        self.server: Server = server
        about = listed.description
        self.schema: FunctionToolSchema = FunctionToolSchema(
            function=FunctionDefinition(
                name=self.name,
                description=listed.name if about is None else about,
                parameters=dict(listed.input_schema),
            )
        )

    @override
    async def schemas(self, context: Context) -> list[FunctionToolSchema]:
        """What a model is told of it."""
        return [self.schema]

    @override
    def register(
        self,
        stack: ExitStack | AsyncExitStack,
        context: Context,
        *,
        middleware: Iterable[BaseMiddleware] = (),
    ) -> None:
        """Answer each call of it on the agent's stream."""
        run: ToolExecution = partial(noted(self.server.tool), self.call)
        for each in middleware:
            run = partial(each.on_tool_execution, run)

        async def execute(event: ToolCallEvent, context: Context) -> None:
            if event.name == self.name:
                await context.send(await run(event, context))

        calls = context.stream.where(ToolCallEvent)
        _ = stack.enter_context(calls.sub_scope(EventHandler(execute)))

    async def call(self, event: ToolCallEvent, _context: Context) -> ToolResultType:
        """What it returns, or what went wrong: the model's to read."""
        try:
            async with self.server.connected() as client:
                given = cast("JsonObject", event.serialized_arguments)
                text = as_text(returned(await client.call_tool(self.listed, given)))
        except Exception as problem:  # noqa: BLE001  # whatever went wrong is the model's to read
            return ToolErrorEvent.from_call(event, problem)
        return ToolResultEvent.from_call(event, text)


class ServerTools(Toolkit):
    """The tools of a server, listed when a model is first told of them."""

    def __init__(self, server: Server) -> None:
        """Those of ``server`` that the flow takes."""
        super().__init__(name=f"{server.tool}_toolkit")
        self.server: Server = server

    @override
    async def schemas(self, context: Context) -> Iterable[ToolSchema]:
        """What a model is told of them."""
        if self._tools == {}:
            self._tools: dict[str, Tool] = await self._list()
        return await super().schemas(context)

    async def _list(self) -> dict[str, Tool]:
        async with self.server.connected() as client:
            listed = {each.name: each for each in (await client.list_tools()).tools}
        found: dict[str, Tool] = {}
        for name in listed if self.server.include is None else self.server.include:
            if name not in listed:
                raise MissingToolError(self.server.tool, name)
            each = ServerTool(self.server, listed[name])
            found[each.name] = each
        return found


def toolkit(server: Server) -> Toolkit:
    """The tools of ``server``, for a model."""
    return ServerTools(server)


__all__ = ["MissingToolError", "ServerTool", "ServerTools", "toolkit"]
