# SPDX-License-Identifier: Apache-2.0
"""What a conversation's ``TransitionGraph`` needs beyond AG2's own conditions and targets.

AG2 reads a workflow's graph back from JSON at every turn, so each is registered
with it here, under a name of its own, and holds only JSON: a condition or a
target given inside another is kept as AG2 writes it (`Written`).

A graph names agents by the ids the hub gives them when they are registered, so
it is made by a function of them (`Ids`). The conversation is opened by an agent
of its own (``ids.start``), whose message AG2 counts as a turn: a graph's
``max_turns`` is one more than the turns its participants may take.
"""

import json
from dataclasses import dataclass, field
from typing import ClassVar, Literal, cast

from ag2.network import WorkflowState
from ag2.network.envelope import EV_PACKET, Envelope
from ag2.network.transitions import (
    Always,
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

from .templates import find, json_equal, says

#: A condition or a target as AG2 writes it: ``{"name": ..., "args": {...}}``.
Written = dict[str, JsonValue]
Outcome = Literal["success", "failure"]

#: The text of a turn that said nothing: AG2 posts no empty reply.
EMPTY = "\u200b"
#: Where a turn's packet lists the tools it called, and holds its value (a
#: structured reply's object, a function's return, else its text).
CALLED = "called"
VALUE = "value"


@dataclass(frozen=True)
class Ids:
    """The ids of a conversation's agents, which its graph names them by."""

    #: The agent that opens the conversation.
    start: str
    #: The participants', in turn order.
    participants: dict[str, str]
    #: Those that stand for the sub-conversations it calls, by the conversation.
    calls: dict[str, str] = field(default_factory=dict[str, str])
    #: The one that stands for its picks of the next speaker.
    picker: str = ""

    def __getitem__(self, participant: str) -> str:
        """The id of ``participant``."""
        return self.participants[participant]

    @property
    def order(self) -> list[str]:
        """The participants' ids, in turn order."""
        return list(self.participants.values())


@dataclass(frozen=True)
class End:
    """How a conversation ended."""

    reason: str
    outcome: Outcome = "success"

    def written(self) -> str:
        """The end as the reason AG2 closes the channel with."""
        return json.dumps({"reason": self.reason, "outcome": self.outcome})

    @classmethod
    def read(cls, close_reason: str) -> "End":
        """The end AG2 closed the channel with: ours, or its own ``max_turns``."""
        if not close_reason.startswith("{"):
            return cls(close_reason)
        said = cast("dict[str, str]", json.loads(close_reason))
        return cls(said["reason"], cast("Outcome", said["outcome"]))


def turn_text(packet: Envelope) -> str:
    """What a turn said."""
    body = packet.event_data.get("body")
    return body if isinstance(body, str) and body != EMPTY else ""


# ── conditions ────────────────────────────────────────────────────────────────


@dataclass(slots=True)
class Says(TransitionCondition):
    """The turn contains ``text``, or (``equals``) is it."""

    text: str
    equals: bool = False
    case_sensitive: bool = False
    name: ClassVar[str] = "says"

    @override
    def evaluate(self, state: WorkflowState, envelope: Envelope) -> bool:
        """Whether the turn just taken said it."""
        return envelope.event_type == EV_PACKET and says(
            turn_text(envelope), self.text, equals=self.equals, case_sensitive=self.case_sensitive
        )


@dataclass(slots=True)
class ContextAt(TransitionCondition):
    """The context holds ``value`` at the dotted ``path``."""

    path: str
    value: JsonValue
    name: ClassVar[str] = "context_at"

    @override
    def evaluate(self, state: WorkflowState, envelope: Envelope) -> bool:
        """Whether it does now."""
        there, value = find(state.context_vars, self.path)
        return there and json_equal(value, self.value)


@dataclass(slots=True)
class Called(TransitionCondition):
    """The turn called ``tool``."""

    tool: str
    name: ClassVar[str] = "called"

    @override
    def evaluate(self, state: WorkflowState, envelope: Envelope) -> bool:
        """Whether its packet lists it."""
        called = envelope.event_data.get(CALLED)
        return isinstance(called, list) and self.tool in called


@dataclass(slots=True)
class Every(TransitionCondition):
    """All of the conditions hold."""

    of: list[TransitionCondition] | list[Written]
    name: ClassVar[str] = "every"

    def __post_init__(self) -> None:
        """Keep the conditions as JSON."""
        self.of = [_when(c) for c in self.of]

    @override
    def evaluate(self, state: WorkflowState, envelope: Envelope) -> bool:
        """Whether they all do."""
        return all(_condition(c).evaluate(state, envelope) for c in self.of)


@dataclass(slots=True)
class Some(TransitionCondition):
    """At least one of the conditions holds."""

    of: list[TransitionCondition] | list[Written]
    name: ClassVar[str] = "some"

    def __post_init__(self) -> None:
        """Keep the conditions as JSON."""
        self.of = [_when(c) for c in self.of]

    @override
    def evaluate(self, state: WorkflowState, envelope: Envelope) -> bool:
        """Whether any does."""
        return any(_condition(c).evaluate(state, envelope) for c in self.of)


@dataclass(slots=True)
class Unless(TransitionCondition):
    """The condition does not hold."""

    condition: TransitionCondition | Written
    name: ClassVar[str] = "unless"

    def __post_init__(self) -> None:
        """Keep the condition as JSON."""
        self.condition = _when(self.condition)

    @override
    def evaluate(self, state: WorkflowState, envelope: Envelope) -> bool:
        """Whether it does not."""
        return not _condition(self.condition).evaluate(state, envelope)


# ── targets ───────────────────────────────────────────────────────────────────


@dataclass(slots=True)
class NextOf(TransitionTarget):
    """The one after who just spoke, in ``order``.

    AG2's own round robin goes over the whole channel, with the agent that opened it.
    """

    order: list[str]
    name: ClassVar[str] = "next_of"

    @override
    def resolve(self, state: WorkflowState, envelope: Envelope) -> TransitionDecision:
        """The next, the first after the last."""
        spoke = self.order.index(cast("str", state.last_speaker_id))
        return TransitionDecision(self.order[(spoke + 1) % len(self.order)])


@dataclass(slots=True)
class Ends(TransitionTarget):
    """The conversation ends; a ``failure`` ends the run."""

    reason: str
    outcome: Outcome = "success"
    name: ClassVar[str] = "ends"

    @override
    def resolve(self, state: WorkflowState, envelope: Envelope) -> TransitionDecision:
        """No one speaks next."""
        return TransitionDecision(None, End(self.reason, self.outcome).written())


@dataclass(slots=True)
class Setting(TransitionTarget):
    """``then``, with ``sets`` put in the context first (`workflow.adapter.Adapter`)."""

    sets: dict[str, JsonValue]
    then: TransitionTarget | Written
    name: ClassVar[str] = "setting"

    def __post_init__(self) -> None:
        """Keep the target as JSON."""
        self.then = _then(self.then)

    @override
    def resolve(self, state: WorkflowState, envelope: Envelope) -> TransitionDecision:
        """Where ``then`` goes."""
        return target(self.then).resolve(state, envelope)


@dataclass(slots=True)
class Call(TransitionTarget):
    """Another conversation is run, then this one goes on.

    ``agent`` stands for it here (``ids.calls``): its turn says the result.
    ``message`` opens it in place of its own; ``writes`` is the context key the
    result goes to; ``then`` is who speaks after it, by default who called it.
    """

    agent: str
    conversation: str
    message: str | None = None
    writes: str | None = None
    then: TransitionTarget | Written | None = None
    name: ClassVar[str] = "call"

    def __post_init__(self) -> None:
        """Keep the target as JSON."""
        self.then = None if self.then is None else _then(self.then)

    @override
    def resolve(self, state: WorkflowState, envelope: Envelope) -> TransitionDecision:
        """The agent that stands for it."""
        return TransitionDecision(self.agent)


@dataclass(slots=True)
class Pick(TransitionTarget):
    """The next speaker is picked ``among`` the participants named.

    ``agent`` stands for the pick (``ids.picker``), and no participant is shown
    its turn. ``by`` names who picks, among the flow's ``pickers`` (a participant
    or a model); none is a random pick. ``prompt`` is what they are asked.
    """

    agent: str
    among: list[str]
    by: str | None = None
    prompt: str | None = None
    name: ClassVar[str] = "pick"

    @override
    def resolve(self, state: WorkflowState, envelope: Envelope) -> TransitionDecision:
        """The agent that stands for it."""
        return TransitionDecision(self.agent)


_CONDITIONS: tuple[type[TransitionCondition], ...] = (Says, ContextAt, Called, Every, Some, Unless)
_TARGETS: tuple[type[TransitionTarget], ...] = (NextOf, Ends, Setting, Call, Pick)
for _condition_cls in _CONDITIONS:
    register_condition(_condition_cls)
for _target_cls in _TARGETS:
    register_target(_target_cls)


# ── to and from JSON ──────────────────────────────────────────────────────────


def _when(part: TransitionCondition | Written) -> Written:
    """A condition as AG2 writes it."""
    if isinstance(part, dict):
        return part
    graph = TransitionGraph("", [Transition(part, StayTarget())])
    return cast("list[dict[str, Written]]", graph.to_dict()["transitions"])[0]["when"]


def _then(part: TransitionTarget | Written) -> Written:
    """A target as AG2 writes it."""
    if isinstance(part, dict):
        return part
    graph = TransitionGraph("", [Transition(Always(), part)])
    return cast("list[dict[str, Written]]", graph.to_dict()["transitions"])[0]["then"]


def _condition(part: TransitionCondition | Written) -> TransitionCondition:
    """A condition read back."""
    return TransitionRegistry.default().condition_from_dict(_when(part))


def target(part: TransitionTarget | Written) -> TransitionTarget:
    """A target read back."""
    return TransitionRegistry.default().target_from_dict(_then(part))


def taken(state: WorkflowState, envelope: Envelope) -> TransitionTarget:
    """The target the graph gives ``envelope``, folded into ``state``: the first rule that holds."""
    graph = TransitionGraph.loads(state.graph_data)
    for rule in sorted(graph.transitions, key=lambda t: t.priority):
        if rule.when.evaluate(state, envelope):
            return rule.then
    return graph.default_target


__all__ = [
    "CALLED",
    "EMPTY",
    "VALUE",
    "Call",
    "Called",
    "ContextAt",
    "End",
    "Ends",
    "Every",
    "Ids",
    "NextOf",
    "Outcome",
    "Pick",
    "Says",
    "Setting",
    "Some",
    "Unless",
    "Written",
    "taken",
    "target",
    "turn_text",
]
