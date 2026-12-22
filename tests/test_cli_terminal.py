# SPDX-License-Identifier: Apache-2.0
"""The terminal's reader: a line when it is there, the loop running; a thread on Windows."""

import asyncio
import io
import os
import subprocess
import sys
import threading
import time
from typing import cast

import pytest
from typing_extensions import override

import waldiez.cli.terminal
from waldiez.cli.terminal import ThreadedLines, read_line


async def test_a_line_is_read_when_it_is_there(monkeypatch: pytest.MonkeyPatch) -> None:
    readable, writable = os.pipe()
    with os.fdopen(readable) as stream, os.fdopen(writable, "w") as writer:
        monkeypatch.setattr(sys, "stdin", stream)
        reading = asyncio.create_task(read_line("? "))
        await asyncio.sleep(0.01)
        assert not reading.done()  # the loop runs while it waits
        _ = writer.write("yes\n")
        writer.flush()
        assert await reading == "yes\n"


async def test_lines_that_arrive_together_are_read_one_at_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    readable, writable = os.pipe()
    with os.fdopen(readable) as stream:
        monkeypatch.setattr(sys, "stdin", stream)
        with os.fdopen(writable, "w") as writer:
            _ = writer.write("first\nsecond\nno end")
            writer.flush()
            # Open still, with nothing more in it: what waits for more would wait for ever.
            async with asyncio.timeout(5):
                assert [await read_line(""), await read_line("")] == ["first\n", "second\n"]
        assert [await read_line(""), await read_line("")] == ["no end", ""]


async def test_on_windows_a_line_is_read_in_a_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    async def watched(_fd: int) -> None:
        raise AssertionError  # never: its loops do not watch pipes

    readable, writable = os.pipe()
    with os.fdopen(readable) as stream, os.fdopen(writable, "w") as writer:
        monkeypatch.setattr(sys, "stdin", stream)
        monkeypatch.setattr(waldiez.cli.terminal, "_something_to_read", watched)
        monkeypatch.setattr(sys, "platform", "win32")
        _ = writer.write("yes\n")
        writer.flush()
        assert await read_line("? ") == "yes\n"


async def test_on_windows_a_line_after_a_timeout_is_the_next_question_s(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    readable, writable = os.pipe()
    with os.fdopen(readable) as stream, os.fdopen(writable, "w") as writer:
        monkeypatch.setattr(sys, "stdin", stream)
        monkeypatch.setattr(sys, "platform", "win32")
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.05):
                _ = await read_line("? ")
        _ = writer.write("late\n")  # no one asking: kept
        writer.flush()
        assert await read_line("? ") == "late\n"
        asking = asyncio.create_task(read_line("? "))
        await asyncio.sleep(0.01)  # asked before it comes, of the same reader
        _ = writer.write("next\n")
        writer.flush()
        assert await asking == "next\n"


class _Held(io.StringIO):
    """Gives its next line only once let go."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.go: threading.Event = threading.Event()

    @override
    def readline(self, size: int = -1, /) -> str:
        _ = self.go.wait(5)
        return super().readline(size)


async def test_a_line_that_comes_as_the_time_runs_out_is_kept() -> None:
    held = _Held("just then\n")
    lines = ThreadedLines(held)
    asked = asyncio.create_task(lines.line())
    await asyncio.sleep(0.01)  # waiting for it, its reader started
    held.go.set()
    time.sleep(0.2)  # noqa: ASYNC251  # the loop held on purpose: the line read, its wake queued
    _ = asked.cancel()
    assert await lines.line() == "just then\n"
    assert [await lines.line(), await lines.line()] == ["", ""]  # its end, for every ask


async def test_a_stream_closed_under_its_reader_is_at_its_end() -> None:
    class Closed(io.StringIO):
        @override
        def readline(self, size: int = -1, /) -> str:
            raise ValueError

    assert await ThreadedLines(Closed()).line() == ""


def test_a_question_that_timed_out_does_not_hold_the_program_at_its_end() -> None:
    script = """
import asyncio, sys
from waldiez.cli.terminal import read_line

async def main():
    # Only in the loop: what is imported, and asyncio choosing its loop, look too.
    sys.platform = "win32"
    try:
        async with asyncio.timeout(0.05):
            await read_line("? ")
    except TimeoutError:
        print("timed out")

asyncio.run(main())
"""
    with subprocess.Popen(  # noqa: S603  # this Python, on a script of this test's
        [sys.executable, "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as program:
        # The input stays open (not communicate, which closes it): a reader holding the
        # program would wait for it.
        assert program.wait(timeout=30) == 0
        assert program.stdout is not None
        out = cast("str", program.stdout.read())
        assert out.strip().endswith("timed out")
