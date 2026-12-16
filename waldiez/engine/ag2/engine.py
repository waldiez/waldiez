# SPDX-License-Identifier: Apache-2.0
"""A run on AG2: the flow's conversation as an ``ag2.network`` workflow, in memory.

Each run opens a hub of its own (a `MemoryKnowledgeStore`, a `LocalLink`: nothing
leaves the process) and registers an AG2 agent per participant, whose model is
one of wactorz's or a person (`waldiez.engine.ag2.models`), with the tools it is
offered: the flow's, and its handoff and finish (`waldiez.engine.ag2.tools`).
The run's start is an agent too, the channel's creator: it opens the workflow
with the routing as AG2's graph (`waldiez.engine.ag2.graph`) and posts the
opening message. AG2 then passes the turns, each a packet that the engine's
adapter makes and folds (`waldiez.engine.ag2.adapter`); the engine follows them,
as the hub reports each envelope it accepted, and says them as the native
engine does (`waldiez.engine.events`), with the same ends (`EndedError`) and the
same output.

The routing is AG2's to apply, so a run here takes the same route as on the
native engine: the same speakers in order, the same end and result. What each
turn is shown is AG2's own (its view of the channel), not the native engine's
history rule. A turn that fails (`TurnFailedError`: a person who did not answer)
fails its conversation; any other error in a turn stops the run, raised from
`Ag2Engine.run` as the native engine raises it.
"""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from ag2 import Agent
from ag2.knowledge import MemoryKnowledgeStore
from ag2.network import (
    WORKFLOW_TYPE,
    Hub,
    HubClient,
    LocalLink,
    WorkflowState,
)
from ag2.network.channel import ChannelMetadata
from ag2.network.client.handlers import default_handler
from ag2.network.envelope import EV_PACKET, EV_TEXT, Envelope
from ag2.network.hub.listener import BaseHubListener
from pydantic import JsonValue
from typing_extensions import override

from waldiez.engine.core import Failure, FlowOutcome
from waldiez.engine.ends import EndedError
from waldiez.engine.events import DoneEvent, EndEvent, Event, Listener, SpeakingEvent, TurnEvent
from waldiez.engine.native import Completer, ModelResolver, Operator
from waldiez.engine.native.runtime import (
    DEFAULT_SUMMARY_PROMPT,
    REPLY_AS_JSON,
    completer_for,
    routing_tools,
)
from waldiez.engine.native.support import UnsupportedTurnError
from waldiez.engine.runtime import TurnFailedError
from waldiez.engine.tools import Toolset
from waldiez.flow.model import (
    Conversation,
    Flow,
    FunctionParticipant,
    HumanParticipant,
    JsonObject,
    LlmParticipant,
    Summary,
)
from waldiez.flow.templates import Names, as_text, render, render_object

from .adapter import Adapter, Plan
from .graph import EMPTY, VALUE, ended, graph, turn_text
from .models import CompleterConfig, FunctionConfig, Meter, Now, PersonConfig, Seat
from .tools import RoutingTool, flow_tools

if TYPE_CHECKING:
    from ag2.network.client import AgentClient

# AG2 logs a turn that failed with its traceback; the run says it as the conversation's end.
logging.getLogger("ag2").addHandler(logging.NullHandler())

#: The name of the agent that opens the channel and says the opening message.
START = "start"
#: What a channel's own events are named (an invite, which a participant acks).
CHANNEL_EVENTS = "ag2.channel."
#: The name of the agent that writes a summary result.
SUMMARY = "summary"
#: A model's system prompt, as AG2 asks for it at each turn.
SystemPrompt = Callable[[], Awaitable[str]]


@dataclass(frozen=True)
class _Failed:
    """A turn that raised, as the hub reported it."""

    problem: BaseException


@dataclass(frozen=True)
class _Closed:
    """The channel closed, with AG2's reason."""

    reason: str


class _Feed(BaseHubListener):
    """What the hub accepted on the run's channel, and the turns that failed, in order."""

    def __init__(self) -> None:
        super().__init__()
        self.items: asyncio.Queue[Envelope | _Failed | _Closed] = asyncio.Queue()

    @override
    async def on_envelope_posted(self, envelope: Envelope, metadata: ChannelMetadata) -> None:
        """An envelope the hub accepted."""
        await self.items.put(envelope)

    @override
    async def on_channel_event(
        self,
        channel_id: str,
        kind: str,
        payload: dict[str, object],
    ) -> None:
        """The channel closed (or expired: it is given no TTL, so it does not)."""
        if kind in {"closed", "expired"}:
            await self.items.put(_Closed(str(payload.get("reason", ""))))

    @override
    async def on_turn_failed(
        self, channel_id: str, agent_id: str, envelope_id: str, exc: BaseException
    ) -> None:
        """A turn that raised."""
        await self.items.put(_Failed(exc))


@dataclass
class _Run:
    """One conversation's run on its channel."""

    cid: str
    conv: Conversation
    base: JsonObject
    message: str
    #: The participant each agent id stands for.
    pids: dict[str, str]
    meter: Meter
    #: The workflow's channel, once it is open.
    channel: str = ""
    turn: int = 0
    last: tuple[str, str] | None = None
    #: The latest turn's value (a structured reply's object, else its text).
    value: JsonValue = ""
    #: Each speaker's latest value, for a ``participant`` result.
    latest: dict[str, JsonValue] = field(default_factory=dict[str, JsonValue])
    #: The conversation's context, as the latest turn left it.
    context: JsonObject = field(default_factory=dict[str, JsonValue])
    #: The conversation as an observer reads it, for a summary: the opening, then each turn.
    transcript: list[str] = field(default_factory=list[str])
    #: Each agent's client, by its id.
    clients: "dict[str, AgentClient]" = field(default_factory=dict[str, "AgentClient"])
    #: The turns given and not yet taken (`Ag2Engine._give`).
    given: set[asyncio.Task[None]] = field(default_factory=set[asyncio.Task[None]])


@dataclass
class Ag2Engine:
    """Runs a loaded flow's conversation on AG2; what `waldiez.engine.Engine` is natively.

    ``system`` and ``resolve`` give the models (`waldiez.engine.native.completer_for`),
    ``operator`` asks the people. The flow is one `waldiez.engine.ag2.unsupported`
    finds nothing in.
    """

    flow: Flow
    system: Completer | None = None
    resolve: ModelResolver | None = None
    operator: Operator | None = None
    listener: Listener | None = None
    #: The flow's tools by id, open (`waldiez.tools.load.resolve`, `open_tools`).
    tools: Mapping[str, Toolset] = field(default_factory=dict[str, Toolset])
    #: What the run has cost so far: every event's ``cost_usd``.
    spent: float = field(default=0.0, init=False)

    async def run(self, flow_input: JsonObject) -> FlowOutcome:
        """One run of the flow: its ``agent.entry``, to its end."""
        cid = self.flow.agent.entry
        base: JsonObject = {"input": flow_input, "results": {}, "previous": {"result": None}}
        result, end = await self._conversation(cid, base)
        if end.outcome == "failure":
            error: JsonObject = {"error": {"conversation": cid, "reason": end.reason}}
            outcome = FlowOutcome(None, {}, Failure(cid, end.reason), error)
        else:
            results: JsonObject = {cid: result}
            names: JsonObject = {
                "input": flow_input,
                "results": results,
                "result": result,
                "previous": {"result": result},
            }
            output = render_object(self.flow.agent.output_template, names)
            outcome = FlowOutcome(result, results, None, output)
        await self._tell(DoneEvent(end.outcome, cid, end.reason, outcome.output, self.spent))
        return outcome

    async def _conversation(self, cid: str, base: JsonObject) -> tuple[JsonValue, EndedError]:
        conv = self.flow.conversations[cid]
        names: Names = {**base, "context": dict(conv.context)}
        message = as_text(render(conv.start.message, names))
        hub = await Hub.open(MemoryKnowledgeStore(), expectation_sweep_interval=0)
        run = _Run(cid, conv, base, message, {}, Meter(), context=dict(conv.context))
        run.transcript.append(message)
        plan = Plan(names=lambda _state, envelope: self._names(run, envelope))
        adapter = Adapter(plan)
        hub.register_adapter(adapter)
        feed = _Feed()
        hub.register_listener(feed)
        client = await HubClient(LocalLink(hub), hub=hub).open()
        try:
            start = await client.register(Agent(START), attach_plugin=False)
            start.on_envelope(_ignored)  # it opens and speaks first, then only listens
            ids = {pid: await self._register(client, run, plan, pid) for pid in conv.participants}
            run.pids = {aid: pid for pid, aid in ids.items()}
            plan.ids = ids
            routing = graph(conv, start.agent_id, ids)
            knobs: dict[str, JsonValue] = {
                "graph": cast("dict[str, JsonValue]", routing.to_dict()),
                "context_vars": dict(conv.context),
            }
            channel = await start.open(type=WORKFLOW_TYPE, target=list(ids.values()), knobs=knobs)
            run.channel = channel.channel_id
            _ = await channel.send(message)
            end, state = await self._follow(run, feed, adapter, channel.metadata)
            result = await self._result(run)
            event = EndEvent(cid, 0, end.reason, end.outcome, result, dict(state), run.meter.take())
            await self._tell(event)
            return result, end
        finally:
            for task in run.given:
                _ = task.cancel()
            _ = await asyncio.gather(*run.given, return_exceptions=True)
            await client.close()
            await hub.close()

    async def _register(self, client: HubClient, run: _Run, plan: Plan, pid: str) -> str:
        """The agent of participant ``pid``, registered with its tools; its id."""
        part = self.flow.participants[pid]
        seat = self._seat(run, pid)
        routing = routing_tools(self.flow, seat.handoffs, can_finish=seat.can_finish)
        tools = [RoutingTool(spec, seat.handoffs, seat.voice) for spec in routing]
        own: dict[str, str] = {}

        def seeing() -> Awaitable[Now]:
            return self._now(client, run)

        if isinstance(part, HumanParticipant):
            if self.operator is None:
                raise UnsupportedTurnError.no_operator()
            config = PersonConfig(part, self.operator, seeing, seat)
            agent = Agent(part.name, config=config, tools=tools)
        elif isinstance(part, FunctionParticipant):
            config = FunctionConfig(part, self._toolset(part.tool), seeing)
            agent = Agent(part.name, config=config)
        else:
            llm = cast("LlmParticipant", part)  # the others are refused
            for tid in llm.tools:
                toolset = self._toolset(tid)
                own |= {str(spec["name"]): tid for spec in toolset.specs}
                tools += flow_tools([toolset])
            completer, params = completer_for(self.flow, llm.model, self.system, self.resolve)
            agent = Agent(
                part.name,
                self._system(client, run, llm),
                config=CompleterConfig(completer, params, run.meter, seat),
                tools=tools,
            )
        registered = await client.register(agent, attach_plugin=False)
        aid = registered.agent_id
        registered.on_envelope(_bookkeeping(registered))  # its turns are given (`_give`)
        run.clients[aid] = registered
        plan.tools[aid] = own
        if part.writes is not None:
            plan.writes[aid] = part.writes
        if seat.schema is not None:
            plan.structured.add(aid)
        return aid

    def _toolset(self, tid: str) -> Toolset:
        """The flow's tool ``tid``, as the run was given it."""
        toolset = self.tools.get(tid)
        if toolset is None:
            raise UnsupportedTurnError.missing_tool(tid)
        return toolset

    def _seat(self, run: _Run, pid: str) -> Seat:
        """What participant ``pid`` may do in its turns of ``run``'s conversation."""
        part = self.flow.participants[pid]
        seat = Seat(part.name)
        if isinstance(part, LlmParticipant):
            seat.schema = part.response_schema
        if isinstance(part, LlmParticipant | HumanParticipant) and part.handoffs is not None:
            seat.handoffs = tuple(p for p in part.handoffs.to if p in run.conv.participants)
            seat.hand_to = tuple(self.flow.participants[p].name for p in seat.handoffs)
            seat.can_finish = part.handoffs.finish
        return seat

    def _system(self, client: HubClient, run: _Run, llm: LlmParticipant) -> SystemPrompt:
        """A model's system prompt, rendered as its turn begins, as the native engine has it."""
        prompt = llm.prompt if isinstance(llm.prompt, str) else "\n".join(llm.prompt)
        schema = llm.response_schema
        asked = (
            ""
            if schema is None
            else f"\n\n{REPLY_AS_JSON}\n{json.dumps(schema, ensure_ascii=False)}"
        )

        async def system() -> str:
            now = await self._now(client, run)
            return f"{as_text(render(prompt, now.names))}{asked}"

        return system

    async def _follow(
        self, run: _Run, feed: _Feed, adapter: Adapter, metadata: ChannelMetadata
    ) -> tuple[EndedError, JsonObject]:
        """Say each turn as AG2 passes it, to the conversation's end; and its context then."""
        state: WorkflowState = adapter.initial_state(metadata)
        cap = run.conv.turn_cap + 1
        while True:
            item = await feed.items.get()
            if isinstance(item, _Failed):
                return self._failed(run, item.problem), _context(state)
            if isinstance(item, _Closed):
                return ended(item.reason), _context(state)
            if item.event_type not in {EV_TEXT, EV_PACKET}:
                continue
            state = adapter.fold(item, state)
            run.context = _context(state)
            if item.event_type == EV_PACKET:
                await self._turn(run, item)
            following = state.expected_next_speaker
            if following is not None and state.turn_count < cap:
                await self._tell(
                    SpeakingEvent(run.cid, 0, run.turn + 1, run.pids[following], run.meter.take())
                )
                self._give(run, following, item)

    def _give(self, run: _Run, aid: str, trigger: Envelope) -> None:
        """Agent ``aid``'s turn, on the envelope that made it the next speaker.

        An agent left to itself takes a turn on any envelope that reaches it once
        the workflow expects it, a late one too, and never on its own (the hub
        does not send an agent what it said): a speaker could answer twice, or,
        speaking again right after itself, wait for ever. So the engine gives each
        turn, once, as AG2's own handler would take it.
        """
        task = asyncio.create_task(default_handler(trigger, run.clients[aid]))
        run.given.add(task)
        task.add_done_callback(run.given.discard)

    async def _turn(self, run: _Run, packet: Envelope) -> None:
        speaker, text = run.pids[packet.sender_id], turn_text(packet)
        run.turn += 1
        run.last = (speaker, text)
        run.value = packet.event_data[VALUE]
        run.latest[speaker] = run.value
        run.transcript.append(f"{self.flow.participants[speaker].name}: {text}")
        await self._tell(TurnEvent(run.cid, 0, run.turn, speaker, text, run.meter.take()))

    def _failed(self, run: _Run, problem: BaseException) -> EndedError:
        """The end a failed turn makes: its conversation fails, or the run stops."""
        if isinstance(problem, TurnFailedError):
            run.meter.spent += problem.cost_usd
            return EndedError(problem.reason, "failure")
        raise problem

    async def _now(self, client: HubClient, run: _Run) -> Now:
        """What the turn about to be taken sees, from the channel as the hub holds it."""
        wal = await client.read_wal(run.channel)
        said = [e for e in wal if e.event_type == EV_PACKET]
        if said == []:
            return Now({**run.base, "context": run.context}, run.message)
        speaker = run.pids[said[-1].sender_id]
        names = self._names(run, said[-1])
        return Now(names, f"{self.flow.participants[speaker].name}: {turn_text(said[-1])}")

    def _names(self, run: _Run, packet: Envelope) -> Names:
        """The names a template renders with once ``packet``'s turn is taken (native's)."""
        last: JsonObject = {"text": turn_text(packet), "speaker": run.pids[packet.sender_id]}
        return {**run.base, "context": run.context, "last": last}

    async def _result(self, run: _Run) -> JsonValue:
        spec = run.conv.result
        if spec.source == "participant":
            return run.latest.get(cast("str", spec.participant), "")
        if spec.source == "last":
            return run.value
        return await self._summary(run, Summary() if spec.summary is None else spec.summary)

    async def _summary(self, run: _Run, summary: Summary) -> str:
        """The conversation's result, written by a model from its transcript, as natively.

        It is asked of an AG2 agent of its own, on the conversation's model, its
        prompt rendered on the names the conversation ended with.
        """
        names: JsonObject = {**run.base, "context": run.context}
        if run.last is not None:
            names["last"] = {"text": run.last[1], "speaker": run.last[0]}
        prompt = DEFAULT_SUMMARY_PROMPT if summary.prompt is None else summary.prompt
        completer, params = completer_for(self.flow, summary.model, self.system, self.resolve)
        config = CompleterConfig(completer, params, run.meter)
        writer = Agent(SUMMARY, as_text(render(prompt, names)), config=config)
        reply = await writer.ask("\n\n".join(run.transcript))
        body = reply.body
        return "" if body is None or body == EMPTY else body

    async def _tell(self, event: Event) -> None:
        if not isinstance(event, DoneEvent):
            self.spent += event.cost_usd
        if self.listener is not None:
            await self.listener(event)


async def _ignored(_envelope: Envelope) -> None:
    """The start's handler: it takes no turn after the first."""


def _bookkeeping(client: "AgentClient") -> Callable[[Envelope], Awaitable[None]]:
    """A participant's handler: the channel's own events as AG2 takes them, no turns."""

    async def handle(envelope: Envelope) -> None:
        if envelope.event_type.startswith(CHANNEL_EVENTS):
            await default_handler(envelope, client)

    return handle


def _context(state: WorkflowState) -> JsonObject:
    return dict(state.context_vars)


__all__ = ["START", "Ag2Engine"]
