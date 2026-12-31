# SPDX-License-Identifier: Apache-2.0
"""Debug runs: stops, stepping, breakpoints, snapshots, and replaying a recorded run."""

import asyncio
import random
from dataclasses import dataclass, field

import pytest
from pydantic import JsonValue
from typing_extensions import override

import waldiez
from tests.clock import on_a_jumping_clock
from tests.conftest import HERE, put, read
from tests.scripted import Scripted
from tests.test_engine import conv, flow_of
from waldiez.engine import ChooseRequest, Engine, Reply, SpeakRequest, SummaryRequest
from waldiez.engine.debug import (
    Breakpoint,
    BreakpointError,
    Debugger,
    OnCondition,
    RunView,
    Snapshot,
    Stepper,
    Stop,
    breakpoint_of,
)
from waldiez.engine.journal import Journal, JournalRuntime, ReplayEndedError, replay
from waldiez.flow.model import Always, ByModel, Flow, JsonObject, Summary

R = Reply
REVIEW = HERE / "flows" / "review.waldiez"


def review(edit: JsonObject | None = None) -> Flow:
    raw = read(REVIEW)
    for path, value in (JsonObject() if edit is None else edit).items():
        put(raw, path, value)
    return waldiez.load(raw).flow


def drafts() -> Scripted:
    """The writer drafts twice; the critic asks once, then approves."""
    return Scripted({"writer": [R("v1"), R("v2")], "critic": [R("too long"), R("APPROVED")]})


def engine(
    flow: Flow, runtime: Scripted | JournalRuntime, debugger: Debugger | None = None
) -> Engine:
    return Engine(flow, runtime, rng=random.Random(0), debugger=debugger)  # noqa: S311  # seeded


@dataclass
class Recorder:
    """A debugger that never holds the run: every stop, and a snapshot at each."""

    stops: list[Stop] = field(default_factory=list[Stop])
    snapshots: list[Snapshot] = field(default_factory=list[Snapshot])

    async def stop(self, at: Stop, run: RunView, /) -> None:
        self.stops.append(at)
        self.snapshots.append(run.snapshot())


def where(stop: Stop) -> tuple[str, str, str, str | None]:
    return (stop.kind, stop.speaker, stop.why, stop.transition)


async def test_a_run_stops_at_each_start_turn_transition_and_end() -> None:
    recorder = Recorder()
    outcome = await engine(review(), drafts(), recorder).run({"text": "a draft"})
    assert outcome.result == "v2"
    assert [where(s) for s in recorder.stops] == [
        ("start", "writer", "start", None),
        ("turn", "writer", "start", None),
        ("turn", "critic", "default", None),
        ("turn", "writer", "default", None),
        ("turn", "critic", "default", None),
        ("transition", "critic", "transition approved", "approved"),
        ("end", "critic", "approved", None),
    ]
    assert [s.turn for s in recorder.stops] == [0, 0, 1, 2, 3, 4, 4]
    [review_now] = recorder.snapshots[2].open
    assert [(e.kind, e.speaker, e.text) for e in review_now.history] == [
        ("start", "", "Improve this draft:\n\na draft"),
        ("turn", "writer", "v1"),
    ]
    assert recorder.snapshots[-1].to_json()["stop"] == {
        "kind": "end",
        "conversation": "review",
        "depth": 0,
        "turn": 4,
        "speaker": "critic",
        "why": "approved",
        "transition": None,
    }


async def test_a_snapshot_shows_every_open_conversation_outermost_first() -> None:
    to_inner: JsonValue = {"kind": "conversation", "conversation": "inner", "message": "go"}
    flow = waldiez.load(
        flow_of({"outer": conv(["a"], {"default": to_inner}), "inner": conv(["b"], max_turns=1)})
    ).flow
    recorder = Recorder()
    runtime = Scripted({"a": [R("a")], "b": [R("b")]})
    _ = await engine(flow, runtime, recorder).run({"text": "go"})
    inner_turn = next(i for i, s in enumerate(recorder.stops) if s.speaker == "b")
    snapshot = recorder.snapshots[inner_turn]
    assert [(c.conversation, c.depth) for c in snapshot.open] == [("outer", 0), ("inner", 1)]
    assert [c.conversation for c in recorder.snapshots[-1].open] == ["outer"]  # inner closed


class Held:
    """A stepper's pauses, as a test waits for them."""

    def __init__(self, stepper: Stepper) -> None:
        """Hear ``stepper``'s pauses."""
        self.pauses: asyncio.Queue[Snapshot] = asyncio.Queue()
        stepper.on_pause = self.pauses.put

    async def next(self) -> Stop:
        return (await asyncio.wait_for(self.pauses.get(), 1)).stop


async def test_a_debug_run_is_held_at_its_first_stop_and_steps_from_there() -> None:
    stepper = Stepper()
    held = Held(stepper)
    running = asyncio.create_task(engine(review(), drafts(), stepper).run({"text": "a draft"}))
    assert where(await held.next()) == ("start", "writer", "start", None)
    assert stepper.paused is not None
    stepper.step()
    assert where(await held.next()) == ("turn", "writer", "start", None)
    stepper.step()
    assert where(await held.next()) == ("turn", "critic", "default", None)
    stepper.go()  # no breakpoints: to the end
    assert (await running).result == "v2"
    assert stepper.paused is None


async def test_breakpoints_hold_the_run_where_they_match() -> None:
    flow = review()
    points: list[Breakpoint] = [
        breakpoint_of({"on": "participant", "participant": "critic"}, flow),
        breakpoint_of(
            {"on": "transition", "conversation": "review", "transition": "approved"}, flow
        ),
        breakpoint_of({"on": "conversation", "conversation": "review", "at": "end"}, flow),
    ]
    stepper = Stepper(points, stepping=False)
    held = Held(stepper)
    running = asyncio.create_task(engine(flow, drafts(), stepper).run({"text": "a draft"}))
    found: list[tuple[str, str, str, str | None]] = []
    for _ in range(4):
        found.append(where(await held.next()))
        stepper.go()
    assert (await running).result == "v2"
    assert found == [
        ("turn", "critic", "default", None),
        ("turn", "critic", "default", None),
        ("transition", "critic", "transition approved", "approved"),
        ("end", "critic", "approved", None),
    ]


async def test_a_condition_breakpoint_reads_the_run_as_routing_would() -> None:
    flow = review()
    after_critic = breakpoint_of(
        {"on": "condition", "condition": {"kind": "from", "participant": "critic"}}, flow
    )
    asked_again = breakpoint_of(
        {
            "on": "condition",
            "conversation": "review",
            "condition": {"kind": "text_contains", "text": "too long"},
        },
        flow,
    )
    elsewhere = OnCondition(on="condition", condition=Always(kind="always"), conversation="other")
    for point, expected in ((after_critic, 1), (asked_again, 1), (elsewhere, 0)):
        stepper = Stepper([point], stepping=False)
        held = Held(stepper)
        running = asyncio.create_task(engine(flow, drafts(), stepper).run({"text": "a draft"}))
        pauses = 0
        while not running.done():
            try:
                stop = await asyncio.wait_for(held.pauses.get(), 0.05)
            except TimeoutError:
                continue
            assert (stop.stop.kind, stop.stop.speaker) == ("turn", "writer")  # critic just spoke
            pauses += 1
            stepper.go()
        assert (await running).result == "v2"
        assert pauses == expected


async def test_pause_stops_at_the_next_stop() -> None:
    stepper = Stepper(stepping=False)
    stepper.pause()
    held = Held(stepper)
    running = asyncio.create_task(engine(review(), drafts(), stepper).run({"text": "a draft"}))
    assert (await held.next()).kind == "start"
    stepper.go()
    assert (await running).result == "v2"


@on_a_jumping_clock
async def test_time_held_is_not_counted_against_a_conversations_timeout() -> None:
    class Yielding(Scripted):
        """One whose turns take time, as a model's do: a deadline that is past then ends them."""

        @override
        async def speak(self, request: SpeakRequest) -> Reply:
            await asyncio.sleep(0.01)
            return await super().speak(request)

    flow = review({"conversations.review.timeout_s": 0.2})
    stepper = Stepper()
    held = Held(stepper)
    runtime = Yielding(drafts().script)
    running = asyncio.create_task(engine(flow, runtime, stepper).run({"text": "a draft"}))
    # At the start, which has no deadline yet; then, at a turn, longer than the 0.2s it has;
    # then two that add up past it too.
    for hold_s in (0.5, 0.5, 0.15, 0.15):
        _ = await held.next()
        await asyncio.sleep(hold_s)
        stepper.step()
    stepper.go()
    outcome = await running
    assert (outcome.result, outcome.failure) == ("v2", None)


@pytest.mark.parametrize(
    ("data", "problem"),
    [
        ({"on": "speaker"}, "not a breakpoint: "),
        ("stop here", "not a breakpoint: /: "),
        ({"on": "participant"}, "not a breakpoint: participant.participant: Field required"),
        ({"on": "participant", "participant": "editor"}, "no participant 'editor'"),
        ({"on": "conversation", "conversation": "draft"}, "no conversation 'draft'"),
        (
            {"on": "transition", "conversation": "review", "transition": "rejected"},
            "no transition 'review/rejected'",
        ),
        ({"on": "condition", "condition": {"kind": "sometimes"}}, "not a breakpoint: "),
    ],
)
def test_a_breakpoint_the_flow_cannot_have_is_refused(data: JsonValue, problem: str) -> None:
    with pytest.raises(BreakpointError, match=problem):
        _ = breakpoint_of(data, review())


async def test_a_recorded_run_replays_with_no_runtime() -> None:
    journal = Journal()
    live = drafts()
    recorded = Recorder()
    first = await engine(review(), JournalRuntime(live, journal), recorded).run({"text": "a draft"})
    again = Recorder()
    second = await engine(review(), replay(journal), again).run({"text": "a draft"})
    assert second == first
    assert again.stops == recorded.stops
    assert len(live.requests) == len(recorded.stops) - 3  # its turns; the replay asked none


async def test_a_replay_past_its_recording_says_where_it_ends() -> None:
    journal = Journal()
    _ = await engine(review(), JournalRuntime(drafts(), journal)).run({"text": "a draft"})
    unfinished = Journal(entries=journal.entries[:2])
    with pytest.raises(ReplayEndedError, match="the recording ends at step 2, where the run asked"):
        _ = await engine(review(), replay(unfinished)).run({"text": "a draft"})


async def test_a_replay_ends_wherever_the_recording_does() -> None:
    by_model = ByModel(model="default")
    pick = ChooseRequest("review", ("writer",), by_model, {"writer": ""}, None, (), {})
    with pytest.raises(ReplayEndedError, match="at step 0, where the run asked to choose"):
        _ = await replay(Journal()).choose(pick)
    summary = SummaryRequest("review", Summary(), (), {})
    with pytest.raises(ReplayEndedError, match="at step 0, where the run asked to summarize"):
        _ = await replay(Journal()).summarize(summary)


async def test_a_stepper_holds_the_run_with_nobody_listening() -> None:
    stepper = Stepper()
    running = asyncio.create_task(engine(review(), drafts(), stepper).run({"text": "a draft"}))
    while stepper.paused is None:  # noqa: ASYNC110  # the run under test sets it
        await asyncio.sleep(0.005)
    assert stepper.paused.stop.kind == "start"
    stepper.go()
    assert (await running).result == "v2"
