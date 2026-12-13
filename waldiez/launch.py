# SPDX-License-Identifier: Apache-2.0
"""A flow run on a wactorz this process starts: what ``waldiez run --wactorz`` runs.

The flow is exported to a folder of its own (`waldiez.export`), and wactorz is
started with its agent as a person deploying it would start it (`launched`):
minimal, with the system model named, the dashboard on a free loopback port and
waldiez's extension in it. With no API key, which is never passed on, wactorz
binds the dashboard to loopback only, so only this machine reaches it.

That wactorz is a guest on the broker, which may be a developer's own: it
writes none of the broker's files (no ``MQTT_BROKER_DIR``), its own topics go
under a namespace of its own (``WACTORZ_NAMESPACE``, unless one is given), and
with TLS on it trusts the CA it is given (``MQTT_TLS_CA``) rather than minting
one in its throwaway state, which the broker's certificate would not be
signed by. It is ready once it lists the flow's agent and its dashboard has
reached the broker.

It is started for one run, so the flow goes without its ``schedule``, whose ticks
would start others.

It starts in the folder its settings came from (`Launch.cwd`), so that a
relative path in them means what it does to a wactorz started there. The
settings a guest never takes are set empty rather than left out: wactorz loads
a ``.env`` of its own (`find_dotenv`, from where it is installed), which fills
in what is unset but never overrides what is set.

The run is started through the extension's runs route (its debug route, to step
it) and followed through the dashboard's socket with wactorz's own client
(`follow`): the socket relays the agent's events topic, which the extension's
panel declares. A person answers the run's questions on wactorz's questions API,
which the run's question ids are matched on (`waldiez.agent.run_of`).
"""

import asyncio
import contextlib
import logging
import os
import socket
import sys
import tempfile
import time
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import NoReturn, cast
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
from wactorz.core.mqtt_tls import tls_enabled

from waldiez.agent import events_topic, run_of
from waldiez.engine.native import Operator, Question
from waldiez.export import export
from waldiez.flow import Flow, load
from waldiez.flow.model import JsonObject

#: How long a broker is given to answer before wactorz is started (`broker_answers`).
BROKER_ANSWERS_S = 3.0
#: The providers wactorz's ``--llm`` takes.
WACTORZ_LLMS = ("anthropic", "openai", "ollama", "nim", "gemini")
#: Providers wactorz has that its ``--llm`` does not take (``fake``: scripted replies,
#: to try a flow with no model or key). wactorz is started with one of them by
#: `wactorz_with`, its own command with the model set after the line is read.
UNLISTED_LLMS = ("fake",)
#: Starts wactorz as `wactorz_with` does, the provider first, then wactorz's own arguments.
WACTORZ_WITH = (
    "import sys; from waldiez.launch import wactorz_with; wactorz_with(sys.argv[1], sys.argv[2:])"
)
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
#: Broker settings a guest never takes: the folder a broker reads its files from.
BROKER_SETTINGS = ("MQTT_BROKER_DIR",)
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
    def no_broker(cls, after_s: float, log: Path) -> "LaunchError":
        """The agent was listed, and the dashboard had not reached the broker in time."""
        return cls(
            f"wactorz was not connected to the broker after {after_s:g}s (check MQTT_HOST,"
            f" MQTT_PORT, the login and MQTT_TLS_CA):\n{_tail(log)}"
        )

    @classmethod
    def no_broker_at(cls, host: str, port: int) -> "LaunchError":
        """Nothing answers where wactorz would reach its broker."""
        return cls(
            f"no MQTT broker answers at {host}:{port}: start one (on this machine, for one:"
            f" mosquitto -p {port}), or point MQTT_HOST and MQTT_PORT at yours"
        )

    @classmethod
    def no_ca(cls) -> "LaunchError":
        """TLS on, and no CA named to verify the broker with."""
        return cls(
            "MQTT_TLS is on, and MQTT_TLS_CA does not name the CA the broker's certificate is"
            " signed by: a wactorz started for one run would mint a CA of its own, which no"
            " broker trusts. Set MQTT_TLS_CA (with a shared broker folder, its ca.crt)"
        )

    @classmethod
    def unknown_llm(cls, llm: str) -> "LaunchError":
        """A provider wactorz's ``--llm`` does not take."""
        known = ", ".join((*WACTORZ_LLMS, *UNLISTED_LLMS))
        return cls(f"wactorz starts with one of {known}, not {llm!r}")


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
    """How wactorz is started: minimal, the dashboard on ``port``, the model named.

    A provider its ``--llm`` takes is named there; one it does not (`UNLISTED_LLMS`)
    is set by `wactorz_with`, which reads the same arguments. Without one, the
    settings' ``LLM_PROVIDER`` is named: a minimal wactorz takes no other notice of it.
    """
    named = how.environ.get("LLM_PROVIDER", "").strip().lower()
    settings = None if named in {"", "none"} else named
    llm, model = settings if how.llm is None else how.llm, how.model
    options = ["--minimal", "--interface", "rest", "--port", "0", "--monitor-port", str(port)]
    if llm in UNLISTED_LLMS:
        return [sys.executable, "-c", WACTORZ_WITH, llm, *options]
    command = [sys.executable, "-m", "wactorz", *options]
    if llm is not None:
        if llm not in WACTORZ_LLMS:
            raise LaunchError.unknown_llm(llm)
        command += ["--llm", llm]
        if model is not None and llm in MODEL_FLAGS:
            command += [MODEL_FLAGS[llm], model]
    return command


def wactorz_with(llm: str, argv: Sequence[str]) -> None:
    """Run wactorz's own command (``python -m wactorz``) on ``argv``, its model ``llm``.

    For a provider wactorz builds (its ``LLM_PROVIDER`` takes it) that its
    ``--llm`` does not list: the line is read as wactorz reads it, then the
    model is set, as `wactorz.serve` sets one. A start wactorz refuses is said
    as its command says it, last, and exits 1.
    """
    from wactorz.app import app  # noqa: PLC0415  # only in the process started for it
    from wactorz.arguments import get_args  # noqa: PLC0415  # as above
    from wactorz.errors import StartupError  # noqa: PLC0415  # as above

    args = get_args(list(argv))
    args.llm = llm
    try:
        asyncio.run(app(args))
    except StartupError as refused:
        logging.getLogger("wactorz.cli").error("[startup] %s", refused)  # noqa: TRY400  # one line, no traceback, as wactorz's command says a refusal
        raise SystemExit(1) from None
    except KeyboardInterrupt:
        pass  # a signal is a stop, as wactorz's command takes it


def wactorz_env(how: "Launch", folder: Path, module: str, state: Path) -> dict[str, str]:
    """The environment wactorz gets: ``how.environ``, the agent registered from ``folder``.

    Without a dashboard key, so it binds to loopback and this process reaches it,
    and as a guest on the broker: no broker folder, a namespace (``state``'s name
    unless one is given), and with TLS on the CA given. The agents and extensions
    given are kept, the flow's agent and waldiez's extension added to them.
    Raises `LaunchError` for TLS on with no CA.
    """
    environ, llm, model = how.environ, how.llm, how.model
    if tls_enabled(environ.get("MQTT_TLS", "")) and environ.get("MQTT_TLS_CA", "").strip() == "":
        raise LaunchError.no_ca()
    namespace = environ.get("WACTORZ_NAMESPACE", "").strip()
    env = {**environ, **dict.fromkeys((*KEY_SETTINGS, *BROKER_SETTINGS), "")}
    paths = [str(folder), *filter(None, [environ.get("PYTHONPATH")])]
    env |= {
        "PYTHONPATH": os.pathsep.join(paths),
        "WACTORZ_AGENTS": _listed(environ.get("WACTORZ_AGENTS", ""), f"{module}:Agent"),
        "WACTORZ_EXTENSIONS": _listed(environ.get("WACTORZ_EXTENSIONS", ""), "waldiez"),
        "WACTORZ_NAMESPACE": namespace if namespace != "" else state.name,
        "WACTORZ_STATE_DIR": str(state),
        "WACTORZ_MINIMAL": "1",
    }
    if llm is not None:
        env["LLM_PROVIDER"] = llm
    if model is not None:
        env["LLM_MODEL"] = model
    return env


def _listed(given: str, added: str) -> str:
    """A comma-separated setting with ``added`` after what it ``given``, each once."""
    items = [item.strip() for item in [*given.split(","), added]]
    return ",".join(dict.fromkeys(filter(None, items)))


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
    #: The folder wactorz starts in, where a relative path in its settings is
    #: read from: the settings file's. None: this process's.
    cwd: Path | None = None
    #: Replaces `wactorz_command` (tests start a stand-in).
    command: Callable[[int], list[str]] | None = None
    ready_s: float = READY_S


@contextlib.asynccontextmanager
async def launched(
    source: Path | JsonObject, how: Launch, *, origin: Path | None = None
) -> AsyncGenerator[Launched]:
    """The wactorz started with the flow in ``source`` exported, stopped when done.

    ``source`` is a file or a document, whose module tools come from ``origin``
    (`waldiez.export.export`). Raises what `export` does for a flow it cannot
    export, and `LaunchError` when wactorz does not start with the agent.
    """
    flow = load(source).flow
    agent = flow.agent.name
    if flow.agent.schedule is not None:
        origin = _folder_of(source, origin)
        source = _unscheduled(flow)
    with tempfile.TemporaryDirectory(prefix="waldiez-run-") as tmp:
        state = Path(tmp)
        exported = export(source, state / "agent", origin=origin)
        port = free_port()
        command = wactorz_command(port, how) if how.command is None else how.command(port)
        env = wactorz_env(how, exported.folder, exported.module, state)
        log = state / "wactorz.log"
        if how.command is None:  # wactorz itself: it would wait on a broker that is not there
            await broker_answers(how.environ)
        with log.open("wb") as out:
            process = await asyncio.create_subprocess_exec(
                *command,
                env=env,
                cwd=how.cwd,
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


def _folder_of(source: Path | JsonObject, origin: Path | None) -> Path | None:
    """Where the module tools of ``source`` come from: a file's folder, or ``origin``."""
    return source.resolve().parent if isinstance(source, Path) else origin


def _unscheduled(flow: Flow) -> JsonObject:
    """The flow's document without its schedule."""
    document = flow.to_json()
    agent = cast("JsonObject", document["agent"])
    del agent["schedule"]
    _ = agent.pop("schedule_input", None)
    return document


async def broker_answers(environ: Mapping[str, str]) -> None:
    """Whether a broker listens where wactorz started with ``environ`` would reach it.

    Raises `LaunchError` at once when none does, rather than after wactorz has
    waited for one. Only that something listens: the login and TLS are wactorz's.
    """
    named = environ.get("MQTT_HOST", "").strip()
    host = named if named != "" else "localhost"
    plain, tls = _port(environ, "MQTT_PORT", 1883), _port(environ, "MQTT_TLS_PORT", 8883)
    port = tls if tls_enabled(environ.get("MQTT_TLS", "")) else plain
    try:
        async with asyncio.timeout(BROKER_ANSWERS_S):
            _, writer = await asyncio.open_connection(host, port)
    except OSError:  # refused, unreachable, or no answer in time (a TimeoutError)
        raise LaunchError.no_broker_at(host, port) from None
    writer.close()
    await writer.wait_closed()


def _port(environ: Mapping[str, str], name: str, default: int) -> int:
    """The port ``name`` sets, as wactorz reads it: its default when it is not a number."""
    try:
        return int(environ.get(name, ""))
    except ValueError:
        return default


async def _ready(
    url: str, agent: str, process: asyncio.subprocess.Process, log: Path, ready_s: float
) -> None:
    """Wait until the dashboard lists ``agent`` among its flows, then for the broker."""
    waiting = _Waiting(process, log, ready_s, time.monotonic() + ready_s)
    async with Client(url) as client:
        await _listing(client, agent, waiting)
        await _broker(client, waiting)


@dataclass
class _Waiting:
    """What `_ready`'s waits share: the process, its log, and how long they have."""

    process: asyncio.subprocess.Process
    log: Path
    ready_s: float
    #: When the wait ends, on `time.monotonic`.
    deadline: float

    def check(self) -> None:
        """Raise `LaunchError` when wactorz has exited."""
        if self.process.returncode is not None:
            raise LaunchError.exited(self.process.returncode, self.log)

    def left_s(self) -> float:
        return max(0.0, self.deadline - time.monotonic())


async def _listing(client: Client, agent: str, waiting: _Waiting) -> None:
    """Wait until the dashboard lists ``agent`` among its flows."""
    while True:
        waiting.check()
        with contextlib.suppress(ClientError):
            listing = cast("JsonObject", await client.request("GET", "/api/waldiez/flows"))
            flows = listing.get("flows")
            if isinstance(flows, list) and any(
                isinstance(f, dict) and f.get("agent") == agent for f in flows
            ):
                return
        if waiting.left_s() == 0:
            raise LaunchError.not_ready(waiting.ready_s, waiting.log)
        await asyncio.sleep(0.25)


async def _broker(client: Client, waiting: _Waiting) -> None:
    """Wait until the socket says the dashboard is connected to the broker.

    It says so when it opens and at each change. A run's events reach the
    socket only through the broker, so following one without it would wait for
    ever, saying nothing.
    """
    frames = client.events()
    try:
        async with asyncio.timeout(waiting.left_s()):
            while True:  # the client reconnects: its frames end only when it is closed
                frame = await anext(frames)
                waiting.check()
                if (
                    isinstance(frame, Frame)
                    and frame.type == "mqtt_status"
                    and frame.raw.get("connected") is True
                ):
                    return
    except TimeoutError:
        pass
    finally:
        await frames.aclose()
    waiting.check()
    raise LaunchError.no_broker(waiting.ready_s, waiting.log)


async def _stop(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    process.terminate()
    try:
        _ = await asyncio.wait_for(process.wait(), STOP_S)
    except TimeoutError:
        process.kill()
        _ = await process.wait()
    except asyncio.CancelledError:
        # Told to stop again while stopping (a second Stop, a second Ctrl-C): it is
        # killed rather than left running, its folder about to be deleted.
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        raise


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
                with contextlib.suppress(ClientError):
                    await _send(client, question, answer)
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
    "broker_answers",
    "follow",
    "free_port",
    "launched",
    "wactorz_command",
    "wactorz_env",
]
