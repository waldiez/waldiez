# SPDX-License-Identifier: Apache-2.0
"""A flow agent's ``schedule``: wactorz's own schedule dict, read and checked.

A schedule is the dict wactorz's `ScheduledAgent` and its pipelines take, so
one vocabulary serves both and a flow's schedule is handed to wactorz as it
is: ``{"type": "interval", "seconds": 900}``, ``{"type": "daily", "at":
"17:00"}``, ``{"type": "weekly", "at": "09:00", "days": ["mon", "thu"]}``,
``{"type": "once", "at": "2026-12-24T18:00:00"}`` or ``{"type": "cron",
"expr": "0 17 * * *"}``. All but ``interval`` may name a ``tz`` (an IANA zone);
without one, wactorz uses the system's. Each tick is a run with the agent's
``schedule_input`` as its input.

Unlike the format's other tagged objects, a schedule is tagged by ``type``
(wactorz's key), not ``kind``. What only wactorz can judge (a cron
expression's fields) is judged when the agent is made.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated, ClassVar, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .errors import Problem

#: A time of day, ``HH:MM`` on a 24-hour clock.
TimeOfDay = Annotated[str, StringConstraints(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
Day = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
#: The days of the week, in wactorz's order (Monday is 0).
DAYS: tuple[Day, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
#: Seconds in a day.
DAY_S = 86_400


class _Part(BaseModel):
    """A schedule's object: closed, as the format's small parts are."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")


#: The longest interval: a year. Past what a date holds, wactorz cannot work out a
#: fire; well before that, a longer one is not a schedule anyone means.
INTERVAL_MAX_S = 365 * DAY_S


class IntervalSchedule(_Part):
    """A run every ``seconds`` (at most a year), the first that long after the agent starts.

    An agent started again goes on from its last run, if the next is still ahead.
    """

    type: Literal["interval"]
    seconds: int = Field(ge=1, le=INTERVAL_MAX_S)


class DailySchedule(_Part):
    """A run every day at ``at``."""

    type: Literal["daily"]
    at: TimeOfDay
    tz: str | None = None


class WeeklySchedule(_Part):
    """A run at ``at`` on each of ``days``."""

    type: Literal["weekly"]
    at: TimeOfDay
    days: list[Day] = Field(min_length=1)
    tz: str | None = None


class OnceSchedule(_Part):
    """One run, at the moment ``at`` (ISO 8601; in ``tz`` when it names no offset)."""

    type: Literal["once"]
    at: str
    tz: str | None = None


class CronSchedule(_Part):
    """A run at each time the cron expression ``expr`` names."""

    type: Literal["cron"]
    expr: str = Field(min_length=1)
    tz: str | None = None


Schedule = Annotated[
    IntervalSchedule | DailySchedule | WeeklySchedule | OnceSchedule | CronSchedule,
    Field(discriminator="type"),
]


def shortest_gap_s(schedule: Schedule) -> float | None:
    """The fewest seconds between two runs of ``schedule``; None when it cannot say.

    A ``once`` runs once, so there is no gap (infinity). A ``cron`` gap is not
    known without reading the expression, which is wactorz's to do: None.
    A day is counted as `DAY_S`, whatever a clock change makes of one.
    """
    if isinstance(schedule, IntervalSchedule):
        return float(schedule.seconds)
    if isinstance(schedule, DailySchedule):
        return float(DAY_S)
    if isinstance(schedule, WeeklySchedule):
        days = sorted({DAYS.index(d) for d in schedule.days})
        # Days to the next run day, 1 to 7: a single day waits a whole week.
        gaps = [(b - a - 1) % 7 + 1 for a, b in zip(days, [*days[1:], days[0]], strict=True)]
        return float(min(gaps) * DAY_S)
    if isinstance(schedule, OnceSchedule):
        return float("inf")
    return None


def schedule_problems(at: str, schedule: Schedule) -> list[Problem]:
    """What is wrong in ``schedule`` (at ``at``) that its shape does not say."""
    problems: list[Problem] = []
    tz = None if isinstance(schedule, IntervalSchedule) else schedule.tz
    if tz is not None:
        try:
            _ = ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError, OSError):  # a folder's name, or too long
            problems.append(Problem(f"{at}/tz", f"{tz!r} is not a time zone (IANA, Europe/Athens)"))
    if isinstance(schedule, OnceSchedule):
        try:
            moment = datetime.fromisoformat(schedule.at)
        except ValueError:
            problems.append(
                Problem(f"{at}/at", f"{schedule.at!r} is not an ISO 8601 moment (2026-12-24T18:00)")
            )
            return problems
        # Read without its zone, which moves it by less than a day: past by more is past anywhere.
        if datetime.now(UTC) - moment.replace(tzinfo=UTC) > timedelta(days=1):
            problems.append(
                Problem(f"{at}/at", f"{schedule.at!r} has passed: no run will start", "warning")
            )
    return problems


__all__ = [
    "DAYS",
    "DAY_S",
    "INTERVAL_MAX_S",
    "CronSchedule",
    "DailySchedule",
    "Day",
    "IntervalSchedule",
    "OnceSchedule",
    "Schedule",
    "TimeOfDay",
    "WeeklySchedule",
    "schedule_problems",
    "shortest_gap_s",
]
