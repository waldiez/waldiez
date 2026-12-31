# SPDX-License-Identifier: Apache-2.0
"""The dashboard's debug routes, as a browser would call them."""

import asyncio
from collections.abc import AsyncIterator
from http import HTTPStatus
from typing import cast

import pytest
from aiohttp import ClientResponse, web
from aiohttp.test_utils import TestClient, TestServer
from pydantic import JsonValue
from wactorz.core import contract

import waldiez
from tests.conftest import PATIENCE, obj, put, read
from tests.test_agent import REVIEW, built, call
from tests.test_ext import Registry
from waldiez.agent import DebugRun, FlowAgent
from waldiez.agent.slots import RunBudget
from waldiez.engine.debug import Stepper
from waldiez.ext import setup
from waldiez.ext.debug import summary
from waldiez.flow.model import JsonObject

DRAFT: JsonValue = {"id": "d-1", "text": "a draft"}


@pytest.fixture
def agent() -> FlowAgent:
    return built(waldiez.build(REVIEW))


@pytest.fixture
async def client(agent: FlowAgent) -> AsyncIterator[TestClient[web.Request, web.Application]]:
    app = web.Application()
    app[contract.ACTOR_REGISTRY] = Registry([agent])
    setup(app)
    async with TestClient(TestServer(app)) as test_client:
        yield test_client


Client = TestClient[web.Request, web.Application]


async def body_of(response: ClientResponse) -> JsonObject:
    """A response's JSON object."""
    return obj(cast("JsonValue", await response.json()))


BASE = "/api/waldiez/flows/draft-review"


async def until_paused(client: Client, run: str, kind: str) -> JsonValue:
    async with asyncio.timeout(PATIENCE):
        while True:
            found = await body_of(await client.get(f"{BASE}/debug/{run}"))
            paused = found["paused"]
            if isinstance(paused, dict) and obj(paused["stop"])["kind"] == kind:
                return found
            await asyncio.sleep(0.005)


async def test_a_debug_run_is_started_stepped_and_let_go(client: Client, agent: FlowAgent) -> None:
    started = await client.post(f"{BASE}/debug", json={"input": DRAFT})
    assert started.status == HTTPStatus.CREATED
    run = str((await body_of(started))["run"])
    held = obj(await until_paused(client, run, "start"))
    assert (held["stepping"], held["replaying"], held["breakpoints"]) == (True, False, [])
    stepped = await client.post(f"{BASE}/debug/{run}/step")
    assert stepped.status == HTTPStatus.OK
    _ = await until_paused(client, run, "turn")
    point: JsonValue = {"on": "participant", "participant": "critic"}
    set_ = await client.put(f"{BASE}/debug/{run}/breakpoints", json={"breakpoints": [point]})
    assert (await body_of(set_))["breakpoints"] == [point]
    _ = await client.post(f"{BASE}/debug/{run}/go")
    at_critic = obj(await until_paused(client, run, "turn"))
    assert obj(obj(at_critic["paused"])["stop"])["speaker"] == "critic"
    _ = await client.post(f"{BASE}/debug/{run}/pause")
    _ = await client.post(f"{BASE}/debug/{run}/step")
    _ = await client.post(f"{BASE}/debug/{run}/stop")
    async with asyncio.timeout(PATIENCE):
        while run in agent.debug_runs:  # noqa: ASYNC110  # the stop ends it
            await asyncio.sleep(0.005)
    gone = await client.get(f"{BASE}/debug/{run}")
    assert gone.status == HTTPStatus.NOT_FOUND


async def test_a_recorded_run_is_listed_and_replayed(client: Client, agent: FlowAgent) -> None:
    _ = await call(agent, DRAFT)
    listed = await body_of(await client.get(f"{BASE}/recorded"))
    [recorded] = cast("list[JsonValue]", listed["runs"])
    assert set(obj(recorded)) == {"run", "outcome", "ended_at"}  # not what it said
    started = await client.post(f"{BASE}/debug", json={"replay": obj(recorded)["run"]})
    assert started.status == HTTPStatus.CREATED
    assert (await body_of(started))["replaying"] is True


@pytest.mark.parametrize(
    ("body", "status", "said"),
    [
        ({"input": {"id": 7}}, HTTPStatus.BAD_REQUEST, "breaks the flow's input_schema"),
        (
            {"input": DRAFT, "breakpoints": [{"on": "nowhere"}]},
            HTTPStatus.BAD_REQUEST,
            "not a breakpoint",
        ),
        ({"replay": "gone"}, HTTPStatus.NOT_FOUND, "no recorded run 'gone'"),
    ],
)
async def test_a_debug_run_that_cannot_start_says_why(
    client: Client, body: JsonValue, status: int, said: str
) -> None:
    refused = await client.post(f"{BASE}/debug", json=body)
    assert refused.status == status
    assert said in str((await body_of(refused))["error"])


async def test_a_run_needing_a_model_it_lacks_is_a_conflict(
    client: Client, agent: FlowAgent
) -> None:
    agent.completer = None
    refused = await client.post(f"{BASE}/debug", json={"input": DRAFT})
    assert refused.status == HTTPStatus.CONFLICT


@pytest.mark.parametrize(
    ("body", "said"),
    [
        ("not json", "the body is a JSON object"),
        ([1, 2], "the body is a JSON object"),
        ({"input": "text"}, "'input' is an object"),
        ({"breakpoints": {}}, "'breakpoints' is a list"),
    ],
)
async def test_a_body_that_is_not_one_is_refused(client: Client, body: object, said: str) -> None:
    if isinstance(body, str):
        refused = await client.post(f"{BASE}/debug", data=body)
    else:
        refused = await client.post(f"{BASE}/debug", json=body)
    assert refused.status == HTTPStatus.BAD_REQUEST
    assert said in await refused.text()


async def test_unknown_agents_runs_and_actions_are_not_found(client: Client) -> None:
    assert (await client.get("/api/waldiez/flows/nobody/recorded")).status == HTTPStatus.NOT_FOUND
    assert (await client.get(f"{BASE}/debug/nothing")).status == HTTPStatus.NOT_FOUND
    started = await client.post(f"{BASE}/debug", json={"input": DRAFT})
    run = str((await body_of(started))["run"])
    assert (await client.post(f"{BASE}/debug/{run}/rewind")).status == HTTPStatus.NOT_FOUND
    bad = await client.put(f"{BASE}/debug/{run}/breakpoints", json={"breakpoints": [{}]})
    assert bad.status == HTTPStatus.BAD_REQUEST
    _ = await client.post(f"{BASE}/debug/{run}/stop")


async def test_without_a_registry_no_agent_is_found() -> None:
    app = web.Application()
    setup(app)
    async with TestClient(TestServer(app)) as test_client:
        assert (await test_client.get(f"{BASE}/recorded")).status == HTTPStatus.NOT_FOUND


async def test_the_paused_snapshot_is_redacted_as_events_are() -> None:
    raw = read(REVIEW)
    put(raw, "conversations.review.context", {"api_key": "plain"})
    agent = built(waldiez.build(raw))
    app = web.Application()
    app[contract.ACTOR_REGISTRY] = Registry([agent])
    setup(app)
    async with TestClient(TestServer(app)) as test_client:
        started = await test_client.post(f"{BASE}/debug", json={"input": DRAFT})
        run = str((await body_of(started))["run"])
        held = obj(await until_paused(test_client, run, "start"))
        [review] = cast("list[JsonValue]", obj(held["paused"])["open"])
        assert obj(obj(review)["context"])["api_key"] != "plain"
        _ = await test_client.post(f"{BASE}/debug/{run}/stop")


async def test_the_debug_runs_going_are_listed(client: Client, agent: FlowAgent) -> None:
    started = await client.post(f"{BASE}/debug", json={"input": DRAFT})
    run = str((await body_of(started))["run"])
    _ = await until_paused(client, run, "start")
    listed = await body_of(await client.get(f"{BASE}/debug"))
    assert listed["limit"] == agent.debug_runs.limit
    [going] = cast("list[JsonValue]", listed["runs"])
    assert obj(going)["run"] == run
    assert obj(obj(going)["paused_at"])["kind"] == "start"
    assert set(obj(going)) == {"run", "replaying", "stepping", "paused_at"}  # not what it holds
    _ = await client.post(f"{BASE}/debug/{run}/go")
    async with asyncio.timeout(PATIENCE):
        while run in agent.debug_runs:  # noqa: ASYNC110  # it runs to its end
            await asyncio.sleep(0.005)
    assert (await body_of(await client.get(f"{BASE}/debug")))["runs"] == []


def test_a_run_not_at_a_stop_is_listed_with_no_pause() -> None:
    going = summary("r", DebugRun(Stepper()))
    assert obj(going)["paused_at"] is None


async def test_a_debug_run_past_the_limit_is_a_conflict(client: Client, agent: FlowAgent) -> None:
    agent.debug_runs.limit = 1
    first = await client.post(f"{BASE}/debug", json={"input": DRAFT})
    refused = await client.post(f"{BASE}/debug", json={"input": DRAFT})
    assert refused.status == HTTPStatus.CONFLICT
    assert "as many as this agent allows" in str((await body_of(refused))["error"])
    _ = await client.post(f"{BASE}/debug/{(await body_of(first))['run']}/stop")


async def test_a_flow_on_ag2_is_stepped_too() -> None:
    raw = read(REVIEW)
    put(raw, "engine", "ag2")
    app = web.Application()
    app[contract.ACTOR_REGISTRY] = Registry([built(waldiez.build(raw))])
    setup(app)
    async with TestClient(TestServer(app)) as client:
        response = await client.post(f"{BASE}/debug", json={"input": DRAFT})
        assert response.status == HTTPStatus.CREATED
        run = (await body_of(response))["run"]
        assert (await client.post(f"{BASE}/debug/{run}/stop")).status == HTTPStatus.OK


async def test_a_debug_run_is_one_of_the_runs_an_hour_allows(
    client: Client, agent: FlowAgent
) -> None:
    agent.budget = RunBudget("draft-review", 0)
    refused = await client.post(f"{BASE}/debug", json={"input": DRAFT})
    assert refused.status == HTTPStatus.TOO_MANY_REQUESTS
    assert agent.debug_runs == {}
