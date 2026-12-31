# SPDX-License-Identifier: Apache-2.0
"""An MCP server's tools under names every model takes, and what they return cut to a size."""

import asyncio
import sys
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from mcp import Client

from tests import mcp_dotted
from tests.ag2_scripted import Line, scripted
from tests.conftest import HERE, put
from tests.flow_code import CODE, Code
from tests.test_ag2 import doc
from waldiez.tools import ToolError
from waldiez.tools.mcp import McpConnectError, McpPart, McpToolset

if TYPE_CHECKING:
    from waldiez.engine.engines import EngineName
    from waldiez.flow.model import JsonObject

CUT = "(cut here: 5 more characters are not shown)"


async def test_a_tool_is_offered_under_a_name_every_model_takes() -> None:
    web = McpToolset("web", lambda: Client(mcp_dotted.server))
    await web.open()
    assert [spec["name"] for spec in web.specs] == ["web_search", "web_dump"]
    assert await web.call("web_search", {"query": "bees"}) == "about bees"
    with pytest.raises(ToolError, match=r"there is no tool 'web\.search' here"):
        _ = await web.call("web.search", {"query": "bees"})
    dumped = str(await web.call("web_dump", {}))
    assert dumped.endswith(f"x\n\n{CUT}")
    part = McpPart("one", web, ["web.search"])  # the flow names it as the server does
    part.check()
    assert [spec["name"] for spec in part.specs] == ["web_search"]
    with pytest.raises(McpConnectError, match=r"web\.nope"):
        McpPart("two", web, ["web.nope"]).check()
    await web.close()


async def test_a_call_cancelled_from_within_is_one_that_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = asyncio.Event()

    async def call_tool(name: str, arguments: Mapping[str, object]) -> object:
        if arguments != {}:
            raise asyncio.CancelledError
        started.set()
        return await asyncio.sleep(60, name)

    @asynccontextmanager
    async def connect() -> AsyncGenerator[Client]:
        async with Client(mcp_dotted.server) as client:
            monkeypatch.setattr(client, "call_tool", call_tool)
            yield client

    web = McpToolset("web", connect)
    await web.open()
    with pytest.raises(ToolError, match="it was cancelled"):
        _ = await web.call("web_search", {"query": "bees"})
    task = asyncio.create_task(web.call("web_dump", {}))
    _ = await started.wait()
    _ = task.cancel()
    with pytest.raises(asyncio.CancelledError):  # the run's own: it stops
        _ = await task
    await web.close()


@pytest.mark.parametrize("engine", CODE)
async def test_exported_code_offers_them_so_too(engine: "EngineName", tmp_path: Path) -> None:
    raw = doc({"transitions": [], "default": {"kind": "terminate", "reason": "x"}})
    command = cast("JsonObject", {"command": [sys.executable, str(HERE / "mcp_dotted.py")]})
    put(raw, "tools", {"t": {"kind": "mcp", **command, "include": ["web.search", "web.dump"]}})
    put(raw, "participants.writer.tools", ["t"])
    lines: list[Line] = [
        {"text": "", "calls": [["web_search", {"query": "bees"}]]},
        {"text": "", "calls": [["web_dump", {}]]},
        "done",
    ]
    run = scripted(raw, {"writer": lines})
    events = await Code(engine).run(run, tmp_path / "out", {"text": "x"})
    assert events[-1]["outcome"] == "success"
    writer = run.llms["writer"]
    assert writer.offered[0] == ["web_search", "web_dump"]
    assert "about bees" in str(writer.calls[1][-1]["content"])
    assert CUT in str(writer.calls[2][-1]["content"])
