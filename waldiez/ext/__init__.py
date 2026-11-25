# SPDX-License-Identifier: Apache-2.0
"""The waldiez tab on the wactorz dashboard: the flows running here, drawn, their runs live.

A wactorz extension (entry point ``wactorz.extensions``), loaded once the
deployment names waldiez in ``WACTORZ_EXTENSIONS``. It adds one route, which
lists the flow agents running here with their flows, and one tab, whose script
(``panel.js``, built from ``frontend/panel``) draws them and follows each run
on the agent's events topic, which the dashboard relays to it.

The route is behind the dashboard's own sign-in, as every route is. It reads
the actors of this process only: a flow agent running on another node is not
listed yet.
"""

from pathlib import Path
from typing import Protocol, runtime_checkable

from aiohttp import web
from wactorz.core import contract
from wactorz.core.actor import Actor
from wactorz.ext import Panel

from waldiez.agent import FlowAgent, events_topic

HERE = Path(__file__).parent

#: Where the tab asks for the flows this wactorz runs.
FLOWS_ROUTE = "/api/waldiez/flows"


@runtime_checkable
class Actors(Protocol):
    """What the route needs of wactorz's actor registry, which wactorz hands over untyped."""

    def all_actors(self) -> list[Actor]:
        """Every actor living in this process."""
        ...


def setup(app: web.Application) -> None:
    """Add the route the tab reads the flows from."""
    _ = app.router.add_get(FLOWS_ROUTE, flows_handler)


def panel(_app: web.Application) -> Panel:
    """The tab: its script, its icon, and the events of every flow agent, relayed to it."""
    return Panel(
        title="Flows",
        script=HERE / "panel.js",
        icon=HERE / "icon.svg",
        topics=(events_topic("+"),),
    )


async def flows_handler(request: web.Request) -> web.Response:
    """Each flow agent running here: its name, which its events topic is named by, and its flow."""
    # None when wactorz runs without its registry in this process.
    registry: object = request.app.get(contract.ACTOR_REGISTRY)
    actors = registry.all_actors() if isinstance(registry, Actors) else []
    flows = [
        {"agent": actor.name, "flow": actor.flow.to_json()}
        for actor in actors
        if isinstance(actor, FlowAgent)
    ]
    return web.json_response({"flows": flows})


__all__ = ["FLOWS_ROUTE", "flows_handler", "panel", "setup"]
