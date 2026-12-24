# SPDX-License-Identifier: Apache-2.0
"""Waldiez: design multi-agent flows and run them on wactorz.

The format (`waldiez.flow`) and the engine (`waldiez.engine`) never load
wactorz, so importing them, or this package, does not either. The names that
need it (the flow agent, `build`, `env_needs`, and `run` and `start`, a flow
run in a notebook's cell) are imported when first used.
"""

import importlib
import warnings
from typing import TYPE_CHECKING, cast

from ._version import __version__
from .flow import DataPathPolicy, Flow, FlowError, Loaded, Problem, load
from .flow.needs import Need, unmet

if TYPE_CHECKING:
    from .agent import FlowAgent, FlowRunner
    from .export import build
    from .needs import env_needs
    from .notebook import run
    from .widget import start

#: The names imported when first used, by the module that has them.
_ON_USE = {
    "FlowAgent": "waldiez.agent",
    "FlowRunner": "waldiez.agent",
    "build": "waldiez.export",
    "env_needs": "waldiez.needs",
    "run": "waldiez.notebook",
    "start": "waldiez.widget",
}


def __getattr__(name: str) -> object:
    """A name that needs wactorz, imported now (PEP 562)."""
    module = _ON_USE.get(name)
    if module is None:
        msg = f"module 'waldiez' has no attribute {name!r}"
        raise AttributeError(msg)
    with warnings.catch_warnings():
        # asyncssh, which wactorz imports, uses what newer cryptography releases deprecate: nothing
        # for the reader to do. After the filters they set, which win.
        warnings.filterwarnings("ignore", module=r"asyncssh\.", append=True)
        value = cast("object", getattr(importlib.import_module(module), name))
    globals()[name] = value
    return value


__all__ = [
    "DataPathPolicy",
    "Flow",
    "FlowAgent",
    "FlowError",
    "FlowRunner",
    "Loaded",
    "Need",
    "Problem",
    "__version__",
    "build",
    "env_needs",
    "load",
    "run",
    "start",
    "unmet",
]
