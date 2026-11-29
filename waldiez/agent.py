# SPDX-License-Identifier: Apache-2.0
"""A flow as a wactorz agent: one class for both ways of deploying it.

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

- **Export (code):** `build` binds a flow to a subclass, which an exported
  folder's ``agent.py`` registers with wactorz. Its module tools are imported
  from that folder.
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
and nothing falls back to the system's model. Its MCP servers
are connected when it starts, before it listens to anything, and disconnected
when it stops. The
actor's name is wactorz's to give (the spawn's ``name``): the flow's
``agent.name`` names the class an export registers, and nothing else.
"""

import asyncio
import hashlib
import json
import logging
import os
import random
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, cast

from jsonschema import Draft202012Validator
from pydantic import JsonValue
from typing_extensions import override
from wactorz.agents.function_agent import AgentSpec, FunctionAgent
from wactorz.core.topic_bus import topic_matches
from wactorz.llm_factory import ProviderUnavailableError

from .binding import EVENTS_PREFIX, Binding, binding, events_topic, redacted, topic_refusals
from .engine import DoneEvent, Engine, Event
from .engine.journal import Journal, JournalRuntime
from .engine.native import (
    Completer,
    NativeRuntime,
    Question,
    asks_for_words,
    other_models_used,
    unsupported,
    uses_system_model,
)
from .flow import DataPathPolicy, Flow, FlowError, load
from .flow.errors import Problem
from .flow.loader import DeployPath, Source
from .flow.model import AgentParticipant, JsonObject, Model
from .tools import Toolset, close_tools, open_tools, resolve

if TYPE_CHECKING:
    from jsonschema.protocols import Validator

#: The persisted key of a flow agent's unfinished runs: run id to its record.
RUNS_KEY = "waldiez_runs"

logger = logging.getLogger(__name__)


def fingerprint(flow: Flow) -> str:
    """What a run's record says it ran, so a run of another flow is never resumed on this one."""
    text = json.dumps(flow.to_json(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


class NoModelError(RuntimeError):
    """A flow agent started without the system's model, which its flow needs."""

    def __init__(self, actor_name: str) -> None:
        """The error for actor ``actor_name``."""
        super().__init__(
            f"{actor_name}: wactorz gave this agent no model (it runs without an LLM),"
            " and its flow calls the system's model"
        )


class NoWordsError(RuntimeError):
    """A flow agent that may not ask a person for words, which its flow does."""

    def __init__(self, actor_name: str, where: list[str]) -> None:
        """The error for actor ``actor_name``, whose flow asks for words at ``where``."""
        super().__init__(
            f"{actor_name}: wactorz lets this agent ask a person for options only (on a node,"
            " words need main's signature enforced), and its flow asks for words at "
            + ", ".join(where)
        )


def question_id(run_id: str, step: int) -> str:
    """The id of the question run ``run_id`` asks at journal step ``step``."""
    return f"waldiez-{run_id}-{step}"


class AskSelfError(ValueError):
    """An `agent` participant naming the flow's own agent, which would wait on its own turn."""

    def __init__(self, actor_name: str) -> None:
        """The error for actor ``actor_name``."""
        super().__init__(f"{actor_name}: an agent participant cannot ask the flow's own agent")


class HearsItselfError(ValueError):
    """A subscription that takes in the agent's own events, each of which would start a run."""

    def __init__(self, actor_name: str, topic: str) -> None:
        """The error for actor ``actor_name`` subscribing to ``topic``."""
        super().__init__(
            f"{actor_name}: subscribing to {topic!r} would take in its own events"
            f" ({events_topic(actor_name)}), each starting a run"
        )


class InvalidInputError(ValueError):
    """A run's input that breaks the flow's ``agent.input_schema``; nothing ran."""

    def __init__(self, errors: list[str]) -> None:
        """The error listing what is wrong with the input."""
        super().__init__("the input breaks the flow's input_schema: " + "; ".join(errors))
        self.errors: list[str] = errors


class FlowOptionError(ValueError):
    """A flow runner spawned without a flow, or with one where none belongs."""

    @classmethod
    def missing(cls) -> "FlowOptionError":
        """The error for a flow runner spawned with no ``flow`` option."""
        return cls("a flow runner needs the flow to run: spawn it with options {'flow': {...}}")

    @classmethod
    def not_an_object(cls) -> "FlowOptionError":
        """The error for a ``flow`` option that is not the flow's JSON object."""
        return cls("the 'flow' option is the flow's JSON object (never a path or text)")

    @classmethod
    def unexpected(cls, agent_name: str) -> "FlowOptionError":
        """The error for a flow handed to an agent that runs its own."""
        return cls(f"{agent_name} runs its own flow; it takes no 'flow' option")


def flow_input(payload: object) -> JsonObject:
    """A run's input from what arrived: a JSON object, or text as ``{"text": ...}``."""
    if isinstance(payload, dict):
        return cast("JsonObject", payload)
    return {"text": payload if isinstance(payload, str) else json.dumps(payload)}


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
    #: spawn: a spawn config may be written by a model.
    POLICY: ClassVar[DataPathPolicy] = DataPathPolicy()
    #: Where module tools are imported from: an export's folder. None on the
    #: flow runner, which refuses module tools.
    FOLDER: ClassVar[Path | None] = None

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
            requires=bound.requires,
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
        #: The resumed runs still going, so a stop cancels them (and keeps their records).
        self._resumed: set[asyncio.Task[JsonValue]] = set()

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
        loaded = load(
            cast("Mapping[str, JsonValue]", flow), path=self.DEPLOY_PATH, policy=self.POLICY
        )
        if self.DEPLOY_PATH == "data":
            refused = topic_refusals(loaded.flow)
            if refused != []:
                raise FlowError(refused)
        return loaded.flow

    @override
    async def on_start(self) -> None:
        await open_tools(self.flow, self.tools)
        await super().on_start()
        _ = self.resume_runs()

    @override
    async def on_stop(self) -> None:
        resumed, self._resumed = self._resumed, set()
        for task in resumed:
            _ = task.cancel()
        _ = await asyncio.gather(*resumed, return_exceptions=True)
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
        if self._input is not None:
            errors = [e.message for e in self._input.iter_errors(given)]
            if errors != []:
                raise InvalidInputError(errors)
        if self.completer is None and self.needs_model:
            raise NoModelError(self.name)
        if self.asks_words != [] and not self.takes_words:
            raise NoWordsError(self.name, self.asks_words)
        record: JsonObject = {
            "input": given,
            "seed": random.getrandbits(64),
            "flow": fingerprint(self.flow),
            "journal": [],
            "events": 0,
        }
        return await self._go(uuid.uuid4().hex, record, self.completer)

    async def _go(self, run_id: str, record: JsonObject, completer: Completer | None) -> JsonValue:
        """Run (or resume) the run ``run_id`` from its record, kept until it ends.

        A run that is cancelled keeps its record, to be resumed when the agent
        starts again; one that ends, or fails, has it removed. One that raises
        is told on the events topic as done with an ``error``, so whoever
        follows it does not wait for it, and the exception goes on.
        """
        journal = Journal.from_json(record["journal"])
        topic = self.events_topic
        already = _whole(record.get("events"))
        sent = 0

        def save() -> None:
            record["journal"] = journal.to_json()
            record["events"] = max(sent, already)
            self._keep_run(run_id, record)

        async def publish_event(event: Event) -> None:
            nonlocal sent
            sent += 1
            if sent <= already:  # sent before the restart, and replayed since
                return
            await self.publish(topic, redacted({"run": run_id, "seq": sent, **event.to_json()}))
            save()

        native = NativeRuntime(
            self.flow,
            completer,
            resolve=self._resolve,
            tools=self.tools,
            operator=_RunOperator(self, run_id, journal),
            asker=self._ask_actor,
        )
        runtime = JournalRuntime(native, journal, save)
        seed = _whole(record.get("seed"))
        engine = Engine(self.flow, runtime, publish_event, rng=random.Random(seed))  # noqa: S311  # routing, not secrets
        save()
        try:
            outcome = await engine.run(cast("JsonObject", record["input"]))
        except asyncio.CancelledError:
            raise
        except Exception as problem:
            self._forget_run(run_id)
            await self._tell_broken(run_id, max(sent, already) + 1, problem)
            raise
        self._forget_run(run_id)
        return outcome.output

    def _resolve(self, model_id: str, _model: Model) -> Completer:
        """A run's provider for the flow's model ``model_id``, built with the agent."""
        return self.models[model_id]

    async def _tell_broken(self, run_id: str, seq: int, problem: Exception) -> None:
        """Say on the events topic that run ``run_id`` broke (logged, if that fails too)."""
        broken = DoneEvent.broken(problem).to_json()
        try:
            await self.publish(self.events_topic, redacted({"run": run_id, "seq": seq, **broken}))
        except Exception:  # the run's own error is the one to raise
            logger.exception("[%s] could not say run %s broke", self.name, run_id)

    def runs(self) -> dict[str, JsonObject]:
        """The unfinished runs kept in this agent's state, by run id (anything else is skipped)."""
        kept = cast("object", self.recall(RUNS_KEY, {}))
        if not isinstance(kept, dict):
            return {}
        book = cast("dict[str, object]", kept)
        return {k: cast("JsonObject", v) for k, v in book.items() if isinstance(v, dict)}

    def _keep_run(self, run_id: str, record: JsonObject) -> None:
        # All runs under one key: wactorz cannot delete a key, so a key per run
        # would outlive every run. What is rewritten is the unfinished runs, at
        # most ``concurrency`` of them.
        self.persist(RUNS_KEY, {**self.runs(), run_id: dict(record)})

    def _forget_run(self, run_id: str) -> None:
        runs = self.runs()
        _ = runs.pop(run_id, None)
        self.persist(RUNS_KEY, runs)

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
                self._forget_run(run_id)
                continue
            task = asyncio.create_task(self._resume(run_id, record, self.completer))
            self._resumed.add(task)
            task.add_done_callback(self._resumed.discard)
            resumed.append(run_id)
        return resumed

    async def _resume(
        self, run_id: str, record: JsonObject, completer: Completer | None
    ) -> JsonValue:
        """A run resumed after a start: its output published, as a topic message's would be."""
        try:
            output = await self._go(run_id, record, completer)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("[%s] resumed run %s failed", self.name, run_id)
            return None
        publishes = self.flow.agent.publishes
        if publishes is not None:
            await self.publish(publishes, output)
        return output

    async def _ask_actor(self, actor: str, payload: JsonValue, timeout_s: float | None) -> object:
        """An `agent` participant's task to ``actor``, answered (wactorz's timeout unless given)."""
        if timeout_s is None:
            return cast("object", await self.ask(actor, payload))
        return cast("object", await self.ask(actor, payload, timeout=timeout_s))

    @property
    def resuming(self) -> tuple["asyncio.Task[JsonValue]", ...]:
        """The resumed runs still going."""
        return tuple(self._resumed)

    @override
    def _current_task_description(self) -> str:
        return f"running flow {self.flow.name!r}"


@dataclass
class _RunOperator:
    """Asks the person a run's questions, each once, whatever restarts come between.

    Each is named by the run and the step it is asked at (`question_id`). A
    resumed run replays to the same step and asks the same question, so wactorz
    finds it in the agent's question book and returns its answer, or waits for
    it, rather than asking it again.
    """

    agent: FlowAgent
    run_id: str
    journal: Journal

    async def ask(self, question: Question, /) -> str:
        return await self.agent.ask_operator(
            question.text,
            options=question.options,
            timeout=question.timeout_s,
            context=question.context,
            id=question_id(self.run_id, self.journal.step),
            free_text=question.words,
        )


class FlowRunner(FlowAgent):
    """Runs the flow a spawn hands it, loaded as data (the flow runner)."""

    DEPLOY_PATH: ClassVar[DeployPath] = "data"
    AGENT_NAME: ClassVar[str] = "waldiez-flow-runner"
    DESCRIPTION: ClassVar[str] = (
        "Runs a waldiez flow given as data: spawn it with options {'flow': {...}}."
    )
    #: Waits to be spawned with a flow; never started with the system.
    AUTOSTART: ClassVar[bool] = False


def build(
    source: Source | Flow, *, folder: str | os.PathLike[str] | None = None
) -> type[FlowAgent]:
    """A flow agent class with ``source`` bound to it: the export path.

    ``source`` is a loaded `Flow`, or anything `waldiez.load` reads (loaded for
    export). ``folder`` is where its module tools are imported from; by
    default, the folder of a ``source`` given as a file path. The class is what
    an exported folder registers with wactorz, as
    ``WACTORZ_AGENTS=<package>.agent:Agent`` or ``wactorz.run(Agent)``.
    """
    flow = source if isinstance(source, Flow) else load(source).flow
    if folder is None:
        folder = _folder_of(source)
    bound = binding(flow)
    attributes: dict[str, object] = {
        "FLOW": flow,
        "FOLDER": None if folder is None else Path(folder),
        "AGENT_NAME": bound.name,
        "DESCRIPTION": bound.description,
        "SUBSCRIBES": bound.subscribes,
        "PUBLISHES": () if bound.publishes is None else (bound.publishes,),
        "INPUT_SCHEMA": bound.input_schema,
        "OUTPUT_SCHEMA": bound.output_schema,
        "REQUIRES": bound.requires,
        "__doc__": f"The waldiez flow {flow.name!r} as a wactorz agent.",
    }
    return cast("type[FlowAgent]", type(_class_name(bound.name), (FlowAgent,), attributes))


def _folder_of(source: Source | Flow) -> Path | None:
    """The folder of a flow given as a file path; None for one given as data or text."""
    if isinstance(source, os.PathLike):
        return Path(source).parent
    if isinstance(source, str) and source.lstrip()[:1] not in {"{", "["}:
        return Path(source).parent
    return None


def _whole(value: JsonValue) -> int:
    """A kept count or seed: the number it is, 0 for anything else."""
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _class_name(agent_name: str) -> str:
    return "".join(part.capitalize() for part in agent_name.split("-")) + "Flow"


__all__ = [
    "EVENTS_PREFIX",
    "RUNS_KEY",
    "AskSelfError",
    "Binding",
    "FlowAgent",
    "FlowOptionError",
    "FlowRunner",
    "HearsItselfError",
    "InvalidInputError",
    "NoModelError",
    "NoWordsError",
    "binding",
    "build",
    "events_topic",
    "fingerprint",
    "flow_input",
    "question_id",
    "run_flow",
    "topic_refusals",
]
