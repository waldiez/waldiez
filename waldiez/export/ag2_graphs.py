# SPDX-License-Identifier: Apache-2.0
"""Who speaks when in a flow on AG2: each conversation's ``TransitionGraph``.

A conversation's graph is written as the function that makes it once its agents
have ids (`waldiez.export._workflow.ag2.graph.Ids`), in AG2's own conditions and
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
    Not,
    Relative,
    Target,
    TextContains,
    TextEquals,
    ToConversation,
    ToolCalled,
    ToParticipant,
    Transition,
)

from .code import INDENT, Made, Raw, calls, literal, source
from .flows import Routing, function_names, model_of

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
    "workflow.parts": ("Person", "Step", "Summary"),
    "workflow.runner": ("Conversation", "Flow"),
    "workflow.speaking": ("Speaker",),
}


def graphs(flow: Flow) -> Routing:
    """``flow``'s conversations as graphs, and who makes their picks."""
    names = function_names(flow, "graph_of_")
    functions: dict[str, tuple[str, set[str]]] = {}
    for cid, conv in flow.conversations.items():
        graph = _graph(conv)
        code = (
            f"def {names[cid]}(ids: Ids) -> TransitionGraph:\n"
            f'{INDENT}"""Who speaks when in {cid}."""\n'
            f"{INDENT}return {source(graph, 1, len('return '))}"
        )
        functions[cid] = code, calls(graph) | {"Ids"}
    conversations = {cid: _needs(conv, names[cid]) for cid, conv in flow.conversations.items()}
    return Routing(MODULES, functions, conversations, {"pickers": _pickers(flow)})


def _needs(conv: Conversation, graph: str) -> dict[str, object]:
    """What a conversation has for its ``graph``."""
    targets = [tgt for _, tgt in conv.targets()]
    called = [t.conversation for t in targets if isinstance(t, ToConversation)]
    return {
        "graph": Raw(graph),
        "calls": None if called == [] else tuple(dict.fromkeys(called)),
        "picks": True if any(isinstance(t, Choose) for t in targets) else None,
    }


def _pickers(flow: Flow) -> dict[str, Raw] | None:
    """Who makes the flow's picks, by the names its graphs give them."""
    found: dict[str, Raw] = {}
    for conv in flow.conversations.values():
        for _, tgt in conv.targets():
            by = tgt.by if isinstance(tgt, Choose) else None
            if isinstance(by, ByModel):
                found[_by_model(by)] = model_of(flow, by.model)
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


__all__ = ["graphs"]
