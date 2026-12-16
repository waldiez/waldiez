# SPDX-License-Identifier: Apache-2.0
"""The AG2 engine: a flow's conversations run by AG2's own orchestration.

A flow written for it (``"engine": "ag2"``), or run with ``--engine ag2``, has
its conversation passed turn to turn by an ``ag2.network`` workflow in memory,
the routing as AG2's ``TransitionGraph`` (`graph`), its participants AG2 agents
whose models are wactorz's (`models`). The run says what the native engine says
(`waldiez.engine.events`), and takes the same route; what each turn is shown is
AG2's own. `Ag2Engine` runs it (`engine`); `unsupported` lists what in a flow
this stage of it does not run yet (`support`).

Needs the ``ag2`` extra (``pip install "waldiez[ag2]"``); nothing else in waldiez
imports this package unless a run asks for it.
"""

from .engine import START, Ag2Engine
from .support import NOT_YET, unsupported

__all__ = ["NOT_YET", "START", "Ag2Engine", "unsupported"]
