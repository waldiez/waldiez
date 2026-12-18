# SPDX-License-Identifier: Apache-2.0
"""A flow agent's models other than the system's, each made by wactorz's ``me.llm_for``."""

from typing import cast

import pytest
from pydantic import JsonValue
from typing_extensions import override
from wactorz.agents import function_agent
from wactorz.agents.llm.base import LLMProvider
from wactorz.agents.llm.providers.fake import FakeProvider
from wactorz.llm_factory import ProviderUnavailableError
from wactorz.plugins import plugin_from

import waldiez
from tests.conftest import HERE, put, read
from waldiez.agent import FlowAgent
from waldiez.flow import FlowError
from waldiez.flow.model import JsonObject

REVIEW = HERE / "flows" / "review.waldiez"
FAST: JsonValue = {"provider": "anthropic", "model": "claude-haiku-5-5"}


class Quiet:
    """Put in front of an agent's class: what it publishes goes nowhere."""

    async def publish(self, _topic: str, _payload: JsonValue, **_kwargs: object) -> None:
        return None


class Providers:
    """Stands in for wactorz's ``agent_provider``: the providers asked for, and what they get."""

    def __init__(self, provider: LLMProvider | None = None) -> None:
        """Hand out ``provider`` for every model (None: refuse each, with no key)."""
        self.provider: LLMProvider | None = provider
        #: Every (provider, model) asked for, in order.
        self.asked: list[tuple[str, str]] = []

    def __call__(self, provider: str, model: str) -> LLMProvider:
        self.asked.append((provider, model))
        if self.provider is None:
            raise ProviderUnavailableError.no_key(provider, (f"{provider.upper()}_API_KEY",))
        return self.provider


class NotFake(LLMProvider):
    """A scripted model that is not wactorz's fake: an agent on it makes the flow's other models."""

    def __init__(self, script: dict[str, str] | None = None) -> None:
        """Answer as the fake would, with ``script``."""
        self.fake: FakeProvider = FakeProvider(script=script)

    @property
    def calls(self) -> list[tuple[str, list[dict[str, object]]]]:
        """Every request it was asked."""
        return cast("list[tuple[str, list[dict[str, object]]]]", self.fake.calls)

    @override
    async def complete(
        self, messages: list[dict[str, object]], system: str = "", **kwargs: object
    ) -> tuple[str, dict[str, object]]:
        return await self.fake.complete(messages, system, **kwargs)


def given(monkeypatch: pytest.MonkeyPatch, provider: LLMProvider | None = None) -> Providers:
    providers = Providers(provider)
    monkeypatch.setattr(function_agent, "agent_provider", providers)
    return providers


def built(raw: JsonObject, system: LLMProvider) -> FlowAgent:
    actor = plugin_from(waldiez.build(raw)).build(llm_provider=system, mixin=Quiet)
    assert isinstance(actor, FlowAgent)
    return actor


def review_with_fast_critic() -> JsonObject:
    raw = read(REVIEW)
    put(raw, "models.fast", FAST)
    put(raw, "participants.critic.model", "fast")
    return raw


async def test_a_participant_talks_to_its_own_model(monkeypatch: pytest.MonkeyPatch) -> None:
    critic = FakeProvider(script={"writer: v1": "too long", "writer: v2": "APPROVED"})
    providers = given(monkeypatch, critic)
    system = NotFake(script={"Improve": "v1", "critic: too long": "v2"})
    agent = built(review_with_fast_critic(), system)
    output = cast("JsonValue", await agent.call({"id": "d-1", "text": "a draft"}))
    assert output == {"id": "d-1", "text": "v2"}
    assert providers.asked == [("anthropic", "claude-haiku-5-5")]
    assert (len(system.calls), len(critic.calls)) == (2, 2)
    metered = cast("function_agent.MeteredLLM", agent.models["fast"])
    assert cast("object", metered.provider) is critic


def test_a_model_no_run_calls_is_never_made(monkeypatch: pytest.MonkeyPatch) -> None:
    providers = given(monkeypatch)
    raw = read(REVIEW)
    put(raw, "models.spare", FAST)
    agent = built(raw, FakeProvider())
    assert (providers.asked, agent.models) == ([], {})


def test_a_model_that_cannot_be_made_here_refuses_the_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    providers = given(monkeypatch)
    raw = review_with_fast_critic()
    put(raw, "models.local", {"provider": "ollama", "model": "qwen2.5:7b"})
    put(raw, "participants.writer.model", "local")
    with pytest.raises(FlowError, match="this flow's models cannot be made here") as caught:
        _ = built(raw, NotFake())
    assert [str(p) for p in caught.value.problems] == [
        "/models/local: No key for provider 'ollama': set OLLAMA_API_KEY",
        "/models/fast: No key for provider 'anthropic': set ANTHROPIC_API_KEY",
    ]
    assert providers.asked == [("ollama", "qwen2.5:7b"), ("anthropic", "claude-haiku-5-5")]


def test_a_default_of_another_provider_is_made_once_for_all(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    providers = given(monkeypatch, FakeProvider())
    raw = read(REVIEW)
    put(raw, "models.default", FAST)
    agent = built(raw, NotFake())
    assert providers.asked == [("anthropic", "claude-haiku-5-5")]
    assert list(agent.models) == ["default"]
    assert not agent.needs_model


async def test_on_the_fake_every_model_is_the_agent_s_own(monkeypatch: pytest.MonkeyPatch) -> None:
    providers = given(monkeypatch)  # refuses every model: none is asked for
    system = FakeProvider(script={"Improve": "v1", "writer: v1": "APPROVED"})
    agent = built(review_with_fast_critic(), system)
    assert agent.models == {"fast": agent.completer}
    assert providers.asked == []
    output = cast("JsonValue", await agent.call({"id": "d-1", "text": "a draft"}))
    assert output == {"id": "d-1", "text": "v1"}
