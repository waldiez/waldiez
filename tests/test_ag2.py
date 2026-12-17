# SPDX-License-Identifier: Apache-2.0
"""The AG2 engine: routing as AG2's graph, people, ends, and what it runs."""

from typing import TYPE_CHECKING, cast

import pytest
from ag2.events import ModelMessage, ModelRequest, ModelResponse, TextInput, ToolCallsEvent
from ag2.exceptions import FilesAPIUnsupportedError

import waldiez
from tests.ag2_scripted import Line, People, Scripted, scripted
from tests.conftest import put
from waldiez.engine.ag2.calls import ActorConfig, FunctionConfig
from waldiez.engine.ag2.detours import DetourConfig
from waldiez.engine.ag2.graph import EMPTY, ended
from waldiez.engine.ag2.models import (
    CompleterConfig,
    Meter,
    Now,
    PersonConfig,
    chat,
)
from waldiez.engine.engines import unsupported_on
from waldiez.engine.native import Question
from waldiez.engine.native.support import UnsupportedTurnError
from waldiez.flow.model import (
    AgentParticipant,
    FunctionParticipant,
    HumanParticipant,
    JsonObject,
)

if TYPE_CHECKING:
    from pydantic import JsonValue

    from waldiez.engine.tools import Toolset

WRITER: JsonObject = {"kind": "llm", "name": "Writer", "prompt": "Write on {input.text}."}
CRITIC: JsonObject = {"kind": "llm", "name": "Critic", "prompt": ["Critique", "{last.text}"]}
PERSON: JsonObject = {"kind": "human", "name": "Pat"}


def doc(routing: JsonObject, **conv: "JsonValue") -> JsonObject:
    """A flow of a writer and a critic, the writer first, routed by ``routing``."""
    conversation: JsonObject = {
        "participants": ["writer", "critic"],
        "start": {"speaker": "writer", "message": "{input.text}"},
        "routing": routing,
        "max_turns": 4,
        **conv,
    }
    return {
        "schema": 1,
        "id": "ag2-test",
        "name": "AG2 test",
        "participants": {"writer": dict(WRITER), "critic": dict(CRITIC)},
        "conversations": {"c": conversation},
        "agent": {"name": "ag2-test", "entry": "c"},
    }


def turns(said: list[JsonObject]) -> list[tuple["JsonValue", "JsonValue"]]:
    return [(e["speaker"], e["text"]) for e in said if e["event"] == "turn"]


EVERY_OTHER: JsonObject = {
    "transitions": [
        {
            "id": "back",
            "when": {"kind": "from", "participant": "critic"},
            "then": {"kind": "initiator"},
        }
    ],
    "default": {"kind": "round_robin"},
}


async def test_the_words_of_a_turn_route_it() -> None:
    routing: JsonObject = {
        "transitions": [
            {
                "id": "done",
                "when": {
                    "kind": "all",
                    "of": [
                        {"kind": "text_contains", "text": "LGTM", "case_sensitive": True},
                        {"kind": "not", "condition": {"kind": "text_equals", "text": "no"}},
                    ],
                },
                "then": {"kind": "terminate", "reason": "approved"},
            },
            {
                "id": "again",
                "when": {"kind": "any", "of": [{"kind": "text_contains", "text": "redo"}]},
                "then": {"kind": "stay"},
            },
        ],
        "default": {"kind": "round_robin"},
    }
    run = scripted(doc(routing), {"writer": ["draft"], "critic": ["REDO it", "lgtm", "LGTM"]})
    outcome = await run.engine().run({"text": "bees"})
    assert turns(run.said()) == [
        ("writer", "draft"),
        ("critic", "REDO it"),
        ("critic", "lgtm"),
        ("writer", "draft"),
    ]
    assert run.said()[-2]["reason"] == "max_turns"
    assert outcome.output == {"result": "draft"}
    run = scripted(doc(routing), {"critic": ["LGTM"]})
    _ = await run.engine().run({"text": "bees"})
    assert run.said()[-1] == {
        "event": "done",
        "outcome": "success",
        "conversation": "c",
        "reason": "approved",
        "output": {"result": "LGTM"},
    }


async def test_the_context_routes_and_a_terminate_may_fail() -> None:
    routing: JsonObject = {
        "transitions": [
            {
                "id": "stop",
                "when": {"kind": "context_equals", "key": "mode.strict", "value": True},
                "then": {"kind": "terminate", "outcome": "failure"},
            }
        ],
    }
    run = scripted(doc(routing, context={"mode": {"strict": True}}), {"writer": ["one"]})
    outcome = await run.engine().run({"text": "bees"})
    assert outcome.failure is not None
    assert outcome.output == {"error": {"conversation": "c", "reason": "terminate"}}
    end = run.said()[-2]
    assert (end["reason"], end["outcome"], end["context"]) == (
        "terminate",
        "failure",
        {"mode": {"strict": True}},
    )


async def test_no_route_ends_it_and_a_participant_gives_the_result() -> None:
    run = scripted(doc({}, result={"from": "participant", "participant": "critic"}), {})
    outcome = await run.engine().run({"text": "bees"})
    assert [e["event"] for e in run.said()] == ["speaking", "turn", "end", "done"]
    assert (run.said()[-1]["reason"], outcome.result) == ("no_route", "")


async def test_an_empty_reply_is_a_turn_and_the_initiator_speaks_again() -> None:
    run = scripted(doc(EVERY_OTHER), {"writer": ["", "second"], "critic": ["ok"]})
    _ = await run.engine().run({"text": "bees"})
    assert turns(run.said()) == [
        ("writer", ""),
        ("critic", "ok"),
        ("writer", "second"),
        ("critic", "ok"),
    ]
    assert run.llms["critic"].prompts[0] == "Critique\n"  # a list prompt, the last text empty


async def test_a_person_is_asked_with_the_last_message() -> None:
    raw = doc(EVERY_OTHER)
    put(raw, "participants.critic", {**PERSON, "prompt": "Judge: {last.text}", "options": ["ok"]})
    run = scripted(raw, {"writer": ["a draft"], "critic": [" ok "]})
    _ = await run.engine().run({"text": "bees"})
    assert turns(run.said())[1] == ("critic", "ok")
    asked = run.people.questions[0]
    assert (asked.text, asked.options, asked.context) == (
        "Judge: a draft",
        ("ok",),
        "Writer: a draft",
    )
    put(raw, "conversations.c.start.speaker", "critic")
    put(raw, "participants.critic", PERSON)
    run = scripted(raw, {"critic": ["go"]})
    _ = await run.engine().run({"text": "bees"})
    first = run.people.questions[0]
    assert (first.text, first.context) == ("Your turn as Pat.", "bees")


async def test_a_person_who_does_not_answer_fails_the_conversation() -> None:
    raw = doc({"default": {"kind": "round_robin"}})
    put(raw, "participants.critic", {**PERSON, "timeout_s": 5})
    run = scripted(raw, {"writer": ["draft"]})

    async def silent(_question: Question, /) -> str:
        raise TimeoutError

    run.people.ask = silent  # type: ignore[method-assign]
    outcome = await run.engine().run({"text": "bees"})
    assert outcome.failure is not None
    assert "Pat" in outcome.failure.reason
    assert run.said()[-2]["outcome"] == "failure"
    put(raw, "conversations.c.start.speaker", "critic")  # no turn is taken, but a summary is
    put(raw, "conversations.c.result", {"from": "summary", "summary": {"model": "writer"}})
    first = scripted(raw, {"writer": ["nothing was said"]})
    first.people.ask = silent  # type: ignore[method-assign]
    _ = await first.engine().run({"text": "bees"})
    assert first.said()[-2]["result"] == "nothing was said"
    assert first.llms["writer"].calls == [[{"role": "user", "content": "bees"}]]


async def test_a_model_that_breaks_stops_the_run() -> None:
    run = scripted(doc({}), {})
    run.llms["writer"].problem = ConnectionError("the provider is down")
    with pytest.raises(ConnectionError, match="the provider is down"):
        _ = await run.engine().run({"text": "bees"})


async def test_a_person_needs_a_way_to_be_asked() -> None:
    raw = doc({})
    put(raw, "participants.critic", PERSON)
    run = scripted(raw, {})
    engine = run.engine()
    engine.operator = None
    with pytest.raises(UnsupportedTurnError, match="human participants"):
        _ = await engine.run({"text": "bees"})


def test_messages_reach_the_model_one_per_turn() -> None:
    messages = [
        ModelRequest([TextInput("[Writer]: one")]),
        ModelRequest([TextInput("[Pat]: two")]),
        ModelResponse(ModelMessage("mine")),
        ToolCallsEvent(),
        ModelResponse(),
    ]
    assert chat(messages) == [
        {"role": "user", "content": "[Writer]: one\n\n[Pat]: two"},
        {"role": "assistant", "content": "mine"},
    ]


def test_the_configs_are_wactorzs_not_ag2s() -> None:
    async def seeing() -> Now:
        return Now({}, "", "")

    model = CompleterConfig(Scripted([""]), {}, Meter())
    pat = HumanParticipant(kind="human", name="Pat")
    person = PersonConfig(pat, People({"pat": ["hi"]}, {}), seeing)
    check = FunctionParticipant(kind="function", name="Check", tool="t")
    function = FunctionConfig(check, cast("Toolset", object()), seeing)
    desk = AgentParticipant(kind="agent", name="Desk", actor="desk")
    actor = ActorConfig(desk, None, seeing)
    for config in (model, person, function, actor, DetourConfig()):
        assert (config.model, config.copy()) == (None, config)
        with pytest.raises(NotImplementedError):
            _ = config.provider
        with pytest.raises(FilesAPIUnsupportedError):
            config.create_files_client()


def test_ag2s_own_turn_cap_is_the_conversations() -> None:
    assert ended("max_turns").reason == "max_turns"
    assert EMPTY == "\u200b"


def test_all_a_flow_may_hold_runs_on_ag2() -> None:
    raw = doc({"transitions": [], "default": {"kind": "round_robin"}})
    flow_settings: JsonObject = {"name": "x", "entry": "c", "then": ["d"], "max_run_turns": 9}
    raw["agent"] = flow_settings
    put(
        raw,
        "conversations.d",
        {"participants": ["writer"], "start": {"speaker": "writer", "message": "go"}},
    )
    put(raw, "participants.writer.tools", ["t"])
    put(raw, "tools", {"t": {"kind": "module", "ref": "tools:t"}})
    put(raw, "participants.writer.response_schema", {"type": "object"})
    put(raw, "participants.critic.handoffs", {"to": ["writer"]})
    put(raw, "participants.writer.writes", "draft")
    put(raw, "participants.fn", {"kind": "agent", "name": "Other", "actor": "other"})
    put(raw, "conversations.c.timeout_s", 30)
    put(raw, "conversations.c.result", {"from": "summary", "summary": {}})
    put(
        raw,
        "conversations.c.routing.transitions",
        [
            {
                "id": "pick",
                "when": {"kind": "not", "condition": {"kind": "tool_called", "tool": "t"}},
                "then": {"kind": "choose", "among": ["writer"], "by": {"random": True}},
                "set": {"k": 1},
            },
            {
                "id": "call",
                "when": {"kind": "any", "of": [{"kind": "always"}]},
                "then": {"kind": "conversation", "conversation": "d"},
            },
        ],
    )
    assert unsupported_on(waldiez.load(raw).flow, "ag2", other_models=True) == []


async def test_a_named_participant_speaks_next_even_after_itself() -> None:
    routing: JsonObject = {
        "transitions": [
            {
                "id": "to",
                "when": {"kind": "always"},
                "then": {"kind": "participant", "participant": "critic"},
            }
        ]
    }
    run = scripted(doc(routing), {"writer": ["draft"], "critic": ["one", "two"]})
    engine = run.engine()
    engine.listener = None  # a run may be told to no one
    outcome = await engine.run({"text": "bees"})
    assert outcome.result == "two"
    assert str(run.llms["critic"].calls[-1][-1]["content"]).endswith(
        "two"
    )  # on its own last message
    assert run.events == []


async def test_a_speaker_sees_its_own_earlier_turns_and_what_the_window_left_out() -> None:
    raw = doc({"transitions": [], "default": {"kind": "round_robin"}}, max_turns=12)
    lines: dict[str, list[Line]] = {"writer": [f"w{n}" for n in range(6)]}
    run = scripted(raw, {**lines, "critic": [f"c{n}" for n in range(6)]})
    _ = await run.engine().run({"text": "bees"})
    second = run.llms["writer"].calls[1]
    assert [m["role"] for m in second] == ["user", "assistant", "user"]
    assert second[1]["content"] == "w0"  # its own first turn, as natively
    last = run.llms["writer"].calls[-1]
    assert "w4" in [m["content"] for m in last]
    assert "bees" not in str(last[-1])  # the opening is out of AG2's window:
    assert str(last[0]["content"]) != "[start]: bees"  # its summary stands for it
