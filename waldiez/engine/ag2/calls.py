# SPDX-License-Identifier: Apache-2.0
"""What an AG2 agent calls for its turn when it is not a model: a tool, or an actor.

Each is a model config of the engine's (`EngineConfig`) whose client makes the
turn as the native engine makes it, and answers with what it got back: its
text, and the value itself in the reply's metadata (`VALUE`), which the
engine's adapter puts on the turn's packet.

- `FunctionConfig`: a `function` participant, whose turn calls its tool with
  its arguments, rendered on what the turn sees; the tool it called goes in the
  metadata too (`CALLED`).
- `ActorConfig`: an `agent` participant, whose turn sends its wactorz actor
  the last message's text (an `Asker`: ``me.ask``) and is the actor's reply.
  An actor that does not answer, is missing or fails fails the turn
  (`TurnFailedError`), as a person who does not answer does.
"""

from collections.abc import Iterable, Sequence

from ag2.config.client import LLMClient
from ag2.context import ConversationContext
from ag2.events import BaseEvent, ModelMessage, ModelResponse
from ag2.events.types import Usage
from ag2.response import ResponseProto
from ag2.tools.schemas import ToolSchema
from fast_depends.library.serializer import SerializerProto
from pydantic import JsonValue
from typing_extensions import override

from waldiez.engine.native import Asker
from waldiez.engine.native.runtime import ask_actor
from waldiez.engine.tools import Toolset
from waldiez.flow.model import AgentParticipant, FunctionParticipant
from waldiez.flow.templates import as_text, render_object

from .graph import CALLED, EMPTY, VALUE
from .models import EngineConfig, Seeing


class FunctionConfig(EngineConfig):
    """An AG2 model config whose turns call a `function` participant's tool."""

    def __init__(self, part: FunctionParticipant, toolset: Toolset, seeing: Seeing) -> None:
        """``part``'s turns, each a call of ``toolset`` with its arguments rendered."""
        super().__init__()
        self.part: FunctionParticipant = part
        self.toolset: Toolset = toolset
        self.seeing: Seeing = seeing

    @override
    def create(self) -> LLMClient:
        """The client a function's turn goes through."""
        return FunctionClient(self)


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
        return await _answered(value, {CALLED: [config.part.tool]}, context)


class ActorConfig(EngineConfig):
    """An AG2 model config whose turns ask an `agent` participant's wactorz actor."""

    def __init__(self, part: AgentParticipant, asker: Asker | None, seeing: Seeing) -> None:
        """``part``'s turns, each a task to its actor through ``asker``."""
        super().__init__()
        self.part: AgentParticipant = part
        self.asker: Asker | None = asker
        self.seeing: Seeing = seeing

    @override
    def create(self) -> LLMClient:
        """The client an actor's turn goes through."""
        return ActorClient(self)


class ActorClient(LLMClient):
    """An actor's turn: the last message's text sent to it, as the native engine sends it."""

    def __init__(self, config: ActorConfig) -> None:
        """A client of ``config``'s actor."""
        super().__init__()
        self.config: ActorConfig = config

    @override
    async def __call__(
        self,
        messages: Sequence[BaseEvent],  # an actor is sent the last message only
        context: ConversationContext,
        *,
        tools: Iterable[ToolSchema],  # AG2's signature
        response_schema: ResponseProto[object] | None,  # AG2's signature
        serializer: SerializerProto,  # AG2's signature
    ) -> ModelResponse:
        """What the actor answered, as text; the answer itself in its metadata."""
        config = self.config
        now = await config.seeing()
        value = await ask_actor(config.asker, config.part, {"text": now.text})
        return await _answered(value, {}, context)


async def _answered(
    value: JsonValue, said: dict[str, object], context: ConversationContext
) -> ModelResponse:
    """``value`` as the turn's reply: its text (an empty one as `EMPTY`), itself in ``said``."""
    text = as_text(value)
    message = ModelMessage(text if text != "" else EMPTY, metadata={**said, VALUE: value})
    await context.send(message)
    return ModelResponse(message, usage=Usage())


__all__ = ["ActorClient", "ActorConfig", "FunctionClient", "FunctionConfig"]
