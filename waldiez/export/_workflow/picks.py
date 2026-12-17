# SPDX-License-Identifier: Apache-2.0
"""How the next speaker is picked: what a model or a person is asked, and how it is read."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from ag2 import Agent
from ag2.config import ModelConfig

from .graph import Pick
from .parts import Participant, Person, Speaker, Step, TurnFailedError
from .templates import Names, as_text, render


@dataclass(frozen=True)
class Question:
    """What a person is asked: in words, or to pick one of ``options``."""

    text: str
    options: tuple[str, ...]
    #: The message it answers.
    context: str
    timeout_s: float | None = None


#: Asks a person; raises ``TimeoutError`` when the question's ``timeout_s`` runs out.
Ask = Callable[[Question], Awaitable[str]]


async def answer(ask: Ask, who: Person, question: Question) -> str:
    """What ``who`` answered; one who does not in time fails the turn."""
    try:
        return (await ask(question)).strip()
    except TimeoutError:
        raise TurnFailedError.no_answer(who.name, who.timeout_s) from None


@dataclass(frozen=True)
class Picking:
    """A pick to be made, in a conversation as it stands."""

    pick: Pick
    by: Participant | ModelConfig
    #: The conversation's participants.
    participants: dict[str, Participant]
    names: Names
    #: The whole conversation as text, and its last message.
    transcript: str
    last: str


async def picked(
    picking: Picking, ask: Ask, call: Callable[[Step, Names], Awaitable[object]]
) -> str:
    """Who was picked: an id, which may be none of the candidates'."""
    by, names = picking.by, picking.names
    if isinstance(by, Step):
        return str(await call(by, names)).strip()
    prompt = picking.pick.prompt
    asked = None if prompt is None else as_text(render(prompt, names))
    if isinstance(by, Person):
        ids = {picking.participants[pid].name: pid for pid in picking.pick.among}
        text = (
            f"{'Who speaks next?' if asked is None else asked}\n\n{_listed(picking, by_name=True)}"
        )
        question = Question(text, tuple(ids), picking.last, by.timeout_s)
        name = await answer(ask, by, question)
        return ids.get(name, name)
    own = (
        [as_text(render(p, names)) for p in by.agent.system_prompt]
        if isinstance(by, Speaker)
        else []
    )
    said = [
        *own,
        *([] if asked is None else [asked]),
        f"You pick who speaks next in this conversation. The candidates:\n{_listed(picking)}",
        "Reply with the id of one candidate and nothing else.",
    ]
    config = by.agent.config if isinstance(by, Speaker) else by
    reply = await Agent("picker", "\n\n".join(said), config=config).ask(picking.transcript)
    return _read("" if reply.body is None else reply.body, picking.pick.among)


def _listed(picking: Picking, *, by_name: bool = False) -> str:
    """One line per candidate: their id (or name, for a person), and what they do."""
    lines: list[str] = []
    for pid in picking.pick.among:
        part = picking.participants[pid]
        about = "" if part.description is None else part.description
        lines.append(f"- {part.name if by_name else pid}: {about}")
    return "\n".join(lines)


def _read(text: str, among: list[str]) -> str:
    """The candidate a model named: its whole reply, else the first it mentions."""
    reply = text.strip().strip("`'\".").strip()
    words = {w.strip("`'\".,:;()") for w in reply.split()}
    return next((pid for pid in among if pid == reply or pid in words), reply)


__all__ = ["Ask", "Picking", "Question", "answer", "picked"]
