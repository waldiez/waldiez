# SPDX-License-Identifier: Apache-2.0
"""How the next speaker is picked (a ``choose`` target): what is asked, and how a pick is read.

The words of a pick, shared by every engine, so a model or a person picking is
asked the same on each: a model is told the candidates by id, with what it reads
of each, and replies with one; a person is shown them by name. A pick is only
read here: the engine checks that it is one of the candidates.
"""

from waldiez.engine.history import Labels
from waldiez.engine.runtime import ChooseRequest, Entry
from waldiez.flow.model import HumanParticipant
from waldiez.flow.templates import as_text, render

from .ports import Question

#: What a person who picks is asked, when the choice says nothing of its own.
WHO_NEXT = "Who speaks next?"
#: What a model that picks is told before the candidates, one a line (`candidates`).
PICK_CANDIDATES = "You pick who speaks next in this conversation. The candidates:\n"
#: What a model that picks is told after the candidates.
PICK_ONE = "\n\nReply with the id of one candidate and nothing else."


def candidates(request: ChooseRequest, labels: Labels, *, by_name: bool = False) -> str:
    """One line per candidate, by its id (or its name, for a person): its description."""
    lines = [
        f"- {labels.participants[pid] if by_name else pid}: {request.descriptions[pid]}"
        for pid in request.among
    ]
    return "\n".join(lines)


def pick_system(prompts: list[str], request: ChooseRequest, labels: Labels) -> str:
    """A model's system prompt for a pick.

    ``prompts`` and the choice's own, rendered, then the candidates.
    """
    own: list[str] = [] if request.prompt is None else [request.prompt]
    instructions = [as_text(render(p, request.names)) for p in [*prompts, *own]]
    listed = f"{PICK_CANDIDATES}{candidates(request, labels)}{PICK_ONE}"
    return "".join(f"{text}\n\n" for text in instructions) + listed


def picked(text: str, among: tuple[str, ...]) -> str:
    """The candidate a model named: its whole reply, else the first id it mentions."""
    reply = text.strip().strip("`'\".").strip()
    if reply in among:
        return reply
    words = {w.strip("`'\".,:;()") for w in reply.split()}
    for pid in among:
        if pid in words:
            return pid
    return reply


def said_last(history: tuple[Entry, ...], labels: Labels) -> str:
    """The last message, as a person reads it: who said it, then what."""
    if history == ():
        return ""
    entry = history[-1]
    return entry.text if entry.kind == "start" else f"{labels.speaker(entry)}: {entry.text}"


def person_question(
    part: HumanParticipant, request: ChooseRequest, labels: Labels
) -> tuple[Question, dict[str, str]]:
    """What a person who picks is asked; and each candidate's id, by the name they answer."""
    ids = {labels.participants[pid]: pid for pid in request.among}
    asked = WHO_NEXT if request.prompt is None else as_text(render(request.prompt, request.names))
    text = f"{asked}\n\n{candidates(request, labels, by_name=True)}"
    question = Question(text, tuple(ids), said_last(request.history, labels), part.timeout_s)
    return question, ids


__all__ = [
    "PICK_CANDIDATES",
    "PICK_ONE",
    "WHO_NEXT",
    "candidates",
    "person_question",
    "pick_system",
    "picked",
    "said_last",
]
