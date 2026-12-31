# SPDX-License-Identifier: Apache-2.0
"""``waldiez.start(...)``: a run drawn in a notebook's view, answered and stopped from it."""

import asyncio
import json
import sys
import threading
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Protocol, cast, final

import pytest
from wactorz.agents.llm.providers.fake import FakeProvider

import waldiez
import waldiez.widget
from tests.conftest import PATIENCE, read
from tests.test_agent import REVIEW
from tests.test_cli_run import SCRIPT, with_editor
from waldiez.agent import InvalidInputError
from waldiez.engine.debug import Stepper
from waldiez.engine.native import Question
from waldiez.local import LocalRunError
from waldiez.widget import FlowWidget, LiveView, Running, StoppedError

if TYPE_CHECKING:
    from waldiez.flow.model import JsonObject


@pytest.fixture(autouse=True)
def fake_model(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("LLM_FAKE_SCRIPT", json.dumps(SCRIPT))
    built = tmp_path / "widget.js"  # CI's Python job does not build the frontend
    _ = built.write_text("export default {};", "utf-8")
    monkeypatch.setattr(waldiez.widget, "SCRIPT", built)


class Comm(Protocol):
    """The kernel's side of a widget, as used here: how it is typed depends on what is installed."""

    def handle_msg(self, msg: dict[str, object]) -> None: ...


async def said(widget: FlowWidget, *contents: object) -> None:
    """``contents`` sent from the view, as ipykernel hands a widget them: in another thread."""
    comm = cast("Comm", widget.comm)
    buffers: list[bytes] = []
    data = [{"method": "custom", "content": content} for content in contents]
    messages: list[dict[str, object]] = [{"content": {"data": d}, "buffers": buffers} for d in data]

    def handed_over() -> None:
        for message in messages:
            comm.handle_msg(message)

    await asyncio.to_thread(handed_over)
    await asyncio.sleep(0)


async def until(done: "asyncio.Future[object] | Running") -> None:
    async with asyncio.timeout(PATIENCE):
        while not (done.done if isinstance(done, Running) else done.done()):  # noqa: ASYNC110  # nothing else says it ended
            await asyncio.sleep(0.005)


async def test_a_run_is_drawn_and_its_outcome_awaited(capsys: pytest.CaptureFixture[str]) -> None:
    running = waldiez.start(REVIEW, {"id": "d1", "text": "hi"}, llm="fake")
    outcome = await running
    assert outcome.output == {"id": "d1", "text": "Clean draft, done."}
    widget = running.widget
    assert widget.flow == read(REVIEW)
    events: list[JsonObject] = widget.events
    assert [e["event"] for e in events] == ["speaking", "turn", "speaking", "turn", "end", "done"]
    assert [e["seq"] for e in events] == [1, 2, 3, 4, 5, 6]
    assert {str(e["run"]) for e in events} == set(widget.times)
    timed = cast("dict[str, float]", next(iter(widget.times.values())))
    assert timed["ended"] >= timed["began"]
    assert "FlowWidget" in capsys.readouterr().out  # shown (outside a notebook, as its repr)
    assert running.done


async def test_a_person_answers_in_the_view(tmp_path: Path) -> None:
    running = waldiez.start(with_editor(tmp_path), "hi", llm="fake")
    widget = running.widget
    async with asyncio.timeout(PATIENCE):
        while widget.questions == []:  # noqa: ASYNC110  # nothing else says it asked
            await asyncio.sleep(0.005)
    asked: JsonObject = widget.questions[0]
    assert (asked["text"], asked["options"], asked["context"]) == (
        "Your turn as editor.",
        [],
        "writer: Clean draft, done.",
    )
    assert asked["run"] == widget.events[0]["run"]
    await said(widget, {"type": "answer", "id": "nobody", "answer": "x"})  # no such question
    await said(widget, {"type": "answer", "id": asked["id"], "answer": 7})  # not words
    await said(widget, {"type": "nothing"})
    await said(widget, "?")  # not an object
    assert not running.done
    await said(widget, {"type": "answer", "id": asked["id"], "answer": "APPROVED"})
    await said(widget, {"type": "answer", "id": asked["id"], "answer": "again"})  # answered once
    outcome = await running
    assert outcome.failure is None
    assert widget.questions == []


async def test_events_go_one_by_one_and_whole_now_and_then(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[JsonObject] = []

    def send(_widget: FlowWidget, content: "JsonObject") -> None:
        sent.append(content)

    monkeypatch.setattr(FlowWidget, "send", send)
    view = LiveView(FlowWidget(flow={}))
    whole: list[int] = []
    for n in range(1, 11):
        view.tell({"event": "done" if n == 10 else "turn"})  # noqa: PLR2004  # the last
        told = len(cast("list[JsonObject]", view.widget.events))
        whole += [n] if told == n else []
    assert whole == [1, 2, 4, 8, 10]
    assert [cast("JsonObject", s["event"])["seq"] for s in sent] == [3, 5, 6, 7, 9]
    await said(view.widget, {"type": "nothing"})
    assert sent[-1] == {"type": "heard"}  # whatever it was: the kernel is there


async def test_the_cell_awaiting_a_run_is_told_it_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    told: list[object] = []

    def send_state(_widget: FlowWidget, key: object = None) -> None:
        told.append(key)

    running = waldiez.start(REVIEW, "hi", llm="fake")
    await until(running)
    monkeypatch.setattr(FlowWidget, "send_state", send_state)
    _ = await running
    assert told == [["events", "times", "questions"]]


async def test_ask_answers_in_the_person_s_place(tmp_path: Path) -> None:
    running = waldiez.start(str(with_editor(tmp_path)), "hi", llm="fake", ask=lambda _q: "APPROVED")
    assert (await running).failure is None
    assert running.widget.questions == []


async def test_a_document_runs_from_its_folder() -> None:
    running = waldiez.start(read(REVIEW), "hi", llm="fake", folder=REVIEW.parent)
    assert (await running).failure is None


async def test_stop_from_the_view_or_the_handle_says_stopped(tmp_path: Path) -> None:
    flow = with_editor(tmp_path)
    for stop in ("view", "handle"):
        running = waldiez.start(flow, "hi", llm="fake")
        await asyncio.sleep(0.05)  # waiting on the editor
        if stop == "view":
            await said(running.widget, {"type": "stop", "run": "any"})
        else:
            running.stop()
        with pytest.raises(StoppedError, match="the run was stopped"):
            _ = await running
        last: JsonObject = running.widget.events[-1]
        assert (last["event"], last["outcome"]) == ("done", "stopped")
        assert running.widget.questions == []


async def test_a_cell_interrupted_while_awaiting_does_not_stop_the_run(tmp_path: Path) -> None:
    running = waldiez.start(with_editor(tmp_path), "hi", llm="fake", ask=_slowly)
    awaiting = asyncio.ensure_future(_awaited(running))
    await asyncio.sleep(0.01)
    _ = awaiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await awaiting
    assert not running.done
    assert (await running).failure is None


async def _slowly(_question: Question) -> str:
    await asyncio.sleep(0.1)
    return "APPROVED"


async def _awaited(running: Running) -> object:
    return await running


async def test_a_run_that_breaks_is_said_broken_and_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(*_args: object, **_kwargs: object) -> object:
        raise ConnectionRefusedError

    monkeypatch.setattr(FakeProvider, "complete", broken)
    running = waldiez.start(REVIEW, "hi", llm="fake")
    await until(running)
    last: JsonObject = running.widget.events[-1]
    assert (last["event"], last["outcome"]) == ("done", "error")
    with pytest.raises(ConnectionRefusedError):
        _ = await running


async def test_what_cannot_run_is_refused_before_anything_is_shown(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(InvalidInputError, match="'text' is a required property"):
        _ = waldiez.start(REVIEW, llm="fake")
    with pytest.raises(LocalRunError, match="the AG2 engine cannot be stepped yet"):
        _ = waldiez.start(REVIEW, "hi", llm="fake", engine="ag2", step=True)
    assert capsys.readouterr().out == ""


async def test_a_run_is_drawn_on_the_engine_asked_for() -> None:
    outcome = await waldiez.start(REVIEW, "hi", llm="fake", engine="ag2")
    assert outcome.output == {"id": None, "text": "Clean draft, done."}


async def test_an_unbuilt_view_says_to_build_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(waldiez.widget, "SCRIPT", tmp_path / "none.js")
    with pytest.raises(RuntimeError, match="make build"):
        _ = waldiez.start(REVIEW, "hi", llm="fake")


async def test_a_question_that_times_out_leaves_the_view() -> None:
    view = LiveView(FlowWidget(flow={}))
    with pytest.raises(TimeoutError):
        _ = await view.ask(Question("Why?", (), "", timeout_s=0.01))
    assert view.widget.questions == []
    await said(view.widget, {"type": "stop"})  # nothing to stop yet: nothing happens


async def held(running: Running, pauses: int) -> None:
    """Until the run has been held ``pauses`` times."""
    async with asyncio.timeout(PATIENCE):
        while await paused_in(running) < pauses:  # noqa: ASYNC110  # nothing else says it is held
            await asyncio.sleep(0.005)


async def paused_in(running: Running) -> int:
    await said(running.widget, {"type": "events"})  # all so far, not only those handed over whole
    events: list[JsonObject] = running.widget.events
    return sum(e["event"] == "paused" for e in events)


async def test_a_run_is_stepped_from_the_view() -> None:
    running = waldiez.start(REVIEW, "hi", llm="fake", step=True)
    assert running.widget.stepped
    await held(running, 1)
    first: JsonObject = running.widget.events[0]
    assert (first["event"], first["seq"]) == ("paused", 1)
    assert cast("JsonObject", first["stop"])["kind"] == "start"
    await said(running.widget, {"type": "nothing"})  # no action: still held
    await asyncio.sleep(0.02)
    assert await paused_in(running) == 1
    await said(running.widget, {"type": "step"})
    await held(running, 2)
    # Paused before it got anywhere: held at the next stop.
    await said(running.widget, {"type": "go"}, {"type": "pause"})
    await held(running, 3)
    await said(running.widget, {"type": "go"})
    before = await paused_in(running)
    assert (await running).failure is None
    assert await paused_in(running) == before  # told to go: not held again


async def test_what_the_view_says_is_done_on_the_runs_own_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    told: list[tuple[str, bool]] = []

    def tell(_stepper: Stepper, action: str) -> None:
        told.append((action, threading.current_thread() is threading.main_thread()))

    monkeypatch.setattr(Stepper, "tell", tell)
    view = LiveView(FlowWidget(flow={}), stepper=Stepper())
    await said(view.widget, {"type": "step"})
    assert told == [("step", True)]


async def test_a_held_run_is_stopped_and_one_not_stepped_is_never_held() -> None:
    running = waldiez.start(REVIEW, "hi", llm="fake", step=True)
    await held(running, 1)
    await said(running.widget, {"type": "stop"})
    with pytest.raises(StoppedError):
        _ = await running
    plain = waldiez.start(REVIEW, "hi", llm="fake")
    await said(plain.widget, {"type": "pause"})
    assert (await plain).failure is None
    assert not plain.widget.stepped
    assert await paused_in(plain) == 0


@final
class Shell:
    """A notebook's shell, as `start` asks it which cell is run."""

    def __init__(self) -> None:
        """Running the cell ``one`` for the first time."""
        self.cell: str | None = "one"
        self.execution = "first"

    def get_parent(self) -> dict[str, dict[str, object]]:
        metadata: dict[str, object] = {} if self.cell is None else {"cellId": self.cell}
        return {"header": {"msg_id": self.execution}, "metadata": metadata}


async def test_a_cell_run_again_stops_what_it_started_before_and_nothing_else(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    shell = Shell()
    monkeypatch.setattr(waldiez.widget, "get_ipython", lambda: shell)
    flow = with_editor(tmp_path)  # it waits for its person
    first = [waldiez.start(flow, "hi", llm="fake") for _ in range(2)]  # both by one cell
    shell.cell, shell.execution = "two", "second"
    other = waldiez.start(flow, "hi", llm="fake")
    shell.cell = None  # a notebook that does not say which cell it is
    unsaid = waldiez.start(flow, "hi", llm="fake")
    await asyncio.sleep(0.05)
    assert not any(running.done for running in [*first, other, unsaid])
    shell.cell, shell.execution = "one", "third"
    again = waldiez.start(flow, "hi", llm="fake")
    for running in first:
        with pytest.raises(StoppedError):
            _ = await running
    assert not any(running.done for running in [other, unsaid, again])
    for running in [other, unsaid, again]:
        running.stop()
        with pytest.raises(StoppedError):
            _ = await running


@pytest.mark.parametrize(("version", "says"), [((7, 3, 0), True), ((7, 4, 0), False)])
async def test_awaiting_a_run_that_waits_on_its_view_says_so_where_the_view_is_not_heard(
    version: tuple[int, ...],
    says: bool,  # noqa: FBT001  # a case's expectation
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    kernel = ModuleType("ipykernel")
    monkeypatch.setattr(kernel, "version_info", version, raising=False)
    monkeypatch.setitem(sys.modules, "ipykernel", kernel)
    running = waldiez.start(with_editor(tmp_path), "hi", llm="fake")
    awaiting = asyncio.ensure_future(_awaited(running))
    async with asyncio.timeout(PATIENCE):
        while running.widget.questions == []:  # noqa: ASYNC110  # nothing else says it asked
            await asyncio.sleep(0.005)
    assert (waldiez.widget.UNHEARD in capsys.readouterr().out) is says
    running.stop()
    with pytest.raises(StoppedError):
        _ = await awaiting
