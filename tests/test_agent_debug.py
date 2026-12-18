# SPDX-License-Identifier: Apache-2.0
"""A flow agent's debug runs and recorded runs: held, stepped, recorded, replayed."""

import asyncio
from typing import TYPE_CHECKING, ClassVar

import pytest

import waldiez
from tests.conftest import PATIENCE, Published, obj, put, read
from tests.test_agent import REVIEW, Down, built, call
from waldiez.agent import RECORDS_KEY, FlowAgent, InvalidInputError, RecordingError
from waldiez.engine.debug import BreakpointError
from waldiez.flow.model import JsonObject

if TYPE_CHECKING:
    from pydantic import JsonValue

DRAFT: JsonObject = {"id": "d-1", "text": "a draft"}


def events(of: str | None = None) -> list[JsonObject]:
    found = [obj(p) for t, p in Published.sent if t.startswith("extensions/waldiez/")]
    return [e for e in found if of is None or e["run"] == of]


async def paused(run: str, count: int) -> list[JsonObject]:
    """The run's ``paused`` events, once there are ``count`` of them."""
    async with asyncio.timeout(PATIENCE):
        while True:
            found = [e for e in events(run) if e["event"] == "paused"]
            if len(found) >= count:
                return found
            await asyncio.sleep(0.005)


async def finished(agent: FlowAgent, run: str) -> None:
    async with asyncio.timeout(PATIENCE):
        while run in agent.debug_runs:  # noqa: ASYNC110  # the run under test ends itself
            await asyncio.sleep(0.005)


async def test_a_debug_run_is_held_at_its_first_stop_and_told_as_paused() -> None:
    agent = built(waldiez.build(REVIEW))
    run = agent.debug(DRAFT, [])
    [first] = await paused(run, 1)
    assert obj(first["stop"])["kind"] == "start"
    assert first["seq"] == 1  # numbered with its other events
    assert agent.runs() == {}  # never kept to resume
    agent.debug_runs[run].stepper.step()
    [_, second] = await paused(run, 2)
    assert (obj(second["stop"])["kind"], obj(second["stop"])["speaker"]) == ("turn", "writer")
    agent.debug_runs[run].stepper.go()
    await finished(agent, run)
    assert [e["event"] for e in events(run)][-2:] == ["end", "done"]
    assert [
        t for t, _ in Published.sent if not t.startswith("extensions/waldiez/")
    ] == []  # not published
    assert [r["run"] for r in agent.recorded()] == [run]


async def test_a_debug_run_is_checked_before_it_starts() -> None:
    agent = built(waldiez.build(REVIEW))
    with pytest.raises(InvalidInputError):
        _ = agent.debug({"id": 7}, [])
    with pytest.raises(BreakpointError, match="no participant 'editor'"):
        _ = agent.debug(DRAFT, [{"on": "participant", "participant": "editor"}])
    assert agent.debug_runs == {}


async def test_every_finished_run_is_recorded_the_newest_kept() -> None:
    class KeepsTwo(Published):
        RECORDED: ClassVar[int] = 2

    agent = built(waldiez.build(REVIEW), mixin=KeepsTwo)
    for i in range(3):
        _ = await call(agent, {"id": f"d-{i}", "text": "a draft"})
    kept = agent.recorded()
    assert [obj(r["input"])["id"] for r in kept] == ["d-1", "d-2"]
    assert [r["outcome"] for r in kept] == ["success", "success"]
    assert set(kept[0]) == {"run", "outcome", "ended_at", "input", "seed", "flow", "journal"}


async def test_a_run_that_fails_or_breaks_is_recorded_too() -> None:
    raw = read(REVIEW)
    put(raw, "conversations.review.routing.transitions.0.then.outcome", "failure")
    failing = built(waldiez.build(raw))
    _ = await call(failing, DRAFT)
    broken = built(waldiez.build(REVIEW))
    broken.completer = Down()
    with pytest.raises(RuntimeError, match="provider down"):
        _ = await call(broken, DRAFT)
    assert [r["outcome"] for r in failing.recorded()] == ["failure"]
    assert [r["outcome"] for r in broken.recorded()] == ["error"]


async def test_none_are_recorded_when_the_deployment_keeps_none() -> None:
    class KeepsNone(Published):
        RECORDED: ClassVar[int] = 0

    agent = built(waldiez.build(REVIEW), mixin=KeepsNone)
    _ = await call(agent, DRAFT)
    assert agent.recorded() == []
    agent.persist(RECORDS_KEY, {"not": "a list"})
    assert agent.recorded() == []


async def test_a_recorded_run_replays_with_no_model_calls_and_is_not_recorded_again() -> None:
    agent = built(waldiez.build(REVIEW))
    _ = await call(agent, {"id": "d-0", "text": "an earlier draft"})
    Published.sent = []
    _ = await call(agent, DRAFT)
    [_earlier, recorded] = agent.recorded()
    live = [e["text"] for e in events() if e["event"] == "turn"]
    agent.completer = Down()  # a model call would raise
    run = agent.debug({}, [], replaying=str(recorded["run"]))
    assert agent.debug_runs[run].replaying
    agent.debug_runs[run].stepper.go()
    await finished(agent, run)
    assert [e["text"] for e in events(run) if e["event"] == "turn"] == live
    assert len(agent.recorded()) == 2  # noqa: PLR2004  # the two live runs, not the replay


async def test_a_recording_that_is_not_kept_or_of_another_flow_is_refused() -> None:
    agent = built(waldiez.build(REVIEW))
    with pytest.raises(RecordingError, match="no recorded run 'gone' is kept"):
        _ = agent.debug({}, [], replaying="gone")
    other: JsonValue = [{"run": "old", "flow": "another", "journal": [], "input": {}, "seed": 1}]
    agent.persist(RECORDS_KEY, other)
    with pytest.raises(RecordingError, match="run 'old' was recorded on another flow"):
        _ = agent.debug({}, [], replaying="old")


async def test_a_debug_run_that_breaks_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    agent = built(waldiez.build(REVIEW))
    agent.completer = Down()
    run = agent.debug(DRAFT, [])
    _ = await paused(run, 1)
    agent.debug_runs[run].stepper.go()
    await finished(agent, run)
    assert f"debug run {run} broke" in caplog.text


async def test_a_stop_cancels_the_debug_runs() -> None:
    agent = built(waldiez.build(REVIEW))
    run = agent.debug(DRAFT, [])
    _ = await paused(run, 1)
    task = agent.debug_runs[run].task
    await agent.on_stop()
    assert task.cancelled()
    assert agent.debug_runs == {}
    # told as done, so whoever follows it does not wait for it
    [*_, done] = events(run)
    assert (done["event"], done["outcome"], done["seq"]) == ("done", "stopped", 2)
    assert (done["conversation"], done["output"]) == (None, None)
