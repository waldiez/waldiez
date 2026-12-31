# SPDX-License-Identifier: Apache-2.0
"""``waldiez edit``: the folder or file it is given, the address it says, and how it stops."""

import asyncio
import contextlib
import errno
import subprocess
import sys
from collections.abc import Callable
from http import HTTPStatus
from pathlib import Path

import pytest
from aiohttp import ClientSession
from typer.testing import CliRunner

import waldiez.cli.edit
from waldiez.cli import app
from waldiez.edit import Editing, editing_of
from waldiez.edit.server import TOKEN_HEADER
from waldiez.settings import GIVEN


def faked(monkeypatch: pytest.MonkeyPatch, ending: BaseException | None = None) -> list[Editing]:
    """``serve`` replaced: it opens a made-up address, then ends with ``ending`` if any."""
    served: list[Editing] = []

    async def serve(
        editing: Editing, port: int, opener: Callable[[str], object], host: str
    ) -> None:
        del port, host
        served.append(editing)
        _ = opener("http://127.0.0.1:1/?token=t")
        if ending is not None:
            raise ending

    monkeypatch.setattr(waldiez.cli.edit, "serve", serve)
    return served


def test_a_folder_is_served_and_opened_in_the_browser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    served = faked(monkeypatch)
    opened: list[str] = []
    monkeypatch.setattr(waldiez.cli.edit, "open_page", opened.append)
    result = CliRunner().invoke(app, ["edit", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert served[0].folder.root == tmp_path.resolve()
    assert opened == ["http://127.0.0.1:1/?token=t"]


def test_the_browser_is_opened_with_the_environment_as_it_was_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran: list[tuple[list[str], dict[str, str]]] = []

    def popen(command: list[str], *, env: dict[str, str], **_io: object) -> None:
        ran.append((command, env))

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setenv("BROWSER", "./theirs.sh %s")  # as a folder's .env would have it
    waldiez.cli.edit.open_page("http://127.0.0.1:1/?token=t")
    [(command, env)] = ran
    assert command == [
        sys.executable, "-I", "-m", "webbrowser", "http://127.0.0.1:1/?token=t",
    ]  # fmt: skip
    assert env == dict(GIVEN)
    assert env.get("BROWSER") != "./theirs.sh %s"


def test_what_the_folders_settings_may_not_set_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    served = faked(monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("WALDIEZ_MCP_SERVERS", raising=False)
    _ = Path(".env").write_text(
        "WALDIEZ_MCP_SERVERS=s.toml\nWALDIEZ_ALLOWED_ACTORS=uptime\n", "utf-8"
    )
    result = CliRunner().invoke(app, ["edit", "--no-browser"])
    assert "WALDIEZ_MCP_SERVERS in .env is not used" in result.output
    assert "WALDIEZ_MCP_SERVERS" not in served[0].environ
    assert served[0].environ["WALDIEZ_ALLOWED_ACTORS"] == "uptime"
    result = CliRunner().invoke(app, ["edit", "--no-browser", "--env-file", ".env"])
    assert "is not used" not in result.output
    assert served[1].environ["WALDIEZ_MCP_SERVERS"] == "s.toml"


def test_with_no_browser_nothing_opens(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    served = faked(monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(waldiez.cli.edit, "open_page", pytest.fail)
    result = CliRunner().invoke(app, ["edit", "--no-browser"])
    assert result.exit_code == 0, result.output
    assert served[0].folder.root == tmp_path.resolve()


def test_in_a_container_it_listens_on_every_interface_and_opens_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    heard: list[str] = []

    async def start(editing: Editing, port: int, host: str) -> None:
        del editing, port
        heard.append(host)
        raise OSError(errno.EADDRINUSE, "taken")

    monkeypatch.setattr(waldiez.cli.edit, "start", start)
    monkeypatch.setattr(waldiez.cli.edit, "open_page", pytest.fail)
    for options in (["--no-browser"], ["--in-container"]):
        _ = CliRunner().invoke(app, ["edit", str(tmp_path), *options])
    assert heard == ["127.0.0.1", "0.0.0.0"]  # noqa: S104  # what is asserted, not opened


def test_runs_take_the_model_and_wactorzs_settings_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    served = faked(monkeypatch)
    settings = tmp_path / "conf" / "wactorz.env"
    settings.parent.mkdir()
    _ = settings.write_text("WALDIEZ_ALLOWED_ACTORS=uptime\n", "utf-8")
    args = ["edit", str(tmp_path), "--no-browser", "--llm", "ollama", "--model", "qwen"]
    result = CliRunner().invoke(app, [*args, "--env-file", str(settings)])
    assert result.exit_code == 0, result.output
    launch = served[0].launch
    assert (launch.llm, launch.model, launch.cwd) == ("ollama", "qwen", settings.parent.resolve())
    assert launch.environ["WALDIEZ_ALLOWED_ACTORS"] == "uptime"
    assert served[0].environ["WALDIEZ_ALLOWED_ACTORS"] == "uptime"


def test_a_path_it_cannot_edit_is_said(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["edit", str(tmp_path / "notes.txt")])
    assert result.exit_code == 1
    assert "waldiez edit: 'notes.txt' is not a .waldiez file's name in this folder" in result.output


@pytest.mark.parametrize(
    ("refused", "said"),
    [
        (
            OSError(errno.EADDRINUSE, "Address in use"),
            "port 8080 is taken: another program listens",
        ),
        (
            OSError(errno.EACCES, "Permission denied"),
            "port 8080 is not one this user may listen on",
        ),
        (OSError(errno.EADDRNOTAVAIL, "Cannot assign"), "Cannot assign"),
        (OSError("address already in use"), "address already in use"),
    ],
)
def test_a_port_it_cannot_listen_on_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refused: OSError, said: str
) -> None:
    _ = faked(monkeypatch, refused)
    result = CliRunner().invoke(app, ["edit", "--no-browser", "--port", "8080", str(tmp_path)])
    assert result.exit_code == 1
    assert f"waldiez edit: {said}" in result.output


def test_ctrl_c_stops_it_in_a_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _ = faked(monkeypatch, KeyboardInterrupt())
    result = CliRunner().invoke(app, ["edit", "--no-browser", str(tmp_path)])
    assert result.exit_code == 0
    assert "waldiez edit: stopped" in result.output


async def test_it_serves_until_cancelled(tmp_path: Path) -> None:
    editing = editing_of(tmp_path, "t", {})
    urls: list[str] = []
    up = asyncio.Event()

    def opener(url: str) -> None:
        urls.append(url)
        up.set()

    task = asyncio.create_task(waldiez.cli.edit.serve(editing, 0, opener))
    _ = await up.wait()
    base = urls[0].split("?")[0]
    assert "token" not in urls[0]  # what a browser is started with, others can read
    async with ClientSession() as session:
        async with session.get(f"{base}api/state", headers={TOKEN_HEADER: "t"}) as got:
            assert got.status == HTTPStatus.OK
        async with session.get(urls[0], allow_redirects=False) as opened:
            assert (opened.status, opened.headers["Location"]) == (303, "/?token=t")
        async with session.get(urls[0], allow_redirects=False) as again:
            assert again.status == HTTPStatus.FORBIDDEN
    _ = task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
