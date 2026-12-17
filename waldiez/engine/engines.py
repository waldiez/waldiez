# SPDX-License-Identifier: Apache-2.0
"""Which engine runs a flow, and what in it that engine does not run yet.

A flow names its engine (``"engine"``; none is `DEFAULT_ENGINE`), and whoever
runs it may name another (``--engine``), which wins (`engine_of`). Every engine
asks people and calls models the same way, so what the native runtime refuses
of those (options wactorz cannot show, models it was given no way to make) is
refused on every engine; then an engine not built yet (LangGraph) refuses the
flow (`unsupported_on`). The AG2 engine runs the rest; it is said to be missing
when its extra is not installed.
"""

import importlib.util
from typing import Literal, get_args

from waldiez.flow.errors import Problem
from waldiez.flow.model import Flow

from .native import unsupported

#: The engines a flow may name.
EngineName = Literal["wactorz", "ag2", "langgraph"]
#: Every engine name, as a command line offers them.
ENGINES: tuple[EngineName, ...] = get_args(EngineName)
#: The engine of a flow that names none: wactorz's native one.
DEFAULT_ENGINE: EngineName = "wactorz"
#: How each engine is named to a person.
LABELS: dict[EngineName, str] = {"wactorz": "native", "ag2": "AG2", "langgraph": "LangGraph"}
#: The extra that installs the AG2 engine.
AG2_EXTRA = 'pip install "waldiez[ag2]"'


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
    if engine == "langgraph":
        problems.append(Problem("/engine", "the LangGraph engine is not built yet"))
    elif engine == "ag2" and importlib.util.find_spec("ag2") is None:
        problems.append(Problem("/engine", f"the AG2 engine needs its extra: {AG2_EXTRA}"))
    return problems


def refusal(engine: EngineName) -> str:
    """What is said of a flow `unsupported_on` finds something in."""
    return f"this flow needs what the {LABELS[engine]} engine does not run yet"


def no_stepping(engine: EngineName) -> str:
    """What is said of a run to be stepped on an engine that cannot hold one at its stops."""
    return f"a run on the {LABELS[engine]} engine cannot be stepped yet"


__all__ = [
    "AG2_EXTRA",
    "DEFAULT_ENGINE",
    "ENGINES",
    "LABELS",
    "EngineName",
    "engine_of",
    "no_stepping",
    "refusal",
    "unsupported_on",
]
