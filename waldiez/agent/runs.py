# SPDX-License-Identifier: Apache-2.0
"""What a flow agent keeps of its runs.

A run's record is kept in the agent's state (`RunBook`) under `RUNS_KEY` while
it is unfinished, and under `RECORDS_KEY` once it has ended, to be replayed. A
record names the flow it ran by its `fingerprint`, so a run of another flow is
never resumed or replayed on this one.
"""

import hashlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from pydantic import JsonValue

from waldiez.engine.journal import Journal
from waldiez.flow import Flow
from waldiez.flow.model import JsonObject
from waldiez.flow.values import MOST_NESTING

from .errors import InvalidInputError, RecordingError
from .seal import Seal

logger = logging.getLogger(__name__)

#: The persisted key of a flow agent's unfinished runs: run id to its record.
RUNS_KEY = "waldiez_runs"
#: The persisted key of its finished runs' records, oldest first, to replay.
RECORDS_KEY = "waldiez_recorded"
#: The persisted key of its debug runs going: run id to how many events it was told by.
HELD_KEY = "waldiez_held"

#: The form records are written in, raised when another version could not read them.
FORM = 1
#: How much the finished runs' records may come to, as JSON: the agent's state is written whole,
#: as often as every second a run is going, and holds them all.
RECORDED_CHARS = 4_000_000


#: What a flow says of itself that no run reads.
_NOT_READ = frozenset({"ui", "name", "description", "tags", "version", "createdAt", "updatedAt"})


def fingerprint(flow: Flow) -> str:
    """What a run's record says it ran, so a run of another flow is never resumed on this one.

    Only what a run can read counts: a box moved on the canvas, or the flow's own
    description, makes no other flow of it.
    """
    read = {k: v for k, v in flow.to_json().items() if k not in _NOT_READ}
    text = json.dumps(read, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def flow_input(payload: object) -> JsonObject:
    """A run's input from what arrived: a JSON object, or text as ``{"text": ...}``."""
    if isinstance(payload, dict):
        return cast("JsonObject", payload)
    return {"text": payload if isinstance(payload, str) else json.dumps(payload)}


def message_input(payload: object) -> object:
    """What a topic's message says: text, which wactorz hands over as ``{"raw": text}``, as text.

    Raises `InvalidInputError` for bytes that are neither JSON nor text.
    """
    if not isinstance(payload, dict):
        return payload
    given = cast("dict[str, object]", payload)
    said = given["raw"] if [*given] == ["raw"] else None
    if isinstance(said, bytes):
        raise InvalidInputError(["it is neither JSON nor text in UTF-8"])
    return said if isinstance(said, str) else given


def too_deep(value: JsonValue) -> bool:
    """Whether ``value`` is nested deeper than JSON read as text may be (`MOST_NESTING`)."""
    level = [value]
    for _ in range(MOST_NESTING + 1):
        inside: list[JsonValue] = []
        for each in level:
            if isinstance(each, dict):
                inside += each.values()
            elif isinstance(each, list):
                inside += each
        if inside == []:
            return False
        level = inside
    return True


def readable(record: JsonObject) -> bool:
    """Whether a run can go on from, or replay, ``record``: another version may have written it."""
    try:
        _ = Journal.from_json(record.get("journal"))
    except ValueError:
        return False
    return record.get("form", FORM) == FORM and isinstance(record.get("input"), dict)


def whole(value: JsonValue) -> int:
    """A kept count or seed: the number it is, 0 for anything else."""
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


@dataclass
class RunBook:
    """A flow agent's runs as its state keeps them: unfinished to resume, finished to replay.

    It reads and writes through the agent's own ``recall`` and ``persist``, so
    the records go wherever the agent's state goes. Anything under its keys
    that is not a record is skipped.
    """

    recall: Callable[[str, object], object]
    persist: Callable[[str, object], None]
    #: How many finished runs are kept to replay, the newest (0: none).
    recorded_at_most: int
    #: What marks the records as written here, where the state may be brought by others.
    seal: Seal | None = None

    def drop_unsealed(self) -> None:
        """Forget every record whose seal does not hold, and say so: another wrote it."""
        seal = self.seal
        if seal is None:
            return
        for run_id, record in self.runs().items():
            if not seal.holds(run_id, record):
                logger.warning("[%s] dropped run %s: not kept by this install", seal.name, run_id)
                self.forget(run_id)
        kept = self.recorded()
        own = [entry for entry in kept if seal.holds(str(entry.get("run")), entry)]
        if own != kept:
            logger.warning("[%s] dropped recorded runs not kept by this install", seal.name)
            self.persist(RECORDS_KEY, own)

    def _sealed(self, run_id: str, record: JsonObject) -> JsonObject:
        return dict(record) if self.seal is None else self.seal.sealed(run_id, record)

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
        # would outlive every run. What is rewritten is the unfinished runs: the
        # ``concurrency`` that go, and those that wait for a slot, which are few
        # (one tick, wactorz's workers of each topic; `FlowAgent.start_run` refuses more).
        self.persist(RUNS_KEY, {**self.runs(), run_id: self._sealed(run_id, record)})

    def forget(self, run_id: str) -> None:
        """Keep run ``run_id`` no longer: it has ended, or cannot be resumed."""
        for key, runs in ((RUNS_KEY, self.runs()), (HELD_KEY, self.held())):
            if run_id in runs:
                self.persist(key, {k: v for k, v in runs.items() if k != run_id})

    def hold(self, run_id: str, events: int) -> None:
        """Note the debug run ``run_id`` as going: not to resume, but to say that it is over."""
        self.persist(HELD_KEY, {**self.held(), run_id: events})

    def held(self) -> dict[str, int]:
        """The debug runs going, or that were when the agent was killed: how many events each."""
        kept = self.recall(HELD_KEY, {})
        if not isinstance(kept, dict):
            return {}
        return {k: whole(v) for k, v in cast("dict[str, JsonValue]", kept).items()}

    def recorded(self) -> list[JsonObject]:
        """The finished runs' records kept to replay, oldest first."""
        kept = self.recall(RECORDS_KEY, [])
        if not isinstance(kept, list):
            return []
        return [cast("JsonObject", r) for r in cast("list[object]", kept) if isinstance(r, dict)]

    def recording(self, run_id: str, flow: str) -> JsonObject:
        """The finished run ``run_id``, to replay on the flow whose `fingerprint` is ``flow``."""
        for kept in self.recorded():
            if kept.get("run") == run_id:
                if kept.get("flow") != flow:
                    raise RecordingError.of_another_flow(run_id)
                if not readable(kept):
                    raise RecordingError.unreadable(run_id)
                return {**kept, "events": 0}
        raise RecordingError.missing(run_id)

    def record(self, run_id: str, record: JsonObject, outcome: str) -> None:
        """Record the finished run ``run_id``, keeping the newest `recorded_at_most`.

        Fewer are kept of long ones (`RECORDED_CHARS`), and none of one longer than that.
        """
        if self.recorded_at_most <= 0:
            return
        entry: JsonObject = {
            "run": run_id,
            "outcome": outcome,
            "ended_at": time.time(),
            **{k: record[k] for k in ("form", "input", "seed", "flow", "journal") if k in record},
        }
        kept = [*self.recorded(), self._sealed(run_id, entry)]
        self.persist(RECORDS_KEY, _within(kept[-self.recorded_at_most :], RECORDED_CHARS))


def _within(records: list[JsonObject], most: int) -> list[JsonObject]:
    """The newest of ``records`` that come to at most ``most`` characters together."""
    first = len(records)
    for record in reversed(records):
        most -= len(json.dumps(record))
        if most < 0:
            logger.info("recorded runs: the %s oldest are not kept, being too long", first)
            break
        first -= 1
    return records[first:]


__all__ = [
    "FORM",
    "HELD_KEY",
    "RECORDED_CHARS",
    "RECORDS_KEY",
    "RUNS_KEY",
    "RunBook",
    "fingerprint",
    "flow_input",
    "message_input",
    "readable",
    "too_deep",
    "whole",
]
