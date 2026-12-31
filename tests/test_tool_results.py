# SPDX-License-Identifier: Apache-2.0
"""What a tool returns, and how its function is run: in waldiez, and in exported code."""

import asyncio
import threading
from collections.abc import Awaitable, Callable

import pytest
from mcp.types import (
    BlobResourceContents,
    CallToolResult,
    ContentBlock,
    EmbeddedResource,
    ImageContent,
    ResourceLink,
    TextContent,
    TextResourceContents,
)
from pydantic import JsonValue

from tests import annotated
from tests.conftest import PATIENCE
from waldiez.engine.tools import ToolError
from waldiez.export._workflow import parts, servers
from waldiez.tools import calling, mcp
from waldiez.tools.function import FunctionTool

InAThread = Callable[[Callable[[], object]], Awaitable[object]]
threads = pytest.mark.parametrize(
    "in_a_thread", [calling.in_a_thread, parts.in_a_thread], ids=["waldiez", "code"]
)


@threads
async def test_functions_that_never_return_take_no_thread_from_the_rest(
    in_a_thread: InAThread,
) -> None:
    release = threading.Event()
    hung = [asyncio.ensure_future(in_a_thread(release.wait)) for _ in range(40)]
    async with asyncio.timeout(PATIENCE):
        assert await asyncio.to_thread(lambda: 1) == 1
        assert await in_a_thread(lambda: threading.current_thread().daemon) is True
    _ = hung[0].cancel()
    release.set()
    done = await asyncio.gather(*hung, return_exceptions=True)
    assert done[1:] == [True] * 39
    assert isinstance(done[0], asyncio.CancelledError)


@threads
def test_a_function_that_outlives_its_loop_is_let_go(in_a_thread: InAThread) -> None:
    release, over = threading.Event(), threading.Event()

    def slow() -> None:
        _ = release.wait(PATIENCE)
        over.set()

    async def gives_up() -> None:
        with pytest.raises(TimeoutError):
            _ = await asyncio.wait_for(asyncio.ensure_future(in_a_thread(slow)), 0.01)

    asyncio.run(gives_up())
    release.set()
    assert over.wait(PATIENCE)


def looped() -> list[object]:
    """A list in itself."""
    found: list[object] = []
    found.append(found)
    return found


@pytest.mark.parametrize(
    "value", [float("nan"), {"rain": [float("inf")]}, b"\xff", looped()], ids=str
)
async def test_what_is_not_json_is_told_to_the_model(value: object) -> None:
    def gives() -> object:
        return value

    kind = type(value).__name__
    with pytest.raises(ToolError, match=f"^it returned a {kind} that is not JSON"):
        _ = await FunctionTool.of(gives, "gives").call("gives", {})
    with pytest.raises(ValueError, match=r"."):
        _ = await parts.call(gives, {})


async def test_types_that_are_only_names_are_read_where_they_were_written() -> None:
    tool = FunctionTool.of(annotated.answer, "answer")
    assert await tool.call("answer", {"mood": "calm", "times": 2}) == "calmcalm"
    with pytest.raises(ToolError, match="mood: Input should be 'calm' or 'cross'"):
        _ = await tool.call("answer", {"mood": "glad"})
    assert await FunctionTool.of(annotated.price, "price").call("price", {"times": 1}) == 1


NOTES = "file:///notes.txt"
TEXT = TextContent(type="text", text="1 file")
FILE = EmbeddedResource(type="resource", resource=TextResourceContents(uri=NOTES, text="bees"))
BYTES = EmbeddedResource(type="resource", resource=BlobResourceContents(uri=NOTES, blob="AA=="))
LINK = ResourceLink(type="resource_link", name="notes", uri=NOTES)
IMAGE = ImageContent(type="image", data="AA==", mime_type="image/png")


@pytest.mark.parametrize("read", [mcp.returned, servers.returned], ids=["waldiez", "code"])
@pytest.mark.parametrize(
    ("content", "structured", "told"),
    [
        ([TEXT, FILE], None, "1 file\nbees"),
        ([BYTES], None, f"(a file that is not text, not shown: {NOTES})"),
        ([LINK], None, f"notes: {NOTES}"),
        ([IMAGE], None, "(an image, not shown)"),
        ([IMAGE], {"width": 1}, {"width": 1}),
        ([TextContent(type="text", text='{"n": 1}')], {"n": 2}, {"n": 1}),
        ([], {"n": 2}, {"n": 2}),
        ([], None, None),
    ],
)
def test_nothing_a_server_returns_is_left_out_unsaid(
    read: Callable[[CallToolResult], JsonValue],
    content: list[ContentBlock],
    structured: dict[str, object] | None,
    told: JsonValue,
) -> None:
    assert read(CallToolResult(content=content, structured_content=structured)) == told
