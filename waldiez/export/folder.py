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

For the AG2 engine the folder is, unless the agent is asked for, AG2 code of its own,
which neither wactorz nor waldiez is needed to run (`waldiez.export.ag2_folder`).

A flow is exported only when it loads for the export path and its engine (the
native one or AG2) runs all of it, so an export never makes an agent that refuses to start. The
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
    EngineName,
    engine_of,
    refusal,
    unsupported_on,
)
from waldiez.engine.native import uses_system_model
from waldiez.flow import Flow, FlowError, load
from waldiez.flow.model import JsonObject, McpTool, ModuleTool
from waldiez.needs import env_needs
from waldiez.tools.beside import imports_package, module_beside, with_imported

from .ag2_folder import OWN_MODULES, WORKFLOW, WORKFLOW_FOLDER, left_out, plain, refused
from .errors import ExportError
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

#: The names of an agent folder's own modules, besides the agent's.
AGENT_FOLDERS_OWN = ("run",)
#: What is never copied with a module tool's package.
_SKIPPED = shutil.ignore_patterns("__pycache__", ".*", "*.pyc")


@dataclass(frozen=True)
class Exported:
    """A flow exported: where, as which module, what was written, and what to know."""

    folder: Path
    #: The agent's module; "" for a folder of AG2 code, which has none.
    module: str
    #: The files written, by their path in the folder.
    written: list[str]
    #: What the exporter has to say (the loader's warnings, and what it could not copy).
    warnings: list[str] = field(default_factory=list[str])
    #: How the agent is started, from inside the folder; "" when there is none.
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
    agent: bool = False,
) -> Exported:
    """Export the flow in the file ``source``, or the document, to ``folder``; what was written.

    A document's module tools are copied from ``origin`` (by default the working
    folder), a file's from its own folder; the texts name a document's file
    for its agent. ``folder`` is by default one named for the agent, in the working folder.
    ``module`` names the agent's module (by default, the agent's name in
    snake case). ``engine`` exports it for that engine in place of the flow's own
    (`waldiez.engine.engines.engine_of`): the folder's flow is written naming it. For
    AG2 the folder is AG2 code of its own (`waldiez.export.ag2_folder`), with no agent for
    wactorz; with ``agent``, it is the agent, which runs the flow on AG2. Raises
    `FlowError` for a flow that does not load or that its engine cannot run, and
    `ExportError` for one that cannot be exported as asked; nothing is written then.
    """
    loaded = load(source)
    flow = _for_engine(loaded.flow, engine)
    as_code = engine_of(flow) == "ag2" and not agent
    if as_code:
        refused(flow)
        if module is not None:
            raise ExportError.names_no_agent()
        name, taken = "", OWN_MODULES
    else:
        name = module if module is not None else flow.agent.name.replace("-", "_")
        _check_module(name)
        taken = AGENT_FOLDERS_OWN
    if isinstance(source, Path):
        origin, source_name = source.resolve().parent, source.name
    else:
        origin = Path.cwd() if origin is None else origin
        source_name = f"{flow.agent.name}.waldiez"
    copies = _tool_modules(flow, origin, name, taken)
    made = Folder(
        flow=flow,
        text=flow_text(flow),
        module=name,
        source=source_name,
        version=__version__,
        system_model=uses_system_model(flow),
        needs=env_needs(flow, folder=origin),
    )
    files = {FLOW_FILE: made.text + "\n"}
    files |= plain(made, origin, copies) if as_code else _agents_files(made, copies)
    if folder is None:
        folder = Path(flow.agent.name)
    if folder.exists() and any(folder.iterdir()) and not force:
        raise ExportError.not_empty(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for copied in copies:
        _copy(copied, folder / copied.name)
    for file, text in files.items():
        _ = (folder / file).write_text(text, "utf-8")
    written = [*files]
    if as_code:
        without = shutil.ignore_patterns("__pycache__", *left_out(flow))
        _ = shutil.copytree(WORKFLOW_FOLDER, folder / WORKFLOW, ignore=without, dirs_exist_ok=True)
        written.append(WORKFLOW)
    warnings = [f"{p.severity}: {p}" for p in loaded.warnings] + _not_copied(flow)
    if as_code:
        warnings += [
            f"warning: {c.name} imports waldiez, so requirements.txt asks for it"
            for c in copies
            if imports_package(c, "waldiez")
        ]
    written += [c.name for c in copies]
    here = None if actors(flow) != [] else f"python {RUN_SCRIPT}"
    start = "" if as_code else made.run_command
    return Exported(folder, name, written, warnings, start, here)


def _agents_files(made: Folder, copies: list[Path]) -> dict[str, str]:
    """The files of an agent's folder, by name, but for its flow's."""
    files = {
        RUN_SCRIPT: run_text(made),
        f"{made.module}.py": module_text(made),
        "requirements.txt": requirements(made),
        ".env.example": env_example(made),
    }
    names = [FLOW_FILE, *files, "README.md"]
    files["README.md"] = readme(made, names, [c.name for c in copies])
    return files


def _copy(copied: Path, target: Path) -> None:
    """``copied``, a module or a package, as ``target``."""
    if target.resolve() == copied.resolve():  # exported again into its own folder
        return
    if copied.is_dir():
        _ = shutil.copytree(copied, target, ignore=_SKIPPED, dirs_exist_ok=True)
    else:
        _ = shutil.copy2(copied, target)


def _for_engine(flow: Flow, engine: EngineName | None) -> Flow:
    """``flow`` as the folder runs it, on the engine it is exported for (`export`)."""
    chosen = engine_of(flow, engine)
    if chosen == "langgraph":
        raise ExportError.no_export_for(chosen, chosen=engine is not None)
    if engine_of(flow) != chosen:
        flow = flow.model_copy(update={"engine": chosen})  # what the folder runs it on
    cannot = unsupported_on(flow, chosen, other_models=True)
    if cannot != []:
        raise FlowError(cannot, refusal(chosen))
    return flow


def _check_module(name: str) -> None:
    if name in AGENT_FOLDERS_OWN:
        raise ExportError.taken(name, "the agent's module")
    if not name.isidentifier() or keyword.iskeyword(name):
        raise ExportError.bad_module(name)
    if importlib.util.find_spec(name) is not None:
        raise ExportError.shadows(name)


def _tool_modules(flow: Flow, origin: Path, name: str, taken: tuple[str, ...]) -> list[Path]:
    """The files and packages of the flow's module tools, and those they import beside them.

    ``name`` is the agent's module, ``taken`` the folder's other modules.
    """
    found: dict[str, Path] = {}
    for tid, tool in flow.tools.items():
        if not isinstance(tool, ModuleTool):
            continue
        top = tool.ref.split(":", 1)[0].split(".", 1)[0]
        if top == name:
            raise ExportError.tool_named_as_agent(tid, name)
        if top in taken:
            raise ExportError.taken(top, f"/tools/{tid}/ref")
        module = module_beside(origin, top)
        if module is None:
            raise ExportError.no_tool_module(tid, top, origin)
        found[top] = module
    copies = with_imported(origin, list(found.values()))
    for copied in copies:
        if copied.stem in taken:
            raise ExportError.taken(copied.stem, "a module its tools import")
    return copies


def _not_copied(flow: Flow) -> list[str]:
    """What an MCP server started by a command may need that the export does not copy."""
    return [
        f"warning: /tools/{tid}/command: nothing is copied for it; put what"
        f" {' '.join(tool.command)!r} needs in the folder"
        for tid, tool in flow.tools.items()
        if isinstance(tool, McpTool) and tool.command is not None
    ]


__all__ = ["Exported", "export"]
