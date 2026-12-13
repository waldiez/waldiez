# SPDX-License-Identifier: Apache-2.0
"""A flow agent's schedule: wactorz's schedule dict, checked on both paths."""

import pytest
from pydantic import JsonValue, TypeAdapter

import waldiez
from tests.conftest import drop, messages, put
from tests.test_checks import problems, warnings
from tests.test_data_path import data_problems
from waldiez.flow import DataPathPolicy, FlowError
from waldiez.flow.model import JsonObject
from waldiez.flow.schedules import DAY_S, Schedule, shortest_gap_s

FIFTEEN_MINUTES_S = 900
EVERY_15M: JsonObject = {"type": "interval", "seconds": FIFTEEN_MINUTES_S}


@pytest.mark.parametrize(
    "schedule",
    [
        EVERY_15M,
        {"type": "daily", "at": "17:00"},
        {"type": "weekly", "at": "09:00", "days": ["mon", "thu"], "tz": "Europe/Athens"},
        {"type": "once", "at": "2999-12-24T18:00:00", "tz": "UTC"},
        {"type": "once", "at": "2999-12-24T18:00:00+02:00"},
        {"type": "cron", "expr": "0 17 * * *"},
    ],
)
def test_wactorzs_schedules_load(review: JsonObject, schedule: JsonValue) -> None:
    put(review, "agent.schedule", schedule)
    put(review, "agent.schedule_input", {"text": "the nightly draft"})
    assert problems(review) == []
    assert waldiez.load(review).flow.to_json()["agent"] == review["agent"]


@pytest.mark.parametrize(
    ("schedule", "found"),
    [
        ("15m", "/agent/schedule: '15m' is not of type 'object'"),
        ({"type": "hourly"}, "/agent/schedule/type: 'hourly' is not one of"),
        ({"type": "daily", "at": "9:00"}, "/agent/schedule/at: '9:00' does not match"),
        ({"type": "weekly", "at": "09:00", "days": []}, "/agent/schedule/days: [] should be"),
        ({"type": "weekly", "at": "09:00", "days": ["monday"]}, "/agent/schedule/days/0:"),
        ({"type": "interval", "seconds": 0}, "/agent/schedule/seconds: 0 is less than"),
        (
            {"type": "interval", "seconds": 31_536_001},
            "/agent/schedule/seconds: 31536001 is greater than",
        ),
        ({"type": "interval", "seconds": 60, "tz": "UTC"}, "/agent/schedule: Additional"),
        ({"type": "daily", "at": "17:00", "tz": "Mars/Olympus"}, "/agent/schedule/tz: 'Mars/"),
        ({"type": "once", "at": "Christmas"}, "/agent/schedule/at: 'Christmas' is not an ISO"),
    ],
)
def test_a_schedule_wactorz_cannot_run_is_refused_where_it_is(
    review: JsonObject, schedule: JsonValue, found: str
) -> None:
    put(review, "agent.schedule_input", {"text": "the nightly draft"})
    put(review, "agent.schedule", schedule)
    found_first = problems(review)[0]  # an unknown type also says no branch fits
    assert found_first.startswith(found)


def test_a_scheduled_runs_input_is_checked_against_the_input_schema(review: JsonObject) -> None:
    put(review, "agent.schedule", EVERY_15M)
    breaks = "a scheduled run's input breaks input_schema: 'text' is a required property"
    assert problems(review) == [f"/agent/schedule: {breaks}"]  # it gets {}, without one
    put(review, "agent.schedule_input", {"text": 7})
    assert problems(review) == [
        (
            "/agent/schedule_input: a scheduled run's input breaks input_schema:"
            " at /text: 7 is not of type 'string'"
        )
    ]
    put(review, "agent.input_schema", {"type": 7})  # said once, where the schema is
    assert [p for p in problems(review) if p.startswith("/agent/schedule")] == []
    drop(review, "agent.input_schema")  # any input will do
    assert [p for p in problems(review) if p.startswith("/agent/schedule")] == []


def test_the_data_path_never_matches_a_scheduled_runs_input_against_a_regex(
    review: JsonObject,
) -> None:
    # A regex can take time without bound to match (`^(a+)+$` against a's then
    # "!"), so the flow runner refuses it before anything is matched against it.
    put(review, "agent.schedule", EVERY_15M)
    put(review, "agent.input_schema.properties.text.pattern", "^a+$")
    put(review, "agent.schedule_input", {"text": "!"})
    breaks = "/agent/schedule_input: a scheduled run's input breaks input_schema:"
    assert any(p.startswith(breaks) for p in problems(review))  # an export matches it
    with pytest.raises(FlowError) as refused:
        _ = waldiez.load(review, path="data")
    assert [p.split(":")[0] for p in messages(refused.value)] == [
        "/agent/input_schema/properties/text/pattern"
    ]


def test_input_for_a_schedule_that_is_not_there_is_ignored(review: JsonObject) -> None:
    put(review, "agent.schedule_input", {"text": "the nightly draft"})
    assert warnings(review) == ["/agent/schedule_input: ignored: the agent has no schedule"]


def test_the_shortest_gap_between_runs() -> None:
    def gap(schedule: JsonObject) -> float | None:
        return shortest_gap_s(TypeAdapter[Schedule](Schedule).validate_python(schedule))

    assert gap(EVERY_15M) == FIFTEEN_MINUTES_S
    assert gap({"type": "daily", "at": "17:00"}) == DAY_S
    assert gap({"type": "weekly", "at": "09:00", "days": ["mon"]}) == 7 * DAY_S
    assert gap({"type": "weekly", "at": "09:00", "days": ["sun", "mon", "thu"]}) == DAY_S
    assert gap({"type": "weekly", "at": "09:00", "days": ["tue", "fri", "tue"]}) == 3 * DAY_S
    assert gap({"type": "once", "at": "2999-12-24T18:00:00"}) == float("inf")
    assert gap({"type": "cron", "expr": "* * * * *"}) is None


def test_the_data_path_runs_a_schedule_no_more_often_than_it_allows(review: JsonObject) -> None:
    put(review, "agent.schedule_input", {"text": "the nightly draft"})
    put(review, "agent.schedule", {"type": "interval", "seconds": 60})
    often = "/agent/schedule: a run every 60s, more often than the every 300s this flow runner"
    [found] = data_problems(review)
    assert found.startswith(often)
    assert data_problems(review, DataPathPolicy(min_schedule_s=60)) == []
    assert data_problems(review, DataPathPolicy(min_schedule_s=None)) == []
    allowed: tuple[JsonObject, ...] = (
        {"type": "interval", "seconds": 300},
        {"type": "daily", "at": "17:00"},
        {"type": "once", "at": "2999-12-24T18:00:00"},
    )
    for schedule in allowed:
        put(review, "agent.schedule", schedule)
        assert data_problems(review) == []
    put(review, "agent.schedule", {"type": "weekly", "at": "09:00", "days": ["mon"]})
    assert data_problems(review, DataPathPolicy(min_schedule_s=8 * DAY_S)) != []


def test_a_cron_schedule_is_export_only(review: JsonObject) -> None:
    put(review, "agent.schedule_input", {"text": "the nightly draft"})
    put(review, "agent.schedule", {"type": "cron", "expr": "*/5 * * * *"})
    assert data_problems(review, DataPathPolicy(min_schedule_s=None)) == [
        (
            "/agent/schedule: a cron schedule is export only: its rate is not known without"
            " reading it; use interval, daily, weekly or once"
        )
    ]


def test_a_tagged_object_that_is_not_an_object_is_said_once(review: JsonObject) -> None:
    put(review, "tools", {"kb": "x"})
    with pytest.raises(FlowError) as caught:
        _ = waldiez.load(review)
    assert messages(caught.value) == ["/tools/kb: 'x' is not of type 'object'"]
