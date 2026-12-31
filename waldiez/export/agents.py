# SPDX-License-Identifier: Apache-2.0
"""``agents.py``: the flow's models, tools and `llm` participants, as its framework's own.

Its agents are plain objects, so they work with or without the flow: what only the flow
means by them (who they hand off to, what they write to the context) is in ``flow.py``.
A `Style` says how a framework writes them.
"""

import keyword
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from waldiez.flow import Flow
from waldiez.flow.model import JsonObject, LlmParticipant, McpTool, Model

from .code import Made, Raw, calls, imports, literal, source


@dataclass(frozen=True)
class Parts:
    """What an agent is made of."""

    pid: str
    name: str
    prompt: str
    #: Its model, and its functions, each as ``agents.py`` names it.
    model: Raw
    #: Its tools in order, each with whether it is an MCP server's.
    tools: tuple[tuple[Raw, bool], ...]
    schema: JsonObject | None


@dataclass(frozen=True)
class Style:
    """How a framework's agents are written."""

    #: What ``agents.py`` may import, by module: what is used of it is.
    modules: Mapping[str, tuple[str, ...]]
    #: What makes a model.
    model: str
    agent: Callable[[Parts], Made]


def _ag2(parts: Parts) -> Made:
    tools = [Made("toolkit", (tool,)) if server else tool for tool, server in parts.tools]
    schema = parts.schema
    named = {
        "config": parts.model,
        "tools": None if tools == [] else tools,
        "response_schema": None if schema is None else Made("RawSchema", (schema, "reply")),
    }
    return Made("Agent", (parts.name, parts.prompt), named)


def _wactorz(parts: Parts) -> Made:
    tools = [tool for tool, _ in parts.tools]
    named = {
        "model": parts.model,
        "tools": None if tools == [] else tools,
        "response_schema": parts.schema,
    }
    return Made("Agent", (parts.name, parts.prompt), named)


def _langgraph(parts: Parts) -> Made:
    """LangChain puts an agent's name on its messages, where OpenAI takes no spaces: its id."""
    tools = [tool for tool, server in parts.tools if not server]
    servers = [Made("Toolkit", (tool,)) for tool, server in parts.tools if server]
    schema = parts.schema
    if schema is not None and isinstance(title := schema.get("title"), str):  # a name there too
        schema = {**schema, "title": re.sub(r"[^A-Za-z0-9_-]", "_", title)}
    named = {
        "tools": None if tools == [] else tools,
        "system_prompt": parts.prompt,
        "response_format": schema,
        "middleware": [*servers, Made("InTurn", ())],
        "name": parts.pid,
    }
    return Made("create_agent", (parts.model,), named)


AG2 = Style(
    modules={
        "ag2": ("Agent", "tool"),
        "ag2.response.schema": ("RawSchema",),
        "workflow.beside": ("beside",),
        "workflow.models": ("model",),
        "workflow.servers": ("Server",),
        "workflow.toolkits": ("toolkit",),
    },
    model="model",
    agent=_ag2,
)
WACTORZ = Style(
    modules={
        "workflow.agent": ("Agent",),
        "workflow.beside": ("beside",),
        "workflow.models": ("Model",),
        "workflow.servers": ("Server",),
        "workflow.tools": ("tool",),
    },
    model="Model",
    agent=_wactorz,
)
LANGGRAPH = Style(
    modules={
        "langchain.agents": ("create_agent",),
        "workflow.beside": ("beside",),
        "workflow.models": ("model",),
        "workflow.servers": ("Server",),
        "workflow.speaking": ("InTurn",),
        "workflow.toolkits": ("Toolkit",),
        "workflow.tools": ("tool",),
    },
    model="model",
    agent=_langgraph,
)
#: The model of a participant that names none, in a flow with no ``default``.
SYSTEM = "system"
#: The tables of ``agents.py``.
TABLES = ("MODELS", "SERVERS", "TOOLS")
#: What ``flow.py`` imports by name, and has of its own: a tool's module of such a name goes by
#: another there (`waldiez.export.routes`, `waldiez.export.ag2_graphs`).
FLOW_NAMES = frozenset(
    {"AgentTarget", "Always", "FromSpeaker", "StayTarget", "Transition", "TransitionGraph"}
    | {"Call", "Called", "ContextAt", "Ends", "Every", "Ids", "NextOf", "Pick", "Says", "Setting"}
    | {"Some", "Unless", "End", "Person", "Step", "Summary", "Conversation", "Next", "Turn"}
    | {"Flow", "OtherAgent", "Speaker", "beside", "agents", "FLOW", "GRAPH", "PARTICIPANTS"}
)
#: What no agent is named: the same in every framework, so that an agent's name is.
_TAKEN = {
    *(
        name
        for style in (AG2, LANGGRAPH, WACTORZ)
        for names in style.modules.values()
        for name in names
    ),
    "ag2",
    "langchain",
    "workflow",
    *FLOW_NAMES,
}


@dataclass(frozen=True)
class Function:
    """Where a tool's function is: ``attribute`` of ``module``."""

    module: str
    attribute: str
    #: Whether its module imports others of the flow's folder, as one package.
    together: bool = False

    @property
    def called(self) -> str:
        """The name its module goes by in ``agents.py``."""
        top = self.module.partition(".")[0]
        if not self.together and top not in _TAKEN:
            return self.module
        return f"{self.module.replace('.', '_')}_"

    @property
    def code(self) -> str:
        """The function itself."""
        return f"{self.called}.{self.attribute}"

    @property
    def imported(self) -> str:
        """The line that imports its module."""
        if self.called == self.module:
            return f"import {self.module}"
        return f"import {self.module} as {self.called}"


def model_key(flow: Flow, model_id: str | None) -> str:
    """The key in ``MODELS`` of the model ``model_id`` means (None: the flow's default)."""
    found = flow.model_for(model_id)
    if found is not None:
        return found[0]
    key = SYSTEM
    while key in flow.models:  # a model of the flow's own by that name
        key += "_"
    return key


def agent_names(flow: Flow, functions: Mapping[str, Function]) -> dict[str, str]:
    """The variable each `llm` participant's agent is in ``agents.py``, by its id."""
    taken = {*keyword.kwlist, *_TAKEN, *TABLES}
    taken |= {f.called.partition(".")[0] for f in functions.values()}
    names: dict[str, str] = {}
    for pid, part in flow.participants.items():
        if isinstance(part, LlmParticipant):
            name = pid.replace("-", "_")
            while name in taken:
                name += "_"
            taken.add(name)
            names[pid] = name
    return names


def agents_text(flow: Flow, functions: Mapping[str, Function], about: str, style: Style) -> str:
    """``agents.py``: each `llm` participant as an agent.

    ``functions`` are the flow's module and registered tools.
    """
    models = {
        model_key(flow, ref): _model(None if found is None else found[1], style)
        for _, ref in flow.model_refs()
        for found in [flow.model_for(ref)]
    }
    servers = {tid: _server(tid, t) for tid, t in flow.tools.items() if isinstance(t, McpTool)}
    speakers = {
        p: part for p, part in flow.participants.items() if isinstance(part, LlmParticipant)
    }
    offered = {tid for part in speakers.values() for tid in part.tools}
    used = {tid: function for tid, function in functions.items() if tid in offered}
    tools = {tid: _tool(tid, f, flow.tools[tid].description) for tid, f in used.items()}
    names = agent_names(flow, functions)
    agents = {names[pid]: _agent(flow, pid, part, style) for pid, part in speakers.items()}
    written = [f"{name} = {source(made, 0, len(name) + 3)}" for name, made in agents.items()]
    blocks = [
        imported(calls([models, servers, tools, agents]), style.modules, used.values()),
        _table("MODELS", "The flow's models.", models),
        _table("SERVERS", "Its MCP servers.", servers),
        _table("TOOLS", "The functions its agents may call.", tools),
        *written,
    ]
    body = "\n\n".join(block for block in blocks if block != "")
    return f'"""{about}"""\n\n{body}\n'


def imported(
    names: set[str],
    modules: Mapping[str, tuple[str, ...]],
    functions: Iterable[Function],
    plain: Iterable[str] = (),
) -> str:
    """The top of a file: its imports, and the modules of its ``functions``."""
    used = [*functions]
    together = {f.module: f.called for f in used if f.together}
    beside = {"beside"} if together != {} else set[str]()
    lines = {f.imported for f in used if not f.together}
    top = imports(names | beside, modules, lines.union(plain))
    made = [f"{alias} = beside({literal(module)})" for module, alias in together.items()]
    return "\n\n".join([top, *(["\n".join(made)] if made != [] else [])])


def _table(name: str, about: str, values: Mapping[str, Made]) -> str:
    if values == {}:
        return ""
    return f"#: {about}\n{name} = {source(values, 0, len(name) + 3)}"


def _model(model: Model | None, style: Style) -> Made:
    if model is None or model.provider == "system":
        name: tuple[str, ...] = ()
    else:
        name = (model.provider,) if model.model is None else (model.provider, model.model)
    params = None if model is None else model.params
    if params is None:
        return Made(style.model, name)
    named = {"temperature": params.temperature, "max_tokens": params.max_tokens}
    return Made(style.model, name, named)


def _server(tid: str, tool: McpTool) -> Made:
    return Made(
        "Server",
        (tid,),
        {
            "url": tool.url,
            "command": None if tool.command is None else tuple(tool.command),
            "env": None if tool.env == [] else tuple(tool.env),
            "include": None if tool.include is None else tuple(tool.include),
        },
    )


def _tool(tid: str, function: Function, description: str | None) -> Made:
    return Made("tool", (Raw(function.code),), {"name": tid, "description": description})


def _agent(flow: Flow, pid: str, part: LlmParticipant, style: Style) -> Made:
    prompt = part.prompt if isinstance(part.prompt, str) else "\n".join(part.prompt)
    servers = {tid for tid in part.tools if isinstance(flow.tools[tid], McpTool)}
    tools = tuple(
        (Raw(f"{'SERVERS' if tid in servers else 'TOOLS'}[{literal(tid)}]"), tid in servers)
        for tid in part.tools
    )
    model = Raw(f"MODELS[{literal(model_key(flow, part.model))}]")
    return style.agent(Parts(pid, part.name, prompt, model, tools, part.response_schema))


__all__ = [
    "AG2",
    "LANGGRAPH",
    "WACTORZ",
    "Function",
    "Style",
    "agent_names",
    "agents_text",
    "imported",
    "model_key",
]
