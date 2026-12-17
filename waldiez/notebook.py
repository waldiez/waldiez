# SPDX-License-Identifier: Apache-2.0
"""A flow run in a notebook's cell: ``outcome = await waldiez.run("review.waldiez", "a draft")``.

It runs here, in the kernel, as ``waldiez run`` does (`waldiez.local`): the
models from the environment wactorz reads (``LLM_PROVIDER``, ``LLM_MODEL``,
the providers' keys, a ``.env`` in the working folder) unless ``llm`` and
``model`` name the system's, its module tools from the flow's folder. It is
awaited, as a notebook's loop is already running (Jupyter, VS Code and
others take a top-level ``await``). The run is told in the cell as it goes,
and a person is asked there: what they type goes in the notebook's input box,
read in a thread so the run's loop goes on meanwhile (a person's ``timeout_s``
ends the wait, as it does on wactorz). ``ask`` answers instead, for a notebook
run with no one at it. ``step`` holds the run at its every stop, and what to do
there is typed in the same box, as with ``waldiez run --step``.

`agent` participants are refused, as in ``waldiez run``: such a flow runs on
wactorz. Nothing is kept: a run here is never resumed or recorded.
"""

import asyncio
import functools
import inspect
import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import JsonValue

from waldiez.agent import flow_input
from waldiez.engine import Event, FlowOutcome
from waldiez.engine.debug import Snapshot, Stepper
from waldiez.engine.engines import EngineName
from waldiez.engine.native import Question
from waldiez.local import prepare, run_local
from waldiez.telling import (
    NOT_A_STEP,
    PAUSE_PROMPT,
    answer_of,
    answer_prompt,
    event_lines,
    not_an_option,
    pause_line,
    question_lines,
    step_of,
)

#: Answers a person's question in their place: the option picked, or the words.
Ask = Callable[[Question], str | Awaitable[str]]

#: Reads one line the person types, after showing the prompt (``input``): it blocks.
LineReader = Callable[[str], str]


def _say(*lines: str) -> None:
    """Lines in the cell's output, which is where the person follows the run."""
    for line in lines:
        print(line)  # noqa: T201  # a notebook's output is its standard output


class NoOneToAskError(RuntimeError):
    """A person is asked, the notebook takes no typing (its input box), and no ``ask`` was given."""

    def __init__(self) -> None:
        """The error, with what to do."""
        super().__init__(
            "the flow asks a person, and this notebook takes no typed answer:"
            " pass ask=..., a function that answers each question"
        )


class StoppedError(Exception):
    """The run was stopped: at a pause, from its view, or by `waldiez.widget.Running.stop`."""

    def __init__(self) -> None:
        """The error, said as the run's end."""
        super().__init__("the run was stopped")


@dataclass
class CellOperator:
    """Asks a person in the cell, a line read in a thread so the loop goes on.

    A question that times out leaves its box open (a thread reading a line
    cannot be stopped): what is asked next while it still is (a question, or what
    to do at a pause) takes the line typed there, and one typed after its
    question ended is not used.
    """

    read: LineReader = input
    _pending: "asyncio.Task[str] | None" = field(default=None, init=False, repr=False)

    async def ask(self, question: Question, /) -> str:
        """The option picked (by number or by name), or the words typed."""
        _say(*question_lines(question))
        async with asyncio.timeout(question.timeout_s):
            while True:
                answer = answer_of(question, await self._line(answer_prompt(question)))
                if answer is not None:
                    return answer
                if not question.words:
                    _say(not_an_option(question))

    async def hold(self, stepper: Stepper, snapshot: Snapshot) -> None:
        """Ask what to do at a pause, and tell ``stepper`` (`StoppedError` to stop the run).

        Where nothing can be typed the run goes on to its end, as the terminal's
        does at the end of its input.
        """
        _say(pause_line(snapshot.stop.to_json()))
        while True:
            try:
                typed = step_of(await self._line(PAUSE_PROMPT))
            except NoOneToAskError:
                _say("  nothing can be typed here: going on")
                typed = "go"
            if typed == "quit":
                raise StoppedError
            if typed == "view":
                _say(json.dumps(snapshot.to_json(), indent=2, ensure_ascii=False))
            elif typed is None:
                _say(NOT_A_STEP)
            else:
                stepper.tell(typed)
                return

    async def _line(self, prompt: str) -> str:
        if self._pending is None or self._pending.done():
            # One left done was typed after its question ended: not this one's answer.
            self._pending = asyncio.ensure_future(asyncio.to_thread(self.read, prompt))
        else:
            _say(prompt)  # the box left open still says what was asked before
        try:
            line = await asyncio.shield(self._pending)
        except (EOFError, NotImplementedError):  # IPython's StdinNotImplementedError is the latter
            raise NoOneToAskError from None
        self._pending = None
        return line


@dataclass
class AskedBy:
    """Asks a person through ``ask``, a function that answers for them (sync or async)."""

    answer: Ask

    async def ask(self, question: Question, /) -> str:
        """What ``ask`` answers."""
        given = self.answer(question)
        return await given if inspect.isawaitable(given) else given


async def run(  # noqa: PLR0913  # each is one of the run's settings, given by name but the first two
    flow: str | Path | Mapping[str, JsonValue],
    input: object = None,  # noqa: A002  # the flow's own word for it: {input.…}, input_schema
    *,
    llm: str | None = None,
    model: str | None = None,
    folder: str | Path | None = None,
    show: bool = True,
    ask: Ask | None = None,
    step: bool = False,
    engine: EngineName | None = None,
) -> FlowOutcome:
    """One run of ``flow`` (a ``.waldiez`` file, or the document) on ``input``; how it ended.

    ``input`` is the run's input: a JSON object as it is, None as ``{}``, and
    anything else as text (``{"text": ...}``). It must fit the flow's
    ``input_schema``, or `InvalidInputError` is raised before anything runs.
    ``llm`` and ``model`` name the system's model (``"fake"`` answers every turn
    itself: a flow tried with no key). ``folder`` is where module tools are
    imported from (the file's folder by default). ``show`` tells the run in the
    cell as it goes, with the loader's warnings. ``ask`` answers a person's
    questions instead of asking them. ``step`` holds the run at its every stop until
    the person types what next: a step, go on to the end, see what it holds, or stop.
    ``engine`` runs it on that engine in place of the flow's own (``"ag2"``: on AG2,
    which is not stepped; ``"langgraph"``: on LangGraph).

    Raises `FlowError` for a flow that does not load or cannot run here,
    `LocalRunError` for one that needs what this process does not have,
    `StoppedError` when it is stopped at a pause, and whatever a model or tool raised.
    """
    source = Path(flow) if isinstance(flow, str | Path) else dict(flow)
    prepared = prepare(
        source,
        folder=None if folder is None else Path(folder),
        llm=llm,
        model=model,
        engine=engine,
        stepped=step,
    )
    if show:
        for problem in prepared.warnings:
            _say(f"warning: {problem}")

    async def listen(event: Event) -> None:
        if show:
            _say(*event_lines(event.to_json()))

    cell = CellOperator()
    operator = cell if ask is None else AskedBy(ask)
    stepper = None
    if step:
        stepper = Stepper()
        stepper.on_pause = functools.partial(cell.hold, stepper)
    given = flow_input({} if input is None else input)
    return await run_local(prepared, given, listener=listen, operator=operator, debugger=stepper)


__all__ = ["Ask", "AskedBy", "CellOperator", "LineReader", "NoOneToAskError", "StoppedError", "run"]
