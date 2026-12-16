# SPDX-License-Identifier: Apache-2.0
"""What the AG2 engine does not run yet, found before a run rather than in it.

The AG2 engine comes in stages (decisions.md → The AG2 engine). This one runs
the flow's sequence of conversations of `llm`, `human` and `function`
participants under the routing AG2's graph holds (`waldiez.engine.ag2.graph`),
sub-conversations and picks too, with their handoffs, tools, structured replies,
context, deadlines and results. The rest is listed here, where it is, so a flow that
needs it is refused before it runs, as the native engine refuses what it does
not make (`waldiez.engine.native.unsupported`).
"""

from waldiez.flow.errors import Problem
from waldiez.flow.model import (
    AgentParticipant,
    Flow,
    Participant,
)

#: Said of each thing this stage of the engine does not run.
NOT_YET = "the AG2 engine does not run {} yet"


def unsupported(flow: Flow) -> list[Problem]:
    """What in ``flow`` the AG2 engine cannot run yet, where it is."""
    problems: list[Problem] = []
    for pid, part in flow.participants.items():
        problems += _participant_problems(f"/participants/{pid}", part)
    return problems


def _participant_problems(at: str, part: Participant) -> list[Problem]:
    if isinstance(part, AgentParticipant):
        return [_problem(at, "agent participants")]
    return []


def _problem(at: str, what: str) -> Problem:
    return Problem(at, NOT_YET.format(what))


__all__ = ["NOT_YET", "unsupported"]
