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

import typer

from waldiez.engine import DoneEvent, EndEvent, Event, TurnEvent
from waldiez.engine.debug import Snapshot, Stepper
from waldiez.engine.native import Question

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
        async with asyncio.timeout(question.timeout_s):
            while True:
                line = await self.read("? ")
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


def show(event: Event) -> None:
    """An event as text: each turn under its speaker, each conversation's end."""
    if isinstance(event, TurnEvent):
        indent = "  " * event.depth
        head = f"{indent}── {event.speaker} ({event.conversation}, turn {event.turn})"
        typer.echo(head)
        typer.echo("\n".join(f"{indent}{line}" for line in event.text.splitlines()))
    elif isinstance(event, EndEvent):
        indent = "  " * event.depth
        typer.echo(f"{indent}── {event.conversation} ended: {event.reason} ({event.outcome})")


def show_json(event: Event) -> None:
    """An event as one line of JSON, as a flow agent publishes it."""
    typer.echo(json.dumps(event.to_json(), ensure_ascii=False))


def show_done(done: DoneEvent) -> None:
    """How the run ended, what it cost, and its output."""
    spent = "" if done.total_cost_usd is None else f", ${done.total_cost_usd:.4f}"
    typer.echo(f"done: {done.outcome} ({done.reason}{spent})")
    if done.output is not None:
        typer.echo(json.dumps(done.output, indent=2, ensure_ascii=False))


@dataclass
class StepPrompt:
    """At each pause of a debug run: where it is, and what the person does next.

    Enter or ``s`` steps to the next stop, ``g`` goes to the end (or a
    breakpoint), ``v`` shows what the run holds, ``q`` stops it.
    """

    stepper: Stepper
    read: LineReader = read_line

    async def __call__(self, snapshot: Snapshot) -> None:
        """Hold the run here until the person says what next."""
        stop = snapshot.stop
        at = f"{stop.kind} of {stop.conversation}, turn {stop.turn}"
        typer.echo(
            f"paused at the {at} ({stop.speaker if stop.speaker != '' else 'no one'}: {stop.why})"
        )
        while True:
            line = await self.read("[s]tep, [g]o, [v]iew, [q]uit? ")
            typed = line.strip().lower()
            if typed in {"", "s"} and line != "":
                self.stepper.step()
                return
            if typed == "g" or line == "":  # no more input: the run goes on to its end
                self.stepper.go()
                return
            if typed == "v":
                typer.echo(json.dumps(snapshot.to_json(), indent=2, ensure_ascii=False))
            elif typed == "q":
                raise StoppedError
            else:
                typer.echo("  s, g, v or q")


__all__ = [
    "LineReader",
    "NoInputError",
    "StepPrompt",
    "StoppedError",
    "TerminalOperator",
    "read_line",
    "show",
    "show_done",
    "show_json",
]
