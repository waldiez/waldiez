# SPDX-License-Identifier: Apache-2.0
"""Who speaks when in a flow on wactorz or LangGraph: a conversation's route, by its last turn.

Its transitions are ``if`` statements, the highest priority first, each returning who
speaks next or what else comes then (`waldiez.export._workflow.routing`).
"""

from collections.abc import Mapping
from dataclasses import replace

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
)

from .code import INDENT, Joined, Made, Negated, Raw, calls, if_line, literal, source
from .code import Condition as Code
from .flows import Routing, function_names, model_of

#: What ``flow.py`` may import, by module: what is used of it is.
SHARED: Mapping[str, tuple[str, ...]] = {
    "workflow.beside": ("beside",),
    "workflow.parts": ("End", "Person", "Step", "Summary"),
    "workflow.routing": ("Call", "Conversation", "Next", "Pick", "Turn"),
}
WACTORZ: Mapping[str, tuple[str, ...]] = {
    **SHARED,
    "workflow.runner": ("Flow", "OtherAgent", "Speaker"),
}
LANGGRAPH: Mapping[str, tuple[str, ...]] = {
    **SHARED,
    "workflow.runner": ("Flow",),
    "workflow.speaking": ("Speaker",),
}
#: What ends a ``flow.py`` on LangGraph.
GRAPH = """#: The flow as a LangGraph graph, for its server (langgraph.json) or a graph of your own.
GRAPH = FLOW.graph()"""


def wactorz_routes(flow: Flow) -> Routing:
    """``flow``'s conversations as functions of their turns, on wactorz."""
    return _routes(flow, WACTORZ)


def langgraph_routes(flow: Flow) -> Routing:
    """``flow``'s conversations as functions of their turns, on LangGraph.

    An agent there is named by its id (`waldiez.export.agents.LANGGRAPH`), so its speaker
    has the participant's name.
    """
    return replace(_routes(flow, LANGGRAPH), names_speakers=True, end=GRAPH)


def _routes(flow: Flow, modules: Mapping[str, tuple[str, ...]]) -> Routing:
    names = function_names(flow, "next_in_")
    return Routing(
        modules,
        {cid: _route(flow, conv, names[cid], cid) for cid, conv in flow.conversations.items()},
        {
            cid: {
                "start": conv.start.speaker,
                "route": Raw(names[cid]),
                "max_turns": conv.turn_cap,
            }
            for cid, conv in flow.conversations.items()
        },
    )


def _route(flow: Flow, conv: Conversation, name: str, cid: str) -> tuple[str, set[str]]:
    """The function ``name`` that says who speaks next in ``conv``, and what it calls."""
    lines: list[str] = []
    used = {"Turn", "Next"}
    always = False
    for transition in sorted(conv.routing.transitions, key=lambda t: -t.priority):
        when = _condition(transition.when)
        if when is False:
            continue
        always = when is True
        depth = 1 if always else 2
        if not isinstance(when, bool):
            lines.append(f"{INDENT}{if_line(when, 1)}")
        if transition.set is not None:
            sets = Made("turn.set", (transition.set,))
            lines.append(f"{INDENT * depth}{source(sets, depth)}")
        then = _target(flow, transition.then, conv)
        used |= calls(then)
        lines.append(_return(then, depth))
        if always:  # nothing after it is reached
            break
    if not always:
        default = conv.routing.default
        then = (
            Made("End", (EndedError.no_route().reason,))
            if default is None
            else _target(flow, default, conv)
        )
        used |= calls(then)
        lines.append(_return(then, 1))
    head = f'def {name}(turn: Turn) -> Next:\n{INDENT}"""Who speaks after each turn in {cid}."""\n'
    return head + "\n".join(lines), used


def _return(then: object, depth: int) -> str:
    return f"{INDENT * depth}return {source(then, depth, len('return '))}"


# ── conditions ────────────────────────────────────────────────────────────────


def _condition(cond: Condition) -> Code | bool:
    """``cond`` as code, or whether it always or never holds."""
    if isinstance(cond, AllAny):
        return _joined(cond)
    if isinstance(cond, Not):
        return _negated(cond)
    return True if isinstance(cond, Always) else _on_the_turn(cond)


def _negated(cond: Not) -> Code | bool:
    part = _condition(cond.condition)
    if isinstance(part, bool):
        return not part
    if isinstance(cond.condition, From):
        return Raw(f"turn.by != {literal(cond.condition.participant)}")
    return part.part if isinstance(part, Negated) else Negated(part)


def _on_the_turn(cond: From | ContextEquals | TextContains | TextEquals | ToolCalled) -> Code:
    """A condition on who took the turn, and what it said, called or left in the context."""
    if isinstance(cond, From):
        return Raw(f"turn.by == {literal(cond.participant)}")
    if isinstance(cond, ToolCalled):
        return Made("turn.called", (cond.tool,))
    if isinstance(cond, ContextEquals):
        return Made("turn.left", (cond.key, cond.value))
    named = {
        "exactly": True if isinstance(cond, TextEquals) else None,
        "case_sensitive": True if cond.case_sensitive else None,
    }
    return Made("turn.says", (cond.text,), named)


def _joined(cond: AllAny) -> Code | bool:
    """Conditions joined, those that always or never hold left out."""
    ends = cond.kind != "all"  # what one part alone makes the whole: any's True, all's False
    parts: list[Code] = []
    for each in cond.of:
        part = _condition(each)
        if part is ends:
            return ends
        if isinstance(part, bool):
            continue
        word = "or" if ends else "and"
        parts += part.parts if isinstance(part, Joined) and part.word == word else [part]
    if parts == []:
        return not ends
    return parts[0] if len(parts) == 1 else Joined("or" if ends else "and", tuple(parts))


# ── targets ───────────────────────────────────────────────────────────────────


def _target(flow: Flow, tgt: Target, conv: Conversation) -> object:
    if isinstance(tgt, ToParticipant):
        return tgt.participant
    if isinstance(tgt, Relative):
        if tgt.kind == "initiator":
            return conv.start.speaker
        return Raw("turn.following" if tgt.kind == "round_robin" else "turn.by")
    if isinstance(tgt, ToConversation):
        named = {
            "message": tgt.message,
            "writes": tgt.writes,
            "then": None if tgt.return_to is None else _target(flow, tgt.return_to, conv),
        }
        return Made("Call", (tgt.conversation,), named)
    if isinstance(tgt, Choose):
        named = {"by": _picker(flow, tgt), "prompt": tgt.prompt}
        return Made("Pick", (tuple(tgt.among),), named)
    end = EndedError.terminated(tgt)
    return Made("End", (end.reason, *(["failure"] if end.outcome == "failure" else [])))


def _picker(flow: Flow, choice: Choose) -> Raw | None:
    """Who makes a pick; None for a random one."""
    by = choice.by
    if isinstance(by, ByModel):
        return model_of(flow, by.model)
    if isinstance(by, ByParticipant):
        return Raw(f"PARTICIPANTS[{literal(by.participant)}]")
    return None


__all__ = ["langgraph_routes", "wactorz_routes"]
