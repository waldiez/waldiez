# SPDX-License-Identifier: Apache-2.0
"""The data path's policy as a deployment sets it: from the environment, failing closed."""

import re
from typing import ClassVar

import pytest
from typer.testing import CliRunner

from tests.conftest import read
from tests.test_agent import REVIEW, built
from waldiez.agent import FlowRunner
from waldiez.cli import app
from waldiez.flow import DataPathPolicy, FlowError, PolicyError
from waldiez.flow.policy import ENV_VARS


def test_nothing_set_is_the_strict_default() -> None:
    assert DataPathPolicy.from_env({}) == DataPathPolicy()
    assert DataPathPolicy.from_env(dict.fromkeys(ENV_VARS.values(), "  ")) == DataPathPolicy()


def test_each_variable_sets_its_field() -> None:
    policy = DataPathPolicy.from_env(
        {
            "WALDIEZ_ALLOWED_ACTORS": "uptime, weather",
            "WALDIEZ_ALLOWED_MODELS": "ollama,anthropic:claude-haiku-5-5",
            "WALDIEZ_MAX_TURNS": "40",
            "WALDIEZ_MAX_DEPTH": "0",
            "WALDIEZ_MAX_RUN_TURNS": "500",
            "WALDIEZ_MAX_CONCURRENCY": "8",
            "WALDIEZ_MAX_RUNS_PER_HOUR": "30",
            "WALDIEZ_MIN_SCHEDULE_S": "60.5",
        }
    )
    assert policy == DataPathPolicy(
        actor_allowlist=frozenset({"uptime", "weather"}),
        model_allowlist=frozenset({"ollama", "anthropic:claude-haiku-5-5"}),
        max_turns=40,
        max_depth=0,
        max_run_turns=500,
        max_concurrency=8,
        max_runs_per_hour=30,
        min_schedule_s=60.5,
    )


def test_star_is_any_and_none_is_no_floor() -> None:
    policy = DataPathPolicy.from_env(
        {
            "WALDIEZ_ALLOWED_ACTORS": "*",
            "WALDIEZ_ALLOWED_MODELS": "*",
            "WALDIEZ_MIN_SCHEDULE_S": "None",
            "WALDIEZ_MAX_RUNS_PER_HOUR": "none",
        }
    )
    assert (policy.actor_allowlist, policy.model_allowlist) == (None, None)
    assert (policy.min_schedule_s, policy.max_runs_per_hour) == (None, None)


def test_every_setting_that_cannot_be_read_is_said_at_once() -> None:
    with pytest.raises(PolicyError) as caught:
        _ = DataPathPolicy.from_env(
            {
                "WALDIEZ_ALLOWED_ACTORS": "uptime,,main",
                "WALDIEZ_ALLOWED_MODELS": "ollama,acme:x",
                "WALDIEZ_MAX_TURNS": "lots",
                "WALDIEZ_MAX_DEPTH": "-1",
                "WALDIEZ_MAX_CONCURRENCY": "0",
                "WALDIEZ_MIN_SCHEDULE_S": "inf",
            }
        )
    assert caught.value.problems == [
        "WALDIEZ_ALLOWED_ACTORS='uptime,,main': names separated by commas, or * alone for any",
        (
            "WALDIEZ_ALLOWED_MODELS='ollama,acme:x': acme:x: not provider or provider:model,"
            " provider one of anthropic, gemini, nim, ollama, openai"
        ),
        "WALDIEZ_MAX_TURNS='lots': a whole number, at least 1",
        "WALDIEZ_MAX_DEPTH='-1': a whole number, at least 0",
        "WALDIEZ_MAX_CONCURRENCY='0': a whole number, at least 1",
        "WALDIEZ_MIN_SCHEDULE_S='inf': seconds, more than 0, or none for no floor",
    ]
    assert str(caught.value).startswith("the flow runner's policy cannot be read: ")


@pytest.mark.parametrize(
    ("variable", "value", "said"),
    [
        ("WALDIEZ_ALLOWED_ACTORS", "main, installer", "installer, main: wactorz's own"),
        ("WALDIEZ_ALLOWED_ACTORS", "*,uptime", "or * alone for any"),
        ("WALDIEZ_MIN_SCHEDULE_S", "soon", "seconds, more than 0"),
        ("WALDIEZ_MIN_SCHEDULE_S", "-5", "seconds, more than 0"),
    ],
)
def test_a_value_that_would_mislead_is_refused(variable: str, value: str, said: str) -> None:
    with pytest.raises(PolicyError, match=re.escape(said)):
        _ = DataPathPolicy.from_env({variable: value})


def test_the_runner_judges_by_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    review = read(REVIEW)  # max_turns 6
    assert built(FlowRunner, options={"flow": review}).flow.id == "review"
    monkeypatch.setenv("WALDIEZ_MAX_TURNS", "3")
    with pytest.raises(FlowError, match="max_turns"):
        _ = built(FlowRunner, options={"flow": review})
    monkeypatch.setenv("WALDIEZ_MAX_TURNS", "lots")
    with pytest.raises(PolicyError, match="WALDIEZ_MAX_TURNS='lots'"):
        _ = built(FlowRunner, options={"flow": review})


def test_a_runner_with_its_own_policy_keeps_it(monkeypatch: pytest.MonkeyPatch) -> None:
    class Generous(FlowRunner):
        POLICY: ClassVar[DataPathPolicy | None] = DataPathPolicy(max_turns=50)

    monkeypatch.setenv("WALDIEZ_MAX_TURNS", "lots")
    assert built(Generous, options={"flow": read(REVIEW)}).flow.id == "review"


def test_validate_judges_the_data_path_by_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    assert runner.invoke(app, ["validate", "--data", str(REVIEW)]).exit_code == 0
    monkeypatch.setenv("WALDIEZ_MAX_TURNS", "3")
    refused = runner.invoke(app, ["validate", "--data", str(REVIEW)])
    assert refused.exit_code == 1
    assert "/conversations/review/max_turns" in refused.stdout
    assert runner.invoke(app, ["validate", str(REVIEW)]).exit_code == 0  # an export: not judged
    monkeypatch.setenv("WALDIEZ_MAX_TURNS", "lots")
    unreadable = runner.invoke(app, ["validate", "--data", str(REVIEW)])
    assert unreadable.exit_code == 1
    assert unreadable.stderr == (
        f"{REVIEW}: not validated: the flow runner's policy cannot be read:"
        " WALDIEZ_MAX_TURNS='lots': a whole number, at least 1\n"
    )


def test_the_policy_is_said_as_the_editor_takes_it() -> None:
    # The editor's DEFAULT_POLICY (frontend/react/src/flow/refusals.ts) is this.
    assert DataPathPolicy().as_json() == {
        "actor_allowlist": [],
        "model_allowlist": [],
        "max_turns": 25,
        "max_depth": 3,
        "max_run_turns": 250,
        "max_concurrency": 4,
        "min_schedule_s": 300,
    }
    read = DataPathPolicy.from_env(
        {"WALDIEZ_ALLOWED_ACTORS": "*", "WALDIEZ_ALLOWED_MODELS": "openai,anthropic"}
    )
    assert read.as_json()["actor_allowlist"] is None
    assert read.as_json()["model_allowlist"] == ["anthropic", "openai"]
