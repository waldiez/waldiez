# SPDX-License-Identifier: Apache-2.0
"""The box typed in under a notebook's cell: one line read at a time, whichever run asks."""

import asyncio
import builtins
import threading
import time
from typing import final

import pytest

from tests.conftest import PATIENCE
from waldiez.engine.native import Question
from waldiez.notebook import CellOperator
from waldiez.typing_box import next_line, typed_line

WORDS = Question("Why?", (), "", timeout_s=None)


def reading() -> int:
    """How many threads read a line now."""
    return sum(thread.name == "waldiez-typing" for thread in threading.enumerate())


@final
class Kernel:
    """A kernel's `input`, as ipykernel has it: it waits for a line, looking for an interrupt."""

    def __init__(self) -> None:
        """One nothing was typed at yet."""
        self.stdin_socket = object()
        self.lines: list[str] = []
        self.prompts: list[str] = []

    def raw_input(self, prompt: str) -> str:
        self.prompts.append(prompt)
        while self.lines == []:
            time.sleep(0.002)
        return self.lines.pop(0)


async def until_asked(kernel: Kernel, times: int) -> None:
    async with asyncio.timeout(PATIENCE):
        while len(kernel.prompts) < times:  # noqa: ASYNC110  # nothing else says it asked
            await asyncio.sleep(0.005)


async def test_a_question_interrupted_in_a_kernel_leaves_no_thread_taking_the_next_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kernel = Kernel()
    monkeypatch.setattr(builtins, "input", kernel.raw_input)
    asking = asyncio.ensure_future(CellOperator().ask(WORDS))
    await until_asked(kernel, 1)
    _ = asking.cancel()
    with pytest.raises(asyncio.CancelledError):
        _ = await asking
    async with asyncio.timeout(PATIENCE):
        while reading() > 0:  # noqa: ASYNC110  # nothing else says it ended
            await asyncio.sleep(0.005)
    kernel.lines.append("mine")
    assert typed_line("a cell's own: ") == "mine"
    kernel.lines.append("next")
    assert await CellOperator().ask(WORDS) == "next"  # another run's operator: a box of its own


async def test_two_runs_asking_at_once_are_typed_to_one_after_the_other(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kernel = Kernel()
    monkeypatch.setattr(builtins, "input", kernel.raw_input)
    asking = [asyncio.ensure_future(CellOperator().ask(WORDS)) for _ in range(3)]
    await until_asked(kernel, 1)
    await asyncio.sleep(0.02)
    assert (len(kernel.prompts), reading()) == (1, 1)
    kernel.lines.extend(["one", "two", "three"])
    async with asyncio.timeout(PATIENCE):
        assert sorted(await asyncio.gather(*asking)) == ["one", "three", "two"]


async def test_a_question_interrupted_as_its_line_is_typed_stops_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kernel = Kernel()
    monkeypatch.setattr(builtins, "input", kernel.raw_input)
    asking = asyncio.ensure_future(next_line(typed_line, "? ", kernel.prompts.append))
    await until_asked(kernel, 1)
    kernel.lines.append("late")
    deadline = time.monotonic() + PATIENCE
    while reading() > 0 and time.monotonic() < deadline:
        time.sleep(0.002)  # noqa: ASYNC251  # the loop must not hear of the line before the cancel
    _ = asking.cancel()
    with pytest.raises(asyncio.CancelledError):
        _ = await asking
