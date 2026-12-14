# SPDX-License-Identifier: Apache-2.0
"""Runs from the page, over one WebSocket: here, or on a wactorz started for the run.

The page sends the flow as it is in the editor, saved or not, and the run's
input; its module tools come from the folder ``waldiez edit`` opened. A run
here is one in this process (`waldiez.local`); one on wactorz is the flow
exported, a wactorz started with it (`waldiez.launch`) and followed there
(`waldiez.follow`), so
``agent`` participants ask the actors it runs, and stopped with the run. One
run at a time on a socket; a socket that closes stops its run.

The page says, as JSON text messages:

- ``{"type": "run", "doc": {...}, "input": "...", "where": "here"}``: run the
  document, ``where`` ``here`` (the default) or ``wactorz``; the input is a JSON
  object, or text (given as ``{"text": ...}``), or empty (``{}``);
- ``{"type": "answer", "id": "...", "answer": "..."}``: a person's answer;
- ``{"type": "stop"}``: stop the run.

The server says:

- ``{"type": "event", "event": {...}}``: the run's events, each with its ``run``
  and ``seq``, as a flow agent publishes them (on wactorz, they are its), so the
  live canvas follows them;
  the last is ``done`` (outcome ``stopped`` when stopped, ``error`` when it broke);
- ``{"type": "question", "id", "text", "options", "context"}``: a person is asked
  (no options: in their own words); ``{"type": "asked", "id"}``
  when it is no longer waiting (answered, or past its time);
- ``{"type": "refused", "message", "problems"}``: the run did not start, and why;
- ``{"type": "error", "message"}``: a message the server could not take.
"""

import asyncio
import contextlib
import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from aiohttp import WSMsgType, web
from pydantic import JsonValue
from wactorz.client import ClientError

from waldiez.agent import InvalidInputError, flow_input
from waldiez.engine import DoneEvent, Event
from waldiez.engine.native import Question
from waldiez.export import ExportError
from waldiez.flow import FlowError
from waldiez.flow.model import JsonObject
from waldiez.follow import Following, follow
from waldiez.launch import Launch, LaunchError, launched
from waldiez.local import LocalRun, LocalRunError, prepare, run_local

#: Sends the page one message.
Send = Callable[[JsonObject], Awaitable[None]]


def given_input(text: str) -> JsonObject:
    """The run's input from what the page sent: ``{}`` for nothing, a JSON object, or text."""
    if text.strip() == "":
        return {}
    try:
        parsed = cast("JsonValue", json.loads(text))
    except ValueError:
        return flow_input(text)
    return flow_input(parsed) if isinstance(parsed, dict) else flow_input(text)


@dataclass
class Session:
    """One socket's runs: the one going, and the questions it waits on."""

    send: Send
    #: Where module tools come from: the folder opened.
    folder: Path
    #: How runs start: the system model, and wactorz's settings for a run there.
    launch: Launch = field(default_factory=Launch)
    running: asyncio.Task[None] | None = None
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
            await self._refuse("a run is going on this page: stop it first")
            return
        doc, given, where = (
            message.get("doc"),
            message.get("input", ""),
            message.get("where", "here"),
        )
        if not isinstance(doc, dict) or not isinstance(given, str) or where not in WHERE:
            await self._refuse("a run is a flow document, its input as text, and here or wactorz")
            return
        if where == "wactorz":
            self.running = asyncio.create_task(self._run_there(doc, given_input(given)))
            return
        try:
            prepared = prepare(
                doc, folder=self.folder, llm=self.launch.llm, model=self.launch.model
            )
        except FlowError as refused:
            await self._refuse(str(refused), [str(p) for p in refused.problems])
            return
        except LocalRunError as refused:
            await self._refuse(str(refused))
            return
        self.running = asyncio.create_task(self._run(prepared, given_input(given)))

    async def _run(self, prepared: LocalRun, given: JsonObject) -> None:
        run_id = uuid.uuid4().hex
        seq = 0

        async def listen(event: Event) -> None:
            nonlocal seq
            seq += 1
            await self.send(
                {"type": "event", "event": {**event.to_json(), "run": run_id, "seq": seq}}
            )

        try:
            _ = await run_local(prepared, given, listener=listen, operator=self)
        except InvalidInputError as refused:
            await self._refuse(f"the input does not fit the flow: {refused}")
        except asyncio.CancelledError:
            await listen(DoneEvent.stopped())
            raise
        except Exception as problem:  # noqa: BLE001  # a model or tool that broke: said, as the CLI says it
            await listen(DoneEvent.broken(problem))

    async def _run_there(self, doc: JsonObject, given: JsonObject) -> None:
        last: JsonObject = {}

        async def listen(event: JsonObject) -> None:
            last.clear()
            last.update(event)
            await self.send({"type": "event", "event": event})

        try:
            async with launched(doc, self.launch, origin=self.folder) as running:
                _ = await follow(running, given, Following(listen, self))
        except FlowError as refused:
            await self._refuse(str(refused), [str(p) for p in refused.problems])
        except (ExportError, LaunchError, ClientError) as refused:
            await self._refuse(f"cannot run on wactorz: {refused}")
        except asyncio.CancelledError:
            await listen(_ending(DoneEvent.stopped(), last))
            raise
        except Exception as problem:  # noqa: BLE001  # its events lost (FollowError), or it broke: said as its end
            await listen(_ending(DoneEvent.broken(problem), last))

    def _answer(self, message: JsonObject) -> None:
        qid, answer = message.get("id"), message.get("answer")
        waiting = self.waiting.get(qid) if isinstance(qid, str) else None
        if waiting is not None and not waiting.done() and isinstance(answer, str):
            waiting.set_result(answer)

    def _stop(self) -> None:
        if self.running is not None:
            _ = self.running.cancel()

    async def _refuse(self, message: str, problems: list[str] | None = None) -> None:
        await self.send(
            {
                "type": "refused",
                "message": message,
                "problems": list[JsonValue]([] if problems is None else problems),
            }
        )


#: Where a run goes: here, or on a wactorz started for it.
WHERE = ("here", "wactorz")


def _ending(done: DoneEvent, last: JsonObject) -> JsonObject:
    """The run's ``done``, after the last event wactorz told (a new run, if none)."""
    seq = last.get("seq")
    run = last.get("run", uuid.uuid4().hex)
    return {**done.to_json(), "run": run, "seq": seq + 1 if isinstance(seq, int) else 1}


def _object(text: str) -> JsonObject | None:
    try:
        parsed = cast("JsonValue", json.loads(text))
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


async def run_socket(request: web.Request, folder: Path, launch: Launch) -> web.WebSocketResponse:
    """The page's run socket: its messages taken in order, its run stopped when it closes."""
    socket = web.WebSocketResponse(heartbeat=30)
    _ = await socket.prepare(request)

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
    return socket


__all__ = ["Session", "given_input", "run_socket"]
