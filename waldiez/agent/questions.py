# SPDX-License-Identifier: Apache-2.0
"""The questions a flow agent's runs ask a person, through wactorz's question book.

A question is named by its run and journal step (`question_id`), the same before
and after a restart, so a resumed run finds the one it asked.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from waldiez.engine.journal import Journal
from waldiez.engine.native import Question

#: What every question a run asks is named with, before its run and step.
_QUESTION_PREFIX = "waldiez-"


def question_id(run_id: str, step: int) -> str:
    """The id of the question run ``run_id`` asks at journal step ``step``."""
    return f"{_QUESTION_PREFIX}{run_id}-{step}"


def run_of(question_id: str) -> str | None:
    """The run that asked the question ``question_id``; None for one no run asked."""
    if not question_id.startswith(_QUESTION_PREFIX):
        return None
    run_id, _, step = question_id.removeprefix(_QUESTION_PREFIX).rpartition("-")
    return run_id if run_id != "" and step.isdigit() else None


class Asks(Protocol):
    """Who asks a person a run's questions: the flow agent, as wactorz's actor asks."""

    async def ask_operator(  # noqa: PLR0913  # wactorz's own signature, the part a run uses
        self,
        text: str,
        *,
        options: Sequence[str] = (),
        timeout: float | None = None,  # noqa: ASYNC109  # wactorz's own parameter
        context: str = "",
        id: str | None = None,  # noqa: A002  # wactorz's name for it
        free_text: bool = False,
    ) -> str:
        """The option picked, or the words typed."""
        ...


@dataclass
class RunOperator:
    """Asks the person a run's questions, each once, whatever restarts come between.

    Each is named by the run and the step it is asked at (`question_id`). A
    resumed run replays to the same step and asks the same question, so wactorz
    finds it in the agent's question book and returns its answer, or waits for
    it, rather than asking it again.
    """

    agent: Asks
    run_id: str
    journal: Journal

    async def ask(self, question: Question, /) -> str:
        """Ask ``question`` as this run's, at its journal's step."""
        return await self.agent.ask_operator(
            question.text,
            options=question.options,
            timeout=question.timeout_s,
            context=question.context,
            id=question_id(self.run_id, self.journal.step),
            free_text=question.words,
        )


__all__ = ["Asks", "RunOperator", "question_id", "run_of"]
