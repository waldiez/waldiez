# SPDX-License-Identifier: Apache-2.0
"""A flow whose agents ask wactorz's models: each conversation a loop of turns and routing."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from pydantic import JsonValue
from typing_extensions import override
from wactorz.core.actor import DEFAULT_ASK_TIMEOUT_S

from waldiez.export._workflow import routing, runs
from waldiez.export._workflow.parts import End, JsonObject, ModelSpeaker, TurnFailedError, Worker
from waldiez.export._workflow.routing import (
    Call,
    Conversation,
    Next,
    Pick,
    Taken,
    exits_of,
    keep,
    over,
    seen_by,
    without_model,
)
from waldiez.export._workflow.runs import Run, Talk
from waldiez.export._workflow.templates import Names, as_text, render
from waldiez.export._workflow.wactorz.agent import Agent
from waldiez.export._workflow.wactorz.models import HOST, Model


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


@dataclass(frozen=True)
class Flow(runs.Flow[Model]):
    """Conversations run one after the other, each seeing what those before it gave."""

    conversations: Mapping[str, Conversation[Model]]

    @override
    async def take_turns(self, run: Run[Model], talk: Talk[Model]) -> End:
        """The turns of ``talk``, each followed by what its ``route`` says."""
        conv = self.conversations[talk.cid]
        pid = conv.start
        while (end := over(run, talk, conv.max_turns)) is None:
            taken = await _turn(run, talk, pid)
            turn = await keep(run, talk, pid, taken)
            if taken.finish:
                return End("finish")
            following = conv.route(turn) if taken.to is None else taken.to
            after = await _after(run, talk, pid, following)
            if isinstance(after, End):
                return after
            pid = after
        return end

    @override
    async def complete(self, model: Model, prompt: str, text: str) -> str:
        """What ``model`` says to ``text``, told ``prompt``."""
        return (await model.reply([{"role": "user", "content": text}], prompt)).content


async def _after(run: Run[Model], talk: Talk[Model], pid: str, following: Next) -> str | End:
    """Who speaks after ``pid``, or the conversation's end: what ``following`` comes to."""
    while isinstance(following, Call):
        failed = await routing.call(run, talk, following)
        if failed is not None:
            return failed
        following = pid if following.then is None else following.then
    if isinstance(following, Pick):
        by = cast("Speaker | Model | None", following.by)
        return await run.pick(talk, following.among, by, following.prompt)
    return following


async def _turn(run: Run[Model], talk: Talk[Model], pid: str) -> Taken:
    """The turn of participant ``pid``."""
    part = talk.conversation.participants[pid]
    if not isinstance(part, Speaker):
        return await without_model(run, talk, part)
    prompt = as_text(render(part.agent.prompt, talk.names()))
    exits = exits_of(talk, part)
    reply = await part.agent.ask(seen_by(pid, talk.said, talk.voices), prompt=prompt, exits=exits)
    if reply.exit is None:
        return Taken(reply.value, reply.tools)
    return Taken.by_exit(reply.text, reply.tools, reply.exit)


__all__ = ["Flow", "OtherAgent", "Speaker"]
