# SPDX-License-Identifier: Apache-2.0
"""The ``waldiez`` command.

A module per command, on the one app (`app`):

- ``waldiez tools`` (`tools`): this machine's catalog (`waldiez.tools.catalog`);
- ``waldiez validate`` and ``waldiez export`` (`flows`): whether a flow loads and runs
  here, and the flow written out as an agent folder (`waldiez.export.export`);
- ``waldiez run`` (`run`): the flow run once, here (`waldiez.local`), at the terminal
  (`terminal`);
- ``waldiez edit`` (`edit`): the editor on this machine, for one folder's flows
  (`waldiez.edit`);
- ``waldiez lab`` (`lab`): JupyterLab with waldiez in it, or what to install for that;
- ``waldiez stdio`` (`stdio`): the same for an editor that starts it, as VS Code's extension does.

Another package adds commands of its own through the entry-point group
``waldiez.cli``: each names a function that is given the app
(``def add(app: typer.Typer) -> None``). waldiez imports none of them
itself. Only packages the deployment allows add any, by the rule wactorz
applies to its own groups (``WACTORZ_EXTENSIONS``, `wactorz.installed`): an
agent's requirements install packages too, and typing ``waldiez`` should not
run their code. One that fails to load is said, and the rest still work.
"""

from typing import TYPE_CHECKING, cast

import typer
from wactorz import installed

from waldiez.tools.load import EntryPoints

from . import edit, flows, lab, run, stdio, tools
from .app import app
from .flows import validation
from .tools import render

if TYPE_CHECKING:
    from collections.abc import Callable

#: Where other packages add commands.
PLUGIN_GROUP = "waldiez.cli"


def add_plugins(
    target: typer.Typer, entry_points: EntryPoints = installed.entry_points
) -> list[str]:
    """Give ``target`` the commands of the ``waldiez.cli`` group; what failed, said.

    ``entry_points`` gives the group's entry points from the packages allowed.
    """
    failed: list[str] = []
    for ep in entry_points(PLUGIN_GROUP):
        try:
            add = ep.load()
            if not callable(add):
                msg = f"{type(add).__name__} is not a function"
                raise TypeError(msg)  # noqa: TRY301  # said as any other failure
            _ = cast("Callable[[typer.Typer], object]", add)(target)
        except Exception as problem:  # noqa: BLE001  # another package's code
            failed.append(f"{ep.name} ({ep.value}): {type(problem).__name__}: {problem}")
    return failed


def main() -> None:
    """Run the command line, with every command another package adds."""
    for failure in add_plugins(app):
        typer.echo(f"waldiez: a {PLUGIN_GROUP} command could not be added: {failure}", err=True)
    app()


__all__ = [
    "PLUGIN_GROUP",
    "add_plugins",
    "app",
    "edit",
    "flows",
    "lab",
    "main",
    "render",
    "run",
    "stdio",
    "tools",
    "validation",
]
