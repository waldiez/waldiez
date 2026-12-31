# SPDX-License-Identifier: Apache-2.0
"""``await waldiez.run(...)`` in a notebook's cell: on wactorz's fake provider, a person asked."""

import asyncio
import json
import threading
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

import waldiez
import waldiez.notebook
from tests.conftest import put, read
from tests.test_agent import REVIEW
from tests.test_cli_run import SCRIPT, with_editor, written
from waldiez.agent import InvalidInputError
from waldiez.engine.native import Question
from waldiez.local import LocalRunError
from waldiez.notebook import AskedBy, CellOperator, NoOneToAskError, StoppedError

if TYPE_CHECKING:
    from collections.abc import Callable

PICK = Question("Approve?", ("APPROVED", "revise"), "the draft")
WORDS = Question("Why?", (), "")


@pytest.fixture(autouse=True)
def fake_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_FAKE_SCRIPT", json.dumps(SCRIPT))


async def test_a_flow_runs_in_the_cell_told_as_it_goes(capsys: pytest.CaptureFixture[str]) -> None:
    outcome = await waldiez.run(REVIEW, {"id": "d1", "text": "hi"}, llm="fake")
    assert outcome.failure is None
    assert outcome.output == {"id": "d1", "text": "Clean draft, done."}
    told = capsys.readouterr().out.splitlines()
    assert told[:5] == [
        "── writer (review, turn 1)",
        "Clean draft, done.",
        "── critic (review, turn 2)",
        "APPROVED",
        "── review ended: approved (success)",
    ]
    assert told[5].startswith("done: success (approved, $0.0")


async def test_text_is_the_input_s_text_a_document_runs_and_show_false_is_quiet(
    capsys: pytest.CaptureFixture[str],
) -> None:
    outcome = await waldiez.run(str(REVIEW), "hi", llm="fake", show=False)
    assert outcome.output == {"id": None, "text": "Clean draft, done."}
    document = await waldiez.run(read(REVIEW), "hi", llm="fake", folder=REVIEW.parent, show=False)
    assert document.output == outcome.output
    assert capsys.readouterr().out == ""


async def test_input_that_breaks_the_schema_runs_nothing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(InvalidInputError, match="'text' is a required property"):
        _ = await waldiez.run(REVIEW, llm="fake")
    assert capsys.readouterr().out == ""


async def test_the_loader_s_warnings_are_said_first(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = read(REVIEW)
    put(raw, "participants.writer.prompt", "Fix {last.text}")  # the opener's: empty at first
    _ = await waldiez.run(written(tmp_path, raw), "hi", llm="fake")
    first = capsys.readouterr().out.splitlines()[0]
    assert first.startswith("warning: /participants/writer/prompt: ")


async def test_a_person_is_answered_by_ask_sync_or_async(tmp_path: Path) -> None:
    flow = with_editor(tmp_path)
    asked: list[Question] = []

    def approve(question: Question) -> str:
        asked.append(question)
        return "APPROVED"

    async def approve_later(question: Question) -> str:
        await asyncio.sleep(0)
        return approve(question)

    for ask in (approve, approve_later):
        outcome = await waldiez.run(flow, "hi", llm="fake", ask=ask, show=False)
        assert outcome.failure is None
    # The editor, once in each run, in words, the writer's draft before them.
    assert [(q.text, q.words, q.context) for q in asked] == [
        ("Your turn as editor.", True, "writer: Clean draft, done.")
    ] * 2


def reader(lines: list[str], prompts: list[str]) -> "Callable[[str], str]":
    def read_one(prompt: str) -> str:
        prompts.append(prompt)
        return lines.pop(0)

    return read_one


async def test_a_person_picks_by_number_or_name_and_is_told_when_it_is_neither(
    capsys: pytest.CaptureFixture[str],
) -> None:
    prompts: list[str] = []
    operator = CellOperator(reader(["3", "Revise"], prompts))
    assert await operator.ask(PICK) == "revise"
    assert prompts == ["Pick 1 to 2, or a name: "] * 2
    assert capsys.readouterr().out.splitlines() == [
        "  > the draft",
        "Approve?",
        "  1. APPROVED",
        "  2. revise",
        "  one of 1 to 2, or an option's name",
    ]
    words = CellOperator(reader(["", "too long"], prompts))
    assert await words.ask(WORDS) == "too long"  # nothing typed asks again, saying nothing
    assert capsys.readouterr().out == "Why?\n"


async def test_a_notebook_that_takes_no_typing_says_to_pass_ask() -> None:
    def no_stdin(_prompt: str) -> str:
        raise NotImplementedError

    with pytest.raises(NoOneToAskError, match="pass ask="):
        _ = await CellOperator(no_stdin).ask(WORDS)

    def ended(_prompt: str) -> str:
        raise EOFError

    with pytest.raises(NoOneToAskError):
        _ = await CellOperator(ended).ask(WORDS)


async def test_a_question_that_times_out_leaves_its_box_for_the_next() -> None:
    typed = threading.Event()
    lines = ["late"]

    def slow(_prompt: str) -> str:
        _ = typed.wait(5)
        return lines.pop(0)

    operator = CellOperator(slow)
    with pytest.raises(TimeoutError):
        _ = await operator.ask(Question("Why?", (), "", timeout_s=0.01))
    # Typed in the box left open, once the next question is asked.
    _ = asyncio.get_running_loop().call_later(0.05, typed.set)
    assert await operator.ask(WORDS) == "late"


async def test_a_line_typed_after_its_question_ended_is_not_the_next_answer() -> None:
    typed = threading.Event()
    lines = ["late", "fresh"]

    def slow(_prompt: str) -> str:
        _ = typed.wait(5)
        return lines.pop(0)

    operator = CellOperator(slow)
    with pytest.raises(TimeoutError):
        _ = await operator.ask(Question("Why?", (), "", timeout_s=0.01))
    typed.set()
    await asyncio.sleep(0.05)  # "late" read, with no question waiting for it
    assert await operator.ask(WORDS) == "fresh"


async def test_ask_answers_as_given() -> None:
    assert await AskedBy(lambda q: q.options[0]).ask(PICK) == "APPROVED"


def typing(monkeypatch: pytest.MonkeyPatch, lines: list[str]) -> list[str]:
    """The notebook's box, typed ``lines`` in; the prompts it showed."""
    prompts: list[str] = []
    monkeypatch.setattr(
        waldiez.notebook, "CellOperator", lambda: CellOperator(reader(lines, prompts))
    )
    return prompts


async def test_a_run_is_stepped_by_what_is_typed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    prompts = typing(monkeypatch, ["", "v", "x", "s", "G"])
    outcome = await waldiez.run(REVIEW, "hi", llm="fake", step=True)
    assert outcome.failure is None
    assert prompts == ["[s]tep, [g]o, [v]iew, [q]uit? "] * 5
    told = capsys.readouterr().out
    paused = [line for line in told.splitlines() if line.startswith("paused at")]
    # The start, then two steps; none once told to go.
    assert [line.split(" (")[0] for line in paused] == [
        "paused at the start of review, turn 0",
        "paused at the turn of review, turn 0",
        "paused at the turn of review, turn 1",
    ]
    assert '"history"' in told  # what it holds, shown
    assert "  s, g, v or q" in told
    assert "done: success" in told


async def test_quitting_at_a_pause_stops_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    _ = typing(monkeypatch, ["q"])
    with pytest.raises(StoppedError, match="the run was stopped"):
        _ = await waldiez.run(REVIEW, "hi", llm="fake", step=True, show=False)


async def test_a_stepped_run_goes_on_where_nothing_can_be_typed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_stdin(_prompt: str) -> str:
        raise NotImplementedError

    monkeypatch.setattr(waldiez.notebook, "CellOperator", lambda: CellOperator(no_stdin))
    outcome = await waldiez.run(REVIEW, "hi", llm="fake", step=True)
    assert outcome.failure is None
    assert capsys.readouterr().out.count("nothing can be typed here: going on") == 1


async def test_a_flow_runs_on_the_engine_asked_for_and_only_the_native_one_is_stepped() -> None:
    native = await waldiez.run(REVIEW, "hi", llm="fake", show=False)
    on_ag2 = await waldiez.run(REVIEW, "hi", llm="fake", show=False, engine="ag2")
    assert (on_ag2.output, on_ag2.failure) == (native.output, None)
    with pytest.raises(LocalRunError, match="the AG2 engine cannot be stepped yet"):
        _ = await waldiez.run(REVIEW, "hi", llm="fake", engine="ag2", step=True)
