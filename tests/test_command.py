# SPDX-License-Identifier: Apache-2.0
"""The ``waldiez`` command's entry: its settings file in the environment before the commands."""

import io
import os
import sys
import warnings
from pathlib import Path

import pytest

import waldiez.cli
from waldiez.command import main, settings_file

NAME = "WALDIEZ_COMMAND_TEST"


@pytest.mark.parametrize(
    ("argv", "named"),
    [
        (["edit", "--env-file", "../wactorz/.env"], "../wactorz/.env"),
        (["run", "f.waldiez", "--env-file=s.env", "-i", "x"], "s.env"),
        (["edit", "flows"], ".env"),
        (["edit", "--env-file"], ".env"),  # no value: typer says so
    ],
)
def test_the_file_named_else_the_one_here(argv: list[str], named: str) -> None:
    assert settings_file(argv) == Path(named)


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


def _heard(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What is warned of once the command runs, of asyncssh's code and of a tool's."""
    with warnings.catch_warnings(record=True) as caught:
        _ = _ran(monkeypatch, ["edit"])
        for module in ("asyncssh.crypto.dsa", "tools"):
            warnings.warn_explicit(module, UserWarning, f"{module}.py", 1, module=module)
    return [str(warning.message) for warning in caught]


def test_asyncssh_s_warnings_are_not_the_reader_s(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WACTORZ_ENV_FILE", "")
    with warnings.catch_warnings():
        warnings.resetwarnings()
        assert _heard(monkeypatch) == ["tools"]
        warnings.simplefilter("always")  # as `python -W always` asks
        assert _heard(monkeypatch) == ["asyncssh.crypto.dsa", "tools"]


def test_the_terminal_is_utf_8_whatever_the_code_page(monkeypatch: pytest.MonkeyPatch) -> None:
    # A file or a pipe on Windows has the system's code page, which has no "──".
    piped = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", piped)
    _ = _ran(monkeypatch, ["edit"])
    _ = piped.write("── done")
    piped.flush()
    assert piped.buffer.getvalue().decode() == "── done"
