# SPDX-License-Identifier: Apache-2.0
"""The ``waldiez`` command's app, and what its commands share."""

import os
import signal
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import typer

from waldiez._version import __version__
from waldiez.engine.engines import EngineName
from waldiez.settings import read


def examples(*commands: str) -> str:
    """A command's help epilog: ``commands``, one a line, under "Examples"."""
    # Rich joins an epilog's lines; a line of its own each takes an empty line between.
    return "Examples:\n\n" + "\n\n".join(f"  $ {command}" for command in commands)


app = typer.Typer(
    name="waldiez",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_enable=False,
    context_settings={"help_option_names": ["-h", "--help"]},
)


@contextmanager
def stopped_as_by_ctrl_c() -> Generator[None]:
    """A SIGTERM, or the terminal closing, stops what runs here in order, as Ctrl-C does.

    One that was set to be ignored (``nohup``) still is.
    """

    def interrupt(*_given: object) -> None:
        if signal.getsignal(signal.SIGINT) is signal.SIG_IGN:
            # A script's shell starts what it puts in the background so.
            _ = signal.signal(signal.SIGINT, signal.default_int_handler)
        signal.raise_signal(signal.SIGINT)

    named = [one for one in signal.Signals if one.name in {"SIGTERM", "SIGHUP"}]
    taken = [one for one in named if signal.getsignal(one) is signal.SIG_DFL]
    for one in taken:
        _ = signal.signal(one, interrupt)
    try:
        yield
    finally:
        for one in taken:
            _ = signal.signal(one, signal.SIG_DFL)


def _show_version(asked: bool) -> None:  # noqa: FBT001  # typer passes the flag as it is
    """Print the version and stop, when ``--version`` asked for it."""
    if asked:
        typer.echo(f"waldiez {__version__}")
        raise typer.Exit


Version = Annotated[
    bool,
    typer.Option(
        "--version",
        callback=_show_version,
        is_eager=True,
        help="Print the version and exit.",
    ),
]


@app.callback(
    epilog=examples(
        "waldiez edit flows/", "waldiez run flows/review.waldiez --llm fake -i 'a draft'"
    )
)
def _waldiez(version: Version = False) -> None:  # noqa: FBT002  # typer reads an option's default here
    """Design multi-agent flows and run them on wactorz."""
    _ = version


#: A flow file, as every command that reads one takes it.
FlowFile = Annotated[
    Path, typer.Argument(exists=True, dir_okay=False, readable=True, help="The .waldiez file.")
]

#: The system model, for the commands that run a flow.
Provider = Annotated[
    str | None,
    typer.Option(
        "--llm",
        help=(
            "The system model's provider (default: LLM_PROVIDER): anthropic, openai, ollama,"
            " nim, gemini, or fake, which answers for every model the flow names, to try it"
            " with no model or key."
        ),
    ),
]
ModelName = Annotated[
    str | None, typer.Option("--model", help="The system model (default: LLM_MODEL).")
]

#: The engine, for the commands that run or export a flow (`waldiez.engine.engines`).
EngineOption = Annotated[
    EngineName | None,
    typer.Option(
        "--engine",
        help="The engine to run it on, in place of the flow's own (default: the flow's, or"
        " wactorz: the native one).",
    ),
]


#: wactorz's settings, for the commands that start one.
EnvFile = Annotated[
    Path | None,
    typer.Option(
        "--env-file",
        exists=True,
        dir_okay=False,
        help="wactorz's settings, for a run here or on wactorz, under the environment's"
        " (default: ./.env).",
    ),
]


def settings_folder(env_file: Path | None) -> Path | None:
    """Where wactorz starts: the settings file's folder (None for ./.env: here)."""
    return None if env_file is None else env_file.resolve().parent


def settings_environ(env_file: Path | None) -> dict[str, str]:
    """The environment, over the settings in ``env_file`` (or ./.env, if there is one)."""
    # What ./.env may not set is in the environment already where a command takes it.
    return {**read(env_file, whole=False), **os.environ}


__all__ = [
    "EnvFile",
    "FlowFile",
    "ModelName",
    "Provider",
    "app",
    "settings_environ",
    "settings_folder",
]
