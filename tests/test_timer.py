# SPDX-License-Identifier: Apache-2.0
"""A flow agent's timer: the runs its schedule starts, on wactorz's own schedules."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, cast

import pytest

import waldiez
import waldiez.agent.timer as timer_module
from tests.conftest import PATIENCE, Published, drop, obj, put, read
from tests.test_agent import REVIEW, built
from waldiez.agent import RUNS_KEY, BusyError, FlowAgent, FlowRunner
from waldiez.agent.timer import TICK_KEY
from waldiez.flow import FlowError

if TYPE_CHECKING:
    from pydantic import JsonValue

    from waldiez.engine.native import Completer
    from waldiez.flow.model import JsonObject

EVERY_HOUR: "JsonObject" = {"type": "interval", "seconds": 3600}
DRAFT: "JsonObject" = {"id": "nightly", "text": "a draft"}
SLOTS = 2


def scheduled(schedule: "JsonObject", *, concurrency: int = 1) -> type[FlowAgent]:
    """The review example on ``schedule``."""
    raw = read(REVIEW)
    put(raw, "agent.schedule", schedule)
    put(raw, "agent.schedule_input", DRAFT)
    put(raw, "agent.concurrency", concurrency)
    return waldiez.build(raw)


def now_once() -> "JsonObject":
    """A `once` whose moment is now: wactorz fires it at once."""
    return {"type": "once", "at": datetime.now(UTC).isoformat()}


@pytest.fixture(autouse=True)
def no_broker(monkeypatch: pytest.MonkeyPatch) -> None:
    async def nothing(_self: object) -> None:
        pass

    monkeypatch.setattr("wactorz.agents.function_agent.FunctionAgent.on_start", nothing)


def ticking(monkeypatch: pytest.MonkeyPatch, count: int) -> list[datetime | None]:
    """Make every schedule tick ``count`` times at once, then wait; the last tick each was given."""
    given: list[datetime | None] = []

    async def ticks(_spec: object, last: datetime | None) -> AsyncIterator[datetime]:
        given.append(last)
        for _ in range(count):
            yield datetime.now(UTC)
            await asyncio.sleep(0.01)
        await asyncio.sleep(60)

    monkeypatch.setattr(timer_module, "ticks", ticks)
    return given


def outputs() -> list["JsonValue"]:
    return [payload for topic, payload in Published.sent if topic == "drafts/reviewed"]


async def until(holds: Callable[[], bool]) -> None:
    async with asyncio.timeout(PATIENCE):
        while not holds():  # noqa: ASYNC110  # the agent under test changes what is checked
            await asyncio.sleep(0.005)


@dataclass
class Held:
    """A model that answers once let go, and counts the turns waiting on it."""

    waiting: int = 0
    go: asyncio.Event = field(default_factory=asyncio.Event)

    async def complete(self, *_args: object, **_kwargs: object) -> tuple[str, dict[str, object]]:
        self.waiting += 1
        _ = await self.go.wait()
        return "APPROVED", {}


def holding(agent: FlowAgent) -> Held:
    held = Held()
    agent.completer = cast("Completer", cast("object", held))
    return held


async def test_a_tick_runs_the_flow_on_its_schedule_input_and_publishes_the_output() -> None:
    agent = built(scheduled(now_once()))
    await agent.on_start()
    await until(lambda: outputs() != [])
    assert outputs() == [{"id": "nightly", "text": "v2"}]
    await until(lambda: agent.runs() == {})
    await agent.on_stop()


async def test_a_once_that_ran_does_not_run_again_after_a_restart(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cls = scheduled(now_once())
    first = built(cls)
    await first.on_start()
    await until(lambda: outputs() != [])
    await first.on_stop()
    second = built(cls)
    second.persist(TICK_KEY, first.recall(TICK_KEY))
    await second.on_start()
    await asyncio.sleep(0.05)
    assert len(outputs()) == 1
    assert "has passed" not in caplog.text  # it ran: nothing was missed
    await second.on_stop()


async def test_a_once_missed_is_said_and_runs_nothing(caplog: pytest.LogCaptureFixture) -> None:
    at = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    agent = built(scheduled({"type": "once", "at": at}))
    await agent.on_start()
    await until(lambda: "its schedule's one moment has passed: no run" in caplog.text)
    assert Published.sent == []
    await agent.on_stop()


async def test_the_last_tick_counts_for_the_schedule_it_was_of(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    given = ticking(monkeypatch, 0)
    at = datetime.now(UTC) - timedelta(minutes=5)
    same, other = built(scheduled(EVERY_HOUR)), built(scheduled({**EVERY_HOUR, "seconds": 60}))
    for agent in (same, other):
        agent.persist(TICK_KEY, {"schedule": EVERY_HOUR, "at": at.isoformat()})
        await agent.on_start()
        await asyncio.sleep(0)
        await agent.on_stop()
    assert given == [at, None]


async def test_one_tick_waits_for_a_slot_and_those_after_it_are_skipped(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    skipped = 2
    _ = ticking(monkeypatch, SLOTS + 1 + skipped)
    agent = built(scheduled(EVERY_HOUR, concurrency=SLOTS))
    held = holding(agent)
    await agent.on_start()
    said = "skipped a scheduled run: one waits already"
    await until(lambda: caplog.text.count(said) == skipped)
    assert (held.waiting, len(agent.runs())) == (SLOTS, SLOTS + 1)  # the third tick waits
    with pytest.raises(BusyError):
        _ = agent.start_run({"id": "asked", "text": "now"})  # the slots are all runs' together
    held.go.set()
    await until(lambda: len(outputs()) == SLOTS + 1)
    await agent.on_stop()


async def test_stopping_the_agent_keeps_the_run_going_and_the_one_waiting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = ticking(monkeypatch, 2)
    agent = built(scheduled(EVERY_HOUR))
    held = holding(agent)
    await agent.on_start()
    await until(lambda: (held.waiting, len(agent.runs())) == (1, SLOTS))
    await agent.on_stop()
    assert [record["input"] for record in agent.runs().values()] == [DRAFT, DRAFT]
    second = built(scheduled(EVERY_HOUR))
    second.persist(RUNS_KEY, agent.runs())
    await second.on_start()
    await until(lambda: len(outputs()) >= SLOTS)  # resumed, as any run is
    await second.on_stop()


async def test_a_scheduled_run_is_stopped_for_good_as_a_started_one_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = ticking(monkeypatch, 1)
    agent = built(scheduled(EVERY_HOUR))
    held = holding(agent)
    await agent.on_start()
    await until(lambda: held.waiting == 1)
    [run_id] = agent.runs()
    assert agent.stop_run(run_id)
    await until(lambda: agent.runs() == {})
    await until(lambda: obj(Published.sent[-1][1])["event"] == "done")
    assert obj(Published.sent[-1][1])["outcome"] == "stopped"
    assert not agent.stop_run(run_id)
    await agent.on_stop()


async def test_a_tick_that_cannot_start_a_run_is_logged_and_the_schedule_goes_on(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    _ = ticking(monkeypatch, SLOTS)
    raw = read(REVIEW)
    put(raw, "agent.schedule", EVERY_HOUR)
    drop(raw, "agent.input_schema")
    drop(raw, "agent.output")  # it takes {}, as a schedule with no input gives
    agent = built(waldiez.build(raw), model=False)
    await agent.on_start()
    await until(lambda: caplog.text.count("a scheduled run could not start") == SLOTS)
    await agent.on_stop()


async def test_a_schedule_that_breaks_is_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def ticks(_spec: object, _last: object) -> AsyncIterator[datetime]:
        raise OSError

    monkeypatch.setattr(timer_module, "ticks", ticks)
    agent = built(scheduled(EVERY_HOUR))
    with caplog.at_level(logging.ERROR):
        await agent.on_start()
        await until(lambda: "its schedule stopped: no more runs from it" in caplog.text)
    await agent.on_stop()


async def test_an_agent_never_started_stops_with_nothing_to_cancel() -> None:
    await built(scheduled(EVERY_HOUR)).on_stop()


def test_a_cron_expression_wactorz_cannot_read_refuses_the_agent() -> None:
    _ = built(scheduled({"type": "cron", "expr": "0 17 * * *"}))
    with pytest.raises(FlowError, match="this flow's schedule cannot run here") as caught:
        _ = built(scheduled({"type": "cron", "expr": "every day"}))
    assert [p.pointer for p in caught.value.problems] == ["/agent/schedule"]


async def test_a_flow_spawned_as_data_keeps_its_schedule(monkeypatch: pytest.MonkeyPatch) -> None:
    _ = ticking(monkeypatch, 1)
    raw = read(REVIEW)
    put(raw, "agent.schedule", EVERY_HOUR)
    put(raw, "agent.schedule_input", DRAFT)
    agent = built(FlowRunner, options={"flow": raw})
    await agent.on_start()
    await until(lambda: outputs() != [])
    await agent.on_stop()
