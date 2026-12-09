# SPDX-License-Identifier: Apache-2.0
"""``waldiez tools``: this machine's catalog (`waldiez.tools.catalog`), as text or JSON."""

import asyncio
import json
from typing import Annotated

import typer

from waldiez.tools.catalog import Catalog, Entry, catalog
from waldiez.tools.load import ENTRY_POINT_GROUP
from waldiez.tools.servers import ENV_VAR as SERVERS_ENV_VAR

from .app import app, examples

AsJson = Annotated[bool, typer.Option("--json", help="Print the catalog as JSON.")]


@app.command(epilog=examples("waldiez tools", "waldiez tools --json"))
def tools(as_json: AsJson = False) -> None:  # noqa: FBT002  # typer reads an option's default here
    """The tools flows can use here: registered tools and named MCP servers.

    Each says the variables it needs and whether they are set. Exits 1 when the
    server file cannot be read.
    """
    found = asyncio.run(catalog())
    if as_json:
        typer.echo(json.dumps(found.to_json(), indent=2))
    else:
        typer.echo(render(found))
    if found.problem is not None:
        raise typer.Exit(1)


def render(found: Catalog) -> str:
    """The catalog as text."""
    lines = ["Registered tools"]
    if found.tools == []:
        lines.append(
            f"  none: a package registers them in the entry-point group {ENTRY_POINT_GROUP!r},"
            " and WACTORZ_EXTENSIONS names the package"
        )
    lines += [line for entry in found.tools for line in _entry(entry, registered=True)]
    lines += ["", f"MCP servers ({SERVERS_ENV_VAR})"]
    if found.problem is not None:
        lines.append(f"  cannot be read: {found.problem}")
    elif found.servers == []:
        lines.append(f"  none: {SERVERS_ENV_VAR} names a file that lists them")
    lines += [line for entry in found.servers for line in _entry(entry, registered=False)]
    return "\n".join(lines)


def _entry(entry: Entry, *, registered: bool) -> list[str]:
    head = f"  {entry.name}"
    if entry.description is not None:
        head += f": {entry.description}"
    lines = [head]
    if entry.problem is not None:
        lines.append(f"      cannot be used: {entry.problem}")
    elif not registered:
        names = ", ".join(str(spec["name"]) for spec in entry.tools)
        lines.append(f"      tools: {names if names != '' else '(none)'}")
    for need in entry.needs:
        state = "set" if need.set else "NOT SET"
        lines.append(f"      needs {' or '.join(need.variables)} ({state})")
    return lines


__all__ = ["render", "tools"]
