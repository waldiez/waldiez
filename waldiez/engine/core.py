# SPDX-License-Identifier: Apache-2.0
"""The routing core: who speaks next, and when a conversation ends.

One mechanism runs every pattern of the format. After each turn, in order:

1. a handoff or finish the speaker chose;
2. the highest-priority transition whose condition holds (its ``set`` is
   applied, then its target decides);
3. the conversation's default target;
4. otherwise the conversation ends (``no_route``).

A conversation also ends at ``max_turns`` or ``timeout_s``; those ends, and
``no_route``, are successes. A ``terminate`` target says its own outcome. A
turn the runtime could not make (`TurnFailedError`), and a structured reply
whose value does not match its ``response_schema``, are failures. A failure
stops the ``agent.then`` sequence.

The core holds the state of a run (histories, contexts, turn counts) and
nothing else: each turn is made by a `Runtime`, so the same core runs real
models, a scripted test, or a replay. A debug run is given a `Debugger`, told
of each stop (`waldiez.engine.debug`) and able to hold the run there.
"""

import asyncio
import dataclasses
import random
from dataclasses import dataclass, field
from typing import NoReturn

from pydantic import JsonValue

from waldiez.flow.model import (
    AllAny,
    Always,
    ByRandom,
    Choose,
    Condition,
    ContextEquals,
    Conversation,
    Flow,
    From,
    HumanParticipant,
    JsonObject,
    LlmParticipant,
    Not,
    Outcome,
    Participant,
    Relative,
    Summary,
    Target,
    Terminate,
    TextContains,
    ToConversation,
    ToolCalled,
    ToParticipant,
)
from waldiez.flow.replies import mismatch, reply_problems
from waldiez.flow.templates import (
    Names,
    as_text,
    json_equal,
    lookup,
    path_exists,
    render,
    render_object,
)

from .debug import Debugger, OpenConversation, Snapshot, Stop, StopKind
from .events import DoneEvent, EndEvent, Event, Listener, SpeakingEvent, TurnEvent
from .runtime import (
    ChooseRequest,
    Entry,
    Reply,
    Runtime,
    SpeakRequest,
    SummaryRequest,
    TurnFailedError,
)

#: The conditions that look at one turn, not at other conditions.
Leaf = Always | From | ToolCalled | ContextEquals | TextContains


@dataclass(frozen=True)
class Failure:
    """Which conversation stopped a run, and why."""

    conversation: str
    reason: str


@dataclass(frozen=True)
class FlowOutcome:
    """How a run of the whole flow ended."""

    #: The last conversation's result (the flow's ``{result}``); None on failure.
    result: JsonValue
    #: Each finished conversation of the sequence's result, by id.
    results: JsonObject
    failure: Failure | None
    #: What the flow agent publishes: ``agent.output`` rendered, or the failure.
    output: JsonObject


class _EndedError(Exception):
    """A conversation's end, raised from deep in routing to the loop that runs it.

    Each way a conversation can end has its constructor here, so every reason
    a run can report is written once.
    """

    def __init__(self, reason: str, outcome: Outcome = "success") -> None:
        """Carry the end's ``reason`` and ``outcome``."""
        super().__init__(reason)
        self.reason: str = reason
        self.outcome: Outcome = outcome

    @classmethod
    def max_turns(cls) -> "_EndedError":
        """The turn cap was reached."""
        return cls("max_turns")

    @classmethod
    def timeout(cls) -> "_EndedError":
        """``timeout_s`` ran out."""
        return cls("timeout")

    @classmethod
    def summary_timeout(cls) -> "_EndedError":
        """Writing the summary result took longer than ``timeout_s``."""
        return cls("the summary took longer than timeout_s", "failure")

    @classmethod
    def no_route(cls) -> "_EndedError":
        """Nothing in the routing said who speaks next."""
        return cls("no_route")

    @classmethod
    def finished(cls) -> "_EndedError":
        """The speaker called its finish tool."""
        return cls("finish")

    @classmethod
    def terminated(cls, tgt: Terminate) -> "_EndedError":
        """A ``terminate`` target was reached."""
        return cls("terminate" if tgt.reason is None else tgt.reason, tgt.outcome)

    @classmethod
    def handoff_not_offered(cls, speaker: str, to: str) -> "_EndedError":
        """A runtime reported a handoff the speaker was not offered here."""
        return cls(f"{speaker} handed off to {to!r}, which is not offered here", "failure")

    @classmethod
    def may_not_finish(cls, speaker: str) -> "_EndedError":
        """A runtime reported a finish the speaker may not make."""
        return cls(f"{speaker} finished, which it may not", "failure")

    @classmethod
    def bad_pick(cls, picked: str, among: list[str]) -> "_EndedError":
        """A choice named someone who was not a candidate."""
        return cls(f"the choice picked {picked!r}, not one of {among}", "failure")

    @classmethod
    def sub_failed(cls, conversation: str, reason: str) -> "_EndedError":
        """A sub-conversation failed, so its caller does."""
        return cls(f"{conversation}: {reason}", "failure")


@dataclass(frozen=True)
class _Said:
    """A conversation's last turn: who took it, and their reply."""

    speaker: str
    reply: Reply


@dataclass
class _Run:
    """The state of one run of one conversation."""

    cid: str
    conv: Conversation
    depth: int
    #: The flow-level names every template sees (input, previous, results).
    base: JsonObject
    context: JsonObject
    history: list[Entry] = field(default_factory=list[Entry])
    turn: int = 0
    #: Who speaks now: the one who just spoke while their turn is routed, then the next.
    speaker: str = ""
    last: _Said | None = None
    #: The sub-conversation this one waits on while a target runs it.
    inner: "_Run | None" = None
    #: What it spent since its last event (a pick, a failed turn, a summary).
    spent: float = 0.0
    #: What chose the speaker: the start, a handoff, a transition, the default.
    why: str = "start"
    #: Its ``timeout_s`` deadline while it runs, which a pause moves on.
    deadline: asyncio.Timeout | None = None

    def take_spent(self) -> float:
        """What it spent since its last event, which the next event reports."""
        spent, self.spent = self.spent, 0.0
        return spent

    def names(self) -> Names:
        """The names in reach of a template rendered in this conversation now."""
        names: JsonObject = {**self.base, "context": self.context}
        if self.last is not None:
            names["last"] = {"text": self.last.reply.text, "speaker": self.last.speaker}
        return names


@dataclass
class Engine:
    """Runs a loaded flow's sequence on a runtime."""

    flow: Flow
    runtime: Runtime
    listener: Listener | None = None
    rng: random.Random = field(default_factory=random.Random)
    #: Told of each stop, and may hold the run there (a debug run).
    debugger: Debugger | None = None
    #: What the run has cost so far: every event's ``cost_usd``.
    spent: float = field(default=0.0, init=False)
    #: The conversations open now, outermost first.
    _open_runs: list[_Run] = field(default_factory=list[_Run], init=False)

    async def run(self, flow_input: JsonObject) -> FlowOutcome:
        """One run of the flow: ``agent.entry`` then each of ``agent.then``."""
        outcome, (last, ended) = await self._sequence(flow_input)
        done = DoneEvent(ended.outcome, last, ended.reason, outcome.output, self.spent)
        await self._tell(done)
        return outcome

    async def _sequence(
        self, flow_input: JsonObject
    ) -> tuple[FlowOutcome, tuple[str, "_EndedError"]]:
        """The sequence run: its outcome, and the last conversation run and how it ended."""
        ends: list[tuple[str, _EndedError]] = []
        results: JsonObject = {}
        previous: JsonValue = None
        for cid in self.flow.agent.sequence:
            base: JsonObject = {
                "input": flow_input,
                "results": dict(results),
                "previous": {"result": previous},
            }
            result, ended = await self._conversation(cid, base, depth=0)
            ends.append((cid, ended))
            if ended.outcome == "failure":
                error: JsonObject = {"error": {"conversation": cid, "reason": ended.reason}}
                return FlowOutcome(None, results, Failure(cid, ended.reason), error), ends[-1]
            results[cid] = previous = result
        names: JsonObject = {
            "input": flow_input,
            "results": results,
            "result": previous,
            "previous": {"result": previous},
        }
        output = render_object(self.flow.agent.output_template, names)
        return FlowOutcome(previous, results, None, output), ends[-1]

    # ── one conversation ──────────────────────────────────────────────────────

    async def _conversation(
        self, cid: str, base: JsonObject, depth: int, message: str | None = None
    ) -> tuple[JsonValue, _EndedError]:
        """Run conversation ``cid`` to its end: its result, and how it ended."""
        return await self._to_end(self._open(cid, base, depth, message))

    def _open(self, cid: str, base: JsonObject, depth: int, message: str | None) -> _Run:
        conv = self.flow.conversations[cid]
        run = _Run(cid, conv, depth, base, dict(conv.context), speaker=conv.start.speaker)
        if message is None:
            message = as_text(render(conv.start.message, run.names()))
        run.history.append(Entry("start", "", message))
        self._open_runs.append(run)
        return run

    async def _to_end(self, run: _Run) -> tuple[JsonValue, _EndedError]:
        await self._halt(run, "start")
        return await self._end(run, await self._until_ended(run))

    async def _end(self, run: _Run, ended: _EndedError) -> tuple[JsonValue, _EndedError]:
        """Say how ``run`` ended, with its result: the result, and how it ended.

        A sub-conversation still open was cut off by this one's deadline, the
        only end that leaves one open: it ends first, the same way.
        """
        if run.inner is not None:
            _ = await self._end(run.inner, ended)
            run.inner = None
        result, ended = await self._concluded(run, ended)
        run.why = ended.reason
        await self._halt(run, "end")
        self._open_runs.remove(run)
        end = EndEvent(
            run.cid,
            run.depth,
            ended.reason,
            ended.outcome,
            result,
            dict(run.context),
            run.take_spent(),
        )
        await self._tell(end)
        return result, ended

    async def _concluded(self, run: _Run, ended: _EndedError) -> tuple[JsonValue, _EndedError]:
        """Its result, and how it ended.

        A summary is written within a ``timeout_s`` of its own: a conversation
        its deadline ended still has a result to write. One that takes longer
        fails the conversation, with no result.
        """
        deadline = asyncio.timeout(run.conv.timeout_s)
        try:
            async with deadline:
                return await self._result(run), ended
        except TimeoutError:
            if deadline.expired():
                return "", _EndedError.summary_timeout()
            raise

    async def _until_ended(self, run: _Run) -> _EndedError:
        deadline = asyncio.timeout(run.conv.timeout_s)
        run.deadline = deadline
        try:
            async with deadline:
                await self._loop(run)
        except _EndedError as end:
            return end
        except TimeoutError:
            if deadline.expired():  # the conversation's own, not a turn's
                return _EndedError.timeout()
            raise
        finally:
            run.deadline = None

    async def _loop(self, run: _Run) -> NoReturn:
        cap = run.conv.turn_cap
        while True:
            if run.turn >= cap:
                raise _EndedError.max_turns()
            await self._halt(run, "turn")
            speaking = SpeakingEvent(
                run.cid, run.depth, run.turn + 1, run.speaker, run.take_spent()
            )
            await self._tell(speaking)
            reply = await self._speak(run)
            run.turn += 1
            run.last = _Said(run.speaker, reply)
            run.history.append(Entry("turn", run.speaker, reply.text))
            writes = self.flow.participants[run.speaker].writes
            if writes is not None:  # before routing, so this turn's conditions see it
                run.context[writes] = reply.text if reply.value is None else reply.value
            turn = TurnEvent(run.cid, run.depth, run.turn, run.speaker, reply.text, reply.cost_usd)
            await self._tell(turn)
            run.speaker = await self._next(run, reply)

    async def _speak(self, run: _Run) -> Reply:
        part = self.flow.participants[run.speaker]
        offered: tuple[str, ...] = ()
        can_finish = False
        if isinstance(part, LlmParticipant | HumanParticipant) and part.handoffs is not None:
            offered = tuple(p for p in part.handoffs.to if p in run.conv.participants)
            can_finish = part.handoffs.finish
        request = SpeakRequest(
            run.cid, run.speaker, part, tuple(run.history), run.names(), offered, can_finish
        )
        try:
            reply = await self.runtime.speak(request)
        except TurnFailedError as failed:
            run.spent += failed.cost_usd
            raise _EndedError(failed.reason, "failure") from None
        refused = _refusal(run.speaker, part, reply, offered, can_finish=can_finish)
        if refused is not None:  # the turn is not taken, but it was paid for
            run.spent += reply.cost_usd
            raise refused
        return reply

    # ── routing ───────────────────────────────────────────────────────────────

    async def _next(self, run: _Run, reply: Reply) -> str:
        if reply.finish:
            raise _EndedError.finished()
        if reply.handoff is not None:
            run.why = f"{run.speaker} handed off"
            return reply.handoff
        routing = run.conv.routing
        for tr in sorted(routing.transitions, key=lambda t: -t.priority):
            if self._holds(tr.when, run):
                run.why = f"transition {tr.id}"
                await self._halt(run, "transition", tr.id)
                if tr.set is not None:
                    run.context.update(render_object(tr.set, run.names()))
                return await self._target(tr.then, run)
        if routing.default is not None:
            run.why = "default"
            return await self._target(routing.default, run)
        raise _EndedError.no_route()

    def _holds(self, cond: Condition, run: _Run) -> bool:
        if isinstance(cond, AllAny):
            found = (self._holds(c, run) for c in cond.of)
            return all(found) if cond.kind == "all" else any(found)
        if isinstance(cond, Not):
            return not self._holds(cond.condition, run)
        return _leaf_holds(cond, run)

    async def _target(self, tgt: Target, run: _Run) -> str:
        if isinstance(tgt, ToParticipant):
            return tgt.participant
        if isinstance(tgt, Relative):
            return _relative(tgt, run)
        if isinstance(tgt, Terminate):
            raise _EndedError.terminated(tgt)
        if isinstance(tgt, Choose):
            return await self._choose(tgt, run)
        return await self._call(tgt, run)

    async def _choose(self, tgt: Choose, run: _Run) -> str:
        if isinstance(tgt.by, ByRandom):
            return self.rng.choice(tgt.among)
        descriptions = {p: _description(self.flow, p) for p in tgt.among}
        request = ChooseRequest(
            run.cid,
            tuple(tgt.among),
            tgt.by,
            descriptions,
            tgt.prompt,
            tuple(run.history),
            run.names(),
        )
        picked = await self.runtime.choose(request)
        run.spent += picked.cost_usd
        if picked.id not in tgt.among:  # a model's pick is checked, never trusted
            raise _EndedError.bad_pick(picked.id, tgt.among)
        return picked.id

    async def _call(self, tgt: ToConversation, run: _Run) -> str:
        """Run a sub-conversation, post its result back, and say who speaks next."""
        triggered_by = run.speaker
        # The target's message is rendered here, in the calling conversation.
        message = None if tgt.message is None else as_text(render(tgt.message, run.names()))
        run.inner = self._open(tgt.conversation, run.base, run.depth + 1, message)
        result, ended = await self._to_end(run.inner)
        run.inner = None
        run.history.append(Entry("result", tgt.conversation, as_text(result)))
        if tgt.writes is not None:
            run.context[tgt.writes] = result
        if ended.outcome == "failure":
            raise _EndedError.sub_failed(tgt.conversation, ended.reason)
        if tgt.return_to is None:
            return triggered_by
        run.speaker = triggered_by  # resolved as if the trigger had just spoken
        return await self._target(tgt.return_to, run)

    # ── the end ───────────────────────────────────────────────────────────────

    async def _result(self, run: _Run) -> JsonValue:
        spec = run.conv.result
        said = [e for e in run.history if e.kind == "turn"]
        if spec.source == "last":
            return said[-1].text if len(said) > 0 else ""
        if spec.source == "participant":
            mine = [e for e in said if e.speaker == spec.participant]
            return mine[-1].text if len(mine) > 0 else ""
        # The model refuses a summary result without its `summary`.
        request = SummaryRequest(
            run.cid,
            Summary() if spec.summary is None else spec.summary,
            tuple(run.history),
            run.names(),
        )
        written = await self.runtime.summarize(request)
        run.spent += written.cost_usd
        return written.text

    # ── debugging ─────────────────────────────────────────────────────────────

    async def _halt(self, run: _Run, kind: StopKind, transition: str | None = None) -> None:
        """Tell the debugger of a stop, with every open deadline held while it waits.

        A deadline is set aside for the stop, not moved on after it: a pause longer
        than the time a conversation has left would otherwise end it as a timeout.
        """
        if self.debugger is None:
            return
        at = Stop(kind, run.cid, run.depth, run.turn, run.speaker, run.why, transition)
        loop = asyncio.get_running_loop()
        began = loop.time()
        left: list[tuple[asyncio.Timeout, float]] = []
        for each in self._open_runs:
            when = None if each.deadline is None else each.deadline.when()
            if each.deadline is not None and when is not None:
                left.append((each.deadline, when - began))
                each.deadline.reschedule(None)
        try:
            await self.debugger.stop(at, _View(at, run, tuple(self._open_runs), self))
        finally:
            resumed = loop.time()
            for deadline, remaining in left:
                deadline.reschedule(resumed + remaining)

    def holds(self, condition: Condition, run: _Run) -> bool:
        """Whether ``condition`` holds in ``run``, read as routing reads it after the last turn."""
        spoke = "" if run.last is None else run.last.speaker
        return self._holds(condition, dataclasses.replace(run, speaker=spoke))

    async def _tell(self, event: Event) -> None:
        if not isinstance(event, DoneEvent):
            self.spent += event.cost_usd
        if self.listener is not None:
            await self.listener(event)


@dataclass(frozen=True)
class _View:
    """A run held at ``at``, for the debugger."""

    at: Stop
    run: _Run
    open_runs: tuple[_Run, ...]
    engine: Engine

    def snapshot(self) -> Snapshot:
        conversations = tuple(
            OpenConversation(r.cid, r.depth, r.turn, r.speaker, dict(r.context), tuple(r.history))
            for r in self.open_runs
        )
        return Snapshot(self.at, conversations, self.engine.spent)

    def holds(self, condition: Condition) -> bool:
        return self.engine.holds(condition, self.run)


def _refusal(
    speaker: str, part: Participant, reply: Reply, offered: tuple[str, ...], *, can_finish: bool
) -> "_EndedError | None":
    """Why the core refuses ``speaker``'s ``reply``, whichever runtime made it; None if not."""
    if reply.handoff is not None and reply.handoff not in offered:
        return _EndedError.handoff_not_offered(speaker, reply.handoff)
    if reply.finish and not can_finish:
        return _EndedError.may_not_finish(speaker)
    if isinstance(part, LlmParticipant) and part.response_schema is not None:
        problems = reply_problems(part.response_schema, reply.value)
        if problems != []:
            return _EndedError(mismatch(part.name, problems), "failure")
    return None


def _description(flow: Flow, pid: str) -> str:
    description = flow.participants[pid].description
    return "" if description is None else description


def _leaf_holds(cond: Leaf, run: _Run) -> bool:
    last = None if run.last is None else run.last.reply
    if isinstance(cond, From):
        return run.speaker == cond.participant
    if isinstance(cond, ToolCalled):
        return last is not None and cond.tool in last.tools
    if isinstance(cond, ContextEquals):
        parts = cond.key.split(".")
        return path_exists(run.context, parts) and json_equal(
            lookup(run.context, parts), cond.value
        )
    if isinstance(cond, TextContains):
        return last is not None and _contains(last.text, cond)
    return True  # always


def _contains(text: str, cond: TextContains) -> bool:
    if cond.case_sensitive:
        return cond.text in text
    return cond.text.casefold() in text.casefold()


def _relative(tgt: Relative, run: _Run) -> str:
    order = run.conv.participants
    if tgt.kind == "round_robin":
        return order[(order.index(run.speaker) + 1) % len(order)]
    if tgt.kind == "stay":
        return run.speaker
    return run.conv.start.speaker


__all__ = ["Engine", "Failure", "FlowOutcome"]
