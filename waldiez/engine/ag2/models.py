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

Both read what the turn sees (`Now`) from the engine, as the run stands when the
turn begins.
"""

from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import NoReturn, Self

from ag2.config.client import LLMClient
from ag2.config.config import ModelConfig, ModelProvider
from ag2.context import ConversationContext
from ag2.events import BaseEvent, ModelMessage, ModelRequest, ModelResponse, TextInput
from ag2.events.types import Usage
from ag2.exceptions import FilesAPIUnsupportedError
from ag2.response import ResponseProto
from ag2.tools.schemas import ToolSchema
from fast_depends.library.serializer import SerializerProto
from typing_extensions import override

from waldiez.engine.history import Message
from waldiez.engine.native import Completer, Operator, Question
from waldiez.engine.native.runtime import usage_cost
from waldiez.engine.native.support import own_options
from waldiez.engine.runtime import TurnFailedError
from waldiez.flow.model import HumanParticipant
from waldiez.flow.templates import Names, as_text, render

from .graph import EMPTY


@dataclass
class Meter:
    """What a run's model calls have cost since the engine last took it."""

    spent: float = 0.0

    def take(self) -> float:
        """What was spent since the last take, which the next event reports."""
        spent, self.spent = self.spent, 0.0
        return spent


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

    def __init__(self, completer: Completer, params: dict[str, float], meter: Meter) -> None:
        """Calls to ``completer`` with ``params``, each one's cost added to ``meter``."""
        super().__init__()
        self.completer: Completer = completer
        self.params: dict[str, float] = params
        self.meter: Meter = meter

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
        tools: Iterable[ToolSchema],  # tools come in a later stage
        response_schema: ResponseProto[object] | None,  # structured replies come later
        serializer: SerializerProto,  # AG2's signature
    ) -> ModelResponse:
        """The model's reply to ``messages``, with the agent's prompt as the system prompt."""
        config = self.config
        system = "\n\n".join(context.prompt)
        text, usage = await config.completer.complete(
            chat(messages), system=system, **config.params
        )
        config.meter.spent += usage_cost(usage)
        return await _said(text, context)


class PersonConfig(ModelConfig):
    """An AG2 model config whose turns a person takes, through the operator."""

    def __init__(self, part: HumanParticipant, operator: Operator, seeing: Seeing) -> None:
        """``part``'s turns, asked of the person through ``operator``."""
        super().__init__()
        self.part: HumanParticipant = part
        self.operator: Operator = operator
        self.seeing: Seeing = seeing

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
        """What the person answered, as the native engine asks them (`waldiez.engine.native`)."""
        config = self.config
        part = config.part
        now = await config.seeing()
        text = (
            f"Your turn as {part.name}."
            if part.prompt is None
            else as_text(render(part.prompt, now.names))
        )
        question = Question(text, own_options(part), now.said_last, part.timeout_s)
        try:
            answer = (await config.operator.ask(question)).strip()
        except TimeoutError:
            raise TurnFailedError.no_answer(part.name, part.timeout_s) from None
        return await _said(answer, context)


def chat(messages: Sequence[BaseEvent]) -> list[Message]:
    """AG2's messages as a wactorz provider takes them: one per turn, roles alternating.

    What AG2 asks the agent with is a user message, its own replies are the
    assistant's; messages of one role in a row are put together, as the
    providers want them apart.
    """
    found: list[Message] = []
    for message in messages:
        if isinstance(message, ModelRequest):
            role = "user"
            text = "\n".join(p.content for p in message.parts if isinstance(p, TextInput))
        elif isinstance(message, ModelResponse) and isinstance(message.message, ModelMessage):
            role, text = "assistant", message.message.content
        else:
            continue
        if found != [] and found[-1]["role"] == role:
            found[-1]["content"] = f"{found[-1]['content']}\n\n{text}"
        else:
            found.append({"role": role, "content": text})
    return found


async def _said(text: str, context: ConversationContext) -> ModelResponse:
    """``text`` as an agent's reply; an empty one as `EMPTY`, so the turn is still taken."""
    message = ModelMessage(text if text != "" else EMPTY)
    await context.send(message)
    return ModelResponse(message, usage=Usage())


__all__ = [
    "CompleterClient",
    "CompleterConfig",
    "Meter",
    "Now",
    "PersonClient",
    "PersonConfig",
    "Seeing",
    "chat",
]
