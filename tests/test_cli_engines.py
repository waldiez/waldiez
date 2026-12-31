# SPDX-License-Identifier: Apache-2.0
"""``--engine``: a flow run, validated and exported on the engine it names, or the one asked for."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tests.conftest import not_installed, put, read
from tests.test_agent import REVIEW
from tests.test_cli_run import SCRIPT
from waldiez.cli import app


@pytest.fixture(autouse=True)
def fake_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_FAKE_SCRIPT", json.dumps(SCRIPT))


def cli(*args: str) -> tuple[int, str, str]:
    result = CliRunner().invoke(app, list(args))
    return result.exit_code, result.stdout, result.stderr


def on_ag2(tmp_path: Path, *, actor: bool = False) -> Path:
    """The review flow, naming the AG2 engine; ``actor``: with an actor, which no local run has."""
    raw = read(REVIEW)
    raw["engine"] = "ag2"
    if actor:
        put(raw, "participants.helper", {"kind": "agent", "name": "Helper", "actor": "helper"})
    path = tmp_path / "flow.waldiez"
    _ = path.write_text(json.dumps(raw), "utf-8")
    return path


@pytest.mark.parametrize("engine", ["ag2", "langgraph"])
def test_a_flow_runs_and_steps_as_on_the_native_engine(engine: str) -> None:
    plain = ["--llm", "fake", "-i", "hi"]
    for args in (plain, [*plain, "--step"]):
        native = cli("run", str(REVIEW), *args)
        assert cli("run", str(REVIEW), "--engine", engine, *args) == native
        assert native[0] == 0


def test_the_flows_engine_runs_it_unless_another_is_asked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    flow = str(on_ag2(tmp_path))
    given = '{"id": "d1", "text": "hi"}'
    monkeypatch.setattr("importlib.util.find_spec", not_installed)
    code, _out, err = cli("run", flow, "--llm", "fake", "-i", given)
    assert code == 1  # the flow's own: AG2
    assert "the AG2 engine needs its extra" in err
    code, _out, err = cli("run", flow, "--engine", "wactorz", "--llm", "fake", "-i", given)
    assert code == 0, err


def test_a_flow_that_asks_an_actor_runs_here_on_no_engine(tmp_path: Path) -> None:
    flow = str(on_ag2(tmp_path, actor=True))
    for chosen in ("ag2", "wactorz"):
        code, _out, err = cli("run", flow, "--engine", chosen, "--llm", "fake", "-i", "hi")
        assert code == 1
        assert "an agent participant asks another wactorz actor, and none runs here" in err


def test_validate_says_what_its_engine_cannot_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    flow = str(on_ag2(tmp_path, actor=True))
    assert cli("validate", flow)[0] == 0
    assert cli("validate", flow, "--engine", "wactorz")[0] == 0
    monkeypatch.setattr("importlib.util.find_spec", not_installed)
    code, out, _err = cli("validate", str(REVIEW), "--engine", "langgraph")
    assert code == 1
    assert "the LangGraph engine cannot run this yet: the LangGraph engine needs its extra" in out


def test_export_is_for_the_flows_engine_or_the_one_asked_for(tmp_path: Path) -> None:
    flow = str(on_ag2(tmp_path))
    assert cli("export", flow, "-o", str(tmp_path / "own"))[0] == 0
    assert "ag2[anthropic]>=" in (tmp_path / "own" / "requirements.txt").read_text("utf-8")
    assert (tmp_path / "own" / "agents.py").is_file()  # AG2 code
    code, out, _err = cli("export", flow, "-o", str(tmp_path / "out"), "--engine", "wactorz")
    assert code == 0
    assert "waldiez[ag2]" not in (tmp_path / "out" / "requirements.txt").read_text("utf-8")
    assert "Run it here, from the folder: python run.py" in out


def test_a_folder_that_cannot_be_made_is_said(tmp_path: Path) -> None:
    taken = tmp_path / "taken"
    _ = taken.write_text("a file")
    done = CliRunner().invoke(app, ["export", str(REVIEW), "-o", str(taken / "under")])
    assert (done.exit_code, "not exported: " in done.output) == (1, True)
    assert "Traceback" not in done.output
