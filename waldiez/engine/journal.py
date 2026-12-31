# SPDX-License-Identifier: Apache-2.0
"""A run's journal: every answer its runtime gave the core, so the run can be replayed.

The routing core is deterministic given what its runtime answers (and its
random picks, which follow the run's seed). So a run is saved by keeping those
answers in order, and resumed by running the core again on a `JournalRuntime`
that hands back the kept answers, with no model calls, until it reaches the
first one it does not have; from there it asks the real runtime and keeps each
new answer. A person asked a question before a restart is found again by the
run's step (`Journal.step`), never asked twice.

A recorded run can also be replayed with no runtime at all (`replay`): every
answer comes from its journal, and a run that goes past the last one (it was
recorded unfinished) stops there with `ReplayEndedError`. With a debugger, that
is how a recorded run is stepped through.

A turn the runtime could not make (`TurnFailedError`: a person who did not
answer, an actor that failed) is kept too, as ``{"failed": reason}``, and
raised again in its place, so a run that failed replays to the same end.

A conversation that ran out of its ``timeout_s`` is kept where it did, as
``{"timeout": ...}``, so a replay ends it at the same step.

What a replay does not bring back: wall-clock time (the ``timeout_s`` of a
conversation still open counts again from the resume), and anything a tool did, which is
not done again: its result is in the journal.
"""

from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from typing import Literal, cast

from pydantic import JsonValue

from waldiez.flow.model import JsonObject

from .runtime import (
    ChooseRequest,
    CountsUnanswered,
    KeptTimeoutError,
    Picked,
    Reply,
    Runtime,
    SpeakRequest,
    SummaryRequest,
    TimedOut,
    TurnFailedError,
    Written,
)

#: What the core asked of the runtime at a step.
Ask = Literal["speak", "choose", "summarize"]
#: What is kept where a conversation timed out, in place of an answer.
TIMEOUT = "timeout"


class JournalMismatchError(RuntimeError):
    """A replay that asked something else at a step than the journal kept."""

    def __init__(self, step: int, kept: str, asked: Ask) -> None:
        """The error for step ``step``, where ``kept`` was recorded and ``asked`` asked."""
        super().__init__(f"step {step} of the journal is a {kept}, but the run asked to {asked}")


@dataclass
class Journal:
    """The answers of one run, in order, as JSON."""

    entries: list[JsonObject] = field(default_factory=list[JsonObject])
    #: How many of ``entries`` have been handed back in this replay.
    replayed: int = 0

    @property
    def step(self) -> int:
        """The index of the next answer: replayed, or about to be asked."""
        return self.replayed

    @property
    def replaying(self) -> bool:
        """Whether the next answer comes from the journal rather than the runtime."""
        return self.replayed < len(self.entries)

    def next(self, asked: Ask) -> JsonValue:
        """The kept answer for this step, which must be one to ``asked``."""
        entry = self.entries[self.replayed]
        kept = next(iter(entry))
        if kept != asked:
            raise JournalMismatchError(self.replayed, kept, asked)
        self.replayed += 1
        return entry[kept]

    @property
    def timeout(self) -> TimedOut | None:
        """The timeout kept at this step, if that is what came next."""
        kept = self.entries[self.replayed].get(TIMEOUT) if self.replaying else None
        if not isinstance(kept, dict):
            return None
        depth = kept.get("depth")
        return TimedOut(
            str(kept.get("conversation")),
            depth if isinstance(depth, int) else 0,
            summary=kept.get("summary") is True,
            cost_usd=_cost_of(kept),
        )

    def pass_timeout(self) -> None:
        """Go past the timeout at this step."""
        self.replayed += 1

    def keep_timeout(self, timed_out: TimedOut) -> None:
        """Add a timeout where the run is now.

        One that runs out during a replay ends the run's conversation earlier
        than it first ended: what was kept after it is not what happens now.
        """
        del self.entries[self.replayed :]
        kept = cast("JsonObject", asdict(timed_out))
        if timed_out.cost_usd == 0:
            del kept["cost_usd"]
        self.entries.append({TIMEOUT: kept})
        self.replayed = len(self.entries)

    def keep(self, asked: Ask, answer: JsonValue) -> None:
        """Add a new answer, at the end."""
        self.entries.append({asked: answer})
        self.replayed = len(self.entries)

    def to_json(self) -> list[JsonValue]:
        """The entries as saved."""
        return cast("list[JsonValue]", list(self.entries))

    @classmethod
    def from_json(cls, data: JsonValue) -> "Journal":
        """A journal from what `to_json` saved (to replay from the start)."""
        if not isinstance(data, list) or not all(_is_entry(e) for e in data):
            msg = "a journal is a list of {kind: answer} objects"
            raise ValueError(msg)
        return cls(entries=[cast("JsonObject", e) for e in data])


def _is_entry(value: JsonValue) -> bool:
    return isinstance(value, dict) and len(value) == 1 and next(iter(value)) in _ASKS


_ASKS: frozenset[str] = frozenset({"speak", "choose", "summarize", TIMEOUT})


def reply_json(reply: Reply) -> JsonObject:
    """A reply as the journal keeps it."""
    return {
        "text": reply.text,
        "value": reply.value,
        "handoff": reply.handoff,
        "finish": reply.finish,
        "tools": list(reply.tools),
        "cost_usd": reply.cost_usd,
    }


def reply_of(data: JsonValue) -> Reply:
    """A reply from what `reply_json` kept."""
    d = cast("JsonObject", data)
    handoff = d.get("handoff")
    return Reply(
        text=str(d.get("text", "")),
        value=d.get("value"),
        handoff=handoff if isinstance(handoff, str) else None,
        finish=d.get("finish") is True,
        tools=tuple(str(t) for t in cast("list[JsonValue]", d.get("tools", []))),
        cost_usd=_cost_of(d),
    )


def _cost_of(kept: JsonObject) -> float:
    cost = kept.get("cost_usd", 0.0)
    return float(cost) if isinstance(cost, int | float) and not isinstance(cost, bool) else 0.0


class ReplayEndedError(RuntimeError):
    """A replay that went past the last answer its journal kept."""

    def __init__(self, step: int, asked: Ask) -> None:
        """The error for the run asking to ``asked`` at ``step``, past the recording."""
        super().__init__(f"the recording ends at step {step}, where the run asked to {asked}")


@dataclass
class _Ended:
    """The runtime behind a replay: there is nothing past the journal."""

    journal: Journal

    async def speak(self, request: SpeakRequest) -> Reply:
        del request  # nothing past the journal is asked of anyone
        raise ReplayEndedError(self.journal.step, "speak")

    async def choose(self, request: ChooseRequest) -> Picked:
        del request  # nothing past the journal is asked of anyone
        raise ReplayEndedError(self.journal.step, "choose")

    async def summarize(self, request: SummaryRequest) -> Written:
        del request  # nothing past the journal is asked of anyone
        raise ReplayEndedError(self.journal.step, "summarize")


def replay(journal: Journal) -> "JournalRuntime":
    """A runtime that answers only from ``journal``, from its start, and asks nothing else."""
    journal.replayed = 0
    return JournalRuntime(_Ended(journal), journal)


async def _at_once() -> None:
    """Nothing to wait for: what is saved is kept as it is saved."""


@dataclass
class JournalRuntime:
    """A runtime that answers from ``journal`` while it can, then from ``inner``, keeping each."""

    inner: Runtime
    journal: Journal
    #: Called after each new answer is kept, to save the journal.
    saved: Callable[[], None] = lambda: None
    #: Awaited then, before the run goes on: once it is over, the answer outlives a crash.
    settled: Callable[[], Awaitable[None]] = _at_once

    @property
    def replaying(self) -> bool:
        """Whether answers are coming from the journal."""
        return self.journal.replaying

    async def speak(self, request: SpeakRequest) -> Reply:
        """The kept turn, else ``inner``'s, kept."""
        if self.journal.replaying:
            return reply_of(self._kept("speak"))
        try:
            reply = await self.inner.speak(request)
        except TurnFailedError as failed:
            await self._keep_failed("speak", failed)
            raise
        await self._keep("speak", reply_json(reply))
        return reply

    async def choose(self, request: ChooseRequest) -> Picked:
        """The kept pick, else ``inner``'s, kept."""
        if self.journal.replaying:
            kept = self._kept("choose")
            return Picked(str(kept.get("id", "")), _cost_of(kept))
        try:
            picked = await self.inner.choose(request)
        except TurnFailedError as failed:
            await self._keep_failed("choose", failed)
            raise
        await self._keep("choose", {"id": picked.id, "cost_usd": picked.cost_usd})
        return picked

    async def summarize(self, request: SummaryRequest) -> Written:
        """The kept summary, else ``inner``'s, kept."""
        if self.journal.replaying:
            kept = self._kept("summarize")
            return Written(str(kept.get("text", "")), _cost_of(kept))
        try:
            written = await self.inner.summarize(request)
        except TurnFailedError as failed:
            await self._keep_failed("summarize", failed)
            raise
        await self._keep("summarize", {"text": written.text, "cost_usd": written.cost_usd})
        return written

    def keep_timeout(self, timed_out: TimedOut) -> None:
        """Keep that this ran out, at this step."""
        self.journal.keep_timeout(timed_out)
        self.saved()

    def take_unanswered(self) -> float:
        """What ``inner`` paid for an answer it was stopped from giving."""
        return self.inner.take_unanswered() if isinstance(self.inner, CountsUnanswered) else 0.0

    def timed_out_here(self, timed_out: TimedOut) -> bool:
        """Whether this is what the journal has next; if so, it is passed."""
        if self.journal.timeout != timed_out:
            return False
        self.journal.pass_timeout()
        return True

    def _kept(self, asked: Ask) -> JsonObject:
        """The kept answer to ``asked``; a kept failure, or a timeout before one, is raised."""
        timed_out = self.journal.timeout
        if timed_out is not None:
            self.journal.pass_timeout()
            raise KeptTimeoutError(timed_out)
        kept = cast("JsonObject", self.journal.next(asked))
        failed = kept.get("failed")
        if isinstance(failed, str):
            raise TurnFailedError(failed, cost_usd=_cost_of(kept))
        return kept

    async def _keep_failed(self, asked: Ask, failed: TurnFailedError) -> None:
        """Keep ``failed`` as the answer to ``asked``."""
        await self._keep(asked, {"failed": failed.reason, "cost_usd": failed.cost_usd})

    async def _keep(self, asked: Ask, answer: JsonValue) -> None:
        self.journal.keep(asked, answer)
        self.saved()
        await self.settled()


__all__ = [
    "Journal",
    "JournalMismatchError",
    "JournalRuntime",
    "ReplayEndedError",
    "replay",
    "reply_json",
    "reply_of",
]
