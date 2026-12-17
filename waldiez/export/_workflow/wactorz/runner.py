# SPDX-License-Identifier: Apache-2.0
"""A flow whose agents ask wactorz's models: each conversation a loop of turns and routing."""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from pydantic import JsonValue
from typing_extensions import override
from wactorz.core.actor import DEFAULT_ASK_TIMEOUT_S

from waldiez.export._workflow import parts, runs
from waldiez.export._workflow.parts import (
    Chooser,
    End,
    JsonObject,
    ModelSpeaker,
    Person,
    TurnFailedError,
    Worker,
)
from waldiez.export._workflow.replies import NO_REPLY
from waldiez.export._workflow.runs import FINISHING, Run, Said, Talk, handing_off
from waldiez.export._workflow.templates import Names, as_text, render
from waldiez.export._workflow.wactorz.agent import Agent, Exit
from waldiez.export._workflow.wactorz.models import HOST, Message, Model
from waldiez.export._workflow.wactorz.routing import Call, Next, Pick, Turn

HANDOFF = "handoff"
FINISH = "finish"


@dataclass(frozen=True)
class Speaker(ModelSpeaker[Model]):
    """An `Agent` taking turns, with what it may do in the flow's conversations.

    Its prompt is a template, filled in at each of its turns.
    """

    agent: Agent

    @property
    @override
    def known_as(self) -> str:
        return self.agent.name

    @property
    @override
    def prompts(self) -> list[str]:
        return [self.agent.prompt]

    @property
    @override
    def model(self) -> Model:
        return self.agent.model


class NotOnWactorzError(RuntimeError):
    """A turn of another wactorz agent, in a run that is not on wactorz."""

    def __init__(self, actor: str) -> None:
        """The error, naming who was to be asked."""
        super().__init__(f"it asks the wactorz agent {actor!r}: run it on wactorz (agent.py)")


@dataclass(frozen=True)
class OtherAgent(Worker):
    """Another agent of the wactorz the flow runs on: its turn is what it answers."""

    name: str
    #: Its name on wactorz.
    actor: str
    timeout_s: float = DEFAULT_ASK_TIMEOUT_S

    @property
    @override
    def known_as(self) -> str:
        return self.name

    @override
    async def work(self, names: Names, said: str, among: Sequence[str] = ()) -> JsonValue:
        """Its answer to the message ``said``."""
        host = HOST.get()
        if host is None:
            raise NotOnWactorzError(self.actor)
        task: JsonObject = {"text": said}
        if len(among) > 0:
            task["among"] = [*among]
        try:
            answer = cast("object", await host.ask(self.actor, task, timeout=self.timeout_s))
        except TimeoutError:
            silent = f"{self.name}: {self.actor!r} did not answer in time"
            raise TurnFailedError(silent) from None
        except (LookupError, RuntimeError) as problem:  # missing, not taking tasks, or failed
            failed = f"{self.name}: {self.actor!r}: {problem}"
            raise TurnFailedError(failed) from None
        try:
            return cast("JsonValue", json.loads(json.dumps(answer)))
        except (TypeError, ValueError):
            return str(answer)


@dataclass(frozen=True, kw_only=True)
class Conversation(parts.Conversation[Model]):
    """Participants taking turns until something ends it."""

    #: Who speaks first.
    start: str
    #: Who speaks after each turn, or what else comes then.
    route: Callable[[Turn], Next]
    #: The most turns it takes.
    max_turns: int


@dataclass(frozen=True)
class _Taken:
    """What a turn came to."""

    value: JsonValue
    tools: tuple[str, ...] = ()
    to: str | None = None
    finish: bool = False


@dataclass(frozen=True)
class Flow(runs.Flow[Model]):
    """Conversations run one after the other, each seeing what those before it gave."""

    conversations: Mapping[str, Conversation]

    @override
    async def take_turns(self, run: Run[Model], talk: Talk[Model]) -> End:
        """The turns of ``talk``, each followed by what its ``route`` says."""
        conv = self.conversations[talk.cid]
        pid = conv.start
        while talk.turn < conv.max_turns:
            if run.used_up:
                return End("max_run_turns", "failure")
            turn = await _turn(run, talk, pid)
            writes = conv.participants[pid].writes
            if writes is not None:
                talk.context[writes] = turn.value
            await run.taken(talk, pid, turn.value)
            if turn.finish:
                return End("finish")
            if turn.to is not None:
                pid = turn.to
                continue
            order, names = tuple(conv.participants), talk.names()
            taken = Turn(pid, as_text(turn.value), turn.tools, talk.context, order, names)
            following = await self._after(run, talk, pid, conv.route(taken))
            if isinstance(following, End):
                return following
            pid = following
        return End("max_turns")

    async def _after(
        self, run: Run[Model], talk: Talk[Model], pid: str, following: Next
    ) -> str | End:
        """Who speaks after ``pid``, or the conversation's end: what ``following`` comes to."""
        while isinstance(following, Call):
            message = following.message
            opening = None if message is None else as_text(render(message, talk.names()))
            cid = following.conversation
            result, end = await run.converse(cid, talk.base, opening, talk)
            name = self.conversations[cid].name
            talk.said.append(Said(as_text(result), cid if name is None else name))
            if following.writes is not None:
                talk.context[following.writes] = result
            if end.outcome == "failure":
                return End(f"{cid}: {end.reason}", "failure")
            following = pid if following.then is None else following.then
        if isinstance(following, Pick):
            return await run.pick(talk, following.among, following.by, following.prompt)
        return following

    @override
    async def complete(self, model: Model, prompt: str, text: str) -> str:
        """What ``model`` says to ``text``, told ``prompt``."""
        return (await model.reply([{"role": "user", "content": text}], prompt)).content


async def _turn(run: Run[Model], talk: Talk[Model], pid: str) -> _Taken:
    """The turn of participant ``pid``."""
    people = talk.conversation.participants
    part = people[pid]
    if isinstance(part, Worker):
        value = await part.work(talk.names(), talk.said[-1].text)
        return _Taken("" if value is None else value, part.tools)
    chooser = cast("Chooser", part)
    to = [p for p in chooser.handoffs if p in people]
    if isinstance(part, Person):
        answer = await run.person(talk, part, to)
        return _Taken(answer.text, to=answer.to, finish=answer.finish)
    speaker = cast("Speaker", part)
    exits: list[Exit] = []
    if to != []:
        exits.append(Exit(HANDOFF, *handing_off({p: people[p] for p in to})))
    if speaker.finish:
        exits.append(Exit(FINISH, FINISHING, {"type": "object", "properties": {}}))
    prompt = as_text(render(speaker.agent.prompt, talk.names()))
    reply = await speaker.agent.ask(_seen_by(pid, talk.said), prompt=prompt, exits=exits)
    if reply.exit is None:
        return _Taken(reply.value, reply.tools)
    name, arguments = reply.exit
    if name == FINISH:
        return _Taken(reply.text, reply.tools, finish=True)
    return _Taken(reply.text, reply.tools, to=str(arguments["to"]))


def _seen_by(pid: str, said: Sequence[Said]) -> list[Message]:
    """The conversation as participant ``pid``'s model reads it: its own turns, and the others'.

    Messages of one side in a row are one, and the last is never its own: some providers
    take no other conversation.
    """
    sides: list[tuple[str, list[str]]] = []
    for message in said:
        mine = message.by == pid
        words = message.text if message.text.strip() != "" else NO_REPLY
        text = words if mine or message.name == "" else f"{message.name}: {words}"
        role = "assistant" if mine else "user"
        if sides != [] and sides[-1][0] == role:
            sides[-1][1].append(text)
        else:
            sides.append((role, [text]))
    if sides[-1][0] == "assistant":
        sides.append(("user", ["(Your turn.)"]))
    return [{"role": role, "content": "\n\n".join(texts)} for role, texts in sides]


__all__ = ["Conversation", "Flow", "OtherAgent", "Speaker"]
