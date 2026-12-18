# SPDX-License-Identifier: Apache-2.0
"""A flow's models, asked through wactorz's own providers, their keys from the environment.

One the flow names has its provider's key; one it leaves to where it runs is wactorz's own
(``LLM_PROVIDER``, ``LLM_MODEL``, ``LLM_API_KEY``). In a run on wactorz each is asked
through the agent the run is for, so what it costs is counted on that agent. When that own
model is the fake (``LLM_PROVIDER=fake``), it answers for every model: nothing is called.
"""

import asyncio
from collections.abc import Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast
from weakref import WeakKeyDictionary

from wactorz.agents.llm.base import LLMProvider, ToolCompletion
from wactorz.agents.llm.providers.fake import FakeProvider
from wactorz.config import CONFIG
from wactorz.llm_factory import agent_provider

if TYPE_CHECKING:
    from wactorz import FunctionAgent

#: A message, or a tool's description, as wactorz's providers take them.
Message = dict[str, object]
Spec = dict[str, object]

#: The wactorz agent the run going on is for, if it is for one.
HOST: "ContextVar[FunctionAgent | None]" = ContextVar("host", default=None)
#: The providers made here for a run of no agent's: an event loop's, since they hold connections.
_MADE: "WeakKeyDictionary[asyncio.AbstractEventLoop, dict[tuple[str, str], LLMProvider]]" = (
    WeakKeyDictionary()
)


class ModelError(RuntimeError):
    """A model that cannot be asked."""

    def __init__(self) -> None:
        """The error for a wactorz that runs with no model."""
        super().__init__("wactorz runs with no model of its own: start it with --llm")


@dataclass(frozen=True)
class Model:
    """The model ``name`` of ``provider``; with neither, wactorz's own."""

    provider: str | None = None
    name: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None

    async def reply(
        self, messages: Sequence[Message], system: str, tools: Sequence[Spec] = ()
    ) -> ToolCompletion:
        """What it says to ``messages``, or which of ``tools`` it calls."""
        given = {"temperature": self.temperature, "max_tokens": self.max_tokens}
        params = {key: value for key, value in given.items() if value is not None}
        provider = self._provider()
        asked = [*messages]
        # wactorz's fake provider answers with no model or key, and calls no tool.
        if len(tools) == 0 or _fake(provider):
            text, usage = await provider.complete(asked, system, **params)
            return ToolCompletion(text, usage)
        return await provider.complete_with_tools(asked, [*tools], system, **params)

    def _provider(self) -> LLMProvider:
        host = HOST.get()
        # A run tried on the fake calls no model at all: it answers for every one named.
        if self.provider is None or _on_fake(host):
            if host is None:
                return _made(CONFIG.llm_provider, CONFIG.llm_model)
            own = cast("LLMProvider | None", host.llm)
            if own is None:
                raise ModelError
            return own
        name = "" if self.name is None else self.name
        if host is None:
            return _made(self.provider, name)
        return cast("LLMProvider", cast("object", host.llm_for(self.provider, name)))


def _fake(provider: object) -> bool:
    """Whether ``provider`` is wactorz's fake one, as it is or as an agent meters it."""
    return isinstance(getattr(provider, "provider", provider), FakeProvider)


def _on_fake(host: "FunctionAgent | None") -> bool:
    """Whether the run's own model, ``host``'s or wactorz's settings', is the fake."""
    if host is None:
        return CONFIG.llm_provider.strip().lower() == "fake"
    return _fake(cast("object", host.llm))


def _made(provider: str, name: str) -> LLMProvider:
    """Wactorz's provider for a model, made once for the running event loop."""
    made = _MADE.setdefault(asyncio.get_running_loop(), {})
    key = (provider, name)
    if key not in made:
        made[key] = agent_provider(provider, name)
    return made[key]


def cost(usage: Mapping[str, object]) -> float:
    """What a reply cost, in USD, as wactorz's provider says."""
    said = usage.get("cost_usd")
    return float(said) if isinstance(said, int | float) else 0.0


__all__ = ["HOST", "Message", "Model", "ModelError", "Spec", "cost"]
