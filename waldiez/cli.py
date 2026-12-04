# SPDX-License-Identifier: Apache-2.0
"""The ``waldiez`` command.

``waldiez tools`` shows this machine's catalog (`waldiez.tools.catalog`), and
``waldiez validate`` says whether a flow loads, and runs here (`validation`), and
``waldiez export`` writes a flow out as an agent folder (`waldiez.export.export`).

Another package adds commands of its own through the entry-point group
``waldiez.cli``: each names a function that is given the app
(``def add(app: typer.Typer) -> None``). waldiez imports none of them
itself, so a command such as ``waldiez lab`` belongs to the package that
provides it. Only packages the deployment allows add any, by the rule wactorz
applies to its own groups (``WACTORZ_EXTENSIONS``, `wactorz.installed`): an
agent's requirements install packages too, and typing ``waldiez`` should not
run their code. One that fails to load is said, and the rest still work.
"""

import asyncio
import json
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, cast

import typer
from wactorz import installed

from waldiez.engine.native import unsupported
from waldiez.export import ExportError, export
from waldiez.flow import FlowError, load
from waldiez.flow.errors import Problem
from waldiez.flow.loader import DeployPath
from waldiez.tools.catalog import Catalog, Entry, catalog
from waldiez.tools.load import ENTRY_POINT_GROUP, EntryPoints
from waldiez.tools.servers import ENV_VAR as SERVERS_ENV_VAR

if TYPE_CHECKING:
    from collections.abc import Callable

#: Where other packages add commands.
PLUGIN_GROUP = "waldiez.cli"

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


AsJson = Annotated[bool, typer.Option("--json", help="Print the catalog as JSON.")]


@app.command()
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


FlowFile = Annotated[
    Path, typer.Argument(exists=True, dir_okay=False, readable=True, help="The .waldiez file.")
]
DataPath = Annotated[
    bool,
    typer.Option(
        "--data", help="As the flow runner loads it: with its refusals, by the default policy."
    ),
]
ProblemsAsJson = Annotated[bool, typer.Option("--json", help="Print the result as JSON.")]


@app.command()
def validate(flow: FlowFile, data: DataPath = False, as_json: ProblemsAsJson = False) -> None:  # noqa: FBT002  # typer reads an option's default here
    """Whether a flow loads, and what in it the native engine cannot run yet.

    Every problem is said with where it is. Warnings do not fail it; exits 1
    on any error.
    """
    path: DeployPath = "data" if data else "export"
    problems = validation(flow, path)
    ok = all(p.severity != "error" for p in problems)
    if as_json:
        said = [
            {"pointer": p.pointer, "message": p.message, "severity": p.severity} for p in problems
        ]
        typer.echo(json.dumps({"ok": ok, "path": path, "problems": said}, indent=2))
    else:
        errors = sum(p.severity == "error" for p in problems)
        head = "valid" if ok else f"{errors} error{'' if errors == 1 else 's'}"
        typer.echo(f"{flow}: {head} ({path} path)")
        for problem in problems:
            typer.echo(f"  {problem.severity}: {problem}")
    if not ok:
        raise typer.Exit(1)


ExportTo = Annotated[
    Path | None,
    typer.Option(
        "--output", "-o", file_okay=False, help="The folder to write (default: the agent's name)."
    ),
]
ModuleName = Annotated[
    str | None,
    typer.Option("--module", help="The agent module's name (default: the agent's, snake case)."),
]
Force = Annotated[bool, typer.Option("--force", help="Write over the folder's files.")]


@app.command(name="export")
def export_command(
    flow: FlowFile,
    output: ExportTo = None,
    module: ModuleName = None,
    force: Force = False,  # noqa: FBT002  # typer reads an option's default here
) -> None:
    """Write a flow out as an agent folder for wactorz.

    The folder holds the agent's module (the flow inside it), the modules its
    module tools import, requirements.txt, .env.example and a README. Exits 1,
    writing nothing, when the flow cannot be exported.
    """
    try:
        done = export(flow, output, module=module, force=force)
    except (FlowError, ExportError) as refused:
        typer.echo(f"{flow}: not exported: {refused}", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"{flow}: exported to {done.folder}/ as {done.module}")
    for name in done.written:
        typer.echo(f"  {name}")
    for warning in done.warnings:
        typer.echo(f"  {warning}")
    typer.echo(f"Run it from the folder: {done.run_command}")


def validation(flow: Path, path: DeployPath) -> list[Problem]:
    """Everything wrong with (or worth saying about) the flow in ``flow``, loaded for ``path``."""
    try:
        loaded = load(flow, path=path)
    except FlowError as refused:  # never without an error: it is raised for one
        return refused.problems
    cannot = [
        Problem(p.pointer, f"the native engine cannot run this yet: {p.message}")
        for p in unsupported(loaded.flow, other_models=True)
    ]
    return [*cannot, *loaded.warnings]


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


__all__ = ["PLUGIN_GROUP", "add_plugins", "app", "main", "render", "validation"]
