# SPDX-License-Identifier: Apache-2.0
"""``waldiez edit``: the editor on this machine, for the flows in one folder (`waldiez.edit`).

The server stays up until Ctrl-C; the page it serves opens in the browser
unless ``--no-browser`` says otherwise.
"""

import asyncio
import errno
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer

from waldiez.edit import (
    EVERY_INTERFACE,
    HOST,
    Editing,
    FolderError,
    editing_of,
    new_token,
    start,
)
from waldiez.launch import Launch
from waldiez.settings import GIVEN, left_out

from .app import (
    EnvFile,
    ModelName,
    Provider,
    app,
    examples,
    settings_environ,
    settings_folder,
    stopped_as_by_ctrl_c,
)

Where = Annotated[
    Path | None,
    typer.Argument(
        help="A folder (its .waldiez files), or a .waldiez file to open, written or not"
        " (default: this folder).",
    ),
]
Port = Annotated[
    int, typer.Option(help="The port to listen on (default: any free one).", min=0, max=65535)
]
InContainer = Annotated[
    bool,
    typer.Option(
        "--in-container",
        help="Listen on every interface, as a container's published port needs, and open no"
        " browser. Publish the port on 127.0.0.1: only there does it answer.",
    ),
]
NoBrowser = Annotated[
    bool, typer.Option("--no-browser", help="Say the address, without opening it.")
]


@app.command(
    epilog=examples("waldiez edit", "waldiez edit flows/", "waldiez edit new.waldiez --llm fake")
)
def edit(  # noqa: PLR0913, PLR0917  # each is one of the command's options, as typer reads them
    where: Where = None,
    port: Port = 0,
    no_browser: NoBrowser = False,  # noqa: FBT002  # typer reads an option's default here
    in_container: InContainer = False,  # noqa: FBT002  # and here
    llm: Provider = None,
    model: ModelName = None,
    env_file: EnvFile = None,
) -> None:
    """Design flows in the browser: the editor, on this machine, for one folder's flows.

    Its address carries a token: only a page opened from it reads or writes the
    folder's files and runs flows: here, or on a wactorz started for the run, as
    'waldiez run' and 'waldiez run --wactorz' do. Ctrl-C stops it.
    """
    environ = settings_environ(env_file)
    if env_file is None:
        for name in left_out(environ):
            typer.echo(
                f"waldiez edit: {name} in .env is not used, as it starts programs:"
                " --env-file .env takes it",
                err=True,
            )
    launch = Launch(environ, llm, model, cwd=settings_folder(env_file))
    try:
        editing = editing_of(
            Path() if where is None else where, new_token(), environ, launch=launch
        )
    except FolderError as refused:
        typer.echo(f"waldiez edit: {refused}", err=True)
        raise typer.Exit(1) from None
    opener: Callable[[str], object] = _say if no_browser or in_container else open_page
    host = EVERY_INTERFACE if in_container else HOST
    try:
        with stopped_as_by_ctrl_c():
            asyncio.run(serve(editing, port, opener, host))
    except OSError as refused:  # the port is taken, or not ours to listen on
        typer.echo(f"waldiez edit: {_listen_refused(refused, port)}", err=True)
        raise typer.Exit(1) from None
    except KeyboardInterrupt:
        typer.echo("\nwaldiez edit: stopped", err=True)


async def serve(
    editing: Editing, port: int, opener: Callable[[str], object], host: str = HOST
) -> None:
    """Serve ``editing`` until cancelled, handing ``opener`` an address once it is up.

    Not the one it says, but one that opens once: others on this machine can read what a
    browser is started with.
    """
    started = await start(editing, port, host)
    typer.echo(f"Editing {editing.folder.root} at {started.url}")
    typer.echo("Ctrl-C stops it.")
    _ = opener(started.once)
    try:
        _ = await asyncio.Event().wait()
    finally:
        await started.runner.cleanup()


def open_page(url: str) -> None:
    """Open ``url`` in the browser, by the environment as it was given to this command.

    By a process of its own, since what opens it obeys variables (``BROWSER``) that the
    ``.env`` of the folder being edited may have set in this one's.
    """
    _ = subprocess.Popen(  # noqa: S603  # Python's own, on our address
        [sys.executable, "-I", "-m", "webbrowser", url],
        env=dict(GIVEN),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
    )


def _listen_refused(refused: OSError, port: int) -> str:
    """Why the server could not listen, said for the person who asked for ``port``."""
    if refused.errno == errno.EADDRINUSE:
        return (
            f"port {port} is taken: another program listens on it; pick another with"
            " --port, or leave --port out for any free one"
        )
    if refused.errno == errno.EACCES:
        return f"port {port} is not one this user may listen on: pick one above 1023 with --port"
    return str(refused) if refused.strerror is None else refused.strerror


def _say(url: str) -> None:
    """The browser is not opened: the address above is the way in."""
    del url


__all__ = ["edit", "serve"]
