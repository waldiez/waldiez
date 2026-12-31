# SPDX-License-Identifier: Apache-2.0
"""The tools an AG2 agent is offered: the flow's own, and its handoff and finish.

Each is an AG2 `Tool` that answers its calls on the agent's stream, as AG2's own
function tools do, but from a spec given as JSON rather than a Python function:

- `FlowTool`: one function of a flow's toolset (`waldiez.engine.tools.Toolset`),
  called with the model's arguments. A `ToolError` is said back to the model as
  the native engine says it; anything else stops the run.
- `RoutingTool`: the handoff tool and the finish tool the native engine offers
  (`waldiez.engine.native.runtime.routing_tools`). A call that may be acted on
  ends the turn there, with what the speaker said alongside it (its `Voice`),
  and carries the handoff or the finish in the result's metadata, which the
  engine's adapter puts on the turn's packet as AG2's own routing
  (`waldiez.engine.ag2.adapter`). One that may not is said back to the model.
"""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping, Sequence
from contextlib import AsyncExitStack, ExitStack
from dataclasses import dataclass
from typing import Self, cast

from ag2.annotations import Context
from ag2.events import TextInput, ToolCallEvent, ToolErrorEvent, ToolResultEvent
from ag2.events.conditions import Condition
from ag2.events.tool_events import ToolResult
from ag2.middleware import BaseMiddleware
from ag2.stream import EventHandler
from ag2.tools.final.function_tool import FunctionDefinition, FunctionToolSchema
from ag2.tools.tool import Tool
from pydantic import JsonValue
from typing_extensions import override

from waldiez.engine.tools import FINISH_TOOL, ToolError, Toolset, ToolSpec
from waldiez.flow.templates import as_text

#: Where a routing tool's result says what it decided (`routed`).
ROUTED = "waldiez"


@dataclass
class Voice:
    """What a speaker said in its latest reply: what a handoff or finish turn says."""

    said: str = ""


class _CallOf(Condition):
    """A call of the tool ``name``, among the events on an agent's stream."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self.name: str = name

    @override
    def __call__(self, event: object) -> bool:
        return isinstance(event, ToolCallEvent) and event.name == self.name


class _SpecTool(Tool, ABC):
    """A tool offered as its JSON spec, answering its calls on the agent's stream."""

    def __init__(self, spec: ToolSpec) -> None:
        super().__init__()
        self.name: str = str(spec["name"])
        parameters = cast("dict[str, object]", spec.get("parameters", {}))
        self.schema: FunctionToolSchema = FunctionToolSchema(
            function=FunctionDefinition(
                name=self.name,
                description=str(spec.get("description", "")),
                parameters=dict(parameters),
            )
        )

    def __deepcopy__(self, memo: dict[int, object]) -> Self:
        """Itself: AG2 copies a tool it is given, and this one's references are to share.

        A routing tool tells the turn what its speaker said (`Voice`), a flow's
        tool calls its toolset (an MCP server's session, too): copies would not.
        """
        _ = memo
        return self

    @override
    async def schemas(self, context: Context) -> list[FunctionToolSchema]:
        """What the model is told of it."""
        return [self.schema]

    @override
    def register(
        self,
        stack: ExitStack | AsyncExitStack,
        context: Context,
        *,
        middleware: Iterable[BaseMiddleware] = (),  # AG2's signature: the engine adds none
    ) -> None:
        """Answer each call of it on the agent's stream."""

        async def execute(event: ToolCallEvent, context: Context) -> None:
            await context.send(await self.answer(event))

        calls = context.stream.where(_CallOf(self.name))
        _ = stack.enter_context(calls.sub_scope(EventHandler(execute)))

    @abstractmethod
    async def answer(self, call: ToolCallEvent) -> ToolResultEvent:
        """The result of ``call``."""


class FlowTool(_SpecTool):
    """One function of the flow's toolset ``tid``."""

    def __init__(self, spec: ToolSpec, toolset: Toolset, one_at_a_time: asyncio.Lock) -> None:
        """The function ``spec`` names, called on ``toolset`` while it holds ``one_at_a_time``."""
        super().__init__(spec)
        self.toolset: Toolset = toolset
        self.one_at_a_time: asyncio.Lock = one_at_a_time

    @override
    async def answer(self, call: ToolCallEvent) -> ToolResultEvent:
        """What the function returned, as text; what went wrong, said to the model."""
        try:
            async with self.one_at_a_time:
                value = await self.toolset.call(self.name, call.serialized_arguments)
        except ToolError as problem:
            return ToolErrorEvent.from_call(call, problem)
        return ToolResultEvent.from_call(call, as_text(value))


class RoutingTool(_SpecTool):
    """The handoff tool, to one of ``handoffs``, or the finish tool."""

    def __init__(self, spec: ToolSpec, handoffs: Sequence[str], voice: Voice) -> None:
        """The tool ``spec`` names; what a call ends the turn with is ``voice``'s."""
        super().__init__(spec)
        self.handoffs: tuple[str, ...] = tuple(handoffs)
        self.voice: Voice = voice

    @override
    async def answer(self, call: ToolCallEvent) -> ToolResultEvent:
        """The turn ended with its handoff or finish; or why it cannot be, said to the model."""
        if self.name == FINISH_TOOL:
            return self._routed(call, {"finish": True})
        to = call.serialized_arguments.get("to")
        if isinstance(to, str) and to in self.handoffs:
            return self._routed(call, {"handoff": to})
        said = f"`to` must be one of: {', '.join(self.handoffs)}"
        return ToolErrorEvent.from_call(call, ToolError(said))

    def _routed(self, call: ToolCallEvent, routing: dict[str, JsonValue]) -> ToolResultEvent:
        result = ToolResult(TextInput(self.voice.said), final=True, metadata={ROUTED: routing})
        return ToolResultEvent.from_call(call, result)


def routed(metadata: Mapping[str, object]) -> dict[str, JsonValue] | None:
    """The handoff or finish a turn's reply carries (`RoutingTool`), if any."""
    found = metadata.get(ROUTED)
    return cast("dict[str, JsonValue]", found) if isinstance(found, dict) else None


def flow_tools(toolset: Toolset, one_at_a_time: asyncio.Lock) -> list[Tool]:
    """Every function of ``toolset``, as tools called one after the other."""
    return [FlowTool(spec, toolset, one_at_a_time) for spec in toolset.specs]


__all__ = [
    "ROUTED",
    "FlowTool",
    "RoutingTool",
    "Voice",
    "flow_tools",
    "routed",
]
