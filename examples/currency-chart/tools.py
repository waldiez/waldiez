# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: INP001 (a flow's own tools, loaded from its folder; not a package)
"""The currency chart's tools: exchange rates, and a container that runs the model's code.

The rates are the European Central Bank's, from Frankfurter (https://frankfurter.dev), which
takes no key. The code a model wrote runs in a container of docker's or podman's, and only
once a person has said "run". The container has no network and none of this computer's
files: it is sent the code and the rates, and sends back a picture.
"""

import asyncio
import base64
import contextlib
import datetime as dt
import hashlib
import json
import shutil
import uuid
from pathlib import Path

import aiohttp
from pydantic import BaseModel
from typing_extensions import TypedDict  # pydantic reads `Drawn`, and needs this one before 3.12

URL = "https://api.frankfurter.dev/v1"
TIMEOUT = aiohttp.ClientTimeout(total=30)
#: What the code runs in: made once, the first time it is needed.
CONTAINERFILE = """\
FROM docker.io/library/python:3.13-slim
RUN pip install --no-cache-dir matplotlib==3.10.* pandas==2.*
ENV HOME=/tmp MPLCONFIGDIR=/tmp MPLBACKEND=Agg
USER 65534
"""
IMAGE = f"waldiez-currency-chart:{hashlib.sha256(CONTAINERFILE.encode()).hexdigest()[:12]}"
#: How long making the image may take, and how long the code may run, in seconds.
BUILD_S = 600
RUN_S = 60
#: The most a program may print here, in bytes: what the container prints is kept in this
#: computer's memory, which the container's own limit is not on.
MOST = 32_000_000
#: The container's limits: no network, nothing to write but a small /tmp, no privileges.
LIMITS = (
    *("--network", "none", "--read-only", "--tmpfs", "/tmp:size=64m"),  # noqa: S108  # in the container
    *("--memory", "512m", "--cpus", "1", "--pids-limit", "64"),
    *("--cap-drop", "ALL", "--security-opt", "no-new-privileges"),
)
#: What the container does: run the code it is sent beside the rates, and send back its picture.
RUNNER = f"""
import base64, json, pathlib, subprocess, sys, tempfile

given = json.load(sys.stdin)
folder = pathlib.Path(tempfile.mkdtemp())
(folder / "rates.csv").write_text(given["csv"])
(folder / "chart.py").write_text(given["code"])
command = [sys.executable, "chart.py"]
try:
    ran = subprocess.run(command, cwd=folder, capture_output=True, text=True, timeout={RUN_S})
    problem = ran.stderr[-2000:] if ran.returncode != 0 else ""
except subprocess.TimeoutExpired:
    problem = "it ran for more than {RUN_S} seconds"
picture = folder / "chart.png"
if problem == "" and not picture.is_file():
    problem = "it saved no chart.png"
drawn = picture.read_bytes() if problem == "" else b""
print(json.dumps({{"problem": problem, "chart": base64.b64encode(drawn).decode()}}))
"""
PNG = b"\x89PNG\r\n\x1a\n"


class Fetched(TypedDict):
    """The rates as a CSV table; or the ``problem``, and no table."""

    problem: str
    csv: str


class Drawn(TypedDict):
    """The picture's file; or the ``problem``, and no file."""

    problem: str
    chart: str


class _Rates(BaseModel):
    """What is read of Frankfurter's answer."""

    rates: dict[dt.date, dict[str, float]]


class _Sent(BaseModel):
    """What the container sends back."""

    problem: str
    chart: str


class SandboxError(RuntimeError):
    """The code could not be run, which is not the code's fault."""

    @classmethod
    def missing(cls) -> "SandboxError":
        """Neither docker nor podman is here."""
        return cls("the code runs in a container, which needs docker or podman")

    @classmethod
    def too_slow(cls) -> "SandboxError":
        """The image took too long to make."""
        return cls(f"making the container's image took more than {BUILD_S} seconds")

    @classmethod
    def failed(cls, said: str) -> "SandboxError":
        """Docker or podman could not make the image, or start the container."""
        return cls(f"the container failed: {said.strip()[-500:]}")


class TooMuchError(RuntimeError):
    """A program printed more than is read of it."""


class NotApprovedError(PermissionError):
    """Nobody said "run"."""

    def __init__(self) -> None:
        """Say that a person must."""
        super().__init__('the code runs only once a person has said "run"')


async def exchange_rates(base: str, currencies: list[str], days: int) -> Fetched:
    """Give what one ``base`` was worth in each currency, each working day, as a CSV table."""
    today = dt.datetime.now(dt.UTC).date()
    asked = {"base": base, "symbols": ",".join(currencies)}
    days_asked = f"{today - dt.timedelta(days=days)}..{today}"
    try:
        async with (
            aiohttp.ClientSession(timeout=TIMEOUT, raise_for_status=True) as session,
            session.get(f"{URL}/{days_asked}", params=asked) as response,
        ):
            rates = _Rates.model_validate_json(await response.read()).rates
    except (aiohttp.ClientError, TimeoutError) as error:  # a currency it does not know, too
        return {"problem": f"{type(error).__name__}: {error}", "csv": ""}
    rows = [
        ",".join([str(day), *(str(rates[day][c]) for c in currencies)]) for day in sorted(rates)
    ]
    return {"problem": "", "csv": "\n".join([",".join(["date", *currencies]), *rows])}


async def draw(code: str, csv: str, answer: str) -> Drawn:
    """Run the code in a container, if the person's answer is "run", and keep its chart.png."""
    if answer != "run":
        raise NotApprovedError
    found = [path for path in map(shutil.which, ("docker", "podman")) if path is not None]
    if found == []:
        raise SandboxError.missing()
    program = found[0]
    await _made(program)
    name = f"waldiez-{uuid.uuid4().hex[:12]}"
    command = (program, "run", "--rm", "-i", "--name", name, *LIMITS, IMAGE, "python", "-c", RUNNER)
    given = json.dumps({"code": code, "csv": csv})
    ended = False
    try:
        async with asyncio.timeout(RUN_S * 2):
            status, said, problem = await _run(*command, given=given)
        ended = True
    except TimeoutError:
        return {"problem": "it took too long", "chart": ""}
    except TooMuchError:
        return {"problem": "it sent back too much", "chart": ""}
    finally:
        if (
            not ended
        ):  # stopped by the run's end too: the container does not end with docker's client
            _ = await _run(program, "kill", name)
    if status != 0:
        raise SandboxError.failed(problem)
    sent = _Sent.model_validate_json(said)
    picture = base64.b64decode(sent.chart)
    if sent.problem == "" and not picture.startswith(PNG):
        return {"problem": "chart.png is not a PNG picture", "chart": ""}
    return {"problem": sent.problem, "chart": "" if sent.problem != "" else _kept(picture)}


async def _made(program: str) -> None:
    """Make the image the code runs in, unless it is there."""
    status, _, _ = await _run(program, "image", "inspect", IMAGE)
    if status == 0:
        return
    try:
        async with asyncio.timeout(BUILD_S):
            status, _, problem = await _run(program, "build", "-t", IMAGE, "-", given=CONTAINERFILE)
    except TimeoutError as error:
        raise SandboxError.too_slow() from error
    if status != 0:
        raise SandboxError.failed(problem)


async def _run(*command: str, given: str = "") -> tuple[int, str, str]:
    """A program's exit status, and what it printed and complained of."""
    pipe = asyncio.subprocess.PIPE
    process = await asyncio.create_subprocess_exec(*command, stdin=pipe, stdout=pipe, stderr=pipe)
    try:
        _, said, problem = await asyncio.gather(
            _give(process.stdin, given),
            _read(process.stdout, process),
            _read(process.stderr, process),
        )
        status = await process.wait()
    finally:
        if process.returncode is None:
            process.kill()
            _ = await process.communicate()  # `wait` alone may wait for ever on what is unread
    if max(len(said), len(problem)) > MOST:
        raise TooMuchError
    return status, said.decode(errors="replace"), problem.decode(errors="replace")


async def _give(stream: asyncio.StreamWriter | None, given: str) -> None:
    """Write what the program is given, which it need not read."""
    if stream is None:
        return
    with contextlib.suppress(ConnectionError):
        stream.write(given.encode())
        await stream.drain()
        stream.close()


async def _read(stream: asyncio.StreamReader | None, process: asyncio.subprocess.Process) -> bytes:
    """All a program prints; past `MOST` it is stopped, and what is left is read and dropped."""
    said = bytearray()
    while stream is not None and (chunk := await stream.read(65536)) != b"":
        if len(said) > MOST:
            continue
        said += chunk
        if len(said) > MOST:
            with contextlib.suppress(ProcessLookupError):  # it ended by itself
                process.kill()
    return bytes(said)


def _kept(picture: bytes) -> str:
    """Save the picture in ``charts``, in the folder the flow was started from: its path."""
    path = Path("charts").resolve() / f"chart-{dt.datetime.now().astimezone():%Y%m%d-%H%M%S}.png"
    path.parent.mkdir(exist_ok=True)
    _ = path.write_bytes(picture)
    return str(path)
