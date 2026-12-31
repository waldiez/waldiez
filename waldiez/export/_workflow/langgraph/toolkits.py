# SPDX-License-Identifier: Apache-2.0
"""An MCP server's tools, for a LangChain agent.

They are listed once, when an agent's model is first asked. In a run of the flow the
server is connected to once (`workflow.servers`); elsewhere, for each call.
"""

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from typing import TYPE_CHECKING, TypeVar, cast

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain.agents.middleware.types import AgentState, ToolCallRequest
from langchain_core.messages import ToolCall, ToolMessage
from langchain_core.tools import BaseTool, StructuredTool
from langgraph.types import Command
from typing_extensions import override

from waldiez.export._workflow.langgraph.speaking import OF, TURN
from waldiez.export._workflow.servers import Server, offered_name, returned
from waldiez.export._workflow.templates import as_text

if TYPE_CHECKING:
    from waldiez.export._workflow.parts import JsonObject


T = TypeVar("T")


class MissingToolError(LookupError):
    """A tool the flow takes from a server, which the server does not have."""

    def __init__(self, server: str, name: str) -> None:
        """The error for the tool ``name``."""
        super().__init__(f"the MCP server {server} has no tool {name!r}")


class Toolkit(AgentMiddleware[AgentState[object], None, object]):
    """Offers an agent's model the tools of ``server``, and calls them."""

    def __init__(self, server: Server) -> None:
        """For one agent, or several."""
        super().__init__()
        self.server: Server = server
        self._listed: dict[str, BaseTool] = {}
        #: The server's name for each, by the one it is offered under.
        self._names: dict[str, str] = {}

    @property
    @override
    def name(self) -> str:
        return f"{self.server.tool}_toolkit"

    @override
    def wrap_model_call(
        self,
        request: ModelRequest[None],
        handler: Callable[[ModelRequest[None]], ModelResponse[object]],
    ) -> ModelResponse[object]:
        """The model's reply, as below: with ``invoke``, which is not async."""
        if self._listed == {}:
            self._listed = _now(self._list())
        return handler(request.override(tools=[*request.tools, *self._listed.values()]))

    @override
    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[object]],
    ) -> ToolMessage | Command[object]:
        """What the tool returns, as below."""
        if request.tool_call["name"] not in self._listed:
            return handler(request)
        return _now(self._answer(request.tool_call))

    @override
    async def awrap_model_call(
        self,
        request: ModelRequest[None],
        handler: Callable[[ModelRequest[None]], Awaitable[ModelResponse[object]]],
    ) -> ModelResponse[object]:
        """The model's reply, the server's tools among those it may call."""
        if self._listed == {}:
            self._listed = await self._list()
        return await handler(request.override(tools=[*request.tools, *self._listed.values()]))

    @override
    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[object]]],
    ) -> ToolMessage | Command[object]:
        """What one of the server's tools returns, or what went wrong: the model's to read."""
        if request.tool_call["name"] not in self._listed:
            return await handler(request)
        return await self._answer(request.tool_call)

    async def _answer(self, called: ToolCall) -> ToolMessage:
        """What the tool ``called`` returns, or what went wrong."""
        status = "success"
        turn = TURN.get()
        try:
            async with (
                nullcontext() if turn is None else turn.calling.turn_of(str(called["id"])),
                self.server.connected() as client,
            ):
                arguments = cast("JsonObject", called["args"])
                text = as_text(
                    returned(await client.call_tool(self._names[called["name"]], arguments))
                )
        except Exception as problem:  # noqa: BLE001  # whatever went wrong is the model's to read
            status, text = "error", f"{type(problem).__name__}: {problem}"
        return ToolMessage(text, tool_call_id=called["id"], name=called["name"], status=status)

    async def _list(self) -> dict[str, BaseTool]:
        """The server's tools the flow takes."""
        async with self.server.connected() as client:
            listed = {each.name: each for each in (await client.list_tools()).tools}
        found: dict[str, BaseTool] = {}
        for name in listed if self.server.include is None else self.server.include:
            if name not in listed:
                raise MissingToolError(self.server.tool, name)
            about = listed[name].description
            offered = offered_name(name)
            self._names[offered] = name
            found[offered] = StructuredTool(
                name=offered,
                description=name if about is None else about,
                args_schema=dict(listed[name].input_schema),
                metadata={OF: self.server.tool},
            )
        return found


def _now(answer: Coroutine[object, object, T]) -> T:
    """``answer``, waited for: in a thread, as this one may be running a loop of its own."""
    with ThreadPoolExecutor(1) as pool:
        return pool.submit(asyncio.run, answer).result()


__all__ = ["MissingToolError", "Toolkit"]
