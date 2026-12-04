# SPDX-License-Identifier: Apache-2.0
"""``waldiez run``: a flow run once, here, with its turns shown as they are taken.

The run is `waldiez.local`'s: the engine in this process, the system's model
from wactorz's settings (or ``--llm`` and ``--model``), and the person at the
terminal answering for `human` participants. ``--step`` holds it at every stop.

With ``--wactorz`` it runs where it is deployed instead (`waldiez.launch`): the
flow exported, a wactorz started with it (settings from the environment, and
``--env-file`` or a ``.env`` here), and the run followed there, its questions
answered here. ``agent`` participants then ask the actors that wactorz runs.
"""

import asyncio
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, cast

import typer
from dotenv import dotenv_values
from wactorz.client import ClientError

from waldiez.agent import InvalidInputError, flow_input
from waldiez.engine import DoneEvent, Event, FlowOutcome
from waldiez.engine.debug import Stepper
from waldiez.export import ExportError
from waldiez.flow import FlowError
from waldiez.flow.model import JsonObject
from waldiez.launch import FollowError, Following, Launch, LaunchError, follow, launched
from waldiez.local import LocalRun, LocalRunError, prepare, run_local

from .app import FlowFile, app
from .terminal import (
    NoInputError,
    StepPrompt,
    StoppedError,
    TerminalOperator,
    at_pause,
    read_line,
    show,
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
OnWactorz = Annotated[
    bool,
    typer.Option(
        "--wactorz", help="Run it exported, on a wactorz started for it, and follow it there."
    ),
]
EnvFile = Annotated[
    Path | None,
    typer.Option(
        "--env-file",
        exists=True,
        dir_okay=False,
        help="wactorz's settings, under the environment's (--wactorz; default: ./.env if any).",
    ),
]


@app.command()
def run(  # noqa: PLR0913, PLR0917  # each is one of the command's options, as typer reads them
    flow: FlowFile,
    given: InputText = None,
    llm: Provider = None,
    model: ModelName = None,
    as_json: EventsAsJson = False,  # noqa: FBT002  # typer reads an option's default here
    step: Step = False,  # noqa: FBT002  # typer reads an option's default here
    on_wactorz: OnWactorz = False,  # noqa: FBT002  # typer reads an option's default here
    env_file: EnvFile = None,
) -> None:
    """Run a flow once, here, and show its turns as they are taken.

    A person answers for its human participants at the terminal. Exits 0 when
    the flow ends in success, 1 when it fails or cannot run.
    """
    if on_wactorz:
        how = Launch(_environ(env_file), llm, model)
        _there(flow, _input(given), how, as_json=as_json, step=step)
        return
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


def _environ(env_file: Path | None) -> dict[str, str]:
    """The environment, over the settings in ``env_file`` (or ./.env, if there is one)."""
    path = env_file if env_file is not None else Path(".env")
    read = dotenv_values(path) if path.is_file() else {}
    return {**{k: v for k, v in read.items() if v is not None}, **os.environ}


def _there(flow: Path, given: JsonObject, how: Launch, *, as_json: bool, step: bool) -> None:
    """The run on a wactorz started for it; exits 1 unless it ends in success."""

    async def listen(event: JsonObject) -> None:
        (show_json if as_json else show)(event)

    following = Following(
        listen,
        TerminalOperator(),
        (lambda stop, view: at_pause(stop, view, read_line)) if step else None,
    )

    async def go() -> JsonObject:
        async with launched(flow, how) as running:
            return await follow(running, given, following)

    try:
        done = asyncio.run(go())
    except (FlowError, ExportError, LaunchError) as refused:
        typer.echo(f"{flow}: cannot run on wactorz: {refused}", err=True)
        raise typer.Exit(1) from None
    except (ClientError, FollowError, StoppedError, NoInputError) as ended:
        typer.echo(f"{flow}: {ended}", err=True)
        raise typer.Exit(1) from None
    if done.get("outcome") != "success":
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
        (show_json if as_json else show)(event.to_json())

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
