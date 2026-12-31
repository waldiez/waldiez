# SPDX-License-Identifier: Apache-2.0
"""AG2's workflow adapter, with what a turn means in the format put on its packet.

AG2 makes each turn a packet (``EV_PACKET``) and folds it into the workflow's
state: the context updates the packet carries first, then its routing (a
finish, a handoff), else the graph's rules. The engine's `Adapter` is AG2's own
(`WorkflowAdapter`), building the packet with what the native engine reads of
a turn, by what the conversation's `Plan` says of its speaker:

- the speaker's handoff or finish (`waldiez.engine.ag2.tools.RoutingTool`), as
  AG2's own routing, which wins over the rules as a handoff does natively;
- its ``writes``: the turn's value (a structured reply's object, else its text),
  as AG2's own context update, applied before the rules are read;
- the flow's tools it called, by id, for ``tool_called``
  (`waldiez.engine.ag2.graph.Called`);
- its value, which a `function` participant's reply carries as it is (`VALUE`).

A transition's ``set`` is applied when it is taken: after AG2 folds a packet by
the graph's rules, the adapter finds the rule that held, as AG2 found it
(`taken`), and sets the context as its `Setting` says, rendered as the native
engine renders it.

A sub-conversation's agent (`waldiez.engine.ag2.graph.Detour`) says its result
in a packet of its own, routed as the engine says (the ``return_to``, or back
to who called it), in a field of ours (`NEXT`): as AG2's routing, AG2 would show
the result as a handoff. As natively, that is not a turn: it is not counted towards
``max_turns``, and a conversation at its cap still runs the sub-conversation
its last turn called, then ends.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, cast

from ag2.events import (
    BaseEvent,
    Input,
    ModelMessage,
    ModelResponse,
    TextInput,
    ToolCallEvent,
)
from ag2.network import AdapterResult, WorkflowAdapter, WorkflowState
from ag2.network.channel import ChannelMetadata
from ag2.network.envelope import EV_PACKET, Envelope
from ag2.network.transitions import TransitionGraph, TransitionTarget
from ag2.network.views import (
    EnvelopeRenderer,
    NamedTranscript,
    NameResolver,
    ViewPolicy,
    default_name_resolver,
)
from pydantic import JsonValue
from typing_extensions import override

from waldiez.engine.ends import EndedError
from waldiez.engine.history import apart
from waldiez.engine.tools import FINISH_TOOL, HANDOFF_TOOL
from waldiez.flow.templates import Names, render_object, weighed

from .graph import CALLED, EMPTY, NEXT, VALUE, WRITES, Setting
from .tools import routed

if TYPE_CHECKING:
    from ag2.agent import AgentReply
    from ag2.network.client import HubClient


@dataclass
class Plan:
    """What the adapter knows of a conversation's speakers, by their agent ids."""

    #: The names a transition's ``set`` renders with, once the turn is folded in.
    names: Callable[[WorkflowState, Envelope], Names]
    #: Each agent's name in the flow, by its id: the hub may have it under another.
    called: Mapping[str, str]
    #: Every name a transcript of the flow may give a speaker.
    voices: frozenset[str] = frozenset()
    #: Each participant's agent id.
    ids: dict[str, str] = field(default_factory=dict[str, str])
    #: The context key each speaker ``writes`` its turn to.
    writes: dict[str, str] = field(default_factory=dict[str, str])
    #: The speakers whose turn is a structured reply: its text is its value's JSON.
    structured: set[str] = field(default_factory=set[str])
    #: Each speaker's own tools: the name each function is offered under, to its tool id.
    tools: dict[str, dict[str, str]] = field(default_factory=dict[str, dict[str, str]])
    #: The agents that stand for sub-conversations and picks, whose packets are not turns.
    detours: set[str] = field(default_factory=set[str])
    #: The agent that stands for picks, whose packets no participant is shown.
    chooser: str = ""
    #: The target the rules took for each packet they routed, by its envelope id: read
    #: again after the fold, a rule may no longer hold once its ``set`` is applied.
    taken: dict[str, TransitionTarget] = field(default_factory=dict[str, TransitionTarget])


class _KeptReplies:
    """AG2's own view of the channel, with the speaker's earlier replies kept.

    AG2's view gives a speaker each of its own earlier turns as a bare
    ``ModelMessage``, which AG2 marks transient and leaves out of what the model
    is sent (ag2 1.4.2): the speaker would never see what it said. Given as the
    ``ModelResponse`` it was, it is sent, as natively.
    """

    def __init__(
        self, inner: ViewPolicy, called: Mapping[str, str], voices: frozenset[str]
    ) -> None:
        """AG2's ``inner`` view, its own replies kept, and the others' under their names."""
        self.inner: ViewPolicy = inner
        self.voices: frozenset[str] = voices
        self.called: Mapping[str, str] = called
        self.name: str = "waldiez_kept_replies"

    async def project(
        self,
        wal: list[Envelope],
        *,
        participant_id: str,
        channel: ChannelMetadata,
        render_envelope: EnvelopeRenderer,
        name_for: NameResolver = default_name_resolver,
    ) -> list[BaseEvent]:
        """The inner view's events, each own reply a ``ModelResponse``.

        What others said is quoted as natively (`waldiez.engine.history.apart`).
        """

        def render(envelope: Envelope) -> Sequence[Input] | None:
            parts = render_envelope(envelope)
            if parts is None or envelope.sender_id == participant_id:
                return parts
            others = self.voices - {self.called.get(envelope.sender_id, "")}
            return [
                TextInput(apart(p.content, others)) if isinstance(p, TextInput) else p
                for p in parts
            ]

        events = await self.inner.project(
            wal,
            participant_id=participant_id,
            channel=channel,
            render_envelope=render,
            name_for=lambda aid: self.called.get(aid, name_for(aid)),
        )
        return [ModelResponse(e) if type(e) is ModelMessage else e for e in events]


class Adapter(WorkflowAdapter):
    """AG2's workflow, its packets carrying what the format means by a turn."""

    def __init__(self, plan: Plan) -> None:
        """The workflow of the conversation ``plan`` tells of."""
        super().__init__()
        self.plan: Plan = plan

    @override
    def build_round_envelope(
        self,
        metadata: ChannelMetadata,
        sender_id: str,
        reply: "AgentReply",  # AG2's own, as its parent says it
        events: list[BaseEvent],
        state: WorkflowState | None,
        hub: "HubClient",
    ) -> Envelope:
        """The turn's packet: its text, its routing, its writes, the tools it called."""
        body = "" if reply.body is None else reply.body
        said = reply.response.metadata
        value = cast("JsonValue", said[VALUE]) if VALUE in said else self.value(sender_id, body)
        updates: dict[str, JsonValue] = {}
        key = cast("str | None", said.get(WRITES, self.plan.writes.get(sender_id)))
        if key is not None:
            updates[key] = value
        own = self.plan.tools.get(sender_id, {})
        called = [own[e.name] for e in events if isinstance(e, ToolCallEvent) and e.name in own]
        called += cast("list[str]", said.get(CALLED, []))
        routing = self._routing(routed(said))
        data: dict[str, JsonValue] = {
            "routing": routing,
            "context_updates": {"set": updates, "delete": []},
            "body": body if body != "" else EMPTY,
            CALLED: list(dict.fromkeys(called)),
            VALUE: value,
        }
        if sender_id in self.plan.detours:  # its own, so AG2 shows no handoff with the result
            data[NEXT] = routing
            data["routing"] = {"kind": "text"}
        return Envelope(
            channel_id=metadata.channel_id,
            sender_id=sender_id,
            audience=[] if sender_id == self.plan.chooser else None,
            event_type=EV_PACKET,
            event_data=data,
        )

    def value(self, sender_id: str, body: str) -> JsonValue:
        """A turn's value: a structured reply's object, else its text."""
        text = "" if body == EMPTY else body
        if sender_id in self.plan.structured:
            return cast("JsonValue", json.loads(text))  # the client wrote it from a value
        return text

    def _routing(self, chosen: dict[str, JsonValue] | None) -> dict[str, JsonValue]:
        """AG2's routing for the reply's handoff or end; ``text``, for neither.

        A speaker hands off to a participant (``handoff``) or finishes; a
        sub-conversation's agent goes on to an agent (``agent``) or ends the
        conversation as its ``return_to`` says (``ends``).
        """
        if chosen is None:
            return {"kind": "text"}
        to = chosen.get("handoff")
        agent = self.plan.ids[to] if isinstance(to, str) else chosen.get("agent")
        if isinstance(agent, str):
            return {"kind": "handoff", "tool": HANDOFF_TOOL, "reason": "", "target": agent}
        end = cast("dict[str, str]", chosen.get("ends", {}))
        if end == {}:
            finished = EndedError.finished()
            end = {"reason": finished.reason, "outcome": finished.outcome}
        reason = json.dumps(end)
        return {"kind": "finish", "tool": FINISH_TOOL, "reason": reason, "summary": ""}

    @override
    def fold(self, envelope: Envelope, state: WorkflowState) -> WorkflowState:
        """AG2's fold, then the ``set`` of the transition it took, if any.

        A sub-conversation's packet is not a turn: the count stays as it was.
        """
        if envelope.event_type == EV_PACKET and envelope.sender_id in self.plan.detours:
            data = {**envelope.event_data, "routing": envelope.event_data[NEXT]}
            folded = super().fold(replace(envelope, event_data=data), state)  # routed as it says
            folded.turn_count = state.turn_count
            return folded
        folded = super().fold(envelope, state)
        if envelope.event_type != EV_PACKET:
            return folded
        routing = envelope.event_data.get("routing")
        if isinstance(routing, dict) and routing.get("kind") in {"handoff", "finish"}:
            return folded
        then = taken(folded, envelope)
        self.plan.taken[envelope.envelope_id] = then
        if isinstance(then, Setting):
            names = {**self.plan.names(folded, envelope), "context": folded.context_vars}
            sets = render_object(then.sets, names)
            folded.context_vars = weighed({**folded.context_vars, **sets})
        return folded

    @override
    def default_view_policy(self, metadata: ChannelMetadata, participant_id: str) -> ViewPolicy:
        """Every message, as on the other engines: AG2's default view drops the older ones."""
        return _KeptReplies(NamedTranscript(), self.plan.called, self.plan.voices)

    @override
    def on_accepted(
        self, metadata: ChannelMetadata, envelope: Envelope, state: WorkflowState
    ) -> AdapterResult:
        """AG2's, but for a sub-conversation called: it runs even at ``max_turns``."""
        if state.expected_next_speaker in self.plan.detours:
            return AdapterResult()
        return super().on_accepted(metadata, envelope, state)


def taken(state: WorkflowState, envelope: Envelope) -> TransitionTarget:
    """The target the graph's rules chose for ``envelope``, folded into ``state``, as AG2 chose.

    A rule's target that sets the context is that `Setting`; the routing's default
    is the graph's.
    """
    graph = TransitionGraph.loads(state.graph_data)
    for rule in sorted(graph.transitions, key=lambda t: t.priority):
        if rule.when.evaluate(state, envelope):
            return rule.then
    return graph.default_target


__all__ = ["Adapter", "Plan", "taken"]
