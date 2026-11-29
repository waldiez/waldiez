# SPDX-License-Identifier: Apache-2.0
"""People and other actors in the native runtime: `human` and `agent` participants."""

from dataclasses import dataclass, field

import pytest
from pydantic import JsonValue

import waldiez
from tests.conftest import HERE, drop, put
from tests.test_native import Recording
from waldiez.engine import Entry, Reply, SpeakRequest, TurnFailedError
from waldiez.engine.native import (
    NativeRuntime,
    Question,
    UnsupportedTurnError,
    asks_for_words,
    human_options,
    unsupported,
)
from waldiez.flow.model import Flow, HumanParticipant, JsonObject

SUPPORT = HERE / "flows" / "support.waldiez"

HISTORY = (Entry("start", "", "Ticket 7: refund 900"), Entry("turn", "billing", "Refund 900 EUR"))


def support(edit: JsonObject | None = None) -> Flow:
    """The support example, with ``edit``'s dotted paths set."""
    raw = waldiez.load(SUPPORT).flow.to_json()
    for path, value in (JsonObject() if edit is None else edit).items():
        if value is None:
            drop(raw, path)
        else:
            put(raw, path, value)
    return waldiez.load(raw).flow


@dataclass
class Person:
    """An operator who answers each question with the next of ``answers``."""

    answers: list[str]
    asked: list[Question] = field(default_factory=list[Question])

    async def ask(self, question: Question, /) -> str:
        self.asked.append(question)
        return self.answers[len(self.asked) - 1]


def supervisor_turn(
    flow: Flow, handoffs: tuple[str, ...] = (), *, can_finish: bool = False
) -> SpeakRequest:
    part = flow.participants["supervisor"]
    names: JsonObject = {"last": {"text": "Refund 900 EUR", "speaker": "billing"}}
    return SpeakRequest("desk", "supervisor", part, HISTORY, names, handoffs, can_finish)


# ── human ─────────────────────────────────────────────────────────────────────


async def test_a_person_is_asked_the_rendered_prompt_and_answers_with_an_option() -> None:
    flow = support()
    person = Person(["approve"])
    runtime = NativeRuntime(flow, Recording([]), operator=person)
    reply = await runtime.speak(supervisor_turn(flow))
    assert reply == Reply(text="approve", value="approve")
    assert person.asked == [
        Question(
            text="Approve this refund?\n\nRefund 900 EUR",
            options=("approve", "reject"),
            context="billing: Refund 900 EUR",
            timeout_s=3600,
        )
    ]


async def test_a_person_with_nothing_to_pick_answers_in_words() -> None:
    flow = support({"participants.supervisor.options": None})
    person = Person(["Only if the order is older than a week."])
    runtime = NativeRuntime(flow, Recording([]), operator=person)
    reply = await runtime.speak(supervisor_turn(flow))
    words = "Only if the order is older than a week."
    assert reply == Reply(text=words, value=words)
    [question] = person.asked
    assert (question.options, question.words) == ((), True)
    assert unsupported(flow, other_models=True) == []


@pytest.mark.parametrize(
    ("edit", "where"),
    [
        ({}, []),
        ({"participants.supervisor.options": None}, ["/participants/supervisor"]),
        (  # it may hand off, but to nobody in its conversation
            {
                "participants.supervisor.options": None,
                "participants.supervisor.handoffs": {"to": ["status"]},
            },
            ["/participants/supervisor"],
        ),
        (
            {
                "participants.supervisor.options": None,
                "participants.supervisor.handoffs": {"finish": True},
            },
            [],
        ),
    ],
)
def test_where_a_flow_asks_for_words_is_known_up_front(edit: JsonObject, where: list[str]) -> None:
    assert asks_for_words(support(edit)) == where


async def test_a_person_may_hand_off_or_finish_when_offered() -> None:
    flow = support(
        {"participants.supervisor.handoffs": {"to": ["billing", "tech"], "finish": True}}
    )
    person = Person(["Hand off to tech", "Finish", " reject "])
    runtime = NativeRuntime(flow, Recording([]), operator=person)
    turn = supervisor_turn(flow, ("tech",), can_finish=True)
    assert await runtime.speak(turn) == Reply(text="", handoff="tech")
    assert person.asked[0].options == ("approve", "reject", "Hand off to tech", "Finish")
    assert await runtime.speak(turn) == Reply(text="", finish=True)
    assert await runtime.speak(turn) == Reply(text="reject", value="reject")


async def test_an_option_of_its_own_is_never_read_as_a_handoff() -> None:
    flow = support({"participants.supervisor.options": ["Finish", "Hand off to tech"]})
    person = Person(["Finish", "Hand off to tech"])
    runtime = NativeRuntime(flow, Recording([]), operator=person)
    turn = supervisor_turn(flow, ("tech",), can_finish=True)
    assert await runtime.speak(turn) == Reply(text="Finish", value="Finish")
    assert await runtime.speak(turn) == Reply(text="Hand off to tech", value="Hand off to tech")


async def test_with_no_prompt_or_history_the_person_is_told_whose_turn_it_is() -> None:
    raw = waldiez.load(SUPPORT).flow.to_json()
    supervisor = raw["participants"]
    assert isinstance(supervisor, dict)
    part = supervisor["supervisor"]
    assert isinstance(part, dict)
    del part["prompt"]
    flow = waldiez.load(raw).flow
    person = Person(["approve"])
    request = SpeakRequest("desk", "supervisor", flow.participants["supervisor"], (), {})
    _ = await NativeRuntime(flow, Recording([]), operator=person).speak(request)
    assert (person.asked[0].text, person.asked[0].context) == ("Your turn as supervisor.", "")
    start_only = SpeakRequest(
        "desk", "supervisor", flow.participants["supervisor"], HISTORY[:1], {}
    )
    again = Person(["approve"])
    _ = await NativeRuntime(flow, Recording([]), operator=again).speak(start_only)
    assert again.asked[0].context == "Ticket 7: refund 900"


def test_every_option_a_person_may_be_offered_is_known_up_front() -> None:
    flow = support({"participants.supervisor.handoffs": {"to": ["billing"], "finish": True}})
    part = flow.participants["supervisor"]
    assert isinstance(part, HumanParticipant)
    assert human_options(flow, part) == ("approve", "reject", "Hand off to billing", "Finish")


@pytest.mark.parametrize(
    ("edit", "problem"),
    [
        (
            {"participants.supervisor.options": [f"o{i}" for i in range(11)]},
            "more than 10 options for a person, with its handoffs",
        ),
        ({"participants.supervisor.options": ["  "]}, "option '' (1 to 60 characters)"),
        ({"participants.supervisor.options": ["x" * 61]}, f"option '{'x' * 61}' (1 to 60"),
        ({"participants.supervisor.options": ["Yes", "yes"]}, "option 'yes' offered twice"),
        (
            {
                "participants.supervisor.options": ["Finish"],
                "participants.supervisor.handoffs": {"finish": True},
            },
            "option 'Finish' offered twice",
        ),
    ],
)
def test_options_a_person_cannot_be_shown_are_refused_up_front(
    edit: JsonObject, problem: str
) -> None:
    found = [str(p) for p in unsupported(support(edit), other_models=True)]
    assert len(found) >= 1
    assert found[0].startswith(f"/participants/supervisor: {problem}")


def test_a_person_with_only_handoffs_to_offer_needs_no_options() -> None:
    edit: JsonObject = {
        "participants.supervisor.options": [],
        "participants.supervisor.handoffs": {"to": ["billing"]},
    }
    assert unsupported(support(edit), other_models=True) == []


# ── agent ─────────────────────────────────────────────────────────────────────


@dataclass
class Actors:
    """Answers each task with the next of ``replies``, remembering what it was sent."""

    replies: list[object]
    sent: list[tuple[str, JsonValue, float | None]] = field(
        default_factory=list[tuple[str, JsonValue, float | None]]
    )

    async def __call__(self, actor: str, payload: JsonValue, timeout_s: float | None) -> object:
        self.sent.append((actor, payload, timeout_s))
        return self.replies[len(self.sent) - 1]


async def test_an_actor_is_sent_the_last_message_and_its_reply_is_the_turn() -> None:
    flow = support()
    actors = Actors([{"up": ["api"], "down": []}, object()])
    runtime = NativeRuntime(flow, Recording([]), asker=actors)
    part = flow.participants["status"]
    request = SpeakRequest("status-check", "status", part, HISTORY, {})
    reply = await runtime.speak(request)
    assert reply == Reply(text='{"up": ["api"], "down": []}', value={"up": ["api"], "down": []})
    assert actors.sent == [("uptime", {"text": "Refund 900 EUR"}, 30)]
    odd = await runtime.speak(SpeakRequest("status-check", "status", part, (), {}))
    assert isinstance(odd.value, str)
    assert odd.value.startswith("<object object")
    assert actors.sent[1][1] == {"text": ""}


async def test_people_and_actors_need_a_way_to_reach_them() -> None:
    flow = support()
    runtime = NativeRuntime(flow, Recording([]))
    with pytest.raises(UnsupportedTurnError, match="human participants without a way to ask"):
        _ = await runtime.speak(supervisor_turn(flow))
    agent = SpeakRequest("status-check", "status", flow.participants["status"], (), {})
    with pytest.raises(UnsupportedTurnError, match="agent participants without a way to ask"):
        _ = await runtime.speak(agent)


@dataclass
class Silent:
    """An operator nobody answers."""

    async def ask(self, _question: Question, /) -> str:
        raise TimeoutError


async def test_a_person_who_does_not_answer_fails_the_turn() -> None:
    flow = support()
    runtime = NativeRuntime(flow, Recording([]), operator=Silent())
    with pytest.raises(TurnFailedError, match=r"^supervisor did not answer within 3600s$"):
        _ = await runtime.speak(supervisor_turn(flow))
    untimed = support({"participants.supervisor.timeout_s": None})
    runtime = NativeRuntime(untimed, Recording([]), operator=Silent())
    with pytest.raises(TurnFailedError, match=r"^supervisor did not answer$"):
        _ = await runtime.speak(supervisor_turn(untimed))


@pytest.mark.parametrize(
    ("raised", "reason"),
    [
        (TimeoutError(), "service status: 'uptime' did not answer in time"),
        (LookupError("no agent named 'uptime'"), "service status: 'uptime': no agent named"),
        (RuntimeError("it failed"), "service status: 'uptime': it failed"),
    ],
)
async def test_an_actor_that_cannot_answer_fails_the_turn(raised: Exception, reason: str) -> None:
    async def failing(_actor: str, _payload: JsonValue, _timeout_s: float | None) -> object:
        raise raised

    flow = support()
    runtime = NativeRuntime(flow, Recording([]), asker=failing)
    request = SpeakRequest("status-check", "status", flow.participants["status"], (), {})
    with pytest.raises(TurnFailedError, match=f"^{reason}"):
        _ = await runtime.speak(request)
