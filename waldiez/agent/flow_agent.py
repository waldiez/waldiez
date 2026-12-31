# SPDX-License-Identifier: Apache-2.0
"""The flow agent: a flow as a wactorz agent, one class for both ways of deploying it.

`FlowAgent` is a wactorz `FunctionAgent` whose specification comes from the
flow's ``agent`` section (`binding`): its topics, schemas, requirements and
``concurrency`` (which holds for all its runs together: `slots`). Each message
on a subscribed topic, and each task sent to it, is one run. A run has its own
state (histories, contexts, turns) in a fresh `Engine`, so ``concurrency: N`` is N
independent conversations. A run's events (`waldiez.engine.events`) are published on
the agent's own topic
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

A flow whose ``engine`` is AG2 runs on it (`waldiez.engine.ag2`, with its extra
installed), the same way but for what needs a journal: a run going when the
agent stops is told as stopped when it starts again, never resumed, and its
questions are closed; none is recorded to replay, and debug runs are refused
(`NoSteppingError`).

A flow with a ``schedule`` also runs on a timer of its own (`RunTimer`), the same
however it is deployed: each tick is a run on ``agent.schedule_input``, its
output published as a message's is. A schedule wactorz cannot run refuses the
agent when it is made.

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
from collections.abc import Mapping
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, cast

from pydantic import JsonValue
from typing_extensions import override
from wactorz.agents.function_agent import AgentSpec, FunctionAgent
from wactorz.core.paths import resolve_state_dir

from waldiez.engine.debug import Stepper, breakpoint_of
from waldiez.engine.engines import (
    EngineName,
    engine_of,
    on_core,
    refusal,
    unsupported_on,
)
from waldiez.engine.native import (
    Completer,
    asks_for_words,
    uses_system_model,
)
from waldiez.flow import DataPathPolicy, Flow, FlowError, load
from waldiez.flow.loader import DeployPath
from waldiez.flow.model import AgentParticipant, JsonObject
from waldiez.flow.schemas import validator
from waldiez.tools import Toolset, close_tools, open_tools, resolve

from .binding import binding, events_topic, hears, topic_refusals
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
    NoSteppingError,
    NoWordsError,
    RecordingError,
    RunBudgetError,
    StartingError,
    check_name,
)
from .other_models import built_models
from .questions import close_questions, run_of
from .run import ASKED_AGAIN, OTHER_FLOW, AgentRun
from .runs import RunBook, fingerprint, flow_input, message_input
from .seal import Seal
from .slots import RunBudget, Slots
from .timer import RunTimer, schedule_refusals

if TYPE_CHECKING:
    from jsonschema.protocols import Validator
    from wactorz.core.actor import Message
    from wactorz.core.questions import Question as AskedQuestion
    from wactorz.core.subscriptions import SubscriptionHub

logger = logging.getLogger(__name__)

#: Whether the task at hand is of another flow, which resumes and asks again after a restart.
_ASKS_AGAIN: ContextVar[bool] = ContextVar("waldiez_asks_again", default=False)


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
        engine = engine_of(loaded)
        problems = unsupported_on(loaded, engine, other_models=True)
        if problems != []:
            raise FlowError(problems, refusal(engine))
        refused = schedule_refusals(loaded.agent.schedule)
        if refused != []:
            raise FlowError(refused, "this flow's schedule cannot run here")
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
        check_name(self.name)
        for part in loaded.participants.values():
            if isinstance(part, AgentParticipant) and part.actor == self.name:
                raise AskSelfError(self.name)
        for topic in bound.subscribes:
            if hears(topic, self.events_topic):
                raise HearsItselfError(self.name, topic)
        #: The flow this agent runs.
        self.flow: Flow = loaded
        #: The engine that runs it.
        self.engine: EngineName = engine
        #: Whether its runs keep a journal: to resume, record, replay and step them.
        self.journals: bool = on_core(engine)
        #: The flow's tools by id, ready to call.
        self.tools: dict[str, Toolset] = resolve(loaded, folder=type(self).FOLDER)
        #: The system's model as this agent meters it, or None without one.
        self.completer: Completer | None = cast("Completer | None", self.llm)
        #: Whether a run can call the system's model, so must be refused without one.
        self.needs_model: bool = uses_system_model(loaded)
        #: Where a run asks a person for words, so must be refused where wactorz takes none.
        self.asks_words: list[str] = asks_for_words(loaded)
        #: The flow's other models by id, as this agent meters them (``me.llm_for``).
        self.models: dict[str, Completer] = cast(
            "dict[str, Completer]", built_models(loaded, self.completer, self.llm_for)
        )
        schema = loaded.agent.input_schema
        self._input: Validator | None = None if schema is None else validator(schema)
        #: The runs going that nothing waits on (resumed, or started by `start_run`): the
        #: agent stopping cancels them (and keeps their records), `stop_run` one for good.
        self._detached: DetachedRuns = DetachedRuns()
        #: Where its runs go, ``concurrency`` at once, whatever started them.
        self.slots: Slots = Slots(bound.concurrency)
        policy = self.data_policy() if self.DEPLOY_PATH == "data" else None
        #: How many runs it may start in an hour: any number, but for the flow runner's.
        self.budget: RunBudget = RunBudget(
            self.name, None if policy is None else policy.max_runs_per_hour
        )
        schedule = loaded.agent.schedule
        #: What starts a run at each tick of the flow's schedule, if it has one.
        self.timer: RunTimer | None = (
            None
            if schedule is None
            else RunTimer(
                self.name, schedule, self.slots, self._scheduled, self.recall, self.persist
            )
        )
        state = Path(resolve_state_dir(persistence_dir))
        #: Its runs as its state keeps them: the flow runner's sealed, as a spawn may bring state.
        self.book: RunBook = RunBook(
            self.recall,
            self.persist,
            self.RECORDED if self.journals else 0,
            None if policy is None else Seal(self.name, os.environ, state),
        )
        #: Whether it has started: its tools are open, and what it kept is resumed.
        self.ready: bool = False
        #: The debug runs going, by run id.
        self.debug_runs: DebugRuns = DebugRuns(type(self).DEBUG_RUNS)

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
        self.book.drop_unsealed()
        kept = self.runs()  # read before it listens: a message's run is not one to resume
        await super().on_start()
        if self.journals:
            _ = await self.resume_runs(kept)
        else:
            for run_id, record in kept.items():
                await AgentRun(self, run_id, record).cut_off()
        # What a run dropped just now asked, and one that ended as the agent went down.
        await close_questions(
            self,
            lambda run_id: not self._unfinished(run_id),
            "the run that asked this will not go on",
        )
        if self.timer is not None:
            self.timer.start()
        self.ready = True

    @override
    async def on_stop(self) -> None:
        self.ready = False
        going = [
            *(() if self.timer is None else self.timer.cancel_all()),
            *self._detached.cancel_all(),
            *(d.task for d in self.debug_runs.values()),
        ]
        for debug in self.debug_runs.values():
            _ = debug.task.cancel()
        _ = await asyncio.gather(*going, return_exceptions=True)
        await close_tools(self.tools)
        await super().on_stop()
        # wactorz 0.8.3 keeps both on an actor that stopped, and the dashboard's Start starts
        # the same one: each message would then run once more, and no answer be heard. Its
        # next release forgets them itself.
        self._sub_hub: SubscriptionHub | None = None
        self._hearing_answers: bool = False

    @override
    async def _on_message(self, payload: object, topic: str = "") -> None:
        """A topic's message: a run, whose failure is the run's and not the agent's.

        wactorz has said it on the feed. Raised further, it would count as a crash of
        the agent, which a few of them in a row take down: a publisher of malformed
        messages, or a model that is out, would stop every other run.
        """
        try:
            await super()._on_message(message_input(payload), topic)
        except (InvalidInputError, RunBudgetError) as refused:
            logger.warning("[%s] a message on %s was refused: %s", self.name, topic, refused)
        except Exception:
            logger.exception("[%s] the run of a message on %s failed", self.name, topic)

    @override
    async def _answer_now(self, msg: "Message") -> None:
        """A task, noting whether another flow asked for it: that one asks again after a restart."""
        asker = None if self._registry is None else self._registry.get(msg.sender_id)
        token = _ASKS_AGAIN.set(isinstance(asker, FlowAgent) and asker.journals)
        try:
            await super()._answer_now(msg)
        finally:
            _ASKS_AGAIN.reset(token)

    async def settle(self) -> None:
        """Have what this agent keeps on the disk now, rather than wactorz's moment later.

        It is written on the loop, as when an agent stops: a few milliseconds, once a turn.
        """
        await self._save_persistent_state()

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
        return await AgentRun(self, uuid.uuid4().hex, self._fresh(given)).go()

    def start_run(self, given: JsonObject) -> str:
        """Start a run of the flow on ``given``, and answer its id at once.

        For a caller that follows the run by its events (``waldiez run --wactorz``,
        the runs route): it goes as a topic message's run does, kept to resume and
        its output published, but nothing waits on it. Refused as `run` refuses,
        and with `BusyError` while ``concurrency`` runs are going or waiting,
        whatever started them: what a caller can start is bounded, and so is what
        each event of a run rewrites of the unfinished runs' records. One asked
        for before the agent has started is refused with `StartingError`: wactorz
        lists an agent before that, while its tools are still being opened.
        """
        self._check_ready()
        # One just detached has not asked for its slot yet.
        if len({*self._detached, *self.slots.going, *self.slots.waiting}) >= self.slots.most:
            raise BusyError(self.name, self.slots.most)
        run_id = uuid.uuid4().hex
        self._detach(run_id, self._fresh(given))
        return run_id

    def _check_ready(self) -> None:
        if not self.ready:
            raise StartingError(self.name)

    def _detach(self, run_id: str, record: JsonObject) -> None:
        self._detached.start(run_id, self._alone(run_id, record))

    def stop_run(self, run_id: str) -> bool:
        """Stop for good a run nothing waits on (a scheduled one too); whether it was going.

        It is told as done ``stopped`` and not kept to resume (nor recorded, as a
        stopped debug run is not). A run a message started is wactorz's to end.
        """
        return any(runs.stop(run_id) for runs in self._unawaited())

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
        self.budget.take()
        return {
            "input": given,
            "seed": random.getrandbits(64),
            "flow": fingerprint(self.flow),
            "journal": [],
            "events": 0,
            "asked_again": _ASKS_AGAIN.get(),
        }

    def stopping(self, run_id: str) -> bool:
        """Whether run ``run_id`` was asked to stop for good (`stop_run`)."""
        return any(runs.stopping(run_id) for runs in self._unawaited())

    def _unawaited(self) -> tuple[DetachedRuns, ...]:
        """The runs nothing waits on: the detached ones, and the timer's."""
        return (self._detached,) if self.timer is None else (self._detached, self.timer.runs)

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
        (`DebugLimitError`), and so is one on an engine that cannot hold it
        (`NoSteppingError`), or asked for before the agent has started (`StartingError`).
        """
        self._check_ready()
        if not self.journals:
            raise NoSteppingError(self.name, self.engine)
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
            _ = await AgentRun(self, run_id, record, debug, self.DEBUG_HOLD_S).go()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("[%s] debug run %s broke", self.name, run_id)

    def runs(self) -> dict[str, JsonObject]:
        """The unfinished runs kept in this agent's state, by run id."""
        return self.book.runs()

    def _unfinished(self, run_id: str) -> bool:
        return run_id in self.runs() or run_id in self.debug_runs

    async def resume_runs(self, kept: Mapping[str, JsonObject] | None = None) -> list[str]:
        """Resume every unfinished run kept for this flow (``kept``: these); the ids resumed.

        A record of another flow (the agent was given a new one) is dropped, and
        told as stopped. So is one that another flow asked for: that flow resumes
        too, and asks again. When a run could not start here either (its flow
        calls the system's model and there is none, or asks a person for words
        and this agent may not), every record is left as it is, for a start that can.
        """
        resumed: list[str] = []
        cannot_run = (self.completer is None and self.needs_model) or (
            self.asks_words != [] and not self.takes_words
        )
        for run_id, record in (self.runs() if kept is None else kept).items():
            if record.get("flow") != fingerprint(self.flow):
                logger.warning("[%s] dropped run %s: its flow was changed", self.name, run_id)
                await AgentRun(self, run_id, record).cut_off(OTHER_FLOW)
                continue
            if record.get("asked_again") is True:
                await AgentRun(self, run_id, record).cut_off(ASKED_AGAIN)
                continue
            if cannot_run:
                logger.warning("[%s] run %s waits: it cannot go on here yet", self.name, run_id)
                continue
            self._detach(run_id, record)
            resumed.append(run_id)
        return resumed

    async def _scheduled(self, run_id: str) -> JsonValue:
        """A tick's run on the flow's ``schedule_input``; one that cannot start is logged."""
        given = self.flow.agent.schedule_input
        try:
            record = self._fresh({} if given is None else dict(given))
        except (NoModelError, NoWordsError, RunBudgetError):
            logger.exception("[%s] a scheduled run could not start", self.name)
            return None
        return await self._alone(run_id, record)

    async def _alone(self, run_id: str, record: JsonObject) -> JsonValue:
        """A run nothing waits on: its output published as a message's."""
        try:
            output = await AgentRun(self, run_id, record).go()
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
        finds the answer in the book. One that has ended never will: its questions
        are closed then, and an answer that came just before is said to be unused
        rather than passing unseen.
        """
        run_id = run_of(question.id)
        if run_id is None or self._unfinished(run_id):
            await super().on_operator_answer(question, option)
            return
        logger.warning(
            "[%s] question %s was answered after its run %s ended: the answer is not used",
            self.name,
            question.id,
            run_id,
        )

    async def ask_actor(self, actor: str, payload: JsonValue, timeout_s: float | None) -> object:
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
