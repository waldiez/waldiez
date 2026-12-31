# SPDX-License-Identifier: Apache-2.0
"""The ``waldiez`` command's entry: its settings file in the environment before the commands."""

import io
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

import waldiez.cli
from waldiez.command import main
from waldiez.settings import left_out, put_here, settings_file

NAME = "WALDIEZ_COMMAND_TEST"


@pytest.mark.parametrize(
    ("argv", "named"),
    [
        (["edit", "--env-file", "../wactorz/.env"], "../wactorz/.env"),
        (["run", "f.waldiez", "--env-file=s.env", "-i", "x"], "s.env"),
        (["edit", "flows"], None),
        (["edit", "--env-file"], None),  # no value: typer says so
    ],
)
def test_the_file_named(argv: list[str], named: str | None) -> None:
    assert settings_file(argv) == (None if named is None else Path(named))


def _unset(monkeypatch: pytest.MonkeyPatch) -> None:
    """The variable unset, and again after the test: a bare delenv of one unset records nothing."""
    monkeypatch.setenv(NAME, "")
    monkeypatch.delenv(NAME)


def _ran(monkeypatch: pytest.MonkeyPatch, argv: list[str]) -> list[str | None]:
    """The variable as the commands saw it, once ``argv`` was run."""
    seen: list[str | None] = []
    monkeypatch.setattr(sys, "argv", ["waldiez", *argv])
    monkeypatch.setattr(waldiez.cli, "main", lambda: seen.append(os.environ.get(NAME)))
    main()
    return seen


def test_the_settings_are_read_before_the_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = tmp_path / "settings.env"
    _ = settings.write_text(f"{NAME}=from-the-file\n")
    _unset(monkeypatch)
    assert _ran(monkeypatch, ["edit", "--env-file", str(settings)]) == ["from-the-file"]


def test_the_environment_wins_over_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ = (tmp_path / ".env").write_text(f"{NAME}=from-the-file\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(NAME, "set")
    assert _ran(monkeypatch, ["edit"]) == ["set"]


def test_the_editor_takes_no_programs_from_a_file_it_was_not_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ = (tmp_path / ".env").write_text(f"{NAME}=from-the-file\nWALDIEZ_MCP_SERVERS=s.toml\n")
    monkeypatch.chdir(tmp_path)

    def servers(argv: list[str]) -> str | None:
        _unset(monkeypatch)
        monkeypatch.setenv("WALDIEZ_MCP_SERVERS", "")
        monkeypatch.delenv("WALDIEZ_MCP_SERVERS")
        assert _ran(monkeypatch, argv) == ["from-the-file"]
        return os.environ.get("WALDIEZ_MCP_SERVERS")

    assert servers(["edit", "."]) is None
    assert left_out(os.environ) == ["WALDIEZ_MCP_SERVERS"]
    assert servers(["edit", "--env-file", ".env"]) == "s.toml"
    assert left_out(os.environ) == []
    assert servers(["run", "f.waldiez"]) == "s.toml"  # which runs the folder's code anyway


def test_no_file_reads_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    _unset(monkeypatch)
    assert _ran(monkeypatch, ["edit"]) == [None]


def test_no_settings_file_but_those_is_looked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # wactorz would take one it finds above where it is installed, and the keys in it.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WACTORZ_ENV_FILE", "")
    monkeypatch.delenv("WACTORZ_ENV_FILE")
    _ = _ran(monkeypatch, ["edit"])
    assert os.environ["WACTORZ_ENV_FILE"] == ""
    monkeypatch.setenv("WACTORZ_ENV_FILE", "mine.env")
    _ = _ran(monkeypatch, ["edit"])
    assert os.environ["WACTORZ_ENV_FILE"] == "mine.env"


def test_a_script_reads_the_working_folders_settings_and_none_above(tmp_path: Path) -> None:
    folder = tmp_path / "flows"
    folder.mkdir()
    _ = (tmp_path / ".env").write_text("LLM_API_KEY=not-this-flows\n", "utf-8")
    _ = (folder / ".env").write_text("LLM_MODEL=the-folders\n", "utf-8")
    script = folder / "script.py"
    lines = [
        "import waldiez",
        "_ = waldiez.run",
        "from wactorz.config import CONFIG",
        "print(CONFIG.llm_model, repr(CONFIG.llm_api_key))",
    ]
    _ = script.write_text("\n".join(lines), "utf-8")
    names = ("LLM_MODEL", "LLM_API_KEY", "WACTORZ_ENV_FILE")
    environ = {k: v for k, v in os.environ.items() if k not in names}
    ran = subprocess.run(  # noqa: S603  # this Python, on a script written here
        [sys.executable, str(script)],
        cwd=folder,
        env=environ,
        capture_output=True,
        text=True,
        check=True,
    )
    assert ran.stdout.split() == ["the-folders", "''"]


def test_settings_wactorz_has_read_are_left_as_they_are(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _ = (tmp_path / ".env").write_text(f"{NAME}=late\n", "utf-8")
    _unset(monkeypatch)
    monkeypatch.setenv("WACTORZ_ENV_FILE", "")
    monkeypatch.setitem(sys.modules, "wactorz.config", ModuleType("wactorz.config"))
    put_here()
    assert NAME not in os.environ
    monkeypatch.delitem(sys.modules, "wactorz.config")
    put_here()
    assert os.environ.pop(NAME) == "late"


def test_the_terminal_is_utf_8_whatever_the_code_page(monkeypatch: pytest.MonkeyPatch) -> None:
    # A file or a pipe on Windows has the system's code page, which has no "──".
    piped = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", piped)
    _ = _ran(monkeypatch, ["edit"])
    _ = piped.write("── done")
    piped.flush()
    assert piped.buffer.getvalue().decode() == "── done"


def test_a_settings_file_that_is_not_text_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = tmp_path / "settings.env"
    _ = settings.write_text(f"{NAME}=marked\n", "utf-8-sig")
    _unset(monkeypatch)
    assert _ran(monkeypatch, ["edit", "--env-file", str(settings)]) == ["marked"]
    _ = settings.write_text(f"{NAME}=x\n", "utf-16")
    with pytest.raises(SystemExit, match=r"settings\.env cannot be read"):
        _ = _ran(monkeypatch, ["edit", "--env-file", str(settings)])
