# SPDX-License-Identifier: Apache-2.0
"""Debug runs: where a run may pause, what it shows while paused, and breakpoints.

The routing core calls its `Debugger`, when it has one, at each `Stop` of a
run: a conversation starting, a turn about to be taken, a transition taken
(before its ``set`` and target), and a conversation ended (its result
written). The debugger decides whether to pause there and, if it does, holds
the run until it is told to go on. While it is held, the run can be looked at
(`RunView.snapshot`) and asked whether a condition holds (`RunView.holds`).

A pause is not counted against any conversation's ``timeout_s``: the core
moves every open deadline on by the time the run was held. A person's or an
actor's own timeout is the runtime's, and a pause never falls inside one.

`Stepper` is the debugger a debug run is given: step mode pauses at every
stop, and breakpoints pause where they match (`Breakpoint`). Breakpoints come
as JSON (`breakpoint_of`), checked against the flow, as a control command
would send them.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Annotated, ClassVar, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter, ValidationError

from waldiez.flow.model import Condition, Flow, JsonObject

from .runtime import Entry

StopKind = Literal["start", "turn", "transition", "end"]
#: What a stepped run is told: go to its next stop, to its end, or stop at the next stop again.
Action = Literal["step", "go", "pause"]


@dataclass(frozen=True)
class Stop:
    """Where a run is: what is about to happen, in which conversation."""

    kind: StopKind
    conversation: str
    depth: int
    #: The turns the conversation has taken.
    turn: int
    #: Who is about to speak (a turn), or who just spoke (a transition, an end).
    speaker: str
    #: How it came to this: what chose the speaker, or how the conversation ended.
    why: str
    #: The transition about to be taken (a transition), its id.
    transition: str | None = None

    def to_json(self) -> JsonObject:
        """The stop as published."""
        return {
            "kind": self.kind,
            "conversation": self.conversation,
            "depth": self.depth,
            "turn": self.turn,
            "speaker": self.speaker,
            "why": self.why,
            "transition": self.transition,
        }


@dataclass(frozen=True)
class OpenConversation:
    """One conversation of a paused run, as it stands."""

    conversation: str
    depth: int
    turn: int
    speaker: str
    context: JsonObject
    history: tuple[Entry, ...]

    def to_json(self, *, history: bool = True) -> JsonObject:
        """The conversation as published; without its history, if not ``history``."""
        found: JsonObject = {
            "conversation": self.conversation,
            "depth": self.depth,
            "turn": self.turn,
            "speaker": self.speaker,
            "context": dict(self.context),
        }
        if history:
            found["history"] = [
                {"kind": e.kind, "speaker": e.speaker, "text": e.text} for e in self.history
            ]
        return found


@dataclass(frozen=True)
class Snapshot:
    """A paused run: where it is, and every conversation open in it, outermost first."""

    stop: Stop
    open: tuple[OpenConversation, ...]
    #: What the run has spent so far.
    spent_usd: float

    def to_json(self, *, histories: bool = True) -> JsonObject:
        """The snapshot as published; without the conversations' histories, if not ``histories``."""
        return {
            "stop": self.stop.to_json(),
            "open": [c.to_json(history=histories) for c in self.open],
            "spent_usd": self.spent_usd,
        }

    def to_event(self) -> JsonObject:
        """The pause as one of the run's events: ``paused``, without the histories.

        Each turn of them was told as it was taken.
        """
        return {"event": "paused", **self.to_json(histories=False)}


class RunView(Protocol):
    """A run held at a stop, as its debugger sees it."""

    def snapshot(self) -> Snapshot:
        """Where the run is, and what it holds."""
        ...

    def holds(self, condition: Condition) -> bool:
        """Whether ``condition`` holds in the conversation at the stop, as routing reads it."""
        ...


class Debugger(Protocol):
    """Told of every stop of a run; returns when the run may go on."""

    async def stop(self, at: Stop, run: RunView, /) -> None:
        """Hold the run at ``at`` for as long as it should be held."""
        ...


# ── breakpoints ───────────────────────────────────────────────────────────────


class _Breakpoint(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)


class OnParticipant(_Breakpoint):
    """Before ``participant`` speaks, in any conversation."""

    on: Literal["participant"]
    participant: str

    def matches(self, at: Stop, _run: RunView) -> bool:
        """Whether the run should pause at ``at``."""
        return at.kind == "turn" and at.speaker == self.participant


class OnTransition(_Breakpoint):
    """When ``conversation``'s transition ``transition`` is taken."""

    on: Literal["transition"]
    conversation: str
    transition: str

    def matches(self, at: Stop, _run: RunView) -> bool:
        """Whether the run should pause at ``at``."""
        return (
            at.kind == "transition"
            and at.conversation == self.conversation
            and at.transition == self.transition
        )


class OnConversation(_Breakpoint):
    """When ``conversation`` starts, or ends."""

    on: Literal["conversation"]
    conversation: str
    at: Literal["start", "end"] = "start"

    def matches(self, at: Stop, _run: RunView) -> bool:
        """Whether the run should pause at ``at``."""
        return at.kind == self.at and at.conversation == self.conversation


class OnCondition(_Breakpoint):
    """Before a turn, when ``condition`` holds (in ``conversation``, or any)."""

    on: Literal["condition"]
    condition: Condition
    conversation: str | None = None

    def matches(self, at: Stop, run: RunView) -> bool:
        """Whether the run should pause at ``at``."""
        if at.kind != "turn" or self.conversation not in {None, at.conversation}:
            return False
        return run.holds(self.condition)


Breakpoint = Annotated[
    OnParticipant | OnTransition | OnConversation | OnCondition, Field(discriminator="on")
]
_BREAKPOINT: TypeAdapter[Breakpoint] = TypeAdapter(Breakpoint)


class BreakpointError(ValueError):
    """A breakpoint that cannot be set on this flow."""

    @classmethod
    def unreadable(cls, problem: ValidationError) -> "BreakpointError":
        """A breakpoint that is not one, with what is wrong."""
        found = "; ".join(f"{_where(e['loc'])}: {e['msg']}" for e in problem.errors())
        return cls(f"not a breakpoint: {found}")

    @classmethod
    def no_participant(cls, pid: str) -> "BreakpointError":
        """A breakpoint naming a participant the flow does not have."""
        return cls(f"the flow has no participant {pid!r}")

    @classmethod
    def no_conversation(cls, cid: str) -> "BreakpointError":
        """A breakpoint naming a conversation the flow does not have."""
        return cls(f"the flow has no conversation {cid!r}")

    @classmethod
    def no_transition(cls, cid: str, tid: str) -> "BreakpointError":
        """A breakpoint naming a transition its conversation does not have."""
        return cls(f"the flow has no transition '{cid}/{tid}'")


def _where(loc: tuple[int | str, ...]) -> str:
    """Where in a breakpoint a problem is: its dotted path, or ``/`` for the whole."""
    return "/" if loc == () else ".".join(map(str, loc))


def breakpoint_of(data: JsonValue, flow: Flow) -> Breakpoint:
    """The breakpoint ``data`` describes, for ``flow`` (`BreakpointError` if it cannot be)."""
    try:
        found = _BREAKPOINT.validate_python(data)
    except ValidationError as problem:
        raise BreakpointError.unreadable(problem) from None
    if isinstance(found, OnParticipant) and found.participant not in flow.participants:
        raise BreakpointError.no_participant(found.participant)
    conversation = None if isinstance(found, OnParticipant) else found.conversation
    if conversation is not None and conversation not in flow.conversations:
        raise BreakpointError.no_conversation(conversation)
    if isinstance(found, OnTransition) and found.transition not in {
        t.id for t in flow.conversations[found.conversation].routing.transitions
    }:
        raise BreakpointError.no_transition(found.conversation, found.transition)
    return found


# ── the stepper ───────────────────────────────────────────────────────────────


@dataclass
class Stepper:
    """Pauses a run at every stop while stepping, and at breakpoints while going.

    It starts stepping, so a debug run is held at its first stop. `step` lets
    it go to the next stop, `go` to the next breakpoint, and `pause` makes it
    stop at the next stop again. ``on_pause`` is told each pause, with the
    snapshot (to publish it); `paused` is that snapshot while the run is held.
    """

    breakpoints: list[Breakpoint] = field(default_factory=list[Breakpoint])
    stepping: bool = True
    on_pause: Callable[[Snapshot], Awaitable[None]] | None = None
    paused: Snapshot | None = field(default=None, init=False)
    _resume: asyncio.Event = field(default_factory=asyncio.Event, init=False)

    async def stop(self, at: Stop, run: RunView, /) -> None:
        """Hold the run here when stepping or at a breakpoint, until `step` or `go`."""
        if not self.stepping and not any(b.matches(at, run) for b in self.breakpoints):
            return
        self.paused = run.snapshot()
        self._resume.clear()
        if self.on_pause is not None:
            await self.on_pause(self.paused)
        try:
            _ = await self._resume.wait()
        finally:
            self.paused = None

    def step(self) -> None:
        """Go on to the next stop."""
        self.stepping = True
        self._resume.set()

    def go(self) -> None:
        """Go on to the next breakpoint, or the end."""
        self.stepping = False
        self._resume.set()

    def pause(self) -> None:
        """Stop at the next stop."""
        self.stepping = True

    def tell(self, action: Action) -> None:
        """Do ``action``, as a view's message or a typed answer says it."""
        if action == "step":
            self.step()
        elif action == "go":
            self.go()
        else:
            self.pause()


__all__ = [
    "Action",
    "Breakpoint",
    "BreakpointError",
    "Debugger",
    "OnCondition",
    "OnConversation",
    "OnParticipant",
    "OnTransition",
    "OpenConversation",
    "RunView",
    "Snapshot",
    "Stepper",
    "Stop",
    "StopKind",
    "breakpoint_of",
]
