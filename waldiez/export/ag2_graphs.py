# SPDX-License-Identifier: Apache-2.0
"""``flow.py``: who speaks in the flow, and its conversations, each with its ``TransitionGraph``.

A conversation's graph is written as the function that makes it once its agents
have ids (`waldiez.export._workflow.graph.Ids`), in AG2's own conditions and
targets where they say what the format means, in the folder's otherwise.
"""

from collections.abc import Mapping

from waldiez.engine.ends import EndedError
from waldiez.flow import Flow
from waldiez.flow.model import (
    AllAny,
    Always,
    ByModel,
    ByParticipant,
    Choose,
    Condition,
    ContextEquals,
    Conversation,
    From,
    FunctionParticipant,
    HumanParticipant,
    LlmParticipant,
    Not,
    Participant,
    Relative,
    Target,
    TextContains,
    TextEquals,
    ToConversation,
    ToolCalled,
    ToParticipant,
    Transition,
)

from .ag2_agents import Function, agent_names, imported, model_key
from .code import INDENT, Made, Raw, calls, literal, source

#: What ``flow.py`` may import, by module: what is used of it is.
MODULES: Mapping[str, tuple[str, ...]] = {
    "ag2.network.transitions": (
        "AgentTarget",
        "Always",
        "FromSpeaker",
        "StayTarget",
        "Transition",
        "TransitionGraph",
    ),
    "workflow.beside": ("beside",),
    "workflow.graph": (
        "Call",
        "Called",
        "ContextAt",
        "Ends",
        "Every",
        "Ids",
        "NextOf",
        "Pick",
        "Says",
        "Setting",
        "Some",
        "Unless",
    ),
    "workflow.parts": ("Conversation", "Flow", "Person", "Speaker", "Step", "Summary"),
}


def flow_text(flow: Flow, functions: Mapping[str, Function], about: str) -> str:
    """``flow.py`` for ``flow``, its module and registered tools being ``functions``."""
    names: dict[str, str] = {}
    for cid in flow.conversations:
        name = f"graph_of_{cid.replace('-', '_')}"
        while name in names.values():  # "a-b" and "a_b"
            name += "_"
        names[cid] = name
    graphs = {cid: _graph(conv) for cid, conv in flow.conversations.items()}
    functions_text = [
        f"def {names[cid]}(ids: Ids) -> TransitionGraph:\n"
        f'{INDENT}"""Who speaks when in {cid}."""\n'
        f"{INDENT}return {source(graph, 1, len('return '))}"
        for cid, graph in graphs.items()
    ]
    made = Made(
        "Flow",
        (flow.name,),
        {
            "conversations": {
                cid: _conversation(flow, conv, names[cid])
                for cid, conv in flow.conversations.items()
            },
            "sequence": tuple(flow.agent.sequence),
            "output": flow.agent.output_template,
            "pickers": _pickers(flow),
            "max_turns": flow.agent.max_run_turns,
            "input_schema": flow.agent.input_schema,
        },
    )
    agents = agent_names(flow, functions)
    people = flow.participants
    parts = {
        pid: _participant(part, agents.get(pid, ""), functions) for pid, part in people.items()
    }
    stepped = {p.tool for p in people.values() if isinstance(p, FunctionParticipant)}
    top = imported(
        calls([graphs, made, parts]) | {"Ids"},
        MODULES,
        [function for tid, function in functions.items() if tid in stepped],
        ["import agents"],
    )
    table = f"#: Who speaks in its conversations.\nPARTICIPANTS = {source(parts, 0, 15)}"
    end = f"FLOW = {source(made, 0, len('FLOW = '))}"
    body = "\n\n\n".join([f"{top}\n\n{table}", *functions_text, end])
    return f'"""{about}"""\n\n{body}\n'


def _participant(part: Participant, agent: str, functions: Mapping[str, Function]) -> Made:
    """A participant: ``agent`` is the variable an `llm` one's agent is in ``agents.py``."""
    if isinstance(part, LlmParticipant):
        named = {"description": part.description, "writes": part.writes, **_handoffs(part)}
        return Made("Speaker", (Raw(f"agents.{agent}"),), named)
    if isinstance(part, HumanParticipant):
        return _person(part)
    assert isinstance(part, FunctionParticipant)  # noqa: S101  # a wactorz actor was refused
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


def _conversation(flow: Flow, conv: Conversation, graph: str) -> Made:
    targets = [tgt for _, tgt in conv.targets()]
    called = [t.conversation for t in targets if isinstance(t, ToConversation)]
    picks = any(isinstance(t, Choose) for t in targets)
    named = {
        "participants": {p: Raw(f"PARTICIPANTS[{literal(p)}]") for p in conv.participants},
        "message": conv.start.message,
        "graph": Raw(graph),
        "calls": None if called == [] else tuple(dict.fromkeys(called)),
        "picks": True if picks else None,
        "context": None if conv.context == {} else conv.context,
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
    config = Raw(f"agents.MODELS[{literal(model_key(flow, spec.summary.model))}]")
    return Made("Summary", (config,), {"prompt": spec.summary.prompt})


def _pickers(flow: Flow) -> dict[str, Raw] | None:
    """Who makes the flow's picks, by the names its graphs give them."""
    found: dict[str, Raw] = {}
    for conv in flow.conversations.values():
        for _, tgt in conv.targets():
            by = tgt.by if isinstance(tgt, Choose) else None
            if isinstance(by, ByModel):
                key = literal(model_key(flow, by.model))
                found[_by_model(by)] = Raw(f"agents.MODELS[{key}]")
            elif isinstance(by, ByParticipant):
                found[by.participant] = Raw(f"PARTICIPANTS[{literal(by.participant)}]")
    return None if found == {} else found


def _by_model(by: ByModel) -> str:
    """A model's name among the pickers: no participant's id holds a slash."""
    return f"model/{by.model}"


def _picker(choice: Choose) -> str | None:
    """Who makes a pick, by their name among the pickers; None for a random one."""
    by = choice.by
    if isinstance(by, ByModel):
        return _by_model(by)
    return by.participant if isinstance(by, ByParticipant) else None


# ── the routing ───────────────────────────────────────────────────────────────


def _graph(conv: Conversation) -> Made:
    """``conv``'s routing, opened by a rule before all others: the first turn."""
    routing = conv.routing
    first = min([0, *(-tr.priority for tr in routing.transitions)]) - 1
    opening = Made(
        "Transition",
        (Made("FromSpeaker", (Raw("ids.start"),)), _to(conv.start.speaker)),
        {"priority": first},
    )
    default = (
        Made("Ends", (EndedError.no_route().reason,))
        if routing.default is None
        else _target(routing.default, conv)
    )
    return Made(
        "TransitionGraph",
        (),
        {
            "initial_speaker": Raw("ids.start"),
            "transitions": [opening, *(_transition(tr, conv) for tr in routing.transitions)],
            "default_target": default,
            "max_turns": conv.turn_cap + 1,
        },
    )


def _transition(tr: Transition, conv: Conversation) -> Made:
    then = _target(tr.then, conv)
    if tr.set is not None:
        then = Made("Setting", (tr.set, then))
    priority = None if tr.priority == 0 else -tr.priority  # AG2 reads the lowest first
    return Made("Transition", (_condition(tr.when), then), {"priority": priority})


def _condition(cond: Condition) -> Made:
    if isinstance(cond, AllAny):
        return Made("Every" if cond.kind == "all" else "Some", ([_condition(c) for c in cond.of],))
    if isinstance(cond, Not):
        return Made("Unless", (_condition(cond.condition),))
    if isinstance(cond, From):
        return Made("FromSpeaker", (Raw(f"ids[{literal(cond.participant)}]"),))
    return Made("Always") if isinstance(cond, Always) else _on_the_turn(cond)


def _on_the_turn(cond: ContextEquals | TextContains | TextEquals | ToolCalled) -> Made:
    """A condition on what the turn said, called or left in the context."""
    if isinstance(cond, ContextEquals):
        return Made("ContextAt", (cond.key, cond.value))
    if isinstance(cond, ToolCalled):
        return Made("Called", (cond.tool,))
    named = {
        "equals": True if isinstance(cond, TextEquals) else None,
        "case_sensitive": True if cond.case_sensitive else None,
    }
    return Made("Says", (cond.text,), named)


def _target(tgt: Target, conv: Conversation) -> Made:
    if isinstance(tgt, ToParticipant):
        return _to(tgt.participant)
    if isinstance(tgt, Relative):
        return _relative(tgt, conv)
    if isinstance(tgt, ToConversation):
        stands = Raw(f"ids.calls[{literal(tgt.conversation)}]")
        called = {
            "message": tgt.message,
            "writes": tgt.writes,
            "then": None if tgt.return_to is None else _target(tgt.return_to, conv),
        }
        return Made("Call", (stands, tgt.conversation), called)
    if isinstance(tgt, Choose):
        picked = {"by": _picker(tgt), "prompt": tgt.prompt}
        return Made("Pick", (Raw("ids.picker"), list(tgt.among)), picked)
    end = EndedError.terminated(tgt)
    failed = {"outcome": end.outcome} if end.outcome == "failure" else None
    return Made("Ends", (end.reason,), failed)


def _relative(tgt: Relative, conv: Conversation) -> Made:
    if tgt.kind == "round_robin":
        return Made("NextOf", (Raw("ids.order"),))
    return Made("StayTarget") if tgt.kind == "stay" else _to(conv.start.speaker)


def _to(participant: str) -> Made:
    return Made("AgentTarget", (Raw(f"ids[{literal(participant)}]"),))


__all__ = ["flow_text"]
