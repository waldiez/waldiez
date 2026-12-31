# SPDX-License-Identifier: Apache-2.0
"""A flow as code of its own that runs with no waldiez: what its folder's files say.

It is written for a person to run, read and go on from, the same way for each framework:
``agents.py`` has plain agents, which work with or without the flow; ``flow.py`` the flow
on them; ``run.py`` runs it once at the terminal; the ``workflow`` package
(`waldiez.export.copied`) has what the framework lacks. Code on wactorz also has
``agent.py``, the flow as an agent to deploy. What such code cannot do is refused
(`refused`).
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib.metadata import EntryPoint
from pathlib import Path
from typing import cast

from wactorz import installed

from waldiez.engine.engines import EngineName
from waldiez.flow import Flow
from waldiez.flow.model import McpTool, ModuleTool, RegisteredTool
from waldiez.flow.needs import PROVIDER_EXTRAS
from waldiez.tools.beside import imports_beside, imports_package, module_beside
from waldiez.tools.load import ENTRY_POINT_GROUP

from .ag2_graphs import graphs
from .agents import AG2, LANGGRAPH, WACTORZ, Function, Style, agents_text
from .code_texts import About, code_readme, run_text, server_text
from .copied import WORKFLOW, workflow_files
from .errors import ExportError
from .flows import Routing, flow_text
from .routes import langgraph_routes, wactorz_routes
from .texts import RUN_SCRIPT, Folder, actors, in_docstring, need_lines, packages
from .wactorz_agent import IMPORTED, WACTORZ_VERSION, agent_text, target, wactorz_extras

#: The AG2 the code is written for (as waldiez's ``ag2`` extra).
AG2_VERSION = ">=1.4.1,<1.5"
#: The AG2 extra of each provider, those asked as OpenAI is among them.
AG2_EXTRAS: Mapping[str, str] = {
    "anthropic": "anthropic",
    "openai": "openai",
    "gemini": "gemini",
    "nim": "openai",
    "ollama": "openai",
}
#: The LangChain the code is written for, whose agents run on the LangGraph named with it.
LANGCHAIN_VERSION = ">=1.5.3,<2"
#: LangChain's extra of each provider, as AG2's.
LANGCHAIN_EXTRAS: Mapping[str, str] = {**AG2_EXTRAS, "gemini": "google-genai"}
#: What LangGraph's server reads, to serve the flow as a graph.
SERVER_FILE = "langgraph.json"


@dataclass(frozen=True)
class Framework:
    """What the code of one framework is written with."""

    style: Style
    routing: Callable[[Flow], Routing]
    #: The names of the folder's own modules, which none of the flow's may have.
    own_modules: tuple[str, ...]
    #: Its package, and the versions the code is written for.
    package: str
    version: str
    #: The extra of each provider's.
    extras: Mapping[str, str]
    #: What else the folder's own code imports.
    imported: tuple[str, ...]
    #: What it needs for an MCP server; "" for its package's own ``mcp`` extra.
    mcp: str = ""
    #: The modules of the ``workflow`` package it has no use for.
    without: tuple[str, ...] = ()


OWN_MODULES = ("agents", "flow", "run", WORKFLOW)
FRAMEWORKS: Mapping[EngineName, Framework] = {
    "ag2": Framework(
        AG2,
        graphs,
        OWN_MODULES,
        "ag2",
        AG2_VERSION,
        AG2_EXTRAS,
        ("jsonschema>=4.23",),
        without=("routing.py",),
    ),
    "langgraph": Framework(
        LANGGRAPH,
        langgraph_routes,
        OWN_MODULES,
        "langchain",
        LANGCHAIN_VERSION,
        LANGCHAIN_EXTRAS,
        ("langgraph>=1.3.2,<2", "jsonschema>=4.23"),
        mcp="mcp>=2.3,<3",
    ),
    "wactorz": Framework(
        WACTORZ,
        wactorz_routes,
        (*OWN_MODULES, "agent"),
        "wactorz",
        WACTORZ_VERSION,
        PROVIDER_EXTRAS,
        IMPORTED,
    ),
}


def refused(flow: Flow, engine: EngineName) -> None:
    """Raise `ExportError` for what in ``flow`` code for ``engine`` alone cannot do."""
    asked = actors(flow)
    if asked != [] and engine != "wactorz":
        raise ExportError.asks_actors(asked, engine)
    for tid, tool in flow.tools.items():
        if isinstance(tool, McpTool) and tool.server is not None:
            raise ExportError.named_server(tid, tool.server)


def code_files(
    folder: Folder, engine: EngineName, origin: Path, copied: list[Path]
) -> dict[str, str]:
    """The files of ``folder`` by name, but for its flow's and those of its tools.

    ``origin`` is where the flow's own modules are, ``copied`` those that go with it.
    """
    flow = folder.flow
    framework = FRAMEWORKS[engine]
    registered = _registered(flow)
    functions = _functions(flow, origin, registered)

    def about(part: str) -> str:
        # Not str.format: the flow's name is the person's text, braces and all.
        return f"{in_docstring(flow.name)}: {part}, exported by waldiez {folder.version}."

    uses_waldiez = any(imports_package(module, "waldiez") for module in copied)
    files = {
        "agents.py": agents_text(flow, functions, about("its agents"), framework.style),
        "flow.py": flow_text(flow, functions, about("its conversations"), framework.routing(flow)),
    }
    if engine == "wactorz":
        files["agent.py"] = agent_text(
            flow, about("the flow as a wactorz agent"), start_command(folder)
        )
    if actors(flow) == []:
        files[RUN_SCRIPT] = run_text(flow, engine)
    if engine == "langgraph":
        files[SERVER_FILE] = server_text(flow)
    files["requirements.txt"] = _requirements(
        folder, framework, registered, uses_waldiez=uses_waldiez
    )
    files[".env.example"] = _env_example(folder, engine)
    start = start_command(folder) if engine == "wactorz" else ""
    files["README.md"] = code_readme(
        folder, functions, [c.name for c in copied], About(engine, start, uses_waldiez)
    )
    has_servers = any(isinstance(t, McpTool) for t in flow.tools.values())
    unused = [*framework.without]
    if not has_servers:
        unused += ["servers.py", "toolkits.py"]
    return files | workflow_files(engine, unused)


def start_command(folder: Folder) -> str:
    """How the folder's ``agent.py`` is started on wactorz, from inside the folder."""
    llm = " --llm <provider>" if folder.system_model else ""
    return f"PYTHONPATH=. WACTORZ_AGENTS=agent:{target(folder.flow)} wactorz --minimal{llm}"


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


def _requirements(
    folder: Folder,
    framework: Framework,
    registered: Mapping[str, EntryPoint],
    *,
    uses_waldiez: bool,
) -> str:
    """``requirements.txt``: the framework with the extras needed, and the flow's packages."""
    flow = folder.flow
    package, by_provider = framework.package, framework.extras
    extras = {by_provider[m.provider] for m in flow.models.values() if m.provider in by_provider}
    lines = ["# What the exported flow needs installed (made by waldiez export)."]
    if folder.system_model:
        extras.add(by_provider["anthropic"])
        others = ", ".join(
            f"{p}: {package}[{e}]" for p, e in by_provider.items() if p != "anthropic"
        )
        lines.append(f"# For another LLM_PROVIDER than anthropic, its own extra too ({others}).")
    imported = [*framework.imported]
    extras |= wactorz_extras(flow) - (set[str]() if package == "wactorz" else {"cron"})
    if "mcp" in extras and framework.mcp != "":
        extras.remove("mcp")
        imported.append(framework.mcp)
    named = "" if extras == set() else f"[{','.join(sorted(extras))}]"
    lines += [f"{package}{named}{framework.version}", *imported, "python-dotenv>=1.0"]
    if uses_waldiez:
        lines.append(f"waldiez=={folder.version}")
    dists = [entry_point.dist for entry_point in registered.values()]
    lines += [f"{dist.name}=={dist.version}" for dist in dists if dist is not None]
    return "\n".join(dict.fromkeys([*lines, *packages(flow)])) + "\n"


def _env_example(folder: Folder, engine: EngineName) -> str:
    """``.env.example``: every variable the flow needs, with what needs it."""
    lines = [
        "# The variables this flow needs (made by waldiez export): copy to .env, in this",
        "# folder, and fill them in. Set in the environment, they win.",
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
    if engine == "langgraph":
        lines += [
            "",
            "# Under `langgraph dev`, whether its runs are traced in LangSmith, which is sent",
            "# all that is said in them. An older LANGCHAIN_TRACING_V2=true would win over it.",
            "LANGSMITH_TRACING=false",
        ]
    return "\n".join(lines + need_lines(folder.needs)) + "\n"


__all__ = ["AG2_VERSION", "FRAMEWORKS", "Framework", "code_files", "refused", "start_command"]
