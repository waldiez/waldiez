# SPDX-License-Identifier: Apache-2.0
"""A run on AG2: the flow's conversations as ``ag2.network`` workflows, in memory.

Each conversation opens a hub of its own (a `MemoryKnowledgeStore`, a `LocalLink`:
nothing leaves the process) and registers an AG2 agent per participant, whose
model is one of wactorz's or a person (`waldiez.engine.ag2.models`), or a
tool or another wactorz actor (`waldiez.engine.ag2.calls`), with the tools it
is offered: the flow's, and its handoff and finish
(`waldiez.engine.ag2.tools`). The conversation's start is an agent too, the
channel's creator: it opens the workflow with the routing as AG2's graph
(`waldiez.engine.ag2.graph`) and posts the opening message. AG2 then passes the
turns, each a packet that the engine's adapter makes and folds
(`waldiez.engine.ag2.adapter`); the engine follows them, as the hub reports each
envelope it accepted (`waldiez.engine.ag2.channel`), and says them as the native
engine does (`waldiez.engine.events`), with the same ends (`EndedError`) and the
same output.

The run is the flow's sequence (``agent.entry``, then ``agent.then``), each
conversation on the names the ones before it left, as natively; a failure stops
it. A sub-conversation is a channel of its own, which the engine runs when the
agent standing for it in its caller's channel is the next speaker
(`waldiez.engine.ag2.detours`). The deadlines (``timeout_s``) and the run's turn
cap (``agent.max_run_turns``) are the engine's own, as natively: a deadline that
runs out ends its conversation, and any sub-conversation it is running, first.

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
import random
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import cast

from ag2 import Agent
from ag2.knowledge import MemoryKnowledgeStore
from ag2.network import WORKFLOW_TYPE, Hub, HubClient, LocalLink, WorkflowState
from ag2.network.channel import ChannelMetadata
from ag2.network.client.handlers import default_handler
from ag2.network.envelope import EV_PACKET, EV_TEXT, Envelope
from ag2.network.transitions import TransitionRegistry
from pydantic import JsonValue

from waldiez.engine.core import Failure, FlowOutcome
from waldiez.engine.ends import EndedError
from waldiez.engine.events import DoneEvent, EndEvent, Event, Listener, SpeakingEvent, TurnEvent
from waldiez.engine.history import Labels, transcript
from waldiez.engine.native import Asker, Completer, ModelResolver, Operator
from waldiez.engine.native.runtime import (
    DEFAULT_SUMMARY_PROMPT,
    REPLY_AS_JSON,
    completer_for,
    routing_tools,
)
from waldiez.engine.native.support import UnsupportedTurnError
from waldiez.engine.runtime import ChooseRequest, Entry, TurnFailedError
from waldiez.engine.tools import Toolset
from waldiez.flow.model import (
    AgentParticipant,
    ByRandom,
    Choose,
    Conversation,
    Flow,
    FunctionParticipant,
    HumanParticipant,
    JsonObject,
    LlmParticipant,
    Summary,
    ToConversation,
)
from waldiez.flow.templates import Names, TooMuchTextError, as_text, render, render_object

from .adapter import Adapter, Plan
from .calls import ActorConfig, FunctionConfig
from .channel import Closed, Detour, Failed, Feed, Run, TurnLostError, bookkeeping, ignored, no_cap
from .detours import DetourConfig, Detoured, returning
from .graph import CHOOSER, EMPTY, VALUE, Setting, ended, graph, turn_text
from .graph import Detour as GraphDetour
from .models import CompleterConfig, Meter, Now, PersonConfig, Seat
from .picks import PICKER, Picker
from .tools import RoutingTool, flow_tools

# AG2 logs a turn that failed with its traceback; the run says it as the conversation's end.
logging.getLogger("ag2").addHandler(logging.NullHandler())

#: The name of the agent that opens the channel and says the opening message.
START = "start"
#: The name of the agent that writes a summary result.
SUMMARY = "summary"
#: A model's system prompt, as AG2 asks for it at each turn.
SystemPrompt = Callable[[], Awaitable[str]]


@dataclass
class Ag2Engine:
    """Runs a loaded flow's sequence on AG2; what `waldiez.engine.Engine` is natively.

    ``system`` and ``resolve`` give the models (`waldiez.engine.native.completer_for`),
    ``operator`` asks the people, ``asker`` the actors. The flow is one
    `waldiez.engine.engines.unsupported_on` finds nothing in on AG2.
    """

    flow: Flow
    system: Completer | None = None
    resolve: ModelResolver | None = None
    operator: Operator | None = None
    listener: Listener | None = None
    #: The flow's tools by id, open (`waldiez.tools.load.resolve`, `open_tools`).
    tools: Mapping[str, Toolset] = field(default_factory=dict[str, Toolset])
    #: Asks an `agent` participant's actor (``me.ask``); None refuses such turns.
    asker: Asker | None = None
    #: Picks a ``random`` choice's speaker.
    rng: random.Random = field(default_factory=random.Random)
    #: What the run has cost so far: every event's ``cost_usd``.
    spent: float = field(default=0.0, init=False)
    #: The turns the run has taken, in all its conversations (``agent.max_run_turns``).
    turns: int = field(default=0, init=False)

    async def run(self, flow_input: JsonObject) -> FlowOutcome:
        """One run of the flow: ``agent.entry`` then each of ``agent.then``, as natively."""
        results: JsonObject = {}
        previous: JsonValue = None
        cid, end = self.flow.agent.entry, EndedError.no_route()
        outcome: FlowOutcome | None = None
        for cid in self.flow.agent.sequence:
            base: JsonObject = {
                "input": flow_input,
                "results": dict(results),
                "previous": {"result": previous},
            }
            result, end = await self._conversation(cid, base, depth=0)
            if end.outcome == "failure":
                error: JsonObject = {"error": {"conversation": cid, "reason": end.reason}}
                outcome = FlowOutcome(None, results, Failure(cid, end.reason), error)
                break
            results[cid] = previous = result
        if outcome is None:
            names: JsonObject = {
                "input": flow_input,
                "results": results,
                "result": previous,
                "previous": {"result": previous},
            }
            output = render_object(self.flow.agent.output_template, names)
            outcome = FlowOutcome(previous, results, None, output)
        await self._tell(DoneEvent(end.outcome, cid, end.reason, outcome.output, self.spent))
        return outcome

    # ── one conversation ──────────────────────────────────────────────────────

    async def _conversation(
        self,
        cid: str,
        base: JsonObject,
        depth: int,
        message: str | None = None,
        within: Run | None = None,
    ) -> tuple[JsonValue, EndedError]:
        """Run conversation ``cid`` to its end: its result, and how it ended.

        A sub-conversation is ``within`` its caller's run, as its ``inner`` while it
        runs: one its caller's deadline cuts off is ended by the caller (`_end`).
        """
        conv = self.flow.conversations[cid]
        run = Run(cid, conv, depth, base, Meter(), dict(conv.context))
        if message is None:
            message = as_text(render(conv.start.message, run.names()))
        run.history.append(Entry("start", "", message))
        if within is not None:
            within.inner = run
        end = await self._until_ended(run)
        if within is not None:
            within.inner = None
        return await self._end(run, end)

    async def _until_ended(self, run: Run) -> EndedError:
        """How ``run`` ended: its channel's end, or its ``timeout_s`` run out."""
        deadline = asyncio.timeout(run.conv.timeout_s)
        try:
            async with deadline:
                return await self._on_channel(run)
        except TooMuchTextError as problem:
            return EndedError.too_much_text(problem)
        except TimeoutError:
            if not deadline.expired():  # a turn's, not the conversation's own
                raise
        return EndedError.timeout()

    async def _end(self, run: Run, ended: EndedError) -> tuple[JsonValue, EndedError]:
        """Say how ``run`` ended, with its result: the result, and how it ended.

        A sub-conversation still running was cut off by this one's deadline, the
        only end that leaves one open: it ends first, the same way. The result is
        written within a ``timeout_s`` of its own: one that takes longer fails the
        conversation, with no result.
        """
        if run.inner is not None:
            _ = await self._end(run.inner, ended)
            run.inner = None
        deadline = asyncio.timeout(run.conv.timeout_s)
        result: JsonValue = ""
        try:
            async with deadline:
                result = await self._result(run)
        except TimeoutError:
            if not deadline.expired():
                raise
            ended = EndedError.summary_timeout()
        context = dict(run.context)
        event = EndEvent(
            run.cid, run.depth, ended.reason, ended.outcome, result, context, run.meter.take()
        )
        await self._tell(event)
        return result, ended

    async def _on_channel(self, run: Run) -> EndedError:
        """Run ``run``'s conversation on a hub and channel of its own, to its end."""
        conv = run.conv
        hub = await Hub.open(MemoryKnowledgeStore(), expectation_sweep_interval=0)
        labels = self.labels
        voices = frozenset({*labels.participants.values(), *labels.conversations.values()})
        plan = Plan(lambda _state, envelope: self._names(run, envelope), run.called, voices)
        adapter = Adapter(plan)
        hub.register_adapter(adapter)
        feed = Feed()
        hub.register_listener(feed)
        client = await HubClient(LocalLink(hub), hub=hub).open()
        try:
            start = await client.register(Agent(START), rule=no_cap(), attach_plugin=False)
            start.on_envelope(ignored)  # it opens and speaks first, then only listens
            ids = {pid: await self._register(client, run, plan, pid) for pid in conv.participants}
            run.pids = {aid: pid for pid, aid in ids.items()}
            plan.ids = ids
            detours = {key: await self._detour_agent(client, run, key) for key in _calls(conv)}
            plan.detours = set(run.detours)
            plan.chooser = detours.get(CHOOSER, "")
            routing = graph(conv, start.agent_id, ids, detours)
            knobs: dict[str, JsonValue] = {
                "graph": cast("dict[str, JsonValue]", routing.to_dict()),
                "context_vars": dict(conv.context),
            }
            agents = [*ids.values(), *detours.values()]
            channel = await start.open(type=WORKFLOW_TYPE, target=agents, knobs=knobs, ttl=0)
            run.channel = channel.channel_id
            _ = await channel.send(run.history[0].text)
            return await self._follow(run, feed, adapter, channel.metadata, detours)
        finally:
            await run.close()
            await client.close()
            await hub.close()

    async def _register(self, client: HubClient, run: Run, plan: Plan, pid: str) -> str:
        """The agent of participant ``pid``, registered with its tools; its id."""
        part = self.flow.participants[pid]
        seat = self._seat(run, pid)
        routing = routing_tools(self.flow, seat.handoffs, can_finish=seat.can_finish)
        tools = [RoutingTool(spec, seat.handoffs, seat.voice) for spec in routing]
        own: dict[str, str] = {}

        async def seeing() -> Now:
            return self._now(run)

        if isinstance(part, HumanParticipant):
            if self.operator is None:
                raise UnsupportedTurnError.no_operator()
            config = PersonConfig(part, self.operator, seeing, seat)
            agent = Agent(part.name, config=config, tools=tools)
        elif isinstance(part, FunctionParticipant):
            config = FunctionConfig(part, self._toolset(part.tool), seeing)
            agent = Agent(part.name, config=config)
        elif isinstance(part, AgentParticipant):
            agent = Agent(part.name, config=ActorConfig(part, self.asker, seeing))
        else:
            for tid in part.tools:
                toolset = self._toolset(tid)
                own |= {str(spec["name"]): tid for spec in toolset.specs}
                tools += flow_tools(toolset, seat.one_at_a_time)
            completer, params = completer_for(self.flow, part.model, self.system, self.resolve)
            agent = Agent(
                part.name,
                self._system(run, part),
                config=CompleterConfig(completer, params, run.meter, seat),
                tools=tools,
            )
        aid = await self._join(client, run, agent)
        plan.tools[aid] = own
        if part.writes is not None:
            plan.writes[aid] = part.writes
        if seat.schema is not None:
            plan.structured.add(aid)
        return aid

    async def _detour_agent(self, client: HubClient, run: Run, key: str) -> str:
        """The agent that stands for a sub-conversation, or the picks, in ``run``'s channel.

        ``key`` is the sub-conversation's id, or `CHOOSER`; the agent's id is returned.
        """
        config = DetourConfig()
        name = PICKER if key == CHOOSER else self.labels.conversations[key]
        aid = await self._join(client, run, Agent(name, config=config))
        run.detours[aid] = Detour(key, config)
        return aid

    async def _join(self, client: HubClient, run: Run, agent: Agent) -> str:
        """``agent``, registered for ``run``: its turns are given (`_give`); its id.

        The hub takes each name once, and a flow's may repeat: another of a name is
        registered under one of its own, and still read by its name (`Plan.called`).
        """
        called = agent.name
        taken = {START, *(each.agent.name for each in run.clients.values())}
        while agent.name in taken:
            agent.name += "_"
        registered = await client.register(agent, rule=no_cap(), attach_plugin=False)
        aid = registered.agent_id
        run.called[aid] = called
        registered.on_envelope(bookkeeping(registered))
        run.clients[aid] = registered
        return aid

    def _toolset(self, tid: str) -> Toolset:
        """The flow's tool ``tid``, as the run was given it."""
        toolset = self.tools.get(tid)
        if toolset is None:
            raise UnsupportedTurnError.missing_tool(tid)
        return toolset

    def _seat(self, run: Run, pid: str) -> Seat:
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

    def _system(self, run: Run, llm: LlmParticipant) -> SystemPrompt:
        """A model's system prompt, rendered as its turn begins, as the native engine has it."""
        prompt = llm.prompt if isinstance(llm.prompt, str) else "\n".join(llm.prompt)
        schema = llm.response_schema
        asked = (
            ""
            if schema is None
            else f"\n\n{REPLY_AS_JSON}\n{json.dumps(schema, ensure_ascii=False)}"
        )

        async def system() -> str:
            return f"{as_text(render(prompt, run.names()))}{asked}"

        return system

    # ── following the channel ─────────────────────────────────────────────────

    async def _follow(
        self,
        run: Run,
        feed: Feed,
        adapter: Adapter,
        metadata: ChannelMetadata,
        detours: dict[str, str],
    ) -> EndedError:
        """Say each turn as AG2 passes it, and give the next, to the conversation's end."""
        state: WorkflowState = adapter.initial_state(metadata)
        cap = run.conv.turn_cap + 1
        run_cap = self.flow.agent.max_run_turns
        while True:
            item = await feed.next()
            if isinstance(item, Failed):
                return self._failed(run, item.problem)
            if isinstance(item, Closed):
                return ended(item.reason)
            if item.event_type not in {EV_TEXT, EV_PACKET}:
                continue
            state = adapter.fold(item, state)
            run.context = dict(state.context_vars)
            if item.event_type == EV_PACKET:
                await self._turn(run, item)
            following = state.expected_next_speaker
            if following in run.detours:
                await self._call(run, _called(run, adapter.plan, item), detours)
            elif following is None or state.turn_count >= cap:
                continue  # AG2 closes the channel
            elif run_cap is not None and self.turns >= run_cap:
                return EndedError.run_cap()
            else:
                speaking = SpeakingEvent(
                    run.cid, run.depth, run.turn + 1, run.pids[following], run.meter.take()
                )
                await self._tell(speaking)
            self._give(run, feed, following, item)

    def _give(self, run: Run, feed: Feed, aid: str, trigger: Envelope) -> None:
        """Agent ``aid``'s turn, on the envelope that made it the next speaker.

        An agent left to itself takes a turn on any envelope that reaches it once
        the workflow expects it, a late one too, and never on its own (the hub
        does not send an agent what it said): a speaker could answer twice, or,
        speaking again right after itself, wait for ever. So the engine gives each
        turn, once, as AG2's own handler would take it.

        A turn that ends with nothing told of it (its task cancelled from within)
        is a failed one: nothing more would come, and the run would wait for ever.
        """
        told = feed.count

        def over(task: asyncio.Task[None]) -> None:
            run.given.discard(task)
            if feed.count == told:
                feed.put(Failed(TurnLostError(run.called[aid])))

        task = asyncio.create_task(default_handler(trigger, run.clients[aid]))
        run.given.add(task)
        task.add_done_callback(over)

    async def _turn(self, run: Run, packet: Envelope) -> None:
        """A packet taken: a participant's turn, or a sub-conversation's result posted back.

        A pick's packet says nothing: it routes.
        """
        text = turn_text(packet)
        detour = run.detours.get(packet.sender_id)
        if detour is not None:  # as natively, a result is not a turn
            if detour.conversation != CHOOSER:
                run.history.append(Entry("result", detour.conversation, text))
            return
        speaker = run.pids[packet.sender_id]
        run.turn += 1
        self.turns += 1
        run.last = (speaker, text)
        run.value = packet.event_data[VALUE]
        run.latest[speaker] = run.value
        run.history.append(Entry("turn", speaker, text))
        await self._tell(TurnEvent(run.cid, run.depth, run.turn, speaker, text, run.meter.take()))

    async def _call(self, run: Run, call: ToConversation | Choose, detours: dict[str, str]) -> None:
        """Run the sub-conversation ``call``, and give its agent what to say: its result.

        Its message is rendered here, in the calling conversation; then its
        ``return_to`` is resolved as if the speaker who called it had just spoken.
        """
        caller = "" if run.last is None else run.last[0]
        if isinstance(call, Choose):
            await self._choose(run, call, detours[CHOOSER])
            return
        message = None if call.message is None else as_text(render(call.message, run.names()))
        cid = call.conversation
        result, end = await self._conversation(cid, run.base, run.depth + 1, message, run)
        if end.outcome == "failure":
            failed = EndedError.sub_failed(cid, end.reason)
            routing: dict[str, JsonValue] = {
                "ends": {"reason": failed.reason, "outcome": failed.outcome}
            }
            run.calling = None
        else:
            routing, run.calling = returning(call.return_to, run.conv, caller, detours)
        run.detours[detours[cid]].config.said = Detoured(result, call.writes, routing)

    async def _choose(self, run: Run, choice: Choose, chooser: str) -> None:
        """Pick the next speaker as ``choice`` says, and give the chooser that to route to.

        The pick is checked, never trusted: one not among the candidates ends the
        conversation, as natively.
        """
        by = choice.by
        if isinstance(by, ByRandom):
            pid = self.rng.choice(choice.among)
        else:
            descriptions = {p: _description(self.flow, p) for p in choice.among}
            request = ChooseRequest(
                run.cid,
                tuple(choice.among),
                by,
                descriptions,
                choice.prompt,
                tuple(run.history),
                run.names(),
            )
            picker = Picker(
                self.flow, self.system, self.resolve, self.operator, self.tools, self.asker
            )
            try:
                pid = await picker.pick(request, run.meter)
            except TurnFailedError as failed:  # one who picks and cannot, as one who speaks
                run.meter.spent += failed.cost_usd
                routing: dict[str, JsonValue] = {
                    "ends": {"reason": failed.reason, "outcome": "failure"}
                }
                run.calling = None
                run.detours[chooser].config.said = Detoured("", None, routing)
                return
        routing = {"handoff": pid}
        if pid not in choice.among:
            bad = EndedError.bad_pick(pid, choice.among)
            routing = {"ends": {"reason": bad.reason, "outcome": bad.outcome}}
        run.calling = None
        run.detours[chooser].config.said = Detoured("", None, routing)

    def _failed(self, run: Run, problem: BaseException) -> EndedError:
        """The end a failed turn makes: its conversation fails, or the run stops."""
        if isinstance(problem, TurnFailedError):
            run.meter.spent += problem.cost_usd
            return EndedError(problem.reason, "failure")
        raise problem

    # ── what a turn sees ──────────────────────────────────────────────────────

    @property
    def labels(self) -> Labels:
        """How the transcript names who said what, as natively."""
        return Labels.of(self.flow)

    def _now(self, run: Run) -> Now:
        """What the turn about to be taken sees: the names, and the last message, as natively."""
        entry = run.history[-1]
        return Now(run.names(), self.labels.quoted(entry, entry.text), entry.text)

    def _names(self, run: Run, packet: Envelope) -> Names:
        """The names a template renders with once ``packet``'s turn is taken (native's)."""
        last: JsonObject = {"text": turn_text(packet), "speaker": run.pids[packet.sender_id]}
        return {**run.base, "context": run.context, "last": last}

    # ── the end ───────────────────────────────────────────────────────────────

    async def _result(self, run: Run) -> JsonValue:
        spec = run.conv.result
        if spec.source == "participant":
            return run.latest.get(cast("str", spec.participant), "")
        if spec.source == "last":
            return run.value
        return await self._summary(run, Summary() if spec.summary is None else spec.summary)

    async def _summary(self, run: Run, summary: Summary) -> str:
        """The conversation's result, written by a model from its transcript, as natively.

        It is asked of an AG2 agent of its own, on the summary's model, its prompt
        rendered on the names the conversation ended with.
        """
        prompt = DEFAULT_SUMMARY_PROMPT if summary.prompt is None else summary.prompt
        completer, params = completer_for(self.flow, summary.model, self.system, self.resolve)
        config = CompleterConfig(completer, params, run.meter)
        writer = Agent(SUMMARY, as_text(render(prompt, run.names())), config=config)
        reply = await writer.ask(transcript(tuple(run.history), self.labels))
        body = reply.body
        return "" if body is None or body == EMPTY else body

    async def _tell(self, event: Event) -> None:
        if not isinstance(event, DoneEvent):
            self.spent += event.cost_usd
        if self.listener is not None:
            await self.listener(event)


def _description(flow: Flow, pid: str) -> str:
    """What a model that picks reads of candidate ``pid``, as natively: its description."""
    description = flow.participants[pid].description
    return "" if description is None else description


def _calls(conv: Conversation) -> list[str]:
    """The sub-conversations ``conv``'s routing calls, each once, in order.

    Then the picks' (`CHOOSER`), if it picks.
    """
    found = [
        tgt.conversation if isinstance(tgt, ToConversation) else CHOOSER
        for _, tgt in conv.targets()
        if isinstance(tgt, ToConversation | Choose)
    ]
    return sorted(dict.fromkeys(found), key=lambda key: key == CHOOSER)


def _called(run: Run, plan: Plan, packet: Envelope) -> ToConversation | Choose:
    """The sub-conversation or pick the packet just folded calls.

    The last one's ``return_to``, when it called one; else the target the graph's
    rules took.
    """
    if run.calling is not None:
        return run.calling
    then = plan.taken[packet.envelope_id]
    if isinstance(then, Setting):
        then = TransitionRegistry.default().target_from_dict(then.then)
    return cast("GraphDetour", then).call()


__all__ = ["START", "Ag2Engine"]
