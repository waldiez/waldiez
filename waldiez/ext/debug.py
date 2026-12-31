# SPDX-License-Identifier: Apache-2.0
"""The dashboard's routes for debug runs of the flow agents running here.

A debug run is started for one flow agent, on input given here or as a replay
of one of its recorded runs, and is held at its first stop. These routes list
the agent's debug runs going, step one, let it go to the next breakpoint, pause
it, set its breakpoints, show where it is, and stop it. Its events, pauses
included, go out on the agent's events topic as any run's do, so the tab follows
it there. A pause's event leaves out the conversations' histories (each turn
went out as it was taken); the state route gives the whole snapshot.

`waldiez.ext.agents` has the agent's other routes, and their helpers.

The routes are guarded as the dashboard's every route is: by its API key when
one is set, and by its origin check on every request that changes something.
With no key, wactorz serves the dashboard on a loopback address only (unless the
deployment says the way in is fenced already), and these routes answer anyone
who can reach it there. They start model calls, so the agent's limits on debug
runs (`FlowAgent.DEBUG_RUNS` at once, `FlowAgent.DEBUG_HOLD_S` at one pause)
bound what they can hold. Only debug runs are ever held: a run from a topic or
a task never is.
"""

from typing import Literal

from aiohttp import web
from pydantic import JsonValue

from waldiez.agent import (
    DebugLimitError,
    DebugRun,
    FlowAgent,
    InvalidInputError,
    NoModelError,
    NoSteppingError,
    NoWordsError,
    RecordingError,
    RunBudgetError,
    StartingError,
    redacted,
)
from waldiez.engine.debug import BreakpointError, breakpoint_of

from .agents import AGENT_ROUTE, agent_of, body_of, refusal, refused

#: What a held debug run can be told.
Action = Literal["step", "go", "pause", "stop"]
ACTIONS: tuple[Action, ...] = ("step", "go", "pause", "stop")


def add_routes(app: web.Application) -> None:
    """Add the debug routes to the dashboard's ``app``."""
    _ = app.router.add_get(f"{AGENT_ROUTE}/debug", list_handler)
    _ = app.router.add_post(f"{AGENT_ROUTE}/debug", start_handler)
    _ = app.router.add_get(f"{AGENT_ROUTE}/debug/{{run}}", state_handler)
    _ = app.router.add_put(f"{AGENT_ROUTE}/debug/{{run}}/breakpoints", breakpoints_handler)
    _ = app.router.add_post(f"{AGENT_ROUTE}/debug/{{run}}/{{action}}", action_handler)


def _debug_run(request: web.Request) -> tuple[FlowAgent, str, DebugRun]:
    agent = agent_of(request)
    run_id = request.match_info["run"]
    debug = agent.debug_runs.get(run_id)
    if debug is None:
        raise refusal(web.HTTPNotFound, f"no debug run {run_id!r} is going")
    return agent, run_id, debug


def _list(body: dict[str, JsonValue], key: str) -> list[JsonValue]:
    found = body.get(key, [])
    if not isinstance(found, list):
        raise refusal(web.HTTPBadRequest, f"{key!r} is a list")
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
    agent = agent_of(request)
    runs = [summary(run_id, debug) for run_id, debug in agent.debug_runs.items()]
    return web.json_response({"runs": runs, "limit": agent.debug_runs.limit})


async def start_handler(request: web.Request) -> web.Response:
    """Start a debug run: ``{"input": {...}, "breakpoints": [...]}`` or ``{"replay": <run>}``."""
    agent = agent_of(request)
    body = await body_of(request)
    given = body.get("input", {})
    replaying = body.get("replay")
    if not isinstance(given, dict) or not (replaying is None or isinstance(replaying, str)):
        raise refusal(web.HTTPBadRequest, "'input' is an object, 'replay' a run id")
    try:
        run_id = agent.debug(given, _list(body, "breakpoints"), replaying=replaying)
    except (InvalidInputError, BreakpointError) as problem:
        return refused(400, problem)
    except RecordingError as problem:
        return refused(404, problem)
    except (NoModelError, NoWordsError, NoSteppingError, DebugLimitError) as problem:
        return refused(409, problem)
    except RunBudgetError as problem:
        return refused(429, problem)
    except StartingError as problem:
        return refused(503, problem)
    return web.json_response(state(run_id, agent.debug_runs[run_id]), status=201)


async def state_handler(request: web.Request) -> web.Response:
    """Where the debug run is, and what it holds while it is paused."""
    _, run_id, debug = _debug_run(request)
    return web.json_response(state(run_id, debug))


async def breakpoints_handler(request: web.Request) -> web.Response:
    """Replace the debug run's breakpoints: ``{"breakpoints": [...]}``."""
    agent, run_id, debug = _debug_run(request)
    body = await body_of(request)
    try:
        points = [breakpoint_of(b, agent.flow) for b in _list(body, "breakpoints")]
    except BreakpointError as problem:
        return refused(400, problem)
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
        raise refusal(
            web.HTTPNotFound, f"a debug run cannot {action!r} (one of {', '.join(ACTIONS)})"
        )
    return web.json_response(state(run_id, debug))


__all__ = [
    "ACTIONS",
    "Action",
    "action_handler",
    "add_routes",
    "breakpoints_handler",
    "list_handler",
    "start_handler",
    "state",
    "state_handler",
    "summary",
]
