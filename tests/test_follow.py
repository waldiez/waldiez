# SPDX-License-Identifier: Apache-2.0
"""A run on a wactorz followed to its end: started, told, answered, stepped, lost.

wactorz's dashboard is a fake one here: the real thing is run by hand (``waldiez run
--wactorz``). `test_launch` tests the starting of it.
"""

import asyncio
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from wactorz.client import NotOfferedError, RejectedError

from waldiez.agent import events_topic, question_id
from waldiez.engine.native import Question
from waldiez.follow import FollowError, Following, Steering, follow
from waldiez.launch import Launched

if TYPE_CHECKING:
    from pydantic import JsonValue

    from waldiez.flow.model import JsonObject

AGENT = "draft-review"
TOPIC = events_topic(AGENT)


@dataclass
class Dashboard:
    """A fake dashboard: the routes a run uses, and the socket's frames as scripted."""

    frames: asyncio.Queue["JsonValue | None"] = field(default_factory=asyncio.Queue)
    questions: list["JsonValue"] = field(default_factory=list)
    answers: list["JsonValue"] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    started: list[tuple[str, "JsonValue"]] = field(default_factory=list)
    socket: bool = True
    #: How many listings of the questions fail before one answers.
    failed_listings: int = 0
    #: The status an answer gets (a question closed meanwhile: 404).
    answered_status: int = 200
    #: How many answers cannot be sent on before one can (the broker is away).
    unsent: int = 0
    #: Whether the stepped run is over by the time it is told something.
    gone: bool = False
    #: What a run that is over is answered with, when not as the debug route says it.
    over: web.Response | None = None
    #: Told each listing of the questions, before it is answered.
    on_listed: Callable[[], None] = lambda: None

    def event(self, run: str, event: "JsonObject", topic: str = TOPIC) -> None:
        self.frames.put_nowait(
            {"type": "server_event", "topic": topic, "payload": {"run": run, **event}}
        )

    def app(self) -> web.Application:
        app = web.Application()
        base = "/api/waldiez/flows/{agent}"
        if self.socket:
            _ = app.router.add_get("/ws", self.ws)
        _ = app.router.add_post(f"{base}/runs", self.start)
        _ = app.router.add_post(f"{base}/debug", self.start)
        _ = app.router.add_get(f"{base}/debug/{{run}}", self.state)
        _ = app.router.add_post(f"{base}/debug/{{run}}/{{action}}", self.act)
        _ = app.router.add_get("/api/questions", self.listed)
        _ = app.router.add_post("/api/questions/{agent}/{question}/answer", self.answer)
        return app

    async def ws(self, request: web.Request) -> web.WebSocketResponse:
        socket = web.WebSocketResponse()
        _ = await socket.prepare(request)
        await socket.send_json({"type": "full_snapshot"})
        while (frame := await self.frames.get()) is not None:
            await socket.send_json(frame)
        _ = await socket.close()
        return socket

    async def start(self, request: web.Request) -> web.Response:
        body = cast("JsonObject", await request.json())
        if body.get("input") == {"refuse": True}:
            return web.json_response(
                {"error": "the input breaks the flow's input_schema"}, status=400
            )
        self.started.append((request.path, body["input"]))
        return web.json_response({"run": "r1"}, status=202)

    async def state(self, _request: web.Request) -> web.Response:
        return web.json_response({"run": "r1", "paused": {"stop": {"kind": "start"}}})

    async def act(self, request: web.Request) -> web.Response:
        if self.gone:
            why = "held at one pause for longer than 1800 s"
            self.event("r1", {"event": "done", "outcome": "stopped", "reason": why})
            if self.over is not None:
                return self.over
            raise web.HTTPNotFound(text="no debug run 'r1' is going")
        self.actions.append(request.match_info["action"])
        self.event("r1", {"event": "done", "outcome": "success"})
        return web.json_response({})

    async def listed(self, _request: web.Request) -> web.Response:
        if self.failed_listings > 0:
            self.failed_listings -= 1
            return web.json_response({"error": "busy"}, status=503)
        self.on_listed()
        return web.json_response({"open": self.questions, "answered": []})

    async def answer(self, request: web.Request) -> web.Response:
        if self.unsent > 0:
            self.unsent -= 1
            return web.json_response({"error": "could not be sent"}, status=503)
        self.answers.append(cast("JsonValue", await request.json()))
        if len(self.answers) == len(self.questions) - 1:  # all but the other run's
            self.event("r1", {"event": "done", "outcome": "success"})
        return web.json_response({"answer": {}}, status=self.answered_status)


@pytest.fixture
async def dashboard() -> AsyncIterator[tuple[Dashboard, Launched]]:
    board = Dashboard()
    async with TestServer(board.app()) as server:
        yield board, Launched(str(server.make_url("")).rstrip("/"), AGENT, Path("log"))
        board.frames.put_nowait(None)


@dataclass
class Person:
    """Answers each question with the next of ``answers``."""

    answers: list[str]
    asked: list[Question] = field(default_factory=list)

    async def ask(self, question: Question, /) -> str:
        self.asked.append(question)
        return self.answers[len(self.asked) - 1]


def heard() -> tuple[list["JsonObject"], Following]:
    events: list[JsonObject] = []

    async def listen(event: "JsonObject") -> None:
        events.append(event)

    return events, Following(listen, Person([]), questions_every_s=0.01)


async def test_a_run_is_started_and_followed_to_its_end(
    dashboard: tuple[Dashboard, Launched],
) -> None:
    board, running = dashboard
    events, how = heard()
    board.frames.put_nowait({"type": "agent"})  # not a relayed message
    board.event("r1", {"event": "turn"}, topic="elsewhere")
    board.event("r0", {"event": "turn"})  # another run's
    board.frames.put_nowait({"type": "server_event", "topic": TOPIC, "payload": "text"})
    board.event("r1", {"event": "turn", "text": "v1"})
    board.event("r1", {"event": "done", "outcome": "success"})
    done = await follow(running, {"text": "hi"}, how)
    assert done == {"run": "r1", "event": "done", "outcome": "success"}
    assert [e["event"] for e in events] == ["turn", "done"]
    assert board.started == [(f"/api/waldiez/flows/{AGENT}/runs", {"text": "hi"})]


async def test_the_runs_questions_are_put_to_the_person(
    dashboard: tuple[Dashboard, Launched],
) -> None:
    board, running = dashboard
    asked = {"agent_id": "a1", "agent": AGENT, "context": "v1"}
    board.questions = [
        {**asked, "id": question_id("r1", 2), "text": "Approve?", "options": ["yes", "no"]},
        {**asked, "id": question_id("r1", 5), "text": "Why?", "options": []},
        {**asked, "id": question_id("r0", 2), "text": "Not ours", "options": ["x"]},
    ]
    events, how = heard()
    person = Person(["yes", "because"])
    how.operator = person
    _ = await follow(running, {}, how)
    assert [(q.text, q.options, q.context) for q in person.asked] == [
        ("Approve?", ("yes", "no"), "v1"),
        ("Why?", (), "v1"),
    ]
    assert board.answers == [{"option": "yes"}, {"text": "because"}]
    assert events[-1]["event"] == "done"


async def test_a_stepped_run_is_steered_from_each_pause(
    dashboard: tuple[Dashboard, Launched],
) -> None:
    board, running = dashboard
    events, how = heard()
    seen: list[tuple[JsonObject, JsonValue]] = []

    async def pause(event: "JsonObject", steering: Steering) -> None:
        seen.append((event, await steering.view()))
        await steering.tell("go" if len(seen) > 1 else "step")

    how.at_pause = pause
    first: JsonObject = {"event": "paused", "stop": {"kind": "start"}, "open": []}
    board.event("r1", first)
    board.event("r1", {"event": "paused", "stop": {"kind": "turn"}})
    done = await follow(running, {}, how)
    assert done["outcome"] == "success"
    assert seen[0] == (
        {"run": "r1", **first},
        {"run": "r1", "paused": {"stop": {"kind": "start"}}},
    )
    assert board.actions == ["step", "go"]
    assert board.started[0][0].endswith("/debug")
    assert [e["event"] for e in events] == ["done"]  # a pause is its handler's to tell


@pytest.mark.parametrize("in_json", [True, False])
async def test_a_stepped_run_over_before_it_is_told_to_go_on_still_says_how_it_ended(
    dashboard: tuple[Dashboard, Launched], *, in_json: bool
) -> None:
    board, running = dashboard
    board.over = web.json_response({"error": "no run"}, status=404) if in_json else None
    board.gone = True
    _events, how = heard()

    async def pause(_event: "JsonObject", steering: Steering) -> None:
        await steering.tell("step")

    how.at_pause = pause
    board.event("r1", {"event": "paused", "stop": {"kind": "start"}})
    done = await follow(running, {}, how)
    assert done["reason"] == "held at one pause for longer than 1800 s"


async def test_a_run_the_agent_refuses_says_why(dashboard: tuple[Dashboard, Launched]) -> None:
    _board, running = dashboard
    with pytest.raises(RejectedError, match="breaks the flow's input_schema"):
        _ = await follow(running, {"refuse": True}, heard()[1])


async def test_losing_the_socket_loses_the_run(dashboard: tuple[Dashboard, Launched]) -> None:
    board, running = dashboard
    board.frames.put_nowait(None)  # the socket closes after the snapshot
    with pytest.raises(FollowError, match="socket closed"):
        _ = await follow(running, {}, heard()[1])


async def test_a_broker_that_is_there_is_no_loss(
    dashboard: tuple[Dashboard, Launched],
) -> None:
    board, running = dashboard
    board.frames.put_nowait({"type": "mqtt_status", "connected": True})
    board.event("r1", {"event": "done", "outcome": "success"})
    assert (await follow(running, {}, heard()[1]))["outcome"] == "success"


async def test_losing_the_broker_loses_the_run(dashboard: tuple[Dashboard, Launched]) -> None:
    board, running = dashboard
    board.frames.put_nowait({"type": "mqtt_status", "connected": False})
    with pytest.raises(FollowError, match="lost its MQTT broker"):
        _ = await follow(running, {}, heard()[1])


async def test_a_socket_that_never_opens_says_so() -> None:
    board = Dashboard(socket=False)
    async with TestServer(board.app()) as server:
        running = Launched(str(server.make_url("")).rstrip("/"), AGENT, Path("log"))
        with pytest.raises(NotOfferedError, match="/ws"):
            _ = await follow(running, {}, heard()[1])
