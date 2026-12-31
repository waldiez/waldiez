# SPDX-License-Identifier: Apache-2.0
"""Who speaks next: what a conversation's ``route`` is given after each turn, and may return.

``route`` is a function of the turn just taken. It returns who speaks next, by id, or:

- `End`: the conversation is over.
- `Call`: another conversation runs, and its result is told in this one.
- `Pick`: a model, a person or chance picks the next.
"""

from collections.abc import Callable, Sequence
from copy import deepcopy
from dataclasses import dataclass
from typing import Generic, cast

from pydantic import JsonValue

from . import parts
from .parts import Chooser, End, JsonObject, M, Participant, Person, Worker
from .replies import NO_REPLY
from .runs import FINISHING, Run, Said, Talk, handing_off
from .templates import Names, as_text, find, json_equal, render, render_object, says

HANDOFF = "handoff"
FINISH = "finish"


@dataclass(frozen=True)
class Turn:
    """A turn just taken."""

    #: Who took it, by id.
    by: str
    text: str
    #: The flow's tools it called.
    tools: tuple[str, ...]
    #: The conversation's context, this turn's own writes in it.
    context: JsonObject
    #: The conversation's participants, in turn order.
    order: tuple[str, ...]
    #: What templates see.
    names: Names

    @property
    def following(self) -> str:
        """Who is after its speaker in turn order, the first after the last."""
        return self.order[(self.order.index(self.by) + 1) % len(self.order)]

    def says(self, text: str, *, exactly: bool = False, case_sensitive: bool = False) -> bool:
        """Whether it contains ``text``, or (``exactly``) is it, punctuation around it aside."""
        return says(self.text, text, equals=exactly, case_sensitive=case_sensitive)

    def called(self, tool: str) -> bool:
        """Whether its speaker called ``tool``."""
        return tool in self.tools

    def left(self, key: str, value: JsonValue) -> bool:
        """Whether the context has ``value`` at ``key``, a dotted path."""
        there, found = find(cast("JsonValue", self.context), key)
        return there and json_equal(found, value)

    def set(self, values: JsonObject) -> None:
        """Put ``values`` in the context, their templates filled in.

        As copies: ``{context}`` is the context itself, which cannot hold itself.
        """
        self.context.update(deepcopy(render_object(values, self.names)))


@dataclass(frozen=True)
class Call:
    """Run ``conversation``, post its result here, and go on to ``then``."""

    conversation: str
    #: What opens it, a template; by default, its own message.
    message: str | None = None
    #: The context key its result goes to.
    writes: str | None = None
    #: What comes after it; by default, whoever spoke last speaks again.
    then: "Next | None" = None


@dataclass(frozen=True)
class Pick:
    """The next speaker is picked ``among`` these, ``by`` a participant or a model, or at random."""

    among: Sequence[str]
    by: object = None
    #: What they are asked, a template.
    prompt: str | None = None


#: What comes after a turn.
Next = str | End | Call | Pick


@dataclass(frozen=True, kw_only=True)
class Conversation(parts.Conversation[M], Generic[M]):
    """Participants taking turns until something ends it."""

    #: Who speaks first.
    start: str
    #: Who speaks after each turn, or what else comes then.
    route: Callable[[Turn], Next]
    #: The most turns it takes.
    max_turns: int


# ── a turn ────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Exit:
    """A tool that ends the turn of a model that calls it, rather than giving it a result."""

    name: str
    description: str
    #: The JSON Schema of its arguments.
    parameters: JsonObject


@dataclass(frozen=True)
class Taken:
    """What a turn came to."""

    value: JsonValue
    #: The flow's tools it called.
    tools: tuple[str, ...] = ()
    #: Who it handed off to, or whether it ended the conversation.
    to: str | None = None
    finish: bool = False

    @classmethod
    def by_exit(cls, text: str, tools: tuple[str, ...], left: tuple[str, JsonObject]) -> "Taken":
        """A turn saying ``text`` that a model ended with the `Exit` it ``left`` by."""
        name, arguments = left
        if name == FINISH:
            return cls(text, tools, finish=True)
        return cls(text, tools, to=str(arguments["to"]))


def exits_of(talk: Talk[M], speaker: Chooser) -> list[Exit]:
    """The tools the model of ``speaker`` hands off with, or ends the conversation."""
    people = talk.conversation.participants
    to = {pid: people[pid] for pid in speaker.handoffs if pid in people}
    exits: list[Exit] = []
    if to != {}:
        exits.append(Exit(HANDOFF, *handing_off(to)))
    if speaker.finish:
        exits.append(Exit(FINISH, FINISHING, {"type": "object", "properties": {}}))
    return exits


async def without_model(run: Run[M], talk: Talk[M], part: Participant) -> Taken:
    """The turn of a `Person` or a `Worker`."""
    if isinstance(part, Worker):
        value = await part.work(talk.names(), talk.said[-1].text)
        return Taken("" if value is None else value, part.tools)
    person = cast("Person", part)
    to = [pid for pid in person.handoffs if pid in talk.conversation.participants]
    answer = await run.person(talk, person, to)
    return Taken(answer.text, to=answer.to, finish=answer.finish)


async def keep(run: Run[M], talk: Talk[M], pid: str, taken: Taken) -> Turn:
    """The turn ``taken`` by ``pid``, kept and told, as a route is given it."""
    conversation = talk.conversation
    writes = conversation.participants[pid].writes
    if writes is not None:
        talk.context[writes] = taken.value
    await run.taken(talk, pid, taken.value)
    order = tuple(conversation.participants)
    return Turn(pid, as_text(taken.value), taken.tools, talk.context, order, talk.names())


def over(run: Run[M], talk: Talk[M], max_turns: int) -> End | None:
    """Why no further turn may be taken, if so."""
    if talk.turn >= max_turns:
        return End("max_turns", talk.conversation.max_turns_outcome)
    return End("max_run_turns", "failure") if run.used_up else None


async def call(run: Run[M], talk: Talk[M], called: Call) -> End | None:
    """Run the conversation ``called`` and tell its result in ``talk``: its end, if it failed."""
    message = called.message
    opening = None if message is None else as_text(render(message, talk.names()))
    cid = called.conversation
    result, end = await run.converse(cid, talk.base, opening, talk)
    name = run.flow.conversations[cid].name
    talk.said.append(Said(as_text(result), cid if name is None else name))
    if called.writes is not None:
        talk.context[called.writes] = result
    return End(f"{cid}: {end.reason}", "failure") if end.outcome == "failure" else None


def seen_by(pid: str, said: Sequence[Said], voices: frozenset[str]) -> list[dict[str, object]]:
    """The conversation as participant ``pid``'s model reads it: its own turns, and the others'.

    Messages of one side in a row are one, and the last is never its own: some providers
    take no other conversation. ``voices`` are the names of all who may speak (`Said.quoted`).
    """
    sides: list[tuple[str, list[str]]] = []
    for message in said:
        mine = message.by == pid
        words = message.text if message.text.strip() != "" else NO_REPLY
        text = words if mine else message.quoted(voices, words)
        role = "assistant" if mine else "user"
        if sides != [] and sides[-1][0] == role:
            sides[-1][1].append(text)
        else:
            sides.append((role, [text]))
    if sides[-1][0] == "assistant":
        sides.append(("user", ["(Your turn.)"]))
    return [{"role": role, "content": "\n\n".join(texts)} for role, texts in sides]


__all__ = [
    "Call",
    "Conversation",
    "Exit",
    "Next",
    "Pick",
    "Taken",
    "Turn",
    "call",
    "exits_of",
    "keep",
    "over",
    "seen_by",
    "without_model",
]
