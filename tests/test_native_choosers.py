# SPDX-License-Identifier: Apache-2.0
"""A participant choosing the next speaker in the native runtime, by its kind."""

import random

import pytest
from pydantic import JsonValue

import waldiez
from tests.conftest import HERE, put
from tests.test_native import Recording
from tests.test_native_people import Person
from waldiez.engine import ChooseRequest, Engine, Entry, Event, Picked, TurnFailedError
from waldiez.engine.native import (
    WHO_NEXT,
    NativeRuntime,
    Question,
    UnsupportedTurnError,
    asks_for_words,
    unsupported,
)
from waldiez.flow.model import ByParticipant, Flow, JsonObject
from waldiez.tools import FunctionTool

HISTORY = (Entry("start", "", "Improve this draft."), Entry("turn", "writer", "v1"))
NAMES: JsonObject = {"input": {"text": "cats"}, "last": {"text": "v1", "speaker": "writer"}}

COORDINATORS: dict[str, JsonObject] = {
    "lead": {
        "kind": "llm",
        "name": "lead",
        "prompt": "You lead a review about {input.text}.",
        "model": "default",
    },
    "editor": {"kind": "human", "name": "editor", "timeout_s": 60},
    "picker": {"kind": "function", "name": "picker", "tool": "pick"},
    "router": {"kind": "agent", "name": "router", "actor": "routing-desk", "timeout_s": 5},
}


def chosen_by(coordinator: str) -> Flow:
    """The review example, its next speaker after the writer chosen by ``coordinator``."""
    raw = waldiez.load(HERE / "flows" / "review.waldiez").flow.to_json()
    put(raw, "tools", {"pick": {"kind": "registered", "name": "routing.pick"}})
    put(raw, f"participants.{coordinator}", COORDINATORS[coordinator])
    put(raw, "participants.writer.description", "Writes the draft.")
    put(raw, "participants.critic.description", "Reviews the draft.")
    put(
        raw,
        "conversations.review.routing.default",
        {"kind": "choose", "among": ["writer", "critic"], "by": {"participant": coordinator}},
    )
    return waldiez.load(raw).flow


def choice(coordinator: str, prompt: str | None = None) -> ChooseRequest:
    return ChooseRequest(
        conversation="review",
        among=("writer", "critic"),
        by=ByParticipant(participant=coordinator),
        descriptions={"writer": "Writes the draft.", "critic": "Reviews the draft."},
        prompt=prompt,
        history=HISTORY,
        names=NAMES,
    )


def pick(text: str) -> str:
    """Says who speaks next: the critic once there is a draft."""
    return "critic " if text != "" else "writer"


# ── llm ───────────────────────────────────────────────────────────────────────


async def test_an_llm_coordinator_picks_with_its_own_prompt_and_model() -> None:
    completer = Recording(["`critic`."])
    runtime = NativeRuntime(chosen_by("lead"), completer)
    assert await runtime.choose(choice("lead", "Pick for {input.text}.")) == Picked("critic", 0.25)
    messages, system, _ = completer.calls[0]
    assert system.startswith(
        "You lead a review about cats.\n\nPick for cats.\n\nYou pick who speaks next"
    )
    assert "- critic: Reviews the draft." in system
    assert messages == [{"role": "user", "content": "Improve this draft.\n\nwriter: v1"}]


async def test_an_llm_coordinator_with_a_prompt_in_lines_and_no_choice_prompt() -> None:
    raw = chosen_by("lead").to_json()
    put(raw, "participants.lead.prompt", ["You lead.", "Be brief."])
    completer = Recording(["writer"])
    runtime = NativeRuntime(waldiez.load(raw).flow, completer)
    assert await runtime.choose(choice("lead")) == Picked("writer", 0.25)
    assert completer.calls[0][1].startswith("You lead.\nBe brief.\n\nYou pick who speaks next")


# ── human ─────────────────────────────────────────────────────────────────────


async def test_a_person_picks_among_the_candidates_names() -> None:
    raw = chosen_by("editor").to_json()
    put(raw, "participants.critic.name", "the critic")
    flow = waldiez.load(raw).flow
    person = Person([" the critic ", "nobody"])
    runtime = NativeRuntime(flow, Recording([]), operator=person)
    assert await runtime.choose(choice("editor")) == Picked("critic")
    assert person.asked == [
        Question(
            text=f"{WHO_NEXT}\n\n- writer: Writes the draft.\n- the critic: Reviews the draft.",
            options=("writer", "the critic"),
            context="writer: v1",
            timeout_s=60,
        )
    ]
    assert await runtime.choose(choice("editor")) == Picked("nobody")  # the core refuses it


async def test_a_person_is_asked_the_choice_prompt_when_it_has_one() -> None:
    person = Person(["writer"])
    runtime = NativeRuntime(chosen_by("editor"), Recording([]), operator=person)
    _ = await runtime.choose(choice("editor", "Who next, on {input.text}?"))
    assert person.asked[0].text.startswith("Who next, on cats?\n\n- writer:")


async def test_a_person_who_does_not_pick_in_time_fails_the_conversation() -> None:
    class Away:
        async def ask(self, question: Question, /) -> str:
            raise TimeoutError(question.text)

    runtime = NativeRuntime(chosen_by("editor"), Recording([]), operator=Away())
    with pytest.raises(TurnFailedError, match="editor did not answer within 60s"):
        _ = await runtime.choose(choice("editor"))
    alone = NativeRuntime(chosen_by("editor"), Recording([]))
    with pytest.raises(UnsupportedTurnError, match="human participants without a way to ask"):
        _ = await alone.choose(choice("editor"))


# ── function and agent ────────────────────────────────────────────────────────


async def test_a_function_coordinator_returns_the_id() -> None:
    tools = {"pick": FunctionTool.of(pick, "pick")}
    runtime = NativeRuntime(chosen_by("picker"), Recording([]), tools=tools)
    assert await runtime.choose(choice("picker")) == Picked("critic")


async def test_an_agent_coordinator_is_sent_the_last_message_and_the_candidates() -> None:
    sent: list[tuple[str, JsonValue, float | None]] = []

    async def asker(actor: str, payload: JsonValue, timeout_s: float | None) -> object:
        sent.append((actor, payload, timeout_s))
        return " writer\n"

    runtime = NativeRuntime(chosen_by("router"), Recording([]), asker=asker)
    assert await runtime.choose(choice("router")) == Picked("writer")
    assert sent == [("routing-desk", {"text": "v1", "among": ["writer", "critic"]}, 5)]


async def test_an_agent_coordinator_that_is_silent_fails_the_conversation() -> None:
    async def silent(actor: str, payload: JsonValue, timeout_s: float | None) -> object:
        raise TimeoutError((actor, payload, timeout_s))

    runtime = NativeRuntime(chosen_by("router"), Recording([]), asker=silent)
    with pytest.raises(TurnFailedError, match="router: 'routing-desk' did not answer in time"):
        _ = await runtime.choose(choice("router"))


# ── in a run, and what is checked up front ────────────────────────────────────


async def test_a_pick_is_not_a_turn() -> None:
    flow = chosen_by("editor")
    events: list[Event] = []

    async def listen(event: Event) -> None:
        events.append(event)

    person = Person(["critic"])
    runtime = NativeRuntime(flow, Recording(["v1", "APPROVED"]), operator=person)
    engine = Engine(flow, runtime, listen, random.Random(0))  # noqa: S311 - seeded
    outcome = await engine.run({"id": "d0", "text": "a draft"})
    turns = [(e.speaker, e.text) for e in events if e.event == "turn"]
    assert turns == [("writer", "v1"), ("critic", "APPROVED")]
    assert person.asked[0].context == "writer: v1"
    assert outcome.output == {"id": "d0", "text": "v1"}


def test_every_kind_of_coordinator_is_supported() -> None:
    for coordinator in COORDINATORS:
        assert unsupported(chosen_by(coordinator)) == []


def test_a_person_only_choosing_needs_no_options_of_their_own() -> None:
    flow = chosen_by("editor")
    assert unsupported(flow) == []
    raw = flow.to_json()
    put(raw, "conversations.review.participants", ["writer", "critic", "editor"])
    speaking = waldiez.load(raw).flow
    assert unsupported(speaking) == []
    assert asks_for_words(flow) == []
    assert asks_for_words(speaking) == ["/participants/editor"]  # its own turns, in words


def test_the_candidates_a_person_picks_among_must_fit_wactorz() -> None:
    raw = chosen_by("editor").to_json()
    put(raw, "participants.critic.name", "writer")
    found = [str(p) for p in unsupported(waldiez.load(raw).flow)]
    assert found == ["/conversations/review/routing/default/by: option 'writer' offered twice"]
