# SPDX-License-Identifier: Apache-2.0
"""A wactorz started for a flow's run: started with the flow's agent, ready, stopped.

wactorz itself is a stand-in here (a small server started as the command): the
real thing is run by hand (``waldiez run --wactorz``). `test_follow` follows a run there.
"""

import argparse
import asyncio
import os
import re
import shutil
import signal
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest
import wactorz.app
from wactorz.errors import StartupError

import waldiez.launch
from tests.conftest import drop, put, read
from tests.test_agent import REVIEW
from tests.test_cli_validate import written
from waldiez.guest import AS_GUEST
from waldiez.launch import (
    WACTORZ_WITH,
    Launch,
    LaunchError,
    Started,
    broker_answers,
    free_port,
    launched,
    wactorz_command,
    wactorz_env,
    wactorz_with,
)

AGENT = "draft-review"

#: Stands in for wactorz: says its settings, then lists ``argv[2]`` as a flow agent,
#: and its socket says the broker is connected unless ``BROKER`` is ``down``.
STAND_IN = """
import os, sys
from aiohttp import web
print(os.environ["WACTORZ_AGENTS"], os.environ["WACTORZ_EXTENSIONS"], flush=True)
asked = []
def listed():
    asked.append(1)  # still starting, the first time
    return {"agent": sys.argv[2], "ready": len(asked) > 1}
async def flows(_request):
    return web.json_response({"flows": [{"agent": "other"}, listed()]})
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
print("bound:" + str([k for k in ("schedule", "subscribes", "publishes") if k in module]))
raise SystemExit(1)
"""


#: What a program needs of the environment on any system: Windows' sockets need its root.
SYSTEM = {name: os.environ[name] for name in ("SYSTEMROOT",) if name in os.environ}


def stand_in(*code: str, agent: str = AGENT, broker: str = "up") -> Launch:
    """A launch of ``code`` (the stand-in by default), given the port and the agent."""
    script = STAND_IN if code == () else "\n".join(code)
    given = {"PATH": "", "API_KEY": "k", "WACTORZ_EXTENSIONS": "other", "BROKER": broker}
    return Launch(
        environ={**SYSTEM, **given},
        command=lambda port: [sys.executable, "-c", script, str(port), agent],
        ready_s=10,
    )


def test_wactorz_is_started_minimal_with_the_model_named() -> None:
    assert wactorz_command(8888, Launch(llm="ollama", model="qwen")) == [
        sys.executable,
        *("-c", AS_GUEST, "--minimal", "--interface", "rest", "--port", "0"),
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
        "PYTHONPATH": f"{tmp_path / 'agent'}{os.pathsep}lib",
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
async def test_a_wactorz_started_for_one_run_leaves_the_flows_schedule_and_topics_out(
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
    with pytest.raises(LaunchError, match=r"bound:\[\]"):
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


@pytest.mark.skipif(sys.platform == "win32", reason="Windows' terminate stops it: nothing to kill")
async def test_wactorz_told_to_stop_again_while_stopping_is_killed() -> None:
    deaf = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN)"
    deaf += "; print(flush=True); time.sleep(30)"
    process = await asyncio.to_thread(
        Started.start, [sys.executable, "-c", deaf], out=subprocess.PIPE
    )
    said = process.popen.stdout
    assert said is not None

    def first_line() -> bytes:
        return cast("bytes", said.readline())  # typeshed: a pipe of Any

    assert await asyncio.to_thread(first_line) == b"\n"  # it ignores SIGTERM from here on
    stop = waldiez.launch._stop  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    stopping = asyncio.create_task(stop(process))
    await asyncio.sleep(0.2)  # told to stop, and still running
    _ = stopping.cancel()
    with pytest.raises(asyncio.CancelledError):
        await stopping
    assert await asyncio.wait_for(process.wait(), 5) == -signal.SIGKILL
    said.close()
    process.let_go()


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


def _held(monkeypatch: pytest.MonkeyPatch, times: int) -> list[bool]:
    """Deleting refused ``times`` times, as on Windows while a file is open: each try's flag."""
    real = shutil.rmtree
    tries: list[bool] = []

    def rmtree(path: Path, *, ignore_errors: bool = False) -> None:
        tries.append(ignore_errors)
        if not ignore_errors and len(tries) <= times:
            raise PermissionError(32, "being used by another process")
        real(path, ignore_errors=ignore_errors)

    monkeypatch.setattr(shutil, "rmtree", rmtree)
    return tries


async def test_the_folder_is_deleted_once_its_files_are_let_go(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tries = _held(monkeypatch, 2)
    async with launched(REVIEW, stand_in()) as running:
        folder = running.log.parent
    assert tries == [False, False, False]
    assert not folder.exists()


async def test_a_folder_still_held_is_left_rather_than_failing_the_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(waldiez.launch, "RELEASED_S", 0.0)
    tries = _held(monkeypatch, 99)
    async with launched(REVIEW, stand_in()):
        pass
    assert tries == [False, True]
