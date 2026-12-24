# SPDX-License-Identifier: Apache-2.0
"""``waldiez lab``: JupyterLab with waldiez's tab in it, which the package waldiez-jupyter adds.

The command is always there: without that package, or with one made for another
waldiez, it says what to install.
"""

import runpy
import sys
from importlib import metadata

import typer

from waldiez._version import __version__

from .app import app, examples

#: The package that puts waldiez in JupyterLab, and brings Lab itself.
PACKAGE = "waldiez-jupyter"


@app.command(
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
    epilog=examples("waldiez lab", "waldiez lab flows/ --no-browser", "waldiez lab -- --help"),
)
def lab(ctx: typer.Context) -> None:
    """Design and run flows in JupyterLab, with waldiez-jupyter installed.

    It is 'jupyter lab', with its own settings and defaults: whatever follows is
    given to it as it is.
    """
    missing = missing_package()
    if missing is not None:
        typer.echo(f"waldiez lab: {missing}", err=True)
        raise typer.Exit(1)
    # In this process, not one of its own: Ctrl-C is Lab's, which asks before it stops.
    sys.argv = ["jupyter-lab", *ctx.args]
    _ = runpy.run_module("jupyterlab", run_name="__main__")


def missing_package() -> str | None:
    """What to install for Lab to have waldiez in it; None when it does.

    The version counts too: one for another waldiez would not work with this one, and pip,
    not told which is wanted, passes over a pre-release for an older one that takes waldiez
    back with it.
    """
    major, minor = _series(__version__)
    wanted = f'pip install "{PACKAGE}>={major}.{minor}.0a0,<{major}.{minor + 1}"'
    try:
        there = metadata.version(PACKAGE)
    except metadata.PackageNotFoundError:
        return f"it needs {PACKAGE}: {wanted}"
    if _series(there) != (major, minor):
        return f"{PACKAGE} {there} is not for waldiez {__version__}: {wanted}"
    return None


def _series(version: str) -> tuple[int, int]:
    """The first two numbers of ``version``: what waldiez and its packages share."""
    major, minor, *_ = version.split(".")
    return int(major), int(minor)


__all__ = ["PACKAGE", "lab", "missing_package"]
