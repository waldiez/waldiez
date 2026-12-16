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
the graph's rules, the adapter finds the rule that held, as AG2 found it, and
sets the context as its `Setting` says, rendered as the native engine renders it.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from ag2.events import BaseEvent, ToolCallEvent
from ag2.network import WorkflowAdapter, WorkflowState
from ag2.network.channel import ChannelMetadata
from ag2.network.envelope import EV_PACKET, Envelope
from ag2.network.transitions import TransitionGraph
from pydantic import JsonValue
from typing_extensions import override

from waldiez.engine.ends import EndedError
from waldiez.engine.tools import FINISH_TOOL, HANDOFF_TOOL
from waldiez.flow.templates import Names, render_object

from .graph import CALLED, EMPTY, VALUE, Setting
from .tools import routed

if TYPE_CHECKING:
    from ag2.agent import AgentReply
    from ag2.network.client import HubClient


@dataclass
class Plan:
    """What the adapter knows of a conversation's speakers, by their agent ids."""

    #: The names a transition's ``set`` renders with, once the turn is folded in.
    names: Callable[[WorkflowState, Envelope], Names]
    #: Each participant's agent id.
    ids: dict[str, str] = field(default_factory=dict[str, str])
    #: The context key each speaker ``writes`` its turn to.
    writes: dict[str, str] = field(default_factory=dict[str, str])
    #: The speakers whose turn is a structured reply: its text is its value's JSON.
    structured: set[str] = field(default_factory=set[str])
    #: Each speaker's own tools: the name each function is offered under, to its tool id.
    tools: dict[str, dict[str, str]] = field(default_factory=dict[str, dict[str, str]])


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
        key = self.plan.writes.get(sender_id)
        if key is not None:
            updates[key] = value
        own = self.plan.tools.get(sender_id, {})
        called = [own[e.name] for e in events if isinstance(e, ToolCallEvent) and e.name in own]
        called += cast("list[str]", said.get(CALLED, []))
        data: dict[str, JsonValue] = {
            "routing": self._routing(routed(said)),
            "context_updates": {"set": updates, "delete": []},
            "body": body if body != "" else EMPTY,
            CALLED: list(dict.fromkeys(called)),
            VALUE: value,
        }
        return Envelope(
            channel_id=metadata.channel_id,
            sender_id=sender_id,
            audience=None,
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
        """AG2's routing for the speaker's handoff or finish; ``text``, for neither."""
        if chosen is None:
            return {"kind": "text"}
        to = chosen.get("handoff")
        if isinstance(to, str):
            target = self.plan.ids[to]
            return {"kind": "handoff", "tool": HANDOFF_TOOL, "reason": "", "target": target}
        end = EndedError.finished()
        reason = json.dumps({"reason": end.reason, "outcome": end.outcome})
        return {"kind": "finish", "tool": FINISH_TOOL, "reason": reason, "summary": ""}

    @override
    def fold(self, envelope: Envelope, state: WorkflowState) -> WorkflowState:
        """AG2's fold, then the ``set`` of the transition it took, if any."""
        folded = super().fold(envelope, state)
        if envelope.event_type != EV_PACKET:
            return folded
        routing = envelope.event_data.get("routing")
        if isinstance(routing, dict) and routing.get("kind") in {"handoff", "finish"}:
            return folded
        graph = TransitionGraph.loads(folded.graph_data)
        for rule in sorted(graph.transitions, key=lambda t: t.priority):
            if rule.when.evaluate(folded, envelope):
                if isinstance(rule.then, Setting):
                    names = {**self.plan.names(folded, envelope), "context": folded.context_vars}
                    sets = render_object(rule.then.sets, names)
                    folded.context_vars = {**folded.context_vars, **sets}
                break
        return folded


__all__ = ["Adapter", "Plan"]
