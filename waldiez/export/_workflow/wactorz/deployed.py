# SPDX-License-Identifier: Apache-2.0
"""The flow as an agent of wactorz: a run for each message, task or tick of its schedule.

A run lives as long as the process: one that wactorz stops is not taken up again.
"""

import json
import logging
from datetime import UTC, datetime
from typing import ClassVar, cast
from uuid import uuid4

from typing_extensions import override
from wactorz import FunctionAgent
from wactorz.agents.function_agent import AgentSpec
from wactorz.schedules import next_fire, ticks

from waldiez.export._workflow.parts import JsonObject, Question
from waldiez.export._workflow.wactorz.models import HOST
from waldiez.export._workflow.wactorz.runner import Flow

#: Where the agent keeps its last tick.
LAST_TICK = "last_tick"

logger = logging.getLogger(__name__)


async def run_on(me: FunctionAgent, flow: Flow, payload: object) -> JsonObject:
    """What a run of ``flow`` for the agent ``me`` gives back, on what it was sent.

    Its models are asked, its people reached and its other agents found through ``me``.
    """
    given: JsonObject = (
        cast("JsonObject", payload) if isinstance(payload, dict) else {"text": _text(payload)}
    )

    async def listen(event: JsonObject) -> None:
        if event["event"] == "turn":
            await me.log(f"{event['conversation']}, turn {event['turn']}: {event['speaker']}")

    async def ask(question: Question) -> str:
        asked = uuid4().hex
        try:
            return await me.ask_operator(
                question.text,
                options=question.options,
                timeout=question.timeout_s,
                context=question.context,
                id=asked,
                free_text=question.options == (),
            )
        except BaseException:  # its time ran out, or the run was stopped
            _ = await me.close_question(asked, "the run that asked this no longer waits for it")
            raise

    token = HOST.set(me)
    try:
        done = await flow.run(given, listen, ask)
    finally:
        HOST.reset(token)
    return cast("JsonObject", done["output"])


def _text(payload: object) -> str:
    return payload if isinstance(payload, str) else json.dumps(payload)


class OnSchedule(FunctionAgent):
    """A function's agent that also runs it at each tick of a schedule."""

    #: The function's, as `wactorz.agent` declared it (`wactorz.spec_of`).
    SPEC: ClassVar[AgentSpec]
    #: When, as `wactorz.schedules` takes it, and on what.
    SCHEDULE: ClassVar[JsonObject]
    INPUT: ClassVar[JsonObject]

    def __init__(
        self,
        *,
        actor_id: str | None = None,
        name: str | None = None,
        persistence_dir: str | None = None,
        llm_provider: object = None,
    ) -> None:
        """The agent wactorz makes of it."""
        super().__init__(
            self.SPEC,
            actor_id=actor_id,
            name=name,
            persistence_dir=persistence_dir,
            llm_provider=llm_provider,
        )

    @override
    async def on_start(self) -> None:
        """Listen as any function's agent does, and wait for the first tick."""
        await super().on_start()
        _ = self.run_detached(self._ticking(), name=f"{self.name}:schedule")

    async def _ticking(self) -> None:
        kept = cast("object", self.recall(LAST_TICK))
        last = datetime.fromisoformat(kept) if isinstance(kept, str) else None
        if last is None and next_fire(self.SCHEDULE, datetime.now(UTC)) is None:
            logger.warning("[%s] its schedule's one moment has passed", self.name)
            return
        async for moment in ticks(self.SCHEDULE, last=last):
            self.persist(LAST_TICK, moment.isoformat())
            _ = self.run_detached(self._run(), name=f"{self.name}:tick")

    async def _run(self) -> None:
        """One run, its output published."""
        try:
            output = cast("object", await self.call(dict(self.INPUT)))
        except Exception:
            logger.exception("[%s] a scheduled run failed", self.name)
            return
        if self.spec.publishes is not None:
            await self.publish(self.spec.publishes, output)


__all__ = ["OnSchedule", "run_on"]
