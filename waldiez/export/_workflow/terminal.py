# SPDX-License-Identifier: Apache-2.0
"""A run at the terminal: its turns printed, a person asked, its input read."""

import asyncio
import json
import sys
import threading
from typing import TYPE_CHECKING, NoReturn, cast

from .parts import Flow, JsonObject, schema_problems
from .picks import Question
from .runner import Runner

if TYPE_CHECKING:
    from pydantic import JsonValue


class InputError(ValueError):
    """A run's input that does not match the flow's ``input_schema``."""

    def __init__(self, problems: list[str]) -> None:
        """The error, with what is wrong."""
        super().__init__("the input does not fit: " + "; ".join(problems))


class NoInputError(EOFError):
    """The input ended while a person was being asked."""

    def __init__(self) -> None:
        """The error, said as the run's end."""
        super().__init__("the input ended before the question was answered")


class Terminal:
    """Reads the lines typed, off the event loop: a question's time can run out meanwhile."""

    def __init__(self) -> None:
        """Nothing is read before the first question."""
        self._lines: asyncio.Queue[str] = asyncio.Queue()
        self._reading: bool = False

    def _read(self, loop: asyncio.AbstractEventLoop) -> None:
        for line in sys.stdin:
            _ = loop.call_soon_threadsafe(self._lines.put_nowait, line)
        _ = loop.call_soon_threadsafe(self._lines.put_nowait, "")

    async def line(self, prompt: str) -> str:
        """The next line; "" at the end of the input."""
        _ = sys.stdout.write(prompt)
        _ = sys.stdout.flush()
        if not self._reading:
            self._reading = True
            loop = asyncio.get_running_loop()
            # A daemon: one still waiting for a line does not hold the program.
            threading.Thread(target=self._read, args=(loop,), daemon=True).start()
        line = await self._lines.get()
        if line == "":
            self._lines.put_nowait("")
        return line

    async def ask(self, question: Question) -> str:
        """The words typed, or the option picked, by its number or its name."""
        shown = [f"  > {line}" for line in question.context.splitlines()]
        shown += [question.text, *(f"  {n}. {o}" for n, o in enumerate(question.options, 1))]
        _ = sys.stdout.write("\n".join(shown) + "\n")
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
    _ = sys.stdout.write("".join(f"{indent}{line}\n" for line in lines))


def read_input(flow: Flow, given: str | None) -> JsonObject:
    """A run's input: a JSON object, or text (``{"text": ...}``), held to the flow's schema.

    With none given, ``{}`` when the flow takes it, else text is asked for.
    """
    schema = flow.input_schema
    taken: JsonObject = {}
    if given is None and schema is not None and schema_problems(schema, taken) != []:
        given = input("The run's input: ")
    if given is not None:
        try:
            read = cast("JsonValue", json.loads(given))
        except ValueError:
            read = given
        taken = read if isinstance(read, dict) else {"text": given}
    problems: list[str] = [] if schema is None else schema_problems(schema, taken)
    if problems != []:
        raise InputError(problems)
    return taken


def main(flow: Flow) -> NoReturn:
    """Run ``flow`` once on the script's argument, and exit: 0 when it ends in success, else 1."""
    try:
        given = read_input(flow, sys.argv[1] if len(sys.argv) > 1 else None)
        done = asyncio.run(Runner(flow, show, Terminal().ask).run(given))
    except KeyboardInterrupt:
        sys.exit("\nstopped")
    except Exception as problem:  # noqa: BLE001  # a model or a tool that broke: said, not a traceback
        sys.exit(f"{flow.name}: {type(problem).__name__}: {problem}")
    sys.exit(0 if done["outcome"] == "success" else 1)


__all__ = ["InputError", "NoInputError", "Terminal", "main", "read_input", "show"]
