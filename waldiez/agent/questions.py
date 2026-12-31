# SPDX-License-Identifier: Apache-2.0
"""The questions a flow agent's runs ask a person, through wactorz's question book.

A question is named by its run and journal step (`question_id`), the same before
and after a restart, so a resumed run finds the one it asked. One its run left
open (the person timed out, the run failed, was stopped or dropped) is closed
(`close_questions`), so nobody answers a run that will never read it.
"""

import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from wactorz.core.questions import Question as AskedQuestion
from wactorz.monitoring.log_redaction import redact

from waldiez.engine.native import Question

logger = logging.getLogger(__name__)

#: What every question a run asks is named with, before its run and step.
_QUESTION_PREFIX = "waldiez-"


def question_id(run_id: str, step: int) -> str:
    """The id of the question run ``run_id`` asks at ``step`` (its journal's, if it has one)."""
    return f"{_QUESTION_PREFIX}{run_id}-{step}"


def run_of(question_id: str) -> str | None:
    """The run that asked the question ``question_id``; None for one no run asked."""
    if not question_id.startswith(_QUESTION_PREFIX):
        return None
    run_id, _, step = question_id.removeprefix(_QUESTION_PREFIX).rpartition("-")
    return run_id if run_id != "" and step.isdigit() else None


class Asks(Protocol):
    """Who asks a person a run's questions: the flow agent, as wactorz's actor asks."""

    name: str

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

    def questions(self) -> Mapping[str, AskedQuestion]:
        """Every question in the agent's book, by id."""
        ...

    async def close_question(self, question_id: str, reason: str) -> bool:
        """Close a question nobody waits on, saying ``reason`` where it was shown."""
        ...


@dataclass
class RunOperator:
    """Asks the person a run's questions, each once, whatever restarts come between.

    Each is named by the run and the step it is asked at (`question_id`). A
    resumed run replays to the same step and asks the same question, so wactorz
    finds it in the agent's question book and returns its answer, or waits for
    it, rather than asking it again. A run with no journal (AG2's, never
    resumed) counts its questions instead.
    """

    agent: Asks
    run_id: str
    #: The step a question is asked at: a number of its own in the run.
    step: Callable[[], int]

    async def ask(self, question: Question, /) -> str:
        """Ask ``question`` as this run's, at the step it has come to.

        It goes over the broker, so what looks like a secret in it is replaced, as in the
        run's events: the person sees that something was there.
        """
        named = question_id(self.run_id, self.step())
        return await self.agent.ask_operator(
            redact(question.text),
            options=question.options,
            timeout=self._left(named, question.timeout_s),
            context=redact(question.context),
            id=named,
            free_text=question.words,
        )

    def _left(self, named: str, timeout_s: float | None) -> float | None:
        """How long the question may still wait: a restart does not start its time over."""
        asked = self.agent.questions().get(named)
        if timeout_s is None or asked is None or not asked.open or asked.asked_at <= 0:
            return timeout_s  # one answered meanwhile is answered at once, however late
        return min(timeout_s, max(0.0, asked.asked_at + timeout_s - time.time()))


async def close_questions(agent: Asks, over: Callable[[str], bool], reason: str) -> None:
    """Close the open questions of every run that is ``over``, each shown with ``reason``.

    A close that fails is logged: the run it is of has ended all the same.
    """
    for question in list(agent.questions().values()):
        run_id = run_of(question.id)
        if not question.open or run_id is None or not over(run_id):
            continue
        try:
            _ = await agent.close_question(question.id, reason)
        except Exception:
            logger.exception("[%s] could not close question %s", agent.name, question.id)


__all__ = ["Asks", "RunOperator", "close_questions", "question_id", "run_of"]
