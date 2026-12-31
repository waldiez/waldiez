# SPDX-License-Identifier: Apache-2.0
"""A flow agent whose flow runs on LangGraph: resumed, recorded and stepped, as natively."""

import asyncio

import pytest

from tests.conftest import Published, obj
from tests.test_agent_ag2 import DRAFT, approved, on
from tests.test_agent_debug import finished, paused
from tests.test_resume import Operated, answer, asked, events, fresh_book
from waldiez.agent import RUNS_KEY

__all__ = ["fresh_book"]  # the fixture that empties the question book, used here too


async def test_a_run_on_langgraph_goes_as_on_the_native_engine() -> None:
    assert await approved(on("langgraph")) == await approved(on("wactorz"))


async def test_a_run_cut_off_is_resumed_and_asks_nobody_twice() -> None:
    first = on("langgraph")
    running = asyncio.create_task(first.run(DRAFT))
    await asked()
    _ = running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    kept = first.runs()
    [run_id] = kept
    answer(1, "APPROVED")
    second = on("langgraph")
    second.persist(RUNS_KEY, kept)
    assert await second.resume_runs() == [run_id]
    _ = await asyncio.gather(*second.detached)
    assert len(Operated.book) == 1
    assert ("drafts/reviewed", {"id": "d-1", "text": "v1"}) in Published.sent
    assert [e["seq"] for e in events(run_id)] == [1, 2, 3, 4, 5, 6]  # none sent twice


async def test_a_run_is_recorded_and_its_replay_stepped() -> None:
    agent = on("langgraph")
    _ = await approved(agent)
    [record] = agent.recorded()
    replayed = agent.debug({}, [], replaying=str(record["run"]))
    [first] = await paused(replayed, 1)
    assert obj(first["stop"])["kind"] == "start"
    agent.debug_runs[replayed].stepper.step()
    [_, second] = await paused(replayed, 2)
    assert (obj(second["stop"])["kind"], obj(second["stop"])["speaker"]) == ("turn", "writer")
    agent.debug_runs[replayed].stepper.go()
    await finished(agent, replayed)
    assert events(replayed)[-1]["outcome"] == "success"
