# SPDX-License-Identifier: Apache-2.0
"""A LangChain agent taking turns in a flow (`Speaker`).

The agent is LangChain's own (``create_agent``), and works with no flow. What a run adds
to its turns is added by `InTurn`, a middleware it has, which does nothing otherwise.
"""

import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Protocol, cast

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain.agents.middleware.types import AgentState, ToolCallRequest
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    InvalidToolCall,
    SystemMessage,
    ToolCall,
    ToolMessage,
)
from langchain_core.tools import BaseTool, StructuredTool
from langgraph.errors import GraphBubbleUp
from langgraph.types import Command
from pydantic import JsonValue, TypeAdapter
from typing_extensions import override

from waldiez.export._workflow.langgraph.in_order import InOrder
from waldiez.export._workflow.parts import Chooser, JsonObject, TurnFailedError
from waldiez.export._workflow.replies import (
    MAX_TOOL_ROUNDS,
    NO_REPLY,
    REPLY_RETRIES,
    again,
    in_json,
    mismatch,
    read_reply,
    schema_problems,
)
from waldiez.export._workflow.routing import Exit, Taken
from waldiez.export._workflow.templates import Names, as_text, render

#: Where a tool says which of the flow's it is, when that is not its name.
OF = "flow_tool"


class Agent(Protocol):
    """What takes turns: an agent as LangChain makes one, or any graph on ``messages``."""

    name: str

    async def ainvoke(self, given: Mapping[str, object], /) -> Mapping[str, object]:
        """Its state after a run on what it is ``given``, the last of its ``messages`` the reply."""
        ...


class NoInTurnError(TypeError):
    """An agent that cannot do what the flow has it do."""

    def __init__(self, who: str) -> None:
        """The error, with what to do about it."""
        super().__init__(
            f"{who} hands off, ends a conversation or picks a speaker, which its agent takes"
            " `InTurn` for: make it with create_agent(..., middleware=[InTurn()])"
        )


@dataclass
class Turn:
    """The turn being taken: what its templates see, and what it has come to."""

    who: str
    names: Names
    #: How many messages the agent was given.
    given: int
    exits: Mapping[str, Exit] = field(default_factory=dict[str, Exit])
    #: What it is asked besides its prompt, to pick a speaker: it calls no tool then.
    asked: str | None = None
    #: The tools its latest reply calls.
    calling: InOrder = field(default_factory=InOrder)
    #: What it came to, once `InTurn` has seen the reply that ends it.
    taken: Taken | None = None


#: The turn being taken, for the `InTurn` of its agent.
TURN: ContextVar[Turn | None] = ContextVar("turn", default=None)


@dataclass(frozen=True)
class Speaker(Chooser):
    """An agent taking turns: any one, with what it may do in the flow's conversations.

    With `InTurn` among its middleware its prompt is a template, filled in at each of its
    turns, and it can hand off, end a conversation and pick a speaker.
    """

    agent: Agent
    #: What others read it as; by default, the agent's own name.
    name: str | None = None

    @property
    @override
    def known_as(self) -> str:
        return self.agent.name if self.name is None else self.name

    async def speak(
        self,
        messages: Sequence[Mapping[str, object]],
        names: Names,
        exits: Sequence[Exit] = (),
        asked: str | None = None,
    ) -> Taken:
        """Its turn after ``messages``, its templates seeing ``names``.

        It may end it by one of ``exits``; ``asked`` is to pick a speaker instead.
        """
        turn = Turn(self.known_as, names, len(messages), {e.name: e for e in exits}, asked)
        token = TURN.set(turn)
        try:
            state = await self.agent.ainvoke({"messages": [*messages]})
        finally:
            TURN.reset(token)
        if turn.taken is not None:
            return turn.taken
        if len(exits) > 0 or asked is not None:
            raise NoInTurnError(self.known_as)
        return Taken(cast("Sequence[AnyMessage]", state["messages"])[-1].text)


class InTurn(AgentMiddleware[AgentState[object], None, object]):
    """What a run adds to an agent's turn, and nothing to what it does with no flow.

    Its prompt is filled in, it is offered the tools it hands off with, and its replies
    are held to a few rules: so many rounds of tools, and an object matching its
    ``response_format`` when it has one. It goes last of an agent's middleware, where
    it sees the tools the others offer.
    """

    @override
    def wrap_model_call(
        self,
        request: ModelRequest[None],
        handler: Callable[[ModelRequest[None]], ModelResponse[object]],
    ) -> ModelResponse[object]:
        """The model's reply: with ``invoke`` there is no flow, whose runs are async."""
        return handler(request)

    @override
    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[object]],
    ) -> ToolMessage | Command[object]:
        """What the tool returns, as above."""
        return handler(request)

    @override
    async def awrap_model_call(
        self,
        request: ModelRequest[None],
        handler: Callable[[ModelRequest[None]], Awaitable[ModelResponse[object]]],
    ) -> ModelResponse[object]:
        """The model's reply, as a turn of the flow."""
        turn = TURN.get()
        return await handler(request) if turn is None else await _Reply(turn, request).get(handler)

    @override
    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[object]]],
    ) -> ToolMessage | Command[object]:
        """What the tool returns, or what went wrong: the model's to read."""
        turn = TURN.get()
        if turn is None:
            return await handler(request)
        called = request.tool_call
        async with turn.calling.turn_of(str(called["id"])):
            if called["name"] in turn.exits:
                wrong = schema_problems(turn.exits[called["name"]].parameters, called["args"])
                return _failed(called, "; ".join(wrong))
            token = TURN.set(None)  # a tool may ask an agent of its own
            try:
                return await handler(request)
            except GraphBubbleUp:  # LangGraph's own, such as a person being asked
                raise
            except Exception as problem:  # noqa: BLE001  # whatever went wrong is the model's to read
                return _failed(called, f"{type(problem).__name__}: {problem}")
            finally:
                TURN.reset(token)


def _failed(called: ToolCall, why: str) -> ToolMessage:
    return ToolMessage(why, tool_call_id=called["id"], name=called["name"], status="error")


class _Reply:
    """One reply of a turn's model. What came before it in the turn is read from the messages.

    So a turn taken up again, after a tool that asked a person, goes on as it was.
    """

    def __init__(self, turn: Turn, request: ModelRequest[None]) -> None:
        self._turn: Turn = turn
        self._schema: JsonObject | None = (
            None if turn.asked is not None else _schema(request.response_format)
        )
        prompt = request.system_prompt
        told: list[str] = []
        if prompt is not None:
            told.append(as_text(render(prompt, turn.names)))
        if turn.asked is not None:
            told.append(turn.asked)
        if self._schema is not None:
            told.append(in_json(self._schema))
        offered = cast("list[BaseTool]", request.tools if turn.asked is None else [])
        self._tools: dict[str, str] = {tool.name: _flows(tool) for tool in offered}
        self._request: ModelRequest[None] = request.override(
            system_message=None if told == [] else SystemMessage("\n\n".join(told)),
            tools=[*(_offered(each) for each in turn.exits.values()), *offered],
            response_format=None,
        )

    async def get(
        self, handler: Callable[[ModelRequest[None]], Awaitable[ModelResponse[object]]]
    ) -> ModelResponse[object]:
        """The reply: the turn's last, or one calling tools."""
        before = self._request.messages[self._turn.given :]
        left = self._left(before)
        if left is not None:  # the tools called before it have run
            last = [m for m in before if isinstance(m, AIMessage)][-1]
            return self._done(AIMessage(str(last.text)), before, left)
        extra: list[AnyMessage] = []
        while True:
            request = self._request.override(messages=[*self._request.messages, *extra])
            message = _readable(cast("AIMessage", (await handler(request)).result[-1]))
            said, text = [*before, *extra, message], str(message.text)
            calls, left = self._until_exit(message), self._left([message])
            to_run = len(calls) - (left is not None)
            if to_run > 0 and _rounds(said) < MAX_TOOL_ROUNDS:
                self._turn.calling.expect([str(call["id"]) for call in calls])
                return ModelResponse([*extra, _saying(message, text, calls)])
            if left is None and to_run > 0:
                raise TurnFailedError.still_calling(self._turn.who, MAX_TOOL_ROUNDS)
            if left is not None or self._schema is None:
                return self._done(_saying(message, text, []), said, left, extra)
            value, problems = read_reply(self._schema, text)
            if problems == []:
                text = json.dumps(value, ensure_ascii=False)
                return self._done(_saying(message, text, []), said, None, extra, value)
            if sum(isinstance(m, HumanMessage) for m in said) == REPLY_RETRIES:
                raise mismatch(self._turn.who, problems)
            shown = text if text.strip() != "" else NO_REPLY
            extra += [_saying(message, shown, []), HumanMessage(again(problems))]

    def _done(
        self,
        message: AIMessage,
        said: Sequence[AnyMessage],
        left: tuple[str, JsonObject] | None,
        extra: Sequence[AnyMessage] = (),
        value: JsonValue = None,
    ) -> ModelResponse[object]:
        """The turn's last reply: what the turn came to is kept for the flow."""
        called = [c["name"] for m in said if isinstance(m, AIMessage) for c in m.tool_calls]
        tools = tuple(dict.fromkeys(self._tools[n] for n in called if n in self._tools))
        text = str(message.text)
        if left is not None:
            self._turn.taken = Taken.by_exit(text, tools, left)
        else:
            self._turn.taken = Taken(text if value is None else value, tools)
        return ModelResponse([*extra, message])

    def _left(self, said: Sequence[AnyMessage]) -> tuple[str, JsonObject] | None:
        """The first of the turn's exits taken in these messages, and its arguments."""
        calls = [c for m in said if isinstance(m, AIMessage) for c in m.tool_calls]
        return next((self._exit(call) for call in calls if self._exit(call) is not None), None)

    def _exit(self, call: ToolCall) -> tuple[str, JsonObject] | None:
        """The exit a call takes, when it is of one and its arguments fit."""
        name, arguments = call["name"], cast("JsonObject", call["args"])
        exits = self._turn.exits
        if name not in exits or schema_problems(exits[name].parameters, arguments) != []:
            return None
        return name, arguments

    def _until_exit(self, message: AIMessage) -> list[ToolCall]:
        """The calls of a message, to the first that takes an exit: none after it is made."""
        calls: list[ToolCall] = []
        for call in message.tool_calls:
            calls.append(call)
            if self._exit(call) is not None:
                break
        return calls


def _rounds(said: Sequence[AnyMessage]) -> int:
    """How many replies called tools since the model was last told something."""
    rounds = 0
    for message in said:
        if isinstance(message, HumanMessage):
            rounds = 0
        elif isinstance(message, AIMessage) and len(message.tool_calls) > 0:
            rounds += 1
    return rounds


def _readable(message: AIMessage) -> AIMessage:
    """``message``, its calls whose arguments are no JSON object made with none.

    As wactorz reads them: the tool says what is missing, and the model may call it again.
    """
    if len(message.invalid_tool_calls) == 0:
        return message
    unread = message.invalid_tool_calls
    mended = [ToolCall(name=str(b["name"]), args={}, id=b["id"], type="tool_call") for b in unread]
    changed = {
        "tool_calls": [*message.tool_calls, *mended],
        "invalid_tool_calls": list[InvalidToolCall](),
        "additional_kwargs": dict[str, object](),
    }
    return message.model_copy(update=changed)


def _saying(message: AIMessage, text: str, calls: list[ToolCall]) -> AIMessage:
    """``message`` saying only ``text`` and making only these ``calls``."""
    if text == message.content and calls == message.tool_calls:
        return message
    none: dict[str, object] = {}
    changed = {"content": text, "tool_calls": calls, "additional_kwargs": none}
    return message.model_copy(update=changed)


def _schema(wanted: object) -> JsonObject | None:
    """The JSON Schema of an agent's ``response_format``."""
    schema = cast("object", getattr(wanted, "schema", wanted))
    if schema is None or isinstance(schema, dict):
        return cast("JsonObject | None", schema)
    return TypeAdapter(cast("type[object]", schema)).json_schema()


def _flows(tool: BaseTool) -> str:
    """The flow's name for a tool an agent is offered."""
    about = tool.metadata
    return tool.name if about is None else cast("str", about.get(OF, tool.name))


def _offered(each: Exit) -> BaseTool:
    """An exit as a model is told of it. It is never run: `InTurn` sees to its calls."""
    return StructuredTool(name=each.name, description=each.description, args_schema=each.parameters)


__all__ = ["OF", "TURN", "Agent", "InTurn", "NoInTurnError", "Speaker"]
