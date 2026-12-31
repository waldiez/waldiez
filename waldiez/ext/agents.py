# SPDX-License-Identifier: Apache-2.0
"""The dashboard's routes for one flow agent running here: its runs started, stopped, recorded.

``POST {AGENT_ROUTE}/runs`` with ``{"input": {...}}`` starts an ordinary run, as a
message on the flow's topic would (its output published there too), and answers
its id at once: the caller follows it by its events on the agent's events topic
(``waldiez run --wactorz`` does). ``POST {AGENT_ROUTE}/runs/{run}/stop`` stops
one for good: a run started so, or resumed (a run a message started is wactorz's).
``GET {AGENT_ROUTE}/recorded`` lists the runs it recorded. `waldiez.ext.debug`
has the debug runs' routes, and these helpers too.

They are guarded as the dashboard's every route is (see `waldiez.ext.debug`): a
started run calls models as a message's does, so a deployment whose dashboard
others can reach sets its key.
"""

import json
from typing import Protocol, cast, runtime_checkable

from aiohttp import web
from pydantic import JsonValue
from wactorz.core import contract
from wactorz.core.actor import Actor

from waldiez.agent import (
    BusyError,
    FlowAgent,
    InvalidInputError,
    NoModelError,
    NoWordsError,
    RunBudgetError,
    StartingError,
)

#: Where the routes are, below an agent's name.
AGENT_ROUTE = "/api/waldiez/flows/{agent}"


@runtime_checkable
class _Actors(Protocol):
    def all_actors(self) -> list[Actor]: ...


def add_routes(app: web.Application) -> None:
    """Add the agent routes to the dashboard's ``app``."""
    _ = app.router.add_post(f"{AGENT_ROUTE}/runs", start_run_handler)
    _ = app.router.add_post(f"{AGENT_ROUTE}/runs/{{run}}/stop", stop_run_handler)
    _ = app.router.add_get(f"{AGENT_ROUTE}/recorded", recorded_handler)


def agent_of(request: web.Request) -> FlowAgent:
    """The flow agent the route names, running in this process."""
    registry: object = request.app.get(contract.ACTOR_REGISTRY)
    actors = registry.all_actors() if isinstance(registry, _Actors) else []
    name = request.match_info["agent"]
    for actor in actors:
        if isinstance(actor, FlowAgent) and actor.name == name:
            return actor
    raise refusal(web.HTTPNotFound, f"no flow agent {name!r} runs here")


def refused(status: int, problem: Exception) -> web.Response:
    """The route's refusal, ``problem`` said as ``{"error": ...}``."""
    return web.json_response({"error": str(problem)}, status=status)


def refusal(kind: type[web.HTTPException], why: str) -> web.HTTPException:
    """The same, to raise."""
    return kind(text=json.dumps({"error": why}), content_type="application/json")


async def body_of(request: web.Request) -> dict[str, JsonValue]:
    """The request's body, a JSON object (400 otherwise)."""
    try:
        body = cast("JsonValue", await request.json())
    # Besides what is no JSON: nested too deep to be read, and in an encoding there is not.
    except (ValueError, RecursionError, LookupError):
        raise refusal(web.HTTPBadRequest, "the body is a JSON object") from None
    if not isinstance(body, dict):
        raise refusal(web.HTTPBadRequest, "the body is a JSON object")
    return body


async def start_run_handler(request: web.Request) -> web.Response:
    """Start a run on ``{"input": {...}}``; its id, at once (202)."""
    agent = agent_of(request)
    given = (await body_of(request)).get("input", {})
    if not isinstance(given, dict):
        raise refusal(web.HTTPBadRequest, "'input' is an object")
    try:
        run_id = agent.start_run(given)
    except InvalidInputError as problem:
        return refused(400, problem)
    except (NoModelError, NoWordsError) as problem:
        return refused(409, problem)
    except (BusyError, RunBudgetError) as problem:
        return refused(429, problem)
    except StartingError as problem:
        return refused(503, problem)
    return web.json_response({"run": run_id, "events": agent.events_topic}, status=202)


async def stop_run_handler(request: web.Request) -> web.Response:
    """Stop a run started here (or resumed): told as done ``stopped`` on its events (202)."""
    run_id = request.match_info["run"]
    if not agent_of(request).stop_run(run_id):
        problem = LookupError(
            f"no run {run_id!r} that this route can stop is going: it has ended, "
            "or a message started it"
        )
        return refused(404, problem)
    return web.json_response({"run": run_id}, status=202)


async def recorded_handler(request: web.Request) -> web.Response:
    """The agent's recorded runs, newest first: what each did, not what it said."""
    runs = [
        {"run": r.get("run"), "outcome": r.get("outcome"), "ended_at": r.get("ended_at")}
        for r in reversed(agent_of(request).recorded())
    ]
    return web.json_response({"runs": runs})


__all__ = [
    "AGENT_ROUTE",
    "add_routes",
    "agent_of",
    "body_of",
    "recorded_handler",
    "refusal",
    "refused",
    "start_run_handler",
    "stop_run_handler",
]
