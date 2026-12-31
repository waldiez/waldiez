# SPDX-License-Identifier: Apache-2.0
"""``waldiez validate`` and ``waldiez export``: a flow checked, or written out as a folder."""

import json
import os
from pathlib import Path
from typing import Annotated

import typer

from waldiez.engine.engines import LABELS, EngineName, engine_of, unsupported_on
from waldiez.export import ExportError, export
from waldiez.flow import FlowError, load
from waldiez.flow.errors import Problem
from waldiez.flow.loader import DeployPath
from waldiez.flow.policy import DataPathPolicy, PolicyError
from waldiez.tools.beside import missing_modules

from .app import EngineOption, FlowFile, app, examples

DataPath = Annotated[
    bool,
    typer.Option(
        "--data",
        help="As wactorz's flow runner loads it (a flow sent to a running wactorz as data):"
        " with what it refuses by the WALDIEZ_* settings (their defaults where unset)."
        " Without it, as an export (the flow made an agent of its own).",
    ),
]
ProblemsAsJson = Annotated[bool, typer.Option("--json", help="Print the result as JSON.")]


@app.command(
    epilog=examples(
        "waldiez validate review.waldiez", "waldiez validate review.waldiez --data --json"
    )
)
def validate(
    flow: FlowFile,
    data: DataPath = False,  # noqa: FBT002  # typer reads an option's default here
    as_json: ProblemsAsJson = False,  # noqa: FBT002  # typer reads an option's default here
    engine: EngineOption = None,
) -> None:
    """Whether a flow loads, and what in it its engine cannot run yet.

    Every problem is said with where it is. Warnings do not fail it; exits 1
    on any error.
    """
    path: DeployPath = "data" if data else "export"
    try:
        problems = validation(flow, path, engine)
    except PolicyError as unreadable:
        typer.echo(f"{flow}: not validated: {unreadable}", err=True)
        raise typer.Exit(1) from None
    ok = all(p.severity != "error" for p in problems)
    if as_json:
        said = [
            {"pointer": p.pointer, "message": p.message, "severity": p.severity} for p in problems
        ]
        typer.echo(json.dumps({"ok": ok, "path": path, "problems": said}, indent=2))
    else:
        errors = sum(p.severity == "error" for p in problems)
        head = "valid" if ok else f"{errors} error{'' if errors == 1 else 's'}"
        typer.echo(f"{flow}: {head} ({AS_WORDS[path]})")
        for problem in problems:
            typer.echo(f"  {problem.severity}: {problem}")
    if not ok:
        raise typer.Exit(1)


#: How each way of loading a flow is said after the result.
AS_WORDS: dict[DeployPath, str] = {"data": "on the flow runner", "export": "as an export"}

#: How code of each engine's is said.
CODE_FOR: dict[EngineName, str] = {
    "wactorz": "code on wactorz",
    "ag2": "AG2 code",
    "langgraph": "LangGraph code",
}

ExportTo = Annotated[
    Path | None,
    typer.Option(
        "--output", "-o", file_okay=False, help="The folder to write (default: the agent's name)."
    ),
]
ModuleName = Annotated[
    str | None,
    typer.Option(
        "--module",
        help="With --agent: its module's name (default: the agent's, snake case).",
    ),
]
AsAgent = Annotated[
    bool,
    typer.Option(
        "--agent",
        help="The agent for wactorz that waldiez runs, on the flow's engine, rather than code"
        " of its own: its runs go on after a restart, and the dashboard draws them.",
    ),
]
Force = Annotated[bool, typer.Option("--force", help="Write over the folder's files.")]


@app.command(
    name="export",
    epilog=examples(
        "waldiez export review.waldiez",
        "waldiez export review.waldiez --engine ag2   # as AG2 code",
        "waldiez export review.waldiez --engine langgraph   # as LangGraph code",
        "waldiez export review.waldiez --agent -o agents/review --force",
    ),
)
def export_command(  # noqa: PLR0913, PLR0917  # each is one of the command's options
    flow: FlowFile,
    output: ExportTo = None,
    module: ModuleName = None,
    force: Force = False,  # noqa: FBT002  # typer reads an option's default here
    engine: EngineOption = None,
    agent: AsAgent = False,  # noqa: FBT002  # typer reads an option's default here
) -> None:
    """Write a flow out as code of its own: to run as it is, or to build on.

    The folder has the flow's agents (agents.py), who speaks when (flow.py), a
    script that runs it once (run.py) and a README, in the code of the flow's
    engine (--engine: another one's). It needs no waldiez. With --agent it is
    the agent that waldiez runs on wactorz instead. Exits 1, writing nothing,
    when the flow cannot be exported.
    """
    try:
        done = export(flow, output, module=module, force=force, engine=engine, agent=agent)
    except (FlowError, ExportError, OSError) as refused:
        typer.echo(f"{flow}: not exported: {refused}", err=True)
        raise typer.Exit(1) from None
    what = CODE_FOR[done.engine] if done.module == "" else done.module
    typer.echo(f"{flow}: exported to {done.folder}/ as {what}")
    for name in done.written:
        typer.echo(f"  {name}")
    for warning in done.warnings:
        typer.echo(f"  {warning}")
    if done.here_command is not None:
        typer.echo(f"Run it here, from the folder: {done.here_command}")
    if done.run_command != "":
        typer.echo(f"Run it on wactorz, from the folder: {done.run_command}")


def validation(flow: Path, path: DeployPath, engine: EngineName | None = None) -> list[Problem]:
    """Everything wrong with (or worth saying about) the flow in ``flow``, loaded for ``path``.

    What its engine cannot run yet is said of the engine ``engine`` names, else
    the flow's own (`waldiez.engine.engines.engine_of`). The data path judges by
    the environment's policy (`DataPathPolicy.from_env`), as the flow runner here
    would; `PolicyError` when it cannot be read.
    """
    policy = DataPathPolicy.from_env(os.environ) if path == "data" else None
    try:
        loaded = load(flow, path=path, policy=policy)
    except FlowError as refused:  # never without an error: it is raised for one
        return refused.problems
    chosen = engine_of(loaded.flow, engine)
    cannot = [
        Problem(p.pointer, f"the {LABELS[chosen]} engine cannot run this yet: {p.message}")
        for p in unsupported_on(loaded.flow, chosen, other_models=True)
    ]
    missing = missing_modules(loaded.flow, flow.resolve().parent) if path == "export" else []
    return [*cannot, *loaded.warnings, *missing]


__all__ = ["export_command", "validate", "validation"]
