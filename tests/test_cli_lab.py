# SPDX-License-Identifier: Apache-2.0
"""``waldiez lab``: JupyterLab started as it is, or what to install for it."""

import runpy
import sys
from importlib import metadata

import pytest
from typer.testing import CliRunner

from waldiez._version import __version__
from waldiez.cli import app

WANTED = 'pip install "waldiez-jupyter>=0.8.0a0,<0.9"'


def installed(monkeypatch: pytest.MonkeyPatch, version: str | None) -> list[list[str]]:
    """waldiez-jupyter at ``version`` (None: not there); the command lines Lab is started with."""
    started: list[list[str]] = []

    def version_of(package: str) -> str:
        assert package == "waldiez-jupyter"
        if version is None:
            raise metadata.PackageNotFoundError(package)
        return version

    def run_module(name: str, *, run_name: str) -> None:
        assert (name, run_name) == ("jupyterlab", "__main__")
        started.append(sys.argv)

    monkeypatch.setattr(metadata, "version", version_of)
    monkeypatch.setattr(runpy, "run_module", run_module)
    monkeypatch.setattr(sys, "argv", ["waldiez", "lab"])
    return started


@pytest.mark.parametrize(
    ("given", "passed"),
    [
        ([], []),
        (
            ["flows/", "--no-browser", "--port", "9999"],
            ["flows/", "--no-browser", "--port", "9999"],
        ),
        (["--ServerApp.root_dir=flows"], ["--ServerApp.root_dir=flows"]),
        (["--", "--help"], ["--help"]),
    ],
)
def test_lab_is_started_with_what_it_is_given_and_nothing_else(
    monkeypatch: pytest.MonkeyPatch, given: list[str], passed: list[str]
) -> None:
    started = installed(monkeypatch, __version__)
    result = CliRunner().invoke(app, ["lab", *given])
    assert result.exit_code == 0, result.output
    assert started == [["jupyter-lab", *passed]]


@pytest.mark.parametrize(
    ("version", "said"),
    [
        (None, f"waldiez lab: it needs waldiez-jupyter: {WANTED}\n"),
        (
            "0.7.1",
            f"waldiez lab: waldiez-jupyter 0.7.1 is not for waldiez {__version__}: {WANTED}\n",
        ),
    ],
)
def test_without_the_package_for_this_waldiez_it_says_what_to_install(
    monkeypatch: pytest.MonkeyPatch, version: str | None, said: str
) -> None:
    started = installed(monkeypatch, version)
    result = CliRunner().invoke(app, ["lab"])
    assert (result.exit_code, result.stderr, started) == (1, said, [])
