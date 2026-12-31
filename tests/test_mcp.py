# SPDX-License-Identifier: Apache-2.0
"""MCP tools: the deployment's named servers, connecting, listing, calling, and opening them."""

import asyncio
import json
import socket
import sys
import threading
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Self, cast, final

import pytest
import uvicorn
from mcp import Client
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool
from pydantic import JsonValue
from typing_extensions import override

import waldiez
from tests import mcp_kb
from tests.conftest import HERE, put
from waldiez.flow import FlowError
from waldiez.flow.model import Flow, JsonObject
from waldiez.tools import FunctionTool, ToolError, Toolset, close_tools, open_tools, resolve
from waldiez.tools import load as tools_load
from waldiez.tools.mcp import (
    Connector,
    McpConnectError,
    McpPart,
    McpToolset,
    available,
    by_command,
    by_server,
    by_url,
)
from waldiez.tools.servers import ENV_VAR, MissingSecretError, Server, ServerFileError, servers

KB_SCRIPT = [sys.executable, str(HERE / "mcp_kb.py")]
KB_COMMAND: list[JsonValue] = [*KB_SCRIPT]


def in_process() -> Connector:
    return lambda: Client(mcp_kb.server)


@pytest.fixture(scope="module")
def kb_url() -> Iterator[str]:
    """The test server over streamable HTTP, on a free local port."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = cast("tuple[str, int]", probe.getsockname())[1]
    config = uvicorn.Config(
        mcp_kb.server.streamable_http_app(), host="127.0.0.1", port=port, log_level="warning"
    )
    running = uvicorn.Server(config)
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    while not running.started:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}/mcp"
    running.should_exit = True
    thread.join()


# ── the deployment's named servers ────────────────────────────────────────────


def server_file(folder: Path, name: str, text: str) -> dict[str, str]:
    path = folder / name
    _ = path.write_text(text, "utf-8")
    return {ENV_VAR: str(path)}


def test_no_server_file_names_no_servers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV_VAR, raising=False)
    assert servers() == {}
    assert servers({ENV_VAR: "  "}) == {}


def test_a_server_file_names_servers_and_the_secrets_they_need(tmp_path: Path) -> None:
    toml = """
[kb]
description = "The knowledge base"
url = "https://kb.internal/mcp"
headers = { Authorization = "env:KB_TOKEN", X-Team = "support" }

[files]
command = ["files-server", "/data"]
env = ["HOME"]
"""
    named = servers(server_file(tmp_path, "servers.toml", toml))
    assert named["kb"].secrets == ["KB_TOKEN"]
    assert named["files"].secrets == ["HOME"]
    assert named["kb"].resolved_headers({"KB_TOKEN": "t"}) == {
        "Authorization": "t",
        "X-Team": "support",
    }
    with pytest.raises(MissingSecretError, match="KB_TOKEN is not set"):
        _ = named["kb"].resolved_headers({})
    as_json = json.dumps({"kb": {"url": "https://kb.internal/mcp"}})
    assert servers(server_file(tmp_path, "servers.json", as_json))["kb"].url == (
        "https://kb.internal/mcp"
    )


def test_a_server_file_that_says_nothing_it_can_mean_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ServerFileError, match="No such file"):
        _ = servers({ENV_VAR: str(tmp_path / "missing.toml")})
    with pytest.raises(ServerFileError, match=r"servers\.toml"):
        _ = servers(server_file(tmp_path, "servers.toml", "[kb\n"))
    cases = {
        '[kb]\nurl = "u"\ncommand = ["c"]\n': "give either url or command",
        "[kb]\ndescription = 'none'\n": "give either url or command",
        '[kb]\nurl = "u"\nenv = ["HOME"]\n': "env is for a started server",
        '[kb]\ncommand = ["c"]\nheaders = { A = "b" }\n': "headers are for a server reached by url",
        '[kb]\nurl = "u"\nport = 1\n': "servers.kb.port: Extra inputs are not permitted",
    }
    for text, why in cases.items():
        with pytest.raises(ServerFileError, match=why):
            _ = servers(server_file(tmp_path, "servers.toml", text))


# ── one server's tools ────────────────────────────────────────────────────────


def test_the_mcp_package_is_found_or_not(monkeypatch: pytest.MonkeyPatch) -> None:
    assert available()
    monkeypatch.setitem(sys.modules, "mcp", None)
    assert not available()


async def test_a_server_offers_the_tools_it_lists_and_answers_calls() -> None:
    kb = McpToolset("kb", in_process())
    assert kb.specs == []
    await kb.open()
    await kb.open()  # already open: nothing more
    by_name = {spec["name"]: spec for spec in kb.specs}
    assert list(by_name) == ["search_articles", "shout", "broken", "token", "authorization"]
    assert by_name["search_articles"]["description"] == "Search the knowledge base."
    assert by_name["shout"]["description"] == "shout"  # no docstring: its name
    takes = cast("JsonObject", by_name["shout"]["parameters"])
    assert (takes["type"], takes["required"]) == ("object", ["text"])
    text = cast("JsonObject", cast("JsonObject", takes["properties"])["text"])
    assert text["type"] == "string"  # its title is told by some versions of the SDK only
    assert await kb.call("search_articles", {"query": "refunds"}) == {"hits": ["about refunds"]}
    assert await kb.call("shout", {"text": "hi"}) == "HI"
    with pytest.raises(ToolError, match="Error executing tool broken"):
        _ = await kb.call("broken", {})
    with pytest.raises(ToolError, match="there is no tool 'nope' here"):
        _ = await kb.call("nope", {})
    await kb.close()
    await kb.close()  # already closed: nothing more
    assert kb.specs == []
    with pytest.raises(ToolError, match="there is no tool 'shout' here"):
        _ = await kb.call("shout", {"text": "hi"})


async def test_include_narrows_what_a_server_offers() -> None:
    kb = McpToolset("kb", in_process(), ["shout"])
    await kb.open()
    assert [spec["name"] for spec in kb.specs] == ["shout"]
    with pytest.raises(ToolError, match="there is no tool 'search_articles' here"):
        _ = await kb.call("search_articles", {"query": "x"})
    await kb.close()


async def test_a_server_that_cannot_be_used_says_why_and_can_be_tried_again() -> None:
    lacking = McpToolset("kb", in_process(), ["shout", "whisper", "hum"])
    with pytest.raises(
        McpConnectError, match="MCP tool 'kb': the server has no tool 'whisper', 'hum'"
    ):
        await lacking.open()

    def unreachable() -> Client:
        msg = "connection refused"
        raise OSError(msg)

    down = McpToolset("down", unreachable)
    with pytest.raises(
        McpConnectError, match="'down': cannot connect: OSError: connection refused"
    ):
        await down.open()
    with pytest.raises(McpConnectError):
        await down.open()  # not left half-open: it tries again


@dataclass
class Paged:
    """A client whose listing comes in pages, and whose calls answer as told."""

    answer: CallToolResult | Exception
    listed: list[str | None] = field(default_factory=list[str | None])
    #: What closing it raises, as a server lost while connected would.
    on_exit: Exception | None = None

    async def __aenter__(self) -> Self:
        """Itself: connected as soon as asked."""
        return self

    async def __aexit__(self, *_exc: object) -> None:
        """Nothing to close, unless told to fail."""
        if self.on_exit is not None:
            raise self.on_exit

    async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
        self.listed.append(cursor)
        name, following = ("first", "2") if cursor is None else ("second", None)
        return ListToolsResult(tools=[Tool(name=name, input_schema={})], next_cursor=following)

    async def call_tool(self, name: str, arguments: Mapping[str, object]) -> CallToolResult:
        _ = name, arguments
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


async def test_every_page_of_a_listing_is_read() -> None:
    client = Paged(CallToolResult(content=[], structured_content={"n": 1}))
    paged = McpToolset("paged", cast("Connector", lambda: client))
    await paged.open()
    assert [spec["name"] for spec in paged.specs] == ["first", "second"]
    assert client.listed == [None, "2"]
    assert await paged.call("second", {}) == {"n": 1}  # no text: its structured content
    client.answer = CallToolResult(content=[TextContent(text="not json")])
    assert await paged.call("first", {}) == "not json"
    client.answer = CallToolResult(content=[], is_error=True)
    with pytest.raises(ToolError, match="the tool failed"):
        _ = await paged.call("first", {})
    client.answer = ConnectionError("lost")
    with pytest.raises(ToolError, match="ConnectionError: lost"):
        _ = await paged.call("first", {})
    client.on_exit = ConnectionError("gone")
    await paged.close()  # a server lost on the way out is gone either way
    assert paged.specs == []


@final
@dataclass
class Dropping(Paged):
    """A connection that can be lost while open, as the SDK loses one.

    Its task group cancels the body waiting on the connection, then raises
    the transport's error on the way out.
    """

    holder: "asyncio.Task[object] | None" = None

    @override
    async def __aenter__(self) -> Self:
        self.holder = asyncio.current_task()
        return self

    @override
    async def __aexit__(self, *exc: object) -> None:
        if isinstance(exc[1], asyncio.CancelledError):
            raise ConnectionError(self.on_exit)

    def drop(self, why: str) -> None:
        self.on_exit = ConnectionError(why)
        assert self.holder is not None
        _ = self.holder.cancel()


async def test_a_connection_that_drops_is_said_and_made_again_at_the_next_call(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = Dropping(CallToolResult(content=[TextContent(text="ok")]))
    kb = McpToolset("kb", cast("Connector", lambda: client))
    await kb.open()
    assert await kb.call("first", {}) == "ok"
    client.drop("reset by peer")
    assert client.holder is not None
    _ = await asyncio.wait({client.holder})  # the connection's task, ended by the drop
    assert "MCP tool 'kb': the server disconnected: ConnectionError" in caplog.text
    assert [spec["name"] for spec in kb.specs] == ["first", "second"]  # still offered
    with pytest.raises(ToolError, match="there is no tool 'hum'"):
        _ = await kb.call("hum", {})
    assert await kb.call("second", {}) == "ok"  # connected again
    await kb.close()
    assert kb.specs == []


async def test_several_errors_at_once_are_named_as_a_group() -> None:
    def tangled() -> Client:
        msg = "two things"
        raise ExceptionGroup(msg, [OSError("a"), ValueError("b")])

    with pytest.raises(McpConnectError, match="cannot connect: ExceptionGroup: two things"):
        await McpToolset("kb", tangled).open()


# ── how a server is reached ───────────────────────────────────────────────────


async def call_once(connect: Connector, name: str) -> object:
    toolset = McpToolset("kb", connect, [name])
    await toolset.open()
    try:
        return await toolset.call(name, {})
    finally:
        await toolset.close()


async def test_a_started_server_gets_only_the_environment_it_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("KB_TOKEN", "secret")
    assert await call_once(by_command(KB_SCRIPT, ["KB_TOKEN"], tmp_path), "token") == "secret"
    assert await call_once(by_command(KB_SCRIPT), "token") == "(none)"


async def test_a_server_by_url_is_sent_its_headers(kb_url: str) -> None:
    assert await call_once(by_url(kb_url), "authorization") == "(none)"
    assert await call_once(by_url(kb_url, {}), "authorization") == "(none)"
    sent = by_url(kb_url, {"Authorization": "Bearer t"})
    assert await call_once(sent, "authorization") == "Bearer t"


async def test_a_named_server_reads_its_secrets_when_connected(
    kb_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    by_http = Server(url=kb_url, headers={"Authorization": "env:KB_TOKEN"})
    monkeypatch.delenv("KB_TOKEN", raising=False)
    with pytest.raises(McpConnectError, match="MissingSecretError: the environment variable"):
        _ = await call_once(by_server(by_http), "authorization")
    monkeypatch.setenv("KB_TOKEN", "Bearer late")
    assert await call_once(by_server(by_http), "authorization") == "Bearer late"
    started = Server(command=KB_SCRIPT, env=["KB_TOKEN"])
    assert await call_once(by_server(started), "token") == "Bearer late"


# ── a flow's MCP tools ────────────────────────────────────────────────────────


def mcp_flow(tools: JsonObject, writer: list[str] | None = None) -> Flow:
    raw = waldiez.load(HERE / "flows" / "review.waldiez").flow.to_json()
    put(raw, "tools", tools)
    put(raw, "participants.writer.tools", [*(tools if writer is None else writer)])
    return waldiez.load(raw).flow


def test_a_flow_names_a_server_reaches_a_url_or_starts_a_command(tmp_path: Path) -> None:
    flow = mcp_flow(
        {
            "kb": {"kind": "mcp", "server": "kb"},
            "web": {"kind": "mcp", "url": "http://localhost:1/mcp"},
            "files": {"kind": "mcp", "command": [*KB_COMMAND]},
        }
    )
    made = resolve(flow, folder=tmp_path, named={"kb": Server(command=KB_SCRIPT)})
    assert all(isinstance(t, McpToolset) for t in made.values())


def test_a_server_the_deployment_does_not_name_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    flow = mcp_flow({"kb": {"kind": "mcp", "server": "kb"}})
    with pytest.raises(FlowError) as caught:
        _ = resolve(flow, named={})
    assert [str(p) for p in caught.value.problems] == [
        (
            "/tools/kb/server: no MCP server 'kb' here: the deployment names its servers in the"
            f" file {ENV_VAR} points to"
        )
    ]
    monkeypatch.setenv(ENV_VAR, str(tmp_path / "missing.toml"))
    with pytest.raises(FlowError, match=r"/tools/kb/server: WALDIEZ_MCP_SERVERS=.*missing\.toml"):
        _ = resolve(flow)


def test_mcp_tools_without_the_mcp_package_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tools_load, "available", lambda: False)
    with pytest.raises(FlowError, match=r"pip install 'waldiez\[mcp\]'"):
        _ = resolve(mcp_flow({"kb": {"kind": "mcp", "url": "http://localhost:1/mcp"}}))


def count_words(text: str) -> int:
    return len(text.split())


async def test_opening_connects_every_server_and_checks_the_names() -> None:
    flow = mcp_flow(
        {"kb": {"kind": "mcp", "server": "kb"}, "count": {"kind": "registered", "name": "c"}}
    )
    kb = McpToolset("kb", in_process(), ["shout"])
    toolsets: dict[str, Toolset] = {"kb": kb, "count": FunctionTool.of(count_words, "count")}
    await open_tools(flow, toolsets)
    assert [spec["name"] for spec in kb.specs] == ["shout"]
    await close_tools(toolsets)
    assert kb.specs == []


async def test_a_server_that_fails_to_open_leaves_none_open() -> None:
    flow = mcp_flow({"kb": {"kind": "mcp", "server": "kb"}, "web": {"kind": "mcp", "server": "w"}})
    kb = McpToolset("kb", in_process())
    lacking = McpToolset("web", in_process(), ["whisper"])
    with pytest.raises(FlowError, match="cannot be used") as caught:
        await open_tools(flow, {"kb": kb, "web": lacking})
    assert [str(p) for p in caught.value.problems] == [
        "/tools/web: MCP tool 'web': the server has no tool 'whisper'"
    ]
    assert kb.specs == []


async def test_a_server_several_tools_name_is_connected_once_and_only_if_used(
    tmp_path: Path,
) -> None:
    entry: JsonObject = {"kind": "mcp", "command": [*KB_COMMAND]}
    tools: JsonObject = {f"kb{i}": {**entry, "include": ["shout"]} for i in range(20)}
    flow = mcp_flow(
        {**tools, "token": {**entry, "include": ["token"]}, "all": entry}, ["kb0", "token"]
    )
    made = resolve(flow, folder=tmp_path)
    parts = [t for t in made.values() if isinstance(t, McpPart)]
    assert len(parts) == len(made)
    assert len({id(part.whole) for part in parts}) == 1
    assert [t.specs for t in made.values()] == [[]] * len(made)
    await open_tools(flow, made)
    assert [str(s["name"]) for s in made["token"].specs] == ["token"]
    assert len(made["all"].specs) > 1
    assert await made["kb0"].call("shout", {"text": "a"}) == "A"
    with pytest.raises(ToolError, match="token"):
        _ = await made["kb0"].call("token", {})
    await close_tools(made)
    assert made["all"].specs == []


async def test_a_tool_a_shared_server_lacks_is_named_by_the_tool_that_includes_it() -> None:
    flow = mcp_flow({"kb": {"kind": "mcp", "server": "kb"}, "web": {"kind": "mcp", "server": "kb"}})
    whole = McpToolset("kb", in_process())
    toolsets: dict[str, Toolset] = {
        "kb": McpPart("kb", whole, ["shout"]),
        "web": McpPart("web", whole, ["whisper"]),
    }
    with pytest.raises(FlowError) as caught:
        await open_tools(flow, toolsets)
    assert [str(p) for p in caught.value.problems] == [
        "/tools/web: MCP tool 'web': the server has no tool 'whisper'"
    ]
    assert whole.specs == []


async def test_a_server_no_participant_uses_is_not_connected() -> None:
    flow = mcp_flow(
        {"kb": {"kind": "mcp", "server": "kb"}, "x": {"kind": "mcp", "server": "x"}}, ["kb"]
    )

    def unreachable() -> Client:
        msg = "it is not to be connected"
        raise AssertionError(msg)

    kb, unused = McpToolset("kb", in_process()), McpToolset("x", unreachable)
    await open_tools(flow, {"kb": kb, "x": unused})
    assert (kb.specs == [], unused.specs == []) == (False, True)
    await close_tools({"kb": kb, "x": unused})


async def test_names_two_servers_both_offer_are_refused_once_listed() -> None:
    flow = mcp_flow({"a": {"kind": "mcp", "server": "kb"}, "b": {"kind": "mcp", "server": "kb"}})
    a = McpToolset("a", in_process(), ["shout"])
    b = McpToolset("b", in_process(), ["shout"])
    with pytest.raises(FlowError) as caught:
        await open_tools(flow, {"a": a, "b": b})
    assert [str(p) for p in caught.value.problems] == [
        "/participants/writer/tools/1: 'shout' is offered by 'a' too"
    ]
    assert a.specs == b.specs == []


async def test_anything_else_going_wrong_while_opening_is_raised_as_is() -> None:
    @dataclass
    class Faulty(McpToolset):
        @override
        async def open(self) -> None:
            msg = "not a connection problem"
            raise RuntimeError(msg)

    flow = mcp_flow({"kb": {"kind": "mcp", "server": "kb"}, "x": {"kind": "mcp", "server": "x"}})
    kb = McpToolset("kb", in_process())
    with pytest.raises(RuntimeError, match="not a connection problem"):
        await open_tools(flow, {"kb": kb, "x": Faulty("x", in_process())})
    assert kb.specs == []
