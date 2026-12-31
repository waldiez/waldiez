# SPDX-License-Identifier: Apache-2.0
"""The runs route: an ordinary run started by its id, and followed by its events."""

import asyncio
from http import HTTPStatus
from typing import TYPE_CHECKING, cast

import pytest

from tests.conftest import PATIENCE, Published, obj
from tests.test_ext_debug import BASE, DRAFT, Client, body_of
from waldiez.agent import BusyError, FlowAgent

if TYPE_CHECKING:
    from pydantic import JsonValue

pytest_plugins = ["tests.test_ext_debug"]  # its agent and client fixtures


async def until_done(agent: FlowAgent) -> None:
    async with asyncio.timeout(PATIENCE):
        while agent.detached != ():  # noqa: ASYNC110  # nothing else says it ended
            await asyncio.sleep(0.005)


async def test_a_run_is_started_and_answers_its_id_at_once(
    client: Client, agent: FlowAgent
) -> None:
    started = await client.post(f"{BASE}/runs", json={"input": DRAFT})
    assert started.status == HTTPStatus.ACCEPTED
    said = await body_of(started)
    run = str(said["run"])
    assert said["events"] == agent.events_topic
    await until_done(agent)
    events = [obj(p) for t, p in Published.sent if t == agent.events_topic]
    assert {str(e["run"]) for e in events} == {run}
    assert events[-1]["event"] == "done"
    published = [p for t, p in Published.sent if t == "drafts/reviewed"]
    assert published == [{"id": "d-1", "text": "v2"}]  # as a topic message's output is
    assert [obj(r)["run"] for r in cast("list[JsonValue]", agent.recorded())] == [run]


async def test_a_run_given_no_input_is_given_an_empty_object(
    client: Client, agent: FlowAgent
) -> None:
    refused = await client.post(f"{BASE}/runs", json={})
    assert refused.status == HTTPStatus.BAD_REQUEST  # the review's input needs a text
    assert "'text' is a required property" in str((await body_of(refused))["error"])
    assert agent.detached == ()


async def test_a_run_that_cannot_start_says_why(client: Client, agent: FlowAgent) -> None:
    not_an_object = await client.post(f"{BASE}/runs", json={"input": "text"})
    assert not_an_object.status == HTTPStatus.BAD_REQUEST
    assert await body_of(not_an_object) == {"error": "'input' is an object"}
    agent.completer = None
    no_model = await client.post(f"{BASE}/runs", json={"input": DRAFT})
    assert no_model.status == HTTPStatus.CONFLICT
    gone = await client.post("/api/waldiez/flows/nobody/runs", json={"input": DRAFT})
    assert gone.status == HTTPStatus.NOT_FOUND
    assert "nobody" in str((await body_of(gone))["error"])


@pytest.mark.parametrize(
    ("body", "charset"), [("[" * 100_000, "utf-8"), ("{}", "no-such"), ("[]", "utf-8")]
)
async def test_a_body_that_cannot_be_read_is_refused(
    client: Client, body: str, charset: str
) -> None:
    said = {"Content-Type": f"application/json; charset={charset}"}
    refused = await client.post(f"{BASE}/runs", data=body.encode(), headers=said)
    assert refused.status == HTTPStatus.BAD_REQUEST
    assert await body_of(refused) == {"error": "the body is a JSON object"}


async def test_a_stop_cancels_a_started_run_and_keeps_it(agent: FlowAgent) -> None:
    run = agent.start_run(cast("dict[str, JsonValue]", DRAFT))
    await asyncio.sleep(0)
    await agent.on_stop()
    assert agent.detached == ()
    assert run in agent.book.runs()


async def test_runs_started_this_way_go_no_more_than_the_flow_allows_at_once(
    client: Client, agent: FlowAgent
) -> None:
    most = agent.flow.agent.concurrency
    for _ in range(most):
        _ = agent.start_run(cast("dict[str, JsonValue]", DRAFT))
    busy = await client.post(f"{BASE}/runs", json={"input": DRAFT})
    assert busy.status == HTTPStatus.TOO_MANY_REQUESTS
    said = str((await body_of(busy))["error"])
    assert f"{most} run" in said
    assert "start another when one ends" in said
    assert len(agent.detached) == most
    await until_done(agent)
    again = await client.post(f"{BASE}/runs", json={"input": DRAFT})
    assert again.status == HTTPStatus.ACCEPTED
    await until_done(agent)


def test_how_many_are_going_is_said_as_one_or_as_many() -> None:
    assert str(BusyError("draft-review", 1)).startswith("draft-review: 1 run is going or waiting")
    assert "2 runs are going or waiting" in str(BusyError("draft-review", 2))


async def test_a_run_stopped_here_says_so_and_is_not_kept(client: Client, agent: FlowAgent) -> None:
    run = str((await body_of(await client.post(f"{BASE}/runs", json={"input": DRAFT})))["run"])
    await asyncio.sleep(0)
    stopped = await client.post(f"{BASE}/runs/{run}/stop")
    assert stopped.status == HTTPStatus.ACCEPTED
    assert (await body_of(stopped))["run"] == run
    await until_done(agent)
    events = [obj(p) for t, p in Published.sent if t == agent.events_topic]
    assert (events[-1]["event"], events[-1]["outcome"]) == ("done", "stopped")
    assert run not in agent.book.runs()  # not resumed
    assert agent.recorded() == []
    assert [p for t, p in Published.sent if t == "drafts/reviewed"] == []
    again = await client.post(f"{BASE}/runs/{run}/stop")
    assert again.status == HTTPStatus.NOT_FOUND
    assert "a message started it" in str((await body_of(again))["error"])


async def test_an_agent_stopping_while_a_run_stops_does_not_keep_it(agent: FlowAgent) -> None:
    kept = agent.start_run(cast("dict[str, JsonValue]", DRAFT))
    stopped = agent.start_run(cast("dict[str, JsonValue]", {"id": "d-2", "text": "another"}))
    await asyncio.sleep(0)
    assert agent.stop_run(stopped)
    await agent.on_stop()
    assert agent.detached == ()
    assert set(agent.book.runs()) == {kept}
