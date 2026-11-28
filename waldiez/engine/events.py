# SPDX-License-Identifier: Apache-2.0
"""What a run says while it runs.

In order: ``speaking`` when a participant's turn begins (a model call, a person
or an actor is being waited on), ``turn`` when it has been taken, ``end`` when a
conversation ends (a sub-conversation's too), and one ``done`` when the run is
over. A turn that fails has a ``speaking`` and no ``turn``: its conversation's
``end`` says why.

These are what the flow agent publishes on its own topic for the editor's live
canvas and wactorz's feed, and what the conformance fixtures expect a run to
produce, in order.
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
    event: Literal["speaking"] = "speaking"

    def to_json(self) -> JsonObject:
        """The event as published."""
        return {
            "event": self.event,
            "conversation": self.conversation,
            "depth": self.depth,
            "turn": self.turn,
            "speaker": self.speaker,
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
    event: Literal["end"] = "end"

    def to_json(self) -> JsonObject:
        """The event as published."""
        return {
            "event": self.event,
            "conversation": self.conversation,
            "depth": self.depth,
            "reason": self.reason,
            "outcome": self.outcome,
            "result": self.result,
            "context": dict(self.context),
        }


#: How a run ended: as its conversations did, or with an ``error`` that stopped it
#: (a model provider down, a bug), which only the agent running it can tell.
RunOutcome = Outcome | Literal["error"]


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
    event: Literal["done"] = "done"

    @classmethod
    def broken(cls, problem: Exception) -> "DoneEvent":
        """A run stopped by ``problem``."""
        return cls("error", None, f"{type(problem).__name__}: {problem}", None)

    def to_json(self) -> JsonObject:
        """The event as published."""
        return {
            "event": self.event,
            "outcome": self.outcome,
            "conversation": self.conversation,
            "reason": self.reason,
            "output": self.output,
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
