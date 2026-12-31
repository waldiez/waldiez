# SPDX-License-Identifier: Apache-2.0
"""A flow exported to a folder: code of its own, or the wactorz agent that waldiez runs.

By default the folder is a project in the code of the flow's engine, to run as it is or
build on, with no need of waldiez (`waldiez.export.code_folder`). With ``agent`` it is
what wactorz starts, and moves to a node, waldiez running the flow there:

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

A flow is exported only when it loads for the export path and its engine (the
native one or AG2) runs all of it, so an export never makes one that refuses to start. The
folder is a project of its own: exported again from its ``flow.waldiez``, into itself, it
is brought up to date.
"""

import importlib.util
import keyword
import shutil
from dataclasses import dataclass, field
from importlib.machinery import ModuleSpec
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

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
from waldiez.tools.beside import imports_package, module_beside, packages_needed, with_imported

from .code_folder import FRAMEWORKS, SERVER_FILE, code_files, refused, start_command
from .copied import WORKFLOW
from .errors import ExportError
from .hidden import hides, providers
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
#: The files an export of any engine, as code or as an agent, writes at the top of its folder
#: (but an agent's module, named as asked); and all of the ``workflow`` package.
EXPORTED = frozenset(
    {FLOW_FILE, RUN_SCRIPT, SERVER_FILE, "agents.py", "flow.py", "agent.py"}
    | {"requirements.txt", ".env.example", "README.md"}
)
#: Packages that every framework brings, and waldiez: no tool has to ask for them.
BROUGHT = {"pydantic", "typing-extensions"}
#: How many of the files copied that are not Python are named.
NAMED_DATA = 5
#: What is never copied with a module tool's package.
_SKIPPED = shutil.ignore_patterns("__pycache__", ".*", "*.pyc")


@dataclass(frozen=True)
class Exported:
    """A flow exported: where, as which module, what was written, and what to know."""

    folder: Path
    #: The agent's module; "" for a folder of code.
    module: str
    #: The engine it is for.
    engine: EngineName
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
    snake case), which only an ``agent`` folder has. ``engine`` exports it for that engine in
    place of the flow's own (`waldiez.engine.engines.engine_of`): the folder's flow is written
    naming it. The folder is code of its own (`waldiez.export.code_folder`), or, with
    ``agent``, the wactorz agent that waldiez runs. Raises
    `FlowError` for a flow that does not load or that its engine cannot run, and
    `ExportError` for one that cannot be exported as asked; nothing is written then.
    """
    loaded = load(source)
    flow = _for_engine(loaded.flow, engine)
    chosen = engine_of(flow)
    as_code = not agent
    if as_code:
        refused(flow, chosen)
        if module is not None:
            raise ExportError.names_no_agent()
        name, taken = "", FRAMEWORKS[chosen].own_modules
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
    files |= code_files(made, chosen, origin, copies) if as_code else _agents_files(made, copies)
    asked = _asked_for(files["requirements.txt"]) | (set[str]() if as_code else {"wactorz"})
    _none_hidden(copies, asked)
    inside = [path for copied in copies for path in _with_it(copied, origin)]
    if folder is None:
        folder = Path(flow.agent.name)
    if folder.exists() and any(folder.iterdir()) and not force:
        raise ExportError.not_empty(folder)
    left = _left_over(folder, files) if folder.exists() else []
    folder.mkdir(parents=True, exist_ok=True)
    for copied in copies:
        _copy(copied, folder / copied.name)
    for file, text in files.items():
        (folder / file).parent.mkdir(exist_ok=True)
        _ = (folder / file).write_text(text, "utf-8")
    written = [*dict.fromkeys(file.partition("/")[0] for file in files)]
    warnings = [f"{p.severity}: {p}" for p in loaded.warnings] + _not_copied(flow)
    warnings += [f"warning: {name} is from an earlier export, unused by this one" for name in left]
    if as_code:
        warnings += [
            f"warning: {c.name} imports waldiez, so requirements.txt asks for it"
            for c in copies
            if imports_package(c, "waldiez")
        ]
    warnings += _not_asked_for(origin, copies, asked) + _data(origin, inside)
    written += [c.name for c in copies]
    here = None if actors(flow) != [] else f"python {RUN_SCRIPT}"
    start = made.run_command
    if as_code:
        start = start_command(made) if chosen == "wactorz" else ""
    return Exported(folder, name, chosen, written, warnings, start, here)


def _left_over(folder: Path, files: dict[str, str]) -> list[str]:
    """What an earlier export wrote in ``folder`` that ``files`` do not: left as it is, and said."""
    found = [
        path.relative_to(folder).as_posix()
        for path in folder.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    ]
    own = [name for name in found if name in EXPORTED or name.startswith(f"{WORKFLOW}/")]
    return sorted(name for name in own if name not in files)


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


def _with_it(copied: Path, origin: Path) -> list[Path]:
    """The files that go with ``copied``, a module or a package of ``origin``.

    Raises `ExportError` for a link in a package to what is outside the flow's folder: whoever
    made the flow would have files of the reader's own go with an export.
    """
    if not copied.is_dir():
        return [copied]
    within = (origin.resolve(), copied.resolve())
    found: list[Path] = []
    folders = [copied]
    for folder in folders:  # it grows as more are found
        names = sorted(path.name for path in folder.iterdir())
        for name in sorted({*names} - _SKIPPED(str(folder), names)):
            path = folder / name
            if not any(path.resolve().is_relative_to(own) for own in within):
                raise ExportError.links_out(path.relative_to(origin).as_posix())
            (folders if path.is_dir() else found).append(path)
    return found


def _data(origin: Path, files: list[Path]) -> list[str]:
    """What is copied that is not Python, said: a key or a list of customers may be among it."""
    data = [p.relative_to(origin).as_posix() for p in files if p.suffix not in {".py", ".pyi"}]
    if data == []:
        return []
    more = "" if len(data) <= NAMED_DATA else f" and {len(data) - NAMED_DATA} more"
    named = ", ".join(data[:NAMED_DATA])
    return [f"warning: copied with its tools, and not Python: {named}{more}. See what is in them"]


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
    found = importlib.util.find_spec(name)
    if found is not None and not _is_an_export(found):
        raise ExportError.shadows(name)


def _is_an_export(found: ModuleSpec) -> bool:
    """Whether the module ``found`` is an agent exported before: here where that agent runs."""
    if not found.has_location or found.origin is None:
        return False
    return (Path(found.origin).parent / FLOW_FILE).is_file()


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


def _none_hidden(copies: list[Path], asked: set[str]) -> None:
    """Raise `ExportError` for a tool's module that hides one the folder's code imports."""
    for copied in copies:
        if hides(copied.stem, asked):
            raise ExportError.tool_hides(copied.stem)


def _asked_for(requirements: str) -> set[str]:
    """The packages ``requirements``, a ``requirements.txt``, names."""
    found: set[str] = set()
    for line in requirements.splitlines():
        try:
            found.add(canonicalize_name(Requirement(line).name))
        except InvalidRequirement:  # a comment, or pip's own syntax
            continue
    return found


def _not_asked_for(origin: Path, copies: list[Path], asked: set[str]) -> list[str]:
    """What the tools' modules import that nothing ``asked`` for installs, but by chance.

    A package is told by the name it is installed under here, which may not be the one
    it is imported by (``PIL`` is ``pillow``'s).
    """
    needed = [(module.name, name) for module in copies for name in packages_needed(origin, module)]
    if needed == []:
        return []
    installed = providers()
    found: list[str] = []
    for module, name in needed:
        packages = {canonicalize_name(package) for package in installed.get(name, [])}
        if (asked | BROUGHT).isdisjoint(packages | {canonicalize_name(name)}):
            package = f'"{packages.pop()}"' if len(packages) == 1 else "the package it is from"
            found.append(
                f"warning: {module} imports {name}, which requirements.txt does not ask for:"
                f" put {package} in the `requires` of its tool"
            )
    return found


def _not_copied(flow: Flow) -> list[str]:
    """What an MCP server started by a command may need that the export does not copy."""
    return [
        f"warning: /tools/{tid}/command: nothing is copied for it; put what"
        f" {' '.join(tool.command)!r} needs in the folder"
        for tid, tool in flow.tools.items()
        if isinstance(tool, McpTool) and tool.command is not None
    ]


__all__ = ["Exported", "export"]
