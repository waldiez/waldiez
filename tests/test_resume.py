# SPDX-License-Identifier: Apache-2.0
"""A flow agent's people, other actors, and runs that outlive a restart."""

import asyncio
import dataclasses
import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import ClassVar, cast

import pytest
from pydantic import JsonValue
from wactorz.agents.llm.providers.fake import FakeProvider
from wactorz.core.outbound import CLOSED_INDEX, DASHBOARD, answer_topic
from wactorz.core.questions import QUESTIONS_KEY, Question, answered
from wactorz.plugins import plugin_from

import waldiez
from tests.conftest import HERE, Published, drop, obj, put
from waldiez.agent import RUNS_KEY, AskSelfError, FlowAgent, fingerprint, question_id, run_of
from waldiez.agent.run import OTHER_FLOW
from waldiez.flow.model import JsonObject

#: The writer drafts, the editor (a person) approves or asks for a revision.
SCRIPT = {"Improve": "v1", "editor: revise": "v2"}


def approval(edit: JsonObject | None = None) -> type[FlowAgent]:
    """The review example with a person, the editor, in the critic's place."""
    raw = waldiez.load(HERE / "flows" / "review.waldiez").flow.to_json()
    participants = obj(raw["participants"])
    del participants["critic"]
    participants["editor"] = {
        "kind": "human",
        "name": "editor",
        "prompt": "Publish this?\n\n{last.text}",
        "options": ["APPROVED", "revise"],
    }
    put(raw, "conversations.review.participants", ["writer", "editor"])
    put(raw, "conversations.review.routing.transitions.0.when.of.0.participant", "editor")
    for path, value in (JsonObject() if edit is None else edit).items():
        if value is None:
            drop(raw, path)
        else:
            put(raw, path, value)
    return waldiez.build(raw)


class Operated(Published):
    """Put in front of an agent: a question book a test answers, and actors it fakes."""

    book: ClassVar[dict[str, Question]] = {}
    times_out: ClassVar[bool] = False
    replies: ClassVar[dict[str, JsonValue]] = {}
    sent: ClassVar[list[tuple[str, JsonValue]]] = []

    async def ask_operator(  # noqa: PLR0913  # wactorz's signature
        self,
        text: str,
        *,
        options: tuple[str, ...],
        timeout: float | None = None,  # noqa: ASYNC109  # wactorz's signature
        context: str = "",
        id: str,  # noqa: A002  # wactorz's signature
        free_text: bool = False,
    ) -> str:
        if id not in Operated.book:  # one asked under this id is waited for, as wactorz does
            Operated.book[id] = Question(
                id, text, tuple(options), "dashboard", context=context, free_text=free_text
            )
        return await self.wait_for_answer(id, timeout=timeout)

    async def wait_for_answer(
        self,
        question_id: str,
        *,
        timeout: float | None = None,  # noqa: ASYNC109  # wactorz's signature
    ) -> str:
        del timeout  # the test answers, or times out on cue
        if Operated.times_out:
            raise TimeoutError
        while Operated.book[question_id].answer is None:  # noqa: ASYNC110  # a test edits the book
            await asyncio.sleep(0.005)
        return cast("str", Operated.book[question_id].answer)

    def questions(self) -> dict[str, Question]:
        return dict(Operated.book)

    async def close_question(self, question_id: str, reason: str) -> bool:
        Operated.book[question_id] = answered(
            Operated.book[question_id], reason, CLOSED_INDEX, "dashboard"
        )
        return True

    async def ask(
        self,
        target: str,
        payload: JsonValue,
        *,
        timeout: float = 60.0,  # noqa: ASYNC109  # wactorz's signature
    ) -> JsonValue:
        del timeout  # answered at once
        Operated.sent.append((target, payload))
        return Operated.replies[target]


@pytest.fixture(autouse=True)
def fresh_book() -> None:
    Operated.book = {}
    Operated.times_out = False
    Operated.replies = {}
    Operated.sent = []


def agent_of(cls: type[FlowAgent], *, model: bool = True) -> FlowAgent:
    provider = FakeProvider(script=SCRIPT) if model else None
    actor = plugin_from(cls).build(llm_provider=provider, mixin=Operated)
    assert isinstance(actor, FlowAgent)
    actor.ready = True  # as one started, its tools having nothing to open
    return actor


def nth(n: int) -> Question:
    """The ``n``th question asked, from 1."""
    return list(Operated.book.values())[n - 1]


def answer(n: int, given: str) -> None:
    """Answer the ``n``th question asked with ``given``."""
    qid = nth(n).id
    Operated.book[qid] = dataclasses.replace(Operated.book[qid], answer=given)


async def asked(count: int = 1) -> None:
    while len(Operated.book) < count:  # noqa: ASYNC110  # the agent writes the book
        await asyncio.sleep(0.005)


def events(run: str) -> list[JsonObject]:
    sent = [obj(p) for t, p in Published.sent if t.startswith("extensions/waldiez/")]
    return [e for e in sent if e["run"] == run]


# ── a person in a run ─────────────────────────────────────────────────────────


async def test_a_person_answers_a_run_while_it_waits() -> None:
    agent = agent_of(approval())
    running = asyncio.create_task(agent.run({"id": "d-1", "text": "a draft"}))
    await asked()
    question = nth(1)
    assert question.text == "Publish this?\n\nv1"
    assert question.options == ("APPROVED", "revise")
    [run_id] = agent.runs()
    assert (question.id, question.context) == (question_id(run_id, 1), "writer: v1")
    assert not question.free_text
    answer(1, "revise")
    await asked(2)
    answer(2, "APPROVED")
    assert await running == {"id": "d-1", "text": "v2"}
    assert agent.runs() == {}
    assert [(e["event"], e.get("speaker")) for e in events(run_id)] == [
        ("speaking", "writer"),
        ("turn", "writer"),
        ("speaking", "editor"),
        ("turn", "editor"),
        ("speaking", "writer"),
        ("turn", "writer"),
        ("speaking", "editor"),
        ("turn", "editor"),
        ("end", None),
        ("done", None),
    ]


async def test_a_run_stopped_while_waiting_resumes_and_asks_nobody_twice() -> None:
    first = agent_of(approval())
    running = asyncio.create_task(first.run({"id": "d-2", "text": "a draft"}))
    await asked()
    _ = running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    kept = first.runs()
    [run_id] = kept
    went_out = ("writer speaking", "writer's turn", "editor speaking")
    assert kept[run_id]["events"] == len(went_out)
    answer(1, "APPROVED")  # the person answered while the agent was down

    second = agent_of(approval())
    second.persist(RUNS_KEY, kept)  # what the restarted agent reads back from its state
    assert await second.resume_runs() == [run_id]
    _ = await asyncio.gather(*second.detached)
    assert len(Operated.book) == 1  # named by its run and step, so not asked again
    assert second.runs() == {}
    assert ("drafts/reviewed", {"id": "d-2", "text": "v1"}) in Published.sent
    # nothing is sent twice: the editor's turn, the end and the done are new
    assert [(e["event"], e.get("speaker")) for e in events(run_id)] == [
        ("speaking", "writer"),
        ("turn", "writer"),
        ("speaking", "editor"),
        ("turn", "editor"),
        ("end", None),
        ("done", None),
    ]
    # and the restarted agent numbers its events on from where the first stopped
    assert [e["seq"] for e in events(run_id)] == [1, 2, 3, 4, 5, 6]


async def test_a_question_still_open_on_resume_is_waited_for() -> None:
    cls = approval({"agent.publishes": None})
    first = agent_of(cls)
    running = asyncio.create_task(first.run({"id": "d-3", "text": "a draft"}))
    await asked()
    _ = running.cancel()
    _ = await asyncio.gather(running, return_exceptions=True)
    second = agent_of(cls)
    second.persist(RUNS_KEY, first.runs())
    _ = await second.resume_runs()
    await asyncio.sleep(0.02)
    assert second.runs() != {}
    answer(1, "APPROVED")
    _ = await asyncio.gather(*second.detached)
    assert len(Operated.book) == 1
    assert second.runs() == {}
    assert [
        t for t, _ in Published.sent if not t.startswith("extensions/waldiez/")
    ] == []  # publishes none


async def test_a_stop_cancels_resumed_runs_and_keeps_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = agent_of(approval())
    running = asyncio.create_task(first.run({"id": "d-4", "text": "a draft"}))
    await asked()
    _ = running.cancel()
    _ = await asyncio.gather(running, return_exceptions=True)
    second = agent_of(approval())
    second.persist(RUNS_KEY, first.runs())
    _ = await second.resume_runs()
    await asyncio.sleep(0.02)

    async def stopped(_self: object) -> None:
        pass

    monkeypatch.setattr("wactorz.agents.function_agent.FunctionAgent.on_stop", stopped)
    await second.on_stop()
    assert second.detached == ()
    assert list(second.runs()) == list(first.runs())


async def test_a_person_who_does_not_answer_in_time_fails_the_run() -> None:
    Operated.times_out = True
    agent = agent_of(approval({"participants.editor.timeout_s": 60}))
    output = await agent.run({"id": "d-5", "text": "a draft"})
    assert output == {
        "error": {"conversation": "review", "reason": "editor did not answer within 60s"}
    }
    assert agent.runs() == {}


async def test_an_answer_after_its_run_ended_is_said_to_be_unused(
    caplog: pytest.LogCaptureFixture,
) -> None:
    Operated.times_out = True
    agent = agent_of(approval({"participants.editor.timeout_s": 60}))
    _ = await agent.run({"id": "d-5", "text": "a draft"})
    late = nth(1)
    run_id = run_of(late.id)
    assert run_id is not None
    with caplog.at_level(logging.INFO):
        await agent.on_operator_answer(late, "APPROVED")
    unused = f"question {late.id} was answered after its run {run_id} ended: the answer is not used"
    assert unused in caplog.text
    assert "APPROVED" not in caplog.text  # what the person said is not logged


async def test_an_answer_a_kept_run_will_ask_for_again_is_left_to_wactorz(
    caplog: pytest.LogCaptureFixture,
) -> None:
    agent = agent_of(approval())
    running = asyncio.create_task(agent.run({"id": "d-6", "text": "a draft"}))
    await asked()
    with caplog.at_level(logging.INFO):
        await agent.on_operator_answer(nth(1), "APPROVED")  # its run is kept: no warning
        await agent.on_operator_answer(dataclasses.replace(nth(1), id="someone-else"), "x")
    assert "the answer is not used" not in caplog.text
    assert "was answered 'APPROVED'" in caplog.text  # wactorz's own note
    _ = running.cancel()
    _ = await asyncio.gather(running, return_exceptions=True)


def test_a_question_names_the_run_that_asked_it() -> None:
    assert run_of(question_id("4f2a", 3)) == "4f2a"
    assert run_of(question_id("with-dashes", 12)) == "with-dashes"
    for other in ("4f2a-3", "waldiez-4f2a", "waldiez--3", "waldiez-4f2a-x"):
        assert run_of(other) is None


async def test_a_run_that_raises_is_not_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    agent = agent_of(approval())

    async def broken(*_args: object, **_kwargs: object) -> str:
        msg = "the dashboard is gone"
        raise RuntimeError(msg)

    monkeypatch.setattr(agent, "ask_operator", broken)
    with pytest.raises(RuntimeError, match="the dashboard is gone"):
        _ = await agent.run({"id": "d-5", "text": "a draft"})
    assert agent.runs() == {}


async def test_a_resumed_run_that_fails_is_logged_and_dropped(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    cls = approval({"agent.publishes": None})
    first = agent_of(cls)
    running = asyncio.create_task(first.run({"id": "d-6", "text": "a draft"}))
    await asked()
    _ = running.cancel()
    _ = await asyncio.gather(running, return_exceptions=True)
    second = agent_of(cls)

    async def broken(*_args: object, **_kwargs: object) -> str:
        msg = "the dashboard is gone"
        raise RuntimeError(msg)

    monkeypatch.setattr(second, "wait_for_answer", broken)
    second.persist(RUNS_KEY, first.runs())
    _ = await second.resume_runs()
    _ = await asyncio.gather(*second.detached)
    assert second.runs() == {}
    assert "failed" in caplog.text


async def test_runs_of_another_flow_are_dropped_and_ones_with_no_model_wait(
    caplog: pytest.LogCaptureFixture,
) -> None:
    agent = agent_of(approval())
    record: JsonObject = {"input": {}, "seed": 1, "flow": "other", "journal": [], "events": 0}
    agent.persist(RUNS_KEY, {"old": record})
    assert await agent.resume_runs() == []
    assert agent.runs() == {}
    assert "dropped run old" in caplog.text
    [told] = events("old")
    assert (told["event"], told["outcome"], told["reason"]) == ("done", "stopped", OTHER_FLOW)
    no_model = agent_of(approval(), model=False)
    kept = {**record, "flow": fingerprint(no_model.flow)}
    no_model.persist(RUNS_KEY, {"r": kept, "not-a-record": 3})
    assert no_model.runs() == {"r": kept}
    assert await no_model.resume_runs() == []
    assert no_model.runs() == {"r": kept}  # for a start with a model
    assert "run r waits" in caplog.text
    no_model.persist(RUNS_KEY, ["not", "a", "book"])
    assert no_model.runs() == {}


def people_only() -> type[FlowAgent]:
    """The approval flow with a person drafting too: nothing in it calls a model."""
    writer: JsonObject = {
        "kind": "human",
        "name": "writer",
        "prompt": "Draft?",
        "options": ["v1", "v2"],
    }
    return approval({"participants.writer": writer})


async def test_a_flow_that_calls_no_model_runs_and_resumes_without_one() -> None:
    first = agent_of(people_only(), model=False)
    assert not first.needs_model
    running = asyncio.create_task(first.run({"id": "d-9", "text": "a draft"}))
    await asked()
    answer(1, "v1")
    await asked(2)
    _ = running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    second = agent_of(people_only(), model=False)
    second.persist(RUNS_KEY, first.runs())
    assert await second.resume_runs() == list(first.runs())
    answer(2, "APPROVED")
    assert await asyncio.gather(*second.detached) == [{"id": "d-9", "text": "v1"}]


async def test_an_agent_starts_by_resuming_its_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    agent = agent_of(approval())
    resumed: list[str] = []

    async def resume(_kept: object) -> list[str]:
        resumed.append("yes")
        return []

    monkeypatch.setattr(agent, "resume_runs", resume)

    async def started(_self: object) -> None:
        pass

    monkeypatch.setattr("wactorz.agents.function_agent.FunctionAgent.on_start", started)
    await agent.on_start()
    assert resumed == ["yes"]


# ── another actor in a run ────────────────────────────────────────────────────


def asking(actor: str) -> type[FlowAgent]:
    """The review example with an actor, ``status``, in the critic's place."""
    return approval(
        {
            "participants.editor": {"kind": "agent", "name": "status", "actor": actor},
            "conversations.review.max_turns": 2,
        }
    )


async def test_an_actor_is_asked_with_the_last_message_and_answers_the_turn() -> None:
    Operated.replies = {"uptime": {"up": True}}
    agent = agent_of(asking("uptime"))
    output = await agent.run({"id": "d-7", "text": "a draft"})
    assert output == {"id": "d-7", "text": "v1"}
    assert Operated.sent == [("uptime", {"text": "v1"})]


async def test_an_actor_given_a_timeout_is_asked_with_it() -> None:
    Operated.replies = {"uptime": "fine"}
    agent = agent_of(
        approval(
            {
                "participants.editor": {
                    "kind": "agent",
                    "name": "s",
                    "actor": "uptime",
                    "timeout_s": 5,
                },
                "conversations.review.max_turns": 2,
            }
        )
    )
    assert await agent.run({"id": "d-8", "text": "a draft"}) == {"id": "d-8", "text": "v1"}


async def test_an_actor_that_fails_or_is_missing_fails_the_conversation() -> None:
    agent = agent_of(asking("nobody"))
    output = await agent.run({"id": "d-9", "text": "a draft"})
    assert output == {"error": {"conversation": "review", "reason": "status: 'nobody': 'nobody'"}}


def test_the_flow_agent_cannot_ask_itself() -> None:
    with pytest.raises(AskSelfError, match="cannot ask the flow's own agent"):
        _ = agent_of(asking("draft-review"))


# ── against wactorz's own question book ───────────────────────────────────────


class Broker(Published):
    """Put in front of an agent: wactorz's own questions, with no broker under them.

    Only the transport is stood in for: what reaches the person is recorded,
    and each subscription's callback is kept for a test to deliver frames to.
    """

    told: ClassVar[list[str]] = []
    heard: ClassVar[dict[str, Callable[[object], object]]] = {}

    def subscribe(
        self, topic: str, callback: Callable[[object], object], *, concurrency: int = 1
    ) -> None:
        del concurrency
        Broker.heard[topic] = callback

    async def notify_user(
        self,
        text: str,
        *,
        options: Sequence[str] = (),
        channel: str = DASHBOARD,
        user: str = "",
        **extra: object,
    ) -> str:
        del options, channel, user, extra
        Broker.told.append(text)
        return f"m{len(Broker.told)}"


def on_broker(actor_id: str) -> FlowAgent:
    provider = FakeProvider(script=SCRIPT)
    actor = plugin_from(approval()).build(llm_provider=provider, mixin=Broker, actor_id=actor_id)
    assert isinstance(actor, FlowAgent)
    actor.ready = True
    return actor


async def until(holds: Callable[[], bool]) -> None:
    while not holds():  # noqa: ASYNC110  # the agent under test changes what is checked
        await asyncio.sleep(0.005)


async def test_a_resumed_run_waits_on_wactorzs_own_question_and_asks_it_once() -> None:
    Broker.told = []
    Broker.heard = {}
    first = on_broker("flow-1")
    running = asyncio.create_task(first.run({"id": "d-3", "text": "a draft"}))
    await until(lambda: Broker.told != [])
    _ = running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    Broker.heard = {}  # the stopped agent hears nothing more
    second = on_broker("flow-1")  # the same agent, started again from its state
    second.persist(RUNS_KEY, first.runs())
    second.persist(QUESTIONS_KEY, cast("JsonValue", first.recall(QUESTIONS_KEY)))
    [run_id] = await second.resume_runs()
    topic = answer_topic("flow-1")
    await until(lambda: topic in Broker.heard)
    [question] = second.questions().values()
    assert (question.id, question.context) == (question_id(run_id, 1), "writer: v1")
    answer = {"id": question.id, "option": "APPROVED", "index": 0, "channel": DASHBOARD}
    _ = await cast("Awaitable[None]", Broker.heard[topic](answer))
    assert await asyncio.gather(*second.detached) == [{"id": "d-3", "text": "v1"}]
    assert Broker.told == ["Publish this?\n\nv1"]  # asked before the restart only
