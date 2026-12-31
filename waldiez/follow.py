# SPDX-License-Identifier: Apache-2.0
"""A run on a wactorz started for it (`waldiez.launch`), followed to its end.

The run is started through the extension's runs route (its debug route, to step
it) and followed through the dashboard's socket with wactorz's own client
(`follow`): the socket relays the agent's events topic, which the extension's
panel declares. A person answers the run's questions on wactorz's questions API,
which the run's question ids are matched on (`waldiez.agent.run_of`). A stepped run
is told what to do at its pauses, and while it goes, through its debug route (`Steering`).
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import NoReturn, Protocol, cast
from urllib.parse import quote

from pydantic import JsonValue
from wactorz.client import (
    Client,
    ClientError,
    Disconnected,
    Dropped,
    Frame,
    NotFoundError,
    NotOfferedError,
    RejectedError,
)
from wactorz.client import Question as AskedQuestion

from waldiez.agent import events_topic, run_of
from waldiez.engine.debug import Action
from waldiez.engine.native import Operator, Question
from waldiez.flow.model import JsonObject
from waldiez.launch import Launched

#: How often the open questions are read.
QUESTIONS_EVERY_S = 0.5


class FollowError(RuntimeError):
    """The run could not be followed to its end."""

    @classmethod
    def lost(cls) -> "FollowError":
        """The socket went, or fell behind: events were missed."""
        return cls("lost the run's events: wactorz's socket closed or fell behind")

    @classmethod
    def no_broker(cls) -> "FollowError":
        """The dashboard lost the broker the events come by."""
        return cls("lost the run's events: wactorz lost its MQTT broker")


#: Told each of the run's events, as the agent publishes it.
EventListener = Callable[[JsonObject], Awaitable[None]]


class Steering(Protocol):
    """A stepped run going on wactorz: what it holds, and what it is told to do."""

    async def view(self) -> JsonValue:
        """What the run holds, its conversations' histories included."""
        ...

    async def tell(self, action: Action, /) -> None:
        """Tell the run ``action``; one that is over is told nothing."""
        ...


@dataclass(frozen=True)
class _Steering:
    """A run steered through its debug route."""

    client: Client
    #: The run's debug route.
    route: str

    async def view(self) -> JsonValue:
        """What the run holds, its conversations' histories included."""
        return cast("JsonValue", await self.client.request("GET", self.route))

    async def tell(self, action: Action, /) -> None:
        """Tell the run ``action``, unless it is over.

        It may be over without having been told so: held at one pause for longer
        than its agent allows. Its ``done`` is on its way, and says why.
        """
        # A dashboard says a missing run in JSON or, as the debug route does, in text.
        with contextlib.suppress(NotFoundError, NotOfferedError):
            _ = cast("object", await self.client.request("POST", f"{self.route}/{action}"))


#: At a pause of a stepped run: its ``paused`` event, and what tells the run to go on.
#: The run's next events wait for it to return, not the run for it: it goes once told to.
PauseHandler = Callable[[JsonObject, Steering], Awaitable[None]]


@dataclass
class Following:
    """What `follow` is given besides the run's input."""

    listener: EventListener
    operator: Operator
    #: None: the run is not stepped.
    at_pause: PauseHandler | None = None
    questions_every_s: float = QUESTIONS_EVERY_S


async def follow(launched: Launched, given: JsonObject, how: Following) -> JsonObject:
    """A run of the agent on ``given``, followed to its end; its ``done`` event.

    Its events are told to ``how.listener`` as they arrive, its questions put to
    ``how.operator``, and (stepped) each pause to ``how.at_pause``. Raises
    wactorz's `ClientError` for a run the agent refuses (its message says why),
    and `FollowError` when its events are lost.
    """
    async with Client(launched.url) as client:
        frames = client.events()
        _ = await anext(frames)  # the socket is open: no event of the run is missed
        base = f"/api/waldiez/flows/{quote(launched.agent, safe='')}"
        route = f"{base}/debug" if how.at_pause is not None else f"{base}/runs"
        started = cast("JsonObject", await client.request("POST", route, json={"input": given}))
        run = str(started["run"])
        following = asyncio.create_task(_events(client, frames, run, launched, how))
        asking = asyncio.create_task(_answer(client, run, how))
        try:
            # The relay only ends by failing (the person's side raised): then so does this.
            done, _ = await asyncio.wait({following, asking}, return_when=asyncio.FIRST_COMPLETED)
            return following.result() if following in done else asking.result()
        finally:
            for task in (following, asking):
                _ = task.cancel()
            # Each ended or cancelled: what either raised is already said above, or moot.
            _ = await asyncio.gather(following, asking, return_exceptions=True)


async def _events(
    client: Client, frames: AsyncIterator[object], run: str, launched: Launched, how: Following
) -> JsonObject:
    topic = events_topic(launched.agent)
    steering = _Steering(client, f"/api/waldiez/flows/{quote(launched.agent, safe='')}/debug/{run}")
    while True:
        frame = await anext(frames)  # a socket that fails raises the client's error
        if isinstance(frame, Disconnected | Dropped):
            raise FollowError.lost()
        if isinstance(frame, Frame) and frame.type == "mqtt_status":
            if frame.raw.get("connected") is False:
                raise FollowError.no_broker()  # what is published now is not sent again
            continue
        if not isinstance(frame, Frame) or frame.type != "server_event":
            continue
        payload = cast("JsonValue", frame.raw.get("payload"))
        if frame.raw.get("topic") != topic or not isinstance(payload, dict):
            continue
        if payload.get("run") != run:
            continue
        if payload.get("event") == "paused" and how.at_pause is not None:
            await how.at_pause(payload, steering)
            continue
        await how.listener(payload)
        if payload.get("event") == "done":
            return payload


async def _answer(client: Client, run: str, how: Following) -> NoReturn:
    """Put each of the run's questions to the person as it is asked, and send the answer.

    Ends only by raising what the person's side (``how.operator``) raised. A
    dashboard that does not answer is asked again on the next round; a question
    that is no longer open (answered in the dashboard, or given up on by the
    run) is withdrawn from the person, and an answer too late for its question
    is dropped: the run goes on without it.
    """
    asked: set[str] = set()
    while True:
        listed = await _open(client, run)
        for question in () if listed is None else tuple(listed):
            if question.id in asked:
                continue
            asked.add(question.id)
            answer = await _while_open(client, run, question, how)
            if answer is not None:
                await _deliver(client, run, question, answer, how.questions_every_s)
        await asyncio.sleep(how.questions_every_s)


async def _open(client: Client, run: str) -> list[AskedQuestion] | None:
    """The run's open questions; None when the dashboard could not say."""
    try:
        listed = await client.questions.open()
    except ClientError:
        return None
    return [question for question in listed if run_of(question.id) == run]


async def _while_open(
    client: Client, run: str, question: AskedQuestion, how: Following
) -> str | None:
    """The person's answer to ``question``; None once it is no longer open."""
    answering = asyncio.create_task(how.operator.ask(_question(question)))
    try:
        while True:
            done, _ = await asyncio.wait({answering}, timeout=how.questions_every_s)
            if answering in done:
                return answering.result()
            still = await _open(client, run)
            if still is not None and all(open_.id != question.id for open_ in still):
                return None
    finally:
        _ = answering.cancel()  # withdrawn from the person, if still asked
        _ = await asyncio.gather(answering, return_exceptions=True)


async def _deliver(
    client: Client, run: str, question: AskedQuestion, answer: str, every_s: float
) -> None:
    """Send ``answer``, again and again while it cannot be and ``question`` is still open."""
    while True:
        try:
            await _send(client, question, answer)
        except (NotFoundError, RejectedError):
            return  # answered elsewhere, or closed, meanwhile
        except ClientError:
            await asyncio.sleep(every_s)
        else:
            return
        listed = await _open(client, run)
        if listed is not None and all(open_.id != question.id for open_ in listed):
            return


def _question(asked: AskedQuestion) -> Question:
    return Question(asked.text, asked.options, asked.context)


async def _send(client: Client, question: AskedQuestion, answer: str) -> None:
    if question.options != ():
        await client.questions.answer(question, answer)
        return
    path = (
        f"/api/questions/{quote(question.agent_id, safe='')}/{quote(question.id, safe='')}/answer"
    )
    _ = cast("object", await client.request("POST", path, json={"text": answer}))


__all__ = ["FollowError", "Following", "PauseHandler", "Steering", "follow"]
