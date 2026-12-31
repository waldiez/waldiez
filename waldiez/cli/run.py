# SPDX-License-Identifier: Apache-2.0
"""``waldiez run``: a flow run once, here, with its turns shown as they are taken.

The run is `waldiez.local`'s: the engine in this process, the system's model
from wactorz's settings (or ``--llm`` and ``--model``; ``--env-file`` or a
``.env`` here is read first, by `waldiez.command`), and the person at the
terminal answering for `human` participants. ``--step`` holds it at every stop.

With ``--wactorz`` it runs where it is deployed instead (`waldiez.launch`): the
flow exported, a wactorz started with it (settings from the environment, and
``--env-file`` or a ``.env`` here), and the run followed there, its questions
answered here. ``agent`` participants then ask the actors that wactorz runs.
"""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, NoReturn

import typer
from wactorz.client import ClientError

from waldiez.agent import InvalidInputError, flow_input
from waldiez.engine import DoneEvent, Event, FlowOutcome
from waldiez.engine.debug import Stepper
from waldiez.export import ExportError
from waldiez.flow import FlowError, load
from waldiez.flow.model import JsonObject, JsonSchema
from waldiez.flow.replies import reply_problems
from waldiez.flow.values import strict_json
from waldiez.follow import FollowError, Following, Steering, follow
from waldiez.launch import Launch, LaunchError, launched
from waldiez.local import LocalRun, LocalRunError, prepare, run_local

from .app import (
    EngineOption,
    EnvFile,
    FlowFile,
    ModelName,
    Provider,
    app,
    examples,
    settings_environ,
    settings_folder,
    stopped_as_by_ctrl_c,
)
from .terminal import (
    NoInputError,
    StepPrompt,
    StoppedError,
    TerminalOperator,
    at_pause,
    read_line,
    telling,
)

if TYPE_CHECKING:
    from pydantic import JsonValue

InputText = Annotated[
    str | None,
    typer.Option(
        "--input",
        "-i",
        help=(
            "The run's input: a JSON object, or text (given as {'text': ...}). Without it, the"
            " input the flow needs is asked for."
        ),
    ),
]
EventsAsJson = Annotated[
    bool, typer.Option("--json", help="Print every event as a line of JSON, as a flow agent does.")
]
#: The exit status of a run stopped by Ctrl-C, as a shell gives one ended by SIGINT.
INTERRUPTED = 130

Step = Annotated[bool, typer.Option("--step", help="Hold the run at every stop, to step it.")]
OnWactorz = Annotated[
    bool,
    typer.Option(
        "--wactorz", help="Run it exported, on a wactorz started for it, and follow it there."
    ),
]


@app.command(
    epilog=examples(
        "waldiez run review.waldiez -i 'a draft'",
        "waldiez run review.waldiez --llm fake -i 'a draft'   # no model or key",
        "waldiez run review.waldiez --wactorz -i 'a draft'",
        "waldiez run review.waldiez --engine ag2 -i 'a draft'",
    )
)
def run(  # noqa: PLR0913, PLR0917  # each is one of the command's options, as typer reads them
    flow: FlowFile,
    given: InputText = None,
    llm: Provider = None,
    model: ModelName = None,
    as_json: EventsAsJson = False,  # noqa: FBT002  # typer reads an option's default here
    step: Step = False,  # noqa: FBT002  # typer reads an option's default here
    on_wactorz: OnWactorz = False,  # noqa: FBT002  # typer reads an option's default here
    env_file: EnvFile = None,
    engine: EngineOption = None,
) -> None:
    """Run a flow once, here, and show its turns as they are taken.

    A person answers for its human participants at the terminal. Exits 0 when
    the flow ends in success, 1 when it fails or cannot run.
    """
    if on_wactorz:
        try:
            schema = load(flow).flow.agent.input_schema
        except FlowError as refused:
            typer.echo(f"{flow}: cannot run on wactorz: {refused}", err=True)
            raise typer.Exit(1) from None
        how = Launch(
            settings_environ(env_file),
            llm,
            model,
            cwd=settings_folder(env_file),
            engine=engine,
            stepped=step,
        )
        with telling(as_json=as_json) as tell:
            _there(flow, (given, schema), how, tell, step=step)
        return
    try:
        prepared = prepare(flow, llm=llm, model=model, engine=engine, stepped=step)
    except (FlowError, LocalRunError) as refused:
        typer.echo(f"{flow}: cannot run: {refused}", err=True)
        raise typer.Exit(1) from None
    if not as_json:
        for warning in prepared.warnings:
            typer.echo(f"{warning.severity}: {warning}", err=True)
        if prepared.calls != []:  # before it is asked anything: a call may cost
            typer.echo(f"model: {', '.join(dict.fromkeys(prepared.calls))}", err=True)
    try:
        with telling(as_json=as_json) as tell, stopped_as_by_ctrl_c():
            taken = _input(given, prepared.flow.agent.input_schema)
            outcome = asyncio.run(_run(prepared, taken, tell, step=step))
    except (InvalidInputError, StoppedError, NoInputError) as ended:
        typer.echo(f"{flow}: {ended}", err=True)
        raise typer.Exit(1) from None
    except KeyboardInterrupt:
        _interrupted(flow)
    if outcome is None or outcome.failure is not None:
        raise typer.Exit(1)


def _there(
    flow: Path,
    asked: tuple[str | None, JsonSchema | None],
    how: Launch,
    tell: Callable[[JsonObject], None],
    *,
    step: bool,
) -> None:
    """The run on a wactorz started for it; exits 1 unless it ends in success.

    ``asked``: the input as it was given, if it was, and the flow's ``input_schema``.
    """

    async def listen(event: JsonObject) -> None:
        tell(event)

    async def pause(event: JsonObject, steering: Steering) -> None:
        stop = event.get("stop")
        shown = stop if isinstance(stop, dict) else {}
        await steering.tell(await at_pause(shown, steering.view, read_line))

    following = Following(listen, TerminalOperator(), pause if step else None)

    async def go(given: JsonObject) -> JsonObject:
        async with launched(flow, how) as running:
            return await follow(running, given, following)

    try:
        with stopped_as_by_ctrl_c():
            done = asyncio.run(go(_input(*asked)))
    except KeyboardInterrupt:  # wactorz is stopped on the way out
        _interrupted(flow)
    except (FlowError, ExportError, LaunchError) as refused:
        typer.echo(f"{flow}: cannot run on wactorz: {refused}", err=True)
        raise typer.Exit(1) from None
    except (ClientError, FollowError, StoppedError, NoInputError) as ended:
        typer.echo(f"{flow}: {ended}", err=True)
        raise typer.Exit(1) from None
    if done.get("outcome") != "success":
        raise typer.Exit(1)


def _interrupted(flow: Path) -> NoReturn:
    """Ctrl-C: the run is stopped, said in a line rather than a traceback."""
    typer.echo(f"\n{flow}: stopped", err=True)
    raise typer.Exit(INTERRUPTED)


def _input(given: str | None, schema: JsonSchema | None) -> JsonObject:
    """The run's input: a JSON object as given, anything else as text.

    With none given, ``{}`` when the flow takes it; else each property its
    ``input_schema`` requires is asked at the terminal (`_asked`).
    """
    if given is None:
        return {} if schema is None or reply_problems(schema, {}) == [] else _asked(schema)
    try:
        parsed = strict_json(given)
    except ValueError:
        return flow_input(given)
    return flow_input(parsed) if isinstance(parsed, dict) else flow_input(given)


def _asked(schema: JsonSchema) -> JsonObject:
    """Each required property, typed: a text one as typed, any other read as JSON if it is."""
    required = schema.get("required")
    properties = schema.get("properties")
    typed: JsonObject = {}
    names = [n for n in required if isinstance(n, str)] if isinstance(required, list) else []
    for name in names:  # the loader holds them to strings; the type checker cannot know
        prop = properties.get(name) if isinstance(properties, dict) else None
        about = prop.get("description") if isinstance(prop, dict) else None
        asking = f"The run's input, {name}" + ("" if not isinstance(about, str) else f" ({about})")
        line = asyncio.run(_typed(f"{asking}: "))
        typed[name] = line if _is_text(prop) else _json_or_text(line)
    return typed


async def _typed(prompt: str) -> str:
    """What is typed at ``prompt``, asked until something is.

    Read as answers are, so that those piped in after it are still there to be read.
    """
    while (line := await read_line(prompt)).strip() == "":
        if line == "":
            raise NoInputError
    return line.rstrip("\r\n")


def _is_text(prop: "JsonValue") -> bool:
    return not isinstance(prop, dict) or prop.get("type") in {None, "string"}


def _json_or_text(line: str) -> "JsonValue":
    try:
        return strict_json(line)
    except ValueError:
        return line


async def _run(
    prepared: LocalRun, given: JsonObject, tell: Callable[[JsonObject], None], *, step: bool
) -> FlowOutcome | None:
    """The run's outcome, or None when it broke: said as its done event, as a flow agent does."""

    async def listen(event: Event) -> None:
        tell(event.to_json())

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
