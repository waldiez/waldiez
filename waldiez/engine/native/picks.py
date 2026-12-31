# SPDX-License-Identifier: Apache-2.0
"""How the next speaker is picked (a ``choose`` target): what is asked, and how a pick is read.

The words of a pick, shared by every engine, so a model or a person picking is
asked the same on each: a model is told the candidates by id, with what it reads
of each, and replies with one; a person is shown them by name. A pick is only
read here: the engine checks that it is one of the candidates, a model's asked again first.
"""

import re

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
#: What it is told when its reply is not one: its reply, and the ids.
PICK_AGAIN = (
    "\n\nYou replied {!r}, which does not say which one candidate you pick. Reply with one of"
    " these ids and nothing else: {}."
)
#: How much of such a reply it is shown.
MOST_SHOWN = 200
#: What a model may write around an id: quotes, markdown, punctuation.
_MARKS = " \n\t`'\"*_.,:;!?()[]{}<>#-"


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


def picked(text: str, among: tuple[str, ...], labels: Labels) -> str:
    """The candidate a model named, by id or by name: its whole reply, or the only one in it.

    Several named is no pick: which is meant cannot be told from their order.
    """
    reply = text.strip()
    if reply in among:
        return reply
    reply = reply.strip(_MARKS)
    names = {pid: {pid, labels.participants[pid]} for pid in among}
    whole = [p for p in among if reply.casefold() in {name.casefold() for name in names[p]}]
    if len(whole) == 1:
        return whole[0]
    said = [p for p in among if any(_mentions(reply, name) for name in names[p])]
    return said[0] if len(said) == 1 else reply


def _mentions(reply: str, name: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", reply, re.IGNORECASE) is not None


def pick_again(reply: str, among: tuple[str, ...]) -> str:
    """What a model whose ``reply`` names no one candidate is told, after what it was asked."""
    return PICK_AGAIN.format(reply[:MOST_SHOWN], ", ".join(among))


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
    "PICK_AGAIN",
    "PICK_CANDIDATES",
    "PICK_ONE",
    "WHO_NEXT",
    "candidates",
    "person_question",
    "pick_again",
    "pick_system",
    "picked",
    "said_last",
]
