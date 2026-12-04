# SPDX-License-Identifier: Apache-2.0
"""A flow run on a wactorz this process starts: what ``waldiez run --wactorz`` runs.

The flow is exported to a folder of its own (`waldiez.export`), and wactorz is
started with its agent as a person deploying it would start it (`launched`):
minimal, with the system model named, the dashboard on a free loopback port and
waldiez's extension in it. With no API key, which is never passed on, wactorz
binds the dashboard to loopback only, so only this machine reaches it.

The run is started through the extension's runs route (its debug route, to step
it) and followed through the dashboard's socket with wactorz's own client
(`follow`): the socket relays the agent's events topic, which the extension's
panel declares. A person answers the run's questions on wactorz's questions API,
which the run's question ids are matched on (`waldiez.agent.run_of`).
"""

import asyncio
import contextlib
import os
import socket
import sys
import tempfile
import time
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast
from urllib.parse import quote

from pydantic import JsonValue
from wactorz.client import (
    Client,
    ClientError,
    Disconnected,
    Dropped,
    Frame,
)
from wactorz.client import (
    Question as AskedQuestion,
)

from waldiez.agent import events_topic, run_of
from waldiez.engine.native import Operator, Question
from waldiez.export import export
from waldiez.flow import load
from waldiez.flow.model import JsonObject

#: The providers wactorz's ``--llm`` takes.
WACTORZ_LLMS = ("anthropic", "openai", "ollama", "nim", "gemini")
#: The flag that names a provider's model, where wactorz has one (else ``LLM_MODEL``).
MODEL_FLAGS = {"ollama": "--ollama-model", "nim": "--nim-model", "gemini": "--gemini-model"}
#: How long wactorz has to start and list the flow's agent.
READY_S = 60.0
#: How often the open questions are read.
QUESTIONS_EVERY_S = 0.5
#: How long wactorz has to stop before it is killed.
STOP_S = 20.0
#: The settings that would put a key on the dashboard, which this process could not send.
KEY_SETTINGS = ("API_KEY", "API_KEY_FILE")
#: How much of wactorz's log a failure to start shows.
LOG_TAIL_LINES = 20


class LaunchError(RuntimeError):
    """The wactorz process did not start with the flow's agent; with the end of its log."""

    @classmethod
    def exited(cls, code: int, log: Path) -> "LaunchError":
        """The wactorz process stopped before it listed the agent."""
        return cls(f"wactorz exited ({code}) before the flow's agent ran:\n{_tail(log)}")

    @classmethod
    def not_ready(cls, after_s: float, log: Path) -> "LaunchError":
        """The agent was not listed in time."""
        return cls(f"the flow's agent was not running after {after_s:g}s:\n{_tail(log)}")

    @classmethod
    def unknown_llm(cls, llm: str) -> "LaunchError":
        """A provider wactorz's ``--llm`` does not take."""
        return cls(f"wactorz starts with one of {', '.join(WACTORZ_LLMS)}, not {llm!r}")


class FollowError(RuntimeError):
    """The run could not be followed to its end."""

    @classmethod
    def lost(cls) -> "FollowError":
        """The socket went, or fell behind: events were missed."""
        return cls("lost the run's events: wactorz's socket closed or fell behind")


def _tail(log: Path) -> str:
    lines = log.read_text("utf-8", errors="replace").splitlines()
    return "\n".join(lines[-LOG_TAIL_LINES:])


@dataclass
class Launched:
    """wactorz running with the flow's agent."""

    #: The dashboard's address.
    url: str
    #: The flow agent's name.
    agent: str
    #: Where wactorz writes its log.
    log: Path


def wactorz_command(port: int, how: "Launch") -> list[str]:
    """How wactorz is started: minimal, the dashboard on ``port``, the model named."""
    llm, model = how.llm, how.model
    command = [sys.executable, "-m", "wactorz", "--minimal", "--interface", "rest"]
    command += ["--port", "0", "--monitor-port", str(port)]
    if llm is not None:
        if llm not in WACTORZ_LLMS:
            raise LaunchError.unknown_llm(llm)
        command += ["--llm", llm]
        if model is not None and llm in MODEL_FLAGS:
            command += [MODEL_FLAGS[llm], model]
    return command


def wactorz_env(how: "Launch", folder: Path, module: str, state: Path) -> dict[str, str]:
    """The environment wactorz gets: ``how.environ``, the agent registered from ``folder``.

    Without a dashboard key, so it binds to loopback and this process reaches it.
    """
    environ, llm, model = how.environ, how.llm, how.model
    env = {k: v for k, v in environ.items() if k not in KEY_SETTINGS}
    paths = [str(folder), *filter(None, [environ.get("PYTHONPATH")])]
    extensions = [*filter(None, environ.get("WACTORZ_EXTENSIONS", "").split(",")), "waldiez"]
    env |= {
        "PYTHONPATH": os.pathsep.join(paths),
        "WACTORZ_AGENTS": f"{module}:Agent",
        "WACTORZ_EXTENSIONS": ",".join(dict.fromkeys(e.strip() for e in extensions)),
        "WACTORZ_STATE_DIR": str(state),
        "WACTORZ_MINIMAL": "1",
    }
    if llm is not None:
        env["LLM_PROVIDER"] = llm
    if model is not None:
        env["LLM_MODEL"] = model
    return env


def free_port() -> int:
    """A loopback port nothing listens on now."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return cast("tuple[str, int]", probe.getsockname())[1]


@dataclass
class Launch:
    """How `launched` starts wactorz; the defaults are the real thing."""

    environ: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    llm: str | None = None
    model: str | None = None
    #: Replaces `wactorz_command` (tests start a stand-in).
    command: Callable[[int], list[str]] | None = None
    ready_s: float = READY_S


@contextlib.asynccontextmanager
async def launched(source: Path, how: Launch) -> AsyncGenerator[Launched]:
    """The wactorz started with the flow in ``source`` exported, stopped when done.

    Raises what `waldiez.export.export` does for a flow it cannot export, and
    `LaunchError` when wactorz does not start with the agent.
    """
    agent = load(source).flow.agent.name
    with tempfile.TemporaryDirectory(prefix="waldiez-run-") as tmp:
        state = Path(tmp)
        exported = export(source, state / "agent")
        port = free_port()
        command = wactorz_command(port, how) if how.command is None else how.command(port)
        env = wactorz_env(how, exported.folder, exported.module, state)
        log = state / "wactorz.log"
        with log.open("wb") as out:
            process = await asyncio.create_subprocess_exec(
                *command,
                env=env,
                cwd=state,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=out,
                stderr=asyncio.subprocess.STDOUT,
            )
            try:
                url = f"http://127.0.0.1:{port}"
                await _ready(url, agent, process, log, how.ready_s)
                yield Launched(url, agent, log)
            finally:
                await _stop(process)


async def _ready(
    url: str, agent: str, process: asyncio.subprocess.Process, log: Path, ready_s: float
) -> None:
    """Wait until the dashboard lists ``agent`` among its flows."""
    deadline = time.monotonic() + ready_s
    async with Client(url) as client:
        while True:
            if process.returncode is not None:
                raise LaunchError.exited(process.returncode, log)
            with contextlib.suppress(ClientError):
                listing = cast("JsonObject", await client.request("GET", "/api/waldiez/flows"))
                flows = listing.get("flows")
                if isinstance(flows, list) and any(
                    isinstance(f, dict) and f.get("agent") == agent for f in flows
                ):
                    return
            if time.monotonic() > deadline:
                raise LaunchError.not_ready(ready_s, log)
            await asyncio.sleep(0.25)


async def _stop(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    process.terminate()
    try:
        _ = await asyncio.wait_for(process.wait(), STOP_S)
    except TimeoutError:
        process.kill()
        _ = await process.wait()


#: Told each of the run's events, as the agent publishes it.
EventListener = Callable[[JsonObject], Awaitable[None]]
#: At a pause of a stepped run: the stop, and what the run holds when asked; "step" or "go".
PauseHandler = Callable[[JsonObject, Callable[[], Awaitable[JsonValue]]], Awaitable[str]]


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
        asking = asyncio.create_task(_answer(client, run, how))
        try:
            return await _events(client, frames, run, launched, how)
        finally:
            _ = asking.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await asking


async def _events(
    client: Client, frames: AsyncIterator[object], run: str, launched: Launched, how: Following
) -> JsonObject:
    topic = events_topic(launched.agent)
    debug = f"/api/waldiez/flows/{quote(launched.agent, safe='')}/debug/{run}"
    while True:
        frame = await anext(frames)  # a socket that fails raises the client's error
        if isinstance(frame, Disconnected | Dropped):
            raise FollowError.lost()
        if not isinstance(frame, Frame) or frame.type != "server_event":
            continue
        payload = cast("JsonValue", frame.raw.get("payload"))
        if frame.raw.get("topic") != topic or not isinstance(payload, dict):
            continue
        if payload.get("run") != run:
            continue
        if payload.get("event") == "paused" and how.at_pause is not None:
            stop = payload.get("stop")

            async def view() -> JsonValue:
                return cast("JsonValue", await client.request("GET", debug))

            action = await how.at_pause(stop if isinstance(stop, dict) else {}, view)
            _ = cast("object", await client.request("POST", f"{debug}/{action}"))
            continue
        await how.listener(payload)
        if payload.get("event") == "done":
            return payload


async def _answer(client: Client, run: str, how: Following) -> None:
    """Put each of the run's questions to the person as it is asked, and send the answer."""
    asked: set[str] = set()
    while True:
        for question in await client.questions.open():
            if question.id in asked or run_of(question.id) != run:
                continue
            asked.add(question.id)
            answer = await how.operator.ask(_question(question))
            await _send(client, question, answer)
        await asyncio.sleep(how.questions_every_s)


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


__all__ = [
    "FollowError",
    "Following",
    "Launch",
    "LaunchError",
    "Launched",
    "PauseHandler",
    "follow",
    "free_port",
    "launched",
    "wactorz_command",
    "wactorz_env",
]
