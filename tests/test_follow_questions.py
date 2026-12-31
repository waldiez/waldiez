# SPDX-License-Identifier: Apache-2.0
"""How a run on a guest wactorz puts its questions to the person when things go wrong.

The dashboard that does not answer for a moment, a question answered in the
dashboard's own Inbox while the person is asked here, an answer too late for its
question, and a person's side that fails: none leaves a run hanging, and none
hides how the run ended.
"""

import asyncio
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import pytest

from tests.test_follow import AGENT, Dashboard, Person, dashboard, heard
from waldiez.agent import question_id
from waldiez.engine.native import Question
from waldiez.follow import follow
from waldiez.launch import Launched

if TYPE_CHECKING:
    from pydantic import JsonValue

__all__ = ["dashboard"]  # the fixture, shared


def asked(run: str, seq: int, text: str, options: list["JsonValue"] | None = None) -> "JsonValue":
    return {
        "id": question_id(run, seq),
        "agent_id": "a1",
        "agent": AGENT,
        "text": text,
        "options": [] if options is None else options,
        "context": "",
    }


async def test_a_dashboard_that_does_not_answer_for_a_moment_is_asked_again(
    dashboard: tuple[Dashboard, Launched],
) -> None:
    board, running = dashboard
    board.failed_listings = 3
    # Still open once answered, until the run ends two listings later: asked once all the same.
    board.questions = [asked("r1", 2, "Why?")]
    since: list[None] = []

    def listed() -> None:
        if board.answers != []:
            since.append(None)
            if since == [None, None]:
                board.event("r1", {"event": "done", "outcome": "success"})

    board.on_listed = listed
    _events, how = heard()
    how.operator = Person(["because"])
    done = await follow(running, {}, how)
    assert done["outcome"] == "success"
    assert board.answers == [{"text": "because"}]


@dataclass
class Slow:
    """Answers "ok" at once, except to "first", which it waits on until withdrawn."""

    asked: list[str] = field(default_factory=list)
    withdrawn: list[str] = field(default_factory=list)

    async def ask(self, question: Question, /) -> str:
        self.asked.append(question.text)
        if question.text == "first":
            try:
                _ = await asyncio.Event().wait()
            except asyncio.CancelledError:
                self.withdrawn.append(question.text)
                raise
        return "ok"


async def test_a_question_answered_elsewhere_is_withdrawn_and_the_next_one_asked(
    dashboard: tuple[Dashboard, Launched],
) -> None:
    board, running = dashboard
    board.questions = [asked("r1", 2, "first"), asked("r0", 2, "Not ours")]
    _events, how = heard()
    person = Slow()
    how.operator = person
    polled = asyncio.Event()
    board.on_listed = lambda: polled.set() if person.asked != [] else None
    following = asyncio.create_task(follow(running, {}, how))
    _ = await polled.wait()  # asked, and still open on the next look
    # Answered in the dashboard's Inbox: no longer open; the run asks again.
    board.questions = [asked("r1", 3, "second"), asked("r0", 2, "Not ours")]
    done = await following
    assert done["outcome"] == "success"
    assert person.asked == ["first", "second"]
    assert person.withdrawn == ["first"]
    assert board.answers == [{"text": "ok"}]


async def test_an_answer_too_late_for_its_question_does_not_hide_how_the_run_ended(
    dashboard: tuple[Dashboard, Launched],
) -> None:
    board, running = dashboard
    board.answered_status = 404
    board.questions = [asked("r1", 2, "Approve?", ["yes", "no"]), asked("r0", 2, "x")]
    _events, how = heard()
    how.operator = Person(["yes"])
    done = await follow(running, {}, how)
    assert done == {"run": "r1", "event": "done", "outcome": "success"}


async def test_a_person_side_that_fails_ends_the_follow_with_its_error(
    dashboard: tuple[Dashboard, Launched],
) -> None:
    board, running = dashboard
    board.questions = [asked("r1", 2, "Why?")]

    class Gone:
        async def ask(self, _question: Question, /) -> str:
            raise EOFError

    _events, how = heard()
    how.operator = Gone()
    with pytest.raises(EOFError):
        _ = await follow(running, {}, how)


async def test_an_answer_that_cannot_be_sent_is_sent_again(
    dashboard: tuple[Dashboard, Launched],
) -> None:
    board, running = dashboard
    board.unsent = 3
    board.questions = [asked("r1", 2, "Why?"), asked("r0", 2, "x")]
    _events, how = heard()
    person = Person(["because"])
    how.operator = person
    assert (await follow(running, {}, how))["outcome"] == "success"
    assert board.answers == [{"text": "because"}]
    assert len(person.asked) == 1


async def test_an_answer_that_cannot_be_sent_is_let_go_once_its_question_is_closed(
    dashboard: tuple[Dashboard, Launched],
) -> None:
    board, running = dashboard
    board.unsent = 1_000_000
    board.questions = [asked("r1", 2, "Why?")]

    def listed() -> None:
        if board.unsent < 1_000_000 - 2:
            if board.questions == []:
                board.event("r1", {"event": "done", "outcome": "success"})
            board.questions = []

    board.on_listed = listed
    _events, how = heard()
    how.operator = Person(["because"])
    assert (await follow(running, {}, how))["outcome"] == "success"
    assert board.answers == []
