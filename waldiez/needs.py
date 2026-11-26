# SPDX-License-Identifier: Apache-2.0
"""Every variable a flow needs from where it runs: its models' keys and its tools'.

A runner checks them before a run (`unmet`), and a hosted runner asks the user
for exactly these, sending them with the run and never in the flow.
"""

from collections.abc import Mapping
from pathlib import Path

from wactorz import installed

from .flow.model import Flow
from .flow.needs import Need, model_needs, unmet
from .tools.load import EntryPoints
from .tools.needs import tool_needs
from .tools.servers import Server


def env_needs(
    flow: Flow,
    *,
    folder: Path | None = None,
    entry_points: EntryPoints = installed.entry_points,
    named: Mapping[str, Server] | None = None,
) -> list[Need]:
    """What ``flow`` needs set, models first; ``folder`` and the rest as for `resolve`.

    Raises `FlowError` when a tool's needs cannot be told (`tool_needs`).
    """
    tools = tool_needs(flow, folder=folder, entry_points=entry_points, named=named)
    return [*model_needs(flow), *tools]


__all__ = ["Need", "env_needs", "unmet"]
