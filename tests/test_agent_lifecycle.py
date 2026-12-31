# SPDX-License-Identifier: Apache-2.0
"""A flow agent started, stopped and started again, and what goes wrong in a run of a message."""

import asyncio
from http import HTTPStatus
from typing import TYPE_CHECKING, cast

import pytest
from wactorz.agents.function_agent import FunctionAgent
from wactorz.core.subscriptions import SubscriptionHub

import waldiez
from tests.conftest import Published, obj
from tests.test_agent import REVIEW, Down, built
from tests.test_ext_debug import BASE, DRAFT, Client, body_of
from waldiez.agent import FlowAgent, StartingError

if TYPE_CHECKING:
    from pydantic import JsonValue

pytest_plugins = ["tests.test_ext_debug"]  # its agent and client fixtures


@pytest.fixture(autouse=True)
def no_broker(monkeypatch: pytest.MonkeyPatch) -> None:
    """An agent that starts subscribes to nothing real: a broker may be listening here."""

    async def connected(_self: object) -> None:
        _ = await asyncio.Event().wait()

    monkeypatch.setattr(SubscriptionHub, "run", connected)


def listening(agent: FlowAgent) -> int:
    """How many times the agent takes each message: its subscriptions, one topic's."""
    hub = agent._sub_hub  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    return 0 if hub is None else len(hub._bindings)  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]


async def message(agent: FlowAgent, payload: "JsonValue") -> None:
    """``payload`` on the agent's topic, as wactorz hands it over."""
    await agent._on_message(payload, "drafts/new")  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]


async def test_an_agent_started_again_takes_each_message_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # As the dashboard's Stop and Start do: the same agent, not a new one.
    agent = built(waldiez.build(REVIEW))
    for _ in range(3):
        await agent.on_start()
        assert listening(agent) == 1
        monkeypatch.setattr(agent, "_hearing_answers", True)  # it asked somebody
        await agent.on_stop()
        assert listening(agent) == 0
        # It listens for answers anew: what it listened on is gone.
        assert cast("object", getattr(agent, "_hearing_answers", None)) is False


async def test_a_run_is_refused_until_the_agent_has_started_and_once_it_stops(
    client: Client, agent: FlowAgent
) -> None:
    agent.ready = False  # listed by wactorz, its tools still being opened
    with pytest.raises(StartingError, match="has not started yet"):
        _ = agent.start_run(obj(DRAFT))
    for route in ("runs", "debug"):
        refused = await client.post(f"{BASE}/{route}", json={"input": DRAFT})
        assert refused.status == HTTPStatus.SERVICE_UNAVAILABLE
        assert "try again" in str((await body_of(refused))["error"])
    await agent.on_start()
    assert agent.ready
    await agent.on_stop()
    assert not agent.ready


async def test_a_message_taken_while_it_starts_is_not_resumed_beside_itself(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = built(waldiez.build(REVIEW))

    async def started(_self: object) -> None:  # it listens, and a message's run is under way
        agent.book.keep("live", {"input": DRAFT, "journal": [], "events": 0})

    monkeypatch.setattr(FunctionAgent, "on_start", started)
    await agent.on_start()
    assert agent.detached == ()
    assert list(agent.runs()) == ["live"]  # its own run ends it
    await agent.on_stop()


async def test_messages_that_fail_are_told_and_do_not_count_as_the_agent_crashing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # wactorz takes an agent down after five callbacks in a row that raise.
    agent = built(waldiez.build(REVIEW))
    await message(agent, {"wrong": 1})
    assert "a message on drafts/new was refused: the input breaks" in caplog.text
    broken = built(waldiez.build(REVIEW), model=False)
    broken.completer = Down()
    await message(broken, DRAFT)
    assert "the run of a message on drafts/new failed" in caplog.text
    assert [p for t, p in Published.sent if t == "drafts/reviewed"] == []
    await message(agent, DRAFT)
    assert [p for t, p in Published.sent if t == "drafts/reviewed"] == [{"id": "d-1", "text": "v2"}]
