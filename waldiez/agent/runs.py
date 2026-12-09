# SPDX-License-Identifier: Apache-2.0
"""What a flow agent keeps of its runs, and how it names them.

A run's record is kept in the agent's state (`RunBook`) under `RUNS_KEY` while
it is unfinished, and under `RECORDS_KEY` once it has ended, to be replayed. A
record names the flow it ran by its `fingerprint`, so a run of another flow is
never resumed or replayed on this one. A person's question is named by its run
and journal step (`question_id`), the same before and after a restart.
"""

import hashlib
import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol, cast

from pydantic import JsonValue

from waldiez.engine.journal import Journal
from waldiez.engine.native import Question
from waldiez.flow import Flow
from waldiez.flow.model import JsonObject

#: The persisted key of a flow agent's unfinished runs: run id to its record.
RUNS_KEY = "waldiez_runs"
#: The persisted key of its finished runs' records, oldest first, to replay.
RECORDS_KEY = "waldiez_recorded"
#: What every question a run asks is named with, before its run and step.
_QUESTION_PREFIX = "waldiez-"


def fingerprint(flow: Flow) -> str:
    """What a run's record says it ran, so a run of another flow is never resumed on this one."""
    text = json.dumps(flow.to_json(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def question_id(run_id: str, step: int) -> str:
    """The id of the question run ``run_id`` asks at journal step ``step``."""
    return f"{_QUESTION_PREFIX}{run_id}-{step}"


def run_of(question_id: str) -> str | None:
    """The run that asked the question ``question_id``; None for one no run asked."""
    if not question_id.startswith(_QUESTION_PREFIX):
        return None
    run_id, _, step = question_id.removeprefix(_QUESTION_PREFIX).rpartition("-")
    return run_id if run_id != "" and step.isdigit() else None


def flow_input(payload: object) -> JsonObject:
    """A run's input from what arrived: a JSON object, or text as ``{"text": ...}``."""
    if isinstance(payload, dict):
        return cast("JsonObject", payload)
    return {"text": payload if isinstance(payload, str) else json.dumps(payload)}


def whole(value: JsonValue) -> int:
    """A kept count or seed: the number it is, 0 for anything else."""
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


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


@dataclass
class RunBook:
    """A flow agent's runs as its state keeps them: unfinished to resume, finished to replay.

    It reads and writes through the agent's own ``recall`` and ``persist``, so
    the records go wherever the agent's state goes. Anything under its keys
    that is not a record is skipped.
    """

    recall: Callable[[str, object], object]
    persist: Callable[[str, object], None]

    def runs(self) -> dict[str, JsonObject]:
        """The unfinished runs, by run id."""
        kept = self.recall(RUNS_KEY, {})
        if not isinstance(kept, dict):
            return {}
        book = cast("dict[str, object]", kept)
        return {k: cast("JsonObject", v) for k, v in book.items() if isinstance(v, dict)}

    def keep(self, run_id: str, record: JsonObject) -> None:
        """Keep (or update) the unfinished run ``run_id``."""
        # All runs under one key: wactorz cannot delete a key, so a key per run
        # would outlive every run. What is rewritten is the unfinished runs: at
        # most ``concurrency`` that wactorz feeds, and as many started from
        # outside (`FlowAgent.start_run` refuses more).
        self.persist(RUNS_KEY, {**self.runs(), run_id: dict(record)})

    def forget(self, run_id: str) -> None:
        """Keep run ``run_id`` no longer: it has ended, or cannot be resumed."""
        runs = self.runs()
        _ = runs.pop(run_id, None)
        self.persist(RUNS_KEY, runs)

    def recorded(self) -> list[JsonObject]:
        """The finished runs' records kept to replay, oldest first."""
        kept = self.recall(RECORDS_KEY, [])
        if not isinstance(kept, list):
            return []
        return [cast("JsonObject", r) for r in cast("list[object]", kept) if isinstance(r, dict)]

    def record(self, run_id: str, record: JsonObject, outcome: str, *, keep: int) -> None:
        """Record the finished run ``run_id``, keeping the newest ``keep`` (0: none)."""
        if keep <= 0:
            return
        entry: JsonObject = {
            "run": run_id,
            "outcome": outcome,
            "ended_at": time.time(),
            **{k: record[k] for k in ("input", "seed", "flow", "journal")},
        }
        self.persist(RECORDS_KEY, [*self.recorded(), entry][-keep:])


__all__ = [
    "RECORDS_KEY",
    "RUNS_KEY",
    "Asks",
    "RunBook",
    "RunOperator",
    "fingerprint",
    "flow_input",
    "question_id",
    "run_of",
    "whole",
]
