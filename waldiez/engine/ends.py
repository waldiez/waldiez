# SPDX-License-Identifier: Apache-2.0
"""How a conversation can end: each end the routing core can report, written once."""

from waldiez.flow.model import Outcome, Terminate
from waldiez.flow.templates import TooMuchTextError


class EndedError(Exception):
    """A conversation's end, raised from deep in routing to the loop that runs it.

    Each way a conversation can end has its constructor here, so every reason
    a run can report is written once.
    """

    def __init__(self, reason: str, outcome: Outcome = "success") -> None:
        """Carry the end's ``reason`` and ``outcome``."""
        super().__init__(reason)
        self.reason: str = reason
        self.outcome: Outcome = outcome

    @classmethod
    def max_turns(cls, outcome: Outcome = "success") -> "EndedError":
        """The turn cap was reached."""
        return cls("max_turns", outcome)

    @classmethod
    def run_cap(cls) -> "EndedError":
        """The run took ``agent.max_run_turns`` turns, in all its conversations."""
        return cls("max_run_turns", "failure")

    @classmethod
    def timeout(cls) -> "EndedError":
        """``timeout_s`` ran out."""
        return cls("timeout")

    @classmethod
    def summary_timeout(cls) -> "EndedError":
        """Writing the summary result took longer than ``timeout_s``."""
        return cls("the summary took longer than timeout_s", "failure")

    @classmethod
    def no_route(cls) -> "EndedError":
        """Nothing in the routing said who speaks next."""
        return cls("no_route")

    @classmethod
    def finished(cls) -> "EndedError":
        """The speaker called its finish tool."""
        return cls("finish")

    @classmethod
    def terminated(cls, tgt: Terminate) -> "EndedError":
        """A ``terminate`` target was reached."""
        return cls("terminate" if tgt.reason is None else tgt.reason, tgt.outcome)

    @classmethod
    def handoff_not_offered(cls, speaker: str, to: str) -> "EndedError":
        """A runtime reported a handoff the speaker was not offered here."""
        return cls(f"{speaker} handed off to {to!r}, which is not offered here", "failure")

    @classmethod
    def may_not_finish(cls, speaker: str) -> "EndedError":
        """A runtime reported a finish the speaker may not make."""
        return cls(f"{speaker} finished, which it may not", "failure")

    @classmethod
    def bad_pick(cls, picked: str, among: list[str]) -> "EndedError":
        """A choice named someone who was not a candidate."""
        return cls(f"the choice picked {picked!r}, not one of {among}", "failure")

    @classmethod
    def too_much_text(cls, problem: TooMuchTextError) -> "EndedError":
        """A template made more text than a run may hold."""
        return cls(str(problem), "failure")

    @classmethod
    def sub_failed(cls, conversation: str, reason: str) -> "EndedError":
        """A sub-conversation failed, so its caller does."""
        return cls(f"{conversation}: {reason}", "failure")


__all__ = ["EndedError"]
