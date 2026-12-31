# SPDX-License-Identifier: Apache-2.0
"""One conversation's run on its AG2 channel: its state, and what the hub reports of it.

The engine (`waldiez.engine.ag2.engine`) opens a hub per conversation and follows
it through a `Feed`: each envelope the hub accepted, each turn that failed, the
channel's close. A `Run` holds what the engine keeps of the conversation as it
goes, as the native engine keeps it: the history, the context, the turns.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from ag2.network.channel import ChannelMetadata
from ag2.network.client.handlers import default_handler
from ag2.network.envelope import Envelope
from ag2.network.hub.listener import BaseHubListener
from ag2.network.rule import InboxBlock, LimitsBlock, Rule
from pydantic import JsonValue
from typing_extensions import override

from waldiez.engine.runtime import Entry
from waldiez.flow.model import Choose, Conversation, JsonObject, ToConversation
from waldiez.flow.templates import Names

from .detours import DetourConfig
from .models import Meter

if TYPE_CHECKING:
    from ag2.network.client import AgentClient

#: What a channel's own events are named (an invite, which a participant acks).
CHANNEL_EVENTS = "ag2.channel."


@dataclass(frozen=True)
class Failed:
    """A turn that raised, as the hub reported it."""

    problem: BaseException


class TurnLostError(RuntimeError):
    """A turn AG2 ended without a word: neither taken, nor reported as failed."""

    def __init__(self, who: str) -> None:
        """The error for a turn of ``who``."""
        super().__init__(f"{who}'s turn was cut off: AG2 gave neither a reply nor an error")


@dataclass(frozen=True)
class Closed:
    """The channel closed, with AG2's reason."""

    reason: str


def _cancellations() -> int:
    """How many cancellations this task was sent and has not dealt with."""
    return cast("asyncio.Task[object]", asyncio.current_task()).cancelling()


class Feed(BaseHubListener):
    """What the hub accepted on the run's channel, and the turns that failed, in order."""

    def __init__(self) -> None:
        """An empty feed, which the hub it is registered with fills."""
        super().__init__()
        self.items: asyncio.Queue[Envelope | Failed | Closed] = asyncio.Queue()
        #: How many it was ever given.
        self.count: int = 0
        self._cancelled: int = _cancellations()

    def put(self, item: Envelope | Failed | Closed) -> None:
        """One more of them."""
        self.count += 1
        self.items.put_nowait(item)

    async def next(self) -> Envelope | Failed | Closed:
        """The next of them, or the cancellation this task was sent and AG2 lost.

        AG2 opens a channel with ``asyncio.wait_for``, which on Python 3.11 drops a
        cancellation that comes with what it waits for: the conversation's deadline,
        sent once, would never end it.
        """
        if _cancellations() > self._cancelled:
            raise asyncio.CancelledError
        return await self.items.get()

    @override
    async def on_envelope_posted(self, envelope: Envelope, metadata: ChannelMetadata) -> None:
        """An envelope the hub accepted."""
        self.put(envelope)

    @override
    async def on_channel_event(
        self,
        channel_id: str,
        kind: str,
        payload: dict[str, object],
    ) -> None:
        """The channel closed (or expired: it is given no time to live, so it does not)."""
        if kind in {"closed", "expired"}:
            self.put(Closed(str(payload.get("reason", ""))))

    @override
    async def on_turn_failed(
        self, channel_id: str, agent_id: str, envelope_id: str, exc: BaseException
    ) -> None:
        """A turn that raised."""
        self.put(Failed(exc))


@dataclass(frozen=True)
class Detour:
    """The agent that stands for a sub-conversation in a channel, or for its picks."""

    #: The sub-conversation's id; `waldiez.engine.ag2.graph.CHOOSER` for the picks.
    conversation: str
    config: DetourConfig


@dataclass
class Run:
    """One conversation's run on its channel."""

    cid: str
    conv: Conversation
    depth: int
    #: The flow-level names every template sees (input, previous, results).
    base: JsonObject
    meter: Meter
    #: The conversation's context, as the latest turn left it.
    context: JsonObject
    #: The conversation as the native engine keeps it: the opening, each turn, each result.
    history: list[Entry] = field(default_factory=list[Entry])
    #: The participant each agent id stands for.
    pids: dict[str, str] = field(default_factory=dict[str, str])
    #: Each agent's name in the flow, by its id: the hub may have it under another.
    called: dict[str, str] = field(default_factory=dict[str, str])
    #: The sub-conversation each detour agent stands for, by its id.
    detours: dict[str, Detour] = field(default_factory=dict[str, Detour])
    #: The workflow's channel, once it is open.
    channel: str = ""
    turn: int = 0
    #: The last turn: who took it, and what it said.
    last: tuple[str, str] | None = None
    #: The latest turn's value (a structured reply's object, a function's return, else its text).
    value: JsonValue = ""
    #: Each speaker's latest value, for a ``participant`` result.
    latest: dict[str, JsonValue] = field(default_factory=dict[str, JsonValue])
    #: The sub-conversation running now, and the one its ``return_to`` calls next.
    inner: "Run | None" = None
    calling: ToConversation | Choose | None = None
    #: Each agent's client, by its id.
    clients: "dict[str, AgentClient]" = field(default_factory=dict[str, "AgentClient"])
    #: The turns given and not yet taken (`waldiez.engine.ag2.engine.Ag2Engine._give`).
    given: set[asyncio.Task[None]] = field(default_factory=set[asyncio.Task[None]])

    def names(self) -> Names:
        """The names in reach of a template rendered in this conversation now (native's)."""
        speaker, text = ("", "") if self.last is None else self.last
        return {**self.base, "context": self.context, "last": {"text": text, "speaker": speaker}}

    async def close(self) -> None:
        """Its turns not taken, stopped."""
        for task in self.given:
            _ = task.cancel()
        _ = await asyncio.gather(*self.given, return_exceptions=True)


def no_cap() -> Rule:
    """AG2's rule for an agent, its inbox with no cap: ``max_turns`` is what ends a run.

    An agent that never answers, as the start's, keeps in it all that is said.
    """
    return Rule(limits=LimitsBlock(inbox=InboxBlock(max_pending=0)))


async def ignored(_envelope: Envelope) -> None:
    """The start's handler: it takes no turn after the first."""


def bookkeeping(client: "AgentClient") -> Callable[[Envelope], Awaitable[None]]:
    """A participant's handler: the channel's own events as AG2 takes them, no turns."""

    async def handle(envelope: Envelope) -> None:
        if envelope.event_type.startswith(CHANNEL_EVENTS):
            await default_handler(envelope, client)

    return handle


__all__ = [
    "CHANNEL_EVENTS",
    "Closed",
    "Detour",
    "Failed",
    "Feed",
    "Run",
    "TurnLostError",
    "bookkeeping",
    "ignored",
    "no_cap",
]
