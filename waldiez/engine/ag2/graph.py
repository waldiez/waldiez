# SPDX-License-Identifier: Apache-2.0
"""A conversation's routing as AG2's own: a ``TransitionGraph`` over the run's agent ids.

AG2's conditions and targets name agents by the ids the hub gave them, so the
graph is made once the participants are registered (`graph`). What AG2 has
is used as it is (``FromSpeaker``, ``AgentTarget``, ``StayTarget``); what the
format means and AG2 does not say is a condition or target of our own,
registered with AG2 under a ``waldiez.`` name, since a workflow reads its graph
back from JSON at every turn:

- `Says`: ``text_contains`` and ``text_equals``, on the turn's text;
- `ContextAt`: ``context_equals`` on a dotted path (AG2's is one key);
- `Each` and `NotThat`: ``all``/``any`` and ``not``, over conditions given as JSON;
- `Called`: ``tool_called``, on the tools the turn called, which its packet lists
  (AG2's ``ToolCalled`` reads only the tool that routed the turn);
- `NextOf`: ``round_robin`` over the conversation's participants, not the channel's
  (whose creator, the run's start, is one of them);
- `Ends`: ``terminate``, and every end the routing implies, with its outcome;
- `Setting`: a transition's target that also sets the context (``set``), which the
  engine's adapter applies when it is taken (`waldiez.engine.ag2.adapter`);
- `Detour`: a sub-conversation, or a pick of the next speaker (``choose``), whose
  turn is an agent of its own, standing for it in this channel: AG2's targets do
  no I/O, so the engine runs it when that agent is the next speaker, and the
  agent says its result (a sub-conversation's) or routes to the pick.

The run's start is the channel's creator: its opening message is the first
envelope, and a rule checked before all others gives the first turn to
``start.speaker``. AG2 counts that message as a turn, so its ``max_turns`` is
one more than the conversation's.
"""

import json
from dataclasses import dataclass, field
from typing import ClassVar, cast

from ag2.network import WorkflowState
from ag2.network.envelope import EV_PACKET, Envelope
from ag2.network.transitions import (
    AgentTarget,
    Always,
    FromSpeaker,
    StayTarget,
    Transition,
    TransitionCondition,
    TransitionDecision,
    TransitionGraph,
    TransitionRegistry,
    TransitionTarget,
    register_condition,
    register_target,
)
from pydantic import JsonValue
from typing_extensions import override

from waldiez.engine.ends import EndedError
from waldiez.flow.model import (
    AllAny,
    Choose,
    Condition,
    Conversation,
    From,
    Not,
    Outcome,
    Relative,
    Target,
    TextContains,
    TextEquals,
    ToConversation,
    ToolCalled,
    ToParticipant,
)
from waldiez.flow.model import ContextEquals as ContextEqualsCondition
from waldiez.flow.templates import json_equal, lookup, path_exists
from waldiez.flow.texts import says

#: What a turn's text is in the channel when it said nothing: AG2 posts no envelope
#: for an empty reply, which would leave the turn untaken (`turn_text` reads it back).
EMPTY = "\u200b"
#: The JSON a condition or target is given as, to and from AG2.
Spec = dict[str, JsonValue]
#: Where a turn's packet lists the tools it called, by id (`Called`).
CALLED = "waldiez_called"
#: Where a turn's packet holds its value: a structured reply's object, a function's
#: return, else its text (`waldiez.engine.ag2.adapter`).
VALUE = "waldiez_value"
#: Where a sub-conversation's reply says the context key its result is written to.
WRITES = "waldiez_writes"
#: Where a sub-conversation's result says who speaks next, or how its caller ends.
NEXT = "waldiez_next"
#: The key of the agent that stands for every pick of a channel, among the
#: sub-conversations' (by their ids, which are never empty).
CHOOSER = ""


def turn_text(envelope: Envelope) -> str:
    """What a turn said: a packet's body, with `EMPTY` read as nothing."""
    body = envelope.event_data.get("body")
    text = body if isinstance(body, str) else ""
    return "" if text == EMPTY else text


@dataclass(slots=True)
class Says(TransitionCondition):
    """The turn's text contains, or is, ``text`` (`waldiez.flow.texts.says`)."""

    text: str
    case_sensitive: bool
    equals: bool
    name: ClassVar[str] = "waldiez.says"

    @override
    def evaluate(self, state: WorkflowState, envelope: Envelope) -> bool:
        """Whether the turn just taken said it."""
        cond = (
            TextEquals(kind="text_equals", text=self.text, case_sensitive=self.case_sensitive)
            if self.equals
            else TextContains(
                kind="text_contains", text=self.text, case_sensitive=self.case_sensitive
            )
        )
        return envelope.event_type == EV_PACKET and says(turn_text(envelope), cond)


@dataclass(slots=True)
class ContextAt(TransitionCondition):
    """The value at the dotted ``key`` in the conversation's context equals ``value``."""

    key: str
    value: JsonValue
    name: ClassVar[str] = "waldiez.context_at"

    @override
    def evaluate(self, state: WorkflowState, envelope: Envelope) -> bool:
        """Whether the context holds it now."""
        parts = self.key.split(".")
        context = state.context_vars
        return path_exists(context, parts) and json_equal(lookup(context, parts), self.value)


@dataclass(slots=True)
class Each(TransitionCondition):
    """Every (``all``) or some (``any``) of the conditions given as JSON hold."""

    every: bool
    of: list[Spec] = field(default_factory=list[Spec])
    name: ClassVar[str] = "waldiez.each"

    @override
    def evaluate(self, state: WorkflowState, envelope: Envelope) -> bool:
        """Whether they hold, read as AG2 reads its own."""
        found = (_condition(spec).evaluate(state, envelope) for spec in self.of)
        return all(found) if self.every else any(found)


@dataclass(slots=True)
class NotThat(TransitionCondition):
    """The condition given as JSON does not hold."""

    condition: Spec
    name: ClassVar[str] = "waldiez.not"

    @override
    def evaluate(self, state: WorkflowState, envelope: Envelope) -> bool:
        """Whether it does not."""
        return not _condition(self.condition).evaluate(state, envelope)


@dataclass(slots=True)
class Called(TransitionCondition):
    """The turn just taken called the tool ``tool`` (an id of the flow's tools)."""

    tool: str
    name: ClassVar[str] = "waldiez.called"

    @override
    def evaluate(self, state: WorkflowState, envelope: Envelope) -> bool:
        """Whether its packet lists it."""
        called = envelope.event_data.get(CALLED)
        return envelope.event_type == EV_PACKET and isinstance(called, list) and self.tool in called


@dataclass(slots=True)
class NextOf(TransitionTarget):
    """The participant after the one who just spoke, in the conversation's order."""

    order: list[str]
    name: ClassVar[str] = "waldiez.next_of"

    @override
    def resolve(self, state: WorkflowState, envelope: Envelope) -> TransitionDecision:
        """The next of ``order``: the round robin of the conversation's participants."""
        spoke = envelope.sender_id if state.last_speaker_id is None else state.last_speaker_id
        return TransitionDecision(self.order[(self.order.index(spoke) + 1) % len(self.order)])


@dataclass(slots=True)
class Ends(TransitionTarget):
    """The conversation ends: AG2's close reason carries ours and its outcome (`ended`)."""

    reason: str
    outcome: str = "success"
    name: ClassVar[str] = "waldiez.ends"

    @override
    def resolve(self, state: WorkflowState, envelope: Envelope) -> TransitionDecision:
        """No one speaks next."""
        said = json.dumps({"reason": self.reason, "outcome": self.outcome})
        return TransitionDecision(next_speaker=None, close_reason=said)


@dataclass(slots=True)
class Setting(TransitionTarget):
    """The target given as JSON, taken with ``sets`` applied to the context (``set``)."""

    sets: dict[str, JsonValue]
    then: Spec
    name: ClassVar[str] = "waldiez.setting"

    @override
    def resolve(self, state: WorkflowState, envelope: Envelope) -> TransitionDecision:
        """Where ``then`` goes: the context is set by the adapter, which sees it taken."""
        return TransitionRegistry.default().target_from_dict(self.then).resolve(state, envelope)


@dataclass(slots=True)
class Detour(TransitionTarget):
    """A sub-conversation or a pick (the format's own target, as JSON): its agent speaks next."""

    agent: str
    target: Spec
    name: ClassVar[str] = "waldiez.detour"

    @override
    def resolve(self, state: WorkflowState, envelope: Envelope) -> TransitionDecision:
        """The agent standing for it, whose turn the engine runs it in."""
        return TransitionDecision(self.agent)

    def call(self) -> ToConversation | Choose:
        """The sub-conversation or the pick, as the format says it."""
        if self.target["kind"] == "choose":
            return Choose.model_validate(self.target)
        return ToConversation.model_validate(self.target)


#: Our own conditions and targets, registered with AG2 once, on import.
CONDITIONS: tuple[type[TransitionCondition], ...] = (Says, ContextAt, Each, NotThat, Called)
TARGETS: tuple[type[TransitionTarget], ...] = (NextOf, Ends, Setting, Detour)
for _condition_cls in CONDITIONS:
    register_condition(_condition_cls)
for _target_cls in TARGETS:
    register_target(_target_cls)

#: AG2's close reason when its own ``max_turns`` was reached.
AG2_MAX_TURNS = "max_turns"


def ended(close_reason: str) -> EndedError:
    """How a conversation ended, from the reason AG2 closed its channel with.

    An `Ends` target's reason is ours with its outcome; AG2's own ``max_turns`` is the
    conversation's turn cap.
    """
    if close_reason == AG2_MAX_TURNS:
        return EndedError.max_turns()
    said = cast("dict[str, str]", json.loads(close_reason))
    return EndedError(said["reason"], cast("Outcome", said["outcome"]))


def graph(
    conv: Conversation, start: str, ids: dict[str, str], detours: dict[str, str]
) -> TransitionGraph:
    """``conv``'s routing as AG2's graph, ``start`` the creator's id.

    ``ids`` are the participants' agent ids; ``detours`` the agents' that stand for
    the sub-conversations the routing calls, by the conversation's id, and for its
    picks (`CHOOSER`).
    """
    routing = conv.routing
    ids = {**ids, **{f"/{key}": aid for key, aid in detours.items()}}
    rules: list[Transition] = []
    for tr in routing.transitions:
        then = _then(tr.then, conv, ids)
        if tr.set is not None:
            then = Setting(dict(tr.set), _target_spec(then))
        rules.append(Transition(_when(tr.when, ids), then, -tr.priority))
    first = min((rule.priority for rule in rules), default=0) - 1
    opening = Transition(FromSpeaker(start), AgentTarget(ids[conv.start.speaker]), first)
    default = (
        Ends(EndedError.no_route().reason)
        if routing.default is None
        else _then(routing.default, conv, ids)
    )
    return TransitionGraph(start, [opening, *rules], default, conv.turn_cap + 1)


def _when(cond: Condition, ids: dict[str, str]) -> TransitionCondition:
    if isinstance(cond, AllAny):
        return Each(cond.kind == "all", [_spec(_when(c, ids)) for c in cond.of])
    if isinstance(cond, Not):
        return NotThat(_spec(_when(cond.condition, ids)))
    return _leaf(cond, ids)


def _leaf(cond: Condition, ids: dict[str, str]) -> TransitionCondition:
    if isinstance(cond, From):
        return FromSpeaker(ids[cond.participant])
    if isinstance(cond, TextContains | TextEquals):
        return Says(cond.text, cond.case_sensitive, equals=isinstance(cond, TextEquals))
    if isinstance(cond, ContextEqualsCondition):
        return ContextAt(cond.key, cond.value)
    if isinstance(cond, ToolCalled):
        return Called(cond.tool)
    return Always()


def _then(tgt: Target, conv: Conversation, ids: dict[str, str]) -> TransitionTarget:
    if isinstance(tgt, ToParticipant):
        return AgentTarget(ids[tgt.participant])
    if isinstance(tgt, Relative):
        if tgt.kind == "round_robin":
            return NextOf([ids[p] for p in conv.participants])
        if tgt.kind == "stay":
            return StayTarget()
        return AgentTarget(ids[conv.start.speaker])
    if isinstance(tgt, ToConversation | Choose):
        key = tgt.conversation if isinstance(tgt, ToConversation) else CHOOSER
        call = tgt.model_dump(mode="json", exclude_unset=True)
        return Detour(ids[f"/{key}"], call)  # "/": an agent of ours, not a participant
    end = EndedError.terminated(tgt)
    return Ends(end.reason, end.outcome)


def _spec(cond: TransitionCondition) -> Spec:
    """A condition as AG2's graph holds it in JSON."""
    graph_json = TransitionGraph("", [Transition(cond, StayTarget())]).to_dict()
    rules = cast("list[dict[str, Spec]]", graph_json["transitions"])
    return rules[0]["when"]


def _target_spec(tgt: TransitionTarget) -> Spec:
    """A target as AG2's graph holds it in JSON."""
    graph_json = TransitionGraph("", [Transition(Always(), tgt)]).to_dict()
    rules = cast("list[dict[str, Spec]]", graph_json["transitions"])
    return rules[0]["then"]


def _condition(spec: Spec) -> TransitionCondition:
    """A condition read back from JSON, from AG2's registry (ours are in it)."""
    return TransitionRegistry.default().condition_from_dict(spec)


__all__ = [
    "CALLED",
    "CHOOSER",
    "CONDITIONS",
    "EMPTY",
    "NEXT",
    "TARGETS",
    "VALUE",
    "WRITES",
    "Called",
    "ContextAt",
    "Detour",
    "Each",
    "Ends",
    "NextOf",
    "NotThat",
    "Says",
    "Setting",
    "ended",
    "graph",
    "turn_text",
]
