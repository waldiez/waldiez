# SPDX-License-Identifier: Apache-2.0
"""An AG2 ``Agent`` taking turns in a flow (`Speaker`).

The agent is AG2's own, and stays so: what a run adds to its turns (`InTurn`, an AG2
middleware) is added for that run.
"""

import asyncio
import json
from collections.abc import Sequence
from contextvars import ContextVar
from copy import copy
from dataclasses import dataclass, field
from typing import cast

from ag2 import Agent, Context
from ag2.config import ModelConfig
from ag2.events import (
    BaseEvent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextInput,
    ToolCallEvent,
    ToolCallsEvent,
    ToolErrorEvent,
    ToolResultsEvent,
)
from ag2.events.tool_events import ToolResult
from ag2.middleware import BaseMiddleware
from ag2.middleware.base import AgentTurn, LLMCall, ToolExecution, ToolMiddleware, ToolResultType
from typing_extensions import override

from waldiez.export._workflow.ag2.graph import EMPTY
from waldiez.export._workflow.parts import JsonObject, ModelSpeaker, TurnFailedError
from waldiez.export._workflow.replies import (
    MAX_TOOL_ROUNDS,
    NO_REPLY,
    REPLY_RETRIES,
    again,
    in_json,
    mismatch,
    read_reply,
)
from waldiez.export._workflow.templates import Names, as_text, render


@dataclass(frozen=True)
class Speaker(ModelSpeaker[ModelConfig]):
    """An AG2 ``Agent`` taking turns: any one, with what it may do in the flow's conversations.

    Each of its prompts is a template, filled in at each of its turns.
    """

    agent: Agent

    @property
    @override
    def known_as(self) -> str:
        return self.agent.name

    @property
    @override
    def prompts(self) -> list[str]:
        return [*self.agent.system_prompt]

    @property
    @override
    def model(self) -> ModelConfig:
        return cast("ModelConfig", self.agent.config)


# ── a turn ────────────────────────────────────────────────────────────────────


@dataclass
class Turn:
    """The turn being taken: what its templates see, and what it has done so far."""

    names: Names
    #: Who it may be handed off to, and whether it may end the conversation.
    handoffs: tuple[str, ...] = ()
    finish: bool = False
    #: What the model said in its latest reply: what a turn that hands off says.
    said: str = ""
    #: What the model was told of its replies that did not match: each after so many events.
    corrections: list[tuple[int, list[BaseEvent]]] = field(
        default_factory=list[tuple[int, list[BaseEvent]]]
    )
    #: The tools it called, by the flow's names for them.
    called: list[str] = field(default_factory=list[str])
    #: Held by the tool being called: AG2 calls those of one reply all at once.
    one_at_a_time: asyncio.Lock = field(default_factory=asyncio.Lock)

    def until_exit(self, calls: Sequence[ToolCallEvent]) -> tuple[list[ToolCallEvent], bool]:
        """``calls`` to the first that ends the turn, and whether one does: none is made after."""
        for n, call in enumerate(calls, 1):
            handed = call.name == "handoff" and call.serialized_arguments.get("to") in self.handoffs
            if handed or (call.name == "finish" and self.finish):
                return [*calls[:n]], True
        return [*calls], False


#: The turn being taken, for what AG2 calls during it (a prompt, a tool, a middleware).
TURN: ContextVar[Turn] = ContextVar("turn")


def noted(tool: str) -> ToolMiddleware:
    """A toolkit's middleware noting its tools' calls as the flow's one tool ``tool``.

    Outside a run there is nothing to note it for.
    """

    async def note(
        call_next: ToolExecution, event: ToolCallEvent, context: Context
    ) -> ToolResultType:
        turn = TURN.get(None)
        if turn is not None:
            turn.called.append(tool)
        return await call_next(event, context)

    return note


class InTurn(BaseMiddleware):
    """What a run adds to an agent's turn: its prompt filled in, its replies held to a few rules.

    The rules: so many rounds of tools, and an object matching the agent's
    ``response_schema`` when it has one.
    """

    def __init__(self, event: BaseEvent, context: Context, *, agent: Agent) -> None:
        """For one turn of ``agent``."""
        super().__init__(event, context)
        self.agent: Agent = agent

    @override
    async def on_turn(
        self, call_next: AgentTurn, event: BaseEvent, context: Context
    ) -> ModelResponse:
        """The turn, on the agent's prompt as the conversation stands."""
        names = TURN.get().names
        own = self.agent.system_prompt
        prompt = [as_text(render(p, names)) if p in own else p for p in context.prompt]
        schema = reply_schema(self.agent)
        if schema is not None:
            prompt.append(in_json(schema))
        context.prompt[:] = prompt
        return await call_next(event, context)

    @override
    async def on_tool_execution(
        self, call_next: ToolExecution, event: ToolCallEvent, context: Context
    ) -> ToolResultType:
        """A call of one of the agent's own tools, noted for `workflow.graph.Called`.

        Those of one reply are called one after the other, in its order.
        """
        turn = TURN.get()
        async with turn.one_at_a_time:
            if any(own.name == event.name for own in self.agent.tools):
                turn.called.append(event.name)
            result = await call_next(event, context)
            if isinstance(result, ToolErrorEvent):  # AG2 tells the model all of its traceback
                result.result = ToolResult(f"{type(result.error).__name__}: {result.error}")
            return result

    @override
    async def on_llm_call(
        self, call_next: LLMCall, events: Sequence[BaseEvent], context: Context
    ) -> ModelResponse:
        """The model's reply, asked for again while it does not match the schema."""
        told = TURN.get().corrections
        schema = reply_schema(self.agent)
        while True:
            response = await call_next(_corrected(events, told), context)
            since = told[-1][0] if told != [] else 0
            rounds = sum(isinstance(e, ToolResultsEvent) for e in events[since:])
            text = "" if response.content is None else response.content
            TURN.get().said = text
            if len(response.tool_calls) > 0:
                calls, leaves = TURN.get().until_exit(
                    [_readable(call) for call in response.tool_calls.calls]
                )
                if rounds + 1 >= MAX_TOOL_ROUNDS and not leaves:
                    raise TurnFailedError.still_calling(self.agent.name, MAX_TOOL_ROUNDS)
                response.tool_calls = ToolCallsEvent(calls)
                return response
            if schema is None:
                return _saying(text, response)
            value, problems = read_reply(schema, text)
            if problems == []:
                return _saying(json.dumps(value, ensure_ascii=False), response)
            if len(told) == REPLY_RETRIES:
                raise mismatch(self.agent.name, problems)
            said = _saying(text if text.strip() != "" else NO_REPLY, response)
            told.append((len(events), [said, ModelRequest([TextInput(again(problems))])]))


def _corrected(
    events: Sequence[BaseEvent], told: Sequence[tuple[int, list[BaseEvent]]]
) -> list[BaseEvent]:
    """The turn's ``events``, each correction the model was ``told`` where it was made."""
    whole: list[BaseEvent] = []
    since = 0
    for until, correction in told:
        whole += [*events[since:until], *correction]
        since = until
    return [*whole, *events[since:]]


def reply_schema(agent: Agent) -> JsonObject | None:
    """The JSON Schema ``agent``'s replies match, from its ``response_schema``."""
    wanted = agent.response_schema
    return None if wanted is None else cast("JsonObject | None", wanted.json_schema)


def _readable(call: ToolCallEvent) -> ToolCallEvent:
    """``call``, or one like it with no arguments when its own are no JSON object.

    As wactorz reads them: the tool says what is missing, and the model may call it again.
    """
    try:
        read = cast("object", call.serialized_arguments)
    except ValueError:
        read = None
    if isinstance(read, dict):
        return call
    without = copy(call)
    without.arguments = "{}"
    without.serialized_arguments = {}
    return without


def _saying(text: str, response: ModelResponse) -> ModelResponse:
    """``response`` saying only ``text``, with no tool calls."""
    if text == response.content and text != "" and len(response.tool_calls) == 0:
        return response
    return ModelResponse(ModelMessage(text if text != "" else EMPTY), usage=response.usage)


__all__ = ["TURN", "InTurn", "Speaker", "Turn", "noted", "reply_schema"]
