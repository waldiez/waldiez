# SPDX-License-Identifier: Apache-2.0
"""The dashboard tab: its route and how it is declared."""

import json
from importlib.metadata import entry_points
from pathlib import Path
from typing import cast

from aiohttp import web
from aiohttp.test_utils import make_mocked_request
from wactorz.core import contract
from wactorz.core.actor import Actor
from wactorz.ext import Panel

import waldiez
import waldiez.ext
from tests.conftest import HERE
from tests.test_agent import built
from waldiez.ext import FLOWS_ROUTE, flows_handler, panel, setup

REVIEW = HERE / "flows" / "review.waldiez"


class Registry:
    """The registry as the route reads it: the actors living here."""

    def __init__(self, actors: list[Actor]) -> None:
        """A registry of ``actors``."""
        self.actors: list[Actor] = actors

    def all_actors(self) -> list[Actor]:
        return self.actors


async def answer(registry: Registry | None) -> object:
    app = web.Application()
    app[contract.ACTOR_REGISTRY] = registry
    response = await flows_handler(make_mocked_request("GET", FLOWS_ROUTE, app=app))
    return cast("object", json.loads(cast("bytes", response.body)))


async def test_the_route_lists_each_flow_agent_with_its_flow() -> None:
    agent = built(waldiez.build(REVIEW))
    other = cast("Actor", object())
    listed = await answer(Registry([agent, other]))
    assert listed == {"flows": [{"agent": agent.name, "flow": agent.flow.to_json()}]}


async def test_without_a_registry_there_is_nothing_to_list() -> None:
    assert await answer(None) == {"flows": []}


def test_the_route_is_added() -> None:
    app = web.Application()
    setup(app)
    paths = [r.resource.canonical for r in app.router.routes() if r.resource is not None]
    assert FLOWS_ROUTE in paths


def test_the_tab_follows_every_flow_agents_events() -> None:
    tab = panel(web.Application())
    assert isinstance(tab, Panel)
    assert tab.topics == ("waldiez/+/turns",)
    assert tab.script.name == "panel.js"
    assert isinstance(tab.icon, Path)
    assert tab.icon.parent == tab.script.parent
    assert "<svg" in tab.icon.read_text()


def test_wactorz_finds_the_extension_by_its_entry_point() -> None:
    found = {ep.name: ep.value for ep in entry_points(group="wactorz.extensions")}
    assert found["waldiez"] == waldiez.ext.__name__
