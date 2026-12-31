# SPDX-License-Identifier: Apache-2.0
"""A runner's catalog: its registered tools and named servers, by function, command and route."""

import asyncio
import json
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import pytest
import typer
from aiohttp import web
from aiohttp.test_utils import make_mocked_request
from typer.testing import CliRunner

import waldiez.cli
import waldiez.cli.tools
import waldiez.tools.catalog
from tests.test_mcp import KB_SCRIPT
from tests.test_tools import FakeEntryPoint, Registry, add, spread
from waldiez.cli import add_plugins, app, main, render
from waldiez.ext import CATALOG, TOOLS_ROUTE, CachedCatalog, setup, tools_handler
from waldiez.tools import needs
from waldiez.tools.catalog import Catalog, Entry, Requirement, catalog, list_tools
from waldiez.tools.function import ToolSpec
from waldiez.tools.servers import Server


@needs("TAVILY_API_KEY", ("GEMINI_API_KEY", "GOOGLE_API_KEY"))
def search(query: str) -> str:
    """Search the web."""
    return query


def wrong() -> None: ...


setattr(wrong, "__waldiez_needs__", "TOKEN")  # noqa: B010  # a declaration written by hand


async def listed(name: str, server: Server) -> list[ToolSpec]:
    if server.description == "down":
        msg = f"{name} is down"
        raise RuntimeError(msg)
    if server.description == "slow":
        await asyncio.sleep(1)
    return [{"name": "find", "description": "Find.", "parameters": {}}]


def names(entries: list[Entry]) -> list[str]:
    return [e.name for e in entries]


# ── the catalog ───────────────────────────────────────────────────────────────


async def test_registered_tools_are_listed_with_their_needs_or_why_not() -> None:
    registry = Registry(
        [
            FakeEntryPoint("web.search", search),
            FakeEntryPoint("math.add", add),
            FakeEntryPoint("broken", ImportError("nope")),
            FakeEntryPoint("constant", 42),
            FakeEntryPoint("spread", spread),
            FakeEntryPoint("wrong", wrong),
        ]
    )
    found = await catalog(entry_points=registry, named={}, environ={"GOOGLE_API_KEY": "g"})
    by_name = {e.name: e for e in found.tools}
    assert names(found.tools) == ["broken", "constant", "math.add", "spread", "web.search", "wrong"]
    assert by_name["web.search"] == Entry(
        "web.search",
        "Search the web.",
        [
            {
                "name": "web.search",
                "description": "Search the web.",
                "parameters": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                    "additionalProperties": False,
                },
            }
        ],
        [
            Requirement(("TAVILY_API_KEY",), set=False),
            Requirement(("GEMINI_API_KEY", "GOOGLE_API_KEY"), set=True),
        ],
    )
    assert by_name["math.add"].needs == []
    assert by_name["broken"].problem == "cannot be loaded: ImportError: nope"
    assert by_name["constant"].problem == "int is not a function"
    assert by_name["spread"].problem == "spread cannot be a tool: *items takes no named arguments"
    assert by_name["wrong"].problem == (
        "declares its needs wrong: __waldiez_needs__ is a str, not a tuple"
    )
    assert found.servers == []
    assert found.problem is None


async def test_servers_are_listed_together_with_their_needs_or_why_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(waldiez.tools.catalog, "LIST_TIMEOUT_S", 0.05)
    named = {
        "kb": Server(url="https://kb/mcp", headers={"Authorization": "env:KB_TOKEN"}),
        "down": Server(description="down", url="https://down/mcp"),
        "slow": Server(description="slow", command=["serve"], env=["HOME", "HOME"]),
    }
    found = await catalog(
        entry_points=Registry([]), named=named, environ={"KB_TOKEN": "t"}, lister=listed
    )
    assert found.servers == [
        Entry("down", "down", problem="down is down"),
        Entry(
            "kb",
            tools=[{"name": "find", "description": "Find.", "parameters": {}}],
            needs=[Requirement(("KB_TOKEN",), set=True)],
        ),
        Entry(
            "slow",
            "slow",
            needs=[Requirement(("HOME",), set=False)],
            problem="did not list its tools within 0.05s",
        ),
    ]


async def test_without_the_mcp_package_servers_say_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(waldiez.tools.catalog, "available", lambda: False)
    found = await catalog(entry_points=Registry([]), named={"kb": Server(url="https://kb/mcp")})
    assert found.servers == [
        Entry("kb", problem="MCP servers need the mcp package: pip install 'waldiez[mcp]'")
    ]


async def test_the_server_file_is_read_from_the_environment(tmp_path: Path) -> None:
    file = tmp_path / "servers.toml"
    _ = file.write_text('[kb]\nurl = "https://kb/mcp"\n', "utf-8")
    env = {"WALDIEZ_MCP_SERVERS": str(file)}
    found = await catalog(entry_points=Registry([]), environ=env, lister=listed)
    assert names(found.servers) == ["kb"]
    missing = {"WALDIEZ_MCP_SERVERS": str(tmp_path / "absent.toml")}
    unread = await catalog(entry_points=Registry([]), environ=missing)
    assert unread.servers == []
    assert str(unread.problem).startswith(f"WALDIEZ_MCP_SERVERS={tmp_path / 'absent.toml'}")


async def test_a_real_server_is_listed_by_connecting_and_left_closed() -> None:
    tools = await list_tools("kb", Server(command=KB_SCRIPT))
    assert {"search_articles", "shout"} <= {str(t["name"]) for t in tools}
    found = await catalog(entry_points=Registry([]), named={"kb": Server(command=KB_SCRIPT)})
    assert [str(t["name"]) for t in found.servers[0].tools] == [str(t["name"]) for t in tools]
    with pytest.raises(RuntimeError, match=r"^cannot connect: "):
        _ = await list_tools("gone", Server(command=[sys.executable, "-c", "raise SystemExit(3)"]))


def test_the_json_says_everything_the_entries_hold() -> None:
    found = Catalog(
        [Entry("t", "T.", [{"name": "t", "description": "T.", "parameters": {}}])],
        [Entry("kb", needs=[Requirement(("K",), set=False)], problem="down")],
    )
    assert found.to_json() == {
        "tools": [
            {
                "name": "t",
                "description": "T.",
                "tools": [{"name": "t", "description": "T.", "parameters": {}}],
                "needs": [],
                "problem": None,
            }
        ],
        "servers": [
            {
                "name": "kb",
                "description": None,
                "tools": [],
                "needs": [{"variables": ["K"], "set": False}],
                "problem": "down",
            }
        ],
        "problem": None,
    }


# ── waldiez tools ─────────────────────────────────────────────────────────────

SHOWN = Catalog(
    [
        Entry(
            "web.search",
            "Search the web.",
            needs=[Requirement(("TAVILY_API_KEY",), set=True), Requirement(("A", "B"), set=False)],
        ),
        Entry("broken", problem="cannot be loaded: ImportError: nope"),
    ],
    [
        Entry("kb", "The KB", [{"name": "find", "description": "", "parameters": {}}]),
        Entry("quiet"),
        Entry("down", problem="cannot connect: refused"),
    ],
)


def test_the_catalog_reads_as_text() -> None:
    assert render(SHOWN).splitlines() == [
        "Registered tools",
        "  web.search: Search the web.",
        "      needs TAVILY_API_KEY (set)",
        "      needs A or B (NOT SET)",
        "  broken",
        "      cannot be used: cannot be loaded: ImportError: nope",
        "",
        "MCP servers (WALDIEZ_MCP_SERVERS)",
        "  kb: The KB",
        "      tools: find",
        "  quiet",
        "      tools: (none)",
        "  down",
        "      cannot be used: cannot connect: refused",
    ]
    assert render(Catalog([], [])).splitlines() == [
        "Registered tools",
        (
            "  none: a package registers them in the entry-point group 'waldiez.tools',"
            " and WACTORZ_EXTENSIONS names the package"
        ),
        "",
        "MCP servers (WALDIEZ_MCP_SERVERS)",
        "  none: WALDIEZ_MCP_SERVERS names a file that lists them",
    ]
    assert render(Catalog([], [], "unreadable")).splitlines()[-1] == (
        "  cannot be read: unreadable"
    )


def shows(monkeypatch: pytest.MonkeyPatch, found: Catalog) -> None:
    async def made() -> Catalog:
        return found

    monkeypatch.setattr(waldiez.cli.tools, "catalog", made)


def test_waldiez_tools_prints_the_catalog_as_text_or_json(monkeypatch: pytest.MonkeyPatch) -> None:
    shows(monkeypatch, SHOWN)
    runner = CliRunner()
    text = runner.invoke(app, ["tools"])
    assert text.exit_code == 0
    assert text.output == render(SHOWN) + "\n"
    as_json = runner.invoke(app, ["tools", "--json"])
    assert as_json.exit_code == 0
    assert json.loads(as_json.output) == SHOWN.to_json()
    shows(monkeypatch, Catalog([], [], "unreadable"))
    assert runner.invoke(app, ["tools"]).exit_code == 1


@dataclass
class Plugin:
    name: str
    value: str
    target: object

    def load(self) -> object:
        if isinstance(self.target, BaseException):
            raise self.target
        return self.target


def lab(target: typer.Typer) -> None:
    @target.command()
    def lab() -> None:
        """Start JupyterLab."""
        typer.echo("lab started")


def test_other_packages_add_commands_and_a_broken_one_is_said(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    plugins = [
        Plugin("lab", "jupyter_ext:lab", lab),
        Plugin("gone", "gone:add", ImportError("no module named 'gone'")),
        Plugin("odd", "odd:value", 3),
    ]

    def found(group: str) -> Iterable[Plugin]:
        assert group == "waldiez.cli"
        return plugins

    target = typer.Typer()

    @target.callback()
    def _root() -> None:
        pass

    assert add_plugins(target, found) == [
        "gone (gone:add): ImportError: no module named 'gone'",
        "odd (odd:value): TypeError: int is not a function",
    ]
    assert CliRunner().invoke(target, ["lab"]).output == "lab started\n"

    ran: list[str] = []
    monkeypatch.setattr(waldiez.cli, "app", lambda: ran.append("app"))

    def failing(_app: typer.Typer) -> list[str]:
        return ["odd (odd:value): broken"]

    monkeypatch.setattr(waldiez.cli, "add_plugins", failing)
    main()
    assert ran == ["app"]
    assert capsys.readouterr().err == (
        "waldiez: a waldiez.cli command could not be added: odd (odd:value): broken\n"
    )


# ── the dashboard route ───────────────────────────────────────────────────────


@dataclass
class Clock:
    now: float = 0.0

    def __call__(self) -> float:
        return self.now


async def test_the_catalog_is_kept_for_a_while_and_listed_once_for_waiting_requests() -> None:
    made: list[int] = []
    clock = Clock()

    async def make() -> Catalog:
        made.append(1)
        await asyncio.sleep(0)
        return Catalog([Entry(f"n{len(made)}")], [])

    cached = CachedCatalog(make, clock)
    first, second = await asyncio.gather(cached.get(), cached.get(refresh=True))
    assert first is second  # the refresh arrived while it was being listed
    assert len(made) == 1
    clock.now = 299.0
    assert await cached.get() is first
    assert names((await cached.get(refresh=True)).tools) == ["n2"]
    clock.now = 600.0
    assert names((await cached.get()).tools) == ["n3"]


async def test_the_route_serves_the_kept_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[bool] = []

    async def get(*, refresh: bool = False) -> Catalog:
        asked.append(refresh)
        return SHOWN

    monkeypatch.setattr(CATALOG, "get", get)
    app_ = web.Application()
    # Any page a browser has open can send a GET, so one never starts the servers again.
    for method, query in (("GET", ""), ("GET", "?refresh=1"), ("POST", "")):
        response = await tools_handler(make_mocked_request(method, TOOLS_ROUTE + query, app=app_))
        assert cast("object", json.loads(cast("bytes", response.body))) == SHOWN.to_json()
    assert asked == [False, False, True]
    setup(app_)
    paths = [r.resource.canonical for r in app_.router.routes() if r.resource is not None]
    assert TOOLS_ROUTE in paths
