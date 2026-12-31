# SPDX-License-Identifier: Apache-2.0
"""What ``waldiez run`` asks at the terminal for a run's input, when none is given."""

import json
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from tests.conftest import PROGRAM_S, put, read
from tests.test_agent import REVIEW
from tests.test_cli_run import SCRIPT, run, with_editor, written

if TYPE_CHECKING:
    from pydantic import JsonValue


@pytest.fixture(autouse=True)
def fake_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_FAKE_SCRIPT", json.dumps(SCRIPT))


def test_without_input_the_text_the_flow_needs_is_asked_for() -> None:
    code, out, _err = run(str(REVIEW), "--llm", "fake", given="hi\n")
    assert code == 0
    assert out.startswith("The run's input, text: ── writer (review, turn 1)\n")


def test_the_input_is_asked_until_something_is_typed_or_there_is_no_more() -> None:
    code, out, _err = run(str(REVIEW), "--llm", "fake", given="\n  \nhi\r\n")
    assert (code, out.count("The run's input, text: ")) == (0, 3)
    for where in ("--step", "--wactorz"):
        code, _out, err = run(str(REVIEW), "--llm", "fake", where, given="\n")
        assert (code, "the input ended before" in err) == (1, True)


@pytest.mark.skipif(sys.platform == "win32", reason="a pipe is read in a thread there")
def test_answers_piped_in_after_the_input_answer_the_run(tmp_path: Path) -> None:
    flow = with_editor(tmp_path, kind="human", prompt="Good?", options=["APPROVED", "no"])
    done = subprocess.run(  # noqa: S603  # this interpreter: a real pipe: all of it is there at once
        [sys.executable, "-m", "waldiez", "run", str(flow), "--llm", "fake"],
        input="hi\nAPPROVED\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=PROGRAM_S,
        check=False,
    )
    assert "the input ended" not in done.stderr
    assert (done.returncode, "Pick 1 to 2" in done.stdout) == (0, True)


def test_each_required_property_is_asked_as_its_type(tmp_path: Path) -> None:
    raw = read(REVIEW)
    schema: JsonValue = {
        "type": "object",
        "required": ["text", "count", "tags"],
        "properties": {
            "id": {"type": "string"},
            "text": {"type": "string", "description": "the draft"},
            "count": {"type": "integer"},
            "tags": {"type": "array"},
        },
    }
    put(raw, "agent.input_schema", schema)
    path = str(written(tmp_path, raw))
    code, out, err = run(path, "--llm", "fake", "--json", given="hi\n3\nnot json\n")
    assert code == 1  # 'not json' is no array: refused before it starts
    assert out == ""  # a program's to read: a person is asked on the error output
    assert "The run's input, text (the draft): " in err
    assert "The run's input, tags: " in err
    assert "'not json' is not of type 'array'" in err
    code, _out, _err = run(path, "--llm", "fake", "--json", given="hi\n3\n[1]\n")
    assert code == 0
    put(raw, "agent.input_schema", {"type": "object", "required": ["text"]})
    put(raw, "agent.output", {"text": "{result}"})
    code, out, _err = run(str(written(tmp_path, raw)), "--llm", "fake", given="hi\n")
    assert (code, out.startswith("The run's input, text: ")) == (0, True)


def test_a_flow_that_needs_no_input_asks_for_none(tmp_path: Path) -> None:
    raw = read(REVIEW)
    put(raw, "agent.input_schema", {"type": "object", "required": []})
    put(raw, "conversations.review.start.message", "Improve this draft:")
    code, out, _err = run(str(written(tmp_path, raw)), "--llm", "fake")
    assert code == 0
    assert out.startswith("── writer")
