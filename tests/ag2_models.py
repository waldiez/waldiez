# SPDX-License-Identifier: Apache-2.0
"""A scripted model as AG2 calls one, for the flows exported as AG2 code."""

import json
from collections.abc import Iterable, Mapping, Sequence
from typing import TYPE_CHECKING, NoReturn, Self, cast

from ag2.config import ModelConfig
from ag2.config.client import LLMClient
from ag2.config.config import ModelProvider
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
from ag2.response import ResponseProto
from ag2.tools.schemas import ToolSchema
from fast_depends.library.serializer import SerializerProto
from typing_extensions import override

from waldiez.engine.native import Completer, ToolMessage
from waldiez.engine.tools import ToolSpec

if TYPE_CHECKING:
    from ag2.tools.final.function_tool import FunctionToolSchema

#: Between a tool call's round and the id its model gave it: some give a reply's own only.
OF_ROUND = ":"


class ScriptedConfig(ModelConfig):
    """An AG2 model config whose calls go to a scripted model."""

    def __init__(self, completer: Completer) -> None:
        """Calls to ``completer``."""
        super().__init__()
        self.completer: Completer = completer
        #: The model's own form of each reply that called tools, by its first call's id.
        self.replies: dict[str, Mapping[str, object]] = {}

    @property
    @override
    def provider(self) -> ModelProvider:
        raise NotImplementedError

    @property
    @override
    def model(self) -> str | None:
        return None

    @override
    def copy(self) -> Self:
        return self

    @override
    def create_files_client(self) -> NoReturn:
        raise NotImplementedError

    @override
    def create(self) -> LLMClient:
        return _Client(self)


class _Client(LLMClient):
    """One call of a scripted model, with what AG2 gives the agent to say."""

    def __init__(self, config: ScriptedConfig) -> None:
        super().__init__()
        self.config: ScriptedConfig = config

    @override
    async def __call__(
        self,
        messages: Sequence[BaseEvent],
        context: ConversationContext,
        *,
        tools: Iterable[ToolSchema],
        response_schema: ResponseProto[object] | None,
        serializer: SerializerProto,
    ) -> ModelResponse:
        """The model's reply to ``messages``: its tool calls, or its text."""
        specs = [_spec(t) for t in tools]
        system = "\n\n".join(context.prompt)
        asked = _chat(messages, self.config.replies)
        completer = self.config.completer
        if specs == []:
            said = [{"role": str(m["role"]), "content": str(m["content"])} for m in asked]
            text, _usage = await completer.complete(said, system=system)
            return await _said(text, context)
        reply = await completer.complete_with_tools(asked, specs, system=system)
        if len(reply.tool_calls) == 0:
            return await _said(reply.content, context)
        rounds = sum(isinstance(m, ToolResultsEvent) for m in messages)
        calls = [
            ToolCallEvent(
                c.name, id=f"{rounds}{OF_ROUND}{c.id}", arguments=json.dumps(dict(c.arguments))
            )
            for c in reply.tool_calls
        ]
        if reply.assistant_message is not None:
            self.config.replies[calls[0].id] = reply.assistant_message
        message = ModelMessage(reply.content) if reply.content != "" else None
        return ModelResponse(message, tool_calls=ToolCallsEvent(calls))


def _chat(
    messages: Sequence[BaseEvent], replies: Mapping[str, Mapping[str, object]]
) -> list[ToolMessage]:
    """AG2's messages as a wactorz provider takes them, those of one role in a row together."""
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
    if isinstance(message, ModelRequest):
        return "user", "\n".join(p.content for p in message.parts if isinstance(p, TextInput))
    said = message.message if isinstance(message, ModelResponse) else message
    if isinstance(said, ModelMessage) and said.content != "":
        return "assistant", said.content
    return None


def _add(found: list[ToolMessage], role: str, text: str) -> None:
    last = found[-1] if found != [] else None
    if last is not None and set(last) == {"role", "content"} and last["role"] == role:
        last["content"] = f"{last['content']}\n\n{text}"
    else:
        found.append({"role": role, "content": text})


def _result(result: ToolResultEvent) -> ToolMessage:
    failed = isinstance(result, ToolErrorEvent)
    content = (
        str(result.error)
        if isinstance(result, ToolErrorEvent)
        else "".join(p.content if isinstance(p, TextInput) else str(p) for p in result.result.parts)
    )
    return {
        "role": "tool",
        "tool_call_id": result.parent_id.partition(OF_ROUND)[2],
        "name": result.name,
        "content": content,
        **({"is_error": True} if failed else {}),
    }


def _spec(schema: ToolSchema) -> ToolSpec:
    function = cast("FunctionToolSchema", schema).function
    return {
        "name": function.name,
        "description": function.description,
        "parameters": function.parameters,
    }


async def _said(text: str, context: ConversationContext) -> ModelResponse:
    """``text`` as a provider's reply: an empty one is nothing."""
    if text == "":
        return ModelResponse()
    message = ModelMessage(text)
    await context.send(message)
    return ModelResponse(message, usage=Usage())


__all__ = ["ScriptedConfig"]
