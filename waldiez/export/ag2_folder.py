# SPDX-License-Identifier: Apache-2.0
"""A flow as AG2 code that runs with no waldiez: what its folder's files say.

``agents.py`` has plain AG2 agents, which work with or without the flow, and ``flow.py``
the flow on them, both written for a person to read and go on from; ``run.py`` runs it
once at the terminal; the ``workflow`` package (`WORKFLOW`) is copied beside them as it
is. What such code cannot do is refused (`refused`): asking wactorz agents, and looking
an MCP server up by the name a deployment gives it.
"""

from collections.abc import Mapping
from importlib.metadata import EntryPoint
from pathlib import Path
from typing import cast

from wactorz import installed

from waldiez.flow import Flow
from waldiez.flow.model import McpTool, ModuleTool, RegisteredTool
from waldiez.tools.beside import imports_beside, imports_package, module_beside
from waldiez.tools.load import ENTRY_POINT_GROUP

from .ag2_agents import Function, agent_names, agents_text
from .ag2_graphs import flow_text
from .errors import ExportError
from .texts import (
    FLOW_FILE,
    RUN_SCRIPT,
    Folder,
    actors,
    in_docstring,
    need_lines,
    packages,
)

#: The package copied into every folder, and where it is here.
WORKFLOW = "workflow"
WORKFLOW_FOLDER = Path(__file__).resolve().with_name("_workflow")
#: Its module an MCP server needs, left out of the folder of a flow with none.
SERVERS_MODULE = "servers.py"
#: The names of the folder's own modules, which none of the flow's may have.
OWN_MODULES = ("agents", "flow", "run", WORKFLOW)
#: The AG2 the code is written for (as waldiez's ``ag2`` extra).
AG2_VERSION = ">=1.4.1,<1.5"
#: What the folder's own code imports besides it.
IMPORTED = ("jsonschema>=4.23", "python-dotenv>=1.0")
#: The AG2 extra of each provider, those asked as OpenAI is among them.
EXTRAS: Mapping[str, str] = {
    "anthropic": "anthropic",
    "openai": "openai",
    "gemini": "gemini",
    "nim": "openai",
    "ollama": "openai",
}


def refused(flow: Flow) -> None:
    """Raise `ExportError` for what in ``flow`` AG2 code alone cannot do."""
    asked = actors(flow)
    if asked != []:
        raise ExportError.asks_actors(asked)
    for tid, tool in flow.tools.items():
        if isinstance(tool, McpTool) and tool.server is not None:
            raise ExportError.named_server(tid, tool.server)


def plain(folder: Folder, origin: Path, copied: list[Path]) -> dict[str, str]:
    """The files of ``folder`` by name, but for what is copied into it.

    ``origin`` is where the flow's own modules are, ``copied`` those that go with it.
    """
    flow = folder.flow
    registered = _registered(flow)
    functions = _functions(flow, origin, registered)
    about = f"{in_docstring(flow.name)}: {{}}, exported by waldiez {folder.version}."
    uses_waldiez = any(imports_package(module, "waldiez") for module in copied)
    files = {
        "agents.py": agents_text(flow, functions, about.format("its agents")),
        "flow.py": flow_text(flow, functions, about.format("its conversations")),
        RUN_SCRIPT: _run_text(flow),
        "requirements.txt": _requirements(folder, registered, uses_waldiez=uses_waldiez),
        ".env.example": _env_example(folder),
    }
    files["README.md"] = _readme(
        folder, functions, [c.name for c in copied], uses_waldiez=uses_waldiez
    )
    return files


def left_out(flow: Flow) -> list[str]:
    """What of the `WORKFLOW` package a folder for ``flow`` does not need."""
    has_servers = any(isinstance(t, McpTool) for t in flow.tools.values())
    return [] if has_servers else [SERVERS_MODULE]


def _registered(flow: Flow) -> dict[str, EntryPoint]:
    """The entry point of each registered tool of ``flow``, by the tool's id."""
    wanted = {tid: t.name for tid, t in flow.tools.items() if isinstance(t, RegisteredTool)}
    if wanted == {}:
        return {}
    offered = cast("list[EntryPoint]", installed.entry_points(ENTRY_POINT_GROUP))
    by_name = {ep.name: ep for ep in offered}
    return {tid: by_name[name] for tid, name in wanted.items()}


def _functions(
    flow: Flow, origin: Path, registered: Mapping[str, EntryPoint]
) -> dict[str, Function]:
    """Where the function of each module and registered tool is."""
    found: dict[str, Function] = {}
    for tid, tool in flow.tools.items():
        if isinstance(tool, ModuleTool):
            module, _, attribute = tool.ref.partition(":")
            beside = module_beside(origin, module.partition(".")[0])
            together = beside is not None and imports_beside(origin, beside)
            found[tid] = Function(module, attribute, together)
        elif tid in registered:
            module, _, attribute = registered[tid].value.partition(":")
            found[tid] = Function(module, attribute)
    return found


def _run_text(flow: Flow) -> str:
    return f'''"""Run {in_docstring(flow.name)} once, here.

    python {RUN_SCRIPT} "the input"

The input is text, or a JSON object. A person in the flow answers at the terminal. The
models and keys are read from the .env beside this file (see .env.example).
"""

from pathlib import Path

from dotenv import load_dotenv

if __name__ == "__main__":
    load_dotenv(Path(__file__).resolve().with_name(".env"))
    # Only now: the models read the environment as they are made.
    from flow import FLOW
    from workflow.terminal import main

    main(FLOW)
'''


def _requirements(
    folder: Folder, registered: Mapping[str, EntryPoint], *, uses_waldiez: bool
) -> str:
    """``requirements.txt``: AG2 with the extras the flow needs, and the flow's packages."""
    flow = folder.flow
    extras = {EXTRAS[m.provider] for m in flow.models.values() if m.provider in EXTRAS}
    lines = ["# What the exported flow needs installed (made by waldiez export)."]
    if folder.system_model:
        extras.add(EXTRAS["anthropic"])
        others = ", ".join(f"{p}: ag2[{e}]" for p, e in EXTRAS.items() if p != "anthropic")
        lines.append(f"# For another LLM_PROVIDER than anthropic, its own extra too ({others}).")
    if any(isinstance(t, McpTool) for t in flow.tools.values()):
        extras.add("mcp")
    named = "" if extras == set() else f"[{','.join(sorted(extras))}]"
    lines += [f"ag2{named}{AG2_VERSION}", *IMPORTED]
    if uses_waldiez:
        lines.append(f"waldiez=={folder.version}")
    dists = [entry_point.dist for entry_point in registered.values()]
    lines += [f"{dist.name}=={dist.version}" for dist in dists if dist is not None]
    return "\n".join(dict.fromkeys([*lines, *packages(flow)])) + "\n"


def _env_example(folder: Folder) -> str:
    """``.env.example``: every variable the flow needs, with what needs it."""
    lines = [
        "# The variables this flow needs (made by waldiez export): copy to .env, beside",
        f"# {RUN_SCRIPT}, and fill them in. Set in the environment, they win.",
    ]
    if folder.system_model:
        lines += [
            "",
            "# The model the flow leaves to where it runs: anthropic, openai, gemini, nim or",
            "# ollama, the model's name there, and its key.",
            "LLM_PROVIDER=anthropic",
            "LLM_MODEL=",
            "LLM_API_KEY=",
        ]
    return "\n".join(lines + need_lines(folder.needs)) + "\n"


def _agents_used(flow: Flow, functions: Mapping[str, Function]) -> str:
    """How an agent of ``agents.py`` is used with no flow."""
    names = [*agent_names(flow, functions).values()]
    if names == []:
        return "The flow has none: no model speaks in it."
    listed = ", ".join(f"`{name}`" for name in names)
    return f"""Those in `agents.py` are plain `ag2.Agent` objects, so they work with all of
AG2, with or without the flow: {listed}.

```python
from dotenv import load_dotenv

load_dotenv()  # before the agents, whose models read it

from agents import {names[0]}

reply = await {names[0]}.ask("Hello!")
print(reply.body)
```

The flow fills in what a prompt has in braces, such as `{{last.text}}`. On its own an agent is told
it as written: give it other words with `{names[0]}.ask(..., prompt=["..."])`."""


def _readme(
    folder: Folder, functions: Mapping[str, Function], copied: list[str], *, uses_waldiez: bool
) -> str:
    """``README.md``: what the folder is, how to run it, and how to change it."""
    flow = folder.flow
    about = flow.name if flow.agent.description is None else flow.agent.description
    tools = "".join(f"- `{name}`: its tools' own code.\n" for name in copied)
    needs = (
        "The tools' code imports waldiez, so `requirements.txt` asks for it; nothing else does."
        if uses_waldiez
        else "It does not need waldiez."
    )
    agents = _agents_used(flow, functions)
    return f"""# {flow.name}

{about}

The waldiez flow `{folder.source}` as [AG2](https://docs.ag2.ai) code, exported by waldiez
{folder.version}. {needs}

- `agents.py`: AG2 agents, with their models and tools.
- `flow.py`: who speaks, and the conversations, each routed by an AG2 `TransitionGraph`.
- `workflow/`: what the flow needs beyond AG2's own.
- `{RUN_SCRIPT}`: one run, at the terminal.
{tools}- `{FLOW_FILE}`: the flow it was made from.

## Run it

```sh
pip install -r requirements.txt
cp .env.example .env    # then fill it in
python {RUN_SCRIPT} "the input"
```

A person in the flow answers at the terminal. It exits 1 when the run fails.

## Use its agents

{agents}

## Run the flow from your own code

```python
from flow import FLOW
from workflow.runner import Runner

done = await Runner(FLOW, listen, ask).run({{"text": "the input"}})
done["output"]
```

`listen` is an async function told each event of the run, and `ask` one that answers a
person's question (`workflow/terminal.py` has the terminal's).

## Change it

The code is yours to change: give an agent another prompt, model or tool in `agents.py`, or
put an agent of your own in the flow as a `Speaker` in `flow.py`. To change the flow
instead, edit `{FLOW_FILE}` (with `waldiez edit .`) and export it again here, which writes
over these files:

```sh
waldiez export {FLOW_FILE} -o . --engine ag2 --force
```
"""


__all__ = ["OWN_MODULES", "WORKFLOW", "WORKFLOW_FOLDER", "left_out", "plain", "refused"]
