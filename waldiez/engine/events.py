# SPDX-License-Identifier: Apache-2.0
"""What a run says while it runs: one event per turn, one per conversation's end.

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


Event = TurnEvent | EndEvent

#: Told each event as it happens.
Listener = Callable[[Event], Awaitable[None]]


__all__ = ["EndEvent", "Event", "Listener", "TurnEvent"]
