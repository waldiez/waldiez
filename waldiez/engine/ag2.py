# SPDX-License-Identifier: Apache-2.0
"""The AG2 engine: a flow's conversations run on AG2's workflows, in memory.

A flow written for it (``"engine": "ag2"``), or run with ``--engine ag2``, has
each conversation on an ``ag2.network`` workflow of its own, on a hub of its own
(nothing leaves the process): its participants are the workflow's agents, and
each turn is posted as its speaker's packet, with whom it hands to and the
context it leaves. The workflow takes it from the one it expects only, and says
who speaks next; one that ends the conversation closes it, with the reason. A
sub-conversation is a workflow of its own, run while its caller's waits.

The turn and its routing are the routing core's (`waldiez.engine.core`), as on
LangGraph (`waldiez.engine.langgraph`), so a run here says, asks and costs what
it does on the native engine, and is journaled, resumed and stepped as there.

Needs the ``ag2`` extra (``pip install "waldiez[ag2]"``); nothing else in waldiez
imports this module unless a run asks for it.
"""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, NoReturn, cast

from ag2 import Agent
from ag2.knowledge import MemoryKnowledgeStore
from ag2.network import WORKFLOW_TYPE, Hub, HubClient, LocalLink, WorkflowState
from ag2.network.client.handlers import default_handler
from ag2.network.envelope import EV_PACKET, Envelope
from ag2.network.rule import InboxBlock, LimitsBlock, Rule
from ag2.network.transitions import TerminateTarget, TransitionGraph
from typing_extensions import override

from waldiez.engine.core import Engine, Run
from waldiez.engine.ends import EndedError

if TYPE_CHECKING:
    from ag2.network.client import AgentClient
    from ag2.network.client.channel import Channel
    from pydantic import JsonValue

#: The agent that opens a workflow and says its opening message: named as no participant is.
START = "@start"
#: What a workflow's own events are named (an invite, which its agents accept).
CHANNEL_EVENTS = "ag2.channel."


@dataclass
class Workflow:
    """A conversation's workflow on AG2, open."""

    channel: "Channel"
    hub: HubClient
    #: Each agent of it, by its participant's id.
    agents: "dict[str, AgentClient]"

    async def say(self, who: "AgentClient", run: Run, text: str, end: EndedError | None) -> None:
        """Post ``who``'s ``text``, which hands to ``run.speaker``, or makes ``end``."""
        routing: dict[str, JsonValue] = (
            {"kind": "handoff", "target": self.agents[run.speaker].agent_id, "reason": run.why}
            if end is None
            else {"kind": "finish", "reason": end.reason, "summary": ""}
        )
        updates: JsonValue = {"set": dict(run.context), "delete": []}
        data: dict[str, JsonValue] = {"body": text, "routing": routing, "context_updates": updates}
        packet = Envelope(
            channel_id=self.channel.channel_id,
            sender_id=who.agent_id,
            audience=None,
            event_type=EV_PACKET,
            event_data=data,
        )
        _ = await who.send_envelope(packet)

    async def speaker(self) -> str:
        """The participant the workflow has speak next."""
        state = await self.hub.adapter_state(self.channel.channel_id, WorkflowState)
        expected = cast("WorkflowState", state).expected_next_speaker
        return next(pid for pid, agent in self.agents.items() if agent.agent_id == expected)


@dataclass
class Ag2Engine(Engine):
    """Runs a loaded flow's sequence on a runtime, each conversation's turns passed by AG2."""

    @override
    async def _loop(self, run: Run) -> NoReturn:
        """Its turns, each posted to the conversation's workflow, until one ends it."""
        async with _opened(run) as workflow:
            while True:
                run.speaker = speaker = await workflow.speaker()
                turn = run.turn
                ended: EndedError | None = None
                try:
                    await self._turn(run)
                except EndedError as end:
                    ended = end
                if run.turn > turn:
                    said = "" if run.last is None else run.last.reply.text
                    await workflow.say(workflow.agents[speaker], run, said, ended)
                if ended is not None:
                    raise ended


@asynccontextmanager
async def _opened(run: Run) -> AsyncGenerator[Workflow]:
    """``run``'s workflow, its opening message said, and closed with its hub when done.

    AG2 opens one with ``asyncio.wait_for``, which on Python 3.11 drops a cancellation
    that comes with what it waits for: the conversation's deadline, sent once, would never
    end it. So it is raised here, once the workflow is open.
    """
    task = cast("asyncio.Task[object]", asyncio.current_task())
    cancelled = task.cancelling()
    hub = await Hub.open(MemoryKnowledgeStore(), expectation_sweep_interval=0)
    client = await HubClient(LocalLink(hub), hub=hub).open()
    try:
        start = await _joined(client, START)
        agents = {pid: await _joined(client, pid) for pid in run.conv.participants}
        # The core routes: each packet names who is next, and none is left to AG2's rules.
        graph = TransitionGraph(
            initial_speaker=start.agent_id, transitions=[], default_target=TerminateTarget()
        )
        channel = await start.open(
            type=WORKFLOW_TYPE,
            target=[agent.agent_id for agent in agents.values()],
            knobs={"graph": graph.to_dict(), "context_vars": dict(run.context)},
            ttl=0,  # none: AG2's own is two hours, whoever it waits on
        )
        _still_going(task, cancelled)
        workflow = Workflow(channel, client, agents)
        await workflow.say(start, run, run.history[0].text, None)
        yield workflow
    finally:
        await client.close()
        await hub.close()


def _still_going(task: "asyncio.Task[object]", cancelled: int) -> None:
    """Raise the cancellation ``task`` was sent since it had had ``cancelled``, if any."""
    if task.cancelling() > cancelled:
        raise asyncio.CancelledError


async def _joined(client: HubClient, name: str) -> "AgentClient":
    """An agent ``name`` of the hub's, which takes no turn of itself: the engine makes each.

    Its inbox has no cap: it keeps in it all that is said.
    """
    rule = Rule(limits=LimitsBlock(inbox=InboxBlock(max_pending=0)))
    agent = await client.register(Agent(name), rule=rule, attach_plugin=False)
    agent.on_envelope(_accepting(agent))
    return agent


def _accepting(agent: "AgentClient") -> Callable[[Envelope], Awaitable[None]]:
    """``agent``'s handler: the workflow's own events as AG2 takes them, and no turns."""

    async def handle(envelope: Envelope) -> None:
        if envelope.event_type.startswith(CHANNEL_EVENTS):
            await default_handler(envelope, agent)

    return handle


__all__ = ["START", "Ag2Engine", "Workflow"]
