# SPDX-License-Identifier: Apache-2.0
"""An exported folder as a project of its own: its flow, its ``run.py``, and exported again."""

import ast
import json
import runpy
import shlex
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from typer.testing import CliRunner

import waldiez.command
from tests.conftest import PROGRAM_S, put, read
from tests.test_agent import REVIEW
from waldiez.cli import app
from waldiez.command import run_exported
from waldiez.export import ExportError, export
from waldiez.flow import load

if TYPE_CHECKING:
    from waldiez.flow.model import JsonObject


def _ran(monkeypatch: pytest.MonkeyPatch, flow: Path, argv: list[str]) -> list[str]:
    """The command line `run_exported` hands the command, given ``argv``."""
    seen: list[str] = []
    monkeypatch.setattr(sys, "argv", ["run.py"])
    monkeypatch.setattr(waldiez.command, "main", lambda: seen.extend(sys.argv))
    run_exported(flow, argv)
    return seen


def test_the_folder_holds_the_flow_readable_and_a_script_that_runs_it(tmp_path: Path) -> None:
    done = export(REVIEW, tmp_path / "out", agent=True)
    assert load(done.folder / "flow.waldiez").flow == load(REVIEW).flow
    assert done.here_command == "python run.py"
    script = (done.folder / "run.py").read_text("utf-8")
    assert 'run_exported(Path(__file__).resolve().parent / "flow.waldiez")' in script
    readme = (done.folder / "README.md").read_text("utf-8")
    assert '## Run it here\n\n```sh\npython run.py "the input"\n```' in readme
    assert "waldiez export flow.waldiez --agent -o . --module draft_review --force" in readme


def test_run_py_is_waldiez_run_on_the_flow_with_the_folders_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    flow = tmp_path / "flow.waldiez"
    start = ["waldiez", "run", str(flow)]
    assert _ran(monkeypatch, flow, ["a draft", "--llm", "fake"]) == [
        *start,
        *["-i", "a draft", "--llm", "fake"],
    ]
    assert _ran(monkeypatch, flow, []) == start
    _ = (tmp_path / ".env").write_text("LLM_PROVIDER=fake\n", "utf-8")
    env = ["--env-file", str(tmp_path / ".env")]
    assert _ran(monkeypatch, flow, ["--step"]) == [*start, "--step", *env]
    assert _ran(monkeypatch, flow, ["--env-file=mine.env"]) == [*start, "--env-file=mine.env"]
    monkeypatch.setattr(sys, "argv", ["run.py", "given"])
    seen: list[str] = []
    monkeypatch.setattr(waldiez.command, "main", lambda: seen.extend(sys.argv))
    run_exported(flow)  # its own arguments, by default
    assert seen == [*start, "-i", "given", *env]


def test_run_py_runs_the_flow_from_anywhere(tmp_path: Path) -> None:
    done = export(REVIEW, tmp_path / "out", agent=True)
    ran = subprocess.run(  # noqa: S603  # this interpreter, on the script just written
        [sys.executable, str(done.folder / "run.py"), "a draft", "--llm", "fake", "--json"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=PROGRAM_S,
    )
    assert ran.returncode == 0, ran.stderr
    last = cast("JsonObject", json.loads(ran.stdout.splitlines()[-1]))
    assert (last["event"], last["outcome"]) == ("done", "success")


def test_run_py_does_nothing_when_imported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    done = export(REVIEW, tmp_path / "out", agent=True)
    monkeypatch.setattr(waldiez.command, "main", lambda: pytest.fail("ran"))
    _ = runpy.run_path(str(done.folder / "run.py"), run_name="run")


def test_a_flow_that_asks_wactorz_agents_runs_only_there(tmp_path: Path) -> None:
    raw = read(REVIEW)
    asker: JsonObject = {"kind": "agent", "name": "Critic", "actor": "style-critic"}
    put(raw, "participants.critic", asker)
    done = export(raw, tmp_path / "out", origin=tmp_path, agent=True)
    assert done.here_command is None
    readme = (done.folder / "README.md").read_text("utf-8")
    assert "It asks wactorz agents (`style-critic`), so it runs only on wactorz" in readme
    source = tmp_path / "asks.waldiez"
    _ = source.write_text(json.dumps(raw), "utf-8")
    said = CliRunner().invoke(app, ["export", "--agent", str(source), "-o", str(tmp_path / "said")])
    assert said.exit_code == 0
    assert "Run it here" not in said.output
    assert said.output.splitlines()[-1].startswith("Run it on wactorz, from the folder: ")


def test_it_is_exported_again_into_its_own_folder(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "tools", {"count": {"kind": "module", "ref": "tools:count"}})
    put(raw, "participants.writer.tools", ["count"])
    _ = (tmp_path / "tools.py").write_text("def count(t: str) -> int:\n    return 1\n", "utf-8")
    source = tmp_path / "review.waldiez"
    _ = source.write_text(json.dumps(raw), "utf-8")
    done = export(source, tmp_path / "out", agent=True)
    flow = done.folder / "flow.waldiez"
    changed = read(flow)
    put(changed, "agent.description", "Changed in the folder.")
    _ = flow.write_text(json.dumps(changed), "utf-8")
    again = export(flow, done.folder, module=done.module, force=True, agent=True)
    assert again.written[-1] == "tools.py"
    assert "Changed in the folder." in (done.folder / "draft_review.py").read_text("utf-8")
    assert (done.folder / "tools.py").read_text("utf-8").startswith("def count")


def test_nothing_is_named_as_the_folders_run_py(tmp_path: Path) -> None:
    with pytest.raises(ExportError, match="the agent's module: a module named 'run' would be"):
        _ = export(REVIEW, tmp_path / "out", module="run", agent=True)
    raw = read(REVIEW)
    put(raw, "tools", {"count": {"kind": "module", "ref": "run:count"}})
    put(raw, "participants.writer.tools", ["count"])
    _ = (tmp_path / "run.py").write_text("def count(t: str) -> int:\n    return 1\n", "utf-8")
    with pytest.raises(ExportError, match=r"/tools/count/ref: a module named 'run' would be"):
        _ = export(raw, tmp_path / "out", origin=tmp_path, agent=True)


def test_the_readme_runs_the_flow_on_its_own_example(tmp_path: Path) -> None:
    given: JsonObject = {"text": "C:\\bees", "it's": [1, True, None]}
    raw = read(REVIEW)
    put(raw, "agent.input_schema", {"type": "object", "examples": [given]})
    done = export(raw, tmp_path / "out", agent=True)
    readme = (done.folder / "README.md").read_text("utf-8")
    line = next(text for text in readme.splitlines() if text.startswith("python run.py "))
    assert json.loads(shlex.split(line)[2]) == given
    script = ast.parse((done.folder / "run.py").read_text("utf-8"))
    assert f"\n    {line}\n" in str(ast.get_docstring(script, clean=False))
