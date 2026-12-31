# SPDX-License-Identifier: Apache-2.0
"""The AG2 engine's runs: sub-conversations, deadlines, the run's turn cap; each as natively.

Each flow is run on both engines with the same scripts: the events, results and
output must be the same.
"""

import asyncio
import contextlib
from collections.abc import Awaitable, Callable, Mapping
from typing import TYPE_CHECKING, cast

import pytest
from ag2.network import Hub
from ag2.network.client import AgentClient
from ag2.network.envelope import EV_PACKET, Envelope

from tests.ag2_scripted import Line, Scripts, scripted
from tests.clock import on_a_jumping_clock
from tests.conftest import obj, put
from tests.test_ag2 import PERSON, doc
from tests.test_ag2_turns import TOOL, Lookup
from waldiez.engine.ag2 import START, Ag2Engine
from waldiez.engine.core import FlowOutcome
from waldiez.engine.native import NativeRuntime
from waldiez.engine.native.support import UnsupportedTurnError
from waldiez.engine.tools import Toolset
from waldiez.flow.model import JsonObject

if TYPE_CHECKING:
    from pydantic import JsonValue

#: The writer's turns call the sub-conversation; the critic's go round.
CALLS = "call"
#: What a slow model takes, past every deadline here. The tests with deadlines run on a
#: jumping clock (`tests.clock`): no time passes while a quick turn runs, however busy the
#: machine, and a slow wait takes none of the wall clock's.
SLOW = 5.0
#: A deadline that runs out while a slow model answers.
SHORT = 0.2


def calling(then: JsonObject, **sub: "JsonObject | float | str") -> JsonObject:
    """The writer's turns call ``then``: a sub-conversation ``d``, where the critic checks."""
    routing: JsonObject = {
        "transitions": [
            {"id": CALLS, "when": {"kind": "from", "participant": "writer"}, "then": then}
        ],
        "default": {"kind": "round_robin"},
    }
    raw = doc(routing)
    sub_conversation: JsonObject = {
        "name": "Check",
        "participants": ["critic"],
        "start": {"speaker": "critic", "message": "check {input.text}"},
        "routing": {"transitions": [], "default": {"kind": "terminate", "reason": "checked"}},
        **sub,
    }
    put(raw, "conversations.d", sub_conversation)
    return raw


async def on_both(
    raw: JsonObject,
    lines: Mapping[str, list[Line]],
    picks: Mapping[str, list[str]] | None = None,
    tools: Mapping[str, Toolset] | None = None,
    actors: Mapping[str, list[object]] | None = None,
) -> tuple[Scripts, FlowOutcome]:
    """``raw`` run on AG2 and natively on the same scripts: the AG2 run, the same as native's."""
    native = scripted(raw, lines, picks, actors)
    expected = await native.native(tools).run({"text": "bees"})
    run = scripted(raw, lines, picks, actors)
    outcome = await run.engine(tools).run({"text": "bees"})
    assert run.said() == native.said()
    assert run.actors.sent == native.actors.sent
    assert (outcome.result, outcome.output, outcome.failure) == (
        expected.result,
        expected.output,
        expected.failure,
    )
    return run, outcome


@pytest.mark.parametrize(
    "return_to",
    [
        None,
        {"kind": "participant", "participant": "critic"},
        {"kind": "round_robin"},
        {"kind": "stay"},
        {"kind": "initiator"},
        {"kind": "terminate", "reason": "called", "outcome": "failure"},
        {"kind": "conversation", "conversation": "d", "writes": "again"},
    ],
    ids=["caller", "participant", "round_robin", "stay", "initiator", "terminate", "another"],
)
async def test_a_sub_conversation_returns_as_natively(return_to: JsonObject | None) -> None:
    then: JsonObject = {"kind": "conversation", "conversation": "d", "writes": "check"}
    if return_to is not None:
        then["return_to"] = return_to
    lines: dict[str, list[Line]] = {"writer": ["v1", "v2"], "critic": ["ok", "fine", "good"]}
    run, _ = await on_both(calling(then), lines)
    assert any(e["conversation"] == "d" and e["depth"] == 1 for e in run.said())


async def test_a_sub_conversation_has_its_message_and_a_set_and_is_shown_as_its_result() -> None:
    then: JsonObject = {"kind": "conversation", "conversation": "d", "message": "about {last.text}"}
    raw = calling(then)
    put(raw, "conversations.c.routing.transitions.0.set", {"asked": "{last.speaker}"})
    run, outcome = await on_both(raw, {"writer": ["v1", "v2"], "critic": ["ok", "fine"]})
    assert run.llms["critic"].calls[0][-1]["content"] == "about v1"
    assert outcome.output != {}
    shown = str(run.llms["writer"].calls[-1])
    assert "ok" in shown  # the result, posted back


async def test_a_failed_sub_conversation_fails_its_caller() -> None:
    sub: JsonObject = {"default": {"kind": "terminate", "reason": "no", "outcome": "failure"}}
    raw = calling({"kind": "conversation", "conversation": "d"}, routing={**sub, "transitions": []})
    _, outcome = await on_both(raw, {"writer": ["v1"], "critic": ["bad"]})
    assert outcome.failure is not None
    assert outcome.failure.reason == "d: no"


async def test_a_sub_conversation_runs_after_the_last_turn_then_the_cap_ends_it() -> None:
    raw = calling({"kind": "conversation", "conversation": "d"})
    put(raw, "conversations.c.max_turns", 1)
    run, _ = await on_both(raw, {"writer": ["v1"], "critic": ["ok"]})
    assert run.said()[-2]["reason"] == "max_turns"


async def test_a_sequence_and_the_runs_turn_cap_across_it() -> None:
    raw = calling({"kind": "conversation", "conversation": "d"})
    raw["agent"] = {"name": "x", "entry": "d", "then": ["c"], "max_run_turns": 3}
    run, outcome = await on_both(raw, {"writer": ["v1"], "critic": ["ok"]})
    assert outcome.failure is not None
    assert outcome.failure.reason == "max_run_turns"
    assert [e["conversation"] for e in run.said() if e["event"] == "end"] == ["d", "d", "c"]


@on_a_jumping_clock
async def test_a_deadline_ends_its_conversation_and_the_sub_conversation_it_runs() -> None:
    raw = calling({"kind": "conversation", "conversation": "d"}, timeout_s=SHORT * 2)
    put(raw, "conversations.c.timeout_s", SHORT)
    run, _ = await on_both(raw, {"writer": ["v1"], "critic": [{"text": "late", "wait": SLOW}]})
    ends = [(e["conversation"], e["reason"]) for e in run.said() if e["event"] == "end"]
    assert ends == [("d", "timeout"), ("c", "timeout")]
    assert len(asyncio.all_tasks()) == 1  # nothing of AG2's is left running


@on_a_jumping_clock
async def test_a_summary_has_a_deadline_of_its_own() -> None:
    raw = calling({"kind": "terminate", "reason": "done"}, timeout_s=SHORT)
    summary: JsonObject = {"from": "summary", "summary": {"model": "critic"}}
    put(raw, "conversations.c.result", summary)
    put(raw, "conversations.c.timeout_s", SHORT)
    _, outcome = await on_both(raw, {"writer": ["v1"], "critic": [{"text": "s", "wait": SLOW}]})
    assert outcome.failure is not None
    assert outcome.failure.reason == "the summary took longer than timeout_s"


async def test_a_timeout_in_a_turn_is_not_the_conversations() -> None:
    raw = calling({"kind": "terminate", "reason": "done"})
    put(raw, "conversations.c.timeout_s", SLOW)
    for engine in ("native", "ag2"):
        run = scripted(raw, {})
        run.llms["writer"].problem = TimeoutError()
        with pytest.raises(TimeoutError):
            _ = await (run.native() if engine == "native" else run.engine()).run({"text": "x"})
    summary: JsonObject = {"from": "summary", "summary": {"model": "critic"}}
    put(raw, "conversations.c.result", summary)
    run = scripted(raw, {"writer": ["v1"]})
    run.llms["critic"].problem = TimeoutError()
    with pytest.raises(TimeoutError):
        _ = await run.engine().run({"text": "x"})


async def test_a_sub_conversation_whose_rule_no_longer_holds_once_its_set_is_applied() -> None:
    raw = calling({"kind": "conversation", "conversation": "d"})
    once: JsonObject = {"kind": "context_equals", "key": "called", "value": False}
    put(raw, "conversations.c.context", {"called": False})
    put(raw, "conversations.c.routing.transitions.0.when", once)
    put(raw, "conversations.c.routing.transitions.0.set", {"called": True})
    run, _ = await on_both(raw, {"writer": ["v1", "v2"], "critic": ["ok", "fine"]})
    assert [e["conversation"] for e in run.said() if e["event"] == "end"] == ["d", "c"]


def picking(by: JsonObject, among: list[str] | None = None) -> JsonObject:
    """The writer's turns are followed by a pick ``by``; the critic's end the conversation."""
    candidates: list[JsonValue] = ["writer", "critic"] if among is None else list(among)
    routing: JsonObject = {
        "transitions": [
            {
                "id": "done",
                "when": {"kind": "from", "participant": "critic"},
                "then": {"kind": "terminate", "reason": "done"},
            }
        ],
        "default": {"kind": "choose", "among": candidates, "by": by},
    }
    raw = doc(routing)
    put(raw, "participants.critic.description", "Says what is wrong.")
    put(raw, "participants.pat", PERSON)
    put(raw, "tools", {"t": TOOL})
    put(
        raw,
        "participants.fn",
        {"kind": "function", "name": "Fn", "tool": "t", "args": {"q": "say critic"}},
    )
    put(raw, "participants.desk", {"kind": "agent", "name": "Desk", "actor": "desk"})
    return raw


@pytest.mark.parametrize(
    ("by", "among"),
    [
        ({"model": "judge"}, None),
        ({"participant": "critic"}, None),
        ({"participant": "pat"}, None),
        ({"participant": "fn"}, None),
        ({"participant": "desk"}, None),
        ({"random": True}, ["critic"]),
    ],
    ids=["model", "a-model-participant", "a-person", "a-function", "an-actor", "random"],
)
async def test_a_pick_is_asked_as_natively(by: JsonObject, among: list[str] | None) -> None:
    lines: dict[str, list[Line]] = {"writer": ["v1"], "critic": ["critic", "ok"], "pat": ["Critic"]}
    actors: dict[str, list[object]] = {"desk": [" critic\n"]}
    run, outcome = await on_both(
        picking(by, among), lines, {"judge": ["critic"]}, {"t": Lookup()}, actors
    )
    assert outcome.output != {}
    assert [e["speaker"] for e in run.said() if e["event"] == "turn"] == ["writer", "critic"]


async def test_a_pick_that_names_no_one_is_asked_again_as_natively() -> None:
    lines: dict[str, list[Line]] = {"writer": ["v1"], "critic": ["ok"]}
    run, _ = await on_both(picking({"model": "judge"}), lines, {"judge": ["", "**Critic**"]})
    assert [e["speaker"] for e in run.said() if e["event"] == "turn"] == ["writer", "critic"]


async def test_a_pick_not_among_the_candidates_ends_the_conversation() -> None:
    _, outcome = await on_both(picking({"model": "judge"}), {"writer": ["v1"]}, {"judge": ["pat"]})
    assert outcome.failure is not None


async def test_a_sub_conversation_returns_to_a_pick() -> None:
    choose: JsonObject = {"kind": "choose", "among": ["critic"], "by": {"model": "judge"}}
    raw = calling({"kind": "conversation", "conversation": "d", "return_to": choose})
    run, _ = await on_both(
        raw, {"writer": ["v1", "v2"], "critic": ["ok", "fine"]}, {"judge": ["critic"]}
    )
    assert run.pickers["judge"].prompts != []  # after each call, the judge picked


async def test_a_pick_that_cannot_be_made() -> None:
    async def no_answer(_question: object, /) -> str:
        raise TimeoutError

    said: list[list[JsonObject]] = []
    for engine in ("native", "ag2"):
        silent = scripted(picking({"participant": "pat"}), {"writer": ["v1"]})
        silent.people.ask = no_answer  # type: ignore[method-assign]
        on = silent.native() if engine == "native" else silent.engine()
        outcome = await on.run({"text": "x"})  # it fails, as a turn not taken does
        assert outcome.failure is not None
        assert outcome.failure.reason == "Pat did not answer"
        said.append(silent.said())
    assert said[0] == said[1]
    with pytest.raises(UnsupportedTurnError, match="t"):
        _ = (
            await scripted(picking({"participant": "fn"}), {"writer": ["v1"]})
            .engine()
            .run({"text": "x"})
        )
    nobody = scripted(picking({"participant": "pat"}), {"writer": ["v1"]})
    runtime = NativeRuntime(nobody.flow, None, nobody.resolve)
    with pytest.raises(UnsupportedTurnError):
        _ = await Ag2Engine(nobody.flow, runtime).run({"text": "x"})


def losing_its_deadline(monkeypatch: pytest.MonkeyPatch) -> JsonObject:
    """A flow whose deadline comes while AG2 opens its channel, which loses the cancellation.

    Python 3.11's ``asyncio.wait_for``, which AG2 opens it with, can.
    """
    opening = AgentClient.open

    async def losing(self: AgentClient, *given: object, **named: object) -> object:
        channel = await cast("Callable[..., Awaitable[object]]", opening)(self, *given, **named)
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.sleep(SLOW)
        return channel

    monkeypatch.setattr(AgentClient, "open", losing)
    raw = doc({"transitions": [], "default": {"kind": "stay"}}, max_turns=2)
    put(raw, "conversations.c.timeout_s", SHORT)
    return raw


@on_a_jumping_clock
async def test_a_deadline_ag2_loses_still_ends_its_conversation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = scripted(losing_its_deadline(monkeypatch), {"writer": ["v1"]})
    _ = await run.engine().run({"text": "bees"})
    said = [(e["event"], e.get("reason")) for e in run.said()]
    assert said == [("end", "timeout"), ("done", "timeout")]


async def test_a_conversation_has_no_time_limit_of_ag2s_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # AG2 closes a channel after two hours unless told not to, whoever it waits on.
    opened: list[object] = []
    real = AgentClient.open

    async def noted(
        self: AgentClient,
        *,
        type: str,  # noqa: A002  # AG2's name for it
        target: list[str],
        knobs: Mapping[str, "JsonValue"],
        ttl: int | None = None,
    ) -> object:
        channel = await real(self, type=type, target=target, knobs=knobs, ttl=ttl)
        opened.append(channel.metadata.expires_at)
        return channel

    monkeypatch.setattr(AgentClient, "open", noted)
    raw = doc({"transitions": [], "default": {"kind": "round_robin"}}, max_turns=2)
    _ = await scripted(raw, {"writer": ["a"], "critic": ["b"]}).engine().run({"text": "bees"})
    assert opened == [None]


async def test_each_turn_is_a_packet_of_its_speakers_that_ag2_passes_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    posted: list[tuple[str, JsonObject]] = []
    closed: list[str] = []
    sending, closing = AgentClient.send_envelope, Hub.close

    async def noted(self: AgentClient, envelope: Envelope) -> str:
        if envelope.event_type == EV_PACKET:
            posted.append((self.passport.name, envelope.event_data))
        return await sending(self, envelope)

    async def left(self: Hub) -> None:
        closed.extend(channel.close_reason for channel in await self.list_channels())
        await closing(self)

    monkeypatch.setattr(AgentClient, "send_envelope", noted)
    monkeypatch.setattr(Hub, "close", left)
    raw = calling({"kind": "terminate", "reason": "enough"})
    put(raw, "conversations.c.start.speaker", "critic")
    put(raw, "participants.critic.writes", "verdict")
    _ = await scripted(raw, {"critic": ["ok"], "writer": ["v1"]}).engine().run({"text": "bees"})
    said = [
        (who, data["body"], obj(data["routing"])["kind"], obj(data["context_updates"])["set"])
        for who, data in posted
    ]
    assert said == [
        (START, "bees", "handoff", {}),
        ("critic", "ok", "handoff", {"verdict": "ok"}),
        ("writer", "v1", "finish", {"verdict": "ok"}),
    ]
    assert closed == ["enough"]
