# SPDX-License-Identifier: Apache-2.0
"""The AG2 engine's turns: tools, handoffs and finish, structured replies, and the context."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import pytest

from tests.ag2_scripted import Line, scripted
from tests.conftest import put
from tests.test_ag2 import PERSON, doc, turns
from waldiez.engine.native.runtime import MAX_TOOL_ROUNDS, REPLY_AGAIN, REPLY_RETRIES
from waldiez.engine.native.support import UnsupportedTurnError
from waldiez.engine.tools import FINISH_TOOL, HANDOFF_TOOL, ToolError, ToolSpec
from waldiez.flow.model import JsonObject

if TYPE_CHECKING:
    from pydantic import JsonValue

#: What the tool says when it finds nothing.
NOT_FOUND = "no such thing"
#: The flow's tool ``t``, as its document declares it.
TOOL: JsonObject = {"kind": "registered", "name": "look.up", "description": "Look it up."}


@dataclass
class Lookup:
    """The tool ``t``: one function, ``lookup``, that fails for ``bad``."""

    called: list[dict[str, object]] = field(default_factory=list[dict[str, object]])

    @property
    def specs(self) -> list[ToolSpec]:
        """Its one function."""
        return [
            {
                "name": "lookup",
                "description": "Look it up.",
                "parameters": {"type": "object", "properties": {"q": {"type": "string"}}},
            }
        ]

    async def call(self, name: str, arguments: Mapping[str, object]) -> "JsonValue":
        """What it found, or why it found nothing."""
        assert name == "lookup"
        self.called.append(dict(arguments))
        if arguments.get("q") == "bad":
            raise ToolError(NOT_FOUND)
        return {"found": str(arguments.get("q"))}


def with_tool(routing: JsonObject) -> JsonObject:
    """The writer and critic, the writer with the tool ``t``."""
    raw = doc(routing)
    put(raw, "tools", {"t": TOOL})
    put(raw, "participants.writer.tools", ["t"])
    return raw


CALLED_T: JsonObject = {
    "transitions": [
        {
            "id": "looked",
            "when": {"kind": "tool_called", "tool": "t"},
            "then": {"kind": "terminate", "reason": "looked"},
        }
    ],
    "default": {"kind": "round_robin"},
}


async def test_a_model_calls_the_flows_tools_and_is_routed_on_them() -> None:
    lines: list[Line] = [
        {"text": "", "calls": [["lookup", {"q": "bees"}], ["lookup", {"q": "bad"}]]},
        {"text": "bees are found"},
    ]
    run = scripted(with_tool(CALLED_T), {"writer": lines})
    tool = Lookup()
    outcome = await run.engine({"t": tool}).run({"text": "bees"})
    assert tool.called == [{"q": "bees"}, {"q": "bad"}]
    assert turns(run.said()) == [("writer", "bees are found")]
    assert run.said()[-2]["reason"] == "looked"
    assert outcome.result == "bees are found"
    writer = run.llms["writer"]
    assert writer.offered == [["lookup"], ["lookup"]]
    replied, found, failed = writer.calls[1][-3:]
    assert replied == {"role": "assistant", "content": "", "calls": ["call-1-0", "call-1-1"]}
    assert (found["tool_call_id"], found["content"]) == ("call-1-0", '{"found": "bees"}')
    assert (failed["content"], failed["is_error"]) == (NOT_FOUND, True)


async def test_a_turn_that_calls_no_tool_is_not_routed_on_one_and_a_bare_call_is_left_out() -> None:
    lines: list[Line] = [{"text": "", "calls": [["other", {}]], "bare": True}, {"text": "fine"}]
    run = scripted(with_tool(CALLED_T), {"writer": lines, "critic": ["ok"]})
    _ = await run.engine({"t": Lookup()}).run({"text": "bees"})
    assert turns(run.said())[:2] == [("writer", "fine"), ("critic", "ok")]
    asked = run.llms["writer"].calls[1]
    assert [m["role"] for m in asked] == ["user", "tool"]  # no reply of the provider's own kept
    assert "other" in str(asked[-1]["content"])  # AG2 says it has no such tool


async def test_a_model_that_keeps_calling_tools_is_stopped_at_the_native_rounds() -> None:
    lines: list[Line] = [{"text": "still looking", "calls": [["lookup", {"q": "x"}]]}]
    run = scripted(with_tool(CALLED_T), {"writer": lines})
    tool = Lookup()
    _ = await run.engine({"t": tool}).run({"text": "bees"})
    assert len(run.llms["writer"].prompts) == MAX_TOOL_ROUNDS
    assert len(tool.called) == MAX_TOOL_ROUNDS - 1
    assert turns(run.said()) == [("writer", "still looking")]


async def test_a_tool_the_run_was_not_given_is_refused() -> None:
    run = scripted(with_tool(CALLED_T), {})
    with pytest.raises(UnsupportedTurnError, match="t"):
        _ = await run.engine().run({"text": "bees"})


async def test_a_turn_writes_the_context_and_a_transition_sets_it() -> None:
    routing: JsonObject = {
        "transitions": [
            {
                "id": "seen",
                "when": {"kind": "from", "participant": "writer"},
                "then": {"kind": "participant", "participant": "critic"},
                "set": {"seen": "{last.text}", "by": "{last.speaker}"},
            },
            {
                "id": "done",
                "when": {"kind": "context_equals", "key": "verdict", "value": "ok"},
                "then": {"kind": "terminate", "reason": "done"},
            },
        ]
    }
    raw = doc(routing, context={"round": 1})
    put(raw, "participants.writer.writes", "draft")
    put(raw, "participants.critic.writes", "verdict")
    put(raw, "participants.critic.prompt", "{context.draft} / {context.seen} by {context.by}")
    run = scripted(raw, {"writer": ["v1"], "critic": ["ok"]})
    outcome = await run.engine().run({"text": "bees"})
    end = run.said()[-2]
    assert (end["reason"], end["context"]) == (
        "done",
        {"round": 1, "draft": "v1", "seen": "v1", "by": "writer", "verdict": "ok"},
    )
    assert run.llms["critic"].prompts == ["v1 / v1 by writer"]
    assert outcome.result == "ok"


SCHEMA: JsonObject = {
    "type": "object",
    "properties": {"n": {"type": "integer"}},
    "required": ["n"],
}


async def test_a_structured_reply_is_asked_again_until_it_matches() -> None:
    raw = doc({"transitions": [], "default": {"kind": "terminate", "reason": "one"}})
    put(raw, "participants.writer.response_schema", SCHEMA)
    put(raw, "participants.writer.writes", "count")
    run = scripted(raw, {"writer": ["not json", 'Here: {"n": 2}']})
    outcome = await run.engine().run({"text": "bees"})
    assert turns(run.said()) == [("writer", '{"n": 2}')]
    assert outcome.result == {"n": 2}
    assert run.said()[-2]["context"] == {"count": {"n": 2}}
    writer = run.llms["writer"]
    assert writer.prompts[0].startswith("Write on bees.\n\nYour reply is one JSON object")
    again = writer.calls[1]
    assert again[-2] == {"role": "assistant", "content": "not json"}
    assert str(again[-1]["content"]).startswith(REPLY_AGAIN.split("{}", 1)[0])


async def test_a_structured_reply_that_never_matches_fails_the_conversation() -> None:
    raw = doc({"transitions": [], "default": {"kind": "round_robin"}})
    put(raw, "participants.writer.response_schema", SCHEMA)
    run = scripted(raw, {"writer": ['{"n": "two"}', ""]})
    outcome = await run.engine().run({"text": "bees"})
    assert outcome.failure is not None
    assert outcome.failure.reason.startswith("Writer's reply does not match its response_schema")
    assert len(run.llms["writer"].prompts) == 1 + REPLY_RETRIES
    assert run.llms["writer"].calls[2][-2] == {"role": "assistant", "content": "(no reply)"}


async def test_a_person_hands_off_and_finishes_by_the_options_offered() -> None:
    raw = doc({"transitions": [], "default": {"kind": "round_robin"}}, max_turns=6)
    put(raw, "participants.critic", {**PERSON, "handoffs": {"to": ["writer"], "finish": True}})
    run = scripted(raw, {"writer": ["v1", "v2"], "critic": ["Hand off to Writer", "Finish"]})
    outcome = await run.engine().run({"text": "bees"})
    assert turns(run.said()) == [("writer", "v1"), ("critic", ""), ("writer", "v2"), ("critic", "")]
    assert run.said()[-2]["reason"] == "finish"
    assert run.people.questions[0].options == ("Hand off to Writer", "Finish")
    assert outcome.result == ""


async def test_a_persons_own_option_wins_over_a_handoff_of_the_same_words() -> None:
    raw = doc({"transitions": [], "default": {"kind": "terminate", "reason": "said"}})
    put(raw, "conversations.c.start.speaker", "critic")
    put(raw, "participants.critic", {**PERSON, "options": ["Finish"], "handoffs": {"to": []}})
    run = scripted(raw, {"critic": ["Finish"]})
    _ = await run.engine().run({"text": "bees"})
    assert turns(run.said()) == [("critic", "Finish")]
    assert run.said()[-2]["reason"] == "said"


async def test_a_model_hands_off_only_to_whom_it_may() -> None:
    raw = doc({"transitions": [], "default": {"kind": "terminate", "reason": "kept"}})
    put(raw, "participants.writer.handoffs", {"to": ["critic"]})
    lines: list[Line] = [{"text": "to nobody", "handoff": "nobody"}, {"text": "mine"}]
    run = scripted(raw, {"writer": lines})
    _ = await run.engine().run({"text": "bees"})
    assert turns(run.said()) == [("writer", "mine")]
    writer = run.llms["writer"]
    assert writer.offered[0] == [HANDOFF_TOOL]
    refused = writer.calls[1][-1]
    assert (refused["content"], refused["is_error"]) == ("`to` must be one of: critic", True)
    assert FINISH_TOOL not in writer.offered[0]
