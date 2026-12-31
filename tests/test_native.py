# SPDX-License-Identifier: Apache-2.0
"""The native runtime: model calls, choices and summaries."""

import random
from collections.abc import Mapping
from dataclasses import dataclass, field

import pytest
from wactorz.agents.llm.providers.fake import FakeProvider

import waldiez
from tests.conftest import HERE, node, obj, put
from waldiez.engine import (
    ChooseRequest,
    Engine,
    Entry,
    Event,
    Picked,
    SpeakRequest,
    SummaryRequest,
    Written,
)
from waldiez.engine.native import (
    DEFAULT_SUMMARY_PROMPT,
    Completer,
    Message,
    NativeRuntime,
    NoSystemModelError,
    ToolCompletion,
    ToolMessage,
    ToolSpec,
    UnsupportedModelError,
    UnsupportedTurnError,
    unsupported,
    uses_system_model,
)
from waldiez.flow.model import ByModel, ByParticipant, Flow, JsonObject, Model, Summary


@dataclass
class Recording:
    """A completer that answers in order and remembers every call."""

    replies: list[str]
    usage: Mapping[str, object] = field(default_factory=lambda: {"cost_usd": 0.25})
    calls: list[tuple[list[Message], str, dict[str, float]]] = field(
        default_factory=list[tuple[list[Message], str, dict[str, float]]]
    )

    async def complete(
        self, messages: list[Message], system: str = "", **kwargs: float
    ) -> tuple[str, Mapping[str, object]]:
        self.calls.append((messages, system, kwargs))
        return self.replies[min(len(self.calls) - 1, len(self.replies) - 1)], self.usage

    async def complete_with_tools(
        self,
        messages: list[ToolMessage],
        tools: list[ToolSpec],
        system: str = "",
        **kwargs: float,
    ) -> ToolCompletion:
        raise AssertionError((messages, tools, system, kwargs))  # these flows offer no tools


def review_flow() -> Flow:
    return waldiez.load(HERE / "flows" / "review.waldiez").flow


# ── end to end on a wactorz provider ──────────────────────────────────────────


async def test_the_review_example_runs_on_a_wactorz_provider() -> None:
    flow = review_flow()
    provider: Completer = FakeProvider(
        script={
            "Improve": "v1",  # shorter than every later key: the longest key wins
            "writer: v1": "too long",
            "critic: too long": "v2",
            "writer: v2": "Good now. APPROVED",
        }
    )
    events: list[Event] = []

    async def listen(event: Event) -> None:
        events.append(event)

    runtime = NativeRuntime(flow, provider)
    engine = Engine(flow, runtime, listen, random.Random(0))  # noqa: S311 - seeded
    outcome = await engine.run({"id": 7, "text": "a draft"})
    turns = [(e.speaker, e.text) for e in events if e.event == "turn"]
    assert turns == [
        ("writer", "v1"),
        ("critic", "too long"),
        ("writer", "v2"),
        ("critic", "Good now. APPROVED"),
    ]
    assert outcome.output == {"id": 7, "text": "v2"}
    assert all(e.cost_usd > 0 for e in events if e.event == "turn")


async def test_a_turn_renders_the_prompt_and_passes_the_model_params() -> None:
    raw = waldiez.load(HERE / "flows" / "review.waldiez").flow.to_json()
    put(
        raw,
        "models.default",
        {"provider": "system", "params": {"temperature": 0.2, "max_tokens": 64}},
    )
    put(raw, "participants.writer.prompt", ["Improve drafts about {input.text}.", "Be brief."])
    flow = waldiez.load(raw).flow
    completer = Recording(["v1"])
    request = SpeakRequest(
        "review",
        "writer",
        flow.participants["writer"],
        (Entry("start", "", "go"),),
        {"input": {"text": "cats"}},
    )
    reply = await NativeRuntime(flow, completer).speak(request)
    assert (reply.text, reply.cost_usd) == ("v1", 0.25)
    messages, system, params = completer.calls[0]
    assert system == "Improve drafts about cats.\nBe brief."
    assert messages == [{"role": "user", "content": "go"}]
    assert params == {"temperature": 0.2, "max_tokens": 64}


# ── choices and summaries ─────────────────────────────────────────────────────


def choose_request(by: ByModel | ByParticipant, prompt: str | None = None) -> ChooseRequest:
    return ChooseRequest(
        conversation="review",
        among=("writer", "critic"),
        by=by,
        descriptions={"writer": "Writes.", "critic": "Reviews."},
        prompt=prompt,
        history=(Entry("start", "", "go"),),
        names={"input": {"topic": "cats"}},
    )


@pytest.mark.parametrize(
    ("reply", "picked"),
    [
        ("critic", "critic"),
        ("`writer`.", "writer"),
        ("I pick critic, clearly.", "critic"),
        ("**Critic**", "critic"),
        ('{"id": "critic"}', "critic"),
        ("_critic_", "critic"),
        ("The CRITIC!", "critic"),
        ("Not the writers' turn: critic", "critic"),
    ],
)
async def test_a_model_picks_and_the_core_checks(reply: str, picked: str) -> None:
    completer = Recording([reply])
    runtime = NativeRuntime(review_flow(), completer)
    assert await runtime.choose(
        choose_request(ByModel(model="default"), "About {input.topic}.")
    ) == Picked(picked, 0.25)
    messages, system, _ = completer.calls[0]
    assert system.startswith("About cats.\n\nYou pick who speaks next")
    assert "- critic: Reviews." in system
    assert messages == [{"role": "user", "content": "go"}]


async def test_a_pick_of_no_one_or_of_several_is_asked_again() -> None:
    completer = Recording(["critic, since writer already spoke", "nobody", "critic"])
    runtime = NativeRuntime(review_flow(), completer)
    request = choose_request(ByModel(model="default"), None)
    assert await runtime.choose(request) == Picked("critic", 0.75)
    asked = [messages[0]["content"] for messages, _, _ in completer.calls]
    assert asked[0] == "go"
    assert asked[1].startswith("go\n\nYou replied 'critic, since writer already spoke', which")
    assert asked[2].endswith("Reply with one of these ids and nothing else: writer, critic.")
    completer = Recording(["nobody"])
    runtime = NativeRuntime(review_flow(), completer)
    assert await runtime.choose(request) == Picked("nobody", 0.75)  # the core refuses it


async def test_summaries_use_their_prompt_or_the_default() -> None:
    completer = Recording(["in short"])
    runtime = NativeRuntime(review_flow(), completer)
    history = (Entry("start", "", "go"), Entry("turn", "writer", "v1"))
    request = SummaryRequest("review", Summary(), history, {})
    assert await runtime.summarize(request) == Written("in short", 0.25)
    assert completer.calls[0][1] == DEFAULT_SUMMARY_PROMPT
    assert completer.calls[0][0] == [{"role": "user", "content": "go\n\nwriter: v1"}]
    _ = await runtime.summarize(SummaryRequest("review", Summary(prompt="Two lines."), history, {}))
    assert completer.calls[1][1] == "Two lines."


# ── models ────────────────────────────────────────────────────────────────────


def test_models_resolve_to_the_system_or_a_resolver() -> None:
    raw = review_flow().to_json()
    put(raw, "models.fast", {"provider": "anthropic", "model": "claude-haiku-5-5"})
    put(raw, "models.default", {"provider": "system"})
    flow = waldiez.load(raw).flow
    system, other = Recording(["s"]), Recording(["o"])
    runtime = NativeRuntime(flow, system)
    assert runtime.model(None) == (system, {})
    bare = review_flow().to_json()
    del bare["models"]
    for part in ("writer", "critic"):
        del obj(node(bare, f"participants.{part}"))["model"]
    assert NativeRuntime(waldiez.load(bare).flow, system).model(None) == (system, {})  # no models
    with pytest.raises(UnsupportedModelError, match="'fast' \\(anthropic\\)"):
        _ = runtime.model("fast")
    asked: list[tuple[str, Model]] = []

    def resolve(model_id: str, model: Model) -> Completer:
        asked.append((model_id, model))
        return other

    assert NativeRuntime(flow, system, resolve).model("fast") == (other, {})
    assert asked[0][0] == "fast"


# ── what it does not do yet ───────────────────────────────────────────────────


def test_unsupported_lists_what_the_native_runtime_cannot_run() -> None:
    flow = waldiez.load(HERE / "flows" / "support.waldiez").flow
    found = [str(p) for p in unsupported(flow)]
    assert found == [
        "/participants/triage: models other than the system's (fast: anthropic)",
        "/participants/checker: models other than the system's (fast: anthropic)",
        "/conversations/desk/routing/default/by: models other than the system's (fast: anthropic)",
        "/conversations/desk/result/summary: models other than the system's (fast: anthropic)",
    ]
    with_resolver = [str(p) for p in unsupported(flow, other_models=True)]
    assert with_resolver == []
    assert unsupported(review_flow()) == []


def test_a_flow_uses_the_system_model_unless_every_reference_is_another() -> None:
    assert uses_system_model(review_flow())
    raw = review_flow().to_json()
    put(raw, "models", {"fast": {"provider": "anthropic", "model": "claude-haiku-5-5"}})
    for part in ("writer", "critic"):
        put(raw, f"participants.{part}.model", "fast")
    assert not uses_system_model(waldiez.load(raw).flow)
    put(raw, "conversations.review.result.summary", {"prompt": "Sum up."})
    assert uses_system_model(waldiez.load(raw).flow)  # no model named, no default
    put(raw, "conversations.review.result.summary.model", "fast")
    put(raw, "models.default", {"provider": "system"})
    assert not uses_system_model(waldiez.load(raw).flow)


def test_a_runtime_without_the_system_model_refuses_calls_to_it() -> None:
    runtime = NativeRuntime(review_flow(), None)
    with pytest.raises(NoSystemModelError, match="needs the system's model"):
        _ = runtime.model(None)
    raw = review_flow().to_json()
    put(raw, "models.default", {"provider": "system"})
    with pytest.raises(NoSystemModelError):
        _ = NativeRuntime(waldiez.load(raw).flow, None).model("default")


def test_unsupported_leaves_the_engine_and_the_agents_settings_to_others() -> None:
    raw = review_flow().to_json()
    raw["engine"] = "ag2"  # `waldiez.engine.engines` judges it
    put(raw, "agent.schedule", {"type": "interval", "seconds": 900})  # the agent's to run
    put(raw, "agent.schedule_input", {"text": "the nightly draft"})
    assert unsupported(waldiez.load(raw).flow) == []


def test_the_implicit_default_model_counts_as_used() -> None:
    raw = review_flow().to_json()
    put(raw, "models.default", {"provider": "openai", "model": "gpt-5"})
    for part in ("writer", "critic"):
        del obj(node(raw, f"participants.{part}"))["model"]
    found = [str(p) for p in unsupported(waldiez.load(raw).flow)]
    assert found == [
        "/participants/writer: models other than the system's (default: openai)",
        "/participants/critic: models other than the system's (default: openai)",
    ]


def test_unsupported_finds_a_person_choosing_inside_return_to() -> None:
    raw = review_flow().to_json()
    put(raw, "participants.critic.name", "writer")
    put(raw, "participants.editor", {"kind": "human", "name": "editor"})
    put(
        raw,
        "conversations.inner",
        {"participants": ["critic"], "start": {"speaker": "critic", "message": "-"}},
    )
    put(
        raw,
        "conversations.review.routing.default",
        {
            "kind": "conversation",
            "conversation": "inner",
            "return_to": {
                "kind": "choose",
                "among": ["writer", "critic"],
                "by": {"participant": "editor"},
            },
        },
    )
    found = [str(p) for p in unsupported(waldiez.load(raw).flow)]
    assert found == [
        "/conversations/review/routing/default/return_to/by: option 'writer' offered twice",
    ]


async def test_turns_it_cannot_make_say_so() -> None:
    flow = waldiez.load(HERE / "flows" / "support.waldiez").flow
    runtime = NativeRuntime(flow, Recording(["-"]))
    human = SpeakRequest("desk", "supervisor", flow.participants["supervisor"], (), {})
    with pytest.raises(UnsupportedTurnError, match="human participants without a way to ask"):
        _ = await runtime.speak(human)
    with pytest.raises(UnsupportedTurnError, match="human participants without a way to ask"):
        _ = await runtime.choose(choose_request(ByParticipant(participant="supervisor")))


async def test_usage_without_a_cost_is_free() -> None:
    flow = review_flow()
    request = SpeakRequest("review", "writer", flow.participants["writer"], (), {})
    usages: list[Mapping[str, object]] = [{}, {"cost_usd": True}, {"cost_usd": "1"}]
    for usage in usages:
        reply = await NativeRuntime(flow, Recording(["v"], usage)).speak(request)
        assert reply.cost_usd == 0.0


@pytest.mark.parametrize(
    ("params", "passed"),
    [
        ({"max_tokens": 5}, {"max_tokens": 5}),
        ({"temperature": 0.0}, {"temperature": 0.0}),
        ({}, {}),
    ],
)
def test_only_the_params_a_model_sets_are_passed(
    params: JsonObject, passed: dict[str, float]
) -> None:
    raw = review_flow().to_json()
    put(raw, "models.default.params", params)
    system = Recording(["-"])
    assert NativeRuntime(waldiez.load(raw).flow, system).model("default") == (system, passed)


def test_a_flow_without_models_uses_only_the_systems() -> None:
    raw = review_flow().to_json()
    del raw["models"]
    for part in ("writer", "critic"):
        del obj(node(raw, f"participants.{part}"))["model"]
    assert unsupported(waldiez.load(raw).flow) == []
