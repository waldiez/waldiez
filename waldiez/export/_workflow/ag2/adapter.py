# SPDX-License-Identifier: Apache-2.0
"""AG2's workflow adapter, its packets carrying what a flow means by a turn.

Each turn is a packet AG2 folds into the workflow's state: the context it sets,
then its routing (a handoff, a finish) or the graph's rules. This adapter, AG2's
own with a few of its hooks overridden:

- offers a `Speaker` its handoff and finish tools, which end its turn;
- puts on the packet the turn's value, what it writes to the context, and the
  tools it called;
- applies a taken transition's `workflow.graph.Setting`;
- does not count as a turn one that stands for a sub-conversation or a pick;
- shows a speaker its own earlier turns, which AG2 1.4 leaves out.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, cast

from ag2 import tool
from ag2.events import BaseEvent, Input, ModelMessage, ModelResponse, TextInput
from ag2.events.tool_events import ToolResult
from ag2.network import AdapterResult, WorkflowAdapter, WorkflowState
from ag2.network.channel import ChannelMetadata
from ag2.network.envelope import EV_PACKET, Envelope
from ag2.network.transitions import TransitionTarget
from ag2.network.views import (
    EnvelopeRenderer,
    NamedTranscript,
    NameResolver,
    ViewPolicy,
    default_name_resolver,
)
from ag2.tools.tool import Tool
from pydantic import JsonValue
from typing_extensions import override

from waldiez.export._workflow.ag2.graph import (
    CALLED,
    EMPTY,
    VALUE,
    Setting,
    taken,
    turn_text,
    written,
)
from waldiez.export._workflow.ag2.speaking import TURN, Speaker, reply_schema
from waldiez.export._workflow.parts import Chooser, End, JsonObject, Participant
from waldiez.export._workflow.runs import FINISHING, apart, handing_off
from waldiez.export._workflow.templates import as_text, render_object

if TYPE_CHECKING:
    from ag2.agent import AgentReply
    from ag2.network.client import AgentClient, HubClient

#: Where a reply's metadata and a stand-in's packet say where the turn goes.
ROUTING = "routed"
HANDOFF_TOOL = "handoff"
FINISH_TOOL = "finish"


def going_to(agent: str) -> JsonObject:
    """AG2's routing to ``agent``."""
    return {"kind": "handoff", "tool": HANDOFF_TOOL, "reason": "", "target": agent}


def ending(end: End) -> JsonObject:
    """AG2's routing to the conversation's end."""
    return {"kind": "finish", "tool": FINISH_TOOL, "reason": written(end), "summary": ""}


@dataclass
class Plan:
    """What the adapter knows of the conversation it routes."""

    #: Those who take its turns, by id.
    speaking: Mapping[str, Participant]
    #: What templates see besides the conversation itself.
    base: JsonObject
    #: The names of all who speak in the flow.
    voices: frozenset[str] = frozenset()
    #: Each participant, by its agent's id; and each id, by the participant.
    participants: dict[str, str] = field(default_factory=dict[str, str])
    ids: dict[str, str] = field(default_factory=dict[str, str])
    #: Each agent's name in the flow, by its id: the hub may have it under another.
    called: dict[str, str] = field(default_factory=dict[str, str])
    #: The agents that stand for sub-conversations and picks; the one for the picks.
    stand_ins: set[str] = field(default_factory=set[str])
    picker: str = ""
    #: The target each packet took, by its envelope's id.
    taken: dict[str, TransitionTarget] = field(default_factory=dict[str, TransitionTarget])

    def to(self, speaker: str) -> list[str]:
        """Who participant ``speaker`` may hand off to here."""
        part = self.speaking[speaker]
        return [p for p in part.handoffs if p in self.ids] if isinstance(part, Chooser) else []


class Adapter(WorkflowAdapter):
    """AG2's workflow, for one conversation of a flow."""

    def __init__(self, plan: Plan) -> None:
        """The workflow of ``plan``'s conversation."""
        super().__init__()
        self.plan: Plan = plan

    @override
    def tools_for(
        self,
        client: "AgentClient",
        metadata: ChannelMetadata,
        state: WorkflowState,
        participant_id: str,
    ) -> list[Tool]:
        """The speaker's handoff and finish, those it may make here."""
        pid = self.plan.participants[participant_id]
        part = self.plan.speaking[pid]
        to = self.plan.to(pid)
        offered: list[Tool] = []
        if to != []:
            offered.append(self._handoff(to))
        if isinstance(part, Speaker) and part.finish:
            offered.append(_finish())
        return offered

    def _handoff(self, offered: list[str]) -> Tool:
        about, schema = handing_off({pid: self.plan.speaking[pid] for pid in offered})

        async def handoff(to: str) -> ToolResult:
            if to not in offered:
                raise NotOfferedError(offered)
            return _routed(going_to(self.plan.ids[to]))

        return tool(
            handoff,
            name=HANDOFF_TOOL,
            description=about,
            schema=schema,
        )

    def packet(  # noqa: PLR0913  # each is a part of the packet, given by name
        self,
        channel: str,
        sender: str,
        value: JsonValue,
        *,
        writes: str | None = None,
        called: list[str] | None = None,
        routing: JsonObject | None = None,
    ) -> Envelope:
        """A turn of agent ``sender``: its ``value``, as text too, and where it goes.

        A stand-in's routing is kept apart (`fold` reads it): as the packet's own,
        AG2 would show its turn as a handoff.
        """
        text = as_text(value)
        goes: JsonObject = {"kind": "text"} if routing is None else routing
        stands_in = sender in self.plan.stand_ins
        data: JsonObject = {
            "routing": {"kind": "text"} if stands_in else goes,
            "context_updates": {"set": {} if writes is None else {writes: value}, "delete": []},
            "body": text if text != "" else EMPTY,
            CALLED: [*dict.fromkeys([] if called is None else called)],
            VALUE: value,
        }
        if stands_in:
            data[ROUTING] = goes
        return Envelope(
            channel_id=channel,
            sender_id=sender,
            audience=[] if sender == self.plan.picker else None,
            event_type=EV_PACKET,
            event_data=data,
        )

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
        """The packet of a speaker's turn: an object, for one with a schema, else its text."""
        part = self.plan.speaking[self.plan.participants[sender_id]]
        body = "" if reply.body is None or reply.body == EMPTY else reply.body
        in_json = isinstance(part, Speaker) and reply_schema(part.agent) is not None
        value = body if not in_json else cast("JsonValue", json.loads(body))
        routing = cast("JsonObject | None", reply.response.metadata.get(ROUTING))
        return self.packet(
            metadata.channel_id,
            sender_id,
            value,
            writes=part.writes,
            called=TURN.get().called,
            routing=routing,
        )

    @override
    def fold(self, envelope: Envelope, state: WorkflowState) -> WorkflowState:
        """AG2's fold, then what the transition taken sets in the context."""
        if envelope.event_type != EV_PACKET:
            return super().fold(envelope, state)
        if envelope.sender_id in self.plan.stand_ins:  # no turn: whoever spoke last still did
            data = {**envelope.event_data, "routing": envelope.event_data[ROUTING]}
            folded = super().fold(replace(envelope, event_data=data), state)
            folded.turn_count = state.turn_count
            folded.last_speaker_id = state.last_speaker_id
            return folded
        folded = super().fold(envelope, state)
        if envelope.event_data["routing"] != {"kind": "text"}:
            return folded
        then = taken(folded, envelope)
        self.plan.taken[envelope.envelope_id] = then
        if isinstance(then, Setting):
            speaker = self.plan.participants[envelope.sender_id]
            names: JsonObject = {
                **self.plan.base,
                "context": folded.context_vars,
                "last": {"text": turn_text(envelope), "speaker": speaker},
            }
            folded.context_vars = {**folded.context_vars, **render_object(then.sets, names)}
        return folded

    @override
    def on_accepted(
        self, metadata: ChannelMetadata, envelope: Envelope, state: WorkflowState
    ) -> AdapterResult:
        """AG2's; but what the last turn called still runs at ``max_turns``."""
        if state.expected_next_speaker in self.plan.stand_ins:
            return AdapterResult()
        return super().on_accepted(metadata, envelope, state)

    @override
    def default_view_policy(self, metadata: ChannelMetadata, participant_id: str) -> ViewPolicy:
        """The whole conversation: AG2's default view leaves out all but its last messages."""
        return _OwnTurnsKept(NamedTranscript(), self.plan.called, self.plan.voices)


class NotOfferedError(ValueError):
    """A handoff to someone who is not among those offered: said to the model."""

    def __init__(self, offered: list[str]) -> None:
        """The error, with those who are."""
        super().__init__(f"`to` must be one of: {', '.join(offered)}")


def _finish() -> Tool:
    async def finish() -> ToolResult:
        return _routed(ending(End("finish")))

    return tool(
        finish,
        name=FINISH_TOOL,
        description=FINISHING,
    )


def _routed(routing: JsonObject) -> ToolResult:
    """A tool's result that ends the turn, on what the model said with the call."""
    return ToolResult(TextInput(TURN.get().said), final=True, metadata={ROUTING: routing})


class _OwnTurnsKept:
    """AG2's view, each of the speaker's own turns a ``ModelResponse``.

    AG2 1.4 gives them as bare ``ModelMessage``s, which it then leaves out of what
    the model is sent: a speaker would never see what it said.
    """

    def __init__(
        self, inner: ViewPolicy, called: Mapping[str, str], voices: frozenset[str]
    ) -> None:
        self.voices: frozenset[str] = voices
        self.inner: ViewPolicy = inner
        self.called: Mapping[str, str] = called
        self.name: str = "own_turns_kept"

    async def project(
        self,
        wal: list[Envelope],
        *,
        participant_id: str,
        channel: ChannelMetadata,
        render_envelope: EnvelopeRenderer,
        name_for: NameResolver = default_name_resolver,
    ) -> list[BaseEvent]:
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


__all__ = ["Adapter", "Plan", "ending", "going_to"]
