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
run with no one at it.

`agent` participants are refused, as in ``waldiez run``: such a flow runs on
wactorz. Nothing is kept: a run here is never resumed or recorded.
"""

import asyncio
import inspect
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import JsonValue

from waldiez.agent import flow_input
from waldiez.engine import Event, FlowOutcome
from waldiez.engine.native import Question
from waldiez.local import prepare, run_local
from waldiez.telling import answer_of, answer_prompt, event_lines, not_an_option, question_lines

#: Answers a person's question in their place: the option picked, or the words.
Ask = Callable[[Question], "str | Awaitable[str]"]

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


@dataclass
class CellOperator:
    """Asks a person in the cell, a line read in a thread so the loop goes on.

    A question that times out leaves its box open (a thread reading a line
    cannot be stopped): the next question, asked while it still is, takes the
    line typed there, and one typed after its question ended is not used.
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

    async def _line(self, prompt: str) -> str:
        if self._pending is None or self._pending.done():
            # One left done was typed after its question ended: not this one's answer.
            self._pending = asyncio.ensure_future(asyncio.to_thread(self.read, prompt))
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
) -> FlowOutcome:
    """One run of ``flow`` (a ``.waldiez`` file, or the document) on ``input``; how it ended.

    ``input`` is the run's input: a JSON object as it is, None as ``{}``, and
    anything else as text (``{"text": ...}``). It must fit the flow's
    ``input_schema``, or `InvalidInputError` is raised before anything runs.
    ``llm`` and ``model`` name the system's model (``"fake"`` answers every turn
    itself: a flow tried with no key). ``folder`` is where module tools are
    imported from (the file's folder by default). ``show`` tells the run in the
    cell as it goes, with the loader's warnings. ``ask`` answers a person's
    questions instead of asking them.

    Raises `FlowError` for a flow that does not load or cannot run here,
    `LocalRunError` for one that needs what this process does not have, and
    whatever a model or tool raised.
    """
    source = Path(flow) if isinstance(flow, str | Path) else dict(flow)
    prepared = prepare(
        source, folder=None if folder is None else Path(folder), llm=llm, model=model
    )
    if show:
        for problem in prepared.warnings:
            _say(f"warning: {problem}")

    async def listen(event: Event) -> None:
        if show:
            _say(*event_lines(event.to_json()))

    operator = CellOperator() if ask is None else AskedBy(ask)
    given = flow_input({} if input is None else input)
    return await run_local(prepared, given, listener=listen, operator=operator)


__all__ = ["Ask", "AskedBy", "CellOperator", "LineReader", "NoOneToAskError", "run"]
