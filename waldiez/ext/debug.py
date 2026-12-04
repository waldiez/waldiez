# SPDX-License-Identifier: Apache-2.0
"""The dashboard's routes for debug runs of the flow agents running here.

A debug run is started for one flow agent, on input given here or as a replay
of one of its recorded runs, and is held at its first stop. These routes list
the agent's debug runs going, step one, let it go to the next breakpoint, pause
it, set its breakpoints, show where it is, and stop it. Its events, pauses
included, go out on the agent's events topic as any run's do, so the tab follows
it there. A pause's event leaves out the conversations' histories (each turn
went out as it was taken); the state route gives the whole snapshot.

The routes are guarded as the dashboard's every route is: by its API key when
one is set, and by its origin check on every request that changes something.
With no key, wactorz serves the dashboard on a loopback address only (unless the
deployment says the way in is fenced already), and these routes answer anyone
who can reach it there. They start model calls, so the agent's limits on debug
runs (`FlowAgent.DEBUG_RUNS` at once, `FlowAgent.DEBUG_HOLD_S` at one pause)
bound what they can hold. Only debug runs are ever held: a run from a topic or
a task never is.
"""

from typing import Literal, Protocol, cast, runtime_checkable

from aiohttp import web
from pydantic import JsonValue
from wactorz.core import contract
from wactorz.core.actor import Actor

from waldiez.agent import DebugRun, FlowAgent
from waldiez.agent_errors import (
    DebugLimitError,
    InvalidInputError,
    NoModelError,
    NoWordsError,
    RecordingError,
)
from waldiez.binding import redacted
from waldiez.engine.debug import BreakpointError, breakpoint_of

#: Where the routes are, below an agent's name.
AGENT_ROUTE = "/api/waldiez/flows/{agent}"
#: What a held debug run can be told.
Action = Literal["step", "go", "pause", "stop"]
ACTIONS: tuple[Action, ...] = ("step", "go", "pause", "stop")


@runtime_checkable
class _Actors(Protocol):
    def all_actors(self) -> list[Actor]: ...


def add_routes(app: web.Application) -> None:
    """Add the debug routes to the dashboard's ``app``."""
    _ = app.router.add_get(f"{AGENT_ROUTE}/recorded", recorded_handler)
    _ = app.router.add_get(f"{AGENT_ROUTE}/debug", list_handler)
    _ = app.router.add_post(f"{AGENT_ROUTE}/debug", start_handler)
    _ = app.router.add_get(f"{AGENT_ROUTE}/debug/{{run}}", state_handler)
    _ = app.router.add_put(f"{AGENT_ROUTE}/debug/{{run}}/breakpoints", breakpoints_handler)
    _ = app.router.add_post(f"{AGENT_ROUTE}/debug/{{run}}/{{action}}", action_handler)


def _agent(request: web.Request) -> FlowAgent:
    """The flow agent the route names, running in this process."""
    registry: object = request.app.get(contract.ACTOR_REGISTRY)
    actors = registry.all_actors() if isinstance(registry, _Actors) else []
    name = request.match_info["agent"]
    for actor in actors:
        if isinstance(actor, FlowAgent) and actor.name == name:
            return actor
    raise web.HTTPNotFound(text=f"no flow agent {name!r} runs here")


def _debug_run(request: web.Request) -> tuple[FlowAgent, str, DebugRun]:
    agent = _agent(request)
    run_id = request.match_info["run"]
    debug = agent.debug_runs.get(run_id)
    if debug is None:
        raise web.HTTPNotFound(text=f"no debug run {run_id!r} is going")
    return agent, run_id, debug


def _refused(status: int, problem: Exception) -> web.Response:
    return web.json_response({"error": str(problem)}, status=status)


async def _body(request: web.Request) -> dict[str, JsonValue]:
    try:
        body = cast("JsonValue", await request.json())
    except ValueError:
        raise web.HTTPBadRequest(text="the body is a JSON object") from None
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="the body is a JSON object")
    return body


def _list(body: dict[str, JsonValue], key: str) -> list[JsonValue]:
    found = body.get(key, [])
    if not isinstance(found, list):
        raise web.HTTPBadRequest(text=f"{key!r} is a list")
    return found


def state(run_id: str, debug: DebugRun) -> JsonValue:
    """Where a debug run is, as the routes answer it (redacted as its events are)."""
    paused = debug.stepper.paused
    return redacted(
        {
            "run": run_id,
            "replaying": debug.replaying,
            "stepping": debug.stepper.stepping,
            "breakpoints": [b.model_dump(mode="json") for b in debug.stepper.breakpoints],
            "paused": None if paused is None else paused.to_json(),
        }
    )


def summary(run_id: str, debug: DebugRun) -> JsonValue:
    """A debug run as the list gives it: where it is paused, not what it holds."""
    paused = debug.stepper.paused
    return {
        "run": run_id,
        "replaying": debug.replaying,
        "stepping": debug.stepper.stepping,
        "paused_at": None if paused is None else redacted(paused.stop.to_json()),
    }


async def list_handler(request: web.Request) -> web.Response:
    """The agent's debug runs going, and how many it allows at once (0: no limit)."""
    agent = _agent(request)
    runs = [summary(run_id, debug) for run_id, debug in agent.debug_runs.items()]
    return web.json_response({"runs": runs, "limit": agent.debug_runs.limit})


async def recorded_handler(request: web.Request) -> web.Response:
    """The agent's recorded runs, newest first: what each did, not what it said."""
    runs = [
        {"run": r.get("run"), "outcome": r.get("outcome"), "ended_at": r.get("ended_at")}
        for r in reversed(_agent(request).recorded())
    ]
    return web.json_response({"runs": runs})


async def start_handler(request: web.Request) -> web.Response:
    """Start a debug run: ``{"input": {...}, "breakpoints": [...]}`` or ``{"replay": <run>}``."""
    agent = _agent(request)
    body = await _body(request)
    given = body.get("input", {})
    replaying = body.get("replay")
    if not isinstance(given, dict) or not (replaying is None or isinstance(replaying, str)):
        raise web.HTTPBadRequest(text="'input' is an object, 'replay' a run id")
    try:
        run_id = agent.debug(given, _list(body, "breakpoints"), replaying=replaying)
    except (InvalidInputError, BreakpointError) as problem:
        return _refused(400, problem)
    except RecordingError as problem:
        return _refused(404, problem)
    except (NoModelError, NoWordsError, DebugLimitError) as problem:
        return _refused(409, problem)
    return web.json_response(state(run_id, agent.debug_runs[run_id]), status=201)


async def state_handler(request: web.Request) -> web.Response:
    """Where the debug run is, and what it holds while it is paused."""
    _, run_id, debug = _debug_run(request)
    return web.json_response(state(run_id, debug))


async def breakpoints_handler(request: web.Request) -> web.Response:
    """Replace the debug run's breakpoints: ``{"breakpoints": [...]}``."""
    agent, run_id, debug = _debug_run(request)
    body = await _body(request)
    try:
        points = [breakpoint_of(b, agent.flow) for b in _list(body, "breakpoints")]
    except BreakpointError as problem:
        return _refused(400, problem)
    debug.stepper.breakpoints = points
    return web.json_response(state(run_id, debug))


async def action_handler(request: web.Request) -> web.Response:
    """Step the debug run, let it go, pause it, or stop it."""
    _, run_id, debug = _debug_run(request)
    action = request.match_info["action"]
    if action == "step":
        debug.stepper.step()
    elif action == "go":
        debug.stepper.go()
    elif action == "pause":
        debug.stepper.pause()
    elif action == "stop":
        debug.stop()
    else:
        raise web.HTTPNotFound(text=f"a debug run cannot {action!r} (one of {', '.join(ACTIONS)})")
    return web.json_response(state(run_id, debug))


__all__ = [
    "ACTIONS",
    "AGENT_ROUTE",
    "Action",
    "action_handler",
    "add_routes",
    "breakpoints_handler",
    "list_handler",
    "recorded_handler",
    "start_handler",
    "state",
    "state_handler",
    "summary",
]
