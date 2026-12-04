# SPDX-License-Identifier: Apache-2.0
"""The limits on a flow agent's debug runs: how many at once, and how long at one pause."""

import asyncio
from typing import ClassVar

import pytest

import waldiez
from tests.conftest import Published, obj
from tests.test_agent import REVIEW, built
from tests.test_agent_debug import DRAFT, events, finished, paused
from waldiez.agent import DebugLimitError, DebugRun
from waldiez.engine.debug import Snapshot, Stepper, Stop


async def test_a_debug_run_held_too_long_at_one_pause_is_stopped_and_says_why() -> None:
    class HoldsBriefly(Published):
        DEBUG_HOLD_S: ClassVar[float] = 0.05

    agent = built(waldiez.build(REVIEW), mixin=HoldsBriefly)
    run = agent.debug(DRAFT, [])
    _ = await paused(run, 1)
    agent.debug_runs[run].stepper.step()  # a step in time: the next pause has a limit of its own
    _ = await paused(run, 2)
    await finished(agent, run)
    [*_, done] = events(run)
    assert (done["event"], done["outcome"]) == ("done", "stopped")
    assert done["reason"] == "held at one pause for longer than 0.05 s"
    assert [r["run"] for r in agent.recorded()] == []  # stopped, so never recorded


async def test_with_no_hold_limit_a_paused_run_is_held_until_stopped() -> None:
    class HoldsForever(Published):
        DEBUG_HOLD_S: ClassVar[float] = 0

    agent = built(waldiez.build(REVIEW), mixin=HoldsForever)
    run = agent.debug(DRAFT, [])
    _ = await paused(run, 1)
    await asyncio.sleep(0.05)
    assert run in agent.debug_runs
    agent.debug_runs[run].stop()
    await finished(agent, run)
    assert events(run)[-1]["reason"] == "stopped"


async def test_a_pause_left_before_its_limit_is_not_stopped_by_it() -> None:
    debug = DebugRun(Stepper())
    debug.task = asyncio.create_task(asyncio.sleep(1))
    left = Snapshot(Stop("start", "review", 0, 0, "", "start"), (), 0.0)
    debug.held(left, 0.01)  # the stepper is not paused there (any more)
    await asyncio.sleep(0.05)
    assert not debug.task.cancelled()
    debug.disarm()
    _ = debug.task.cancel()


async def test_no_more_debug_runs_go_at_once_than_the_agent_allows() -> None:
    class AllowsOne(Published):
        DEBUG_RUNS: ClassVar[int] = 1

    agent = built(waldiez.build(REVIEW), mixin=AllowsOne)
    first = agent.debug(DRAFT, [])
    with pytest.raises(DebugLimitError, match="1 debug runs are going, as many as this agent"):
        _ = agent.debug(DRAFT, [])
    agent.debug_runs[first].stop()
    await finished(agent, first)
    second = agent.debug(DRAFT, [])  # room again once one has ended
    agent.debug_runs[second].stop()
    await finished(agent, second)


async def test_with_no_limit_any_number_of_debug_runs_go() -> None:
    class Unlimited(Published):
        DEBUG_RUNS: ClassVar[int] = 0

    agent = built(waldiez.build(REVIEW), mixin=Unlimited)
    runs = [agent.debug(DRAFT, []) for _ in range(6)]
    assert (len(agent.debug_runs), agent.debug_runs.full) == (6, False)
    await agent.on_stop()
    assert agent.debug_runs == {}
    assert len(runs) == len(set(runs))


async def test_a_pause_is_told_without_the_histories() -> None:
    agent = built(waldiez.build(REVIEW))
    run = agent.debug(DRAFT, [])
    _ = await paused(run, 1)
    agent.debug_runs[run].stepper.step()
    [_, at_turn] = await paused(run, 2)
    told = at_turn["open"]
    assert isinstance(told, list)
    assert [sorted(obj(c)) for c in told] == [
        ["context", "conversation", "depth", "speaker", "turn"]
    ]
    snapshot = agent.debug_runs[run].stepper.paused
    assert snapshot is not None
    whole = snapshot.to_json()["open"]  # what the routes give: with the histories
    assert isinstance(whole, list)
    assert "history" in obj(whole[0])
    agent.debug_runs[run].stop()
    await finished(agent, run)
