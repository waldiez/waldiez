# SPDX-License-Identifier: Apache-2.0
"""``waldiez run``: a flow run once, here, with its turns shown as they are taken.

The run is `waldiez.local`'s: the engine in this process, the system's model
from wactorz's settings (or ``--llm`` and ``--model``), and the person at the
terminal answering for `human` participants. ``--step`` holds it at every stop.
"""

import asyncio
import json
from typing import TYPE_CHECKING, Annotated, cast

import typer

from waldiez.agent import InvalidInputError, flow_input
from waldiez.engine import DoneEvent, Event, FlowOutcome
from waldiez.engine.debug import Stepper
from waldiez.flow import FlowError
from waldiez.flow.model import JsonObject
from waldiez.local import LocalRun, LocalRunError, prepare, run_local

from .app import FlowFile, app
from .terminal import (
    NoInputError,
    StepPrompt,
    StoppedError,
    TerminalOperator,
    show,
    show_done,
    show_json,
)

if TYPE_CHECKING:
    from pydantic import JsonValue

InputText = Annotated[
    str | None,
    typer.Option(
        "--input",
        "-i",
        help="The run's input: a JSON object, or text (given as {'text': ...}). Default: {}.",
    ),
]
Provider = Annotated[
    str | None, typer.Option("--llm", help="The system model's provider (default: LLM_PROVIDER).")
]
ModelName = Annotated[
    str | None, typer.Option("--model", help="The system model (default: LLM_MODEL).")
]
EventsAsJson = Annotated[
    bool, typer.Option("--json", help="Print every event as a line of JSON, as a flow agent does.")
]
Step = Annotated[bool, typer.Option("--step", help="Hold the run at every stop, to step it.")]


@app.command()
def run(  # noqa: PLR0913, PLR0917  # each is one of the command's options, as typer reads them
    flow: FlowFile,
    given: InputText = None,
    llm: Provider = None,
    model: ModelName = None,
    as_json: EventsAsJson = False,  # noqa: FBT002  # typer reads an option's default here
    step: Step = False,  # noqa: FBT002  # typer reads an option's default here
) -> None:
    """Run a flow once, here, and show its turns as they are taken.

    A person answers for its human participants at the terminal. Exits 0 when
    the flow ends in success, 1 when it fails or cannot run.
    """
    try:
        prepared = prepare(flow, llm=llm, model=model)
    except (FlowError, LocalRunError) as refused:
        typer.echo(f"{flow}: cannot run: {refused}", err=True)
        raise typer.Exit(1) from None
    if not as_json:
        for warning in prepared.warnings:
            typer.echo(f"{warning.severity}: {warning}", err=True)
    try:
        outcome = asyncio.run(_run(prepared, _input(given), as_json=as_json, step=step))
    except (InvalidInputError, StoppedError, NoInputError) as ended:
        typer.echo(f"{flow}: {ended}", err=True)
        raise typer.Exit(1) from None
    if outcome is None or outcome.failure is not None:
        raise typer.Exit(1)


def _input(given: str | None) -> JsonObject:
    """The run's input: a JSON object as given, anything else as text."""
    if given is None:
        return {}
    try:
        parsed = cast("JsonValue", json.loads(given))
    except ValueError:
        return flow_input(given)
    return flow_input(parsed) if isinstance(parsed, dict) else flow_input(given)


async def _run(
    prepared: LocalRun, given: JsonObject, *, as_json: bool, step: bool
) -> FlowOutcome | None:
    """The run's outcome, or None when it broke: said as its done event, as a flow agent does."""

    async def listen(event: Event) -> None:
        if as_json:
            show_json(event)
        elif isinstance(event, DoneEvent):
            show_done(event)
        else:
            show(event)

    stepper = None
    if step:
        stepper = Stepper()
        stepper.on_pause = StepPrompt(stepper)
    try:
        return await run_local(
            prepared, given, listener=listen, operator=TerminalOperator(), debugger=stepper
        )
    except (InvalidInputError, StoppedError, NoInputError):
        raise
    except Exception as problem:  # noqa: BLE001  # a model or tool that broke: said, not a traceback
        await listen(DoneEvent.broken(problem))
        return None


__all__ = ["run"]
