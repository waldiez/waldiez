# SPDX-License-Identifier: Apache-2.0
"""The terminal's reader: a line when it is there, the loop running; a thread on Windows."""

import asyncio
import os
import sys

import pytest

import waldiez.cli.terminal
from waldiez.cli.terminal import read_line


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
