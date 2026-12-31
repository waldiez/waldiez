# SPDX-License-Identifier: Apache-2.0
"""MCP servers that go away, never answer, or are slow to leave: started programs, real ones."""

import asyncio
import sys
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path

import psutil  # pyrefly: ignore[untyped-import]
import pytest
from mcp import Client

from tests.conftest import HERE, PATIENCE
from waldiez.tools import ToolError
from waldiez.tools import mcp as tools_mcp
from waldiez.tools.mcp import Connector, McpConnectError, McpToolset, by_command

#: A server whose process id can be asked for, and that can be told to exit in a call.
MORTAL = """
import os
from mcp.server.mcpserver import MCPServer
server = MCPServer("mortal")
@server.tool()
def pid() -> int:
    return os.getpid()
@server.tool()
def die() -> str:
    os._exit(1)
@server.tool()
def refuse() -> str:
    raise RuntimeError("no")
server.run()
"""
#: The same, but it does not leave when its input ends.
STAYS = MORTAL + "\nimport time\ntime.sleep(120)\n"


def script(folder: Path, text: str) -> list[str]:
    path = folder / "server.py"
    _ = path.write_text(text, "utf-8")
    return [sys.executable, str(path)]


def silent(folder: Path) -> list[str]:
    return [sys.executable, str(HERE / "mcp_silent.py"), str(folder / "pid")]


async def until(met: Callable[[], bool]) -> None:
    async with asyncio.timeout(PATIENCE):
        while not met():  # noqa: ASYNC110  # another process: nothing to wait on
            await asyncio.sleep(0.02)


async def started(folder: Path) -> int:
    """The process id a silent server noted."""
    noted = folder / "pid"
    await until(lambda: noted.is_file() and noted.read_text("utf-8") != "")
    return int(noted.read_text("utf-8"))


async def test_a_server_that_exits_is_started_again_at_the_next_call(tmp_path: Path) -> None:
    mortal = McpToolset("m", by_command(script(tmp_path, MORTAL)))
    await mortal.open()
    first = await mortal.call("pid", {})
    offered = mortal.specs
    with pytest.raises(ToolError):  # the call it went down in: not sent again
        _ = await mortal.call("die", {})
    again = await asyncio.gather(mortal.call("pid", {}), mortal.call("pid", {}))
    assert again[0] == again[1] != first  # one new server for both calls
    assert mortal.specs == offered
    await mortal.close()


async def test_a_failed_call_to_a_server_that_still_answers_does_not_restart_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mortal = McpToolset("m", by_command(script(tmp_path, MORTAL)))
    await mortal.open()
    first = await mortal.call("pid", {})

    async def bad(*_call: object) -> None:
        msg = "one bad answer"
        raise ValueError(msg)

    with monkeypatch.context() as patched:
        patched.setattr(Client, "call_tool", bad)
        with pytest.raises(ToolError, match="one bad answer"):
            _ = await mortal.call("pid", {})
    assert await mortal.call("pid", {}) == first
    await mortal.close()


async def test_a_server_that_cannot_be_started_again_is_tried_now_and_then(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real, broken = by_command(script(tmp_path, MORTAL)), by_command([sys.executable, "-c", ""])
    connects: list[Connector] = [real, broken, real]
    tries: list[int] = []

    def connect() -> AbstractAsyncContextManager[Client]:
        tries.append(1)
        return connects[len(tries) - 1]()

    mortal = McpToolset("m", connect)
    await mortal.open()
    with pytest.raises(ToolError):
        _ = await mortal.call("die", {})
    for _ in range(3):  # tried once: the others are told what that one was
        with pytest.raises(ToolError, match="MCP tool 'm': cannot connect"):
            _ = await mortal.call("pid", {})
    assert tries == [1, 1]
    monkeypatch.setattr(mortal, "_retry_at", 0.0)
    assert isinstance(await mortal.call("pid", {}), int)
    await mortal.close()


async def test_a_server_that_never_answers_is_given_up_and_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tools_mcp, "CONNECT_S", 3.0)
    quiet = McpToolset("q", by_command(silent(tmp_path)))
    with pytest.raises(McpConnectError, match="did not list its tools within 3s"):
        await quiet.open()
    pid = await started(tmp_path)
    await until(lambda: not psutil.pid_exists(pid))


@pytest.mark.parametrize("how", ["cancelled", "closed"])
async def test_stopping_while_it_connects_ends_the_server(tmp_path: Path, how: str) -> None:
    quiet = McpToolset("q", by_command(silent(tmp_path)))
    opening = asyncio.create_task(quiet.open())
    pid = await started(tmp_path)
    if how == "closed":
        await quiet.close()
        with pytest.raises(McpConnectError, match="closed while its server was being connected"):
            await opening
    else:
        _ = opening.cancel()
        with pytest.raises(asyncio.CancelledError):
            await opening
    await until(lambda: not psutil.pid_exists(pid))
    await quiet.close()  # nothing is left of it


async def test_a_second_stop_while_a_server_leaves_does_not_leave_it_running(
    tmp_path: Path,
) -> None:
    stays = McpToolset("s", by_command(script(tmp_path, STAYS)))
    await stays.open()
    pid = await stays.call("pid", {})
    assert isinstance(pid, int)
    closing = asyncio.create_task(stays.close())
    for _ in range(2):
        await asyncio.sleep(0.1)
        _ = closing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await closing
    await until(lambda: not psutil.pid_exists(pid))  # Windows says so a little later


async def test_a_server_that_will_not_leave_is_not_waited_for_for_ever(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(tools_mcp, "CLOSE_S", 0.05)

    async def stubborn() -> None:
        await asyncio.sleep(PATIENCE)

    task = asyncio.create_task(stubborn(), name="mcp:s")
    await tools_mcp._left(task)  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    assert "mcp:s: its server has not left after 0.05s" in caplog.text
