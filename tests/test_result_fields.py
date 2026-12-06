# SPDX-License-Identifier: Apache-2.0
"""A conversation's result as a value: the fields a template may read, and what a run yields."""

import random

import pytest
from pydantic import JsonValue

import waldiez
from tests.conftest import messages, put
from tests.scripted import Scripted
from waldiez.engine import Engine, Reply
from waldiez.flow import FlowError
from waldiez.flow.model import JsonObject

VERDICT: JsonObject = {
    "type": "object",
    "properties": {"verdict": {"enum": ["approved", "revise"]}, "problems": {"type": "string"}},
    "required": ["verdict"],
}


def problems(flow: JsonObject) -> list[str]:
    try:
        _ = waldiez.load(flow)
    except FlowError as error:
        return messages(error)
    return []


def then_after(flow: JsonObject, message: str) -> None:
    """Add a conversation `after` to the sequence, opened by ``message``."""
    put(
        flow,
        "conversations.after",
        {"participants": ["writer"], "start": {"speaker": "writer", "message": message}},
    )
    put(flow, "agent.then", ["after"])


@pytest.fixture
def judged(review: JsonObject) -> JsonObject:
    """The review flow, its result the critic's structured verdict."""
    put(review, "participants.critic.response_schema", VERDICT)
    put(review, "conversations.review.result", {"from": "participant", "participant": "critic"})
    return review


# ── which fields a template may read ──────────────────────────────────────────


@pytest.mark.parametrize(
    "message",
    ["{results.review.verdict}", "{previous.result.problems}", "{results.review}"],
)
def test_a_later_conversation_reads_the_fields_of_a_structured_result(
    judged: JsonObject, message: str
) -> None:
    then_after(judged, message)
    assert problems(judged) == []


@pytest.mark.parametrize(
    ("message", "named"),
    [
        ("{results.review.nope}", "{results.review.nope}: the result of 'review'"),
        ("{previous.result.nope}", "{previous.result.nope}: the result of 'review'"),
    ],
)
def test_a_field_the_result_does_not_have_is_refused(
    judged: JsonObject, message: str, named: str
) -> None:
    then_after(judged, message)
    assert problems(judged) == [
        f"/conversations/after/start/message: {named} has no field 'nope'",
    ]


def test_the_flows_output_reads_the_last_results_fields(judged: JsonObject) -> None:
    put(
        judged, "agent.output", {"verdict": "{result.verdict}", "also": "{previous.result.verdict}"}
    )
    assert problems(judged) == []
    put(judged, "agent.output", {"verdict": "{previous.result.nope}"})
    assert problems(judged) == [
        "/agent/output/verdict: {previous.result.nope}: the result of 'review' has no field 'nope'",
    ]


def test_a_last_result_has_only_the_fields_every_speaker_gives(judged: JsonObject) -> None:
    put(judged, "conversations.review.result", {"from": "last"})
    then_after(judged, "{results.review.verdict}")
    assert problems(judged) == [  # the writer may speak last, in text
        (
            "/conversations/after/start/message: {results.review.verdict}:"
            " the result of 'review' has no field 'verdict'"
        ),
    ]
    put(judged, "participants.writer.response_schema", VERDICT)
    assert problems(judged) == []


def test_a_summary_is_text(judged: JsonObject) -> None:
    put(judged, "conversations.review.result", {"from": "summary", "summary": {}})
    then_after(judged, "{results.review.verdict}")
    assert len(found := problems(judged)) == 1
    assert found[0].endswith("the result of 'review' has no field 'verdict'")


@pytest.mark.parametrize(
    "part",
    [
        {"kind": "function", "name": "step", "tool": "step"},
        {"kind": "llm", "name": "step", "prompt": "-", "response_schema": {"type": "object"}},
    ],
)
def test_a_result_whose_fields_are_unknown_may_be_read_at_any(
    review: JsonObject, part: JsonObject
) -> None:
    put(review, "tools", {"step": {"kind": "registered", "name": "step"}})
    put(review, "participants.step", part)
    put(review, "conversations.review.participants", ["writer", "critic", "step"])
    put(review, "conversations.review.result", {"from": "participant", "participant": "step"})
    then_after(review, "{results.review.anything}")
    assert problems(review) == []


def test_a_result_of_someone_who_is_not_there_has_no_fields(review: JsonObject) -> None:
    put(review, "conversations.review.result", {"from": "participant", "participant": "ghost"})
    then_after(review, "{results.review.verdict}")
    assert (
        "/conversations/after/start/message: {results.review.verdict}:"
        " the result of 'review' has no field 'verdict'"
    ) in problems(review)


def test_a_sub_conversations_result_keeps_its_fields_in_the_callers_context(
    judged: JsonObject,
) -> None:
    put(
        judged,
        "conversations.inner",
        {
            "participants": ["critic"],
            "start": {"speaker": "critic", "message": "hi"},
            "result": {"from": "participant", "participant": "critic"},
        },
    )
    put(
        judged,
        "conversations.review.routing.default",
        {"kind": "conversation", "conversation": "inner", "writes": "v"},
    )
    put(judged, "participants.writer.prompt", "Fix {context.v.problems}")
    assert problems(judged) == []
    put(judged, "participants.writer.prompt", "Fix {context.v.nope}")
    assert problems(judged) == [
        (
            "/participants/writer/prompt: {context.v.nope}:"
            " nothing that writes 'v' has a field 'nope' (in conversation 'review')"
        ),
    ]


# ── what a run yields ─────────────────────────────────────────────────────────


async def outcome_of(flow: JsonObject, script: dict[str, list[Reply]]) -> JsonValue:
    loaded = waldiez.load(flow).flow
    engine = Engine(loaded, Scripted(script), rng=random.Random(0))  # noqa: S311 - seeded
    return (await engine.run({"text": "go"})).output


@pytest.mark.parametrize(
    ("spec", "output"),
    [
        ({"from": "participant", "participant": "critic"}, {"verdict": "{result.verdict}"}),
        ({"from": "last"}, {"whole": "{result}"}),
    ],
)
async def test_a_structured_turn_is_its_conversations_result_as_a_value(
    judged: JsonObject, spec: JsonObject, output: JsonObject
) -> None:
    put(judged, "conversations.review.result", spec)
    put(judged, "conversations.review.max_turns", 2)
    put(judged, "agent.output", output)
    approved: JsonObject = {"verdict": "approved"}
    script = {"writer": [Reply("draft")], "critic": [Reply('{"verdict": "approved"}', approved)]}
    wanted = {"verdict": "approved"} if "verdict" in output else {"whole": approved}
    assert await outcome_of(judged, script) == wanted


async def test_a_participant_who_never_spoke_yields_nothing(judged: JsonObject) -> None:
    put(judged, "conversations.review.max_turns", 1)
    put(judged, "agent.output", {"whole": "{result}"})
    assert await outcome_of(judged, {"writer": [Reply("draft")]}) == {"whole": ""}
