# SPDX-License-Identifier: Apache-2.0
"""The history rule: how a conversation's transcript reads to a participant.

Every runtime that sends a transcript to a model follows it, so a flow's
participants see the same conversation whichever engine runs it. A
participant's own turns are its own messages, and everyone else is quoted,
named. A line of theirs that begins as another speaker's would (``name:``) is
marked as quoted (`apart`), so nobody can put words in another's mouth.
"""

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from waldiez.flow.model import Flow

from .runtime import Entry

#: A chat message as wactorz providers take it.
Message = dict[str, str]
Role = Literal["user", "assistant"]

#: What stands for an empty reply when it is sent back to the model.
NO_REPLY = "(no reply)"
#: Appended when the transcript ends on the speaker's own turn, since a
#: completion is asked of the model after a user message.
YOUR_TURN = "(Your turn.)"


#: Before a line that reads as another speaker's.
QUOTED = "> "


@lru_cache(maxsize=256)
def _opening(names: frozenset[str]) -> re.Pattern[str]:
    any_name = "|".join(re.escape(name) for name in sorted(names))
    return re.compile(rf"^(?=[^\w\n]*(?:{any_name})[^\w\n]*:)", re.IGNORECASE | re.MULTILINE)


def apart(text: str, names: Collection[str]) -> str:
    """``text``, each line of it that begins as one of ``names`` speaking marked as quoted."""
    known = frozenset(name for name in names if name.strip() != "")
    return text if len(known) == 0 or ":" not in text else _opening(known).sub(QUOTED, text)


@dataclass(frozen=True)
class Labels:
    """How a transcript names who said what: participants and conversations apart."""

    participants: Mapping[str, str]
    conversations: Mapping[str, str]

    @classmethod
    def of(cls, flow: Flow) -> "Labels":
        """Each participant's ``name``, and each conversation's (its id when unnamed)."""
        return cls(
            participants={pid: p.name for pid, p in flow.participants.items()},
            conversations={
                cid: cid if c.name is None else c.name for cid, c in flow.conversations.items()
            },
        )

    def speaker(self, entry: Entry) -> str:
        """Who an entry is from: a participant for a turn, a conversation for a result."""
        names = self.conversations if entry.kind == "result" else self.participants
        return names.get(entry.speaker, entry.speaker)

    def quoted(self, entry: Entry, text: str) -> str:
        """An entry's ``text`` as others read it: under its speaker's name, and no one else's."""
        own = "" if entry.kind == "start" else self.speaker(entry)
        said = apart(text, {*self.participants.values(), *self.conversations.values()} - {own})
        return said if entry.kind == "start" else f"{own}: {said}"


def project(history: tuple[Entry, ...], me: str, labels: Labels) -> list[Message]:
    """The transcript as participant ``me`` sees it.

    Its own turns are ``assistant``; everything else (the opening message,
    other participants, a sub-conversation's result) is ``user``, prefixed with
    who said it. An entry with no words (a turn that only handed off or
    finished) is `NO_REPLY`, since providers refuse an empty message.
    Consecutive messages of one role are merged, and a transcript ending on
    ``me``'s own turn gets a closing user message, so it always alternates and
    ends on the user.
    """
    messages: list[Message] = []
    for entry in history:
        role: Role = "assistant" if entry.kind == "turn" and entry.speaker == me else "user"
        said = entry.text if entry.text.strip() != "" else NO_REPLY
        text = said if role == "assistant" else labels.quoted(entry, said)
        if messages != [] and messages[-1]["role"] == role:
            messages[-1]["content"] += f"\n\n{text}"
        else:
            messages.append({"role": role, "content": text})
    if messages == [] or messages[-1]["role"] == "assistant":
        messages.append({"role": "user", "content": YOUR_TURN})
    return messages


def transcript(history: tuple[Entry, ...], labels: Labels) -> str:
    """The whole conversation as one text, as an observer reads it."""
    return "\n\n".join(labels.quoted(entry, entry.text) for entry in history)


__all__ = [
    "NO_REPLY",
    "YOUR_TURN",
    "Labels",
    "Message",
    "Role",
    "apart",
    "project",
    "transcript",
]
