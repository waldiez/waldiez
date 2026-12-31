# SPDX-License-Identifier: Apache-2.0
"""A run of a flow: its conversations one after the other, and what surrounds their turns.

Who speaks when is each framework's own (`Flow.take_turns`). Here is the rest: a
conversation's deadline, its end and its result, a person's turn, a pick of the next
speaker, and what a run gives back.

What happens is told as events, JSON objects: ``turn``, ``end`` (of a
conversation) and one ``done``.
"""

import asyncio
import random
import re
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Generic, cast

from pydantic import JsonValue

from .kept import for_a_run
from .parts import (
    Ask,
    Conversation,
    End,
    InputError,
    JsonObject,
    M,
    ModelSpeaker,
    Participant,
    Person,
    Question,
    Summary,
    TurnFailedError,
    Worker,
)
from .replies import REPLY_RETRIES, schema_problems
from .templates import Names, as_text, render, render_object
from .terminal import Terminal

#: Told each event as it happens.
Listen = Callable[[JsonObject], Awaitable[None]]

HAND_OFF_TO = "Hand off to {}"
FINISH = "Finish"


async def unheard(_event: JsonObject) -> None:
    """Listen to nothing."""


@dataclass(frozen=True)
class Flow(ABC, Generic[M]):
    """Conversations run one after the other, each seeing what those before it gave."""

    name: str
    conversations: Mapping[str, Conversation[M]]
    #: The ones a run goes through, in order (the others are called by these).
    sequence: tuple[str, ...]
    #: What a run gives back, a template.
    output: JsonObject
    #: The most turns a run takes, in all its conversations.
    max_turns: int | None = None
    #: The JSON Schema of a run's input.
    input_schema: JsonObject | None = None

    async def run(
        self, given: JsonObject, listen: Listen = unheard, ask: Ask | None = None
    ) -> JsonObject:
        """One run on the input ``given``: its ``done`` event, with the ``output``.

        ``listen`` is told each event. ``ask`` asks the people in it (by default, at the
        terminal).
        """
        self.check(given)
        async with for_a_run():
            return await Run(self, listen, Terminal().ask if ask is None else ask).go(given)

    def check(self, given: JsonObject) -> None:
        """Raise `InputError` for a ``given`` that does not match the ``input_schema``."""
        problems: list[str] = []
        if self.input_schema is not None:
            problems = schema_problems(self.input_schema, given)
        if problems != []:
            raise InputError(problems)

    @property
    def voices(self) -> frozenset[str]:
        """The names of all who speak in it: its participants, and its conversations' results."""
        named = {cid if c.name is None else c.name for cid, c in self.conversations.items()}
        people = [p for c in self.conversations.values() for p in c.participants.values()]
        return frozenset(named | {p.known_as for p in people})

    @abstractmethod
    async def take_turns(self, run: "Run[M]", talk: "Talk[M]") -> End:
        """The turns of ``talk``, until something ends it."""

    @abstractmethod
    async def complete(self, model: M, prompt: str, text: str) -> str:
        """What ``model`` says to ``text``, told ``prompt``."""


@dataclass(frozen=True)
class Said:
    """A message of a conversation."""

    text: str
    #: Who said it, as others read it; "" for the message that opened it.
    name: str = ""
    #: The participant; "" for a message that is not a turn.
    by: str = ""

    def quoted(self, voices: frozenset[str], text: str | None = None) -> str:
        """The message, or ``text`` for it, as others read it: no line of it reads as another's.

        ``voices`` are the names of all who may speak.
        """
        said = apart(self.text if text is None else text, voices - {self.name})
        return said if self.name == "" else f"{self.name}: {said}"


@lru_cache(maxsize=256)
def _opening(names: frozenset[str]) -> re.Pattern[str]:
    any_name = "|".join(re.escape(name) for name in sorted(names))
    return re.compile(rf"^(?=[^\w\n]*(?:{any_name})[^\w\n]*:)", re.IGNORECASE | re.MULTILINE)


def apart(text: str, names: frozenset[str]) -> str:
    """``text``, each line of it that begins as one of ``names`` speaking marked as quoted."""
    known = frozenset(name for name in names if name.strip() != "")
    return text if len(known) == 0 or ":" not in text else _opening(known).sub("> ", text)


@dataclass
class Talk(Generic[M]):
    """One conversation as it goes."""

    cid: str
    conversation: Conversation[M]
    depth: int
    #: What templates see besides the conversation itself.
    base: JsonObject
    context: JsonObject
    said: list[Said] = field(default_factory=list[Said])
    turn: int = 0
    #: The last turn, as templates see it, and its value; each participant's latest value.
    last: JsonObject | None = None
    value: JsonValue = ""
    latest: dict[str, JsonValue] = field(default_factory=dict[str, JsonValue])
    #: The sub-conversation running now.
    inner: "Talk[M] | None" = None
    #: The names of all who speak in the flow, sub-conversations too.
    voices: frozenset[str] = frozenset()

    def names(self) -> Names:
        """What a template sees now."""
        # Before the first turn there is none to read: ``{last.text}`` is empty, never None.
        last: JsonObject = {"text": "", "speaker": ""} if self.last is None else self.last
        return {**self.base, "context": self.context, "last": last}

    def transcript(self) -> str:
        """The whole conversation, as someone outside it reads it."""
        return "\n\n".join(message.quoted(self.voices) for message in self.said)


@dataclass(frozen=True)
class Answer:
    """A person's turn: what they said, or where they sent the conversation."""

    text: str
    to: str | None = None
    finish: bool = False


@dataclass
class SoFar:
    """What the conversations of a run came to, so far."""

    given: JsonObject
    results: JsonObject = field(default_factory=dict[str, JsonValue])
    #: The last one, its result and how it ended.
    cid: str = ""
    previous: JsonValue = None
    end: End = field(default_factory=lambda: End("no_route"))


@dataclass
class Run(Generic[M]):
    """One run of ``flow``, telling ``listen`` what happens and asking people with ``ask``."""

    flow: Flow[M]
    listen: Listen
    ask: Ask
    rng: random.Random = field(default_factory=random.Random)
    #: The turns taken, in all the run's conversations.
    turns: int = 0

    async def go(self, given: JsonObject) -> JsonObject:
        """The whole run on ``given``: its ``done`` event."""
        so_far = SoFar(given)
        for cid in self.flow.sequence:
            if not await self.next(so_far, cid):
                break
        return await self.done(so_far)

    async def next(self, so_far: "SoFar", cid: str) -> bool:
        """Conversation ``cid`` after those ``so_far``: whether the run goes on."""
        base: JsonObject = {"input": so_far.given, "results": dict(so_far.results)}
        base["previous"] = {"result": so_far.previous}
        result, end = await self.converse(cid, base)
        so_far.cid, so_far.end = cid, end
        if end.outcome == "failure":
            return False
        so_far.results[cid] = so_far.previous = result
        return True

    async def done(self, so_far: "SoFar") -> JsonObject:
        """The run's ``done`` event, told: what its conversations came to."""
        cid, end, previous = so_far.cid, so_far.end, so_far.previous
        if end.outcome == "failure":
            error: JsonObject = {"conversation": cid, "reason": end.reason}
            output: JsonObject = {"error": error}
        else:
            names: JsonObject = {"input": so_far.given, "results": so_far.results}
            names["result"] = previous
            names["previous"] = {"result": previous}
            output = render_object(self.flow.output, names)
        done: JsonObject = {
            "event": "done",
            "outcome": end.outcome,
            "conversation": cid,
            "reason": end.reason,
            "output": output,
        }
        await self.listen(done)
        return done

    @property
    def used_up(self) -> bool:
        """Whether the run has taken all the turns it may."""
        return self.flow.max_turns is not None and self.turns >= self.flow.max_turns

    # ── one conversation ──────────────────────────────────────────────────────

    async def converse(
        self,
        cid: str,
        base: JsonObject,
        message: str | None = None,
        within: Talk[M] | None = None,
    ) -> tuple[JsonValue, End]:
        """Conversation ``cid`` to its end: its result, and how it ended.

        ``message`` opens it in place of its own; ``within`` is the one that called it.
        """
        conv = self.flow.conversations[cid]
        talk = Talk(cid, conv, 0 if within is None else within.depth + 1, base, dict(conv.context))
        talk.voices = self.flow.voices
        opening = as_text(render(conv.message, talk.names())) if message is None else message
        talk.said.append(Said(opening))
        if within is not None:
            within.inner = talk
        deadline = asyncio.timeout(conv.timeout_s)
        try:
            async with deadline:
                end = await self.flow.take_turns(self, talk)
        except TurnFailedError as failed:
            end = End(str(failed), "failure")
        except TimeoutError:
            if not deadline.expired():  # not this conversation's own
                raise
            end = End("timeout")
        if within is not None:
            within.inner = None
        return await self._end(talk, end)

    async def _end(self, talk: Talk[M], end: End) -> tuple[JsonValue, End]:
        """Tell how ``talk`` ended, after the sub-conversation its deadline cut off, if any."""
        if talk.inner is not None:
            _ = await self._end(talk.inner, end)
        result: JsonValue = ""
        deadline = asyncio.timeout(talk.conversation.timeout_s)
        try:
            async with deadline:
                result = await self._result(talk)
        except TimeoutError:
            if not deadline.expired():
                raise
            end = End("the summary took longer than timeout_s", "failure")
        event: JsonObject = {
            "event": "end",
            "conversation": talk.cid,
            "depth": talk.depth,
            "reason": end.reason,
            "outcome": end.outcome,
            "result": result,
            "context": dict(talk.context),
        }
        await self.listen(event)
        return result, end

    async def _result(self, talk: Talk[M]) -> JsonValue:
        wanted = talk.conversation.result
        if wanted is None:
            return talk.value
        if isinstance(wanted, Summary):
            prompt = as_text(render(wanted.prompt, talk.names()))
            return await self.flow.complete(wanted.model, prompt, talk.transcript())
        return talk.latest.get(wanted, "")

    async def taken(self, talk: Talk[M], pid: str, value: JsonValue) -> None:
        """A turn of participant ``pid``, worth ``value``: kept, and told."""
        self.turns += 1
        talk.turn += 1
        text = as_text(value)
        talk.last = {"text": text, "speaker": pid}
        talk.value = talk.latest[pid] = value
        talk.said.append(Said(text, talk.conversation.participants[pid].known_as, pid))
        event: JsonObject = {
            "event": "turn",
            "conversation": talk.cid,
            "depth": talk.depth,
            "turn": talk.turn,
            "speaker": pid,
            "text": text,
        }
        await self.listen(event)

    # ── people, and picks ─────────────────────────────────────────────────────

    async def person(self, talk: Talk[M], part: Person, to: Sequence[str]) -> Answer:
        """The turn of ``part``, who may hand off to one of ``to``."""
        people = talk.conversation.participants
        ends = {HAND_OFF_TO.format(people[p].known_as): Answer("", to=p) for p in to}
        if part.finish:
            ends[FINISH] = Answer("", finish=True)
        text = (
            f"Your turn as {part.name}."
            if part.prompt is None
            else as_text(render(part.prompt, talk.names()))
        )
        said = await self._asked(talk, part, text, (*part.options, *ends))
        return ends[said] if said in ends and said not in part.options else Answer(said)

    async def _asked(self, talk: Talk[M], who: Person, text: str, options: tuple[str, ...]) -> str:
        """What ``who`` answered; one who does not in time fails the turn."""
        question = Question(text, options, talk.said[-1].quoted(talk.voices), who.timeout_s)
        try:
            return (await self.ask(question)).strip()
        except TimeoutError:
            raise TurnFailedError.no_answer(who.name, who.timeout_s) from None

    async def pick(
        self,
        talk: Talk[M],
        among: Sequence[str],
        by: Participant | M | None = None,
        prompt: str | None = None,
    ) -> str:
        """Who speaks next, one of ``among``: picked ``by`` a participant or a model, or at random.

        A pick of anyone else fails the conversation.
        """
        asked = None if prompt is None else as_text(render(prompt, talk.names()))
        if by is None:
            who = self.rng.choice(among)
        elif isinstance(by, Worker):
            who = as_text(await by.work(talk.names(), talk.said[-1].text, among)).strip()
        elif isinstance(by, Person):
            who = await self._persons_pick(talk, by, among, asked)
        else:
            who = await self._models_pick(talk, by, among, asked)
        if who not in among:
            raise TurnFailedError.bad_pick(who, among)
        return who

    async def _persons_pick(
        self, talk: Talk[M], by: Person, among: Sequence[str], asked: str | None
    ) -> str:
        people = talk.conversation.participants
        ids = {people[pid].known_as: pid for pid in among}
        listed = _listed({name: people[pid] for name, pid in ids.items()})
        text = f"{'Who speaks next?' if asked is None else asked}\n\n{listed}"
        name = await self._asked(talk, by, text, tuple(ids))
        return ids.get(name, name)

    async def _models_pick(
        self, talk: Talk[M], by: Participant | M, among: Sequence[str], asked: str | None
    ) -> str:
        prompts: list[str] = []
        model = cast("M", by)
        if isinstance(by, ModelSpeaker):
            speaker = cast("ModelSpeaker[M]", by)
            model = speaker.model
            prompts = [as_text(render(p, talk.names())) for p in speaker.prompts]
        if asked is not None:
            prompts.append(asked)
        listed = _listed({pid: talk.conversation.participants[pid] for pid in among})
        prompts += [
            f"You pick who speaks next in this conversation. The candidates:\n{listed}",
            "Reply with the id of one candidate and nothing else.",
        ]
        names = {pid: talk.conversation.participants[pid].known_as for pid in among}
        pick, again = "", ""
        for _ in range(1 + REPLY_RETRIES):
            told = talk.transcript() + again
            said = await self.flow.complete(model, "\n\n".join(prompts), told)
            pick = _read(said, names)
            if pick in among:
                break
            again = (
                f"\n\nYou replied {said[:200]!r}, which does not say which one candidate you pick."
                f" Reply with one of these ids and nothing else: {', '.join(among)}."
            )
        return pick


def _listed(candidates: Mapping[str, Participant]) -> str:
    """One line per candidate: what they are called here, and what they do."""
    return "\n".join(
        f"- {name}: {'' if part.description is None else part.description}"
        for name, part in candidates.items()
    )


def _read(text: str, names: Mapping[str, str]) -> str:
    """The candidate a model named, by id or by name: its whole reply, or the only one in it."""
    reply = text.strip()
    if reply in names:
        return reply
    reply = reply.strip(" \n\t`'\"*_.,:;!?()[]{}<>#-")
    whole = [p for p, name in names.items() if reply.casefold() in {p.casefold(), name.casefold()}]
    if len(whole) == 1:
        return whole[0]
    said = [p for p, name in names.items() if _mentions(reply, p) or _mentions(reply, name)]
    return said[0] if len(said) == 1 else reply


def _mentions(reply: str, name: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", reply, re.IGNORECASE) is not None


def handing_off(to: Mapping[str, Participant]) -> tuple[str, JsonObject]:
    """The tool a model hands off with, to one of those in ``to``: its description and arguments."""
    listed = "\n".join(f"- {pid}: {part.about}" for pid, part in to.items())
    target: JsonObject = {"type": "string", "enum": [*to]}
    about = "Hand the conversation to the participant who should speak next. The candidates:"
    schema: JsonObject = {"type": "object", "properties": {"to": target}, "required": ["to"]}
    return f"{about}\n{listed}", schema


#: What the tool a model ends a conversation with says it does.
FINISHING = "End this conversation. Call it when the task is done and nobody else needs to speak."


__all__ = [
    "FINISHING",
    "Answer",
    "Flow",
    "Listen",
    "Run",
    "Said",
    "SoFar",
    "Talk",
    "handing_off",
    "unheard",
]
