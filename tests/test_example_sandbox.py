# SPDX-License-Identifier: Apache-2.0
"""The currency chart's tools: its rates, and the code it runs, with a stand-in for docker."""

import asyncio
import datetime as dt
import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from scripts.notebooks import EXAMPLES
from tests.ag2_scripted import Line, People, scripted
from tests.conftest import PATIENCE, obj, read
from tests.test_example_tools import tools_of
from waldiez.engine.tools import ToolError, Toolset
from waldiez.tools.function import FunctionTool

if TYPE_CHECKING:
    from waldiez.flow.model import JsonObject

#: Does what docker would with each command: the container's program is run here instead.
DOCKER = """#!/bin/sh
echo "$*" >> "$0.log"
case "$1" in
  image) [ -e "$0.image" ] ;;
  build) if [ -e "$0.broken" ]; then echo "no space left" >&2; exit 1; fi
         cat > "$0.image" ;;
  run) if [ -e "$0.stopped" ]; then echo "no such image" >&2; exit 125; fi
       if [ -e "$0.slow" ]; then exec sleep 30; fi
       if [ -e "$0.endless" ]; then exec yes; fi
       for last; do :; done; exec "{python}" -c "$last" ;;
esac
"""
DRAWS = "open('chart.png', 'wb').write(b'\\x89PNG\\r\\n\\x1a\\n' + open('rates.csv', 'rb').read())"


def sandbox() -> Toolset:
    """The tool that runs the code."""
    return tools_of("currency-chart")["draw"]


def logged(docker: Path) -> list[str]:
    """The commands docker was given."""
    log = Path(f"{docker}.log")
    words = ("image ", "build ", "run ", "kill ")
    lines = log.read_text("utf-8").splitlines() if log.exists() else []
    return [line for line in lines if line.startswith(words)]


def made_from(docker: Path) -> str:
    """The Containerfile docker was given."""
    return Path(f"{docker}.image").read_text("utf-8")


def now(docker: Path, state: str) -> None:
    """Have docker be ``broken``, ``stopped``, ``slow`` or ``endless`` from now on."""
    Path(f"{docker}.{state}").touch()


def picture(chart: object) -> bytes:
    """The picture kept at ``chart``."""
    return Path(str(chart)).read_bytes()


async def drawn(code: str, answer: str = "run") -> dict[str, object]:
    """What running ``code`` gives."""
    given = {"code": code, "csv": "date,USD\n", "answer": answer}
    return dict(obj(await sandbox().call("draw", {**given})))


@pytest.fixture(name="docker")
def _docker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The stand-in, first on the path; the charts go to a folder of the test's own."""
    if sys.platform == "win32":
        pytest.skip("the stand-in for docker is a shell script")
    program = tmp_path / "bin" / "docker"
    program.parent.mkdir()
    _ = program.write_text(DOCKER.replace("{python}", sys.executable), "utf-8")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{program.parent}:/usr/bin:/bin")
    monkeypatch.chdir(tmp_path)
    # The container's own /tmp goes with it; the program run here would leave its folders in ours.
    (tmp_path / "tmp").mkdir()
    monkeypatch.setenv("TMPDIR", str(tmp_path / "tmp"))
    return program


async def test_the_rates_are_a_table_by_day(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[web.Request] = []

    async def answer(request: web.Request) -> web.Response:
        asked.append(request)
        rates = {"2026-09-02": {"USD": 1.2, "GBP": 0.9}, "2026-09-01": {"USD": 1.1, "GBP": 0.8}}
        return web.json_response({"base": "EUR", "rates": rates})

    app = web.Application()
    _ = app.router.add_get("/{days}", answer)
    rates = tools_of("currency-chart")["rates"]
    assert isinstance(rates, FunctionTool)
    async with TestServer(app) as server:
        monkeypatch.setattr(
            sys.modules[rates.function.__module__], "URL", str(server.make_url("")).rstrip("/")
        )
        given = {"base": "EUR", "currencies": ["USD", "GBP"], "days": 30}
        table = await rates.call("rates", {**given})
    csv = "date,USD,GBP\n2026-09-01,1.1,0.8\n2026-09-02,1.2,0.9"
    assert table == {"problem": "", "csv": csv}
    assert dict(asked[0].query) == {"base": "EUR", "symbols": "USD,GBP"}
    first, last = (dt.date.fromisoformat(day) for day in asked[0].path[1:].split(".."))
    assert (last - first).days == given["days"]


async def test_rates_that_do_not_come_say_why(monkeypatch: pytest.MonkeyPatch) -> None:
    rates = tools_of("currency-chart")["rates"]
    assert isinstance(rates, FunctionTool)
    async with TestServer(web.Application()) as server:
        monkeypatch.setattr(
            sys.modules[rates.function.__module__], "URL", str(server.make_url("/v1"))
        )
        given = {"base": "EUR", "currencies": ["ABC"], "days": 30}
        table = obj(await rates.call("rates", {**given}))
    assert str(table["problem"]).startswith("ClientResponseError: 404")
    assert table["csv"] == ""


async def test_the_code_runs_in_a_container_cut_off_from_the_computer(docker: Path) -> None:
    kept = await drawn(DRAWS)
    assert kept["problem"] == ""
    assert str(kept["chart"]).startswith(str(docker.parent.parent / "charts"))
    assert picture(kept["chart"]).endswith(b"date,USD\n")
    _ = await drawn(DRAWS)
    log = logged(docker)
    commands = [line.split()[0] for line in log]
    assert commands == ["image", "build", "run", "image", "run"]  # the image is made once
    started = next(line for line in log if line.startswith("run "))
    limits = (
        *("--network none", "--read-only", "--tmpfs /tmp:size=64m", "--memory 512m"),
        *("--cpus 1", "--pids-limit 64", "--cap-drop ALL", "--security-opt no-new-privileges"),
    )
    assert [limit for limit in limits if f" {limit} " not in started] == []
    assert "\nUSER 65534\n" in made_from(docker)
    assert "-v" not in started.split()
    assert "--mount" not in started


@pytest.mark.parametrize(
    ("code", "problem"),
    [
        ("1 / 0", "ZeroDivisionError: division by zero"),
        ("pass", "it saved no chart.png"),
        ("open('chart.png', 'w').write('x')", "chart.png is not a PNG picture"),
    ],
)
@pytest.mark.usefixtures("docker")
async def test_code_that_draws_nothing_says_why(code: str, problem: str) -> None:
    kept = await drawn(code)
    assert str(kept["problem"]).strip().endswith(problem)
    assert kept["chart"] == ""


@pytest.mark.parametrize("answer", ["", "change", "stop", "Run it"])
async def test_nothing_runs_without_a_person_saying_run(docker: Path, answer: str) -> None:
    with pytest.raises(ToolError, match='only once a person has said "run"'):
        _ = await drawn(DRAWS, answer)
    assert logged(docker) == []


@pytest.mark.parametrize(
    ("state", "why"), [("broken", "no space left"), ("stopped", "no such image")]
)
async def test_a_container_that_cannot_run_fails_the_tool(
    docker: Path, state: str, why: str
) -> None:
    now(docker, state)
    with pytest.raises(ToolError, match=f"the container failed: {why}"):
        _ = await drawn(DRAWS)


async def test_a_container_that_hangs_is_stopped(
    docker: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now(docker, "slow")
    tool = sandbox()
    assert isinstance(tool, FunctionTool)
    monkeypatch.setattr(sys.modules[tool.function.__module__], "RUN_S", 0.1)
    given = {"code": DRAWS, "csv": "", "answer": "run"}
    assert await tool.call("draw", {**given}) == {"problem": "it took too long", "chart": ""}
    assert logged(docker)[-1].startswith("kill waldiez-")


async def test_a_container_that_prints_too_much_is_stopped(
    docker: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tool = sandbox()
    assert isinstance(tool, FunctionTool)
    monkeypatch.setattr(sys.modules[tool.function.__module__], "MOST", 10)
    given = {"code": DRAWS, "csv": "", "answer": "run"}
    assert await tool.call("draw", {**given}) == {"problem": "it sent back too much", "chart": ""}
    assert logged(docker)[-1].startswith("kill waldiez-")


async def test_containers_that_print_without_end_are_stopped_at_once(
    docker: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now(docker, "endless")
    tool = sandbox()
    assert isinstance(tool, FunctionTool)
    monkeypatch.setattr(sys.modules[tool.function.__module__], "MOST", 10**6)
    given = {"code": DRAWS, "csv": "", "answer": "run"}
    # Several, as whether anything is left unread when one is stopped is a matter of time.
    async with asyncio.timeout(PATIENCE):
        ended = await asyncio.gather(*(tool.call("draw", {**given}) for _ in range(8)))
    assert ended == [{"problem": "it sent back too much", "chart": ""}] * 8


async def test_a_container_is_stopped_with_its_run(docker: Path) -> None:
    now(docker, "slow")
    drawing = asyncio.create_task(drawn(DRAWS))
    async with asyncio.timeout(10):
        while not any(line.startswith("run ") for line in logged(docker)):  # noqa: ASYNC110  # a file
            await asyncio.sleep(0.01)
    _ = drawing.cancel()
    with pytest.raises(asyncio.CancelledError):
        _ = await drawing
    assert logged(docker)[-1].startswith("kill waldiez-")


async def test_docker_or_podman_is_needed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "")
    with pytest.raises(ToolError, match="needs docker or podman"):
        _ = await drawn(DRAWS)


@pytest.mark.usefixtures("docker")
async def test_the_reader_has_it_changed_and_its_error_goes_back_to_the_coder() -> None:
    tools = tools_of("currency-chart")
    rates = tools["rates"]
    assert isinstance(rates, FunctionTool)

    async def fetched(**_given: object) -> dict[str, str]:
        await asyncio.sleep(0)
        return {"problem": "", "csv": "date,USD\n"}

    tools["rates"] = replace(rates, function=fetched)
    raw = read(EXAMPLES / "currency-chart" / "currency-chart.waldiez")
    drafts: list[Line] = [
        json.dumps({"code": code, "say": say})
        for code, say in (("pass", "first"), ("1 / 0", "second"), (DRAWS, "third"))
    ]
    run = scripted(raw, {"coder": drafts})
    run.people = People({"reader": ["change", "bigger", "run"]}, {})  # every question is theirs
    given: JsonObject = {"text": "Draw.", "base": "EUR", "currencies": ["USD"], "days": 30}
    outcome = await run.native(tools).run(given)
    assert outcome.failure is None
    assert str(outcome.output["chart"]).endswith(".png")
    spoke = [event["speaker"] for event in run.said() if event["event"] == "turn"]
    again = ["coder", "reader", "sandbox"]
    assert spoke == ["rates", "coder", "reader", "changes", *again, *again]
    assert "bigger" in str(run.llms["coder"].calls[1])
    assert "ZeroDivisionError" in str(run.llms["coder"].calls[2])
