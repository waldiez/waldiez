# SPDX-License-Identifier: Apache-2.0
"""The ``waldiez`` command's app, and what its commands share."""

from pathlib import Path
from typing import Annotated

import typer

app = typer.Typer(
    name="waldiez",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_enable=False,
    context_settings={"help_option_names": ["-h", "--help"]},
)


@app.callback()
def _waldiez() -> None:
    """Design multi-agent flows and run them on wactorz."""


#: A flow file, as every command that reads one takes it.
FlowFile = Annotated[
    Path, typer.Argument(exists=True, dir_okay=False, readable=True, help="The .waldiez file.")
]

__all__ = ["FlowFile", "app"]
