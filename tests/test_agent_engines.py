# SPDX-License-Identifier: Apache-2.0
"""A flow agent whose flow runs on AG2 or LangGraph: resumed, recorded and stepped, as natively."""

import asyncio
from typing import TYPE_CHECKING

import pytest

from tests.conftest import Published, obj
from tests.test_agent_debug import finished, paused
from tests.test_resume import (
    Operated,
    agent_of,
    answer,
    approval,
    asked,
    events,
    fresh_book,
    nth,
)
from waldiez.agent import RUNS_KEY, FlowAgent, run_of
from waldiez.flow.model import JsonObject

if TYPE_CHECKING:
    from pydantic import JsonValue

__all__ = ["fresh_book"]  # the fixture that empties the question book, used here too

#: The review's input.
DRAFT: JsonObject = {"id": "d-1", "text": "a draft"}
#: An actor in the editor's place.
ACTOR: JsonObject = {
    "participants.editor": {"kind": "agent", "name": "status", "actor": "uptime", "timeout_s": 5},
    "conversations.review.max_turns": 2,
}


def on(engine: str, edit: JsonObject | None = None) -> FlowAgent:
    """The approval flow's agent on ``engine``, with ``edit``."""
    return agent_of(approval({"engine": engine, **({} if edit is None else edit)}))


def told(run: str) -> list[JsonObject]:
    """The run's events, with neither its id nor what they cost."""
    left_out = {"run", "cost_usd", "total_cost_usd"}
    return [{k: v for k, v in e.items() if k not in left_out} for e in events(run)]


async def approved(agent: FlowAgent) -> tuple["JsonValue", list[JsonObject]]:
    """A run whose editor asks for a revision, then approves: its output and its events."""
    Operated.book = {}
    running = asyncio.create_task(agent.run(DRAFT))
    await asked()
    [run_id] = agent.runs()
    answer(1, "revise")
    await asked(2)
    assert [run_of(qid) for qid in Operated.book] == [run_id, run_id]
    answer(2, "APPROVED")
    return await running, told(run_id)


@pytest.mark.parametrize("engine", ["ag2", "langgraph"])
async def test_an_actor_is_asked(engine: str) -> None:
    Operated.replies = {"uptime": {"up": True}}
    assert await on(engine, ACTOR).run(DRAFT) == {"id": "d-1", "text": "v1"}
    assert Operated.sent == [("uptime", {"text": "v1"})]


@pytest.mark.parametrize("engine", ["ag2", "langgraph"])
async def test_a_run_stopped_for_good_is_told_so_and_its_question_closed(engine: str) -> None:
    agent = on(engine)
    run_id = agent.start_run(DRAFT)
    await asked()
    assert agent.stop_run(run_id)
    _ = await asyncio.gather(*agent.detached, return_exceptions=True)
    assert agent.runs() == {}
    assert events(run_id)[-1]["outcome"] == "stopped"
    assert not nth(1).open


@pytest.mark.parametrize("engine", ["ag2", "langgraph"])
async def test_a_run_goes_as_on_the_native_engine(engine: str) -> None:
    assert await approved(on(engine)) == await approved(on("wactorz"))


@pytest.mark.parametrize("engine", ["ag2", "langgraph"])
async def test_a_run_cut_off_is_resumed_and_asks_nobody_twice(engine: str) -> None:
    first = on(engine)
    running = asyncio.create_task(first.run(DRAFT))
    await asked()
    _ = running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    kept = first.runs()
    [run_id] = kept
    answer(1, "APPROVED")
    second = on(engine)
    second.persist(RUNS_KEY, kept)
    assert await second.resume_runs() == [run_id]
    _ = await asyncio.gather(*second.detached)
    assert len(Operated.book) == 1
    assert ("drafts/reviewed", {"id": "d-1", "text": "v1"}) in Published.sent
    assert [e["seq"] for e in events(run_id)] == [1, 2, 3, 4, 5, 6]  # none sent twice


@pytest.mark.parametrize("engine", ["ag2", "langgraph"])
async def test_a_run_is_recorded_and_its_replay_stepped(engine: str) -> None:
    agent = on(engine)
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
