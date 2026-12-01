# SPDX-License-Identifier: Apache-2.0
"""What a flow agent keeps of its runs, and how it names them.

A run's record is kept in the agent's state under `RUNS_KEY` while it is
unfinished, and under `RECORDS_KEY` once it has ended, to be replayed. A
record names the flow it ran by its `fingerprint`, so a run of another flow is
never resumed or replayed on this one. A person's question is named by its run
and journal step (`question_id`), the same before and after a restart.
"""

import hashlib
import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from pydantic import JsonValue

from .engine.debug import Stepper
from .flow import Flow
from .flow.model import JsonObject

if TYPE_CHECKING:
    import asyncio

#: The persisted key of a flow agent's unfinished runs: run id to its record.
RUNS_KEY = "waldiez_runs"
#: The persisted key of its finished runs' records, oldest first, to replay.
RECORDS_KEY = "waldiez_recorded"
#: What every question a run asks is named with, before its run and step.
_QUESTION_PREFIX = "waldiez-"


def fingerprint(flow: Flow) -> str:
    """What a run's record says it ran, so a run of another flow is never resumed on this one."""
    text = json.dumps(flow.to_json(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def question_id(run_id: str, step: int) -> str:
    """The id of the question run ``run_id`` asks at journal step ``step``."""
    return f"{_QUESTION_PREFIX}{run_id}-{step}"


def run_of(question_id: str) -> str | None:
    """The run that asked the question ``question_id``; None for one no run asked."""
    if not question_id.startswith(_QUESTION_PREFIX):
        return None
    run_id, _, step = question_id.removeprefix(_QUESTION_PREFIX).rpartition("-")
    return run_id if run_id != "" and step.isdigit() else None


def flow_input(payload: object) -> JsonObject:
    """A run's input from what arrived: a JSON object, or text as ``{"text": ...}``."""
    if isinstance(payload, dict):
        return cast("JsonObject", payload)
    return {"text": payload if isinstance(payload, str) else json.dumps(payload)}


def whole(value: JsonValue) -> int:
    """A kept count or seed: the number it is, 0 for anything else."""
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


@dataclass
class DebugRun:
    """A debug run going: its stepper (step, go, pause, breakpoints) and its task."""

    stepper: Stepper
    #: Whether it replays a recorded run rather than calling anyone.
    replaying: bool = False
    #: The run itself, set once it is started.
    task: "asyncio.Task[None]" = field(init=False)


__all__ = [
    "RECORDS_KEY",
    "RUNS_KEY",
    "DebugRun",
    "fingerprint",
    "flow_input",
    "question_id",
    "run_of",
    "whole",
]
