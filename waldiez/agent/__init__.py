# SPDX-License-Identifier: Apache-2.0
"""A flow as a wactorz agent: the flow agent, the flow runner, and what they keep.

- `flow_agent`: `FlowAgent` (both ways of deploying a flow) and `FlowRunner`
  (the data path, a ``wactorz.agents`` entry point).
- `binding`: what wactorz is told of a flow (the agent's spec, its events
  topic) and what a spawn may not ask of it; run events redacted for the broker.
- `run`: one run, from its record to its end.
- `runs`: what an agent keeps of its runs.
- `debug`: its debug runs going, and the limits on them.
- `timer`: the runs its flow's schedule starts.
- `detached`: its runs going that nothing waits on, and stopping one.
- `questions`: the questions its runs ask a person, and how they are named.
- `errors`: why an agent refuses to be made, or to run.

Each imports only those listed below it, and the package is used from outside
by the names here.
"""

from .binding import Binding, events_topic, redacted, topic_refusals
from .debug import DebugRun, DebugRuns
from .detached import DetachedRuns
from .errors import (
    AskSelfError,
    BusyError,
    DebugLimitError,
    FlowOptionError,
    HearsItselfError,
    InvalidInputError,
    NoModelError,
    NoSteppingError,
    NoWordsError,
    RecordingError,
    RunBudgetError,
    StartingError,
)
from .flow_agent import FlowAgent, run_flow
from .questions import question_id, run_of
from .runner import FlowRunner
from .runs import RECORDS_KEY, RUNS_KEY, fingerprint, flow_input, message_input

__all__ = [
    "RECORDS_KEY",
    "RUNS_KEY",
    "AskSelfError",
    "Binding",
    "BusyError",
    "DebugLimitError",
    "DebugRun",
    "DebugRuns",
    "DetachedRuns",
    "FlowAgent",
    "FlowOptionError",
    "FlowRunner",
    "HearsItselfError",
    "InvalidInputError",
    "NoModelError",
    "NoSteppingError",
    "NoWordsError",
    "RecordingError",
    "RunBudgetError",
    "StartingError",
    "events_topic",
    "fingerprint",
    "flow_input",
    "message_input",
    "question_id",
    "redacted",
    "run_flow",
    "run_of",
    "topic_refusals",
]
