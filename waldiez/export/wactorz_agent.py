# SPDX-License-Identifier: Apache-2.0
"""``agent.py``: the flow as an agent of wactorz, one function (and its schedule, if any)."""

import keyword

from waldiez.flow import Flow
from waldiez.flow.model import JsonObject, McpTool
from waldiez.flow.schedules import CronSchedule

from .code import INDENT, Made, Raw, source

#: The wactorz the code is written for (as waldiez's own).
WACTORZ_VERSION = ">=0.8.3,<0.9"
#: What the folder's own code imports besides it.
IMPORTED = ("jsonschema>=4.23", "pydantic>=2.11")
#: What the function's own code says, or `agent.py` imports.
_TAKEN = {*keyword.kwlist, "wactorz", "run_on", "dict", "object", "str", "payload", "me"}


def function_name(flow: Flow) -> str:
    """The name of the agent's function."""
    name = flow.agent.name.replace("-", "_")
    if name[0].isdigit():  # no name in Python begins so
        return f"run_{name}"
    return f"{name}_" if name in _TAKEN else name


def target(flow: Flow) -> str:
    """What wactorz is to load, in ``agent.py``: the function, or the class that times it."""
    if flow.agent.schedule is None:
        return function_name(flow)
    name = "".join(part.capitalize() for part in flow.agent.name.split("-"))
    return f"Flow{name}Agent" if name[0].isdigit() else f"{name}Agent"


def wactorz_extras(flow: Flow) -> set[str]:
    """The wactorz extras the flow needs besides its models'."""
    found = {"mcp"} if any(isinstance(t, McpTool) for t in flow.tools.values()) else set[str]()
    if isinstance(flow.agent.schedule, CronSchedule):
        found.add("cron")
    return found


def agent_text(flow: Flow, about: str, start: str) -> str:
    """``agent.py``, started with ``start``."""
    agent = flow.agent
    name = function_name(flow)
    subscribes = agent.subscribes
    requires: dict[str, object] = (
        {} if agent.requires is None else agent.requires.model_dump(exclude_none=True)
    )
    named = {
        "name": agent.name,
        "subscribes": tuple(subscribes) if isinstance(subscribes, list) else subscribes,
        "publishes": agent.publishes,
        "description": flow.name if agent.description is None else agent.description,
        "input_schema": agent.input_schema,
        "output_schema": agent.output_schema,
        "requires": {**requires, "packages": _packages(flow)},
        "concurrency": None if agent.concurrency == 1 else agent.concurrency,
        "avatar": agent.avatar,
    }
    imported = "run_on" if agent.schedule is None else "OnSchedule, run_on"
    text = f'''"""{about}

Started from this folder:

    {start}
"""

import wactorz

from flow import FLOW
from workflow.deployed import {imported}


@{source(Made("wactorz.agent", (), named))}
async def {name}(payload: object, me: wactorz.FunctionAgent) -> dict[str, object]:
    """One run, on a message or a task: what it gives back is the answer."""
    return dict(await run_on(me, FLOW, payload))
'''
    if agent.schedule is None:
        return text
    given = JsonObject() if agent.schedule_input is None else agent.schedule_input
    attributes = {
        "AGENT_NAME": agent.name,
        "SPEC": Made("wactorz.spec_of", (Raw(name),)),
        "SCHEDULE": agent.schedule.model_dump(exclude_none=True),
        "INPUT": given,
    }
    lines = "".join(
        f"{INDENT}{key} = {source(value, 1, len(key) + 3)}\n" for key, value in attributes.items()
    )
    head = f'class {target(flow)}(OnSchedule):\n{INDENT}"""The agent, with a schedule too."""'
    return f"{text}\n\n{head}\n\n{lines}"


def _packages(flow: Flow) -> list[str]:
    """What a node the agent moves to installs for it."""
    own = [] if flow.agent.requires is None else list(flow.agent.requires.packages)
    extras = wactorz_extras(flow)
    wactorz = [f"wactorz[{','.join(sorted(extras))}]"] if extras != set() else list[str]()
    return list(dict.fromkeys([*IMPORTED, *wactorz, *own]))


__all__ = [
    "IMPORTED",
    "WACTORZ_VERSION",
    "agent_text",
    "function_name",
    "target",
    "wactorz_extras",
]
