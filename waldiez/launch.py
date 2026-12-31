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
"""

import asyncio
import contextlib
import logging
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import AsyncGenerator, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, cast

from wactorz.client import Client, ClientError, Frame
from wactorz.core.mqtt_tls import tls_enabled

from waldiez.engine.engines import EngineName, engine_of, no_stepping, on_core
from waldiez.export import export
from waldiez.flow import Flow, load
from waldiez.flow.model import JsonObject
from waldiez.guest import AS_GUEST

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
    "import sys; from waldiez.guest import tied; tied();"
    " from waldiez.launch import wactorz_with; wactorz_with(sys.argv[1], sys.argv[2:])"
)
#: The flag that names a provider's model, where wactorz has one (else ``LLM_MODEL``).
MODEL_FLAGS = {"ollama": "--ollama-model", "nim": "--nim-model", "gemini": "--gemini-model"}
#: How long wactorz has to start and list the flow's agent.
READY_S = 60.0
#: How long wactorz has to stop before it is killed.
STOP_S = 20.0
#: How long a run's folder is tried again while a stopped wactorz still holds its files.
RELEASED_S = 10.0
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
    def unstepped(cls, engine: EngineName) -> "LaunchError":
        """A run to be stepped on an engine that cannot hold one at its stops yet."""
        return cls(no_stepping(engine))

    @classmethod
    def unknown_llm(cls, llm: str) -> "LaunchError":
        """A provider wactorz's ``--llm`` does not take."""
        known = ", ".join((*WACTORZ_LLMS, *UNLISTED_LLMS))
        return cls(f"wactorz starts with one of {known}, not {llm!r}")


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
    command = [sys.executable, "-c", AS_GUEST, *options]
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
    #: The engine it is exported for, in place of the flow's own (`waldiez.export.export`).
    engine: EngineName | None = None
    #: Whether the run is to be stepped, which only the native engine's can be.
    stepped: bool = False


@contextlib.asynccontextmanager
async def launched(
    source: Path | JsonObject, how: Launch, *, origin: Path | None = None
) -> AsyncGenerator[Launched]:
    """The wactorz started with the flow in ``source`` exported, stopped when done.

    ``source`` is a file or a document, whose module tools come from ``origin``
    (`waldiez.export.export`). Raises what `export` does for a flow it cannot
    export, and `LaunchError` when wactorz does not start with the agent, or for
    a run to be stepped on an engine that cannot be.
    """
    flow = load(source).flow
    chosen = engine_of(flow, how.engine)
    if how.stepped and not on_core(chosen):
        raise LaunchError.unstepped(chosen)
    agent = flow.agent.name
    origin = _folder_of(source, origin)
    source = _on_its_own(flow)
    state = Path(tempfile.mkdtemp(prefix="waldiez-run-"))
    try:
        exported = export(source, state / "agent", origin=origin, engine=how.engine, agent=True)
        port = free_port()
        command = wactorz_command(port, how) if how.command is None else how.command(port)
        env = wactorz_env(how, exported.folder, exported.module, state)
        log = state / "wactorz.log"
        if how.command is None:  # wactorz itself: it would wait on a broker that is not there
            await broker_answers(how.environ)
        with log.open("wb") as out:
            process = await asyncio.to_thread(Started.start, command, env, how.cwd, out)
            try:
                url = f"http://127.0.0.1:{port}"
                await _ready(url, agent, process, log, how.ready_s)
                yield Launched(url, agent, log)
            finally:
                try:
                    await _stop(process)
                finally:
                    process.let_go()
    finally:
        await _removed(state)


async def _removed(folder: Path) -> None:
    """``folder`` deleted, once the wactorz stopped has let go of its files.

    On Windows, the program started may be a virtual environment's launcher, and the
    interpreter it started stops a moment after it: until then the log is open, and
    cannot be deleted. Tried again for a while; a folder still held after that is left
    in the system's temporary files rather than failing the run.
    """
    deadline = time.monotonic() + RELEASED_S
    while True:
        try:
            shutil.rmtree(folder)
        except PermissionError:
            if time.monotonic() >= deadline:
                shutil.rmtree(folder, ignore_errors=True)
                return
            await asyncio.sleep(0.1)
        else:
            return


def _folder_of(source: Path | JsonObject, origin: Path | None) -> Path | None:
    """Where the module tools of ``source`` come from: a file's folder, or ``origin``."""
    return source.resolve().parent if isinstance(source, Path) else origin


def _on_its_own(flow: Flow) -> JsonObject:
    """The flow's document without what others start it by, or hear from it: it is one run.

    Its topics are the deployed agent's, on the same broker: left in, the guest would
    answer each message meant for that one, and publish a trial's output as its own.
    """
    document = flow.to_json()
    agent = cast("JsonObject", document["agent"])
    for key in ("schedule", "schedule_input", "subscribes", "publishes"):
        _ = agent.pop(key, None)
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


@dataclass
class Started:
    """A started program, waited on from any event loop.

    Not asyncio's own subprocesses: on Windows those need the proactor loop, and wactorz
    sets the selector loop there at import, for its broker's client. Nothing is read from
    the program (its output goes to a file): waiting is the only thing done in a thread.
    """

    popen: subprocess.Popen[bytes]

    @classmethod
    def start(
        cls,
        command: Sequence[str],
        env: Mapping[str, str] | None = None,
        cwd: Path | None = None,
        out: IO[bytes] | int | None = None,
    ) -> "Started":
        """``command`` started, writing to ``out`` (its errors too).

        Its input is a pipe with nothing in it, which closes when this process ends,
        however it does (`waldiez.guest`).
        """
        return cls(
            subprocess.Popen(  # noqa: S603  # wactorz, or the command the caller gave
                list(command),
                env=env,
                cwd=cwd,
                stdin=subprocess.PIPE,
                stdout=out,
                stderr=subprocess.STDOUT,
            )
        )

    @property
    def returncode(self) -> int | None:
        """Its exit code once it has exited, else ``None``."""
        return self.popen.poll()

    def terminate(self) -> None:
        """Asked to stop: SIGTERM, or on Windows, stopped."""
        self.popen.terminate()

    def kill(self) -> None:
        """Stopped, whatever it is doing."""
        self.popen.kill()

    def let_go(self) -> None:
        """Its input closed."""
        cast("IO[bytes]", self.popen.stdin).close()  # a pipe, as `start` made it

    async def wait(self) -> int:
        """Its exit code, once it has exited (a wait cancelled ends in its thread then)."""
        return await asyncio.to_thread(self.popen.wait)


async def _ready(url: str, agent: str, process: Started, log: Path, ready_s: float) -> None:
    """Wait until the dashboard lists ``agent`` as started, then for the broker."""
    waiting = _Waiting(process, log, ready_s, time.monotonic() + ready_s)
    async with Client(url) as client:
        await _listing(client, agent, waiting)
        await _broker(client, waiting)


@dataclass
class _Waiting:
    """What `_ready`'s waits share: the process, its log, and how long they have."""

    process: Started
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
    """Wait until the dashboard lists ``agent`` among its flows, started.

    It is listed before that, while it connects its MCP servers, and refuses a run.
    """
    while True:
        waiting.check()
        with contextlib.suppress(ClientError):
            listing = cast("JsonObject", await client.request("GET", "/api/waldiez/flows"))
            flows = listing.get("flows")
            if isinstance(flows, list) and any(
                isinstance(f, dict) and f.get("agent") == agent and f.get("ready") is True
                for f in flows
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


async def _stop(process: Started) -> None:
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


__all__ = [
    "Launch",
    "LaunchError",
    "Launched",
    "Started",
    "broker_answers",
    "free_port",
    "launched",
    "wactorz_command",
    "wactorz_env",
]
