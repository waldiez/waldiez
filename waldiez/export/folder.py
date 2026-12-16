# SPDX-License-Identifier: Apache-2.0
"""A flow exported to an agent folder: what wactorz starts, and moves to a node.

The folder holds:

- ``flow.waldiez``: the flow, to read, change and export again, and what ``run.py``
  runs: the flow once, in this process, with no wactorz (`waldiez.command.run_exported`);
- ``<module>.py``: the flow, as a string, and the agent class built from it
  (`waldiez.export.build`). wactorz sends only an agent folder's ``.py`` files
  when it moves the agent to a node, so the flow lives in the module rather
  than in a ``.waldiez`` file beside it. The module is named for the agent
  (``draft-review`` → ``draft_review``), since two agents on one node cannot
  share a module name.
- the modules its module tools import, copied from the flow's own folder;
- ``requirements.txt``, ``.env.example`` and ``README.md`` (`waldiez.export.texts`).

A flow is exported only when it loads for the export path and the native engine
runs all of it, so an export never makes an agent that refuses to start. The
folder is a project of its own: exported again from its ``flow.waldiez``, into itself, it
is brought up to date.
"""

import importlib.util
import keyword
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from waldiez._version import __version__
from waldiez.engine.engines import (
    DEFAULT_ENGINE,
    LABELS,
    EngineName,
    engine_of,
    refusal,
    unsupported_on,
)
from waldiez.engine.native import uses_system_model
from waldiez.flow import Flow, FlowError, load
from waldiez.flow.model import JsonObject, McpTool, ModuleTool
from waldiez.needs import env_needs
from waldiez.tools.beside import module_beside, with_imported

from .texts import (
    FLOW_FILE,
    RUN_SCRIPT,
    Folder,
    actors,
    env_example,
    flow_text,
    module_text,
    readme,
    requirements,
    run_text,
)

#: What is never copied with a module tool's package.
_SKIPPED = shutil.ignore_patterns("__pycache__", ".*", "*.pyc")


class ExportError(ValueError):
    """A flow that cannot be exported where, or as, it was asked."""

    @classmethod
    def bad_module(cls, name: str) -> "ExportError":
        """A module name that is not a Python identifier of its own."""
        return cls(f"{name!r} cannot name the agent's module: it is not a Python identifier")

    @classmethod
    def shadows(cls, name: str) -> "ExportError":
        """A module name that would hide an importable module (``json``, ``wactorz``…)."""
        return cls(
            f"a module named {name!r} would hide the one Python already imports by that name;"
            " name the agent otherwise, or its module with --module"
        )

    @classmethod
    def no_export_for(cls, engine: EngineName, *, chosen: bool) -> "ExportError":
        """A flow to export for an engine that has no export yet."""
        said = f"an export for the {LABELS[engine]} engine is not built yet"
        if chosen:
            return cls(said)
        named = f"the flow names the {LABELS[engine]} engine"
        return cls(f"{named}: {said}; --engine wactorz exports it for the native one")

    @classmethod
    def taken(cls, name: str, where: str) -> "ExportError":
        """A module that would be written over by the folder's own ``run.py``."""
        return cls(f"{where}: a module named {name!r} would be the folder's own {RUN_SCRIPT}")

    @classmethod
    def no_tool_module(cls, tid: str, top: str, folder: Path) -> "ExportError":
        """A module tool whose module is not in the flow's folder."""
        return cls(
            f"the tool {tid} is Python code in {top}.py, which is not in {folder}:"
            " put it there, beside the flow, and export again"
        )

    @classmethod
    def files_beside(cls, tids: list[str]) -> "ExportError":
        """Module tools, whose files are beside the flow, where there is only the document."""
        return cls(
            f"its tools {', '.join(tids)} are Python files beside the flow, which are not here:"
            " download the flow to their folder, and run `waldiez export` there"
        )

    @classmethod
    def tool_named_as_agent(cls, tid: str, name: str) -> "ExportError":
        """A module tool whose module has the agent module's name."""
        return cls(f"/tools/{tid}/ref: its module {name!r} has the agent module's name")

    @classmethod
    def not_empty(cls, folder: Path) -> "ExportError":
        """An export into a folder that already holds something."""
        return cls(f"{folder} is not empty: export with --force to write over its files")


@dataclass(frozen=True)
class Exported:
    """A flow exported: where, as which module, what was written, and what to know."""

    folder: Path
    module: str
    #: The files written, by their path in the folder.
    written: list[str]
    #: What the exporter has to say (the loader's warnings, and what it could not copy).
    warnings: list[str] = field(default_factory=list[str])
    #: How the agent is started, from inside the folder.
    run_command: str = ""
    #: How the flow is run once, in this process; None when it asks wactorz agents.
    here_command: str | None = None


def export(  # noqa: PLR0913  # each is one of the export's settings, given by name but the first two
    source: Path | JsonObject,
    folder: Path | None = None,
    *,
    module: str | None = None,
    force: bool = False,
    origin: Path | None = None,
    engine: EngineName | None = None,
) -> Exported:
    """Export the flow in the file ``source``, or the document, to ``folder``; what was written.

    A document's module tools are copied from ``origin`` (by default the working
    folder), a file's from its own folder; the texts name a document's file
    for its agent. ``folder`` is by default one named for the agent, in the working folder.
    ``module`` names the agent's module (by default, the agent's name in
    snake case). ``engine`` exports it for that engine in place of the flow's own
    (`waldiez.engine.engines.engine_of`): only the native one has an export yet,
    and a flow that names another is written naming the native one. Raises `FlowError` for a
    flow that does not load or that the native engine cannot run yet, and
    `ExportError` for one that cannot be exported as asked; nothing is written then.
    """
    loaded = load(source)
    flow = _for_engine(loaded.flow, engine)
    name = module if module is not None else flow.agent.name.replace("-", "_")
    _check_module(name)
    if isinstance(source, Path):
        origin, source_name = source.resolve().parent, source.name
    else:
        origin = Path.cwd() if origin is None else origin
        source_name = f"{flow.agent.name}.waldiez"
    copies = _tool_modules(flow, origin, name)
    made = Folder(
        flow=flow,
        text=flow_text(flow),
        module=name,
        source=source_name,
        version=__version__,
        system_model=uses_system_model(flow),
        needs=env_needs(flow, folder=origin),
    )
    if folder is None:
        folder = Path(flow.agent.name)
    if folder.exists() and any(folder.iterdir()) and not force:
        raise ExportError.not_empty(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for copied in copies:
        target = folder / copied.name
        if target.resolve() == copied.resolve():  # exported again into its own folder
            continue
        if copied.is_dir():
            _ = shutil.copytree(copied, target, ignore=_SKIPPED, dirs_exist_ok=True)
        else:
            _ = shutil.copy2(copied, target)
    files = {
        FLOW_FILE: made.text + "\n",
        RUN_SCRIPT: run_text(made),
        f"{name}.py": module_text(made),
        "requirements.txt": requirements(made),
        ".env.example": env_example(made),
    }
    names = [*files, "README.md"]
    files["README.md"] = readme(made, names, [c.name for c in copies])
    for file, text in files.items():
        _ = (folder / file).write_text(text, "utf-8")
    warnings = [f"{p.severity}: {p}" for p in loaded.warnings] + _not_copied(flow)
    written = [*names, *(c.name for c in copies)]
    here = None if actors(flow) != [] else f"python {RUN_SCRIPT}"
    return Exported(folder, name, written, warnings, made.run_command, here)


def _for_engine(flow: Flow, engine: EngineName | None) -> Flow:
    """``flow`` as the folder runs it, on the engine it is exported for (`export`)."""
    chosen = engine_of(flow, engine)
    if chosen != DEFAULT_ENGINE:
        raise ExportError.no_export_for(chosen, chosen=engine is not None)
    if flow.engine not in {None, DEFAULT_ENGINE}:
        flow = flow.model_copy(update={"engine": DEFAULT_ENGINE})  # the folder runs it natively
    cannot = unsupported_on(flow, chosen, other_models=True)
    if cannot != []:
        raise FlowError(cannot, refusal(chosen))
    return flow


def _check_module(name: str) -> None:
    if f"{name}.py" == RUN_SCRIPT:
        raise ExportError.taken(name, "the agent's module")
    if not name.isidentifier() or keyword.iskeyword(name):
        raise ExportError.bad_module(name)
    if importlib.util.find_spec(name) is not None:
        raise ExportError.shadows(name)


def _tool_modules(flow: Flow, origin: Path, name: str) -> list[Path]:
    """The files and packages of the flow's module tools, and those they import beside them."""
    found: dict[str, Path] = {}
    for tid, tool in flow.tools.items():
        if not isinstance(tool, ModuleTool):
            continue
        top = tool.ref.split(":", 1)[0].split(".", 1)[0]
        if top == name:
            raise ExportError.tool_named_as_agent(tid, name)
        if f"{top}.py" == RUN_SCRIPT:
            raise ExportError.taken(top, f"/tools/{tid}/ref")
        module = module_beside(origin, top)
        if module is None:
            raise ExportError.no_tool_module(tid, top, origin)
        found[top] = module
    return with_imported(origin, list(found.values()))


def _not_copied(flow: Flow) -> list[str]:
    """What an MCP server started by a command may need that the export does not copy."""
    return [
        f"warning: /tools/{tid}/command: nothing is copied for it; put what"
        f" {' '.join(tool.command)!r} needs in the folder"
        for tid, tool in flow.tools.items()
        if isinstance(tool, McpTool) and tool.command is not None
    ]


__all__ = ["ExportError", "Exported", "export"]
