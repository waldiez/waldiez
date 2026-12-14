# SPDX-License-Identifier: Apache-2.0
"""What a journey runs against: waldiez's own command, a broker, and the settings both get.

Everything is started here, on free ports and in throwaway folders, with none of
the settings of whoever runs it: no ``.env`` is read, and a broker already
running on this machine is left alone.
"""

import asyncio
import contextlib
import json
import os
import re
import shutil
import socket
import sys
import time
from collections.abc import AsyncGenerator, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
FLOWS = ROOT / "tests" / "flows"
#: The folder the project's commands are in, which is this Python's.
BIN = Path(sys.executable).parent
WALDIEZ = BIN / "waldiez"
#: Kept after a run that fails: logs and pictures.
OUT = Path(__file__).parent / "out"
#: The broker, where there is no `mosquitto` command.
BROKER_IMAGE = "eclipse-mosquitto:2"
#: What the fake model says to a message that has this in it.
REPLIES = {
    "draft:": "Clean draft, done.",
    "Clean draft, done.": "APPROVED",
    "has not arrived": "Sorry to hear that. What is the order number?",
    "A-1042": "Thanks. A-1042 left the warehouse yesterday.",
}
#: How long a program is given to be ready.
READY_S = 60.0


def free_port() -> int:
    """A loopback port nothing listens on now."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


def settings(broker: int | None = None, **more: str) -> dict[str, str]:
    """The environment a journey's programs get: the machine's basics, the fake model's replies."""
    kept = ("PATH", "HOME", "LANG", "SYSTEMROOT", "TEMP", "TMPDIR", "DOCKER_HOST")
    env = {name: os.environ[name] for name in kept if name in os.environ}
    env |= {"LLM_FAKE_SCRIPT": json.dumps(REPLIES), "PYTHONUNBUFFERED": "1", "MQTT_TLS": ""}
    env["WACTORZ_ENV_FILE"] = ""  # else wactorz looks for a .env from where it is installed
    if broker is not None:
        env |= {"MQTT_HOST": "127.0.0.1", "MQTT_PORT": str(broker)}
    return env | more


@contextlib.asynccontextmanager
async def program(
    *command: str | Path, env: Mapping[str, str], cwd: Path, log: Path | None = None
) -> AsyncGenerator[asyncio.subprocess.Process]:
    """``command`` running while this is open, then stopped. Its output is piped, or in ``log``."""
    with contextlib.ExitStack() as files:
        out = asyncio.subprocess.PIPE if log is None else files.enter_context(log.open("wb"))
        process = await asyncio.create_subprocess_exec(
            *command,
            env=dict(env),
            cwd=cwd,
            stdin=asyncio.subprocess.PIPE,
            stdout=out,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            yield process
        finally:
            if process.returncode is None:
                process.terminate()
            try:
                async with asyncio.timeout(20):
                    _ = await process.wait()
            except TimeoutError:
                process.kill()
                _ = await process.wait()


async def answering(port: int, what: str) -> None:
    """Until something listens on ``port``."""
    until = time.monotonic() + READY_S
    while time.monotonic() < until:
        with contextlib.suppress(OSError):
            _, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.close()
            return
        await asyncio.sleep(0.1)
    message = f"{what} did not answer on port {port} in {READY_S:g}s"
    raise TimeoutError(message)


def _broker_command(port: int) -> list[str]:
    """mosquitto, open to this machine on ``port``: the one installed, or else in a container."""
    # Debian keeps it where only an administrator's PATH looks.
    found = shutil.which("mosquitto", path=f"{os.environ['PATH']}{os.pathsep}/usr/sbin")
    if found is not None:
        return [found, "-p", str(port)]
    container = ["docker", "run", "--rm", "-p", f"127.0.0.1:{port}:1883", BROKER_IMAGE]
    return [*container, "mosquitto", "-c", "/mosquitto-no-auth.conf"]


@contextlib.asynccontextmanager
async def broker(cwd: Path) -> AsyncGenerator[int]:
    """An MQTT broker of this run's own: the port it answers on."""
    port = free_port()
    command = _broker_command(port)
    async with program(*command, env=settings(), cwd=cwd, log=cwd / "broker.log"):
        await answering(port, "the broker")
        yield port


@dataclass(frozen=True)
class Said:
    """What a command printed, and how it exited."""

    code: int
    text: str


async def waldiez(
    *arguments: str | Path, env: Mapping[str, str], cwd: Path, typed: str = ""
) -> Said:
    """``waldiez <arguments>`` run to its end, with ``typed`` at its terminal."""
    async with (
        asyncio.timeout(120),
        program(WALDIEZ, *arguments, env=env, cwd=cwd) as process,
    ):
        out, _ = await process.communicate(typed.encode())
        assert process.returncode is not None
        return Said(process.returncode, out.decode())


@contextlib.asynccontextmanager
async def editing(where: Path, folder: Path, env: Mapping[str, str]) -> AsyncGenerator[str]:
    """``waldiez edit`` on ``where``, started in ``folder``, on the fake model: its address."""
    command = (WALDIEZ, "edit", where, "--no-browser", "--llm", "fake")
    async with asyncio.timeout(READY_S * 5), program(*command, env=env, cwd=folder) as process:
        assert process.stdout is not None
        said = b""
        while (found := re.search(rb"http://\S+token=\S+", said)) is None:
            line = await process.stdout.readline()
            assert line != b"", f"waldiez edit stopped: {said.decode()}"
            said += line
        yield found.group(0).decode()


def copies(*flows: Path, into: Path) -> Iterator[Path]:
    """Each of ``flows`` copied, so nothing a journey saves reaches the repository."""
    for flow in flows:
        yield Path(shutil.copy(flow, into / flow.name))
