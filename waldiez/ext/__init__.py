# SPDX-License-Identifier: Apache-2.0
"""The waldiez tab on the wactorz dashboard: the flows running here, drawn, their runs live.

A wactorz extension (entry point ``wactorz.extensions``), loaded once the
deployment names waldiez in ``WACTORZ_EXTENSIONS``. It adds two routes, one
listing the flow agents running here with their flows and one this runner's tool
catalog (`waldiez.tools.catalog`), and one tab, whose script
(``panel.js``, built from ``frontend/panel``) draws them and follows each run
on the agent's events topic, which the dashboard relays to it.

The routes are guarded as every dashboard route is: by its API key when one is
set; with none, wactorz serves the dashboard on a loopback address only (unless
the deployment says the way in is fenced already), open to whoever reaches it
there. The flows route reads the actors of this process only: a flow agent
running on another node is not listed yet. The catalog is kept for `CATALOG_TTL_S`, since listing
connects to every named server; ``?refresh=1`` lists it again.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Protocol, runtime_checkable

from aiohttp import web
from wactorz.core import contract
from wactorz.core.actor import Actor
from wactorz.ext import Panel

from waldiez.agent import FlowAgent, events_topic
from waldiez.tools.catalog import Catalog, catalog

from . import agents, debug

HERE = Path(__file__).parent

#: Where the tab asks for the flows this wactorz runs.
FLOWS_ROUTE = "/api/waldiez/flows"
#: Where the tab, the editor and the hub ask for this runner's tool catalog.
TOOLS_ROUTE = "/api/waldiez/tools"
#: How long a catalog is kept before it is listed again.
CATALOG_TTL_S = 300.0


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


class CachedCatalog:
    """The catalog, listed once per `CATALOG_TTL_S`, and once for requests that wait together."""

    def __init__(
        self,
        make: Callable[[], Awaitable[Catalog]] = catalog,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Keep what ``make`` lists, timed by ``clock``."""
        self._make: Callable[[], Awaitable[Catalog]] = make
        self._clock: Callable[[], float] = clock
        self._kept: tuple[float, Catalog] | None = None
        self._lock: asyncio.Lock = asyncio.Lock()

    async def get(self, *, refresh: bool = False) -> Catalog:
        """The kept catalog, or a new one when it is older than the TTL or ``refresh``."""
        asked = self._clock()
        async with self._lock:
            kept = self._kept
            # listed after this request arrived: as new as a refresh would make it
            if kept is not None and (
                kept[0] >= asked or (not refresh and asked - kept[0] < CATALOG_TTL_S)
            ):
                return kept[1]
            started = self._clock()
            made = await self._make()
            self._kept = (started, made)
            return made


#: The catalog this process serves.
CATALOG = CachedCatalog()


async def tools_handler(request: web.Request) -> web.Response:
    """This runner's tool catalog (`waldiez.tools.catalog.Catalog.to_json`)."""
    found = await CATALOG.get(refresh=request.query.get("refresh", "") in {"1", "true"})
    return web.json_response(found.to_json())


__all__ = [
    "CATALOG",
    "CATALOG_TTL_S",
    "FLOWS_ROUTE",
    "TOOLS_ROUTE",
    "CachedCatalog",
    "flows_handler",
    "panel",
    "setup",
    "tools_handler",
]
