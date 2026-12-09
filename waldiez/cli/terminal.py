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
        if question.context != "":
            typer.echo("\n".join(f"  > {line}" for line in question.context.splitlines()))
        typer.echo(question.text)
        for number, option in enumerate(question.options, start=1):
            typer.echo(f"  {number}. {option}")
        prompt = (
            "Your answer: " if question.words else f"Pick 1 to {len(question.options)}, or a name: "
        )
        async with asyncio.timeout(question.timeout_s):
            while True:
                line = await self.read(prompt)
                if line == "":
                    raise NoInputError
                answer = self._answer(question, line.strip())
                if answer is not None:
                    return answer

    @staticmethod
    def _answer(question: Question, typed: str) -> str | None:
        if question.words:
            return typed if typed != "" else None
        if typed.isdigit() and 1 <= int(typed) <= len(question.options):
            return question.options[int(typed) - 1]
        picked = [o for o in question.options if o.lower() == typed.lower()]
        if picked != []:
            return picked[0]
        typer.echo(f"  one of 1 to {len(question.options)}, or an option's name")
        return None


def show(event: JsonObject) -> None:
    """An event, as a flow agent publishes it, as text: turns, ends, and how the run ended."""
    kind = event.get("event")
    indent = "  " * _number(event.get("depth"))
    if kind == "turn":
        where = f"{event.get('conversation')}, turn {event.get('turn')}"
        typer.echo(f"{indent}── {event.get('speaker')} ({where})")
        typer.echo("\n".join(f"{indent}{line}" for line in str(event.get("text")).splitlines()))
    elif kind == "end":
        how = f"{event.get('reason')} ({event.get('outcome')})"
        typer.echo(f"{indent}── {event.get('conversation')} ended: {how}")
    elif kind == "done":
        spent = event.get("total_cost_usd")
        cost = f", ${spent:.4f}" if isinstance(spent, int | float) else ""
        typer.echo(f"done: {event.get('outcome')} ({event.get('reason')}{cost})")
        if event.get("output") is not None:
            typer.echo(json.dumps(event.get("output"), indent=2, ensure_ascii=False))


def show_json(event: JsonObject) -> None:
    """An event as one line of JSON, as a flow agent publishes it."""
    typer.echo(json.dumps(event, ensure_ascii=False))


def _number(value: JsonValue) -> int:
    return value if isinstance(value, int) else 0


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
