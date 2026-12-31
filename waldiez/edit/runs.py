# SPDX-License-Identifier: Apache-2.0
"""Runs from the page, over one WebSocket: here, or on a wactorz started for the run.

The page sends the flow as it is in the editor, saved or not, and the run's
input; its module tools come from the folder ``waldiez edit`` opened. A run
here is one in this process (`waldiez.local`); one on wactorz is the flow
exported, a wactorz started with it (`waldiez.launch`) and followed there
(`waldiez.follow`), so
``agent`` participants ask the actors it runs, and stopped with the run. One
run at a time on a socket; a socket that closes stops its run. A run started to be
stepped is held at its every stop until the page says to go on; no other run is ever held.

The page says, as JSON text messages:

- ``{"type": "run", "doc": {...}, "input": "...", "where": "here", "step": false}``: run the
  document, ``where`` ``here`` (the default) or ``wactorz``; the input is a JSON
  object, or text (given as ``{"text": ...}``), or empty (``{}``); ``step`` true holds it
  at its first stop;
- ``{"type": "step"}``, ``{"type": "go"}``, ``{"type": "pause"}``: the stepped run goes on
  to its next stop, or to its end, or is held at its next stop again;
- ``{"type": "answer", "id": "...", "answer": "..."}``: a person's answer;
- ``{"type": "stop"}``: stop the run.

The server says:

- ``{"type": "event", "event": {...}}``: the run's events, each with its ``run``
  and ``seq``, as a flow agent publishes them (on wactorz, they are its), so the
  live canvas follows them; a stepped run's say ``paused`` each time it is held;
  the last is ``done`` (outcome ``stopped`` when stopped, ``error`` when it broke);
- ``{"type": "question", "id", "text", "options", "context"}``: a person is asked
  (no options: in their own words); ``{"type": "asked", "id"}``
  when it is no longer waiting (answered, or past its time);
- ``{"type": "refused", "message", "problems"}``: the run did not start, and why;
- ``{"type": "error", "message"}``: a message the server could not take.
"""

import asyncio
import contextlib
import uuid
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Protocol, cast, get_args

from aiohttp import WSCloseCode, WSMsgType, web
from pydantic import JsonValue
from wactorz.client import ClientError

from waldiez.agent import InvalidInputError, flow_input
from waldiez.engine import DoneEvent, Event
from waldiez.engine.debug import Action, Snapshot, Stepper
from waldiez.engine.native import Question
from waldiez.export import ExportError
from waldiez.flow import FlowError
from waldiez.flow.model import JsonObject
from waldiez.flow.values import strict_json
from waldiez.follow import Following, Steering, follow
from waldiez.launch import Launch, LaunchError, launched
from waldiez.local import LocalRun, LocalRunError, prepare, run_local

#: Sends the page one message.
Send = Callable[[JsonObject], Awaitable[None]]
#: What a stepped run can be told, each a message's type.
ACTIONS: tuple[Action, ...] = get_args(Action)


class Steered(Protocol):
    """A stepped run, here or on wactorz (`waldiez.follow.Steering`)."""

    async def tell(self, action: Action, /) -> None:
        """Tell the run to go on, or to be held again."""
        ...


@dataclass(frozen=True)
class Here:
    """A stepped run in this process."""

    stepper: Stepper

    async def tell(self, action: Action, /) -> None:
        """Tell the run to go on, or to be held again."""
        self.stepper.tell(action)


def given_input(text: str) -> JsonObject:
    """The run's input from what the page sent: ``{}`` for nothing, a JSON object, or text."""
    if text.strip() == "":
        return {}
    try:
        parsed = strict_json(text)
    except ValueError:
        return flow_input(text)
    return flow_input(parsed) if isinstance(parsed, dict) else flow_input(text)


#: Where a run goes: here, or on a wactorz started for it.
WHERE = ("here", "wactorz")


@dataclass(frozen=True)
class Asked:
    """A run the page asks for."""

    doc: JsonObject
    given: JsonObject
    where: str
    step: bool


def _asked(message: JsonObject) -> Asked | None:
    """The run ``message`` asks for; None when it does not say one."""
    doc, given = message.get("doc"), message.get("input", "")
    where, step = message.get("where", "here"), message.get("step", False)
    if not isinstance(doc, dict) or not isinstance(given, str):
        return None
    if not isinstance(where, str) or where not in WHERE or not isinstance(step, bool):
        return None
    return Asked(doc, given_input(given), where, step)


@dataclass
class Session:
    """One socket's runs: the one going, and the questions it waits on."""

    send: Send
    #: Where module tools come from: the folder opened.
    folder: Path
    #: How runs start: the system model, and wactorz's settings for a run there.
    launch: Launch = field(default_factory=Launch)
    running: asyncio.Task[None] | None = None
    #: The page was told the run is over: what is left of it is its stopping.
    ended: bool = False
    #: The run going, when it is stepped (on wactorz, from its first pause).
    steered: Steered | None = None
    waiting: dict[str, asyncio.Future[str]] = field(
        default_factory=dict[str, "asyncio.Future[str]"]
    )

    async def take(self, text: str) -> None:
        """Act on one message from the page."""
        message = _object(text)
        kind = None if message is None else message.get("type")
        if message is None or not isinstance(kind, str):
            await self.send({"type": "error", "message": "a message is a JSON object with a type"})
        elif kind == "run":
            await self._start(message)
        elif kind == "answer":
            self._answer(message)
        elif kind == "stop":
            self._stop()
        elif kind in ACTIONS:
            await self._steer(kind)
        else:
            await self.send({"type": "error", "message": f"no message of type {kind!r} is taken"})

    async def close(self) -> None:
        """The socket closed: its run is stopped."""
        self._stop()
        if self.running is not None:
            with contextlib.suppress(asyncio.CancelledError):
                await self.running

    async def ask(self, question: Question, /) -> str:
        """Ask the page's person ``question`` and wait for their answer (the run's operator)."""
        qid = uuid.uuid4().hex
        answered: asyncio.Future[str] = asyncio.get_running_loop().create_future()
        self.waiting[qid] = answered
        await self.send(
            {
                "type": "question",
                "id": qid,
                "text": question.text,
                "options": list(question.options),
                "context": question.context,
                "timeout_s": question.timeout_s,
            }
        )
        try:
            async with asyncio.timeout(question.timeout_s):
                return await answered
        finally:
            _ = self.waiting.pop(qid, None)
            await self.send({"type": "asked", "id": qid})

    async def _start(self, message: JsonObject) -> None:
        if self.running is not None and not self.running.done():
            if not self.ended:
                await self._refuse("a run is going on this page: stop it first")
                return
            # Its wactorz takes a moment to stop; to the page it is over, so the next one waits.
            _ = await asyncio.wait({self.running})
        asked = _asked(message)
        if asked is None:
            await self._refuse(
                "a run is a flow document, its input as text, here or wactorz, and whether to"
                " step it"
            )
            return
        self.ended = False
        if asked.where == "wactorz":
            await self._begin(self._run_there(asked))
            return
        try:
            prepared = prepare(
                asked.doc,
                folder=self.folder,
                llm=self.launch.llm,
                model=self.launch.model,
                stepped=asked.step,
            )
        except FlowError as refused:
            await self._refuse(str(refused), [str(p) for p in refused.problems])
            return
        except LocalRunError as refused:
            await self._refuse(str(refused))
            return
        await self._begin(self._run(prepared, asked))

    async def _begin(self, run: Coroutine[None, None, None]) -> None:
        """Have ``run`` going: a task stopped before its first step would never say its end."""
        self.running = asyncio.create_task(run)
        await asyncio.sleep(0)  # its first step comes before this goes on

    async def _tell(self, event: JsonObject) -> None:
        """Tell the page one of the run's events."""
        self.ended = event.get("event") == "done"
        await self.send({"type": "event", "event": event})

    async def _run(self, prepared: LocalRun, asked: Asked) -> None:
        run_id = uuid.uuid4().hex
        seq = 0

        async def say(event: JsonObject) -> None:
            nonlocal seq
            seq += 1
            await self._tell({**event, "run": run_id, "seq": seq})

        async def listen(event: Event) -> None:
            await say(event.to_json())

        async def paused(snapshot: Snapshot) -> None:
            await say(snapshot.to_event())

        stepper = Stepper(on_pause=paused) if asked.step else None
        self.steered = None if stepper is None else Here(stepper)
        try:
            _ = await run_local(
                replace(prepared, serving=True),
                asked.given,
                listener=listen,
                operator=self,
                debugger=stepper,
            )
        except InvalidInputError as refused:
            await self._refuse(f"the input does not fit the flow: {refused}")
        except asyncio.CancelledError:
            await listen(DoneEvent.stopped())
            raise
        except Exception as problem:  # noqa: BLE001  # a model or tool that broke: said, as the CLI says it
            await listen(DoneEvent.broken(problem))
        finally:
            self.steered = None

    async def _run_there(self, asked: Asked) -> None:
        last: JsonObject = {}

        async def listen(event: JsonObject) -> None:
            last.clear()
            last.update(event)
            await self._tell(event)

        async def paused(event: JsonObject, steering: Steering) -> None:
            self.steered = steering
            await listen(event)

        following = Following(listen, self, paused if asked.step else None)
        how = replace(self.launch, stepped=asked.step)
        try:
            async with launched(asked.doc, how, origin=self.folder) as running:
                try:
                    _ = await follow(running, asked.given, following)
                finally:
                    self.steered = None  # what steers it goes with the follow
        except FlowError as refused:
            await self._refuse(str(refused), [str(p) for p in refused.problems])
        except (ExportError, LaunchError, ClientError) as refused:
            await self._refuse(f"cannot run on wactorz: {refused}")
        except asyncio.CancelledError:
            await listen(_ending(DoneEvent.stopped(), last))
            raise
        except Exception as problem:  # noqa: BLE001  # its events lost (FollowError), or it broke: said as its end
            await listen(_ending(DoneEvent.broken(problem), last))

    async def _steer(self, action: Action) -> None:
        """Tell the stepped run ``action``; with none going (it has just ended), nothing."""
        if self.steered is None:
            return
        try:
            await self.steered.tell(action)
        except ClientError as problem:
            await self.send({"type": "error", "message": f"the run was not told: {problem}"})

    def _answer(self, message: JsonObject) -> None:
        qid, answer = message.get("id"), message.get("answer")
        waiting = self.waiting.get(qid) if isinstance(qid, str) else None
        if waiting is not None and not waiting.done() and isinstance(answer, str):
            waiting.set_result(answer)

    def _stop(self) -> None:
        # Once: a second would cut short the closing of its tools, and leave one running.
        if self.running is not None and self.running.cancelling() == 0:
            _ = self.running.cancel()

    async def _refuse(self, message: str, problems: list[str] | None = None) -> None:
        await self.send(
            {
                "type": "refused",
                "message": message,
                "problems": list[JsonValue]([] if problems is None else problems),
            }
        )


def _ending(done: DoneEvent, last: JsonObject) -> JsonObject:
    """The run's ``done``, after the last event wactorz told (a new run, if none)."""
    seq = last.get("seq")
    run = last.get("run", uuid.uuid4().hex)
    return {**done.to_json(), "run": run, "seq": seq + 1 if isinstance(seq, int) else 1}


def _object(text: str) -> JsonObject | None:
    try:
        parsed = strict_json(text)
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


#: The largest flow taken, in bytes, to save or to run: aiohttp's own limits are 1 and 4 MiB.
LARGEST = 16 * 1024 * 1024

#: The run sockets open, to be closed when the server stops.
SOCKETS = web.AppKey("sockets", set[web.WebSocketResponse])


async def close_sockets(app: web.Application) -> None:
    """The server is stopping: each page's socket is closed, which stops its run.

    aiohttp would wait for the pages to close them, as long as it waits for anything.
    """
    for socket in set(app[SOCKETS]):
        _ = await socket.close(code=WSCloseCode.GOING_AWAY, message=b"waldiez edit has stopped")


async def run_socket(request: web.Request, folder: Path, launch: Launch) -> web.WebSocketResponse:
    """The page's run socket: its messages taken in order, its run stopped when it closes."""
    socket = web.WebSocketResponse(heartbeat=30, max_msg_size=LARGEST)
    _ = await socket.prepare(request)
    sockets = request.app[SOCKETS]
    sockets.add(socket)

    async def send(message: JsonObject) -> None:
        if not socket.closed:
            await socket.send_json(message)

    session = Session(send, folder, launch)
    try:
        async for frame in socket:
            if frame.type == WSMsgType.TEXT:
                await session.take(cast("str", frame.data))
    finally:
        await session.close()
        sockets.discard(socket)
    return socket


__all__ = ["SOCKETS", "Session", "close_sockets", "given_input", "run_socket"]
