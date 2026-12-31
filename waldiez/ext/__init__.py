# SPDX-License-Identifier: Apache-2.0
"""The waldiez tab on the wactorz dashboard: the flows running here, drawn, their runs live.

A wactorz extension (entry point ``wactorz.extensions``), loaded once the
deployment names waldiez in ``WACTORZ_EXTENSIONS``. It adds routes listing the
flow agents running here with their flows, this runner's tool catalog
(`waldiez.tools.catalog`), the policy its flow runner judges a flow by
(`waldiez.flow.policy`, from this process's ``WALDIEZ_*``) and a flow's export
(`waldiez.ext.exporting`), and one tab, whose script
(``panel.js``, built from ``frontend/panel``) draws them and follows each run
on the agent's events topic, which the dashboard relays to it.

The routes are guarded as every dashboard route is: by its API key when one is
set; with none, wactorz serves the dashboard on a loopback address only (unless
the deployment says the way in is fenced already), open to whoever reaches it
there. The flows route reads the actors of this process only: a flow agent
running on another node is not listed yet. The catalog is kept for `CATALOG_TTL_S`, since listing
connects to every named server; a ``POST`` lists it again.
"""

import os
from pathlib import Path
from typing import Protocol, runtime_checkable

from aiohttp import web
from wactorz.core import contract
from wactorz.core.actor import Actor
from wactorz.ext import Panel

from waldiez.agent import FlowAgent, events_topic
from waldiez.flow.policy import policy_state
from waldiez.tools.catalog import CATALOG_TTL_S, CachedCatalog

from . import agents, debug
from .exporting import EXPORT_ROUTE, export_handler

HERE = Path(__file__).parent

#: Where the tab asks for the flows this wactorz runs.
FLOWS_ROUTE = "/api/waldiez/flows"
#: Where the tab, the editor and the hub ask for this runner's tool catalog.
TOOLS_ROUTE = "/api/waldiez/tools"
#: Where the tab's editor asks how this runner's flow runner is set.
POLICY_ROUTE = "/api/waldiez/policy"


@runtime_checkable
class Actors(Protocol):
    """What the route needs of wactorz's actor registry, which wactorz hands over untyped."""

    def all_actors(self) -> list[Actor]:
        """Every actor living in this process."""
        ...


def setup(app: web.Application) -> None:
    """Add the route the tab reads the flows from."""
    _ = app.router.add_get(FLOWS_ROUTE, flows_handler)
    _ = app.router.add_get(TOOLS_ROUTE, tools_handler)
    _ = app.router.add_post(TOOLS_ROUTE, tools_handler)
    _ = app.router.add_get(POLICY_ROUTE, policy_handler)
    _ = app.router.add_post(EXPORT_ROUTE, export_handler)
    agents.add_routes(app)
    debug.add_routes(app)


def panel(_app: web.Application) -> Panel:
    """The tab: its script, its icon, and the events of every flow agent, relayed to it."""
    return Panel(
        title="Flows",
        script=HERE / "panel.js",
        icon=HERE / "icon.svg",
        topics=(events_topic("+"),),
    )


async def flows_handler(request: web.Request) -> web.Response:
    """Each flow agent running here: its name, which its events topic is named by, and its flow.

    With whether it is ``ready``: one still starting refuses a run.
    """
    # None when wactorz runs without its registry in this process.
    registry: object = request.app.get(contract.ACTOR_REGISTRY)
    actors = registry.all_actors() if isinstance(registry, Actors) else []
    flows = [
        {"agent": actor.name, "flow": actor.flow.to_json(), "ready": actor.ready}
        for actor in actors
        if isinstance(actor, FlowAgent)
    ]
    return web.json_response({"flows": flows})


#: The catalog this process serves.
CATALOG = CachedCatalog()


async def tools_handler(request: web.Request) -> web.Response:
    """This runner's tool catalog (`waldiez.tools.catalog.Catalog.to_json`).

    Listed again for a ``POST`` alone, which wactorz takes from its own pages only: it
    starts every named server, and any page a browser has open can send a ``GET``.
    """
    found = await CATALOG.get(refresh=request.method == "POST")
    return web.json_response(found.to_json())


async def policy_handler(_request: web.Request) -> web.Response:
    """The policy the flow runner here judges by (`waldiez.flow.policy.policy_state`)."""
    return web.json_response(policy_state(os.environ))


__all__ = [
    "CATALOG",
    "CATALOG_TTL_S",
    "EXPORT_ROUTE",
    "FLOWS_ROUTE",
    "POLICY_ROUTE",
    "TOOLS_ROUTE",
    "CachedCatalog",
    "export_handler",
    "flows_handler",
    "panel",
    "policy_handler",
    "setup",
    "tools_handler",
]
