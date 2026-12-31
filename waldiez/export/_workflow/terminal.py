# SPDX-License-Identifier: Apache-2.0
"""A run at the terminal: its turns printed, a person asked, its input read."""

import argparse
import asyncio
import codecs
import io
import json
import re
import sys
import threading
from collections import deque
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import NoReturn, Protocol, TextIO, cast
from weakref import WeakKeyDictionary

from .parts import JsonObject, Question, read_json
from .replies import schema_problems


class NoInputError(EOFError):
    """The input ended while a person was being asked."""

    def __init__(self) -> None:
        """The error, said as the run's end."""
        super().__init__("the input ended before the question was answered")


class Lines:
    """A stream's lines, each read once somebody asks for one, and kept if they have gone.

    One for the stream, whoever asks: a question whose time ran out leaves a thread waiting
    for a line, which the next question then has. Nothing is read ahead, so a program's own
    ``input()`` between two runs has the lines typed for it.
    """

    def __init__(self, stream: TextIO) -> None:
        """Nothing is read before the first is asked for."""
        self._stream: TextIO = stream
        self._lock: threading.Lock = threading.Lock()
        self._kept: deque[str] = deque()
        self._reading: bool = False
        self._waiting: list[asyncio.Future[None]] = []

    async def next(self) -> str:
        """The next line; "" at the end of the stream, for every later ask too."""
        while True:
            with self._lock:
                if len(self._kept) > 0:
                    return self._kept[0] if self._kept[0] == "" else self._kept.popleft()
                come: asyncio.Future[None] = asyncio.get_running_loop().create_future()
                self._waiting.append(come)
                if not self._reading:
                    self._reading = True
                    # A daemon: one still waiting for a line does not hold the program.
                    threading.Thread(target=self._read, daemon=True).start()
            await come

    def _read(self) -> None:
        try:
            line = self._stream.readline()
        except (OSError, ValueError):  # closed under it: its end
            line = ""
        with self._lock:
            self._kept.append(line)
            self._reading = False
            waiting, self._waiting = self._waiting, list[asyncio.Future[None]]()
        for come in waiting:
            with suppress(RuntimeError):  # its loop is closed: the line is kept
                _ = come.get_loop().call_soon_threadsafe(_wake, come)


def _wake(come: asyncio.Future[None]) -> None:
    """Tell who waits that a line has come, unless their time ran out."""
    if not come.done():
        come.set_result(None)


#: The lines of each stream read so far.
_LINES: WeakKeyDictionary[TextIO, Lines] = WeakKeyDictionary[TextIO, Lines]()


class Terminal:
    """Reads the lines typed, off the event loop: a question's time can run out meanwhile."""

    async def line(self, prompt: str) -> str:
        """The next line; "" at the end of the input."""
        _ = sys.stdout.write(prompt)
        _ = sys.stdout.flush()
        return await _LINES.setdefault(sys.stdin, Lines(sys.stdin)).next()

    async def ask(self, question: Question) -> str:
        """The words typed, or the option picked, by its number or its name."""
        shown = [f"  > {line}" for line in question.context.splitlines()]
        shown += [question.text, *(f"  {n}. {o}" for n, o in enumerate(question.options, 1))]
        _ = sys.stdout.write(plain("\n".join(shown)) + "\n")
        picks = {str(n): option for n, option in enumerate(question.options, 1)}
        by_name = {option.casefold(): option for option in question.options}
        prompt = "Your answer: " if picks == {} else f"Pick 1 to {len(picks)}, or a name: "
        async with asyncio.timeout(question.timeout_s):
            while True:
                typed = await self.line(prompt)
                if typed == "":
                    raise NoInputError
                typed = typed.strip()
                if picks != {}:
                    typed = picks.get(typed, by_name.get(typed.casefold(), ""))
                if typed != "":
                    return typed


async def show(event: JsonObject) -> None:
    """Print an event of a run."""
    indent = "  " * int(str(event.get("depth", 0)))
    if event["event"] == "turn":
        where = f"{event['conversation']}, turn {event['turn']}"
        lines = [f"── {event['speaker']} ({where})", *str(event["text"]).splitlines()]
    elif event["event"] == "end":
        lines = [f"── {event['conversation']} ended: {event['reason']} ({event['outcome']})"]
    else:
        output = json.dumps(event["output"], indent=2, ensure_ascii=False)
        lines = [f"done: {event['outcome']} ({event['reason']})", output]
    _ = sys.stdout.write(plain("".join(f"{indent}{line}\n" for line in lines)))


#: What a terminal obeys rather than shows (all controls but tab and newline), and the marks
#: that turn the direction of text.
ORDERS = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def plain(text: str) -> str:
    """``text`` with those written out: a model's text could hide a part of itself with them."""
    return ORDERS.sub(lambda found: f"\\u{ord(found.group()):04x}", text)


def read_input(schema: JsonObject | None, given: str | None) -> JsonObject:
    """A run's input: a JSON object, or text (``{"text": ...}``).

    With none given, ``{}`` when the flow's ``schema`` takes it, else text is asked for.
    """
    taken: JsonObject = {}
    if given is None and schema is not None and schema_problems(schema, taken) != []:
        given = input("The run's input: ")
    if given is not None:
        try:
            read = read_json(given)
        except ValueError:
            read = given
        taken = read if isinstance(read, dict) else {"text": given}
    return taken


class Runs(Protocol):
    """A flow, as it is run here (`workflow.runs.Flow`)."""

    @property
    def name(self) -> str:
        """What it is called."""
        ...

    @property
    def input_schema(self) -> JsonObject | None:
        """The JSON Schema of a run's input."""
        ...

    async def run(
        self, given: JsonObject, listen: Callable[[JsonObject], Awaitable[None]]
    ) -> JsonObject:
        """One run: its ``done`` event."""
        ...


def in_utf8(*streams: object) -> None:
    """``streams`` read and written as UTF-8, whatever the system's code page.

    A pipe or a file on Windows has its code page (cp1252, say), which cannot write a
    heading's ``──`` or most names: the run would break on its first turn. The console
    and other systems are UTF-8 already. What UTF-8 itself cannot write (half an emoji, in a
    reply cut there) is written as its escape, rather than end the run.
    """
    for stream in streams:
        if not isinstance(stream, io.TextIOWrapper):
            continue
        if codecs.lookup(stream.encoding).name != "utf-8":
            stream.reconfigure(encoding="utf-8")
        if stream.writable():
            stream.reconfigure(errors="backslashreplace")


#: The exit status of a run stopped with Ctrl+C, as a shell gives it (and ``waldiez run``).
INTERRUPTED = 130


def main(flow: Runs) -> NoReturn:
    """Run ``flow`` once on the script's argument, and exit.

    0 when it ends in success, `INTERRUPTED` when it is stopped, else 1.
    """
    in_utf8(sys.stdin, sys.stdout, sys.stderr)
    taken = argparse.ArgumentParser("run.py", description="Run the flow once, at the terminal.")
    _ = taken.add_argument(
        "input", nargs="?", help="the run's input, a JSON object or text (in quotes)"
    )
    typed = cast("str | None", taken.parse_args().input)
    try:
        given = read_input(flow.input_schema, typed)
        done = asyncio.run(flow.run(given, show))
    except KeyboardInterrupt:
        _ = sys.stderr.write("\nstopped\n")
        sys.exit(INTERRUPTED)
    except Exception as problem:  # noqa: BLE001  # a model or a tool that broke: said, not a traceback
        sys.exit(f"{flow.name}: {type(problem).__name__}: {problem}")
    sys.exit(0 if done["outcome"] == "success" else 1)


__all__ = ["Lines", "NoInputError", "Terminal", "in_utf8", "main", "read_input", "show"]
