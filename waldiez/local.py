# SPDX-License-Identifier: Apache-2.0
"""A flow run in this process, with no actor system: what ``waldiez run`` runs.

The engine and the native runtime run it as a flow agent runs them, with the
models built by wactorz's provider factory from the environment wactorz
reads (``LLM_PROVIDER``, ``LLM_MODEL``, the providers' keys, a ``.env`` in the
working folder): the system's model, or the one named here (`prepare`), and
the flow's others each as ``me.llm_for`` builds them. Its tools are made from
the flow's folder, as an export's are. A person is asked through the operator
the caller gives (the terminal, from the CLI), and a debugger may hold the run
at its stops.

`agent` participants are refused: they ask another wactorz actor, and there is
none here. Such a flow runs exported, or on wactorz (``waldiez run --wactorz``).
Nothing is kept: a run here is never resumed or recorded.
"""

import asyncio
import os
import random
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from wactorz.agents.llm.base import LLMProvider
from wactorz.config import CONFIG
from wactorz.llm_factory import (
    ProviderUnavailableError,
    agent_provider,
    close_provider,
    create_provider,
)

from waldiez.agent import InvalidInputError
from waldiez.agent.scripted import answering_tools, scripted
from waldiez.engine import FlowOutcome
from waldiez.engine.debug import Debugger
from waldiez.engine.engines import (
    DEFAULT_ENGINE,
    EngineName,
    core_engine,
    engine_of,
    no_stepping,
    on_core,
    refusal,
    unsupported_on,
)
from waldiez.engine.events import Listener
from waldiez.engine.native import (
    Completer,
    NativeRuntime,
    Operator,
    other_models_used,
    uses_system_model,
)
from waldiez.flow import Flow, FlowError, Problem, load
from waldiez.flow.model import AgentParticipant, JsonObject, Model
from waldiez.flow.needs import PROVIDER_EXTRAS, PROVIDER_KEYS, SHARED_KEY
from waldiez.flow.replies import reply_problems
from waldiez.run_keys import KEYED, with_keys
from waldiez.tools import close_tools, open_tools, resolve


class LocalRunError(ValueError):
    """A flow that cannot run in this process, or not with the model asked for."""

    @classmethod
    def asks_actors(cls, pids: list[str]) -> "LocalRunError":
        """A flow with `agent` participants, which ask an actor this process does not have."""
        return cls(
            f"{', '.join(pids)}: an agent participant asks another wactorz actor, and none runs"
            " here; run the flow on wactorz (--wactorz) or export it"
        )

    @classmethod
    def no_stepping(cls, engine: EngineName) -> "LocalRunError":
        """A run to be stepped on an engine that cannot hold one at its stops yet."""
        return cls(no_stepping(engine))

    @classmethod
    def no_system_model(cls, provider: str, why: str = "it is none") -> "LocalRunError":
        """No system model: the provider named builds none, for ``why``; and what to do."""
        return cls(
            f"the flow calls the system's model, and provider {provider!r} gives none: {why}."
            f" {CHOOSING_A_MODEL}"
        )

    @classmethod
    def provider_not_installed(cls, provider: str) -> "LocalRunError":
        """The provider's package is not installed here."""
        extra = PROVIDER_EXTRAS.get(provider, provider)
        return cls.no_system_model(
            provider, f'its package is not installed (pip install "wactorz[{extra}]")'
        )

    @classmethod
    def no_key(cls, provider: str) -> "LocalRunError":
        """The provider's key is not set, in any variable it is read from."""
        named = " or ".join((*PROVIDER_KEYS[provider], SHARED_KEY))
        return cls.no_system_model(provider, f"its key is not set ({named})")

    @classmethod
    def unknown_keys(cls, providers: list[str]) -> "LocalRunError":
        """Keys given for what takes none."""
        return cls(f"no key can be given for {', '.join(providers)}: only for {', '.join(KEYED)}")


#: The provider whose client is built without a key all the same, and then fails on the first
#: call, not saying why. The others' refuse to be built, or need none.
BUILT_WITHOUT_A_KEY = "anthropic"

#: The provider that answers every turn itself: a run on it calls no model, for any model named.
FAKE = "fake"

#: How the system's model is chosen, said with every refusal for want of one.
CHOOSING_A_MODEL = (
    "Choose it with --llm and --model, or LLM_PROVIDER and LLM_MODEL (in the environment or"
    " .env); to try a flow with no model or key, --llm fake answers every turn itself"
)


@dataclass
class LocalRun:
    """A flow ready to run here, once: loaded, with its models built (`run_local` closes them)."""

    flow: Flow
    #: Where its module tools are imported from and MCP commands start.
    folder: Path
    #: The system's model, or None when no run calls it.
    system: LLMProvider | None
    #: The flow's other models by id.
    models: dict[str, LLMProvider] = field(default_factory=dict[str, LLMProvider])
    #: What the loader had to say.
    warnings: list[Problem] = field(default_factory=list[Problem])
    #: The models a run may call, each as "provider model", the system's first.
    calls: list[str] = field(default_factory=list[str])
    #: The engine that runs it (`waldiez.engine.engines.engine_of`).
    engine: EngineName = DEFAULT_ENGINE
    #: Whether its tools are imported in a thread: this process serves others meanwhile.
    serving: bool = False


def prepare(  # noqa: PLR0913  # each is one of the run's settings, given by name but the first
    source: Path | JsonObject,
    *,
    folder: Path | None = None,
    llm: str | None = None,
    model: str | None = None,
    engine: EngineName | None = None,
    stepped: bool = False,
    keys: Mapping[str, str] | None = None,
) -> LocalRun:
    """The flow in the file ``source``, or the document ``source``, ready to run here.

    Its module tools are imported, and its MCP commands started, from ``folder``:
    by default the file's folder, or the working folder for a document.
    ``llm`` and ``model`` name the system's model (by default wactorz's
    ``LLM_PROVIDER`` and ``LLM_MODEL``). ``engine`` runs it in place of the flow's
    own (`waldiez.engine.engines.engine_of`); a run to be ``stepped`` must be on
    one that holds a run at its stops (`waldiez.engine.engines.on_core`).

    ``keys`` are the run's own, by provider (``{"anthropic": "..."}``): its models
    are made with those alone, never with the environment's. A tool still reads its
    own key from the environment.

    `FlowError` is raised for a flow that does not load, that its engine cannot run
    yet, or whose models cannot be built here, and `LocalRunError` for one that
    cannot run in this process.
    """
    loaded = load(source)
    flow = loaded.flow
    chosen = engine_of(flow, engine)
    if stepped and not on_core(chosen):
        raise LocalRunError.no_stepping(chosen)
    cannot = unsupported_on(flow, chosen, other_models=True)
    if cannot != []:
        raise FlowError(cannot, refusal(chosen))
    actors = [pid for pid, p in flow.participants.items() if isinstance(p, AgentParticipant)]
    if actors != []:
        raise LocalRunError.asks_actors(actors)
    if folder is None:
        folder = source.resolve().parent if isinstance(source, Path) else Path.cwd()
    unknown = [] if keys is None else sorted(set(keys) - set(KEYED))
    if unknown != []:
        raise LocalRunError.unknown_keys(unknown)
    run = LocalRun(flow, folder, None, warnings=loaded.warnings, engine=chosen)
    provider = CONFIG.llm_provider if llm is None else llm
    others = {mid: used for _at, mid, used in other_models_used(flow)}
    if _called(provider, None) == FAKE:
        # A run tried on the fake calls no model at all: it answers for every one the flow names.
        fake = _system_model(provider, model)
        run.system = fake if uses_system_model(flow) else None
        run.models = dict.fromkeys(others, fake)
        run.calls.append(FAKE)
        return run
    if uses_system_model(flow):
        run.system = _system_model(provider, model, keys)
        run.calls.append(_called(provider, run.system))
    _make_others(run, others, keys)
    return run


def _make_others(
    run: LocalRun, others: Mapping[str, Model], keys: Mapping[str, str] | None
) -> None:
    """Make the models ``run``'s flow names besides the system's, or `FlowError`."""
    problems: list[Problem] = []
    for mid, used in others.items():
        try:
            named = "" if used.model is None else used.model
            made = (
                agent_provider(used.provider, named)
                if keys is None
                else with_keys(used.provider, named, keys)
            )
        except ProviderUnavailableError as why:
            problems.append(Problem(f"/models/{mid}", str(why)))
            continue
        run.models[mid] = made
        run.calls.append(_called(used.provider, made))
    if problems != []:
        raise FlowError(problems, "this flow's models cannot be made here")


async def run_local(
    run: LocalRun,
    given: JsonObject,
    *,
    listener: Listener,
    operator: Operator | None = None,
    debugger: Debugger | None = None,
) -> FlowOutcome:
    """One run of ``run``'s flow on ``given``, its events told to ``listener``.

    Input that breaks ``agent.input_schema`` raises `InvalidInputError`, before
    anything starts. The flow's tools are opened for the run and closed after it,
    and so are the connections its models hold. A run on an engine that cannot
    be stepped yet, given a ``debugger``, raises `LocalRunError` before it starts.
    """
    if debugger is not None and not on_core(run.engine):
        raise LocalRunError.no_stepping(run.engine)
    try:
        return await _run(run, given, listener, operator, debugger)
    finally:
        made = {id(p): p for p in (run.system, *run.models.values()) if p is not None}
        for provider in made.values():  # the fake can be every model at once: closed once
            await close_provider(provider)
            await _close_client(provider)


async def _close_client(provider: LLMProvider) -> None:
    """Close the connections of ``provider``'s client, which wactorz 0.8.3 leaves open.

    Its OpenAI, NIM, Anthropic and Gemini providers have no ``aclose`` of their own.
    """
    client = cast("object", getattr(provider, "client", None))
    client = cast("object", getattr(client, "aio", client))  # Gemini's, its asynchronous side
    for name in ("aclose", "close"):
        close = cast("Callable[[], Awaitable[None]] | None", getattr(client, name, None))
        if close is not None:
            await close()
            return


async def _run(
    run: LocalRun,
    given: JsonObject,
    listener: Listener,
    operator: Operator | None,
    debugger: Debugger | None,
) -> FlowOutcome:
    flow = run.flow
    check_input(run, given)
    if run.serving:
        tools = await asyncio.to_thread(resolve, flow, folder=run.folder)
    else:
        tools = resolve(flow, folder=run.folder)

    models = {mid: scripted(made) for mid, made in run.models.items()}

    def resolved(mid: str, _model: Model) -> Completer:
        return models[mid]

    system = answering_tools(run.system)
    try:
        await open_tools(flow, tools)
        if run.engine == "ag2":
            from waldiez.engine.ag2 import Ag2Engine  # noqa: PLC0415  # an extra, loaded when asked for

            return await Ag2Engine(flow, system, resolved, operator, listener, tools).run(given)
        runtime = NativeRuntime(flow, system, resolve=resolved, tools=tools, operator=operator)
        rng = random.Random()  # noqa: S311  # routing, not secrets
        engine = core_engine(run.engine)(flow, runtime, listener, rng, debugger)
        return await engine.run(given)
    finally:
        await close_tools(tools)


def check_input(run: LocalRun, given: JsonObject) -> None:
    """Raise `InvalidInputError` when ``given`` breaks the flow's ``input_schema``."""
    schema = run.flow.agent.input_schema
    if schema is not None:
        errors = reply_problems(schema, given)  # as the loader checks a scheduled run's input
        if errors != []:
            raise InvalidInputError(errors)


def _called(provider: str, made: LLMProvider | None) -> str:
    """``made`` as a person knows it: its provider and its model (none: the provider alone).

    The fake calls none: the model it holds is only what the settings name.
    """
    name = provider.strip().lower()
    model = cast("object", getattr(made, "model", ""))  # each provider's own, not the base's
    return name if name == FAKE else f"{name} {model}".rstrip()


def _system_model(
    provider: str, model: str | None, keys: Mapping[str, str] | None = None
) -> LLMProvider:
    """The system's model from ``provider`` (no ``model``: wactorz's LLM_MODEL), or why not."""
    try:
        if keys is not None:
            return with_keys(provider, CONFIG.llm_model if model is None else model, keys)
        system = create_provider(provider, model)
    except ImportError:  # the provider's SDK
        raise LocalRunError.provider_not_installed(provider) from None
    except Exception as why:  # noqa: BLE001  # an unknown name, or the client's own refusal
        raise LocalRunError.no_system_model(provider, str(why)) from None
    if system is None:
        raise LocalRunError.no_system_model(provider)
    if provider.strip().lower() == BUILT_WITHOUT_A_KEY:
        own = [os.environ.get(variable, "") for variable in PROVIDER_KEYS[BUILT_WITHOUT_A_KEY]]
        if not any(key != "" for key in (*own, CONFIG.llm_api_key)):
            raise LocalRunError.no_key(BUILT_WITHOUT_A_KEY)
    return system


__all__ = ["LocalRun", "LocalRunError", "check_input", "prepare", "run_local"]
