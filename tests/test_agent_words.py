# SPDX-License-Identifier: Apache-2.0
"""A person answering a flow agent's run in their own words, and where they may not."""

import asyncio
from typing import TYPE_CHECKING, cast

import pytest
from wactorz.agents.llm.providers.fake import FakeProvider
from wactorz.core.outbound import DASHBOARD, Answer
from wactorz.core.questions import QUESTIONS_KEY
from wactorz.plugins import plugin_from

from tests.test_resume import (
    SCRIPT,
    Broker,
    Operated,
    agent_of,
    answer,
    approval,
    asked,
    nth,
    until,
)
from waldiez.agent import RUNS_KEY, FlowAgent, NoWordsError, question_id
from waldiez.flow.model import JsonObject

if TYPE_CHECKING:
    from pydantic import JsonValue

#: The editor says what it thinks: it has no options to pick from.
IN_WORDS: JsonObject = {"participants.editor.options": None}


@pytest.fixture(autouse=True)
def fresh_book() -> None:
    Operated.book = {}
    Operated.times_out = False
    Broker.told = []
    Broker.heard = {}


async def test_a_person_with_no_options_answers_in_their_own_words() -> None:
    agent = agent_of(approval(IN_WORDS))
    assert agent.asks_words == ["/participants/editor"]
    running = asyncio.create_task(agent.run({"id": "d-1", "text": "a draft"}))
    await asked()
    question = nth(1)
    assert (question.options, question.free_text) == ((), True)
    answer(1, "Good, APPROVED")
    assert await running == {"id": "d-1", "text": "v1"}


class NoWords(Operated):
    """An agent wactorz lets ask for options only (on a node that does not enforce signing)."""

    @property
    def takes_words(self) -> bool:
        return False


def no_words(edit: JsonObject) -> FlowAgent:
    actor = plugin_from(approval(edit)).build(
        llm_provider=FakeProvider(script=SCRIPT), mixin=NoWords
    )
    assert isinstance(actor, FlowAgent)
    return actor


async def test_where_words_cannot_be_taken_a_run_that_asks_for_them_is_refused() -> None:
    agent = no_words(IN_WORDS)
    with pytest.raises(NoWordsError, match="its flow asks for words at /participants/editor"):
        _ = await agent.run({"id": "d-2", "text": "a draft"})
    assert agent.runs() == {}
    with_options = no_words({})
    running = asyncio.create_task(with_options.run({"id": "d-3", "text": "a draft"}))
    await asked()
    answer(1, "APPROVED")
    assert await running == {"id": "d-3", "text": "v1"}


async def test_where_words_cannot_be_taken_a_kept_run_is_dropped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    first = agent_of(approval(IN_WORDS))
    running = asyncio.create_task(first.run({"id": "d-4", "text": "a draft"}))
    await asked()
    _ = running.cancel()
    _ = await asyncio.gather(running, return_exceptions=True)
    second = no_words(IN_WORDS)
    second.persist(RUNS_KEY, first.runs())
    assert second.resume_runs() == []
    assert second.runs() == {}
    assert "cannot be resumed here" in caplog.text


def words_on_broker() -> FlowAgent:
    actor = plugin_from(approval(IN_WORDS)).build(
        llm_provider=FakeProvider(script=SCRIPT), mixin=Broker, actor_id="flow-2"
    )
    assert isinstance(actor, FlowAgent)
    return actor


async def test_words_asked_before_a_restart_are_asked_once_and_taken_after() -> None:
    first = words_on_broker()
    running = asyncio.create_task(first.run({"id": "d-5", "text": "a draft"}))
    await until(lambda: Broker.told != [])
    _ = running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    second = words_on_broker()
    second.persist(RUNS_KEY, first.runs())
    second.persist(QUESTIONS_KEY, cast("JsonValue", first.recall(QUESTIONS_KEY)))
    [run_id] = second.resume_runs()
    await until(lambda: second.questions() != {} and second.resuming != ())
    await asyncio.sleep(0.02)  # the resumed run is waiting on the question
    [question] = second.questions().values()
    assert (question.id, question.free_text) == (question_id(run_id, 1), True)
    typed = Answer(
        id=question.id, agent_id="flow-2", option="APPROVED", index=-1, channel=DASHBOARD
    )
    assert await second.take_free_text(typed) is None
    assert await asyncio.gather(*second.resuming) == [{"id": "d-5", "text": "v1"}]
    assert Broker.told == ["Publish this?\n\nv1"]  # asked before the restart only
