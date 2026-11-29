# SPDX-License-Identifier: Apache-2.0
"""Structured replies in the native runtime: asked for as JSON, checked, asked again."""

import json
import random

import pytest

import waldiez
from tests.conftest import HERE, put
from tests.test_native import Recording
from tests.test_native_tools import TOOLS, Tooling, calling, saying
from waldiez.engine import Engine, Entry, SpeakRequest, TurnFailedError
from waldiez.engine.history import NO_REPLY
from waldiez.engine.native import (
    REPLY_AGAIN,
    REPLY_AS_JSON,
    REPLY_RETRIES,
    NativeRuntime,
)
from waldiez.flow.model import Flow, JsonObject

VERDICT: JsonObject = {
    "type": "object",
    "properties": {"approved": {"type": "boolean"}, "notes": {"type": "string"}},
    "required": ["approved"],
}
#: How the critic's reply is checked when it is not what was asked.
WRONG_TYPE = "at /approved: 'yes' is not of type 'boolean'"


def verdict_flow(*, tools: bool = False) -> Flow:
    """The review example, with the critic replying with a verdict object."""
    raw = waldiez.load(HERE / "flows" / "review.waldiez").flow.to_json()
    put(raw, "participants.critic.response_schema", VERDICT)
    put(raw, "participants.critic.writes", "verdict")
    if tools:
        put(raw, "tools", {"count": {"kind": "registered", "name": "count"}})
        put(raw, "participants.critic.tools", ["count"])
    return waldiez.load(raw).flow


def critic_turn(flow: Flow) -> SpeakRequest:
    history = (Entry("start", "", "Improve this."), Entry("turn", "writer", "v1"))
    return SpeakRequest("review", "critic", flow.participants["critic"], history, {})


async def test_the_schema_is_in_the_prompt_and_the_object_is_the_turn() -> None:
    flow = verdict_flow()
    completer = Recording(['{"approved": true,  "notes": "fine"}'])
    reply = await NativeRuntime(flow, completer).speak(critic_turn(flow))
    assert reply.value == {"approved": True, "notes": "fine"}
    assert reply.text == '{"approved": true, "notes": "fine"}'
    assert reply.cost_usd == completer.usage["cost_usd"]
    _, system, _ = completer.calls[0]
    assert system.endswith(f"\n\n{REPLY_AS_JSON}\n{json.dumps(VERDICT)}")


@pytest.mark.parametrize(
    "said",
    [
        '```json\n{"approved": false}\n```',
        '```{"approved": false}```',
        'Here it is: {"approved": false} as asked.',
    ],
)
async def test_the_object_is_found_in_a_fence_or_among_words(said: str) -> None:
    flow = verdict_flow()
    reply = await NativeRuntime(flow, Recording([said])).speak(critic_turn(flow))
    assert reply.value == {"approved": False}


async def test_a_reply_that_does_not_match_is_sent_back_with_what_is_wrong() -> None:
    flow = verdict_flow()
    completer = Recording(['{"approved": "yes"}', '{"approved": true}'])
    reply = await NativeRuntime(flow, completer).speak(critic_turn(flow))
    assert (reply.value, reply.cost_usd) == ({"approved": True}, 0.5)
    first, _, _ = completer.calls[0]
    second, _, _ = completer.calls[1]
    assert second == [
        *first,
        {"role": "assistant", "content": '{"approved": "yes"}'},
        {"role": "user", "content": REPLY_AGAIN.format(WRONG_TYPE)},
    ]


async def test_a_reply_that_never_matches_fails_the_turn() -> None:
    flow = verdict_flow()
    completer = Recording(['{"approved": "yes"}'])
    with pytest.raises(TurnFailedError) as failed:
        _ = await NativeRuntime(flow, completer).speak(critic_turn(flow))
    assert failed.value.reason == f"critic's reply does not match its response_schema: {WRONG_TYPE}"
    assert len(completer.calls) == REPLY_RETRIES + 1
    assert failed.value.cost_usd == (REPLY_RETRIES + 1) * 0.25  # every attempt was paid for


@pytest.mark.parametrize(
    ("said", "problem"),
    [
        ("", "it is not JSON (Expecting value: line 1 column 1 (char 0))"),
        ("approved", "it is not JSON (Expecting value: line 1 column 1 (char 0))"),
        ("} {", "it is not JSON (Expecting value: line 1 column 1 (char 0))"),
        ('{"approved": NaN}', "it is not JSON (NaN is not a JSON value)"),
    ],
)
async def test_a_reply_that_is_not_json_is_sent_back(said: str, problem: str) -> None:
    flow = verdict_flow()
    completer = Recording([said, '{"approved": true}'])
    reply = await NativeRuntime(flow, completer).speak(critic_turn(flow))
    assert reply.value == {"approved": True}
    second, _, _ = completer.calls[1]
    assert second[-2:] == [
        {"role": "assistant", "content": said if said != "" else NO_REPLY},
        {"role": "user", "content": REPLY_AGAIN.format(problem)},
    ]


async def test_tools_come_first_and_a_retry_goes_on_from_their_results() -> None:
    flow = verdict_flow(tools=True)
    completer = Tooling(
        [
            calling(("count", {"text": "one two"})),
            saying('{"approved": "yes"}'),
            saying('{"approved": true}'),
        ]
    )
    reply = await NativeRuntime(flow, completer, tools=TOOLS).speak(critic_turn(flow))
    assert (reply.value, reply.tools, reply.cost_usd) == ({"approved": True}, ("count",), 0.75)
    asked_again, _, system = completer.calls[2]
    assert REPLY_AS_JSON in system
    after_the_tool, _, _ = completer.calls[1]
    # The retry goes on from the tool's call and result; it does not start over.
    assert [m["role"] for m in after_the_tool[-2:]] == ["assistant", "tool"]
    assert asked_again == [
        *after_the_tool,
        {"role": "assistant", "content": '{"approved": "yes"}'},
        {"role": "user", "content": REPLY_AGAIN.format(WRONG_TYPE)},
    ]


async def test_the_object_is_written_and_routed_on() -> None:
    raw = verdict_flow().to_json()
    put(
        raw,
        "conversations.review.routing.transitions",
        [
            {
                "id": "approved",
                "when": {"kind": "context_equals", "key": "verdict.approved", "value": True},
                "then": {"kind": "terminate", "reason": "approved"},
            }
        ],
    )
    flow = waldiez.load(raw).flow
    completer = Recording(["v1", '{"approved": true}'])
    engine = Engine(flow, NativeRuntime(flow, completer), rng=random.Random(0))  # noqa: S311
    outcome = await engine.run({"text": "Improve this."})
    assert (outcome.failure, outcome.output) == (None, {"id": None, "text": "v1"})
    said = [system for _, system, _ in completer.calls]
    assert [REPLY_AS_JSON in system for system in said] == [False, True]  # approved at once


async def test_a_reply_that_never_matches_fails_the_conversation() -> None:
    flow = verdict_flow()
    completer = Recording(["v1", '{"approved": "yes"}'])
    engine = Engine(flow, NativeRuntime(flow, completer), rng=random.Random(0))  # noqa: S311
    outcome = await engine.run({"text": "Improve this."})
    assert outcome.output == {
        "error": {
            "conversation": "review",
            "reason": f"critic's reply does not match its response_schema: {WRONG_TYPE}",
        }
    }
