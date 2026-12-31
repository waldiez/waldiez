# SPDX-License-Identifier: Apache-2.0
"""The box a person types in under a notebook's cell, read a line at a time.

A line is read in a thread, so the loop goes on meanwhile. The notebook has one box
for all its cells: two threads reading it at once take each other's lines (and
can end the kernel), so one line at a time is read here, whichever run asks.

A question may end with its box open: it timed out, or its cell was interrupted.
In a Jupyter kernel its thread is then stopped, so the next box (a question's, or a
cell's own ``input()``) is the only one. A thread reading a line elsewhere cannot
be stopped: the next question takes the line typed there.
"""

import asyncio
import builtins
import contextvars
import ctypes
import threading
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass

#: Reads one line the person types, after showing the prompt (``input``): it blocks.
LineReader = Callable[[str], str]


def typed_line(prompt: str) -> str:
    """What is typed at ``input`` as it is now: a kernel puts its own in its place in each cell."""
    return builtins.input(prompt)


@dataclass(eq=False)
class _Box:
    """A line being read, and whether a question still waits for it."""

    line: Future[str]
    thread: threading.Thread
    #: Whether its thread can be stopped: a kernel's reading looks for an interrupt as it waits.
    stoppable: bool
    waited: bool = True


#: The boxes last opened, by what reads them.
_boxes: dict[LineReader, _Box] = {}


async def next_line(read: LineReader, prompt: str, say: Callable[[str], None]) -> str:
    """The next line typed; ``say`` tells the prompt when a box already open is used."""
    box = _boxes.get(read)
    while box is not None and box.waited and not box.line.done():
        _ = await asyncio.wait([asyncio.wrap_future(box.line)])  # another run's question first
        box = _boxes.get(read)
    if box is None or box.line.done():
        # One left done was typed after its question ended: not this one's answer.
        box = _opened(read, prompt)
        _boxes[read] = box
    else:
        box.waited = True
        say(prompt)  # the box left open still says what was asked before
    try:
        return await asyncio.shield(asyncio.wrap_future(box.line))
    except asyncio.CancelledError:
        box.waited = False
        if box.stoppable:
            _stop(box)
        raise


def _opened(read: LineReader, prompt: str) -> _Box:
    line: Future[str] = Future()
    context = contextvars.copy_context()  # a kernel knows by it which cell asks

    def reading() -> None:
        try:
            typed = context.run(read, prompt)
        except BaseException as problem:  # noqa: BLE001  # whoever waits for the line is told
            line.set_exception(problem)
        else:
            line.set_result(typed)

    source = builtins.input if read is typed_line else read
    thread = threading.Thread(target=reading, name="waldiez-typing", daemon=True)
    thread.start()
    # A Jupyter kernel's own `input` is a method of the kernel, which has the box's socket.
    kernel: object = getattr(source, "__self__", None)
    return _Box(line, thread, stoppable=hasattr(kernel, "stdin_socket"))


def _stop(box: _Box) -> None:
    """Interrupt the box's thread, as the kernel does its own when a cell is interrupted."""
    if box.thread.ident is not None and not box.line.done():
        ctypes.pythonapi.PyThreadState_SetAsyncExc(
            ctypes.c_ulong(box.thread.ident), ctypes.py_object(KeyboardInterrupt)
        )


__all__ = ["LineReader", "next_line", "typed_line"]
