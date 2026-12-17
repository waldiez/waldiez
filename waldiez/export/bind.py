# SPDX-License-Identifier: Apache-2.0
"""The export path: a flow bound to a `FlowAgent` subclass, for an agent folder to register."""

import os
from pathlib import Path
from typing import cast

from waldiez._version import __version__
from waldiez.agent import FlowAgent
from waldiez.agent.binding import binding
from waldiez.engine.engines import WITH_EXTRA, engine_of
from waldiez.flow import Flow, load
from waldiez.flow.loader import Source
from waldiez.flow.model import JsonObject, McpTool
from waldiez.flow.schedules import CronSchedule


def build(
    source: Source | Flow, *, folder: str | os.PathLike[str] | None = None
) -> type[FlowAgent]:
    """A flow agent class with ``source`` bound to it: the export path.

    ``source`` is a loaded `Flow`, or anything `waldiez.load` reads (loaded for
    export). ``folder`` is where its module tools are imported from; by
    default, the folder of a ``source`` given as a file path. An exported
    folder's module subclasses it as ``Agent``, which wactorz registers as
    ``WACTORZ_AGENTS=<module>:Agent`` (`waldiez.export.folder`); a script can
    pass it to ``wactorz.run``. Its requirements name this waldiez (`requirement`),
    so a node it moves to installs it.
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
        "REQUIRES": _with_waldiez(bound.requires, requirement(flow)),
        "__doc__": f"The waldiez flow {flow.name!r} as a wactorz agent.",
    }
    return cast("type[FlowAgent]", type(_class_name(bound.name), (FlowAgent,), attributes))


def requirement(flow: Flow) -> str:
    """This waldiez, as an agent running ``flow`` requires it.

    With the extras the flow needs: its engine's (``ag2``, ``langgraph``), ``cron``
    for a cron schedule, ``mcp`` for MCP tools.
    """
    needed = {
        **{engine: engine_of(flow) == engine for engine in WITH_EXTRA},
        "cron": isinstance(flow.agent.schedule, CronSchedule),
        "mcp": any(isinstance(t, McpTool) for t in flow.tools.values()),
    }
    extras = ",".join(extra for extra, needs in needed.items() if needs)
    return f"waldiez{'' if extras == '' else f'[{extras}]'}=={__version__}"


def _with_waldiez(requires: JsonObject, waldiez: str) -> JsonObject:
    """``requires`` with ``waldiez`` first among its packages."""
    packages = requires.get("packages", [])
    listed = packages if isinstance(packages, list) else []
    return {**requires, "packages": [waldiez, *listed]}


def _folder_of(source: Source | Flow) -> Path | None:
    """The folder of a flow given as a file path; None for one given as data or text."""
    if isinstance(source, os.PathLike):
        return Path(source).parent
    if isinstance(source, str) and source.lstrip()[:1] not in {"{", "["}:
        return Path(source).parent
    return None


def _class_name(agent_name: str) -> str:
    return "".join(part.capitalize() for part in agent_name.split("-")) + "Flow"


__all__ = ["build", "requirement"]
