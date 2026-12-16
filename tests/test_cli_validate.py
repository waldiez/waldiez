# SPDX-License-Identifier: Apache-2.0
"""``waldiez validate``: whether a flow loads, and runs here, said with where."""

import json
from pathlib import Path
from typing import TYPE_CHECKING, cast

from typer.testing import CliRunner

import waldiez
from tests.conftest import obj, put, read
from tests.test_agent import REVIEW
from waldiez.cli import app

if TYPE_CHECKING:
    from pydantic import JsonValue


def written(tmp_path: Path, flow: object, name: str = "flow.waldiez") -> Path:
    path = tmp_path / name
    _ = path.write_text(json.dumps(flow), "utf-8")
    return path


def test_a_valid_flow_says_so() -> None:
    result = CliRunner().invoke(app, ["validate", str(REVIEW)])
    assert result.exit_code == 0
    assert result.output == f"{REVIEW}: valid (as an export)\n"


def test_every_error_is_said_with_where_it_is(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "conversations.review.max_turns", 0)
    put(raw, "participants.writer.writes", "a.b")
    result = CliRunner().invoke(app, ["validate", str(written(tmp_path, raw))])
    assert result.exit_code == 1
    [head, *lines] = result.output.splitlines()
    assert head.endswith(": 2 errors (as an export)")
    assert [line.split(":")[0] for line in lines] == ["  error", "  error"]
    assert any("/conversations/review/max_turns" in line for line in lines)


def test_one_error_is_said_as_one(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "conversations.review.max_turns", 0)
    result = CliRunner().invoke(app, ["validate", str(written(tmp_path, raw))])
    assert result.output.splitlines()[0].endswith(": 1 error (as an export)")


def test_the_data_path_adds_the_flow_runners_refusals(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "tools", {"lookup": {"kind": "module", "ref": "tools:lookup"}})
    path = written(tmp_path, raw)
    assert CliRunner().invoke(app, ["validate", str(path)]).exit_code == 0
    refused = CliRunner().invoke(app, ["validate", "--data", str(path)])
    assert refused.exit_code == 1
    assert "(on the flow runner)" in refused.output
    assert "/tools/lookup" in refused.output


def test_what_the_engine_cannot_run_yet_is_an_error(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "participants.critic", {"kind": "human", "name": "Critic", "options": ["x" * 61]})
    result = CliRunner().invoke(app, ["validate", str(written(tmp_path, raw))])
    assert result.exit_code == 1
    assert "/participants/critic: the native engine cannot run this yet: option" in result.output


def test_a_flow_for_another_engine_is_said_to_run_natively_on_wactorz(tmp_path: Path) -> None:
    raw = read(REVIEW)
    raw["engine"] = "ag2"
    result = CliRunner().invoke(app, ["validate", str(written(tmp_path, raw))])
    assert result.exit_code == 0
    assert "  warning: /engine: on wactorz (exported, or on the flow runner)" in result.output


def test_warnings_are_said_and_do_not_fail_it(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "agent.schedule_input", {"text": "never used"})
    result = CliRunner().invoke(app, ["validate", str(written(tmp_path, raw))])
    assert result.exit_code == 0
    assert "  warning: /agent/schedule_input: ignored: the agent has no schedule" in result.output


def test_a_07_file_is_refused_with_what_to_do(tmp_path: Path) -> None:
    path = written(tmp_path, {"type": "flow", "version": "0.7.1", "data": {}})
    result = CliRunner().invoke(app, ["validate", str(path)])
    assert result.exit_code == 1
    assert "this is a waldiez 0.7 flow (written by waldiez 0.7.1)" in result.output


def test_the_result_as_json(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "conversations.review.max_turns", 0)
    result = CliRunner().invoke(app, ["validate", "--json", "--data", str(written(tmp_path, raw))])
    said = obj(cast("JsonValue", json.loads(result.output)))
    assert (said["ok"], said["path"]) == (False, "data")
    problems = said["problems"]
    assert isinstance(problems, list)
    [problem] = problems
    assert obj(problem)["pointer"] == "/conversations/review/max_turns"
    assert obj(problem)["severity"] == "error"


def test_a_file_that_is_not_there_is_a_usage_error(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["validate", str(tmp_path / "gone.waldiez")])
    assert result.exit_code == 2  # noqa: PLR2004  # click's usage error


def test_the_version_is_said() -> None:
    result = CliRunner().invoke(app, ["--version"])
    assert (result.exit_code, result.output) == (0, f"waldiez {waldiez.__version__}\n")


def test_each_commands_help_ends_with_examples_and_no_markup() -> None:
    commands: list[list[str]] = [[], ["run"], ["validate"], ["export"], ["tools"], ["edit"]]
    for command in commands:
        said = CliRunner().invoke(app, [*command, "--help"], terminal_width=100).output
        assert "Examples:" in said
        assert "$ waldiez " in said
        assert "``" not in said
