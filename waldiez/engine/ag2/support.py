# SPDX-License-Identifier: Apache-2.0
"""What the AG2 engine does not run yet, found before a run rather than in it.

The AG2 engine comes in stages (decisions.md → The AG2 engine). This one runs
one conversation of `llm` and `human` participants under the routing AG2's graph
holds (`waldiez.engine.ag2.graph`). The rest is listed here, where it is, so a
flow that needs it is refused before it runs, as the native engine refuses what
it does not make (`waldiez.engine.native.unsupported`).
"""

from waldiez.flow.errors import Problem
from waldiez.flow.model import Agent as FlowAgentSettings
from waldiez.flow.model import (
    AllAny,
    Choose,
    Condition,
    Conversation,
    Flow,
    HumanParticipant,
    LlmParticipant,
    Not,
    Participant,
    ToConversation,
    ToolCalled,
)

#: Said of each thing this stage of the engine does not run.
NOT_YET = "the AG2 engine does not run {} yet"


def unsupported(flow: Flow) -> list[Problem]:
    """What in ``flow`` the AG2 engine cannot run yet, where it is."""
    problems = _agent_problems(flow.agent)
    for pid, part in flow.participants.items():
        problems += _participant_problems(f"/participants/{pid}", part)
    for cid, conv in flow.conversations.items():
        problems += _conversation_problems(f"/conversations/{cid}", conv)
    return problems


def _participant_problems(at: str, part: Participant) -> list[Problem]:
    if not isinstance(part, LlmParticipant | HumanParticipant):
        return [_problem(at, f"{part.kind} participants")]
    problems: list[Problem] = []
    if part.handoffs is not None:
        problems.append(_problem(f"{at}/handoffs", "handoffs and finish"))
    if part.writes is not None:
        problems.append(_problem(f"{at}/writes", "a turn written into the context"))
    if isinstance(part, LlmParticipant):
        if part.tools != []:
            problems.append(_problem(f"{at}/tools", "tools"))
        if part.response_schema is not None:
            problems.append(_problem(f"{at}/response_schema", "structured replies"))
    return problems


def _conversation_problems(at: str, conv: Conversation) -> list[Problem]:
    problems: list[Problem] = []
    if conv.timeout_s is not None:
        problems.append(_problem(f"{at}/timeout_s", "a conversation's timeout"))
    if conv.result.source == "summary":
        problems.append(_problem(f"{at}/result", "a summary result"))
    for where, tgt in conv.targets():
        if isinstance(tgt, Choose):
            problems.append(_problem(f"{at}/{where}", "choosing the next speaker"))
        elif isinstance(tgt, ToConversation):
            problems.append(_problem(f"{at}/{where}", "sub-conversations"))
    for i, tr in enumerate(conv.routing.transitions):
        if tr.set is not None:
            problems.append(_problem(f"{at}/routing/transitions/{i}/set", "context set"))
        if _calls_tools(tr.when):
            where = f"{at}/routing/transitions/{i}/when"
            problems.append(_problem(where, "routing on a tool call"))
    return problems


def _agent_problems(agent: FlowAgentSettings) -> list[Problem]:
    problems: list[Problem] = []
    if agent.then != []:
        problems.append(_problem("/agent/then", "a sequence of conversations"))
    if agent.max_run_turns is not None:
        problems.append(_problem("/agent/max_run_turns", "a run's turn cap"))
    return problems


def _calls_tools(cond: Condition) -> bool:
    if isinstance(cond, AllAny):
        return any(_calls_tools(c) for c in cond.of)
    if isinstance(cond, Not):
        return _calls_tools(cond.condition)
    return isinstance(cond, ToolCalled)


def _problem(at: str, what: str) -> Problem:
    return Problem(at, NOT_YET.format(what))


__all__ = ["NOT_YET", "unsupported"]
