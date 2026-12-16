# SPDX-License-Identifier: Apache-2.0
"""A sub-conversation or a pick in an AG2 channel: an agent of its own speaks for it.

AG2's targets resolve as a packet is folded, and do no I/O; a sub-conversation
is a whole run. So the graph's target for one is its agent (`graph.Detour`),
and the engine runs the sub-conversation when that agent is the next speaker,
then gives the agent its turn: a model config (`DetourConfig`) whose reply is
what the engine found (`Detoured`): the result, as the native engine posts it
back, the context key it is written to, and the routing after it
(`returning`): its ``return_to``, resolved as if the speaker who called it had
just spoken, else back to that speaker. A pick (``choose``) is the same: one
agent stands for a channel's picks, and its turn, which no participant is shown,
says nothing and routes to the one picked.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import NoReturn, Self

from ag2.config.client import LLMClient
from ag2.config.config import ModelConfig, ModelProvider
from ag2.context import ConversationContext
from ag2.events import BaseEvent, ModelMessage, ModelResponse
from ag2.events.types import Usage
from ag2.exceptions import FilesAPIUnsupportedError
from ag2.response import ResponseProto
from ag2.tools.schemas import ToolSchema
from fast_depends.library.serializer import SerializerProto
from pydantic import JsonValue
from typing_extensions import override

from waldiez.engine.ends import EndedError
from waldiez.flow.model import (
    Choose,
    Conversation,
    Relative,
    Target,
    ToConversation,
    ToParticipant,
)
from waldiez.flow.templates import as_text

from .graph import CHOOSER, EMPTY, VALUE, WRITES
from .tools import ROUTED


@dataclass(frozen=True)
class Detoured:
    """What a sub-conversation's agent says: its result, where it is written, what comes next."""

    result: JsonValue
    writes: str | None
    #: The routing after it, as `waldiez.engine.ag2.adapter.Adapter` reads it.
    routing: dict[str, JsonValue]


class DetourConfig(ModelConfig):
    """An AG2 model config whose turn says what the engine found (`Detoured`)."""

    def __init__(self) -> None:
        """A config with nothing to say until the engine gives it its sub-conversation's end."""
        super().__init__()
        self.said: Detoured = Detoured("", None, {})

    @property
    @override
    def provider(self) -> ModelProvider:
        """None: a sub-conversation, not a model."""
        raise NotImplementedError

    @property
    @override
    def model(self) -> str | None:
        """None: a sub-conversation, not a model."""
        return None

    @override
    def copy(self) -> Self:
        """The same config: the engine gives it what to say."""
        return self

    @override
    def create(self) -> LLMClient:
        """The client a sub-conversation's turn goes through."""
        return DetourClient(self)

    @override
    def create_files_client(self) -> NoReturn:
        """None: AG2's Files API is not one wactorz has."""
        raise FilesAPIUnsupportedError(type(self).__name__)


class DetourClient(LLMClient):
    """A sub-conversation's turn: its result, as the engine found it."""

    def __init__(self, config: DetourConfig) -> None:
        """A client of ``config``'s sub-conversation."""
        super().__init__()
        self.config: DetourConfig = config

    @override
    async def __call__(
        self,
        messages: Sequence[BaseEvent],  # the sub-conversation has run: nothing to read
        context: ConversationContext,
        *,
        tools: Iterable[ToolSchema],  # AG2's signature
        response_schema: ResponseProto[object] | None,  # AG2's signature
        serializer: SerializerProto,  # AG2's signature
    ) -> ModelResponse:
        """The result as text; the value, its context key and the routing in the metadata."""
        said = self.config.said
        text = as_text(said.result)
        metadata: dict[str, object] = {VALUE: said.result, ROUTED: said.routing}
        if said.writes is not None:
            metadata[WRITES] = said.writes
        message = ModelMessage(text if text != "" else EMPTY, metadata=metadata)
        await context.send(message)
        return ModelResponse(message, usage=Usage())


def returning(
    tgt: Target | None, conv: Conversation, caller: str, detours: dict[str, str]
) -> tuple[dict[str, JsonValue], ToConversation | Choose | None]:
    """The routing after a sub-conversation: to ``tgt``, its ``return_to``, else its caller.

    ``tgt`` is resolved as if ``caller`` had just spoken, as natively. Another
    sub-conversation, or a pick, is its agent's turn (``detours``: their ids, by
    conversation, the picks' by `CHOOSER`), given with the call it runs.
    """
    if tgt is None:
        return {"handoff": caller}, None
    if isinstance(tgt, ToParticipant):
        return {"handoff": tgt.participant}, None
    if isinstance(tgt, Relative):
        return {"handoff": _relative(tgt, conv, caller)}, None
    if isinstance(tgt, ToConversation):
        return {"agent": detours[tgt.conversation]}, tgt
    if isinstance(tgt, Choose):
        return {"agent": detours[CHOOSER]}, tgt
    end = EndedError.terminated(tgt)
    return {"ends": {"reason": end.reason, "outcome": end.outcome}}, None


def _relative(tgt: Relative, conv: Conversation, caller: str) -> str:
    """Who a relative target names, ``caller`` having just spoken."""
    order = conv.participants
    if tgt.kind == "round_robin":
        return order[(order.index(caller) + 1) % len(order)]
    return caller if tgt.kind == "stay" else conv.start.speaker


__all__ = ["DetourClient", "DetourConfig", "Detoured", "returning"]
