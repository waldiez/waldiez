# SPDX-License-Identifier: Apache-2.0
"""The export path: a flow bound to a `FlowAgent` subclass, for an agent folder to register."""

import os
from pathlib import Path
from typing import cast

from .agent import FlowAgent
from .agent.binding import binding
from .flow import Flow, load
from .flow.loader import Source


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


def _class_name(agent_name: str) -> str:
    return "".join(part.capitalize() for part in agent_name.split("-")) + "Flow"


__all__ = ["build"]
