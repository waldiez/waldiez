# SPDX-License-Identifier: Apache-2.0
"""A run's live view in a notebook's cell: ``running = waldiez.start("review.waldiez", "a draft")``.

`start` shows the flow drawn (`FlowWidget`, `@waldiez/react`'s live view as an
anywidget, so JupyterLab, Notebook, VS Code's notebooks and Colab render it
alike) and runs it in the background, as `waldiez.run` does: in this process,
the models from the environment wactorz reads. The cell returns at once with a
`Running`, awaited (``outcome = await running``) for how the run ended. The run
goes on while the kernel is idle, so the view takes a person's answers and a
Stop, and with ``step`` steps the run. A kernel older than ipykernel 7.4 handles no
widget message while a cell runs, so a run a cell awaits cannot hear them there: the
cell then says so. A cell run again stops the run it started before. Without
``waldiez[notebook]``, `waldiez.run` tells the run as text instead.
"""

import asyncio
import json
import sys
import time
import uuid
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast, final, get_args

import anywidget
import traitlets
from IPython import get_ipython  # pyright: ignore[reportAny]  # as below
from IPython.display import display  # pyright: ignore[reportUnknownVariableType]  # IPython has no types for it

from waldiez.agent import flow_input
from waldiez.engine import DoneEvent, Event, FlowOutcome
from waldiez.engine.debug import Action, Snapshot, Stepper
from waldiez.engine.engines import EngineName
from waldiez.engine.native import Operator, Question
from waldiez.flow.model import JsonObject
from waldiez.local import LocalRun, check_input, prepare, run_local
from waldiez.notebook import Ask, AskedBy, StoppedError

#: The view's script, built from ``frontend/widget`` (``make build``) into the package.
SCRIPT = Path(__file__).with_name("widget.js")
#: What the view of a stepped run says, each a message's type.
ACTIONS: tuple[Action, ...] = get_args(Action)
#: What a view says in a checkout whose script is not built: the module still imports.
UNBUILT = (
    "export default { render({ el }) {"
    " el.textContent = 'The waldiez view is not built here: run make build.'; } };"
)


#: The first ipykernel that handles a widget's messages while a cell runs.
HEARING_KERNEL = (7, 4)
#: Said in a cell that awaits a run waiting on its view, in a kernel that hears no view meanwhile.
UNHEARD = (
    "The run waits on its view, which this kernel does not hear while a cell runs (ipykernel"
    " 7.4 does): interrupt this cell (the run goes on), answer in the view, then run it again."
)


def _hears_while_a_cell_runs() -> bool:
    """Whether what is pressed in a view is heard while a cell awaits: not in an older ipykernel."""
    version: object = getattr(sys.modules.get("ipykernel"), "version_info", None)
    return not isinstance(version, tuple) or version[:2] >= HEARING_KERNEL


@final
class FlowWidget(anywidget.AnyWidget):
    """A flow drawn with its run live: the document, its events, their times, the questions open."""

    _esm = SCRIPT if SCRIPT.exists() else UNBUILT
    #: The flow's document, as its file holds it.
    flow = traitlets.Dict().tag(sync=True)
    #: The run's events, as a flow agent publishes them (``run`` and ``seq`` in each): not all
    #: of them until it ends, as each is sent as a message too (`LiveView.tell`).
    events = traitlets.List(traitlets.Dict()).tag(sync=True)
    #: When each run began, and ended, in milliseconds since the epoch, by run id.
    times = traitlets.Dict().tag(sync=True)
    #: The questions waiting on a person: id, run, text, options, context.
    questions = traitlets.List(traitlets.Dict()).tag(sync=True)
    #: Whether the run is stepped from the view.
    stepped = traitlets.Bool(default_value=False).tag(sync=True)


@dataclass
class LiveView:
    """Feeds a `FlowWidget` one run: its events told, a person asked, its steps and Stop heard.

    A synced trait is sent whole on each change, so a run's events go one by one, as
    messages (``{"type": "event", "event": ...}``), and all of them now and then
    (`_whole`), and when a view that has not heard them all asks. Each message from a view is
    answered ``{"type": "heard"}``: one that is not was sent to a kernel that is gone, or busy.
    """

    widget: FlowWidget
    #: The run's id, in each event and question.
    run: str = field(default_factory=lambda: uuid.uuid4().hex)
    #: Stops the run, when the view's Stop is pressed.
    stop: "asyncio.Task[FlowOutcome] | None" = None
    #: Holds the run at its stops until the view says, when it is stepped.
    stepper: Stepper | None = None
    #: The loop the run goes on.
    loop: asyncio.AbstractEventLoop = field(default_factory=asyncio.get_running_loop)
    _events: list[JsonObject] = field(default_factory=list[JsonObject])
    _began: float | None = None
    #: The questions open, by id, each with what answers it.
    _asked: "dict[str, tuple[JsonObject, asyncio.Future[str]]]" = field(
        default_factory=dict[str, "tuple[JsonObject, asyncio.Future[str]]"]
    )

    def __post_init__(self) -> None:
        """Hear the view's answers, steps and Stop."""
        if self.stepper is not None:
            self.stepper.on_pause = self._paused
            self.widget.stepped = True
        self.widget.on_msg(self._heard)  # pyright: ignore[reportUnknownMemberType]  # ipywidgets has no types

    async def listen(self, event: Event) -> None:
        """Tell the view ``event``."""
        self.tell(event.to_json())

    async def _paused(self, snapshot: Snapshot) -> None:
        self.tell(snapshot.to_event())

    def tell(self, event: JsonObject) -> None:
        """Add ``event`` to the view's events, numbered in the run, and time the run by it."""
        told: JsonObject = {"run": self.run, "seq": len(self._events) + 1, **event}
        self._events.append(told)
        count = len(self._events)
        if event.get("event") == "done" or count & (count - 1) == 0:
            self._whole()  # at each doubling: no more, together, than twice the events
        else:
            self.widget.send({"type": "event", "event": told})  # pyright: ignore[reportUnknownMemberType]  # as below
        now = time.time() * 1000
        if self._began is None:
            self._began = now
        times: JsonObject = {"began": self._began}
        if event.get("event") == "done":
            times["ended"] = now
        self.widget.times = {self.run: times}

    def _whole(self) -> None:
        """All the events so far, to every view."""
        self.widget.events = list(self._events)

    async def ask(self, question: Question, /) -> str:
        """Ask in the view: the answer picked or typed there (`TimeoutError` past ``timeout_s``)."""
        qid = f"waldiez-{self.run}-{len(self._events)}"
        answered: asyncio.Future[str] = asyncio.get_running_loop().create_future()
        asked: JsonObject = {
            "id": qid,
            "run": self.run,
            "text": question.text,
            "options": list(question.options),
            "context": question.context,
        }
        self._asked[qid] = (asked, answered)
        self._show_asked()
        try:
            async with asyncio.timeout(question.timeout_s):
                return await answered
        finally:
            _ = self._asked.pop(qid)
            self._show_asked()

    def _show_asked(self) -> None:
        self.widget.questions = [asked for asked, _answered in self._asked.values()]

    def _heard(self, _widget: object, content: object, _buffers: object) -> None:
        """A message from the view, taken on the run's loop.

        ipykernel 7.4 hands them over in a thread of its own, so that one is heard while a
        cell runs: what the run waits on is not to be touched there, and would not wake it.
        """
        _ = self.loop.call_soon_threadsafe(self._take, content)

    def _take(self, content: object) -> None:
        """An answer to an open question, a step, Stop, or a view asking for the events."""
        said = cast("JsonObject", content) if isinstance(content, dict) else {}
        kind = said.get("type")
        self.widget.send({"type": "heard"})  # pyright: ignore[reportUnknownMemberType]  # as above
        if kind == "events":
            self._whole()
        elif kind == "answer":
            open_ = self._asked.get(str(said.get("id")))
            answer = said.get("answer")
            if open_ is not None and not open_[1].done() and isinstance(answer, str):
                open_[1].set_result(answer)
        elif kind == "stop" and self.stop is not None:
            _ = self.stop.cancel()
        elif self.stepper is not None:
            for action in ACTIONS:
                if kind == action:
                    self.stepper.tell(action)


@dataclass
class Running:
    """A run going in the background, its view shown: awaited for how it ended."""

    #: The view it is drawn in.
    widget: FlowWidget
    task: "asyncio.Task[FlowOutcome]"

    def __await__(self) -> Generator[object, None, FlowOutcome]:
        """How the run ended: what a model or tool raised, or `StoppedError` once stopped."""
        return self._outcome().__await__()

    async def _outcome(self) -> FlowOutcome:
        hearing = _hears_while_a_cell_runs()

        def waits(_change: object = None) -> None:
            waiting = self.widget.stepped is True or self.widget.questions != []
            if waiting and not hearing and not self.done:
                print(UNHEARD)  # noqa: T201  # said in the cell that waits

        waits()
        self.widget.observe(waits, "questions")
        # Shielded: the cell awaiting it being interrupted does not stop the run.
        try:
            return await asyncio.shield(self.task)
        except asyncio.CancelledError:
            if self.task.cancelled():
                raise StoppedError from None
            raise
        finally:
            self.widget.unobserve(waits, "questions")
            if (
                self.done
            ):  # told again as this cell's: a notebook run with no browser keeps only that
                self.widget.send_state(["events", "times", "questions"])  # pyright: ignore[reportUnknownMemberType]  # as above

    def stop(self) -> None:
        """Stop the run, as the view's Stop does."""
        _ = self.task.cancel()

    @property
    def done(self) -> bool:
        """Whether the run is over."""
        return self.task.done()


async def _run(
    view: LiveView, prepared: LocalRun, given: JsonObject, operator: Operator
) -> FlowOutcome:
    """The run, its end told to the view when the engine cannot tell it: stopped, or broken."""
    try:
        return await run_local(
            prepared, given, listener=view.listen, operator=operator, debugger=view.stepper
        )
    except asyncio.CancelledError:
        view.tell(DoneEvent.stopped().to_json())
        raise
    except Exception as problem:
        view.tell(DoneEvent.broken(problem).to_json())
        raise


def start(  # noqa: PLR0913  # each is one of the run's settings, given by name but the first two
    flow: str | Path | JsonObject,
    input: object = None,  # noqa: A002  # the flow's own word for it: {input.…}, input_schema
    *,
    llm: str | None = None,
    model: str | None = None,
    folder: str | Path | None = None,
    ask: Ask | None = None,
    step: bool = False,
    engine: EngineName | None = None,
) -> Running:
    """Show ``flow`` drawn and start a run of it on ``input``, in the background.

    As `waldiez.run` takes them: ``input`` (a JSON object, None as ``{}``, else
    text), ``llm`` and ``model``, ``folder``, and ``ask`` to answer in a person's
    place (else they answer in the view). ``step`` holds the run at its every stop,
    until the view's Step or Go on is pressed (before ipykernel 7.4, leave the cell
    free: awaiting the run in it keeps the view from being heard). ``engine`` runs it
    on that engine in place of the flow's own (``"ag2"``: on AG2, which is not stepped;
    ``"langgraph"``: on LangGraph). What cannot run is refused here, before anything
    is shown: a flow that does not load, input that breaks its schema.
    Called from a notebook's cell (its event loop running).
    """
    if not SCRIPT.exists():
        msg = f"the view's script is not built ({SCRIPT}): run `make build`"
        raise RuntimeError(msg)
    source = Path(flow) if isinstance(flow, str | Path) else flow
    prepared = prepare(
        source,
        folder=None if folder is None else Path(folder),
        llm=llm,
        model=model,
        engine=engine,
        stepped=step,
    )
    # It loaded, so it is a JSON object: the view draws it as its file has it.
    document = (
        cast("JsonObject", json.loads(source.read_text("utf-8")))
        if isinstance(source, Path)
        else source
    )
    given = flow_input({} if input is None else input)
    check_input(prepared, given)
    loop = asyncio.get_running_loop()
    cell = _cell()
    _stop_earlier(cell)
    view = LiveView(FlowWidget(flow=document), stepper=Stepper() if step else None)
    operator: Operator = view if ask is None else AskedBy(ask)
    task = loop.create_task(_run(view, prepared, given, operator))
    task.add_done_callback(_seen)
    view.stop = task
    _ = display(view.widget)
    running = Running(view.widget, task)
    if cell is not None:
        _started.setdefault(cell, []).append(running)
    return running


@dataclass(frozen=True)
class _Cell:
    """A cell being run: which, and which running of it."""

    id: str
    execution: str


#: The runs each cell started, the last time it was run.
_started: dict[_Cell, list[Running]] = {}


def _cell() -> _Cell | None:
    """The cell this is called from, where the notebook says which it is (JupyterLab, VS Code)."""
    shell = cast("object", get_ipython())
    asked = cast("Callable[[], object]", getattr(shell, "get_parent", dict))()
    said = cast("dict[str, dict[str, object]]", asked) if isinstance(asked, dict) else {}
    cell = said.get("metadata", {}).get("cellId")
    execution = said.get("header", {}).get("msg_id")
    return _Cell(cell, str(execution)) if isinstance(cell, str) else None


def _stop_earlier(cell: _Cell | None) -> None:
    """Stop what ``cell`` started when it was run before: its view is gone from the notebook."""
    for earlier in [c for c in _started if cell is not None and c.id == cell.id and c != cell]:
        for running in _started.pop(earlier):
            running.stop()


def _seen(task: "asyncio.Task[FlowOutcome]") -> None:
    """Its failure is the view's to say, and the handle's to raise: not logged as never seen."""
    if not task.cancelled():
        _ = task.exception()


__all__ = ["FlowWidget", "LiveView", "Running", "StoppedError", "start"]
