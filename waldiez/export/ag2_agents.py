# SPDX-License-Identifier: Apache-2.0
"""``agents.py``: the flow's models, tools and participants, as AG2's.

Each function here turns a part of the flow into the call that makes it in the
folder (`waldiez.export._workflow.parts`), as code to be written.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from waldiez.flow import Flow
from waldiez.flow.model import (
    FunctionParticipant,
    HumanParticipant,
    LlmParticipant,
    McpTool,
    Model,
    Participant,
)

from .code import Made, Raw, calls, imports, literal, source

#: What ``agents.py`` may import, by module: what is used of it is.
MODULES: Mapping[str, tuple[str, ...]] = {
    "ag2": ("tool",),
    "workflow.beside": ("beside",),
    "workflow.models": ("model",),
    "workflow.parts": ("Person", "Speaker", "Step", "noted"),
    "workflow.servers": ("Server",),
}
#: The model of a participant that names none, in a flow with no ``default``.
SYSTEM = "system"
_TAKEN = {name for names in MODULES.values() for name in names} | {"ag2", "workflow"}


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


def agents_text(flow: Flow, functions: Mapping[str, Function], about: str) -> str:
    """``agents.py`` for ``flow``, its module and registered tools being ``functions``."""
    models = {
        model_key(flow, ref): _model(None if found is None else found[1])
        for _, ref in flow.model_refs()
        for found in [flow.model_for(ref)]
    }
    servers = {tid: _server(tid, t) for tid, t in flow.tools.items() if isinstance(t, McpTool)}
    people = flow.participants.values()
    offered = {tid for p in people if isinstance(p, LlmParticipant) for tid in p.tools}
    stepped = {p.tool for p in people if isinstance(p, FunctionParticipant)}
    tools = {
        tid: _tool(tid, function, flow.tools[tid].description)
        for tid, function in functions.items()
        if tid in offered
    }
    parts = {pid: _participant(flow, part, functions) for pid, part in flow.participants.items()}
    used = [f for tid, f in functions.items() if tid in offered | stepped]
    together = {f.module: f.called for f in used if f.together}
    named = calls([models, servers, tools, parts])
    if together != {}:
        named.add("beside")
    blocks = [
        imports(named, MODULES, {f.imported for f in used if not f.together}),
        "\n".join(f"{alias} = beside({literal(module)})" for module, alias in together.items()),
        _table("MODELS", "The flow's models.", models),
        _table("SERVERS", "Its MCP servers.", servers),
        _table("TOOLS", "The functions its models may call.", tools),
        _table("PARTICIPANTS", "Who speaks in its conversations.", parts),
    ]
    body = "\n\n".join(block for block in blocks if block != "")
    return f'"""{about}"""\n\n{body}\n'


def _table(name: str, about: str, values: Mapping[str, Made]) -> str:
    if values == {}:
        return ""
    return f"#: {about}\n{name} = {source(values, 0, len(name) + 3)}"


def _model(model: Model | None) -> Made:
    if model is None or model.provider == "system":
        name: tuple[str, ...] = ()
    else:
        name = (model.provider,) if model.model is None else (model.provider, model.model)
    params = None if model is None else model.params
    if params is None:
        return Made("model", name)
    return Made("model", name, {"temperature": params.temperature, "max_tokens": params.max_tokens})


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
    noted = [Made("noted", (tid,))]
    named = {"name": tid, "description": description, "middleware": noted}
    return Made("tool", (Raw(f"{function.called}.{function.attribute}"),), named)


def _participant(flow: Flow, part: Participant, functions: Mapping[str, Function]) -> Made:
    if isinstance(part, LlmParticipant):
        return _speaker(flow, part)
    if isinstance(part, HumanParticipant):
        return _person(part)
    assert isinstance(part, FunctionParticipant)  # noqa: S101  # a wactorz actor was refused
    if part.tool in functions:
        function = functions[part.tool]
        called = Raw(f"{function.called}.{function.attribute}")
    else:
        called = Raw(f"SERVERS[{literal(part.tool)}].call")
    named = {
        "tool": part.tool,
        "args": part.call_args,
        "description": part.description,
        "writes": part.writes,
    }
    return Made("Step", (part.name, called), named)


def _speaker(flow: Flow, part: LlmParticipant) -> Made:
    prompt = part.prompt if isinstance(part.prompt, str) else "\n".join(part.prompt)
    tools = [
        Raw(
            f"SERVERS[{literal(tid)}].toolkit()"
            if isinstance(flow.tools[tid], McpTool)
            else f"TOOLS[{literal(tid)}]"
        )
        for tid in part.tools
    ]
    named = {
        "config": Raw(f"MODELS[{literal(model_key(flow, part.model))}]"),
        "tools": None if tools == [] else tools,
        "description": part.description,
        "schema": part.response_schema,
        "writes": part.writes,
        **_handoffs(part),
    }
    return Made("Speaker", (part.name, prompt), named)


def _person(part: HumanParticipant) -> Made:
    options = tuple(o.strip() for o in ([] if part.options is None else part.options))
    named = {
        "prompt": part.prompt,
        "options": None if options == () else options,
        "timeout_s": part.timeout_s,
        "description": part.description,
        "writes": part.writes,
        **_handoffs(part),
    }
    return Made("Person", (part.name,), named)


def _handoffs(part: LlmParticipant | HumanParticipant) -> dict[str, object]:
    handoffs = part.handoffs
    if handoffs is None:
        return {}
    return {
        "handoffs": None if handoffs.to == [] else tuple(handoffs.to),
        "finish": True if handoffs.finish else None,
    }


__all__ = ["Function", "agents_text", "model_key"]
