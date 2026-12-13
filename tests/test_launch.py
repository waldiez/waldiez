# SPDX-License-Identifier: Apache-2.0
"""A flow run on a wactorz started for it: started, followed, answered, stepped, stopped.

wactorz itself is a stand-in here (a small server started as the command), and
its dashboard a fake one: the real thing is run by hand (``waldiez run --wactorz``).
"""

import argparse
import asyncio
import re
import signal
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
import wactorz.app
from aiohttp import web
from aiohttp.test_utils import TestServer
from wactorz.client import NotOfferedError, RejectedError
from wactorz.errors import StartupError

import waldiez.launch
from tests.conftest import drop, put, read
from tests.test_agent import REVIEW
from tests.test_cli_validate import written
from waldiez.agent import events_topic, question_id
from waldiez.engine.native import Question
from waldiez.launch import (
    WACTORZ_WITH,
    FollowError,
    Following,
    Launch,
    Launched,
    LaunchError,
    broker_answers,
    follow,
    free_port,
    launched,
    wactorz_command,
    wactorz_env,
    wactorz_with,
)

if TYPE_CHECKING:
    from pydantic import JsonValue

    from waldiez.flow.model import JsonObject

AGENT = "draft-review"
TOPIC = events_topic(AGENT)

#: Stands in for wactorz: says its settings, then lists ``argv[2]`` as a flow agent,
#: and its socket says the broker is connected unless ``BROKER`` is ``down``.
STAND_IN = """
import os, sys
from aiohttp import web
print(os.environ["WACTORZ_AGENTS"], os.environ["WACTORZ_EXTENSIONS"], flush=True)
async def flows(_request):
    return web.json_response({"flows": [{"agent": "other"}, {"agent": sys.argv[2]}]})
async def ws(request):
    socket = web.WebSocketResponse()
    await socket.prepare(request)
    await socket.send_json({"type": "full_snapshot"})
    up = os.environ.get("BROKER") != "down"
    await socket.send_json({"type": "mqtt_status", "connected": up})
    async for _ in socket:
        pass
    return socket
app = web.Application()
app.router.add_get("/api/waldiez/flows", flows)
app.router.add_get("/ws", ws)
web.run_app(app, host="127.0.0.1", port=int(sys.argv[1]), print=None)
"""

#: Says whether the flow exported for it has a schedule.
SAYS_THE_SCHEDULE = """
import os, pathlib
module = pathlib.Path(os.environ["PYTHONPATH"], "draft_review.py").read_text()
print("schedule:" + str("schedule" in module))
raise SystemExit(1)
"""


def stand_in(*code: str, agent: str = AGENT, broker: str = "up") -> Launch:
    """A launch of ``code`` (the stand-in by default), given the port and the agent."""
    script = STAND_IN if code == () else "\n".join(code)
    return Launch(
        environ={"PATH": "", "API_KEY": "k", "WACTORZ_EXTENSIONS": "other", "BROKER": broker},
        command=lambda port: [sys.executable, "-c", script, str(port), agent],
        ready_s=10,
    )


def test_wactorz_is_started_minimal_with_the_model_named() -> None:
    assert wactorz_command(8888, Launch(llm="ollama", model="qwen")) == [
        sys.executable,
        *("-m", "wactorz", "--minimal", "--interface", "rest", "--port", "0"),
        *("--monitor-port", "8888", "--llm", "ollama", "--ollama-model", "qwen"),
    ]
    assert wactorz_command(1, Launch(llm="anthropic", model="m"))[-2:] == ["--llm", "anthropic"]
    assert "--llm" not in wactorz_command(1, Launch(environ={}))
    assert "--llm" not in wactorz_command(1, Launch(environ={"LLM_PROVIDER": "none"}))
    # Named in the settings only: a minimal wactorz builds no model unless told on its line.
    settings = {"LLM_PROVIDER": "OpenAI"}
    assert wactorz_command(1, Launch(environ=settings))[-2:] == ["--llm", "openai"]
    chosen = Launch(environ=settings, llm="anthropic")
    assert wactorz_command(1, chosen)[-2:] == ["--llm", "anthropic"]
    # Scripted replies: wactorz builds them, and its --llm does not list them.
    assert wactorz_command(1, Launch(llm="fake", model="m")) == [
        sys.executable,
        *("-c", WACTORZ_WITH, "fake"),
        *("--minimal", "--interface", "rest", "--port", "0", "--monitor-port", "1"),
    ]
    with pytest.raises(LaunchError, match="nim, gemini, fake, not 'nope'"):
        _ = wactorz_command(1, Launch(llm="nope"))


def test_wactorz_gets_the_agent_and_no_key(tmp_path: Path) -> None:
    how = Launch(
        environ={
            "API_KEY": "k",
            "API_KEY_FILE": "f",
            "PYTHONPATH": "lib",
            "KEEP": "1",
            "MQTT_BROKER_DIR": "/srv/mosquitto",
        },
        llm="ollama",
        model="qwen",
    )
    env = wactorz_env(how, tmp_path / "agent", "draft_review", tmp_path)
    assert env == {
        "API_KEY": "",
        "API_KEY_FILE": "",
        "MQTT_BROKER_DIR": "",
        "KEEP": "1",
        "PYTHONPATH": f"{tmp_path / 'agent'}{':'}lib",
        "WACTORZ_AGENTS": "draft_review:Agent",
        "WACTORZ_EXTENSIONS": "waldiez",
        "WACTORZ_NAMESPACE": tmp_path.name,
        "WACTORZ_STATE_DIR": str(tmp_path),
        "WACTORZ_MINIMAL": "1",
        "LLM_PROVIDER": "ollama",
        "LLM_MODEL": "qwen",
    }
    extended = wactorz_env(
        Launch(environ={"WACTORZ_EXTENSIONS": "a, waldiez"}), tmp_path, "m", tmp_path
    )
    assert extended["WACTORZ_EXTENSIONS"] == "a,waldiez"


def test_wactorz_keeps_the_agents_and_namespace_given(tmp_path: Path) -> None:
    given = {"WACTORZ_AGENTS": "uptime:uptime, ,m:Agent", "WACTORZ_NAMESPACE": " lab "}
    env = wactorz_env(Launch(environ=given), tmp_path, "m", tmp_path)
    assert env["WACTORZ_AGENTS"] == "uptime:uptime,m:Agent"
    assert env["WACTORZ_NAMESPACE"] == "lab"


def test_wactorz_on_tls_trusts_the_ca_given_and_none_of_its_own(tmp_path: Path) -> None:
    on = {"MQTT_TLS": "1", "MQTT_TLS_CA": "/srv/mosquitto/ca.crt"}
    assert (
        wactorz_env(Launch(environ=on), tmp_path, "m", tmp_path)["MQTT_TLS_CA"] == on["MQTT_TLS_CA"]
    )
    with pytest.raises(LaunchError, match="MQTT_TLS is on, and MQTT_TLS_CA does not name"):
        _ = wactorz_env(
            Launch(environ={"MQTT_TLS": "yes", "MQTT_TLS_CA": " "}), tmp_path, "m", tmp_path
        )


async def test_wactorz_is_started_with_the_flow_exported_and_stopped_after() -> None:
    async with launched(REVIEW, stand_in()) as running:
        assert running.agent == AGENT
        assert running.url.startswith("http://127.0.0.1:")
        said = running.log.read_text()
        assert said.startswith("draft_review:Agent other,waldiez")
    assert not running.log.exists()  # the folder went with it


@pytest.mark.parametrize("as_file", [True, False])
async def test_a_wactorz_started_for_one_run_leaves_the_flows_schedule_out(
    tmp_path: Path, *, as_file: bool
) -> None:
    raw = read(REVIEW)
    put(raw, "agent.schedule", {"type": "interval", "seconds": 1})
    if as_file:
        put(raw, "agent.schedule_input", {"id": "d", "text": "a draft"})
    else:
        drop(raw, "agent.input_schema")
        drop(raw, "agent.output")
    source = written(tmp_path, raw) if as_file else raw
    with pytest.raises(LaunchError, match="schedule:False"):
        async with launched(source, stand_in(SAYS_THE_SCHEDULE)):
            pass


async def test_wactorz_that_exits_says_why_with_its_log() -> None:
    how = stand_in("print('no broker')", "raise SystemExit(3)")
    with pytest.raises(LaunchError, match=r"exited \(3\) before the flow's agent ran:\nno broker"):
        async with launched(REVIEW, how):
            pass


async def test_wactorz_starts_in_the_folder_its_settings_came_from(tmp_path: Path) -> None:
    how = stand_in("import os", "print('in', os.getcwd())", "raise SystemExit(1)")
    how.cwd = tmp_path
    with pytest.raises(LaunchError, match=f"in {re.escape(str(tmp_path))}$"):
        async with launched(REVIEW, how):
            pass


async def test_wactorz_that_never_lists_the_agent_is_given_up_on() -> None:
    how = stand_in(agent="someone-else")
    how.ready_s = 0.5
    with pytest.raises(LaunchError, match=r"not running after 0.5s"):
        async with launched(REVIEW, how):
            pass


async def test_wactorz_that_never_reaches_the_broker_says_so_with_its_log() -> None:
    how = stand_in(broker="down")
    how.ready_s = 1
    with pytest.raises(LaunchError, match=r"not connected to the broker after 1s.*\n.*Agent"):
        async with launched(REVIEW, how):
            pass


async def test_wactorz_that_will_not_stop_is_killed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(waldiez.launch, "STOP_S", 0.2)
    deaf = STAND_IN.replace(
        "app = web.Application()",
        f"signal.signal({signal.SIGTERM}, signal.SIG_IGN)\napp = web.Application()",
    ).replace("print=None)", "print=None, handle_signals=False)")
    how = stand_in("import signal", deaf)
    async with launched(REVIEW, how) as running:
        assert running.agent == AGENT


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


async def test_a_stepped_run_is_held_at_each_pause(dashboard: tuple[Dashboard, Launched]) -> None:
    board, running = dashboard
    _events, how = heard()
    seen: list[tuple[JsonObject, JsonValue]] = []

    async def pause(stop: "JsonObject", view: "Callable[[], Awaitable[JsonValue]]") -> str:
        seen.append((stop, await view()))
        return "go" if len(seen) > 1 else "step"

    how.at_pause = pause
    board.event("r1", {"event": "paused", "stop": {"kind": "start"}})
    board.event("r1", {"event": "paused"})  # a pause that says no stop
    done = await follow(running, {}, how)
    assert done["outcome"] == "success"
    assert [stop for stop, _view in seen] == [{"kind": "start"}, {}]
    assert seen[0][1] == {"run": "r1", "paused": {"stop": {"kind": "start"}}}
    assert board.actions == ["step", "go"]
    assert board.started[0][0].endswith("/debug")


async def test_a_run_the_agent_refuses_says_why(dashboard: tuple[Dashboard, Launched]) -> None:
    _board, running = dashboard
    with pytest.raises(RejectedError, match="breaks the flow's input_schema"):
        _ = await follow(running, {"refuse": True}, heard()[1])


async def test_losing_the_socket_loses_the_run(dashboard: tuple[Dashboard, Launched]) -> None:
    board, running = dashboard
    board.frames.put_nowait(None)  # the socket closes after the snapshot
    with pytest.raises(FollowError, match="socket closed"):
        _ = await follow(running, {}, heard()[1])


async def test_a_socket_that_never_opens_says_so() -> None:
    board = Dashboard(socket=False)
    async with TestServer(board.app()) as server:
        running = Launched(str(server.make_url("")).rstrip("/"), AGENT, Path("log"))
        with pytest.raises(NotOfferedError, match="/ws"):
            _ = await follow(running, {}, heard()[1])


async def test_wactorz_told_to_stop_again_while_stopping_is_killed() -> None:
    deaf = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN)"
    deaf += "; print(flush=True); time.sleep(30)"
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-c", deaf, stdout=asyncio.subprocess.PIPE
    )
    assert process.stdout is not None
    _ = await process.stdout.readline()  # it ignores SIGTERM from here on
    stop = waldiez.launch._stop  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    stopping = asyncio.create_task(stop(process))
    await asyncio.sleep(0.2)  # told to stop, and still running
    _ = stopping.cancel()
    with pytest.raises(asyncio.CancelledError):
        await stopping
    assert await asyncio.wait_for(process.wait(), 5) == -signal.SIGKILL


async def test_with_no_broker_listening_wactorz_is_not_started_to_wait_for_one() -> None:
    nowhere = {"MQTT_HOST": "127.0.0.1", "MQTT_PORT": str(free_port())}
    with pytest.raises(LaunchError, match=r"no MQTT broker answers at 127\.0\.0\.1:\d+: start one"):
        async with launched(REVIEW, Launch(environ=nowhere)):
            pass


async def test_a_broker_listening_where_wactorz_dials_answers() -> None:
    async def hang_up(_reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writer.close()

    server = await asyncio.start_server(hang_up, "127.0.0.1", 0)
    port = cast("tuple[str, int]", server.sockets[0].getsockname())[1]
    async with server:
        await broker_answers({"MQTT_HOST": "127.0.0.1", "MQTT_PORT": str(port)})


@pytest.mark.parametrize(
    ("environ", "dialled"),
    [
        ({}, ("localhost", 1883)),
        ({"MQTT_HOST": " broker ", "MQTT_PORT": "1884"}, ("broker", 1884)),
        ({"MQTT_PORT": "plain"}, ("localhost", 1883)),
        ({"MQTT_TLS": "1", "MQTT_PORT": "1884"}, ("localhost", 8883)),
        ({"MQTT_TLS": "on", "MQTT_TLS_PORT": "8884"}, ("localhost", 8884)),
    ],
)
async def test_the_broker_is_looked_for_where_wactorz_would_dial_it(
    monkeypatch: pytest.MonkeyPatch, environ: dict[str, str], dialled: tuple[str, int]
) -> None:
    tried: list[tuple[str, int]] = []

    async def refused(host: str, port: int) -> object:
        tried.append((host, port))
        raise ConnectionRefusedError

    monkeypatch.setattr(asyncio, "open_connection", refused)
    with pytest.raises(LaunchError, match=f"mosquitto -p {dialled[1]}"):
        await broker_answers(environ)
    assert tried == [dialled]


async def test_a_flow_runs_on_wactorz_with_fake_replies() -> None:
    how = replace(stand_in(), llm="fake")
    async with launched(REVIEW, how) as running:
        assert running.agent == AGENT
    assert wactorz_env(how, Path(), "m", Path("state"))["LLM_PROVIDER"] == "fake"


def test_wactorz_with_reads_its_line_as_wactorz_and_sets_the_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[argparse.Namespace] = []

    async def app(args: argparse.Namespace) -> None:
        started.append(args)

    monkeypatch.setattr(wactorz.app, "app", app)
    wactorz_with("fake", ["--minimal", "--monitor-port", "8123"])
    [args] = started
    assert vars(args) | {"llm": "fake", "minimal": True, "monitor_port": 8123} == vars(args)


def test_wactorz_with_says_a_refused_start_as_wactorz_does(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def refused(_args: argparse.Namespace) -> None:
        said = "no broker"
        raise StartupError(said)

    monkeypatch.setattr(wactorz.app, "app", refused)
    with pytest.raises(SystemExit) as ended:
        wactorz_with("fake", [])
    assert ended.value.code == 1
    assert caplog.messages == ["[startup] no broker"]


def test_wactorz_with_takes_a_signal_as_a_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    async def stopped(_args: argparse.Namespace) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(wactorz.app, "app", stopped)
    wactorz_with("fake", [])  # returns, as wactorz's command exits 0
