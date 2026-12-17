# SPDX-License-Identifier: Apache-2.0
"""The AG2 engine: a flow's conversations run by AG2's own orchestration.

A flow written for it (``"engine": "ag2"``), or run with ``--engine ag2``, has
its conversation passed turn to turn by an ``ag2.network`` workflow in memory,
the routing as AG2's ``TransitionGraph`` (`graph`), its participants AG2 agents
whose models are wactorz's (`models`). The run says what the native engine says
(`waldiez.engine.events`), and takes the same route; what each turn is shown is
AG2's own. `Ag2Engine` runs it (`engine`): all a flow may hold, but debug
stepping, resume and replay, which a host refuses before the run.

Needs the ``ag2`` extra (``pip install "waldiez[ag2]"``); nothing else in waldiez
imports this package unless a run asks for it.
"""

from .engine import START, Ag2Engine

__all__ = ["START", "Ag2Engine"]
