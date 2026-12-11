# SPDX-License-Identifier: Apache-2.0
"""The terminal side of ``waldiez run``: a run's events shown, a person asked, a pause stepped.

A line is read without holding the event loop (`read_line`), so a person's
``timeout_s`` ends the wait as it does on wactorz, and the run goes on.
"""

import asyncio
import json
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

import typer
from pydantic import JsonValue

from waldiez.engine.debug import Snapshot, Stepper
from waldiez.engine.native import Question
from waldiez.flow.model import JsonObject
from waldiez.telling import answer_of, answer_prompt, event_lines, not_an_option, question_lines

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

    A stream with no file behind it (a test's), or a loop that cannot watch one
    (Windows), is read in a thread instead.
    """
    typer.echo(prompt, nl=False)
    stream = sys.stdin
    loop = asyncio.get_running_loop()
    try:
        fd = stream.fileno()
        ready: asyncio.Future[None] = loop.create_future()
        loop.add_reader(fd, lambda: None if ready.done() else ready.set_result(None))
    except (OSError, ValueError, NotImplementedError):  # io.UnsupportedOperation is both
        return await asyncio.to_thread(stream.readline)
    try:
        await ready
    finally:
        _ = loop.remove_reader(fd)
    return stream.readline()


@dataclass
class TerminalOperator:
    """Asks the person at the terminal a `human` participant's question."""

    read: LineReader = read_line

    async def ask(self, question: Question, /) -> str:
        """The option picked (by number or by name), or the words typed."""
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


def show_json(event: JsonObject) -> None:
    """An event as one line of JSON, as a flow agent publishes it."""
    typer.echo(json.dumps(event, ensure_ascii=False))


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
    speaker = stop.get("speaker")
    speaker = "no one" if speaker in {None, ""} else speaker
    at = f"{stop.get('kind')} of {stop.get('conversation')}, turn {stop.get('turn')}"
    typer.echo(f"paused at the {at} ({speaker}: {stop.get('why')})")
    while True:
        line = await read("[s]tep, [g]o, [v]iew, [q]uit? ")
        typed = line.strip().lower()
        if typed in {"", "s"} and line != "":
            return "step"
        if typed == "g" or line == "":
            return "go"
        if typed == "v":
            typer.echo(json.dumps(await view(), indent=2, ensure_ascii=False))
        elif typed == "q":
            raise StoppedError
        else:
            typer.echo("  s, g, v or q")


@dataclass
class StepPrompt:
    """Holds an in-process debug run at each pause until the person says what next."""

    stepper: Stepper
    read: LineReader = read_line

    async def __call__(self, snapshot: Snapshot) -> None:
        """Ask at the pause, then step or let the run go."""

        async def view() -> JsonValue:
            return snapshot.to_json()

        if await at_pause(snapshot.stop.to_json(), view, self.read) == "step":
            self.stepper.step()
        else:
            self.stepper.go()


__all__ = [
    "LineReader",
    "NoInputError",
    "Step",
    "StepPrompt",
    "StoppedError",
    "TerminalOperator",
    "at_pause",
    "read_line",
    "show",
    "show_json",
]
