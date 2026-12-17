# SPDX-License-Identifier: Apache-2.0
"""``agents.py``: the flow's models, tools and `llm` participants, as its framework's own.

Its agents are plain objects, so they work with or without the flow: what only the flow
means by them (who they hand off to, what they write to the context) is in ``flow.py``.
A `Style` says how a framework writes them.
"""

import keyword
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from waldiez.flow import Flow
from waldiez.flow.model import JsonObject, LlmParticipant, McpTool, Model

from .code import Made, Raw, calls, imports, literal, source


@dataclass(frozen=True)
class Style:
    """How a framework's agents are written."""

    #: What ``agents.py`` may import, by module: what is used of it is.
    modules: Mapping[str, tuple[str, ...]]
    #: What makes a model, and the argument an agent takes it as.
    model: str
    takes_model_as: str
    #: An agent's ``response_schema``.
    schema: Callable[[JsonObject], object]
    #: A server of ``SERVERS``, by its key, as an agent takes it.
    server: Callable[[str], Raw | Made]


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
    takes_model_as="config",
    schema=lambda schema: Made("RawSchema", (schema, "reply")),
    server=lambda key: Made("toolkit", (Raw(f"SERVERS[{literal(key)}]"),)),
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
    takes_model_as="model",
    schema=lambda schema: schema,
    server=lambda key: Raw(f"SERVERS[{literal(key)}]"),
)
#: The model of a participant that names none, in a flow with no ``default``.
SYSTEM = "system"
#: The tables of ``agents.py``.
TABLES = ("MODELS", "SERVERS", "TOOLS")
#: What no agent is named: the same in every framework, so that an agent's name is.
_TAKEN = {
    *(name for style in (AG2, WACTORZ) for names in style.modules.values() for name in names),
    "ag2",
    "workflow",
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
    """``agents.py``: each `llm` participant as an ``Agent``.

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
    agents = {names[pid]: _agent(flow, part, style) for pid, part in speakers.items()}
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


def _agent(flow: Flow, part: LlmParticipant, style: Style) -> Made:
    prompt = part.prompt if isinstance(part.prompt, str) else "\n".join(part.prompt)
    tools = [
        style.server(tid) if isinstance(flow.tools[tid], McpTool) else Raw(f"TOOLS[{literal(tid)}]")
        for tid in part.tools
    ]
    schema = part.response_schema
    named = {
        style.takes_model_as: Raw(f"MODELS[{literal(model_key(flow, part.model))}]"),
        "tools": None if tools == [] else tools,
        "response_schema": None if schema is None else style.schema(schema),
    }
    return Made("Agent", (part.name, prompt), named)


__all__ = [
    "AG2",
    "WACTORZ",
    "Function",
    "Style",
    "agent_names",
    "agents_text",
    "imported",
    "model_key",
]
