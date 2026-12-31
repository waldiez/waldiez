# SPDX-License-Identifier: Apache-2.0
"""What the routing core asks of whoever makes the turns.

The core decides who speaks and when a conversation ends; a `Runtime` makes
each turn happen: a model call, a question to the operator, a tool, an ask
to another actor. Keeping the two apart is what lets one routing core serve
the native engine, a scripted test runtime, and the replay of a saved run
(`waldiez.engine.journal`).

Every request carries the names a template may use where it is rendered
(`waldiez.flow.templates`), so a runtime renders prompts itself and the core
never needs to know which participant kind reads which field. Every answer
carries what it cost (a turn, a pick, a summary, and a turn that failed), so
the run's events can say all of it.
"""

from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

from pydantic import JsonValue

from waldiez.flow.model import ByModel, ByParticipant, Participant, Summary
from waldiez.flow.templates import Names

#: Who a history entry is from: a participant, the opening message, or a
#: sub-conversation's result posted back.
EntryKind = Literal["start", "turn", "result"]


@dataclass(frozen=True)
class Entry:
    """One message in a conversation's transcript."""

    kind: EntryKind
    #: The participant for a turn; the conversation id for a result; "" for the start.
    speaker: str
    text: str


@dataclass(frozen=True)
class Reply:
    """What a turn produced."""

    text: str
    #: The turn's value for `writes` when it is not the text: a structured
    #: reply's object (the core checks it against the ``response_schema``, and
    #: the text is that object as JSON), a tool's return.
    value: JsonValue = None
    #: The participant an engine-made handoff tool was called for.
    handoff: str | None = None
    #: Whether the engine-made finish tool was called.
    finish: bool = False
    #: Ordinary tools called during the turn, by tool id (for `tool_called`).
    tools: tuple[str, ...] = ()
    cost_usd: float = 0.0


@dataclass(frozen=True)
class SpeakRequest:
    """Make one participant's turn."""

    conversation: str
    participant_id: str
    participant: Participant
    history: tuple[Entry, ...]
    names: Names
    #: Participants this one may hand off to here (its `handoffs.to` that are
    #: in this conversation), and whether it may finish it.
    handoffs: tuple[str, ...] = ()
    can_finish: bool = False


@dataclass(frozen=True)
class ChooseRequest:
    """Pick the next speaker among ``among``, by a model or a coordinator participant."""

    conversation: str
    among: tuple[str, ...]
    by: ByModel | ByParticipant
    #: Each candidate's description, which is what a model choosing reads.
    descriptions: dict[str, str]
    prompt: str | None
    history: tuple[Entry, ...]
    names: Names


@dataclass(frozen=True)
class SummaryRequest:
    """Write a conversation's result as a summary."""

    conversation: str
    summary: Summary
    history: tuple[Entry, ...]
    names: Names


@dataclass(frozen=True)
class Picked:
    """A speaker picked, and what picking cost."""

    id: str
    cost_usd: float = 0.0


@dataclass(frozen=True)
class Written:
    """A summary written, and what writing it cost."""

    text: str
    cost_usd: float = 0.0


class TurnFailedError(Exception):
    """A turn the runtime could not make: the conversation fails, saying ``reason``.

    For what a flow cannot go on without and a run can report: a person who
    did not answer in time, an actor that is missing or answered with an error.
    Anything else a runtime raises (a model provider down, a bug) ends the run
    as an error instead.
    """

    def __init__(self, reason: str, *, cost_usd: float = 0.0) -> None:
        """Carry the ``reason`` the conversation fails with, and what the attempt cost."""
        super().__init__(reason)
        self.reason: str = reason
        self.cost_usd: float = cost_usd

    @classmethod
    def no_answer(cls, who: str, timeout_s: float | None) -> "TurnFailedError":
        """A person who did not answer (within ``timeout_s``)."""
        waited = "" if timeout_s is None else f" within {timeout_s:g}s"
        return cls(f"{who} did not answer{waited}")

    @classmethod
    def still_calling(cls, who: str, rounds: int, cost_usd: float = 0.0) -> "TurnFailedError":
        """A model that goes on calling tools, and never says anything."""
        why = f"{who} was still calling tools at its {rounds}th reply, and gave no answer"
        return cls(why, cost_usd=cost_usd)

    @classmethod
    def tool_failed(cls, who: str, problem: Exception) -> "TurnFailedError":
        """A `function` participant whose tool failed."""
        return cls(f"{who}: {problem}")

    @classmethod
    def actor_silent(cls, who: str, actor: str) -> "TurnFailedError":
        """An actor that did not answer in time."""
        return cls(f"{who}: {actor!r} did not answer in time")

    @classmethod
    def actor_failed(cls, who: str, actor: str, problem: Exception) -> "TurnFailedError":
        """An actor that is missing, not taking tasks, or answered with an error."""
        return cls(f"{who}: {actor!r}: {problem}")


@dataclass(frozen=True)
class TimedOut:
    """A ``timeout_s`` that ran out: whose, and on the conversation or on writing its summary."""

    conversation: str
    depth: int
    summary: bool = False
    #: What had been paid for the answer it cut off.
    cost_usd: float = field(default=0.0, compare=False)


class KeptTimeoutError(Exception):
    """What was asked was never answered when the run was first made: ``timed_out`` came first."""

    def __init__(self, timed_out: TimedOut) -> None:
        """Carry the timeout, which the core ends that conversation by."""
        super().__init__(f"{timed_out.conversation} timed out here")
        self.timed_out: TimedOut = timed_out


@runtime_checkable
class KeepsTimeouts(Protocol):
    """A runtime that keeps when a run's conversations timed out, so a replay ends them there.

    What it is asked may then raise `KeptTimeoutError`.
    """

    def keep_timeout(self, timed_out: TimedOut) -> None:
        """Keep that this ran out now."""
        ...

    def timed_out_here(self, timed_out: TimedOut) -> bool:
        """Whether this is what came next when the run was first made; if so, it is passed."""
        ...


@runtime_checkable
class CountsUnanswered(Protocol):
    """A runtime that knows what it paid for an answer it was stopped from giving."""

    def take_unanswered(self) -> float:
        """What was paid for it since the last take."""
        ...


class Runtime(Protocol):
    """Makes turns, choices and summaries for the routing core."""

    async def speak(self, request: SpeakRequest) -> Reply:
        """The turn of ``request.participant_id``."""
        ...

    async def choose(self, request: ChooseRequest) -> Picked:
        """The id picked among ``request.among`` (checked by the core, never trusted)."""
        ...

    async def summarize(self, request: SummaryRequest) -> Written:
        """The conversation's result, summarized."""
        ...


__all__ = [
    "ChooseRequest",
    "CountsUnanswered",
    "Entry",
    "EntryKind",
    "KeepsTimeouts",
    "KeptTimeoutError",
    "Picked",
    "Reply",
    "Runtime",
    "SpeakRequest",
    "SummaryRequest",
    "TimedOut",
    "TurnFailedError",
    "Written",
]
