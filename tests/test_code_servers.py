# SPDX-License-Identifier: Apache-2.0
"""The MCP servers of exported code: connected once in a run, and again when lost."""

import asyncio
import json
import sys
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

import psutil  # pyrefly: ignore[untyped-import]
import pytest
from langchain import agents
from langchain_core.messages import AIMessage

from tests.ag2_scripted import Line, Scripted, scripted
from tests.conftest import HERE, put
from tests.flow_code import CODE, Code, imported
from tests.langchain_scripted import Chat
from tests.test_ag2 import doc
from tests.test_mcp import kb_url
from tests.test_mcp_lost import until
from waldiez.export import export
from waldiez.export._workflow import kept
from waldiez.export._workflow.kept import KEPT, Kept, for_a_run
from waldiez.export._workflow.langgraph.toolkits import Toolkit
from waldiez.export._workflow.servers import Server, ServerError
from waldiez.flow.model import JsonObject

if TYPE_CHECKING:
    from waldiez.engine.engines import EngineName

__all__ = ["kb_url"]  # its fixture

COUNTING = (sys.executable, str(HERE / "mcp_counting.py"))


@pytest.fixture(name="code", params=CODE)
def _code(request: pytest.FixtureRequest) -> Code:
    """The code of each framework."""
    return Code(cast("EngineName", request.param))


def counting(*included: str) -> JsonObject:
    """The writer twice, on a server that counts."""
    raw = doc({"transitions": [], "default": {"kind": "stay"}}, max_turns=2)
    t: JsonObject = {"kind": "mcp", "command": [*COUNTING]}
    put(raw, "tools", {"t": t if included == () else {**t, "include": [*included]}})
    put(raw, "participants.writer.tools", ["t"])
    return raw


def told(script: Scripted) -> list[JsonObject]:
    """What the server told the model, of all its calls."""
    results = [m for call in script.calls for m in call[-1:] if m["role"] == "tool"]
    return [cast("JsonObject", json.loads(str(m["content"]))) for m in results]


async def test_a_run_connects_to_a_server_once_and_leaves_none_behind(
    code: Code, tmp_path: Path
) -> None:
    call: Line = {"text": "", "calls": [["count", {}]]}
    run = scripted(counting(), {"writer": [call, call, "two", call, "three"]})
    events = await code.run(run, tmp_path / "out", {"text": "x"})
    assert events[-1]["outcome"] == "success"
    found = told(run.llms["writer"])
    assert [each["count"] for each in found] == [1, 2, 3]
    pid = cast("int", found[0]["pid"])
    await until(lambda: not psutil.pid_exists(pid))


async def test_a_server_that_left_is_started_again(code: Code, tmp_path: Path) -> None:
    lines: list[Line] = [
        {"text": "", "calls": [["count", {}]]},
        {"text": "", "calls": [["leave", {}]]},
        {"text": "", "calls": [["count", {}]]},
        "back",
    ]
    run = scripted(counting(), {"writer": lines})
    events = await code.run(run, tmp_path / "out", {"text": "x"})
    assert events[-1]["outcome"] == "success"
    calls = run.llms["writer"].calls
    assert calls[2][-1].get("is_error") is True or "rror" in str(calls[2][-1]["content"])
    assert json.loads(str(calls[3][-1]["content"]))["count"] == 1


async def test_a_tool_the_server_has_not_stops_the_run(code: Code, tmp_path: Path) -> None:
    run = scripted(counting("nope"), {"writer": ["x"]})
    folder = export(run.flow.to_json(), tmp_path / "out", engine=code.engine).folder
    with (
        imported(folder, run.llms, code.engine) as flow,
        pytest.raises(LookupError, match="the MCP server t has no tool 'nope'"),
    ):
        _ = await flow.run({"text": "x"})


async def test_what_breaks_beside_a_server_does_not_lose_it(kb_url: str) -> None:
    server = Server("kb", url=kb_url, include=("broken",))
    async with for_a_run():
        async with server.connected() as first:
            pass
        with pytest.raises(ServerError, match="broken"):
            _ = await server.call()
        with pytest.raises(ZeroDivisionError):
            async with server.connected():
                _ = int("1") // int("0")
        async with server.connected() as again:
            assert again is first
    assert KEPT.get() is None


async def test_one_that_cannot_be_connected_to_is_tried_again() -> None:
    tries: list[int] = []

    @asynccontextmanager
    async def connect() -> AsyncGenerator[object]:
        tries.append(1)
        if len(tries) == 1:
            msg = "not up yet"
            raise ConnectionError(msg)
        yield "up"

    held = Kept()
    with pytest.raises(ConnectionError, match="not up yet"):
        _ = await held.get("kb", connect)
    await asyncio.sleep(0)
    assert [await held.get("kb", connect), await held.get("kb", connect)] == ["up", "up"]
    await held.drop("kb")
    await held.drop("kb")  # none: nothing to do
    assert await held.get("kb", connect) == "up"
    await held.close()
    assert len(tries) == 3  # noqa: PLR2004  # the first, the next, and after the drop


async def test_what_goes_wrong_as_a_server_leaves_is_let_go() -> None:
    @asynccontextmanager
    async def connect() -> AsyncGenerator[object]:
        yield "up"
        msg = "it broke as it left"
        raise ConnectionError(msg)

    held = Kept()
    assert await held.get("kb", connect) == "up"
    await held.close()


async def test_a_run_waits_only_so_long_for_a_server_to_come_or_leave(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ended: list[str] = []

    @asynccontextmanager
    async def slow(name: str, *, comes: bool) -> AsyncGenerator[object]:
        try:
            if not comes:
                _ = await asyncio.Event().wait()
            yield name
            _ = await asyncio.Event().wait()  # it does not leave
        finally:
            ended.append(name)

    monkeypatch.setattr(kept, "CLOSE_S", 0.01)
    held = Kept()
    assert await held.get("stays", lambda: slow("stays", comes=True)) == "stays"
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.01):
            _ = await held.get("silent", lambda: slow("silent", comes=False))
    await held.close()
    await asyncio.sleep(0)
    assert sorted(ended) == ["silent", "stays"]


class Invoked(Protocol):
    """An agent, as LangChain's own users ask it."""

    def invoke(self, given: dict[str, object], /) -> dict[str, list[AIMessage]]:
        """Its messages, the reply last."""
        ...


def test_a_langchain_agent_with_a_server_may_be_asked_with_invoke() -> None:
    def shout(text: str) -> str:
        """Say it loudly."""
        return text.upper()

    script = Scripted(
        [
            {"text": "", "calls": [["count", {}]]},
            {"text": "", "calls": [["shout", {"text": "hi"}]]},
            "done",
        ]
    )
    server = Server("t", command=COUNTING, include=("count",))
    make = cast("Callable[..., Invoked]", agents.create_agent)
    agent = make(Chat(script=script), [shout], middleware=[Toolkit(server)])
    reply = agent.invoke({"messages": [{"role": "user", "content": "go"}]})
    assert reply["messages"][-1].content == "done"
    assert script.offered[0] == ["shout", "count"]
    results = [str(call[-1]["content"]) for call in script.calls[1:]]
    assert cast("JsonObject", json.loads(results[0]))["count"] == 1
    assert results[1] == "HI"
