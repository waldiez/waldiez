# SPDX-License-Identifier: Apache-2.0
"""The history rule: how a conversation's transcript reads to a participant.

Every runtime that sends a transcript to a model follows it, so a flow's
participants see the same conversation whichever engine runs it. A
participant's own turns are its own messages, and everyone else is quoted,
named.
"""

from collections.abc import Mapping
from dataclasses import dataclass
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
        if entry.kind == "start" or role == "assistant":
            text = said
        else:
            text = f"{labels.speaker(entry)}: {said}"
        if messages != [] and messages[-1]["role"] == role:
            messages[-1]["content"] += f"\n\n{text}"
        else:
            messages.append({"role": role, "content": text})
    if messages == [] or messages[-1]["role"] == "assistant":
        messages.append({"role": "user", "content": YOUR_TURN})
    return messages


def transcript(history: tuple[Entry, ...], labels: Labels) -> str:
    """The whole conversation as one text, as an observer reads it."""
    lines = [e.text if e.kind == "start" else f"{labels.speaker(e)}: {e.text}" for e in history]
    return "\n\n".join(lines)


__all__ = ["NO_REPLY", "YOUR_TURN", "Labels", "Message", "Role", "project", "transcript"]
