# SPDX-License-Identifier: Apache-2.0
"""The terminal side of ``waldiez run``: a run's events shown, a person asked, a pause stepped.

A line is read without holding the event loop (`read_line`), so a person's
``timeout_s`` ends the wait as it does on wactorz, and the run goes on.
"""

import asyncio
import json
import os
import sys
import threading
from collections import deque
from collections.abc import Awaitable, Callable, Generator
from contextlib import contextmanager, redirect_stdout, suppress
from dataclasses import dataclass
from typing import Literal, TextIO
from weakref import WeakKeyDictionary

import typer
from pydantic import JsonValue

from waldiez.engine.debug import Snapshot, Stepper
from waldiez.engine.native import Question
from waldiez.flow.model import JsonObject
from waldiez.telling import (
    NOT_A_STEP,
    PAUSE_PROMPT,
    answer_of,
    answer_prompt,
    event_lines,
    not_an_option,
    pause_line,
    plain,
    question_lines,
    step_of,
)

#: Reads one line the person types, after showing the prompt; "" at the end of input.
LineReader = Callable[[str], Awaitable[str]]


class StoppedError(Exception):
    """The person stopped a debug run at a pause."""

    def __init__(self) -> None:
        """The error, said as the run's end."""
        super().__init__("stopped at a pause")


class NoInputError(EOFError):
    """The input ended while a person was being asked."""

    def __init__(self) -> None:
        """The error, said as the run's end."""
        super().__init__("the input ended before the question was answered")


async def read_line(prompt: str) -> str:
    """One line from standard input, read when it is there, so the loop runs meanwhile.

    A stream with no file behind it (a test's), or one on Windows, whose loops watch
    sockets only (a pipe may be taken, then block the loop), is read in a thread instead
    (`ThreadedLines`).
    """
    typer.echo(prompt, nl=False)
    stream = sys.stdin
    if sys.platform == "win32":
        return await _threaded(stream).line()
    unread = _UNREAD.setdefault(stream, bytearray())
    while b"\n" not in unread:
        try:
            fd = stream.fileno()
            await _something_to_read(fd)
        except (OSError, ValueError, NotImplementedError):  # io.UnsupportedOperation is both
            return await _threaded(stream).line()
        more = os.read(fd, 65536)
        if more == b"":  # its end: what is left is the last line
            break
        unread += more
    line, newline, rest = unread.partition(b"\n")
    unread[:] = rest
    return (line + newline).decode(stream.encoding, "replace")


def forget_typed() -> None:
    """Drop what was typed at a terminal before it was asked for: it answers something else.

    What a pipe or a file holds stays: those are answers given ahead.
    """
    stream = sys.stdin
    if not stream.isatty():
        return
    _ = _UNREAD.pop(stream, None)
    if stream in _THREADED:
        _THREADED[stream].forget()
    if sys.platform != "win32":
        import termios  # noqa: PLC0415  # not on Windows

        with suppress(termios.error):  # it has just gone
            termios.tcflush(stream, termios.TCIFLUSH)


#: What was read of a stream past the line asked for: several may arrive at once, and a line
#: the stream itself held would not wake whoever waits for the next.
_UNREAD: WeakKeyDictionary[TextIO, bytearray] = WeakKeyDictionary()


class ThreadedLines:
    """A stream's lines, read by one thread of its own and kept for whoever asks for one.

    One thread for the stream, not one a line: a question whose time runs out leaves
    no reader behind to take the next line typed, nor to hold the program at its end
    (the thread is a daemon). The line is kept for the next question instead.
    """

    def __init__(self, stream: TextIO) -> None:
        """Nothing is read before the first line is asked for."""
        self._stream: TextIO = stream
        self._lock: threading.Lock = threading.Lock()
        self._kept: deque[str] = deque()
        self._waiting: asyncio.Future[None] | None = None
        self._reading: bool = False

    async def line(self) -> str:
        """The next line; "" at the end of the stream."""
        loop = asyncio.get_running_loop()
        while True:
            with self._lock:
                if len(self._kept) > 0:
                    first = self._kept[0]
                    if first != "":  # the end stays, for every later ask
                        _ = self._kept.popleft()
                    return first
                waiting: asyncio.Future[None] = loop.create_future()
                self._waiting = waiting
                if not self._reading:
                    self._reading = True
                    threading.Thread(target=self._read, daemon=True).start()
            try:
                await waiting
            finally:
                with self._lock:
                    self._waiting = None

    def forget(self) -> None:
        """Drop the lines kept, but for the end."""
        with self._lock:
            self._kept = deque(line for line in self._kept if line == "")

    def _read(self) -> None:
        line = "\n"
        while line != "":
            try:
                line = self._stream.readline()
            except (OSError, ValueError):  # closed under it: its end
                line = ""
            with self._lock:
                self._kept.append(line)
                waiting = self._waiting
            if waiting is not None:
                with suppress(RuntimeError):  # its loop is closed: the line is kept
                    _ = waiting.get_loop().call_soon_threadsafe(_wake, waiting)


def _wake(waiting: asyncio.Future[None]) -> None:
    """Tell ``waiting`` a line came, unless it stopped waiting (its time ran out)."""
    if not waiting.done():
        waiting.set_result(None)


#: Each stream's reader thread, for a stream read in a thread (`read_line`).
_THREADED: WeakKeyDictionary[TextIO, ThreadedLines] = WeakKeyDictionary()


def _threaded(stream: TextIO) -> ThreadedLines:
    """The one `ThreadedLines` of ``stream``."""
    return _THREADED.setdefault(stream, ThreadedLines(stream))


async def _something_to_read(fd: int) -> None:
    """Until ``fd`` has something to read, or is at its end."""
    loop = asyncio.get_running_loop()
    ready: asyncio.Future[None] = loop.create_future()
    loop.add_reader(fd, lambda: None if ready.done() else ready.set_result(None))
    try:
        await ready
    finally:
        _ = loop.remove_reader(fd)


@dataclass
class TerminalOperator:
    """Asks the person at the terminal a `human` participant's question."""

    read: LineReader = read_line

    async def ask(self, question: Question, /) -> str:
        """The option picked (by number or by name), or the words typed."""
        forget_typed()  # a line meant for a question whose time ran out, say
        typer.echo("\n".join(question_lines(question)))
        async with asyncio.timeout(question.timeout_s):
            while True:
                line = await self.read(answer_prompt(question))
                if line == "":
                    raise NoInputError
                answer = answer_of(question, line)
                if answer is not None:
                    return answer
                if not question.words:
                    typer.echo(not_an_option(question))


def show(event: JsonObject) -> None:
    """An event, as a flow agent publishes it, as text: turns, ends, and how the run ended."""
    for line in event_lines(event):
        typer.echo(line)


@contextmanager
def telling(*, as_json: bool) -> Generator[Callable[[JsonObject], None]]:
    """How each event of a run is told: as text, or as a line of JSON.

    As JSON, the output is a program's to read, and has nothing else: what a person is
    asked, and what a tool prints, go to the error output meanwhile.
    """
    if not as_json:
        yield show
        return
    out = sys.stdout

    def tell(event: JsonObject) -> None:
        _ = out.write(plain(json.dumps(event, ensure_ascii=False)) + "\n")
        _ = out.flush()

    with redirect_stdout(sys.stderr):
        yield tell


#: What a person does at a pause, besides quitting (`StoppedError`).
Step = Literal["step", "go"]


async def at_pause(
    stop: JsonObject, view: Callable[[], Awaitable[JsonValue]], read: LineReader
) -> Step:
    """Where a debug run is paused (``stop``, a stop as its pause says it), and what next.

    Enter or ``s`` steps to the next stop, ``g`` goes to the end (or a
    breakpoint), ``v`` shows what the run holds (``view``), ``q`` stops it. At the
    end of the input the run goes on.
    """
    typer.echo(pause_line(stop))
    while True:
        line = await read(PAUSE_PROMPT)
        typed = "go" if line == "" else step_of(line)
        if typed == "quit":
            raise StoppedError
        if typed == "view":
            typer.echo(plain(json.dumps(await view(), indent=2, ensure_ascii=False)))
        elif typed is None:
            typer.echo(NOT_A_STEP)
        else:
            return typed


@dataclass
class StepPrompt:
    """Holds an in-process debug run at each pause until the person says what next."""

    stepper: Stepper
    read: LineReader = read_line

    async def __call__(self, snapshot: Snapshot) -> None:
        """Ask at the pause, then step or let the run go."""

        async def view() -> JsonValue:
            return snapshot.to_json()

        self.stepper.tell(await at_pause(snapshot.stop.to_json(), view, self.read))


__all__ = [
    "LineReader",
    "NoInputError",
    "Step",
    "StepPrompt",
    "StoppedError",
    "TerminalOperator",
    "ThreadedLines",
    "at_pause",
    "forget_typed",
    "read_line",
    "show",
    "telling",
]
