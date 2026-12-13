# SPDX-License-Identifier: Apache-2.0
"""wactorz's ``fake`` provider, for turns that are offered tools.

It answers every turn itself, with no model or key, but refuses a request that
offers tools, so a flow with a tool (or a handoff, which a model is offered as
one) could not be tried on it. Here it answers such a turn as any other: with
its scripted text, calling nothing. Every other provider is left as it is.
"""

from collections.abc import Mapping
from typing import cast

from wactorz.agents.function_agent import MeteredLLM
from wactorz.agents.llm.base import ToolCompletion
from wactorz.agents.llm.providers.fake import FakeProvider

from waldiez.engine.history import Message
from waldiez.engine.native import Completer
from waldiez.engine.native.ports import ToolMessage
from waldiez.engine.tools import ToolSpec


class _Scripted:
    """The fake provider (or it as an agent meters it), answering with tools offered too."""

    def __init__(self, fake: Completer) -> None:
        self._fake: Completer = fake

    async def complete(
        self, messages: list[Message], system: str = "", **kwargs: float
    ) -> tuple[str, Mapping[str, object]]:
        return await self._fake.complete(messages, system, **kwargs)

    async def complete_with_tools(
        self, messages: list[ToolMessage], tools: list[ToolSpec], system: str = "", **kwargs: float
    ) -> ToolCompletion:
        _ = tools
        # It calls no tool, so no call's result is among them: they are all plain messages.
        text, usage = await self._fake.complete(cast("list[Message]", messages), system, **kwargs)
        return ToolCompletion(text, dict(usage))


def answering_tools(completer: Completer | None) -> Completer | None:
    """``completer``, which answers a turn offered tools even when it is the fake provider."""
    metered = isinstance(completer, MeteredLLM)
    provider = cast("object", completer.provider) if metered else completer
    if completer is None or not isinstance(provider, FakeProvider):
        return completer
    return _Scripted(completer)


__all__ = ["answering_tools"]
