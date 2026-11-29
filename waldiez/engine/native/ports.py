# SPDX-License-Identifier: Apache-2.0
"""What the native runtime is given: model providers, a person, other actors.

Each is a protocol written to what wactorz has (``LLMProvider``, ``me.llm``,
``ask_operator``, ``me.ask``), so the runtime is tested with fakes and run
with the real ones.
"""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from pydantic import JsonValue

from waldiez.engine.history import Message
from waldiez.engine.tools import ToolSpec
from waldiez.flow.model import Model

#: A message of a call with tools: also the model's tool calls and their results.
ToolMessage = dict[str, object]


@dataclass(frozen=True)
class Question:
    """What a `human` participant's turn asks the person."""

    text: str
    #: What they may pick; none asks for words (`words`).
    options: tuple[str, ...]
    #: What they read before answering: the message they are answering.
    context: str
    timeout_s: float | None = None

    @property
    def words(self) -> bool:
        """Whether the person answers in their own words: there is nothing to pick."""
        return self.options == ()


class Operator(Protocol):
    """Asks the person a question and waits for their answer."""

    async def ask(self, question: Question, /) -> str:
        """The option picked, or the words typed (raises ``TimeoutError`` past ``timeout_s``)."""
        ...


#: Sends a wactorz actor a task and waits for its reply: ``me.ask`` with the
#: actor's name, the payload and the timeout (None: wactorz's own).
Asker = Callable[[str, JsonValue, "float | None"], Awaitable[object]]


class ToolCall(Protocol):
    """One tool call in a model's reply (wactorz's ``ToolCall``)."""

    @property
    def id(self) -> str:
        """The call's id, which its result answers."""
        ...

    @property
    def name(self) -> str:
        """The tool called."""
        ...

    @property
    def arguments(self) -> Mapping[str, object]:
        """The arguments the model gave."""
        ...


class ToolCompletion(Protocol):
    """A model's reply when it was offered tools (wactorz's ``ToolCompletion``)."""

    @property
    def content(self) -> str:
        """The reply's text."""
        ...

    @property
    def usage(self) -> Mapping[str, object]:
        """The call's usage, with ``cost_usd``."""
        ...

    @property
    def tool_calls(self) -> Sequence[ToolCall]:
        """The tools the model called, in order."""
        ...

    @property
    def assistant_message(self) -> Mapping[str, object] | None:
        """The reply as the provider wants it back before the calls' results."""
        ...


class Completer(Protocol):
    """A model provider as wactorz has one: ``LLMProvider`` or an agent's ``me.llm``."""

    async def complete(
        self, messages: list[Message], system: str = "", **kwargs: float
    ) -> tuple[str, Mapping[str, object]]:
        """The model's reply to ``messages`` and the call's usage (with ``cost_usd``)."""
        ...

    async def complete_with_tools(
        self,
        messages: list[ToolMessage],
        tools: list[ToolSpec],
        system: str = "",
        **kwargs: float,
    ) -> ToolCompletion:
        """The model's reply to ``messages`` with ``tools`` offered."""
        ...


#: Finds the provider for a flow's model that is not the system's
#: (wactorz#309); given the model's id and its definition.
ModelResolver = Callable[[str, Model], Completer]


__all__ = [
    "Asker",
    "Completer",
    "ModelResolver",
    "Operator",
    "Question",
    "ToolCall",
    "ToolCompletion",
    "ToolMessage",
]
