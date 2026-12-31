# SPDX-License-Identifier: Apache-2.0
"""A flow agent's questions to a person: answered in words, and closed once nobody waits."""

import asyncio
import time
from typing import TYPE_CHECKING, cast

import pytest
from wactorz.agents.llm.providers.fake import FakeProvider
from wactorz.core.outbound import CLOSED_INDEX, DASHBOARD, Answer
from wactorz.core.questions import QUESTIONS_KEY, Question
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
    on_broker,
    until,
)
from waldiez.agent import RUNS_KEY, FlowAgent, NoWordsError, fingerprint, question_id
from waldiez.agent.questions import RunOperator
from waldiez.engine.native import Question as Asking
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


async def test_where_words_cannot_be_taken_a_kept_run_waits_for_a_start_that_can(
    caplog: pytest.LogCaptureFixture,
) -> None:
    first = agent_of(approval(IN_WORDS))
    running = asyncio.create_task(first.run({"id": "d-4", "text": "a draft"}))
    await asked()
    _ = running.cancel()
    _ = await asyncio.gather(running, return_exceptions=True)
    second = no_words(IN_WORDS)
    second.persist(RUNS_KEY, first.runs())
    assert await second.resume_runs() == []
    assert second.runs() == first.runs()
    assert "it cannot go on here yet" in caplog.text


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
    [run_id] = await second.resume_runs()
    await until(lambda: second.questions() != {} and second.detached != ())
    await asyncio.sleep(0.02)  # the resumed run is waiting on the question
    [question] = second.questions().values()
    assert (question.id, question.free_text) == (question_id(run_id, 1), True)
    typed = Answer(
        id=question.id, agent_id="flow-2", option="APPROVED", index=-1, channel=DASHBOARD
    )
    assert await second.take_free_text(typed) is None
    assert await asyncio.gather(*second.detached) == [{"id": "d-5", "text": "v1"}]
    assert Broker.told == ["Publish this?\n\nv1"]  # asked before the restart only


# ── closing what a run leaves open ────────────────────────────────────────────


@pytest.fixture
def closed(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What each closed question is shown with, as wactorz's own book closes it."""
    told: list[str] = []

    async def sent(_self: object, _topic: str, payload: object, **_kwargs: object) -> None:
        said = cast("JsonObject", payload) if isinstance(payload, dict) else {}
        if said.get("index") == CLOSED_INDEX:
            told.append(str(said["option"]))

    monkeypatch.setattr("wactorz.core.actor.Actor._mqtt_publish", sent)
    return told


async def waiting(agent: FlowAgent) -> str:
    """A run started on ``agent``, once it waits on its person; its id."""
    run_id = agent.start_run({"id": "d-1", "text": "a draft"})
    await until(lambda: Broker.told != [])
    return run_id


async def test_a_question_nobody_answered_in_time_is_closed_when_its_run_ends(
    closed: list[str],
) -> None:
    flow = approval({"participants.editor.timeout_s": 0.01})
    agent = plugin_from(flow).build(llm_provider=FakeProvider(script=SCRIPT), mixin=Broker)
    assert isinstance(agent, FlowAgent)
    output = await agent.run({"id": "d-1", "text": "a draft"})
    assert "did not answer within" in str(output)
    assert closed == ["the run that asked this has ended"]
    assert [q.closed for q in agent.questions().values()] == [True]


async def test_a_run_stopped_for_good_closes_its_question_alone(closed: list[str]) -> None:
    agent = on_broker("flow-1")
    run_id = await waiting(agent)
    other = Question("someone-else", "Still here?", ("yes",), DASHBOARD)
    agent.persist(
        QUESTIONS_KEY,
        {**cast("JsonObject", agent.recall(QUESTIONS_KEY)), other.id: other.to_dict()},
    )
    assert agent.stop_run(run_id)
    _ = await asyncio.gather(*agent.detached, return_exceptions=True)
    assert closed == ["the run that asked this was stopped"]
    assert [q.id for q in agent.questions().values() if q.open] == ["someone-else"]


async def test_a_run_that_breaks_closes_its_question(
    closed: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    agent = on_broker("flow-1")

    async def broken(*_args: object, **_kwargs: object) -> str:
        msg = "the dashboard is gone"
        raise RuntimeError(msg)

    monkeypatch.setattr(agent, "wait_for_answer", broken)
    with pytest.raises(RuntimeError, match="the dashboard is gone"):
        _ = await agent.run({"id": "d-1", "text": "a draft"})
    assert closed == ["the run that asked this failed"]


async def test_an_agent_stopping_leaves_the_question_of_a_run_it_keeps(closed: list[str]) -> None:
    agent = on_broker("flow-1")
    run_id = await waiting(agent)
    await agent.on_stop()
    assert list(agent.runs()) == [run_id]
    assert closed == []
    assert [q.open for q in agent.questions().values()] == [True]


@pytest.mark.parametrize("dropped", [True, False])
async def test_an_agent_starting_closes_the_questions_of_runs_it_will_not_resume(
    closed: list[str], monkeypatch: pytest.MonkeyPatch, *, dropped: bool
) -> None:
    first = on_broker("flow-1")
    run_id = await waiting(first)
    await first.on_stop()
    second = on_broker("flow-1")
    flow = "another flow" if dropped else fingerprint(second.flow)
    second.persist(RUNS_KEY, {run_id: {**first.runs()[run_id], "flow": flow}})
    second.persist(QUESTIONS_KEY, cast("JsonValue", first.recall(QUESTIONS_KEY)))

    async def started(_self: object) -> None:
        pass

    monkeypatch.setattr("wactorz.agents.function_agent.FunctionAgent.on_start", started)
    await second.on_start()
    assert closed == (["the run that asked this will not go on"] if dropped else [])
    assert [q.open for q in second.questions().values()] == [not dropped]
    await second.on_stop()


async def test_a_question_that_cannot_be_closed_is_logged_and_the_run_ends(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    Operated.times_out = True
    agent = agent_of(approval({"participants.editor.timeout_s": 60}))

    async def broken(_question_id: str, _reason: str) -> bool:
        msg = "no broker"
        raise ConnectionError(msg)

    monkeypatch.setattr(agent, "close_question", broken)
    output = await agent.run({"id": "d-1", "text": "a draft"})
    assert "did not answer within" in str(output)
    assert f"could not close question {nth(1).id}" in caplog.text


async def test_a_restart_does_not_start_a_persons_time_over(
    closed: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    flow = approval({"participants.editor.timeout_s": 60})
    agent = plugin_from(flow).build(llm_provider=FakeProvider(script=SCRIPT), mixin=Broker)
    assert isinstance(agent, FlowAgent)
    waited: list[float | None] = []

    async def wait(_question_id: str, *, timeout: float | None = None) -> str:  # noqa: ASYNC109
        waited.append(timeout)
        await asyncio.sleep(0)
        raise TimeoutError

    monkeypatch.setattr(agent, "wait_for_answer", wait)
    operator = RunOperator(agent, "r", lambda: 1)
    asked = Asking("Is password=hunter2 right?", ("yes",), "why", 60)

    async def ask() -> float:
        with pytest.raises(TimeoutError):
            _ = await operator.ask(asked)
        left = waited[-1]
        assert left is not None
        return left

    def put_back(**changed: object) -> None:
        [question] = agent.questions().values()
        agent.persist(QUESTIONS_KEY, {question.id: {**question.to_dict(), **changed}})

    whole = 60
    assert await ask() == whole
    [question] = agent.questions().values()
    assert "hunter2" not in question.text  # it went over the broker
    put_back(asked_at=time.time() - 40)
    assert 0 < await ask() <= whole - 40
    put_back(asked_at=time.time() - 400)
    assert await ask() == 0
    put_back(asked_at=0)  # when is not known
    assert await ask() == whole
    put_back(asked_at=1.0, answer="yes", answered_at=2.0)  # while the agent was away
    assert await ask() == whole
    assert closed == []
