# SPDX-License-Identifier: Apache-2.0
"""``waldiez edit``: the editor on this machine, for the flows in one folder (`waldiez.edit`).

The server stays up until Ctrl-C; the page it serves opens in the browser
unless ``--no-browser`` says otherwise.
"""

import asyncio
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer

from waldiez.edit import Editing, FolderError, editing_of, new_token, start

from .app import ModelName, Provider, app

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
NoBrowser = Annotated[
    bool, typer.Option("--no-browser", help="Say the address, without opening it.")
]


@app.command()
def edit(
    where: Where = None,
    port: Port = 0,
    no_browser: NoBrowser = False,  # noqa: FBT002  # typer reads an option's default here
    llm: Provider = None,
    model: ModelName = None,
) -> None:
    """Design flows in the browser: the editor, on this machine, for one folder's flows.

    Its address carries a token: only a page opened from it reads or writes the
    folder's files and runs flows, here, as ``waldiez run`` does. Ctrl-C stops it.
    """
    try:
        editing = editing_of(Path() if where is None else where, new_token(), llm=llm, model=model)
    except FolderError as refused:
        typer.echo(f"waldiez edit: {refused}", err=True)
        raise typer.Exit(1) from None
    opener: Callable[[str], object] = _say if no_browser else webbrowser.open
    try:
        asyncio.run(serve(editing, port, opener))
    except OSError as refused:  # the port is taken, or not ours to listen on
        typer.echo(f"waldiez edit: {refused}", err=True)
        raise typer.Exit(1) from None
    except KeyboardInterrupt:
        typer.echo("\nwaldiez edit: stopped", err=True)


async def serve(editing: Editing, port: int, opener: Callable[[str], object]) -> None:
    """Serve ``editing`` until cancelled, handing its address to ``opener`` once it is up."""
    started = await start(editing, port)
    typer.echo(f"Editing {editing.folder.root} at {started.url}")
    typer.echo("Ctrl-C stops it.")
    _ = opener(started.url)
    try:
        _ = await asyncio.Event().wait()
    finally:
        await started.runner.cleanup()


def _say(url: str) -> None:
    """The browser is not opened: the address above is the way in."""
    del url


__all__ = ["edit", "serve"]
