# SPDX-License-Identifier: Apache-2.0
"""The AG2 engine's runs: sub-conversations, deadlines, the run's turn cap; each as natively.

Each flow is run on both engines with the same scripts: the events, results and
output must be the same.
"""

from collections.abc import Mapping

import pytest

from tests.ag2_scripted import Line, Scripts, scripted
from tests.conftest import put
from tests.test_ag2 import doc
from waldiez.engine.core import FlowOutcome
from waldiez.flow.model import JsonObject

#: The writer's turns call the sub-conversation; the critic's go round.
CALLS = "call"
#: What a slow model takes, past every deadline here.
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


async def on_both(raw: JsonObject, lines: Mapping[str, list[Line]]) -> tuple[Scripts, FlowOutcome]:
    """``raw`` run on AG2 and natively on the same scripts: the AG2 run, the same as native's."""
    native = scripted(raw, lines)
    expected = await native.native().run({"text": "bees"})
    run = scripted(raw, lines)
    outcome = await run.engine().run({"text": "bees"})
    assert run.said() == native.said()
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
    assert run.llms["critic"].calls[0][-1]["content"] == "[start]: about v1"  # AG2's label
    assert outcome.output != {}
    shown = str(run.llms["writer"].calls[-1])
    assert "[Check]: ok" in shown  # the result, as AG2 shows the agent that stands for it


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


async def test_a_deadline_ends_its_conversation_and_the_sub_conversation_it_runs() -> None:
    raw = calling({"kind": "conversation", "conversation": "d"}, timeout_s=SHORT * 2)
    put(raw, "conversations.c.timeout_s", SHORT)
    run, _ = await on_both(raw, {"writer": ["v1"], "critic": [{"text": "late", "wait": SLOW}]})
    ends = [(e["conversation"], e["reason"]) for e in run.said() if e["event"] == "end"]
    assert ends == [("d", "timeout"), ("c", "timeout")]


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
