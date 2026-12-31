# SPDX-License-Identifier: Apache-2.0
"""A scripted model as a LangChain chat model, asked as the engines ask theirs."""

import asyncio
from collections.abc import Callable, Sequence
from typing import cast

from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolCall, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from typing_extensions import override

from tests.ag2_scripted import Scripted
from waldiez.engine.native import ToolMessage as Told

ROLES = {"human": "user", "ai": "assistant"}


class Chat(BaseChatModel):
    """The model whose lines ``script`` has."""

    script: Scripted

    @property
    @override
    def _llm_type(self) -> str:
        return "scripted"

    @override
    def bind_tools(
        self,
        tools: Sequence[dict[str, object] | type | Callable[..., object] | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: object,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        """The model offered ``tools``, as a provider is told of them."""
        _ = tool_choice, kwargs
        specs = [cast("dict[str, object]", convert_to_openai_tool(t)["function"]) for t in tools]
        return self.bind(tools=specs)

    @override
    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: object,
    ) -> ChatResult:
        """The next line, asked for with ``invoke``."""
        _ = run_manager
        return asyncio.run(self._agenerate(messages, stop, None, **kwargs))

    @override
    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: object,
    ) -> ChatResult:
        """The next line."""
        system = "".join(str(m.text) for m in messages if isinstance(m, SystemMessage))
        asked = [_as_asked(m) for m in messages if not isinstance(m, SystemMessage)]
        tools = cast("list[dict[str, object]]", kwargs.get("tools", []))
        if tools == []:
            text, _ = await self.script.complete([_plain(m) for m in asked], system)
            return _result(AIMessage(text))
        reply = await self.script.complete_with_tools(asked, tools, system)
        calls = [
            ToolCall(name=c.name, args=c.arguments, id=c.id, type="tool_call")
            for c in reply.tool_calls
        ]
        return _result(AIMessage(reply.content, tool_calls=calls))


def _plain(message: Told) -> dict[str, str]:
    return {key: str(value) for key, value in message.items()}


def _result(message: AIMessage) -> ChatResult:
    return ChatResult(generations=[ChatGeneration(message=message)])


def _as_asked(message: BaseMessage) -> Told:
    """A message as `Scripted` is told it by an engine."""
    said: Told = {"role": ROLES.get(message.type, message.type), "content": str(message.text)}
    if isinstance(message, AIMessage) and len(message.tool_calls) > 0:
        return {**said, "calls": [call["id"] for call in message.tool_calls]}
    if isinstance(message, ToolMessage):
        failed = {"is_error": True} if message.status == "error" else {}
        return {**said, "tool_call_id": message.tool_call_id, "name": message.name, **failed}
    return said


__all__ = ["Chat"]
