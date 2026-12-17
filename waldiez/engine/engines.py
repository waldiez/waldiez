# SPDX-License-Identifier: Apache-2.0
"""Which engine runs a flow, and what in it that engine does not run.

A flow names its engine (``"engine"``; none is `DEFAULT_ENGINE`), and whoever
runs it may name another (``--engine``), which wins (`engine_of`). Every engine
asks people and calls models the same way, so what the native runtime refuses
of those (options wactorz cannot show, models it was given no way to make) is
refused on every engine (`unsupported_on`), and they run the rest; one whose
extra is not installed is said to be missing it.

The native engine and LangGraph's run on the routing core, which a host journals,
resumes and steps (`on_core`, `core_engine`); AG2 passes and routes the turns itself.
"""

import importlib.util
from typing import Literal, get_args

from waldiez.flow.errors import Problem
from waldiez.flow.model import Flow

from .core import Engine
from .native import unsupported

#: The engines a flow may name.
EngineName = Literal["wactorz", "ag2", "langgraph"]
#: Every engine name, as a command line offers them.
ENGINES: tuple[EngineName, ...] = get_args(EngineName)
#: The engine of a flow that names none: wactorz's native one.
DEFAULT_ENGINE: EngineName = "wactorz"
#: How each engine is named to a person.
LABELS: dict[EngineName, str] = {"wactorz": "native", "ag2": "AG2", "langgraph": "LangGraph"}
#: The engines that need an extra, each named as its extra and the package that brings.
WITH_EXTRA: tuple[EngineName, ...] = ("ag2", "langgraph")


def engine_of(flow: Flow, chosen: EngineName | None = None) -> EngineName:
    """The engine a run of ``flow`` uses: ``chosen``, else the flow's own, else the default."""
    if chosen is not None:
        return chosen
    return DEFAULT_ENGINE if flow.engine is None else flow.engine


def unsupported_on(flow: Flow, engine: EngineName, *, other_models: bool = False) -> list[Problem]:
    """What in ``flow`` ``engine`` cannot run yet, where it is.

    ``other_models`` says whether the run will be given a way to make the models
    other than the system's (`waldiez.engine.native.unsupported`).
    """
    problems = unsupported(flow, other_models=other_models)
    if engine in WITH_EXTRA and importlib.util.find_spec(engine) is None:
        needs = f'the {LABELS[engine]} engine needs its extra: pip install "waldiez[{engine}]"'
        problems.append(Problem("/engine", needs))
    return problems


def on_core(engine: EngineName) -> bool:
    """Whether ``engine`` runs on the routing core, so its runs can be journaled and stepped."""
    return engine != "ag2"


def core_engine(engine: EngineName) -> type[Engine]:
    """The class that runs a flow on ``engine``, one `on_core`."""
    if engine == "langgraph":
        from .langgraph import LangGraphEngine  # noqa: PLC0415  # an extra, loaded when asked for

        return LangGraphEngine
    return Engine


def refusal(engine: EngineName) -> str:
    """What is said of a flow `unsupported_on` finds something in."""
    return f"this flow needs what the {LABELS[engine]} engine does not run yet"


def no_stepping(engine: EngineName) -> str:
    """What is said of a run to be stepped on an engine that cannot hold one at its stops."""
    return f"a run on the {LABELS[engine]} engine cannot be stepped yet"


__all__ = [
    "DEFAULT_ENGINE",
    "ENGINES",
    "LABELS",
    "WITH_EXTRA",
    "EngineName",
    "core_engine",
    "engine_of",
    "no_stepping",
    "on_core",
    "refusal",
    "unsupported_on",
]
