# SPDX-License-Identifier: Apache-2.0
"""What a flow is made of: who speaks (a model, a person, a function), and where.

- `Speaker`: an AG2 ``Agent``, with what it may do in a conversation: hand off, finish.
- `Person`: someone asked at the terminal.
- `Step`: a function called with templated arguments, no model.
- `Conversation`: them taking turns on an AG2 ``TransitionGraph``.
- `Flow`: its conversations one after the other, and what a run gives back.

The agent is AG2's own, and stays so: what a run adds to its turns (`InTurn`, an AG2
middleware) is added for that run.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from ag2 import Agent, Context
from ag2.config import ModelConfig
from ag2.events import (
    BaseEvent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextInput,
    ToolCallEvent,
    ToolResultsEvent,
)
from ag2.middleware import BaseMiddleware
from ag2.middleware.base import AgentTurn, LLMCall, ToolExecution, ToolMiddleware, ToolResultType
from ag2.network.transitions import TransitionGraph
from jsonschema import Draft202012Validator
from pydantic import JsonValue
from referencing import Registry
from typing_extensions import override

from .graph import EMPTY, Ids
from .templates import Names, as_text, render

if TYPE_CHECKING:
    from jsonschema.protocols import Validator

JsonObject = dict[str, JsonValue]

#: How many replies one turn may ask of its model when it calls tools.
MAX_TOOL_ROUNDS = 10
#: How many times a reply that does not match its schema is asked for again.
REPLY_RETRIES = 2
#: How many of its problems are named.
NAMED_PROBLEMS = 5
AS_JSON = (
    "Your reply is one JSON object and nothing else: no words around it and no code"
    " fence. It matches this JSON Schema:"
)
AGAIN = "That reply does not match the JSON Schema: {}. Reply again, with only the JSON object."


class TurnFailedError(Exception):
    """A turn that could not be taken: its conversation ends in failure, saying why."""

    @classmethod
    def no_answer(cls, who: str, timeout_s: float | None) -> "TurnFailedError":
        """A person who did not answer in time."""
        waited = "" if timeout_s is None else f" within {timeout_s:g}s"
        return cls(f"{who} did not answer{waited}")

    @classmethod
    def mismatch(cls, who: str, problems: list[str]) -> "TurnFailedError":
        """A reply that still does not match its schema."""
        more = len(problems) - NAMED_PROBLEMS
        rest = f" (and {more} more)" if more > 0 else ""
        named = "; ".join(problems[:NAMED_PROBLEMS])
        return cls(f"{who}'s reply does not match its response_schema: {named}{rest}")


# ── a turn ────────────────────────────────────────────────────────────────────


@dataclass
class Turn:
    """The turn being taken: what its templates see, and what it has done so far."""

    names: Names
    #: What the model said in its latest reply: what a turn that hands off says.
    said: str = ""
    #: The tools it called, by the flow's names for them.
    called: list[str] = field(default_factory=list[str])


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
            prompt.append(f"{AS_JSON}\n{json.dumps(schema, ensure_ascii=False)}")
        context.prompt[:] = prompt
        return await call_next(event, context)

    @override
    async def on_tool_execution(
        self, call_next: ToolExecution, event: ToolCallEvent, context: Context
    ) -> ToolResultType:
        """A call of one of the agent's own tools, noted for `workflow.graph.Called`."""
        if any(own.name == event.name for own in self.agent.tools):
            TURN.get().called.append(event.name)
        return await call_next(event, context)

    @override
    async def on_llm_call(
        self, call_next: LLMCall, events: Sequence[BaseEvent], context: Context
    ) -> ModelResponse:
        """The model's reply, asked for again while it does not match the schema."""
        rounds = sum(isinstance(e, ToolResultsEvent) for e in events)
        schema = reply_schema(self.agent)
        retries = 0
        while True:
            response = await call_next(events, context)
            text = "" if response.content is None else response.content
            TURN.get().said = text
            if len(response.tool_calls) > 0 and rounds + 1 < MAX_TOOL_ROUNDS:
                return response
            if schema is None:
                return _saying(text, response)
            value, problems = read_reply(schema, text)
            if problems == []:
                return _saying(json.dumps(value, ensure_ascii=False), response)
            if retries == REPLY_RETRIES:
                raise TurnFailedError.mismatch(self.agent.name, problems)
            retries += 1
            again = AGAIN.format("; ".join(problems[:NAMED_PROBLEMS]))
            said = _saying(text if text.strip() != "" else "(no reply)", response)
            events = [*events, said, ModelRequest([TextInput(again)])]


def reply_schema(agent: Agent) -> JsonObject | None:
    """The JSON Schema ``agent``'s replies match, from its ``response_schema``."""
    wanted = agent.response_schema
    return None if wanted is None else cast("JsonObject | None", wanted.json_schema)


def _saying(text: str, response: ModelResponse) -> ModelResponse:
    """``response`` saying only ``text``, with no tool calls."""
    if text == response.content and text != "" and len(response.tool_calls) == 0:
        return response
    return ModelResponse(ModelMessage(text if text != "" else EMPTY), usage=response.usage)


def schema_problems(schema: JsonObject, value: JsonValue) -> list[str]:
    """What is wrong with ``value`` by a JSON Schema (which fetches nothing), where it is."""
    found = [
        ("".join(f"/{part}" for part in error.absolute_path), error.message)
        for error in _validator(schema).iter_errors(value)
    ]
    return [f"at {at}: {why}" if at != "" else why for at, why in sorted(found)]


def _validator(schema: JsonObject) -> "Validator":
    return Draft202012Validator(schema, registry=Registry())


def read_reply(schema: JsonObject, text: str) -> tuple[JsonValue, list[str]]:
    """The object in a reply, and what is wrong with it: all of it, or amid other words."""
    start, end = text.find("{"), text.rfind("}")
    for part in (text.strip(), text[start : end + 1]):
        try:
            value = cast("JsonValue", json.loads(part, parse_constant=_not_json))
        except ValueError:
            continue
        return value, schema_problems(schema, value)
    return None, ["it is not JSON"]


def _not_json(constant: str) -> None:
    """Refuse what Python reads and JSON does not have."""
    raise ValueError(constant)


# ── who speaks ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Speaker:
    """An AG2 ``Agent`` taking turns: any one, with what it may do in the flow's conversations.

    Each of its prompts is a template, filled in at each of its turns.
    """

    agent: Agent
    #: What others are told of it.
    description: str | None = None
    #: The context key its turns go to.
    writes: str | None = None
    #: Who it may hand the turn to, in a conversation they are in.
    handoffs: tuple[str, ...] = ()
    #: Whether it may end a conversation.
    finish: bool = False

    @property
    def name(self) -> str:
        """The agent's."""
        return self.agent.name


@dataclass(frozen=True)
class Person:
    """Someone asked at each of their turns: one of ``options``, or in words when there are none."""

    name: str
    #: What they are asked, a template.
    prompt: str | None = None
    options: tuple[str, ...] = ()
    timeout_s: float | None = None
    description: str | None = None
    writes: str | None = None
    handoffs: tuple[str, ...] = ()
    finish: bool = False


@dataclass(frozen=True)
class Step:
    """A function called at each of its turns, with ``args`` rendered: its turn is the return."""

    name: str
    function: Callable[..., object]
    #: The flow's name for the function.
    tool: str
    args: JsonObject
    description: str | None = None
    writes: str | None = None


Participant = Speaker | Person | Step


# ── where ─────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Summary:
    """A conversation's result, written by a model once it has ended."""

    config: ModelConfig
    prompt: str = "Summarize the conversation above: what was decided, and what is left open."


@dataclass(frozen=True)
class Conversation:
    """Participants taking turns until something ends it."""

    #: In turn order.
    participants: dict[str, Participant]
    #: What opens it, a template.
    message: str
    #: Who speaks when, by the agents' ids.
    graph: Callable[[Ids], TransitionGraph]
    #: The conversations its graph calls (``ids.calls``), and whether it picks (``ids.picker``).
    calls: tuple[str, ...] = ()
    picks: bool = False
    context: JsonObject = field(default_factory=dict[str, JsonValue])
    timeout_s: float | None = None
    #: What it yields: its last turn, this participant's last one, or a summary.
    result: str | Summary | None = None
    name: str | None = None


@dataclass(frozen=True)
class Flow:
    """Conversations run one after the other, each seeing what those before it gave."""

    name: str
    conversations: dict[str, Conversation]
    #: The ones a run goes through, in order (the others are called by these).
    sequence: tuple[str, ...]
    #: What a run gives back, a template.
    output: JsonObject
    #: Who makes its picks: participants, and models.
    pickers: Mapping[str, Participant | ModelConfig] = field(
        default_factory=dict[str, "Participant | ModelConfig"]
    )
    #: The most turns a run takes, in all its conversations.
    max_turns: int | None = None
    #: The JSON Schema of a run's input.
    input_schema: JsonObject | None = None


__all__ = [
    "TURN",
    "Conversation",
    "Flow",
    "InTurn",
    "JsonObject",
    "Participant",
    "Person",
    "Speaker",
    "Step",
    "Summary",
    "Turn",
    "TurnFailedError",
    "noted",
    "read_reply",
    "reply_schema",
    "schema_problems",
]
