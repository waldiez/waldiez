# SPDX-License-Identifier: Apache-2.0
"""``flow.py``: who speaks in the flow, and its conversations, whichever framework runs it.

What is here is the same for all; who speaks when is written as each framework has it
(`waldiez.export.ag2_graphs`, `waldiez.export.routes`).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from waldiez.flow import Flow
from waldiez.flow.model import (
    AgentParticipant,
    Conversation,
    FunctionParticipant,
    HumanParticipant,
    LlmParticipant,
    Participant,
)

from .agents import Function, agent_names, imported, model_key
from .code import Made, Raw, calls, literal, source


@dataclass(frozen=True)
class Routing:
    """How a framework is told who speaks when."""

    #: What ``flow.py`` may import, by module: what is used of it is.
    modules: Mapping[str, tuple[str, ...]]
    #: Each conversation's function, by the conversation: its code, and what it calls.
    functions: Mapping[str, tuple[str, set[str]]]
    #: What each conversation has besides what all have.
    conversations: Mapping[str, Mapping[str, object]]
    #: What the flow has besides what all have.
    flow: Mapping[str, object] = field(default_factory=dict[str, object])
    #: Whether a speaker is told the participant's name, its agent having another.
    names_speakers: bool = False
    #: What comes after the flow.
    end: str = ""


def function_names(flow: Flow, before: str) -> dict[str, str]:
    """The name of each conversation's function, ``before`` first, by the conversation."""
    names: dict[str, str] = {}
    for cid in flow.conversations:
        name = f"{before}{cid.replace('-', '_')}"
        while name in names.values():  # "a-b" and "a_b"
            name += "_"
        names[cid] = name
    return names


def flow_text(flow: Flow, functions: Mapping[str, Function], about: str, routing: Routing) -> str:
    """``flow.py`` for ``flow``, its module and registered tools being ``functions``."""
    made = Made(
        "Flow",
        (flow.name,),
        {
            "conversations": {
                cid: _conversation(flow, conv, routing.conversations[cid])
                for cid, conv in flow.conversations.items()
            },
            "sequence": tuple(flow.agent.sequence),
            "output": flow.agent.output_template,
            **routing.flow,
            "max_turns": flow.agent.max_run_turns,
            "input_schema": flow.agent.input_schema,
        },
    )
    agents = agent_names(flow, functions)
    people = flow.participants
    parts = {
        pid: _participant(part, agents.get(pid, ""), functions, naming=routing.names_speakers)
        for pid, part in people.items()
    }
    stepped = {p.tool for p in people.values() if isinstance(p, FunctionParticipant)}
    used = calls([made, parts]).union(*(called for _, called in routing.functions.values()))
    top = imported(
        used,
        routing.modules,
        [function for tid, function in functions.items() if tid in stepped],
        ["import agents"] if "agents." in source([made, parts]) else [],
    )
    table = f"#: Who speaks in its conversations.\nPARTICIPANTS = {source(parts, 0, 15)}"
    end = "\n".join([f"FLOW = {source(made, 0, len('FLOW = '))}", routing.end]).rstrip()
    written = [code for code, _ in routing.functions.values()]
    body = "\n\n\n".join([f"{top}\n\n{table}", *written, end])
    return f'"""{about}"""\n\n{body}\n'


def _participant(
    part: Participant, agent: str, functions: Mapping[str, Function], *, naming: bool
) -> Made:
    """A participant: ``agent`` is the variable an `llm` one's agent is in ``agents.py``.

    Its speaker is named (``naming``) when the agent does not have its name.
    """
    if isinstance(part, LlmParticipant):
        named = {
            "name": part.name if naming else None,
            "description": part.description,
            "writes": part.writes,
            **_handoffs(part),
        }
        return Made("Speaker", (Raw(f"agents.{agent}"),), named)
    if isinstance(part, HumanParticipant):
        return _person(part)
    if isinstance(part, AgentParticipant):
        named = {
            "timeout_s": part.timeout_s,
            "description": part.description,
            "writes": part.writes,
        }
        return Made("OtherAgent", (part.name, part.actor), named)
    function = functions.get(part.tool)
    server = f"agents.SERVERS[{literal(part.tool)}].call"
    named = {
        "tool": part.tool,
        "args": part.call_args,
        "description": part.description,
        "writes": part.writes,
    }
    return Made("Step", (part.name, Raw(server if function is None else function.code)), named)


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


def _conversation(flow: Flow, conv: Conversation, besides: Mapping[str, object]) -> Made:
    named = {
        "participants": {p: Raw(f"PARTICIPANTS[{literal(p)}]") for p in conv.participants},
        "message": conv.start.message,
        **besides,
        "context": None if conv.context == {} else conv.context,
        "max_turns_outcome": None if conv.max_turns_outcome == "success" else "failure",
        "timeout_s": conv.timeout_s,
        "result": _result(flow, conv),
        "name": conv.name,
    }
    return Made("Conversation", (), named)


def _result(flow: Flow, conv: Conversation) -> object:
    """What it yields; None for its last turn."""
    spec = conv.result
    if spec.source == "participant":
        return spec.participant
    if spec.source == "last" or spec.summary is None:
        return None
    return Made("Summary", (model_of(flow, spec.summary.model),), {"prompt": spec.summary.prompt})


def model_of(flow: Flow, model_id: str | None) -> Raw:
    """The model ``model_id`` means, as ``flow.py`` names it."""
    return Raw(f"agents.MODELS[{literal(model_key(flow, model_id))}]")


__all__ = ["Routing", "flow_text", "function_names", "model_of"]
