# SPDX-License-Identifier: Apache-2.0
"""A flow on AG2: each conversation an AG2 workflow on a hub of its own, in memory.

AG2 passes the turns, each a packet its workflow folds (`workflow.adapter`); a
conversation's `_Channel` follows them as the hub reports them, and gives each agent its
turn. A `Speaker`'s is AG2's own (``default_handler``); a `Person` is asked and a
`Step`'s function called here. A sub-conversation is run, and a pick made, when the agent
standing for it is next.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from ag2 import Agent
from ag2.config import ModelConfig
from ag2.knowledge import MemoryKnowledgeStore
from ag2.middleware import Middleware
from ag2.network import WORKFLOW_TYPE, Hub, HubClient, LocalLink, WorkflowState
from ag2.network.channel import ChannelMetadata
from ag2.network.client.handlers import default_handler
from ag2.network.envelope import EV_PACKET, EV_TEXT, Envelope
from ag2.network.hub.listener import BaseHubListener
from ag2.network.rule import InboxBlock, LimitsBlock, Rule
from ag2.network.transitions import TransitionGraph, TransitionTarget
from typing_extensions import override

from waldiez.export._workflow import parts, runs
from waldiez.export._workflow.ag2.adapter import Adapter, Plan, ending, going_to
from waldiez.export._workflow.ag2.graph import (
    VALUE,
    Call,
    Ids,
    Pick,
    Setting,
    read_end,
    target,
    turn_text,
)
from waldiez.export._workflow.ag2.speaking import TURN, InTurn, Speaker, Turn
from waldiez.export._workflow.parts import End, JsonObject, Outcome, Participant, Person, Worker
from waldiez.export._workflow.runs import Run, Said, Talk
from waldiez.export._workflow.templates import as_text, render

if TYPE_CHECKING:
    from ag2.agent import AgentReply
    from ag2.network.client import AgentClient

# AG2 logs a turn that failed with its traceback; the run says why it ended.
logging.getLogger("ag2").addHandler(logging.NullHandler())


@dataclass(frozen=True, kw_only=True)
class Conversation(parts.Conversation[ModelConfig]):
    """Participants taking turns on an AG2 ``TransitionGraph``, until something ends it."""

    #: Who speaks when, by the agents' ids.
    graph: Callable[[Ids], TransitionGraph]
    #: The conversations its graph calls (``ids.calls``), and whether it picks (``ids.picker``).
    calls: tuple[str, ...] = ()
    picks: bool = False


@dataclass(frozen=True)
class Flow(runs.Flow[ModelConfig]):
    """Conversations run one after the other, each seeing what those before it gave."""

    conversations: Mapping[str, Conversation]
    #: Who makes its picks: participants, and models.
    pickers: Mapping[str, Participant | ModelConfig] = field(
        default_factory=dict[str, Participant | ModelConfig]
    )

    @override
    async def take_turns(self, run: Run[ModelConfig], talk: Talk[ModelConfig]) -> End:
        """The conversation on a hub and a channel of its own."""
        conv = self.conversations[talk.cid]
        return await _Channel(
            self, run, talk, conv, Plan(conv.participants, talk.base, talk.voices)
        ).go()

    @override
    async def complete(self, model: ModelConfig, prompt: str, text: str) -> str:
        """What ``model`` says to ``text``, told ``prompt``."""
        said = (await Agent("writer", prompt, config=model).ask(text)).body
        return "" if said is None else said


def _cancellations() -> int:
    """How many cancellations this task was sent and has not dealt with."""
    return cast("asyncio.Task[object]", asyncio.current_task()).cancelling()


class _Feed(BaseHubListener):
    """What the hub reports of the channel: each envelope, a turn that failed, its close."""

    def __init__(self, max_turns_outcome: Outcome) -> None:
        super().__init__()
        self.max_turns_outcome: Outcome = max_turns_outcome
        self.items: asyncio.Queue[Envelope | End | BaseException] = asyncio.Queue()
        #: How many it was ever given.
        self.count: int = 0
        self._cancelled: int = _cancellations()

    def put(self, item: Envelope | End | BaseException) -> None:
        self.count += 1
        self.items.put_nowait(item)

    async def next(self) -> Envelope | End | BaseException:
        """The next of them, or the cancellation this task was sent and AG2 lost.

        AG2 opens a channel with ``asyncio.wait_for``, which on Python 3.11 drops a
        cancellation that comes with what it waits for: the conversation's deadline,
        sent once, would never end it.
        """
        if _cancellations() > self._cancelled:
            raise asyncio.CancelledError
        return await self.items.get()

    @override
    async def on_envelope_posted(self, envelope: Envelope, metadata: ChannelMetadata) -> None:
        self.put(envelope)

    @override
    async def on_channel_event(
        self, channel_id: str, kind: str, payload: dict[str, object]
    ) -> None:
        if kind == "closed":
            self.put(read_end(str(payload["reason"]), self.max_turns_outcome))

    @override
    async def on_turn_failed(
        self, channel_id: str, agent_id: str, envelope_id: str, exc: BaseException
    ) -> None:
        self.put(exc)


class _Seat(Agent):
    """An agent's place in a conversation: its turns are the agent's own, as a run takes them."""

    def __init__(self, agent: Agent) -> None:
        super().__init__(agent.name)
        self._taking: Agent = agent

    @override
    async def ask(self, *msg: object, **settings: object) -> "AgentReply":  # pyrefly: ignore[bad-override]  # it takes whatever the agent's does
        """The agent's answer (`InTurn`), its schema held to there rather than by its model."""
        ask = cast("Callable[..., Awaitable[AgentReply]]", self._taking.ask)
        within = Middleware(InTurn, agent=self._taking)
        return await ask(*msg, **settings, middleware=[within], response_schema=None)


@dataclass
class _Channel:
    """One conversation, on AG2's network."""

    flow: Flow
    run: Run[ModelConfig]
    talk: Talk[ModelConfig]
    conversation: Conversation
    plan: Plan
    #: What the last sub-conversation's ``then`` calls next.
    calling: TransitionTarget | None = None
    channel: str = ""
    clients: "dict[str, AgentClient]" = field(default_factory=dict[str, "AgentClient"])
    #: The agents' turns, until they are taken.
    given: set[asyncio.Task[None]] = field(default_factory=set[asyncio.Task[None]])

    async def go(self) -> End:
        """Its turns, until AG2 closes the channel."""
        conv, plan = self.conversation, self.plan
        hub = await Hub.open(MemoryKnowledgeStore(), expectation_sweep_interval=0)
        adapter = Adapter(plan)
        hub.register_adapter(adapter)
        feed = _Feed(conv.max_turns_outcome)
        hub.register_listener(feed)
        client = await HubClient(LocalLink(hub), hub=hub).open()
        try:
            start = await self._join(client, Agent("start"))
            for pid, part in conv.participants.items():
                agent = _Seat(part.agent) if isinstance(part, Speaker) else Agent(part.known_as)
                plan.ids[pid] = await self._join(client, agent)
                plan.participants[plan.ids[pid]] = pid
            calls = {cid: await self._join(client, Agent(self._name(cid))) for cid in conv.calls}
            if conv.picks:
                plan.picker = await self._join(client, Agent("picker"))
            plan.stand_ins = {*calls.values(), plan.picker} - {""}
            graph = conv.graph(Ids(start, plan.ids, calls, plan.picker))
            channel = await self.clients[start].open(
                type=WORKFLOW_TYPE,
                target=[*plan.ids.values(), *plan.stand_ins],
                knobs={"graph": graph.to_dict(), "context_vars": dict(conv.context)},
                ttl=0,  # AG2 would close it after two hours, whoever it waits on
            )
            self.channel = channel.channel_id
            _ = await channel.send(self.talk.said[0].text)
            state = adapter.initial_state(channel.metadata)
            return await self._follow(feed, adapter, state, cast("int", graph.max_turns))
        finally:
            for task in self.given:
                _ = task.cancel()
            _ = await asyncio.gather(*self.given, return_exceptions=True)
            await client.close()
            await hub.close()

    def _name(self, cid: str) -> str:
        name = self.flow.conversations[cid].name
        return cid if name is None else name

    async def _join(self, client: HubClient, agent: Agent) -> str:
        """``agent`` on the conversation's hub: its id. It takes a turn only when given one.

        The hub takes each name once, and a flow's may repeat: another of a name is
        registered under one of its own, and still read by its name.
        """
        called = agent.name
        while agent.name in {each.agent.name for each in self.clients.values()}:
            agent.name += "_"
        no_cap = Rule(limits=LimitsBlock(inbox=InboxBlock(max_pending=0)))  # max_turns is the cap
        joined = await client.register(agent, rule=no_cap, attach_plugin=False)
        self.plan.called[joined.agent_id] = called

        async def handle(envelope: Envelope) -> None:
            if envelope.event_type.startswith("ag2.channel."):  # an invite, which AG2 answers
                await default_handler(envelope, joined)

        joined.on_envelope(handle)
        self.clients[joined.agent_id] = joined
        return joined.agent_id

    # ── its turns ─────────────────────────────────────────────────────────────

    async def _follow(self, feed: _Feed, adapter: Adapter, state: WorkflowState, cap: int) -> End:
        """Each turn told as AG2 accepts it, and the next given, to the conversation's end."""
        while True:
            item = await feed.next()
            if isinstance(item, End):
                return item
            if isinstance(item, BaseException):
                raise item
            if item.event_type not in {EV_TEXT, EV_PACKET}:
                continue
            state = adapter.fold(item, state)
            self.talk.context = dict(state.context_vars)
            if item.event_type == EV_PACKET:
                await self._taken(item)
            following = state.expected_next_speaker
            if following in self.plan.stand_ins:
                await self._stand_in(adapter, item, state)
            elif following is None or state.turn_count >= cap:
                continue  # AG2 closes the channel
            elif self.run.used_up:
                return End("max_run_turns", "failure")
            else:
                await self._give(adapter, feed, following, item)

    async def _taken(self, packet: Envelope) -> None:
        """A packet accepted: a participant's turn, or a sub-conversation's result."""
        pid = self.plan.participants.get(packet.sender_id)
        if pid is not None:
            await self.run.taken(self.talk, pid, packet.event_data[VALUE])
        elif packet.sender_id != self.plan.picker:
            name = self.plan.called[packet.sender_id]
            self.talk.said.append(Said(turn_text(packet), name))

    async def _give(self, adapter: Adapter, feed: _Feed, aid: str, trigger: Envelope) -> None:
        """Agent ``aid``'s turn, on the envelope that made it the next.

        Left to itself an AG2 agent answers any envelope that reaches it once it is
        expected, a late one too, and never its own: it could speak twice, or wait
        for ever to speak again. So each turn is given once, here.
        """
        part = self.conversation.participants[self.plan.participants[aid]]
        if isinstance(part, Speaker):
            to = self.plan.to(self.plan.participants[aid])
            token = TURN.set(Turn(self.talk.names(), (*to,), finish=part.finish))
            task = asyncio.create_task(default_handler(trigger, self.clients[aid]))
            TURN.reset(token)
            self.given.add(task)
            told = feed.count

            def over(task: asyncio.Task[None]) -> None:
                self.given.discard(task)
                if feed.count == told:  # cancelled from within: nothing more would come of it
                    feed.put(RuntimeError(f"{part.known_as}'s turn was cut off"))

            task.add_done_callback(over)
            return
        if isinstance(part, Worker):
            value = await part.work(self.talk.names(), self.talk.said[-1].text)
            packet = adapter.packet(
                self.channel, aid, value, writes=part.writes, called=[*part.tools]
            )
        else:
            person = cast("Person", part)
            answer = await self.run.person(
                self.talk, person, self.plan.to(self.plan.participants[aid])
            )
            routing = ending(End("finish")) if answer.finish else None
            if answer.to is not None:
                routing = going_to(self.plan.ids[answer.to])
            packet = adapter.packet(
                self.channel, aid, answer.text, writes=person.writes, routing=routing
            )
        _ = await self.clients[aid].send_envelope(packet)

    # ── sub-conversations and picks ───────────────────────────────────────────

    async def _stand_in(self, adapter: Adapter, item: Envelope, state: WorkflowState) -> None:
        """The turn of an agent that stands for a sub-conversation, or for a pick."""
        called = self.plan.taken[item.envelope_id] if self.calling is None else self.calling
        self.calling = None
        if isinstance(called, Setting):
            called = target(called.then)
        if isinstance(called, Pick):
            by = None if called.by is None else self.flow.pickers[called.by]
            who = await self.run.pick(self.talk, called.among, by, called.prompt)
            packet = adapter.packet(
                self.channel, called.agent, "", routing=going_to(self.plan.ids[who])
            )
        else:
            called = cast("Call", called)
            opening = (
                None
                if called.message is None
                else as_text(render(called.message, self.talk.names()))
            )
            result, end = await self.run.converse(
                called.conversation, self.talk.base, opening, self.talk
            )
            if end.outcome == "failure":
                routing = ending(End(f"{called.conversation}: {end.reason}", "failure"))
            else:
                routing = self._after(called, item, state)
            packet = adapter.packet(
                self.channel, called.agent, result, writes=called.writes, routing=routing
            )
        _ = await self.clients[called.agent].send_envelope(packet)

    def _after(self, called: Call, item: Envelope, state: WorkflowState) -> JsonObject:
        """Where a sub-conversation's turn goes: as if who called it had just spoken."""
        if called.then is None:
            return going_to(cast("str", state.last_speaker_id))
        then = target(called.then)
        decision = then.resolve(state, item)
        if decision.next_speaker is None:
            return ending(read_end(decision.close_reason))
        if decision.next_speaker in self.plan.stand_ins:
            self.calling = then
        return going_to(decision.next_speaker)


__all__ = ["Conversation", "Flow"]
