# SPDX-License-Identifier: Apache-2.0
"""The flow agent: a flow as a wactorz agent, one class for both ways of deploying it.

`FlowAgent` is a wactorz `FunctionAgent` whose specification comes from the
flow's ``agent`` section (`binding`): its topics, schemas, requirements and
``concurrency``. Each message on a subscribed topic, and each task sent to it,
is one run. A run has its own state (histories, contexts, turns) in a fresh
`Engine`, so ``concurrency: N`` is N independent conversations. A run's events
(`waldiez.engine.events`) are published on the agent's own topic
(`events_topic`) for the live view, numbered in the run from 1 (``seq``, so a
frame delivered twice is seen as one), and redacted as wactorz redacts its logs
(`redacted`). Its ``agent.output`` is what the agent publishes or answers, as
the flow made it.

- **Export (code):** `waldiez.export.build` binds a flow to a subclass, which an exported
  folder's module (`waldiez.export.export`) registers with wactorz. Its module
  tools are imported from that folder.
- **Flow runner (data):** `FlowRunner` is registered with wactorz through the
  ``wactorz.agents`` entry point and does not start by itself. A spawn hands it
  a flow in ``options`` (``{"flow": {...}}``), which it loads with the data-path
  refusals, plus the ones only wactorz can judge (`topic_refusals`), since a
  spawn config may be written by a model.

A run keeps a journal of what its runtime answered (`waldiez.engine.journal`),
saved with the agent's state after every turn under `RUNS_KEY`. An agent that
starts with unfinished runs there (it was stopped, restarted or moved while
they ran, or a person has yet to answer) resumes each: the journal is replayed
with no model calls and no events sent twice. A person's question is named by
its run and step (`question_id`), so wactorz returns its answer, or waits for
it, rather than asking it again. A resumed run publishes its output when the flow
has ``agent.publishes``; whoever sent a task for it is no longer waiting.

Either way the same class runs the flow, so the two paths cannot diverge. The
flow's tools are made when the agent is (`waldiez.tools.resolve`), so a tool
that cannot be found refuses the agent before it runs anything. So are the
models it calls other than the system's, each through wactorz's ``me.llm_for``
(metered on this agent, keys and endpoints from the system's environment): a
model whose provider cannot be built here refuses the agent with the reason,
and nothing falls back to the system's model. Its MCP servers are connected
when it starts, before it listens to anything, and disconnected when it stops.
The actor's name is wactorz's to give (the spawn's ``name``): the flow's
``agent.name`` names the class an export registers, and nothing else.
"""

import asyncio
import logging
import os
import random
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, cast

from jsonschema import Draft202012Validator
from pydantic import JsonValue
from typing_extensions import override
from wactorz.agents.function_agent import AgentSpec, FunctionAgent
from wactorz.core.topic_bus import topic_matches
from wactorz.llm_factory import ProviderUnavailableError

from waldiez.engine import DoneEvent, Engine, Event
from waldiez.engine.debug import Snapshot, Stepper, breakpoint_of
from waldiez.engine.journal import Journal, JournalRuntime, replay
from waldiez.engine.native import (
    Completer,
    NativeRuntime,
    asks_for_words,
    other_models_used,
    unsupported,
    uses_system_model,
)
from waldiez.flow import DataPathPolicy, Flow, FlowError, load
from waldiez.flow.errors import Problem
from waldiez.flow.loader import DeployPath
from waldiez.flow.model import AgentParticipant, JsonObject, Model
from waldiez.tools import Toolset, close_tools, open_tools, resolve

from .binding import binding, events_topic, redacted, topic_refusals
from .debug import DebugRun, DebugRuns
from .detached import DetachedRuns
from .errors import (
    AskSelfError,
    BusyError,
    DebugLimitError,
    FlowOptionError,
    HearsItselfError,
    InvalidInputError,
    NoModelError,
    NoWordsError,
    RecordingError,
)
from .runs import (
    RunBook,
    RunOperator,
    fingerprint,
    flow_input,
    run_of,
    whole,
)

if TYPE_CHECKING:
    from jsonschema.protocols import Validator
    from wactorz.core.questions import Question as AskedQuestion

logger = logging.getLogger(__name__)


async def run_flow(payload: object, me: FunctionAgent) -> JsonValue:
    """The function behind every flow agent: one run per message or task."""
    agent = cast("FlowAgent", me)
    return await agent.run(flow_input(payload))


class FlowAgent(FunctionAgent):
    """A wactorz agent that runs a flow, one run per message or task."""

    #: The flow a subclass made by `build` runs; None on `FlowRunner`, whose
    #: flow arrives with the spawn.
    FLOW: ClassVar[Flow | None] = None
    #: Which refusals the flow is loaded with (see `waldiez.flow.data_path`).
    DEPLOY_PATH: ClassVar[DeployPath] = "export"
    #: How the data path judges a flow. Set by the deployment, never by a
    #: spawn: a spawn config may be written by a model. None: read from the
    #: environment when the agent is built (`DataPathPolicy.from_env`, the
    #: ``WALDIEZ_*`` variables); a subclass may set its own instead.
    POLICY: ClassVar[DataPathPolicy | None] = None
    #: What an exported agent requires of the machine it runs on: its flow's
    #: ``agent.requires`` and this waldiez (`waldiez.export.build` sets it). Empty
    #: on the flow runner, whose flows' requirements are checked when loaded.
    REQUIRES: ClassVar[JsonObject] = {}
    #: Where module tools are imported from: an export's folder. None on the
    #: flow runner, which refuses module tools.
    FOLDER: ClassVar[Path | None] = None
    #: How many finished runs are recorded, the newest kept, to replay. Set by
    #: the deployment; 0 records none. A record holds the run's input and
    #: every reply, in the agent's state.
    RECORDED: ClassVar[int] = 10
    #: How many debug runs may go at once; another is refused. Set by the
    #: deployment; 0 for no limit.
    DEBUG_RUNS: ClassVar[int] = 4
    #: How long, in seconds, a debug run may be held at one pause before it is
    #: stopped. Set by the deployment; 0 for no limit.
    DEBUG_HOLD_S: ClassVar[float] = 1800.0

    def __init__(
        self,
        flow: object = None,
        *,
        name: str | None = None,
        actor_id: str | None = None,
        persistence_dir: str | None = None,
        llm_provider: Completer | None = None,
    ) -> None:
        """Bind the flow: the class's own, or the ``flow`` a spawn passed."""
        loaded = self._flow(flow)
        problems = unsupported(loaded, other_models=True)
        if problems != []:
            raise FlowError(problems, "this flow needs what the native engine does not run yet")
        bound = binding(loaded)
        spec = AgentSpec(
            fn=run_flow,
            name=bound.name,
            subscribes=bound.subscribes,
            publishes=bound.publishes,
            description=bound.description,
            input_schema=bound.input_schema,
            output_schema=bound.output_schema,
            requires=bound.requires if type(self).FLOW is None else dict(self.REQUIRES),
            concurrency=bound.concurrency,
            avatar=bound.avatar,
        )
        super().__init__(
            spec,
            actor_id=actor_id,
            name=name,
            persistence_dir=persistence_dir,
            llm_provider=llm_provider,
        )
        for part in loaded.participants.values():
            if isinstance(part, AgentParticipant) and part.actor == self.name:
                raise AskSelfError(self.name)
        for topic in bound.subscribes:
            if topic_matches(topic, self.events_topic):
                raise HearsItselfError(self.name, topic)
        #: The flow this agent runs.
        self.flow: Flow = loaded
        #: The flow's tools by id, ready to call.
        self.tools: dict[str, Toolset] = resolve(loaded, folder=type(self).FOLDER)
        #: The system's model as this agent meters it, or None without one.
        self.completer: Completer | None = cast("Completer | None", self.llm)
        #: Whether a run can call the system's model, so must be refused without one.
        self.needs_model: bool = uses_system_model(loaded)
        #: Where a run asks a person for words, so must be refused where wactorz takes none.
        self.asks_words: list[str] = asks_for_words(loaded)
        #: The flow's other models by id, as this agent meters them (``me.llm_for``).
        self.models: dict[str, Completer] = self._other_models(loaded)
        schema = loaded.agent.input_schema
        self._input: Validator | None = None if schema is None else Draft202012Validator(schema)
        #: The runs going that nothing waits on (resumed, or started by `start_run`): the
        #: agent stopping cancels them (and keeps their records), `stop_run` one for good.
        self._detached: DetachedRuns = DetachedRuns()
        #: How many of those may go at once before `start_run` refuses another.
        self._most: int = max(1, bound.concurrency)
        #: Its runs as its state keeps them.
        self.book: RunBook = RunBook(self.recall, self.persist)
        #: The debug runs going, by run id.
        self.debug_runs: DebugRuns = DebugRuns(type(self).DEBUG_RUNS)

    def _other_models(self, flow: Flow) -> dict[str, Completer]:
        """Every model other than the system's a run of ``flow`` can call, built here.

        One that cannot be built (no key, no SDK, on a node) is a problem at
        the model; all of them are raised together, as `FlowError`.
        """
        models: dict[str, Completer] = {}
        problems: list[Problem] = []
        for mid, model in {mid: model for _at, mid, model in other_models_used(flow)}.items():
            try:
                models[mid] = self._model(model)
            except ProviderUnavailableError as why:
                problems.append(Problem(f"/models/{mid}", str(why)))
        if problems != []:
            raise FlowError(problems, "this flow's models cannot be made here")
        return models

    def _model(self, model: Model) -> Completer:
        # The format requires a model name for every provider but the system's;
        # an empty one would be refused by wactorz all the same.
        name = "" if model.model is None else model.model
        return cast("Completer", self.llm_for(model.provider, name))

    def _flow(self, flow: object) -> Flow:
        bound = type(self).FLOW
        if bound is not None:
            if flow is not None:
                raise FlowOptionError.unexpected(bound.agent.name)
            return bound
        if flow is None:
            raise FlowOptionError.missing()
        if not isinstance(flow, Mapping):  # never a path: a spawn must not read local files
            raise FlowOptionError.not_an_object()
        data = self.DEPLOY_PATH == "data"
        policy = self.data_policy() if data else None
        loaded = load(cast("Mapping[str, JsonValue]", flow), path=self.DEPLOY_PATH, policy=policy)
        if data:
            refused = topic_refusals(loaded.flow)
            if refused != []:
                raise FlowError(refused)
        return loaded.flow

    @classmethod
    def data_policy(cls) -> DataPathPolicy:
        """The policy the data path judges by: the class's own, else the environment's.

        Raises `PolicyError` for settings it cannot read, so the agent is not built.
        """
        return DataPathPolicy.from_env(os.environ) if cls.POLICY is None else cls.POLICY

    @override
    async def on_start(self) -> None:
        await open_tools(self.flow, self.tools)
        await super().on_start()
        _ = self.resume_runs()

    @override
    async def on_stop(self) -> None:
        going = [*self._detached.cancel_all(), *(d.task for d in self.debug_runs.values())]
        for debug in self.debug_runs.values():
            _ = debug.task.cancel()
        _ = await asyncio.gather(*going, return_exceptions=True)
        await close_tools(self.tools)
        await super().on_stop()

    @property
    def events_topic(self) -> str:
        """Where this agent publishes its runs' events (by its own name, not its flow's)."""
        return events_topic(self.name)

    async def run(self, given: JsonObject) -> JsonValue:
        """One run of the flow on ``given``; what it publishes or answers.

        Input that breaks ``agent.input_schema`` raises `InvalidInputError`, so
        a task is answered with the error and a topic message is logged as a
        failure, never published as output.
        """
        return await self._go(uuid.uuid4().hex, self._fresh(given), self.completer)

    def start_run(self, given: JsonObject) -> str:
        """Start a run of the flow on ``given``, and answer its id at once.

        For a caller that follows the run by its events (``waldiez run --wactorz``,
        the runs route): it goes as a topic message's run does, kept to resume and
        its output published, but nothing waits on it, and it is not one of the
        ``concurrency`` wactorz holds messages to. Refused as `run` refuses, and
        with `BusyError` while ``concurrency`` runs nothing waits on are going
        (resumed ones too): what a caller can start is bounded, and so is what
        each event of a run rewrites of the unfinished runs' records.
        """
        if len(self._detached) >= self._most:
            raise BusyError(self.name, self._most)
        run_id = uuid.uuid4().hex
        self._detach(run_id, self._fresh(given))
        return run_id

    def _detach(self, run_id: str, record: JsonObject) -> None:
        self._detached.start(run_id, self._alone(run_id, record, self.completer))

    def stop_run(self, run_id: str) -> bool:
        """Stop for good a run nothing waits on; whether ``run_id`` was one going.

        It is told as done ``stopped`` and not kept to resume (nor recorded, as a
        stopped debug run is not). A run a message started is wactorz's to end.
        """
        return self._detached.stop(run_id)

    def _fresh(self, given: JsonObject) -> JsonObject:
        """A new run's record, once ``given`` and this agent can run it (or the reason not)."""
        if self._input is not None:
            errors = [e.message for e in self._input.iter_errors(given)]
            if errors != []:
                raise InvalidInputError(errors)
        if self.completer is None and self.needs_model:
            raise NoModelError(self.name)
        if self.asks_words != [] and not self.takes_words:
            raise NoWordsError(self.name, self.asks_words)
        return {
            "input": given,
            "seed": random.getrandbits(64),
            "flow": fingerprint(self.flow),
            "journal": [],
            "events": 0,
        }

    async def _go(
        self,
        run_id: str,
        record: JsonObject,
        completer: Completer | None,
        debug: "DebugRun | None" = None,
    ) -> JsonValue:
        """Run (or resume) the run ``run_id`` from its record, kept until it ends.

        A run that is cancelled keeps its record, to be resumed when the agent
        starts again; one that ends, or fails, has it removed, and is recorded
        (`recorded`). One that raises is told on the events topic as done with
        an ``error``, so whoever follows it does not wait for it, and the
        exception goes on. A debug run is held where its stepper says, each pause
        told as a ``paused`` event, and told as done ``stopped`` if cancelled; it is
        never kept to resume, and a replay answers from its recording alone. So is a
        run `stop_run` stopped (told, and not kept), unlike one the agent stopping ended.
        """
        journal = Journal.from_json(record["journal"])
        topic = self.events_topic
        already = whole(record.get("events"))
        sent = 0

        def save() -> None:
            record["journal"] = journal.to_json()
            record["events"] = max(sent, already)
            if debug is None:
                self.book.keep(run_id, record)

        async def publish(event: JsonObject) -> None:
            nonlocal sent
            sent += 1
            if sent <= already:  # sent before the restart, and replayed since
                return
            await self.publish(topic, redacted({"run": run_id, "seq": sent, **event}))
            save()

        async def publish_event(event: Event) -> None:
            await publish(event.to_json())

        async def paused(held: DebugRun, snapshot: Snapshot) -> None:
            held.held(snapshot, self.DEBUG_HOLD_S)
            # Without the histories: each turn went out as it was taken, and the
            # whole snapshot is the debug routes' to give.
            await publish({"event": "paused", **snapshot.to_json(histories=False)})

        stepper = None if debug is None else debug.stepper
        if debug is not None:
            debug.stepper.on_pause = lambda snapshot: paused(debug, snapshot)
        rng = random.Random(whole(record.get("seed")))  # noqa: S311  # routing, not secrets
        runtime = self._runtime(run_id, journal, completer, debug, save)
        engine = Engine(self.flow, runtime, publish_event, rng=rng, debugger=stepper)
        save()
        return await self._to_end(run_id, record, debug, engine, lambda: max(sent, already) + 1)

    async def _to_end(
        self,
        run_id: str,
        record: JsonObject,
        debug: "DebugRun | None",
        engine: Engine,
        next_seq: Callable[[], int],
    ) -> JsonValue:
        """Run ``engine`` on the record's input; an end the engine cannot tell is told here."""
        try:
            outcome = await engine.run(cast("JsonObject", record["input"]))
        except asyncio.CancelledError:
            if debug is not None:
                await self._tell_done(run_id, next_seq(), DoneEvent.stopped(debug.stopped_why))
            elif self._detached.stopping(run_id):
                self.book.forget(run_id)
                await self._tell_done(run_id, next_seq(), DoneEvent.stopped())
            raise
        except Exception as problem:
            self._ended(run_id, record, debug, "error")
            await self._tell_done(run_id, next_seq(), DoneEvent.broken(problem))
            raise
        self._ended(run_id, record, debug, "success" if outcome.failure is None else "failure")
        return outcome.output

    def _runtime(
        self,
        run_id: str,
        journal: Journal,
        completer: Completer | None,
        debug: "DebugRun | None",
        save: Callable[[], None],
    ) -> JournalRuntime:
        """What answers a run's core: its journal, then the native runtime (a replay: none)."""
        if debug is not None and debug.replaying:
            return replay(journal)
        native = NativeRuntime(
            self.flow,
            completer,
            resolve=self._resolve,
            tools=self.tools,
            operator=RunOperator(self, run_id, journal),
            asker=self._ask_actor,
        )
        return JournalRuntime(native, journal, save)

    def _ended(self, run_id: str, record: JsonObject, debug: "DebugRun | None", how: str) -> None:
        """A run is over: not kept to resume, and recorded (a replay is not recorded again)."""
        self.book.forget(run_id)
        if debug is None or not debug.replaying:
            self.book.record(run_id, record, how, keep=self.RECORDED)

    # ── recordings and debug runs ─────────────────────────────────────────────

    def recorded(self) -> list[JsonObject]:
        """The finished runs' records kept to replay, oldest first."""
        return self.book.recorded()

    def debug(
        self, given: JsonObject, breakpoints: list[JsonValue], *, replaying: str | None = None
    ) -> str:
        """Start a debug run, held at its first stop; its run id.

        It runs on ``given``, or replays the recorded run ``replaying`` (its
        input and every answer, with no model calls). Breakpoints are checked
        against the flow (`waldiez.engine.debug.breakpoint_of`) before it starts.
        With as many debug runs going as the agent allows, it is refused
        (`DebugLimitError`).
        """
        if self.debug_runs.full:
            raise DebugLimitError(self.name, self.debug_runs.limit)
        points = [breakpoint_of(b, self.flow) for b in breakpoints]
        record = self._fresh(given) if replaying is None else self._recording(replaying)
        run_id = uuid.uuid4().hex
        debug = DebugRun(Stepper(points), replaying=replaying is not None)
        self.debug_runs.start(run_id, debug, self._debugged(run_id, record, debug))
        return run_id

    def _recording(self, run_id: str) -> JsonObject:
        for kept in self.recorded():
            if kept.get("run") == run_id:
                if kept.get("flow") != fingerprint(self.flow):
                    raise RecordingError.of_another_flow(run_id)
                return {**kept, "events": 0}
        raise RecordingError.missing(run_id)

    async def _debugged(self, run_id: str, record: JsonObject, debug: "DebugRun") -> None:
        """A debug run to its end; what breaks it is logged (and told, as any run's is)."""
        try:
            _ = await self._go(run_id, record, self.completer, debug)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("[%s] debug run %s broke", self.name, run_id)

    def _resolve(self, model_id: str, _model: Model) -> Completer:
        """A run's provider for the flow's model ``model_id``, built with the agent."""
        return self.models[model_id]

    async def _tell_done(self, run_id: str, seq: int, done: DoneEvent) -> None:
        """Say on the events topic that run ``run_id`` broke or stopped (logged, if that fails)."""
        told = redacted({"run": run_id, "seq": seq, **done.to_json()})
        try:
            await self.publish(self.events_topic, told)
        except Exception:  # the run's own error, or its cancellation, is the one to raise
            logger.exception("[%s] could not say run %s is done", self.name, run_id)

    def runs(self) -> dict[str, JsonObject]:
        """The unfinished runs kept in this agent's state, by run id."""
        return self.book.runs()

    def resume_runs(self) -> list[str]:
        """Resume every unfinished run kept for this flow; the ids resumed.

        A record of another flow (the agent was given a new one) is dropped and
        logged, and so is every record when a run could not start here either:
        its flow calls the system's model and there is none, or asks a person
        for words and this agent may not.
        """
        resumed: list[str] = []
        cannot_run = (self.completer is None and self.needs_model) or (
            self.asks_words != [] and not self.takes_words
        )
        for run_id, record in self.runs().items():
            if record.get("flow") != fingerprint(self.flow) or cannot_run:
                logger.warning("[%s] dropped run %s: it cannot be resumed here", self.name, run_id)
                self.book.forget(run_id)
                continue
            self._detach(run_id, record)
            resumed.append(run_id)
        return resumed

    async def _alone(
        self, run_id: str, record: JsonObject, completer: Completer | None
    ) -> JsonValue:
        """A run nothing waits on (resumed, or started): its output published as a message's."""
        try:
            output = await self._go(run_id, record, completer)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("[%s] run %s failed", self.name, run_id)
            return None
        publishes = self.flow.agent.publishes
        if publishes is not None:
            await self.publish(publishes, output)
        return output

    @override
    async def on_operator_answer(self, question: "AskedQuestion", option: str) -> None:
        """A person's answer that nothing waits for: one to a run that has ended is not used.

        A run that is kept (to resume) asks the same question again, by its id, and
        finds the answer in the book; one that has ended (it failed, or was stopped
        or dropped) never will, so that is said rather than the answer passing unseen.
        """
        run_id = run_of(question.id)
        if run_id is None or run_id in self.runs():
            await super().on_operator_answer(question, option)
            return
        logger.warning(
            "[%s] question %s was answered after its run %s ended: the answer is not used",
            self.name,
            question.id,
            run_id,
        )

    async def _ask_actor(self, actor: str, payload: JsonValue, timeout_s: float | None) -> object:
        """An `agent` participant's task to ``actor``, answered (wactorz's timeout unless given)."""
        if timeout_s is None:
            return cast("object", await self.ask(actor, payload))
        return cast("object", await self.ask(actor, payload, timeout=timeout_s))

    @property
    def detached(self) -> tuple["asyncio.Task[JsonValue]", ...]:
        """The runs going that nothing waits on: resumed, or started by `start_run`."""
        return tuple(self._detached.values())

    @override
    def _current_task_description(self) -> str:
        return f"running flow {self.flow.name!r}"


class FlowRunner(FlowAgent):
    """Runs the flow a spawn hands it, loaded as data (the flow runner).

    It judges each flow by the policy the deployment's ``WALDIEZ_*`` variables
    set (`waldiez.flow.policy`), read when it is built: on a node, the node's own
    ``.env``, which wactorz's ``/deploy`` rewrites without them (the strict
    default then holds until they are set again).
    """

    DEPLOY_PATH: ClassVar[DeployPath] = "data"
    AGENT_NAME: ClassVar[str] = "waldiez-flow-runner"
    DESCRIPTION: ClassVar[str] = (
        "Runs a waldiez flow given as data: spawn it with options {'flow': {...}}."
    )
    #: Waits to be spawned with a flow; never started with the system.
    AUTOSTART: ClassVar[bool] = False


__all__ = ["FlowAgent", "FlowRunner", "run_flow"]
