# SPDX-License-Identifier: Apache-2.0
"""What an AG2 agent calls for its turn: one of wactorz's models, or a person.

AG2 asks a model through a ``ModelConfig``, whose client is one async call. The
engine gives each participant one of its own:

- `CompleterConfig`: a wactorz model (a `Completer`: a provider, or an agent's
  ``me.llm``), so cost and the cost limit come with every call, as on the
  native engine. What a call cost is added to the run's `Meter`, which the
  engine reads into its events.
- `PersonConfig`: a `human` participant, as a model that asks the person
  (an `Operator`) its question and answers with what they said.
- `FunctionConfig`: a `function` participant, as a model that calls its tool
  with its arguments and answers with what it returned: its text, and the value
  itself, with the tool it called, in the reply's metadata (which the engine's
  adapter puts on the turn's packet).

Both read what the turn sees (`Now`) from the engine, as the run stands when the
turn begins, and what their participant may do in it from its `Seat`: hand off
or finish, as the native engine offers it (a model is offered the tools, a person
the options), and, for a model, reply with an object matching its schema, asked
again while it does not (twice at most), as natively. A model's tool calls go
back to AG2, which calls the tools (`waldiez.engine.ag2.tools`) and asks again;
a person's handoff or finish is a call of the same tool, made for them.
"""

import json
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, NoReturn, Self, cast

from ag2.compact import CompactionSummary
from ag2.config.client import LLMClient
from ag2.config.config import ModelConfig, ModelProvider
from ag2.context import ConversationContext
from ag2.events import (
    BaseEvent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextInput,
    ToolCallEvent,
    ToolCallsEvent,
    ToolErrorEvent,
    ToolResultEvent,
    ToolResultsEvent,
)
from ag2.events.types import Usage
from ag2.exceptions import FilesAPIUnsupportedError
from ag2.response import ResponseProto
from ag2.tools.schemas import ToolSchema
from fast_depends.library.serializer import SerializerProto
from typing_extensions import override

from waldiez.engine.history import NO_REPLY, Message
from waldiez.engine.native import Completer, Operator, Question, ToolMessage
from waldiez.engine.native.runtime import (
    MAX_TOOL_ROUNDS,
    REPLY_AGAIN,
    REPLY_RETRIES,
    structured_value,
    usage_cost,
)
from waldiez.engine.native.support import FINISH_OPTION, HAND_OFF_TO, own_options, person_options
from waldiez.engine.runtime import TurnFailedError
from waldiez.engine.tools import FINISH_TOOL, HANDOFF_TOOL, Toolset, ToolSpec
from waldiez.flow.model import FunctionParticipant, HumanParticipant, JsonSchema
from waldiez.flow.replies import NAMED_PROBLEMS, mismatch
from waldiez.flow.templates import Names, as_text, render, render_object

from .graph import CALLED, EMPTY, VALUE
from .tools import Voice

if TYPE_CHECKING:
    from ag2.tools.final.function_tool import FunctionToolSchema


@dataclass
class Meter:
    """What a run's model calls have cost since the engine last took it."""

    spent: float = 0.0

    def take(self) -> float:
        """What was spent since the last take, which the next event reports."""
        spent, self.spent = self.spent, 0.0
        return spent


@dataclass
class Seat:
    """What a participant may do in its turns, and what it said in its latest reply."""

    #: Its name, as a failed structured reply names it.
    who: str
    voice: Voice = field(default_factory=Voice)
    #: Who it may hand off to: their ids, and their names, in order.
    handoffs: tuple[str, ...] = ()
    hand_to: tuple[str, ...] = ()
    can_finish: bool = False
    #: Its ``response_schema``: its reply is an object matching it.
    schema: JsonSchema | None = None
    #: The provider's own form of each reply that called tools, by its first call's id,
    #: given back before the calls' results (`ToolCompletion.assistant_message`).
    replies: dict[str, Mapping[str, object]] = field(
        default_factory=dict[str, Mapping[str, object]]
    )


@dataclass(frozen=True)
class Now:
    """What a turn sees as it begins: the names its templates render with, the last message."""

    names: Names
    #: The last message as a person reads it: who said it, then what.
    said_last: str


#: Reads what the turn about to be taken sees.
Seeing = Callable[[], Awaitable[Now]]


class CompleterConfig(ModelConfig):
    """An AG2 model config whose calls go to a wactorz model."""

    def __init__(
        self,
        completer: Completer,
        params: dict[str, float],
        meter: Meter,
        seat: Seat | None = None,
    ) -> None:
        """Calls to ``completer`` with ``params``, each one's cost added to ``meter``."""
        super().__init__()
        self.completer: Completer = completer
        self.params: dict[str, float] = params
        self.meter: Meter = meter
        self.seat: Seat = Seat("") if seat is None else seat

    @property
    @override
    def provider(self) -> ModelProvider:
        """None of AG2's: wactorz chooses the provider."""
        raise NotImplementedError

    @property
    @override
    def model(self) -> str | None:
        """Not AG2's to know: wactorz's model."""
        return None

    @override
    def copy(self) -> Self:
        """The same config: it holds nothing a call changes."""
        return self

    @override
    def create(self) -> LLMClient:
        """The client an agent calls the model through."""
        return CompleterClient(self)

    @override
    def create_files_client(self) -> NoReturn:
        """None: AG2's Files API is not one wactorz has."""
        raise FilesAPIUnsupportedError(type(self).__name__)


class CompleterClient(LLMClient):
    """One call of a wactorz model, with what AG2 gives the agent to say."""

    def __init__(self, config: CompleterConfig) -> None:
        """A client of ``config``'s model."""
        super().__init__()
        self.config: CompleterConfig = config

    @override
    async def __call__(
        self,
        messages: Sequence[BaseEvent],
        context: ConversationContext,
        *,
        tools: Iterable[ToolSchema],
        response_schema: ResponseProto[object] | None,  # the seat's schema is the format's
        serializer: SerializerProto,  # AG2's signature
    ) -> ModelResponse:
        """The model's reply to ``messages``: its tool calls, or its text (an object's JSON)."""
        seat = self.config.seat
        specs = [_spec(t) for t in tools]
        again: list[Message] = []
        retries = 0
        while True:
            text, calls = await self._ask(messages, again, specs, context)
            if calls != []:
                message = ModelMessage(text) if text != "" else None
                return ModelResponse(message, tool_calls=ToolCallsEvent(calls))
            if seat.schema is None:
                return await _said(text, context)
            value, problems = structured_value(seat.schema, text)
            if problems == []:
                return await _said(json.dumps(value, ensure_ascii=False), context)
            if retries == REPLY_RETRIES:
                raise TurnFailedError(mismatch(seat.who, problems))  # each call is metered
            retries += 1
            said = text.strip()
            again += [
                {"role": "assistant", "content": said if said != "" else NO_REPLY},
                {
                    "role": "user",
                    "content": REPLY_AGAIN.format("; ".join(problems[:NAMED_PROBLEMS])),
                },
            ]

    async def _ask(
        self,
        messages: Sequence[BaseEvent],
        again: list[Message],
        specs: list[ToolSpec],
        context: ConversationContext,
    ) -> tuple[str, list[ToolCallEvent]]:
        """One call of the model: its text, and the tool calls it made, as AG2's.

        A call past the native engine's tool rounds (`MAX_TOOL_ROUNDS`) has its
        calls left unmade, its text the turn's, as natively.
        """
        config = self.config
        system = "\n\n".join(context.prompt)
        if specs == []:
            text, usage = await config.completer.complete(
                [*chat(messages), *again], system=system, **config.params
            )
            config.meter.spent += usage_cost(usage)
            config.seat.voice.said = text
            return text, []
        asked = [*tool_chat(messages, config.seat.replies), *(dict[str, object](m) for m in again)]
        reply = await config.completer.complete_with_tools(
            asked, specs, system=system, **config.params
        )
        config.meter.spent += usage_cost(reply.usage)
        config.seat.voice.said = reply.content
        rounds = sum(isinstance(m, ToolResultsEvent) for m in messages)
        if len(reply.tool_calls) == 0 or rounds + 1 >= MAX_TOOL_ROUNDS:
            return reply.content, []
        calls = [
            ToolCallEvent(c.name, id=c.id, arguments=json.dumps(dict(c.arguments)))
            for c in reply.tool_calls
        ]
        if reply.assistant_message is not None:
            config.seat.replies[calls[0].id] = reply.assistant_message
        return reply.content, calls


class PersonConfig(ModelConfig):
    """An AG2 model config whose turns a person takes, through the operator."""

    def __init__(
        self,
        part: HumanParticipant,
        operator: Operator,
        seeing: Seeing,
        seat: Seat | None = None,
    ) -> None:
        """``part``'s turns, asked of the person through ``operator``."""
        super().__init__()
        self.part: HumanParticipant = part
        self.operator: Operator = operator
        self.seeing: Seeing = seeing
        self.seat: Seat = Seat(part.name) if seat is None else seat

    @property
    @override
    def provider(self) -> ModelProvider:
        """None: a person, not a model."""
        raise NotImplementedError

    @property
    @override
    def model(self) -> str | None:
        """None: a person, not a model."""
        return None

    @override
    def copy(self) -> Self:
        """The same config: it holds nothing a turn changes."""
        return self

    @override
    def create(self) -> LLMClient:
        """The client a person's turn goes through."""
        return PersonClient(self)

    @override
    def create_files_client(self) -> NoReturn:
        """None: AG2's Files API is not one wactorz has."""
        raise FilesAPIUnsupportedError(type(self).__name__)


class PersonClient(LLMClient):
    """A person's turn: the question asked, their answer the reply."""

    def __init__(self, config: PersonConfig) -> None:
        """A client of ``config``'s person."""
        super().__init__()
        self.config: PersonConfig = config

    @override
    async def __call__(
        self,
        messages: Sequence[BaseEvent],  # the person reads the last message only
        context: ConversationContext,
        *,
        tools: Iterable[ToolSchema],  # AG2's signature
        response_schema: ResponseProto[object] | None,
        serializer: SerializerProto,  # AG2's signature
    ) -> ModelResponse:
        """What the person answered, as the native engine asks them (`waldiez.engine.native`).

        An option that hands off or finishes is a call of that tool, made for them.
        """
        config = self.config
        part, seat = config.part, config.seat
        now = await config.seeing()
        text = (
            f"Your turn as {part.name}."
            if part.prompt is None
            else as_text(render(part.prompt, now.names))
        )
        options = person_options(part, seat.hand_to, can_finish=seat.can_finish)
        question = Question(text, options, now.said_last, part.timeout_s)
        try:
            answer = (await config.operator.ask(question)).strip()
        except TimeoutError:
            raise TurnFailedError.no_answer(part.name, part.timeout_s) from None
        seat.voice.said = ""
        if answer not in own_options(part):
            ends = {
                HAND_OFF_TO.format(name): pid
                for pid, name in zip(seat.handoffs, seat.hand_to, strict=True)
            }
            if answer in ends:
                return _calls(HANDOFF_TOOL, {"to": ends[answer]})
            if answer == FINISH_OPTION and seat.can_finish:
                return _calls(FINISH_TOOL, {})
        return await _said(answer, context)


class FunctionConfig(ModelConfig):
    """An AG2 model config whose turns call a `function` participant's tool."""

    def __init__(self, part: FunctionParticipant, toolset: Toolset, seeing: Seeing) -> None:
        """``part``'s turns, each a call of ``toolset`` with its arguments rendered."""
        super().__init__()
        self.part: FunctionParticipant = part
        self.toolset: Toolset = toolset
        self.seeing: Seeing = seeing

    @property
    @override
    def provider(self) -> ModelProvider:
        """None: a function, not a model."""
        raise NotImplementedError

    @property
    @override
    def model(self) -> str | None:
        """None: a function, not a model."""
        return None

    @override
    def copy(self) -> Self:
        """The same config: it holds nothing a turn changes."""
        return self

    @override
    def create(self) -> LLMClient:
        """The client a function's turn goes through."""
        return FunctionClient(self)

    @override
    def create_files_client(self) -> NoReturn:
        """None: AG2's Files API is not one wactorz has."""
        raise FilesAPIUnsupportedError(type(self).__name__)


class FunctionClient(LLMClient):
    """A function's turn: its tool called once, as the native engine calls it."""

    def __init__(self, config: FunctionConfig) -> None:
        """A client of ``config``'s function."""
        super().__init__()
        self.config: FunctionConfig = config

    @override
    async def __call__(
        self,
        messages: Sequence[BaseEvent],  # a function reads its arguments only
        context: ConversationContext,
        *,
        tools: Iterable[ToolSchema],  # AG2's signature
        response_schema: ResponseProto[object] | None,  # AG2's signature
        serializer: SerializerProto,  # AG2's signature
    ) -> ModelResponse:
        """What the tool returned, as text; the value itself, and the tool, in its metadata."""
        config = self.config
        now = await config.seeing()
        arguments = render_object(config.part.call_args, now.names)
        value = await config.toolset.call(str(config.toolset.specs[0]["name"]), arguments)
        text = as_text(value)
        said: dict[str, object] = {VALUE: value, CALLED: [config.part.tool]}
        message = ModelMessage(text if text != "" else EMPTY, metadata=said)
        await context.send(message)
        return ModelResponse(message, usage=Usage())


def chat(messages: Sequence[BaseEvent]) -> list[Message]:
    """AG2's messages as a wactorz provider takes them: one per turn, roles alternating.

    What AG2 asks the agent with is a user message, its own replies are the
    assistant's; messages of one role in a row are put together, as the
    providers want them apart.
    """
    found: list[ToolMessage] = []
    for message in messages:
        said = _text(message)
        if said is not None:
            _add(found, *said)
    return [{"role": str(m["role"]), "content": str(m["content"])} for m in found]


def tool_chat(
    messages: Sequence[BaseEvent], replies: Mapping[str, Mapping[str, object]]
) -> list[ToolMessage]:
    """AG2's messages for a call with tools: also each reply that called them, and the results.

    A reply that called tools is given back in the provider's own form, which
    ``replies`` keeps (none kept: it is left out, as the native engine leaves it).
    """
    found: list[ToolMessage] = []
    for message in messages:
        if isinstance(message, ModelResponse) and len(message.tool_calls) > 0:
            kept = replies.get(message.tool_calls.calls[0].id)
            if kept is not None:
                found.append(dict(kept))
        elif isinstance(message, ToolResultsEvent):
            found += [_result(r) for r in message.results]
        else:
            said = _text(message)
            if said is not None:
                _add(found, *said)
    return found


def _text(message: BaseEvent) -> tuple[str, str] | None:
    """A message that is only said, and who said it: the user (AG2) or the assistant.

    The assistant's are its replies of this turn (a `ModelResponse`) and, from the
    channel, its earlier turns (AG2's view gives each as a bare `ModelMessage`);
    AG2's summary of the messages its view leaves out is the user's.
    """
    if isinstance(message, ModelRequest):
        return "user", "\n".join(p.content for p in message.parts if isinstance(p, TextInput))
    if isinstance(message, CompactionSummary):
        return "user", message.summary
    said = message.message if isinstance(message, ModelResponse) else message
    if isinstance(said, ModelMessage) and said.content not in {"", EMPTY}:
        return "assistant", said.content
    return None


def _add(found: list[ToolMessage], role: str, text: str) -> None:
    """``text`` said by ``role``, put with the message before when that is only ``role``'s words."""
    last = found[-1] if found != [] else None
    if last is not None and set(last) == {"role", "content"} and last["role"] == role:
        last["content"] = f"{last['content']}\n\n{text}"
    else:
        found.append({"role": role, "content": text})


def _result(result: ToolResultEvent) -> ToolMessage:
    """A tool's result as the message answering its call (an error, said as such)."""
    if isinstance(result, ToolErrorEvent):
        content = str(result.error)
    else:
        content = "".join(
            p.content if isinstance(p, TextInput) else str(p) for p in result.result.parts
        )
    message: ToolMessage = {
        "role": "tool",
        "tool_call_id": result.parent_id,
        "name": result.name,
        "content": content,
    }
    if isinstance(result, ToolErrorEvent):
        message["is_error"] = True
    return message


def _spec(schema: ToolSchema) -> ToolSpec:
    """An AG2 tool's schema as a wactorz provider takes it."""
    function = cast("FunctionToolSchema", schema).function
    return {
        "name": function.name,
        "description": function.description,
        "parameters": function.parameters,
    }


def _calls(tool: str, arguments: dict[str, str]) -> ModelResponse:
    """A reply that calls ``tool`` with ``arguments``, made for a person."""
    call = ToolCallEvent(tool, arguments=json.dumps(arguments))
    return ModelResponse(tool_calls=ToolCallsEvent([call]))


async def _said(text: str, context: ConversationContext) -> ModelResponse:
    """``text`` as an agent's reply; an empty one as `EMPTY`, so the turn is still taken."""
    message = ModelMessage(text if text != "" else EMPTY)
    await context.send(message)
    return ModelResponse(message, usage=Usage())


__all__ = [
    "CompleterClient",
    "CompleterConfig",
    "FunctionClient",
    "FunctionConfig",
    "Meter",
    "Now",
    "PersonClient",
    "PersonConfig",
    "Seat",
    "Seeing",
    "chat",
    "tool_chat",
]
