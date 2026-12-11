# SPDX-License-Identifier: Apache-2.0
"""What a run says while it runs.

In order: ``speaking`` when a participant's turn begins (a model call, a person
or an actor is being waited on), ``turn`` when it has been taken, ``end`` when a
conversation ends (a sub-conversation's too), and one ``done`` when the run is
over. A turn that fails has a ``speaking`` and no ``turn``: its conversation's
``end`` says why.

These are what the flow agent publishes on its own topic for the editor's live
canvas and wactorz's feed, and what the conformance fixtures expect a run to
produce, in order. A debug run also says ``paused``, with a snapshot, each time
it is held (`waldiez.engine.debug`); that one is the flow agent's, not the core's.

``cost_usd`` on ``speaking``, ``turn`` and ``end`` is what a conversation spent
since its previous event: choosing who speaks next comes on the ``speaking``
that follows, a turn on its ``turn``, and a summary, a failed turn's attempts
or a failed pick on the ``end``. Their sum is the run's cost, which ``done``
gives as ``total_cost_usd`` (None for a run that broke, when the agent says it).
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import JsonValue

from waldiez.flow.model import JsonObject, Outcome


@dataclass(frozen=True)
class SpeakingEvent:
    """A participant's turn began; a `TurnEvent` follows when it is taken."""

    conversation: str
    depth: int
    #: The number the turn will have.
    turn: int
    speaker: str
    #: What choosing this speaker cost.
    cost_usd: float = 0.0
    event: Literal["speaking"] = "speaking"

    def to_json(self) -> JsonObject:
        """The event as published (and as fixtures hold it, cost aside)."""
        return {
            "event": self.event,
            "conversation": self.conversation,
            "depth": self.depth,
            "turn": self.turn,
            "speaker": self.speaker,
            "cost_usd": self.cost_usd,
        }


@dataclass(frozen=True)
class TurnEvent:
    """A participant took a turn."""

    conversation: str
    #: 0 for a conversation of the sequence, one more per sub-conversation level.
    depth: int
    #: The turn's number in its conversation, from 1.
    turn: int
    speaker: str
    text: str
    cost_usd: float = 0.0
    event: Literal["turn"] = "turn"

    def to_json(self) -> JsonObject:
        """The event as published (and as fixtures hold it, cost aside)."""
        return {
            "event": self.event,
            "conversation": self.conversation,
            "depth": self.depth,
            "turn": self.turn,
            "speaker": self.speaker,
            "text": self.text,
            "cost_usd": self.cost_usd,
        }


@dataclass(frozen=True)
class EndEvent:
    """A conversation ended."""

    conversation: str
    depth: int
    reason: str
    outcome: Outcome
    result: JsonValue
    context: JsonObject
    #: What it spent since its last turn: its summary, a failed turn or pick.
    cost_usd: float = 0.0
    event: Literal["end"] = "end"

    def to_json(self) -> JsonObject:
        """The event as published (and as fixtures hold it, cost aside)."""
        return {
            "event": self.event,
            "conversation": self.conversation,
            "depth": self.depth,
            "reason": self.reason,
            "outcome": self.outcome,
            "result": self.result,
            "context": dict(self.context),
            "cost_usd": self.cost_usd,
        }


#: How a run ended: as its conversations did, with an ``error`` that stopped it
#: (a model provider down, a bug), or ``stopped`` by a person or its agent's stop
#: (a debug run); the last two only the agent running it can tell.
RunOutcome = Outcome | Literal["error", "stopped"]


@dataclass(frozen=True)
class DoneEvent:
    """The run is over: its last conversation ended, one of the sequence failed, or it broke.

    ``conversation`` and ``reason`` are that conversation's and how it ended
    (no conversation, and the error, when it broke); ``output`` is what the run
    gives back (the error output, on a failure; nothing, when it broke).
    """

    outcome: RunOutcome
    conversation: str | None
    reason: str
    output: JsonValue
    #: What the whole run cost: every event's ``cost_usd``; None when it broke.
    total_cost_usd: float | None = None
    event: Literal["done"] = "done"

    @classmethod
    def broken(cls, problem: Exception) -> "DoneEvent":
        """A run stopped by ``problem``."""
        return cls("error", None, f"{type(problem).__name__}: {problem}", None)

    @classmethod
    def stopped(cls, reason: str = "stopped") -> "DoneEvent":
        """A run stopped before it ended, and why: never resumed (a debug run, or one stopped)."""
        return cls("stopped", None, reason, None)

    def to_json(self) -> JsonObject:
        """The event as published (and as fixtures hold it, cost aside)."""
        return {
            "event": self.event,
            "outcome": self.outcome,
            "conversation": self.conversation,
            "reason": self.reason,
            "output": self.output,
            "total_cost_usd": self.total_cost_usd,
        }


Event = SpeakingEvent | TurnEvent | EndEvent | DoneEvent

#: Told each event as it happens.
Listener = Callable[[Event], Awaitable[None]]


__all__ = [
    "DoneEvent",
    "EndEvent",
    "Event",
    "Listener",
    "RunOutcome",
    "SpeakingEvent",
    "TurnEvent",
]
