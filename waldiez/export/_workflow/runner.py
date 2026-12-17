# SPDX-License-Identifier: Apache-2.0
"""A run of a flow: each conversation an AG2 workflow on a hub of its own, in memory.

AG2 passes the turns, each a packet its workflow folds (`workflow.adapter`); the
runner follows them as the hub reports them, and gives each agent its turn. A
`Speaker`'s is AG2's own (``default_handler``); a `Person` is asked and a `Step`'s
function called here. A sub-conversation is run, and a pick made, when the agent
standing for it is next.

What happens is told as events, JSON objects: ``turn``, ``end`` (of a
conversation) and one ``done``.
"""

import asyncio
import inspect
import logging
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from ag2 import Agent
from ag2.knowledge import MemoryKnowledgeStore
from ag2.middleware import Middleware
from ag2.network import WORKFLOW_TYPE, Hub, HubClient, LocalLink, WorkflowState
from ag2.network.channel import ChannelMetadata
from ag2.network.client.handlers import default_handler
from ag2.network.envelope import EV_PACKET, EV_TEXT, Envelope
from ag2.network.hub.listener import BaseHubListener
from ag2.network.transitions import TransitionTarget
from pydantic import ConfigDict, JsonValue, validate_call
from pydantic_core import to_jsonable_python
from typing_extensions import override

from .adapter import Adapter, Plan, ending, going_to
from .graph import VALUE, Call, End, Ids, Pick, Setting, target, turn_text
from .parts import (
    TURN,
    Conversation,
    Flow,
    InTurn,
    JsonObject,
    Participant,
    Person,
    Speaker,
    Step,
    Summary,
    Turn,
    TurnFailedError,
)
from .picks import Ask, Picking, Question, answer, picked
from .templates import Names, as_text, render, render_object

if TYPE_CHECKING:
    from ag2.agent import AgentReply
    from ag2.network.client import AgentClient

# AG2 logs a turn that failed with its traceback; the run says why it ended.
logging.getLogger("ag2").addHandler(logging.NullHandler())

#: Told each event as it happens.
Listen = Callable[[JsonObject], Awaitable[None]]

HAND_OFF_TO = "Hand off to {}"
FINISH = "Finish"


class _Feed(BaseHubListener):
    """What the hub reports of the channel: each envelope, a turn that failed, its close."""

    def __init__(self) -> None:
        super().__init__()
        self.items: asyncio.Queue[Envelope | End | BaseException] = asyncio.Queue()

    @override
    async def on_envelope_posted(self, envelope: Envelope, metadata: ChannelMetadata) -> None:
        await self.items.put(envelope)

    @override
    async def on_channel_event(
        self, channel_id: str, kind: str, payload: dict[str, object]
    ) -> None:
        if kind == "closed":
            await self.items.put(End.read(str(payload["reason"])))

    @override
    async def on_turn_failed(
        self, channel_id: str, agent_id: str, envelope_id: str, exc: BaseException
    ) -> None:
        await self.items.put(exc)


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
class _Talk:
    """One conversation as it goes."""

    cid: str
    conversation: Conversation
    depth: int
    plan: Plan
    context: JsonObject
    #: The messages so far: who said it ("" for the opening), and what.
    said: list[tuple[str, str]]
    turn: int = 0
    #: The last turn, as templates see it, and its value; each participant's latest value.
    last: JsonObject | None = None
    value: JsonValue = ""
    latest: dict[str, JsonValue] = field(default_factory=dict[str, JsonValue])
    #: The sub-conversation running now; what the last one's ``then`` calls next.
    inner: "_Talk | None" = None
    calling: TransitionTarget | None = None
    channel: str = ""
    clients: "dict[str, AgentClient]" = field(default_factory=dict[str, "AgentClient"])
    #: The agents' turns, until they are taken.
    given: set[asyncio.Task[None]] = field(default_factory=set[asyncio.Task[None]])

    def names(self) -> Names:
        """What a template sees now."""
        names: JsonObject = {**self.plan.base, "context": self.context}
        return names if self.last is None else {**names, "last": self.last}

    def quoted(self, message: tuple[str, str]) -> str:
        """A message as a person reads it."""
        who, text = message
        return text if who == "" else f"{who}: {text}"


@dataclass
class Runner:
    """Runs ``flow``, telling ``listen`` what happens and asking people with ``ask``."""

    flow: Flow
    listen: Listen
    ask: Ask
    rng: random.Random = field(default_factory=random.Random)
    #: The turns taken, in all the run's conversations.
    turns: int = 0

    async def run(self, given: JsonObject) -> JsonObject:
        """One run on the input ``given``: its ``done`` event, with the ``output``."""
        results: JsonObject = {}
        previous: JsonValue = None
        cid, end = "", End("no_route")
        for cid in self.flow.sequence:
            base: JsonObject = {"input": given, "results": dict(results)}
            base["previous"] = {"result": previous}
            result, end = await self._converse(cid, base)
            if end.outcome == "failure":
                break
            results[cid] = previous = result
        if end.outcome == "failure":
            error: JsonObject = {"conversation": cid, "reason": end.reason}
            output: JsonObject = {"error": error}
        else:
            names: JsonObject = {"input": given, "results": results, "result": previous}
            names["previous"] = {"result": previous}
            output = render_object(self.flow.output, names)
        done: JsonObject = {
            "event": "done",
            "outcome": end.outcome,
            "conversation": cid,
            "reason": end.reason,
            "output": output,
        }
        await self.listen(done)
        return done

    # ── one conversation ──────────────────────────────────────────────────────

    async def _converse(
        self, cid: str, base: JsonObject, message: str | None = None, within: _Talk | None = None
    ) -> tuple[JsonValue, End]:
        """Conversation ``cid`` to its end: its result, and how it ended."""
        conv = self.flow.conversations[cid]
        about = {pid: _about(part) for pid, part in conv.participants.items()}
        depth = 0 if within is None else within.depth + 1
        talk = _Talk(cid, conv, depth, Plan(conv, base, about), dict(conv.context), [])
        opening = as_text(render(conv.message, talk.names())) if message is None else message
        talk.said.append(("", opening))
        if within is not None:
            within.inner = talk
        deadline = asyncio.timeout(conv.timeout_s)
        try:
            async with deadline:
                end = await self._on_channel(talk)
        except TurnFailedError as failed:
            end = End(str(failed), "failure")
        except TimeoutError:
            if not deadline.expired():  # not this conversation's own
                raise
            end = End("timeout")
        if within is not None:
            within.inner = None
        return await self._end(talk, end)

    async def _end(self, talk: _Talk, end: End) -> tuple[JsonValue, End]:
        """Tell how ``talk`` ended, after the sub-conversation its deadline cut off, if any."""
        if talk.inner is not None:
            _ = await self._end(talk.inner, end)
        result: JsonValue = ""
        deadline = asyncio.timeout(talk.conversation.timeout_s)
        try:
            async with deadline:
                result = await self._result(talk)
        except TimeoutError:
            if not deadline.expired():
                raise
            end = End("the summary took longer than timeout_s", "failure")
        event: JsonObject = {
            "event": "end",
            "conversation": talk.cid,
            "depth": talk.depth,
            "reason": end.reason,
            "outcome": end.outcome,
            "result": result,
            "context": dict(talk.context),
        }
        await self.listen(event)
        return result, end

    async def _result(self, talk: _Talk) -> JsonValue:
        wanted = talk.conversation.result
        if wanted is None:
            return talk.value
        if isinstance(wanted, Summary):
            prompt = as_text(render(wanted.prompt, talk.names()))
            writer = Agent("summary", prompt, config=wanted.config)
            written = (await writer.ask(_transcript(talk))).body
            return "" if written is None else written
        return talk.latest.get(wanted, "")

    async def _on_channel(self, talk: _Talk) -> End:
        """The conversation on a hub and a channel of its own."""
        conv, plan = talk.conversation, talk.plan
        hub = await Hub.open(MemoryKnowledgeStore(), expectation_sweep_interval=0)
        adapter = Adapter(plan)
        hub.register_adapter(adapter)
        feed = _Feed()
        hub.register_listener(feed)
        client = await HubClient(LocalLink(hub), hub=hub).open()
        try:
            start = await self._join(client, talk, Agent("start"))
            for pid, part in conv.participants.items():
                agent = _Seat(part.agent) if isinstance(part, Speaker) else Agent(part.name)
                plan.ids[pid] = await self._join(client, talk, agent)
                plan.participants[plan.ids[pid]] = pid
            calls = {
                cid: await self._join(client, talk, Agent(self._name(cid))) for cid in conv.calls
            }
            if conv.picks:
                plan.picker = await self._join(client, talk, Agent("picker"))
            plan.stand_ins = {*calls.values(), plan.picker} - {""}
            graph = conv.graph(Ids(start, plan.ids, calls, plan.picker))
            channel = await talk.clients[start].open(
                type=WORKFLOW_TYPE,
                target=[*plan.ids.values(), *plan.stand_ins],
                knobs={"graph": graph.to_dict(), "context_vars": dict(conv.context)},
            )
            talk.channel = channel.channel_id
            _ = await channel.send(talk.said[0][1])
            state = adapter.initial_state(channel.metadata)
            return await self._follow(talk, feed, adapter, state, cast("int", graph.max_turns))
        finally:
            for task in talk.given:
                _ = task.cancel()
            _ = await asyncio.gather(*talk.given, return_exceptions=True)
            await client.close()
            await hub.close()

    def _name(self, cid: str) -> str:
        name = self.flow.conversations[cid].name
        return cid if name is None else name

    async def _join(self, client: HubClient, talk: _Talk, agent: Agent) -> str:
        """``agent`` on the conversation's hub: its id. It takes a turn only when given one."""
        joined = await client.register(agent, attach_plugin=False)

        async def handle(envelope: Envelope) -> None:
            if envelope.event_type.startswith("ag2.channel."):  # an invite, which AG2 answers
                await default_handler(envelope, joined)

        joined.on_envelope(handle)
        talk.clients[joined.agent_id] = joined
        return joined.agent_id

    # ── its turns ─────────────────────────────────────────────────────────────

    async def _follow(
        self, talk: _Talk, feed: _Feed, adapter: Adapter, state: WorkflowState, cap: int
    ) -> End:
        """Each turn told as AG2 accepts it, and the next given, to the conversation's end."""
        while True:
            item = await feed.items.get()
            if isinstance(item, End):
                return item
            if isinstance(item, BaseException):
                raise item
            if item.event_type not in {EV_TEXT, EV_PACKET}:
                continue
            state = adapter.fold(item, state)
            talk.context = dict(state.context_vars)
            if item.event_type == EV_PACKET:
                await self._taken(talk, item)
            following = state.expected_next_speaker
            if following in talk.plan.stand_ins:
                await self._stand_in(talk, adapter, item, state)
            elif following is None or state.turn_count >= cap:
                continue  # AG2 closes the channel
            elif self.flow.max_turns is not None and self.turns >= self.flow.max_turns:
                return End("max_run_turns", "failure")
            else:
                await self._give(talk, adapter, following, item)

    async def _taken(self, talk: _Talk, packet: Envelope) -> None:
        """A packet accepted: a participant's turn, or a sub-conversation's result."""
        text = turn_text(packet)
        pid = talk.plan.participants.get(packet.sender_id)
        if pid is None:
            if packet.sender_id != talk.plan.picker:
                talk.said.append((talk.clients[packet.sender_id].agent.name, text))
            return
        self.turns += 1
        talk.turn += 1
        talk.last = {"text": text, "speaker": pid}
        talk.value = talk.latest[pid] = packet.event_data[VALUE]
        talk.said.append((talk.conversation.participants[pid].name, text))
        event: JsonObject = {
            "event": "turn",
            "conversation": talk.cid,
            "depth": talk.depth,
            "turn": talk.turn,
            "speaker": pid,
            "text": text,
        }
        await self.listen(event)

    async def _give(self, talk: _Talk, adapter: Adapter, aid: str, trigger: Envelope) -> None:
        """Agent ``aid``'s turn, on the envelope that made it the next.

        Left to itself an AG2 agent answers any envelope that reaches it once it is
        expected, a late one too, and never its own: it could speak twice, or wait
        for ever to speak again. So each turn is given once, here.
        """
        part = talk.conversation.participants[talk.plan.participants[aid]]
        if isinstance(part, Speaker):
            token = TURN.set(Turn(talk.names()))
            task = asyncio.create_task(default_handler(trigger, talk.clients[aid]))
            TURN.reset(token)
            talk.given.add(task)
            task.add_done_callback(talk.given.discard)
            return
        if isinstance(part, Step):
            value = await call(part, talk.names())
            packet = adapter.packet(
                talk.channel, aid, value, writes=part.writes, called=[part.tool]
            )
        else:
            text, routing = await self._person(talk, part, aid)
            packet = adapter.packet(talk.channel, aid, text, writes=part.writes, routing=routing)
        _ = await talk.clients[aid].send_envelope(packet)

    async def _person(self, talk: _Talk, part: Person, aid: str) -> tuple[str, JsonObject | None]:
        """What a person said, and where they sent the turn, if they did."""
        plan = talk.plan
        people = talk.conversation.participants
        ends = {
            HAND_OFF_TO.format(people[p].name): going_to(plan.ids[p])
            for p in plan.to(plan.participants[aid])
        }
        if part.finish:
            ends[FINISH] = ending(End("finish"))
        text = (
            f"Your turn as {part.name}."
            if part.prompt is None
            else as_text(render(part.prompt, talk.names()))
        )
        options = (*part.options, *ends)
        question = Question(text, options, talk.quoted(talk.said[-1]), part.timeout_s)
        said = await answer(self.ask, part, question)
        if said in ends and said not in part.options:
            return "", ends[said]
        return said, None

    # ── sub-conversations and picks ───────────────────────────────────────────

    async def _stand_in(
        self, talk: _Talk, adapter: Adapter, item: Envelope, state: WorkflowState
    ) -> None:
        """The turn of an agent that stands for a sub-conversation, or for a pick."""
        called = talk.plan.taken[item.envelope_id] if talk.calling is None else talk.calling
        talk.calling = None
        if isinstance(called, Setting):
            called = target(called.then)
        if isinstance(called, Pick):
            packet = adapter.packet(
                talk.channel, called.agent, "", routing=await self._pick(talk, called)
            )
        else:
            called = cast("Call", called)
            opening = (
                None if called.message is None else as_text(render(called.message, talk.names()))
            )
            result, end = await self._converse(called.conversation, talk.plan.base, opening, talk)
            if end.outcome == "failure":
                routing = ending(End(f"{called.conversation}: {end.reason}", "failure"))
            else:
                routing = self._after(talk, called, item, state)
            packet = adapter.packet(
                talk.channel, called.agent, result, writes=called.writes, routing=routing
            )
        _ = await talk.clients[called.agent].send_envelope(packet)

    def _after(self, talk: _Talk, called: Call, item: Envelope, state: WorkflowState) -> JsonObject:
        """Where a sub-conversation's turn goes: as if who called it had just spoken."""
        if called.then is None:
            return going_to(cast("str", state.last_speaker_id))
        then = target(called.then)
        decision = then.resolve(state, item)
        if decision.next_speaker is None:
            return ending(End.read(decision.close_reason))
        if decision.next_speaker in talk.plan.stand_ins:
            talk.calling = then
        return going_to(decision.next_speaker)

    async def _pick(self, talk: _Talk, pick: Pick) -> JsonObject:
        """Where a pick goes: to who was picked, if they are a candidate."""
        if pick.by is None:
            who = self.rng.choice(pick.among)
        else:
            picking = Picking(
                pick,
                self.flow.pickers[pick.by],
                talk.conversation.participants,
                talk.names(),
                _transcript(talk),
                talk.quoted(talk.said[-1]),
            )
            who = await picked(picking, self.ask, call)
        if who not in pick.among:
            return ending(End(f"the choice picked {who!r}, not one of {pick.among}", "failure"))
        return going_to(talk.plan.ids[who])


def _about(part: Participant) -> str:
    """A participant as one handing off reads of them."""
    return part.name if part.description is None else part.description


def _transcript(talk: _Talk) -> str:
    """The whole conversation, as someone outside it reads it."""
    return "\n\n".join(talk.quoted(message) for message in talk.said)


async def call(step: Step, names: Names) -> JsonValue:
    """What ``step``'s function returns for its arguments, held to its signature, as JSON."""
    function = validate_call(config=ConfigDict(arbitrary_types_allowed=True))(step.function)
    arguments = render_object(step.args, names)
    if inspect.iscoroutinefunction(step.function):
        result = function(**arguments)
    else:
        result = await asyncio.to_thread(function, **arguments)
    if inspect.isawaitable(result):
        result = cast("object", await result)
    return cast("JsonValue", to_jsonable_python(result))


__all__ = ["Runner", "call"]
