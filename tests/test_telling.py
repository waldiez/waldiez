# SPDX-License-Identifier: Apache-2.0
"""What is told at a terminal is shown there, whatever it would have the terminal do."""

import json

import pytest

from waldiez.cli.terminal import telling
from waldiez.engine.native import Question
from waldiez.export._workflow import terminal
from waldiez.telling import event_lines, pause_line, plain, question_lines

#: A line, then the orders that would erase it, and a direction mark, and a one-character CSI.
HIDES = "os.system('evil')\x1b[2K\x1b[1A\u202e\x9b2J\ttab"
SHOWN = "os.system('evil')\\u001b[2K\\u001b[1A\\u202e\\u009b2J\ttab"


def test_a_terminals_orders_are_written_out() -> None:
    assert plain(HIDES) == terminal.plain(HIDES) == SHOWN
    assert plain("é\n漢字 👋") == "é\n漢字 👋"


def test_turns_questions_and_pauses_hide_nothing() -> None:
    turn = event_lines({"event": "turn", "speaker": HIDES, "text": HIDES})
    assert turn == [f"── {SHOWN} (None, turn None)", SHOWN]
    done = event_lines({"event": "done", "outcome": "success", "output": {"text": HIDES}})
    assert "\x9b" not in "\n".join(done)
    asked = question_lines(Question("Run it?", ("run", HIDES), context=HIDES, timeout_s=None))
    assert asked == [f"  > {SHOWN}", "Run it?", "  1. run", f"  2. {SHOWN}"]
    assert SHOWN in pause_line({"why": HIDES})


def test_an_event_as_json_is_still_json(capsys: pytest.CaptureFixture[str]) -> None:
    with telling(as_json=True) as tell:
        tell({"text": HIDES})
        print("a tool prints")  # noqa: T201
    line = capsys.readouterr().out
    assert "\x9b" not in line
    assert json.loads(line) == {"text": HIDES}
