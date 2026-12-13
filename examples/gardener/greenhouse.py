# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: INP001 (a wactorz agent, loaded from its folder; not a package)
"""The greenhouse: a wactorz agent of its own, which the gardener's flow asks.

It remembers how wet each bed is, from one question to the next and after a restart.
It starts from made-up values. Sensors that publish to ``greenhouse/moisture``, such as
``{"bed": "tomatoes", "moisture": 31}``, replace them; a real one would open a valve
where this one only counts.
"""

import json

import wactorz
from pydantic import BaseModel, Field, ValidationError

#: How wet each bed is at first, in percent.
BEDS = {"tomatoes": 18, "lettuce": 55, "basil": 31}
#: What a litre adds, in percent, and the most litres it gives at once, whoever asks.
PER_LITRE, MOST = 4, 10


class _Reading(BaseModel):
    """What a sensor says."""

    bed: str
    moisture: int = Field(ge=0, le=100)


class _Order(BaseModel):
    """What the gardener says: a bed to water, or none."""

    water: str = ""
    litres: int = 0


@wactorz.agent(  # pyright: ignore[reportAny]  # pyrefly: ignore[untyped-function-decorator]
    name="greenhouse",
    subscribes="greenhouse/moisture",
    description="Says how wet the beds are, and waters one.",
)
def greenhouse(message: dict[str, object], me: wactorz.FunctionAgent) -> dict[str, object] | None:
    """Take a sensor's reading; or answer a task: water a bed if told to, and say how all are."""
    beds: dict[str, int] = {**BEDS, **me.recall("beds", {})}
    if "moisture" in message:
        try:
            reading = _Reading.model_validate(message)
        except ValidationError:
            return None
        me.persist("beds", {**beds, reading.bed: reading.moisture})
        return None
    done = "nothing watered"
    order = _order(str(message.get("text", "")))
    if order.water in beds and order.litres > 0:
        litres = min(order.litres, MOST)
        beds[order.water] = min(beds[order.water] + litres * PER_LITRE, 100)
        me.persist("beds", beds)
        done = f"{order.water} given {litres} litres"
    elif order.water != "":
        done = f"nothing watered: the beds are {', '.join(beds)}, and water is in litres, from 1"
    return {"done": done, "moisture": beds}


def _order(text: str) -> _Order:
    """The order in a turn of the flow; a question, which is no order, waters nothing."""
    try:
        return _Order.model_validate(json.loads(text))
    except ValueError:
        return _Order()
