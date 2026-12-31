# SPDX-License-Identifier: Apache-2.0
"""The native runtime's tool loop, and `function` participants.

The loop offers the engine-made handoff and finish tools and the flow's own.
"""

import random
from collections.abc import Mapping
from dataclasses import dataclass, field

import pytest
from wactorz.agents.llm.base import ToolCall, ToolCompletion

import waldiez
from tests.conftest import HERE, put
from waldiez.engine import Engine, Entry, Event, SpeakRequest
from waldiez.engine.native import (
    FINISH_TOOL,
    HANDOFF_TOOL,
    MAX_TOOL_ROUNDS,
    Message,
    NativeRuntime,
    ToolMessage,
    ToolSpec,
    UnsupportedTurnError,
    unsupported,
)
from waldiez.engine.runtime import TurnFailedError
from waldiez.flow.model import Flow, JsonObject
from waldiez.tools import FunctionTool, ToolError, Toolset

USAGE = {"cost_usd": 0.25}
#: How a provider wants a reply with tool calls back, as a marker the tests can find.
ASKED = {"role": "assistant", "content": "(called tools)"}


def calling(*calls: tuple[str, JsonObject], text: str = "") -> ToolCompletion:
    """A reply that calls ``calls`` (name, arguments) in order."""
    return ToolCompletion(
        content=text,
        usage=dict(USAGE),
        tool_calls=[
            ToolCall(f"call-{i}", name, dict(args)) for i, (name, args) in enumerate(calls)
        ],
        assistant_message=dict(ASKED),
    )


def saying(text: str) -> ToolCompletion:
    """A reply with text and no tool calls."""
    return ToolCompletion(content=text, usage=dict(USAGE))


@dataclass
class Tooling:
    """A completer that answers calls with tools in order and remembers each."""

    replies: list[ToolCompletion]
    calls: list[tuple[list[ToolMessage], list[ToolSpec], str]] = field(
        default_factory=list[tuple[list[ToolMessage], list[ToolSpec], str]]
    )
    plain: list[str] = field(default_factory=list[str])

    async def complete(
        self, messages: list[Message], system: str = "", **kwargs: float
    ) -> tuple[str, Mapping[str, object]]:
        _ = messages, kwargs
        self.plain.append(system)
        return "plain", USAGE

    async def complete_with_tools(
        self,
        messages: list[ToolMessage],
        tools: list[ToolSpec],
        system: str = "",
        **kwargs: float,
    ) -> ToolCompletion:
        _ = kwargs
        self.calls.append((list(messages), tools, system))
        return self.replies[min(len(self.calls) - 1, len(self.replies) - 1)]


def handoff_flow() -> Flow:
    """The review example, with the writer handing to the critic and the critic finishing."""
    raw = waldiez.load(HERE / "flows" / "review.waldiez").flow.to_json()
    put(raw, "participants.writer.handoffs", {"to": ["critic"]})
    put(raw, "participants.critic.handoffs", {"finish": True})
    put(raw, "participants.critic.description", "Reviews drafts.")
    return waldiez.load(raw).flow


def request(
    flow: Flow, speaker: str, handoffs: tuple[str, ...] = (), *, can_finish: bool = False
) -> SpeakRequest:
    history = (Entry("start", "", "Improve this draft."),)
    return SpeakRequest(
        "review", speaker, flow.participants[speaker], history, {}, handoffs, can_finish
    )


def names(tools: list[ToolSpec]) -> list[object]:
    return [t["name"] for t in tools]


# ── which tools a turn is offered ─────────────────────────────────────────────


def test_a_turn_is_offered_handoff_and_finish_as_it_may_use_them() -> None:
    flow = handoff_flow()
    runtime = NativeRuntime(flow, Tooling([]))
    assert runtime.engine_tools(request(flow, "writer")) == []
    both = runtime.engine_tools(request(flow, "writer", ("critic", "writer"), can_finish=True))
    assert names(both) == [HANDOFF_TOOL, FINISH_TOOL]
    handoff = both[0]
    assert handoff["parameters"] == {
        "type": "object",
        "properties": {"to": {"type": "string", "enum": ["critic", "writer"]}},
        "required": ["to"],
    }
    # a candidate is described by its description, or by its name without one
    assert "- critic: Reviews drafts.\n- writer: writer" in str(handoff["description"])
    assert names(runtime.engine_tools(request(flow, "critic", can_finish=True))) == [FINISH_TOOL]


async def test_a_turn_with_nothing_to_offer_is_a_plain_completion() -> None:
    flow = handoff_flow()
    completer = Tooling([])
    reply = await NativeRuntime(flow, completer).speak(request(flow, "writer"))
    assert (reply.text, reply.handoff, completer.calls) == ("plain", None, [])


# ── calls that end the turn ───────────────────────────────────────────────────


async def test_a_handoff_call_ends_the_turn_with_its_text() -> None:
    flow = handoff_flow()
    completer = Tooling([calling((HANDOFF_TOOL, {"to": "critic"}), text="v1")])
    reply = await NativeRuntime(flow, completer).speak(request(flow, "writer", ("critic",)))
    assert (reply.text, reply.handoff, reply.finish, reply.cost_usd) == (
        "v1",
        "critic",
        False,
        0.25,
    )
    messages, tools, system = completer.calls[0]
    assert messages == [{"role": "user", "content": "Improve this draft."}]
    assert names(tools) == [HANDOFF_TOOL]
    assert system.startswith("You improve the draft")


async def test_a_finish_call_ends_the_turn() -> None:
    flow = handoff_flow()
    completer = Tooling([calling((FINISH_TOOL, {}), text="APPROVED")])
    reply = await NativeRuntime(flow, completer).speak(request(flow, "critic", can_finish=True))
    assert (reply.text, reply.handoff, reply.finish) == ("APPROVED", None, True)


async def test_the_first_call_that_ends_the_turn_wins() -> None:
    flow = handoff_flow()
    completer = Tooling([calling((FINISH_TOOL, {}), (HANDOFF_TOOL, {"to": "critic"}))])
    req = request(flow, "writer", ("critic",), can_finish=True)
    reply = await NativeRuntime(flow, completer).speak(req)
    assert (reply.handoff, reply.finish) == (None, True)


# ── calls it cannot act on ────────────────────────────────────────────────────


async def test_a_bad_call_is_answered_and_the_model_asked_again() -> None:
    flow = handoff_flow()
    completer = Tooling(
        [
            calling((HANDOFF_TOOL, {"to": "nobody"}), (FINISH_TOOL, {}), ("search", {})),
            calling((HANDOFF_TOOL, {"to": "critic"}), text="v1"),
        ]
    )
    reply = await NativeRuntime(flow, completer).speak(request(flow, "writer", ("critic",)))
    assert (reply.text, reply.handoff, reply.cost_usd) == ("v1", "critic", 0.5)
    second, _, _ = completer.calls[1]
    assert second[1:] == [
        ASKED,
        {
            "role": "tool",
            "tool_call_id": "call-0",
            "name": HANDOFF_TOOL,
            "content": "`to` must be one of: critic",
            "is_error": True,
        },
        {
            "role": "tool",
            "tool_call_id": "call-1",
            "name": FINISH_TOOL,
            "content": "there is no tool 'finish' here",
            "is_error": True,
        },
        {
            "role": "tool",
            "tool_call_id": "call-2",
            "name": "search",
            "content": "there is no tool 'search' here",
            "is_error": True,
        },
    ]


async def test_a_handoff_without_handoffs_offered_is_no_tool() -> None:
    flow = handoff_flow()
    bad = calling((HANDOFF_TOOL, {"to": "writer"}))
    bad.assistant_message = None  # a provider with nothing to send back before the results
    completer = Tooling([bad, saying("APPROVED")])
    reply = await NativeRuntime(flow, completer).speak(request(flow, "critic", can_finish=True))
    assert (reply.text, reply.handoff, reply.finish) == ("APPROVED", None, False)
    second, _, _ = completer.calls[1]
    assert [m["role"] for m in second] == ["user", "tool"]
    assert second[1]["content"] == "there is no tool 'handoff' here"


async def test_a_model_that_keeps_calling_fails_its_turn_at_the_last_round() -> None:
    flow = tool_flow()
    completer = Tooling([calling(("count", {"text": "x"}), text="still looking")])
    runtime = NativeRuntime(flow, completer, tools=TOOLS)
    with pytest.raises(TurnFailedError, match="was still calling tools at its 10th reply") as ended:
        _ = await runtime.speak(request(flow, "writer", ("critic",)))
    assert (len(completer.calls), ended.value.cost_usd) == (MAX_TOOL_ROUNDS, 2.5)
    rounds = [calling(("count", {"text": "x"}))] * (MAX_TOOL_ROUNDS - 1)
    leaves = Tooling([*rounds, calling((HANDOFF_TOOL, {"to": "critic"}))])
    runtime = NativeRuntime(flow, leaves, tools=TOOLS)
    reply = await runtime.speak(request(flow, "writer", ("critic",)))
    assert reply.handoff == "critic"  # it may still leave the turn
    wrong = Tooling([*rounds, calling((HANDOFF_TOOL, {"to": "nobody"}))])
    with pytest.raises(TurnFailedError, match="was still calling tools"):
        _ = await NativeRuntime(flow, wrong, tools=TOOLS).speak(
            request(flow, "writer", ("critic",))
        )


# ── end to end ────────────────────────────────────────────────────────────────


async def test_handoffs_and_finish_route_a_conversation() -> None:
    flow = handoff_flow()

    @dataclass
    class BySpeaker:
        """The writer hands off; the critic finishes."""

        async def complete(
            self, messages: list[Message], system: str = "", **kwargs: float
        ) -> tuple[str, Mapping[str, object]]:
            raise AssertionError((messages, system, kwargs))

        async def complete_with_tools(
            self,
            messages: list[ToolMessage],
            tools: list[ToolSpec],
            system: str = "",
            **kwargs: float,
        ) -> ToolCompletion:
            _ = messages, kwargs
            if system.startswith("You improve"):
                assert names(tools) == [HANDOFF_TOOL]
                return calling((HANDOFF_TOOL, {"to": "critic"}), text="v1")
            assert names(tools) == [FINISH_TOOL]
            return calling((FINISH_TOOL, {}), text="Looks good.")

    events: list[Event] = []

    async def listen(event: Event) -> None:
        events.append(event)

    engine = Engine(flow, NativeRuntime(flow, BySpeaker()), listen, random.Random(0))  # noqa: S311 - seeded
    outcome = await engine.run({"id": 1, "text": "a draft"})
    turns = [(e.speaker, e.text) for e in events if e.event == "turn"]
    assert turns == [("writer", "v1"), ("critic", "Looks good.")]
    ends = [e.reason for e in events if e.event == "end"]
    assert ends == ["finish"]
    assert outcome.output == {"id": 1, "text": "v1"}


# ── the flow's own tools ──────────────────────────────────────────────────────


def word_count(text: str) -> int:
    """Count the words in a text."""
    return len(text.split())


def fails(text: str) -> int:
    raise ValueError(text)


TOOLS: dict[str, Toolset] = {
    "count": FunctionTool.of(word_count, "count"),
    "fails": FunctionTool.of(fails, "fails"),
}


def tool_flow() -> Flow:
    """The handoff flow, with the writer also offered two tools of its own."""
    raw = handoff_flow().to_json()
    put(raw, "tools", {"count": {"kind": "registered", "name": "text.count"}})
    put(raw, "tools.fails", {"kind": "registered", "name": "fails"})
    put(raw, "participants.writer.tools", ["count", "fails"])
    return waldiez.load(raw).flow


async def test_a_turn_is_offered_its_own_tools_after_the_engines() -> None:
    flow = tool_flow()
    completer = Tooling([saying("v1")])
    reply = await NativeRuntime(flow, completer, tools=TOOLS).speak(
        request(flow, "writer", ("critic",))
    )
    _, tools, _ = completer.calls[0]
    assert names(tools) == [HANDOFF_TOOL, "count", "fails"]
    assert tools[1]["description"] == "Count the words in a text."
    assert (reply.text, reply.tools) == ("v1", ())


async def test_a_tool_call_is_answered_and_the_model_asked_again() -> None:
    flow = tool_flow()
    completer = Tooling(
        [
            calling(("count", {"text": "one two three"}), ("fails", {"text": "nope"})),
            calling(("count", {}), ("count", {"text": "a b"})),
            saying("v1"),
        ]
    )
    reply = await NativeRuntime(flow, completer, tools=TOOLS).speak(request(flow, "writer"))
    assert (reply.text, reply.tools, reply.cost_usd) == ("v1", ("count", "fails"), 0.75)
    second, _, _ = completer.calls[1]
    assert second[1:] == [
        ASKED,
        {"role": "tool", "tool_call_id": "call-0", "name": "count", "content": "3"},
        {
            "role": "tool",
            "tool_call_id": "call-1",
            "name": "fails",
            "content": "ValueError: nope",
            "is_error": True,
        },
    ]
    third, _, _ = completer.calls[2]
    assert third[-2]["content"] == "the arguments do not fit: text: Field required"
    assert third[-1]["content"] == "2"


async def test_a_turn_that_ends_keeps_the_tools_it_called() -> None:
    flow = tool_flow()
    completer = Tooling(
        [calling(("count", {"text": "x"}), (HANDOFF_TOOL, {"to": "critic"}), text="v1")]
    )
    reply = await NativeRuntime(flow, completer, tools=TOOLS).speak(
        request(flow, "writer", ("critic",))
    )
    assert (reply.handoff, reply.tools) == ("critic", ("count",))


async def test_a_tool_the_runtime_was_not_given_stops_the_turn() -> None:
    flow = tool_flow()
    with pytest.raises(UnsupportedTurnError, match="tool 'count', which this runtime"):
        _ = await NativeRuntime(flow, Tooling([])).speak(request(flow, "writer"))


# ── function participants ─────────────────────────────────────────────────────


def function_flow(args: JsonObject | None) -> Flow:
    """The review example, with a word counter speaking after the writer."""
    raw = waldiez.load(HERE / "flows" / "review.waldiez").flow.to_json()
    put(raw, "tools", {"count": {"kind": "registered", "name": "text.count"}})
    counter: JsonObject = {"kind": "function", "name": "counter", "tool": "count"}
    if args is not None:
        counter["args"] = args
    put(raw, "participants.counter", counter)
    return waldiez.load(raw).flow


async def test_a_function_turn_calls_its_tool_on_the_last_message_by_default() -> None:
    flow = function_flow(None)
    req = SpeakRequest(
        "review",
        "counter",
        flow.participants["counter"],
        (Entry("start", "", "Improve this draft."),),
        {"last": {"text": "one two", "speaker": "writer"}},
    )
    reply = await NativeRuntime(flow, Tooling([]), tools=TOOLS).speak(req)
    assert (reply.text, reply.value, reply.tools, reply.cost_usd) == ("2", 2, ("count",), 0.0)
    assert unsupported(flow) == []


async def test_a_function_turn_renders_its_args_and_fails_the_run_when_its_tool_fails() -> None:
    flow = function_flow({"text": "{input.text} and more"})
    req = SpeakRequest(
        "review", "counter", flow.participants["counter"], (), {"input": {"text": "a b c"}}
    )
    reply = await NativeRuntime(flow, Tooling([]), tools=TOOLS).speak(req)
    assert reply.value == len(["a", "b", "c", "and", "more"])
    broken = NativeRuntime(flow, Tooling([]), tools={"count": TOOLS["fails"]})
    with pytest.raises(ToolError, match="ValueError: a b c and more"):
        _ = await broken.speak(req)
