# SPDX-License-Identifier: Apache-2.0
"""A run on AG2: the flow's conversation as an ``ag2.network`` workflow, in memory.

Each run opens a hub of its own (a `MemoryKnowledgeStore`, a `LocalLink`: nothing
leaves the process) and registers an AG2 agent per participant, whose model is
one of wactorz's or a person (`waldiez.engine.ag2.models`). The run's start is
an agent too, the channel's creator: it opens the workflow with the routing as
AG2's graph (`waldiez.engine.ag2.graph`) and posts the opening message. AG2 then
passes the turns; the engine only follows them, as the hub reports each
envelope it accepted, and says them as the native engine does
(`waldiez.engine.events`), with the same ends (`EndedError`) and the same output.

The routing is AG2's to apply, so a run here takes the same route as on the
native engine: the same speakers in order, the same end and result. What each
turn is shown is AG2's own (its view of the channel), not the native engine's
history rule. A turn that fails (`TurnFailedError`: a person who did not answer)
fails its conversation; any other error in a turn stops the run, raised from
`Ag2Engine.run` as the native engine raises it.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from ag2 import Agent
from ag2.knowledge import MemoryKnowledgeStore
from ag2.network import (
    WORKFLOW_TYPE,
    Hub,
    HubClient,
    LocalLink,
    WorkflowAdapter,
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
from waldiez.engine.native.runtime import completer_for
from waldiez.engine.native.support import UnsupportedTurnError
from waldiez.engine.runtime import TurnFailedError
from waldiez.flow.model import Conversation, Flow, HumanParticipant, JsonObject, LlmParticipant
from waldiez.flow.templates import Names, as_text, render, render_object

from .graph import ended, graph, turn_text
from .models import CompleterConfig, Meter, Now, PersonConfig

if TYPE_CHECKING:
    from ag2.network.client import AgentClient

# AG2 logs a turn that failed with its traceback; the run says it as the conversation's end.
logging.getLogger("ag2").addHandler(logging.NullHandler())

#: The name of the agent that opens the channel and says the opening message.
START = "start"
#: What a channel's own events are named (an invite, which a participant acks).
CHANNEL_EVENTS = "ag2.channel."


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
    #: Each speaker's latest text, for a ``participant`` result.
    latest: dict[str, str] = field(default_factory=dict[str, str])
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
        hub.register_adapter(WorkflowAdapter())
        feed = _Feed()
        hub.register_listener(feed)
        client = await HubClient(LocalLink(hub), hub=hub).open()
        run = _Run(cid, conv, base, message, {}, Meter())
        try:
            start = await client.register(Agent(START), attach_plugin=False)
            start.on_envelope(_ignored)  # it opens and speaks first, then only listens
            ids = {pid: await self._register(client, run, pid) for pid in conv.participants}
            run.pids = {aid: pid for pid, aid in ids.items()}
            routing = graph(conv, start.agent_id, ids)
            knobs: dict[str, JsonValue] = {
                "graph": cast("dict[str, JsonValue]", routing.to_dict()),
                "context_vars": dict(conv.context),
            }
            channel = await start.open(type=WORKFLOW_TYPE, target=list(ids.values()), knobs=knobs)
            run.channel = channel.channel_id
            _ = await channel.send(message)
            end, state = await self._follow(run, feed, channel.metadata)
            result = self._result(run)
            event = EndEvent(cid, 0, end.reason, end.outcome, result, dict(state), run.meter.take())
            await self._tell(event)
            return result, end
        finally:
            for task in run.given:
                _ = task.cancel()
            _ = await asyncio.gather(*run.given, return_exceptions=True)
            await client.close()
            await hub.close()

    async def _register(self, client: HubClient, run: _Run, pid: str) -> str:
        """The agent of participant ``pid``, registered; its id."""
        part = self.flow.participants[pid]
        if isinstance(part, HumanParticipant):
            if self.operator is None:
                raise UnsupportedTurnError.no_operator()
            config = PersonConfig(part, self.operator, lambda: self._now(client, run))
            agent = Agent(part.name, config=config)
        else:
            llm = cast("LlmParticipant", part)  # the others are refused
            completer, params = completer_for(self.flow, llm.model, self.system, self.resolve)
            prompt = llm.prompt if isinstance(llm.prompt, str) else "\n".join(llm.prompt)

            async def system() -> str:
                now = await self._now(client, run)
                return as_text(render(prompt, now.names))

            agent = Agent(part.name, system, config=CompleterConfig(completer, params, run.meter))
        registered = await client.register(agent, attach_plugin=False)
        registered.on_envelope(_bookkeeping(registered))  # its turns are given (`_give`)
        run.clients[registered.agent_id] = registered
        return registered.agent_id

    async def _follow(
        self, run: _Run, feed: _Feed, metadata: ChannelMetadata
    ) -> tuple[EndedError, JsonObject]:
        """Say each turn as AG2 passes it, to the conversation's end; and its context then."""
        adapter = WorkflowAdapter()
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
        run.latest[speaker] = text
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
        names: JsonObject = {**run.base, "context": dict(run.conv.context)}
        if said == []:
            return Now(names, run.message)
        speaker, text = run.pids[said[-1].sender_id], turn_text(said[-1])
        names["last"] = {"text": text, "speaker": speaker}
        return Now(names, f"{self.flow.participants[speaker].name}: {text}")

    def _result(self, run: _Run) -> JsonValue:
        spec = run.conv.result
        if spec.source == "participant":
            return run.latest.get(cast("str", spec.participant), "")
        return "" if run.last is None else run.last[1]  # a summary is refused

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
