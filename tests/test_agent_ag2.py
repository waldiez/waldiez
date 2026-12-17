# SPDX-License-Identifier: Apache-2.0
"""A flow agent whose flow runs on AG2: its runs, people and actors, and what needs a journal."""

import asyncio
from typing import TYPE_CHECKING

import pytest

from tests.conftest import Published, obj
from tests.test_resume import (
    SCRIPT,
    Operated,
    agent_of,
    answer,
    approval,
    asked,
    events,
    fresh_book,
    nth,
)
from waldiez.agent import RUNS_KEY, FlowAgent, NoSteppingError, run_of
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


async def test_a_run_on_ag2_goes_as_on_the_native_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(SCRIPT, "[editor]: revise", "v2")  # how AG2 shows the model who spoke
    output, said = await approved(on("ag2"))
    assert output == {"id": "d-1", "text": "v2"}
    assert (output, said) == await approved(on("wactorz"))


async def test_an_actor_is_asked_on_ag2() -> None:
    Operated.replies = {"uptime": {"up": True}}
    assert await on("ag2", ACTOR).run(DRAFT) == {"id": "d-1", "text": "v1"}
    assert Operated.sent == [("uptime", {"text": "v1"})]


async def test_a_run_that_ended_is_neither_kept_nor_recorded() -> None:
    Operated.replies = {"uptime": "fine"}
    agent = on("ag2", ACTOR)
    _ = await agent.run(DRAFT)
    assert (agent.runs(), agent.recorded()) == ({}, [])


def test_a_run_on_ag2_is_not_stepped() -> None:
    with pytest.raises(NoSteppingError, match="a run on the AG2 engine cannot be stepped yet"):
        _ = on("ag2").debug(DRAFT, [])


async def test_a_run_stopped_for_good_is_told_so_and_its_question_closed() -> None:
    agent = on("ag2")
    run_id = agent.start_run(DRAFT)
    await asked()
    assert agent.stop_run(run_id)
    _ = await asyncio.gather(*agent.detached, return_exceptions=True)
    assert agent.runs() == {}
    assert events(run_id)[-1]["outcome"] == "stopped"
    assert not nth(1).open


async def test_a_run_cut_off_is_told_as_stopped_when_the_agent_starts_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = on("ag2")
    running = asyncio.create_task(first.run(DRAFT))
    await asked()
    _ = running.cancel()
    _ = await asyncio.gather(running, return_exceptions=True)
    kept = first.runs()
    [run_id] = kept
    before = events(run_id)
    assert before[-1]["event"] == "speaking"  # the editor's turn: nothing said of the stop yet

    async def started(_self: object) -> None:
        pass

    monkeypatch.setattr("wactorz.agents.function_agent.FunctionAgent.on_start", started)
    second = on("ag2")
    second.persist(RUNS_KEY, kept)
    await second.on_start()
    assert (second.runs(), second.detached) == ({}, ())
    [done] = events(run_id)[len(before) :]
    assert (done["event"], done["outcome"]) == ("done", "stopped")
    assert done["reason"] == "the agent stopped during it, and a run on AG2 is not resumed"
    assert done["seq"] == len(before) + 1
    assert not nth(1).open
    assert [obj(p) for t, p in Published.sent if t == "drafts/reviewed"] == []
