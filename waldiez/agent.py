# SPDX-License-Identifier: Apache-2.0
"""A flow as a wactorz agent: one class for both ways of deploying it.

`FlowAgent` is a wactorz `FunctionAgent` whose specification comes from the
flow's ``agent`` section: its name, topics, schemas and ``concurrency``. Each
message on a subscribed topic, and each task sent to it, is one run. A run has
its own state (histories, contexts, turns) in a fresh `Engine`, so
``concurrency: N`` is N independent conversations. A run's turn and end events
are published on the agent's own topic (`events_topic`) for the live view, and
its ``agent.output`` is what the agent publishes or answers.

- **Export (code):** `build` binds a flow to a subclass, which an exported
  folder's ``agent.py`` registers with wactorz.
- **Flow runner (data):** `FlowRunner` is registered with wactorz through the
  ``wactorz.agents`` entry point and does not start by itself. A spawn hands it
  a flow in ``options`` (``{"flow": {...}}``), which it loads with the data-path
  refusals, since a spawn config may be written by a model.

Either way the same class runs the flow, so the two paths cannot diverge.
"""

import json
import uuid
from collections.abc import Mapping
from typing import TYPE_CHECKING, ClassVar, cast

from jsonschema import Draft202012Validator
from pydantic import JsonValue
from typing_extensions import override
from wactorz.agents.function_agent import AgentSpec, FunctionAgent

from .engine import Engine, Event
from .engine.native import Completer, NativeRuntime, unsupported
from .flow import DataPathPolicy, Flow, FlowError, load
from .flow.loader import DeployPath, Source
from .flow.model import JsonObject

if TYPE_CHECKING:
    from jsonschema.protocols import Validator

#: The topic family a flow agent's events go out on: ``waldiez/<agent>/turns``.
EVENTS_PREFIX = "waldiez"


def events_topic(agent_name: str) -> str:
    """Where the agent named ``agent_name`` publishes its runs' events."""
    return f"{EVENTS_PREFIX}/{agent_name}/turns"


class NoModelError(RuntimeError):
    """A flow agent started without the system's model, which its flow needs."""

    def __init__(self, agent_name: str) -> None:
        """The error for agent ``agent_name``."""
        super().__init__(
            f"{agent_name}: wactorz gave this agent no model (it runs without an LLM),"
            " and its flow's participants need one"
        )


class FlowOptionError(ValueError):
    """A flow runner spawned without a flow, or with one where none belongs."""

    @classmethod
    def missing(cls) -> "FlowOptionError":
        """The error for a flow runner spawned with no ``flow`` option."""
        return cls("a flow runner needs the flow to run: spawn it with options {'flow': {...}}")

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

    def __init__(
        self,
        flow: Mapping[str, JsonValue] | None = None,
        *,
        name: str | None = None,
        actor_id: str | None = None,
        persistence_dir: str | None = None,
        llm_provider: Completer | None = None,
    ) -> None:
        """Bind the flow: the class's own, or the ``flow`` a spawn passed."""
        loaded = self._flow(flow)
        problems = unsupported(loaded)
        if problems != []:
            raise FlowError(problems, "this flow needs what the native engine does not run yet")
        agent = loaded.agent
        spec = AgentSpec(
            fn=run_flow,
            name=agent.name,
            subscribes=_topics(agent.subscribes),
            publishes=agent.publishes,
            description=_or(agent.description, loaded.name),
            input_schema=_object(agent.input_schema),
            output_schema=_object(agent.output_schema),
            requires={} if agent.requires is None else agent.requires.model_dump(exclude_none=True),
            concurrency=agent.concurrency,
        )
        if name == getattr(type(self), "AGENT_NAME", None):
            name = None  # wactorz's default for an unnamed spawn: the flow names its agent
        super().__init__(
            spec,
            actor_id=actor_id,
            name=name,
            persistence_dir=persistence_dir,
            llm_provider=llm_provider,
        )
        #: The flow this agent runs.
        self.flow: Flow = loaded
        #: The system's model as this agent meters it, or None without one.
        self.completer: Completer | None = cast("Completer | None", self.llm)
        schema = agent.input_schema
        self._input: Validator | None = None if schema is None else Draft202012Validator(schema)

    def _flow(self, flow: Mapping[str, JsonValue] | None) -> Flow:
        bound = type(self).FLOW
        if bound is not None:
            if flow is not None:
                raise FlowOptionError.unexpected(bound.agent.name)
            return bound
        if flow is None:
            raise FlowOptionError.missing()
        return load(flow, path=self.DEPLOY_PATH, policy=self.POLICY).flow

    @property
    def events_topic(self) -> str:
        """Where this agent publishes its runs' events."""
        return events_topic(self.flow.agent.name)

    async def run(self, given: JsonObject) -> JsonValue:
        """One run of the flow on ``given``; what it publishes or answers."""
        if self._input is not None:
            errors: list[JsonValue] = [e.message for e in self._input.iter_errors(given)]
            if errors != []:
                return {"error": {"input": errors}}
        if self.completer is None:
            raise NoModelError(self.flow.agent.name)
        run_id = uuid.uuid4().hex
        topic = self.events_topic

        async def publish_event(event: Event) -> None:
            await self.publish(topic, {"run": run_id, **event.to_json()})

        engine = Engine(self.flow, NativeRuntime(self.flow, self.completer), publish_event)
        outcome = await engine.run(given)
        return outcome.output

    @override
    def _current_task_description(self) -> str:
        return f"running flow {self.flow.name!r}"


class FlowRunner(FlowAgent):
    """Runs the flow a spawn hands it, loaded as data (the flow runner)."""

    DEPLOY_PATH: ClassVar[DeployPath] = "data"
    AGENT_NAME: ClassVar[str] = "waldiez-flow-runner"
    DESCRIPTION: ClassVar[str] = (
        "Runs a waldiez flow given as data: spawn it with options {'flow': {...}}."
    )
    #: Waits to be spawned with a flow; never started with the system.
    AUTOSTART: ClassVar[bool] = False


def build(source: Source | Flow) -> type[FlowAgent]:
    """A flow agent class with ``source`` bound to it: the export path.

    ``source`` is a loaded `Flow`, or anything `waldiez.load` reads (loaded for
    export). The class is what an exported folder registers with wactorz, as
    ``WACTORZ_AGENTS=<package>.agent:Agent`` or ``wactorz.run(Agent)``.
    """
    flow = source if isinstance(source, Flow) else load(source).flow
    agent = flow.agent
    attributes: dict[str, object] = {
        "FLOW": flow,
        "AGENT_NAME": agent.name,
        "DESCRIPTION": _or(agent.description, flow.name),
        "SUBSCRIBES": _topics(agent.subscribes),
        "PUBLISHES": () if agent.publishes is None else (agent.publishes,),
        "INPUT_SCHEMA": _object(agent.input_schema),
        "OUTPUT_SCHEMA": _object(agent.output_schema),
        "__doc__": f"The waldiez flow {flow.name!r} as a wactorz agent.",
    }
    return cast("type[FlowAgent]", type(_class_name(agent.name), (FlowAgent,), attributes))


def _or(value: str | None, fallback: str) -> str:
    return fallback if value is None else value


def _object(value: JsonObject | None) -> JsonObject:
    return {} if value is None else dict(value)


def _topics(value: str | list[str] | None) -> tuple[str, ...]:
    if value is None:
        return ()
    return (value,) if isinstance(value, str) else tuple(value)


def _class_name(agent_name: str) -> str:
    return "".join(part.capitalize() for part in agent_name.split("-")) + "Flow"


__all__ = [
    "EVENTS_PREFIX",
    "FlowAgent",
    "FlowOptionError",
    "FlowRunner",
    "NoModelError",
    "build",
    "events_topic",
    "flow_input",
    "run_flow",
]
