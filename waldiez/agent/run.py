# SPDX-License-Identifier: Apache-2.0
"""One run of a flow agent's flow, from its record to its end.

`AgentRun` puts the parts of a run together: its journal, the runtime that
answers its core, the operator that asks its person, and its events on the
agent's topic. What outlives the run (its record, the agent's tools and models,
the tasks runs go in) is the agent's, which a run knows as its `RunHost`.

A flow on LangGraph runs the same way, its engine being of the same core. One on
the AG2 engine runs on it instead, with no journal: its runs are not resumed,
replayed or stepped.
"""

import asyncio
import itertools
import logging
import random
from contextlib import AbstractAsyncContextManager, nullcontext
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, cast

from pydantic import JsonValue

from waldiez.engine import DoneEvent, Engine, Event, FlowOutcome
from waldiez.engine.debug import Snapshot
from waldiez.engine.engines import core_engine, engine_of
from waldiez.engine.journal import Journal, JournalRuntime, replay
from waldiez.engine.native import Completer, NativeRuntime
from waldiez.flow import Flow
from waldiez.flow.model import JsonObject, Model
from waldiez.tools import Toolset

from .binding import redacted
from .debug import DebugRun
from .questions import Asks, RunOperator, close_questions
from .runs import RunBook, fingerprint, readable, whole
from .scripted import answering_tools, scripted
from .slots import Slots

if TYPE_CHECKING:
    from waldiez.engine.ag2 import Ag2Engine

logger = logging.getLogger(__name__)


#: Why a run on AG2 that was going when its agent stopped is done.
CUT_OFF = "the agent stopped during it, and a run on AG2 is not resumed"
#: Why one of a flow that is no longer the agent's is.
OTHER_FLOW = "the agent stopped during it, and its flow was changed before it started again"
#: Why one that another flow asked for is.
ASKED_AGAIN = "the agent stopped during it, and the flow that asked for it asks again"

#: Why one is whose record cannot be read.
UNREADABLE = "the agent stopped during it, and what it kept of it does not read"
#: Why a debug run is that was going when wactorz was killed.
KILLED = "the agent was stopped during it, and a debug run is not resumed"


def not_resumed(record: JsonObject, flow: Flow) -> str | None:
    """Why the run kept as ``record`` does not go on with ``flow``, or None if it does."""
    if record.get("flow") != fingerprint(flow):
        return OTHER_FLOW
    if record.get("asked_again") is True:
        return ASKED_AGAIN
    return None if readable(record) else UNREADABLE


async def cut_off(agent: "RunHost", run_id: str, events: JsonValue, why: str) -> None:
    """Tell run ``run_id``, of which ``events`` were sent, as stopped, and keep it no longer.

    For a run that is not to be resumed, once the agent has started again. What else its
    record says is not read: it may be why.
    """
    agent.book.forget(run_id)
    await AgentRun(agent, run_id, {"journal": [], "events": events}).tell_stopped(why)


class RunHost(Asks, Protocol):
    """The agent a run is of, as much of it as a run uses."""

    flow: Flow
    tools: dict[str, Toolset]
    completer: Completer | None
    models: dict[str, Completer]
    book: RunBook
    slots: Slots

    @property
    def events_topic(self) -> str:
        """Where the run's events are published."""
        ...

    def stopping(self, run_id: str) -> bool:
        """Whether the run was asked to stop for good, rather than the agent stopping."""
        ...

    async def publish(self, topic: str, payload: JsonValue) -> None:
        """Publish ``payload`` on ``topic``."""
        ...

    async def settle(self) -> None:
        """Have what is kept on the disk: a crash after it loses none of it."""
        ...

    async def ask_actor(self, actor: str, payload: JsonValue, timeout_s: float | None) -> object:
        """Another actor's answer to ``payload``."""
        ...


@dataclass
class AgentRun:
    """The run ``run_id``, new or resumed, as its record has it; kept there until it ends.

    It waits for one of the agent's slots first, its record already kept. A run
    that is cancelled keeps its record, to be resumed when the agent
    starts again; one that ends, or fails, has it removed, and is recorded
    (`RunBook.record`). One that raises is told on the events topic as done with
    an ``error``, so whoever follows it does not wait for it, and the exception
    goes on. A debug run is held where its stepper says, each pause told as a
    ``paused`` event, and told as done ``stopped`` if cancelled; it is never kept
    to resume, and a replay answers from its recording alone. So is a run stopped
    for good (told, and not kept), unlike one the agent stopping ended. Once it is
    over, the questions it left open are closed. On AG2 its record is kept only
    so that one cut off is told as stopped when the agent starts again (`cut_off`).
    """

    agent: RunHost
    run_id: str
    record: JsonObject
    debug: DebugRun | None = None
    #: How long a debug run may be held at one pause, in seconds (0: no limit).
    hold_s: float = 0
    journal: Journal = field(init=False)
    #: How many events were sent before a restart: replayed since, and not sent again.
    _already: int = field(init=False)
    _sent: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        """Read the journal and the count of events from the record."""
        self.journal = Journal.from_json(self.record["journal"])
        self._already = whole(self.record.get("events"))

    async def go(self) -> JsonValue:
        """Run (or resume) it; its output."""
        engine = self._engine()
        self._save()
        await self._settle()  # accepted: from here a crash does not lose it
        try:
            async with self._slot():
                outcome = await engine.run(cast("JsonObject", self.record["input"]))
        except asyncio.CancelledError:
            await self._cancelled()
            raise
        except Exception as problem:
            self._ended("error")
            await self._tell_done(DoneEvent.broken(problem))
            await self._close_questions("the run that asked this failed")
            raise
        self._ended(_how(outcome))
        await self._settle()  # before its output is published, so that is not done twice
        await self._close_questions("the run that asked this has ended")
        return outcome.output

    def _slot(self) -> AbstractAsyncContextManager[None]:
        """Its slot among the agent's runs; a debug run has none, held as it may be for long."""
        return nullcontext() if self.debug is not None else self.agent.slots.held(self.run_id)

    async def tell_stopped(self, why: str) -> None:
        """Tell it as stopped, and why."""
        await self._tell_done(DoneEvent.stopped(why))

    def _engine(self) -> "Engine | Ag2Engine":
        """The flow's engine, for this run."""
        rng = random.Random(whole(self.record.get("seed")))  # noqa: S311  # routing, not secrets
        name = engine_of(self.agent.flow)
        if name == "ag2":
            return self._on_ag2(rng)
        debug = self.debug
        stepper = None if debug is None else debug.stepper
        if debug is not None:
            debug.stepper.on_pause = lambda snapshot: self._paused(debug, snapshot)
        return core_engine(name)(
            self.agent.flow, self._runtime(), self._publish_event, rng=rng, debugger=stepper
        )

    def _on_ag2(self, rng: random.Random) -> "Ag2Engine":
        from waldiez.engine.ag2 import Ag2Engine  # noqa: PLC0415  # an extra, loaded when asked for

        return Ag2Engine(
            self.agent.flow,
            answering_tools(self.agent.completer),
            self._resolve,
            RunOperator(self.agent, self.run_id, itertools.count(1).__next__),
            self._publish_event,
            self.agent.tools,
            asker=self.agent.ask_actor,
            rng=rng,
        )

    def _runtime(self) -> JournalRuntime:
        """What answers the core: the journal, then the native runtime (a replay: none)."""
        if self.debug is not None and self.debug.replaying:
            return replay(self.journal)
        native = NativeRuntime(
            self.agent.flow,
            answering_tools(self.agent.completer),
            resolve=self._resolve,
            tools=self.agent.tools,
            operator=RunOperator(self.agent, self.run_id, lambda: self.journal.step),
            asker=self.agent.ask_actor,
        )
        return JournalRuntime(native, self.journal, self._save, self._settle)

    def _resolve(self, model_id: str, _model: Model) -> Completer:
        """The provider of the flow's model ``model_id``, built with the agent."""
        return scripted(self.agent.models[model_id])

    # ── its record ────────────────────────────────────────────────────────────

    def _save(self) -> None:
        self.record["journal"] = self.journal.to_json()
        self.record["events"] = max(self._sent, self._already)
        if self.debug is None:
            self.agent.book.keep(self.run_id, self.record)
        else:
            self.agent.book.hold(self.run_id, self._sent)

    async def _settle(self) -> None:
        if self.debug is None:  # a debug run is never kept to resume
            await self.agent.settle()

    def _ended(self, how: str) -> None:
        """It is over: not kept to resume, and recorded (a replay is not recorded again)."""
        self.agent.book.forget(self.run_id)
        if self.debug is None or not self.debug.replaying:
            self.agent.book.record(self.run_id, self.record, how)

    async def _cancelled(self) -> None:
        """Stopped for good, so told; or the agent is stopping, and it is kept to resume."""
        if self.debug is not None:
            self.agent.book.forget(self.run_id)
            await self._tell_done(DoneEvent.stopped(self.debug.stopped_why))
        elif self.agent.stopping(self.run_id):
            self.agent.book.forget(self.run_id)
            await self._tell_done(DoneEvent.stopped())
        else:
            return
        await self._close_questions("the run that asked this was stopped")

    async def _close_questions(self, reason: str) -> None:
        await close_questions(self.agent, lambda run_id: run_id == self.run_id, reason)

    # ── its events ────────────────────────────────────────────────────────────

    async def _publish(self, event: JsonObject) -> None:
        self._sent += 1
        if self._sent <= self._already:  # sent before the restart, and replayed since
            return
        told = redacted({"run": self.run_id, "seq": self._sent, **event})
        await self.agent.publish(self.agent.events_topic, told)
        self._save()

    async def _publish_event(self, event: Event) -> None:
        await self._publish(event.to_json())

    async def _paused(self, debug: DebugRun, snapshot: Snapshot) -> None:
        debug.held(snapshot, self.hold_s)
        await self._publish(snapshot.to_event())  # the whole snapshot is the debug routes' to give

    async def _tell_done(self, done: DoneEvent) -> None:
        """Say that it broke or stopped, which the engine cannot (logged, if that fails)."""
        seq = max(self._sent, self._already) + 1
        told = redacted({"run": self.run_id, "seq": seq, **done.to_json()})
        try:
            await self.agent.publish(self.agent.events_topic, told)
        except Exception:  # the run's own error, or its cancellation, is the one to raise
            logger.exception("[%s] could not say run %s is done", self.agent.name, self.run_id)


def _how(outcome: FlowOutcome) -> str:
    return "success" if outcome.failure is None else "failure"


__all__ = [
    "ASKED_AGAIN",
    "CUT_OFF",
    "KILLED",
    "OTHER_FLOW",
    "UNREADABLE",
    "AgentRun",
    "RunHost",
    "cut_off",
    "not_resumed",
]
