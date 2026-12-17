# SPDX-License-Identifier: Apache-2.0
"""Which engine runs a flow, and what each refuses of it."""

import importlib.util
from importlib.machinery import ModuleSpec

import pytest

import waldiez
from tests.conftest import put, read
from tests.test_agent import REVIEW
from waldiez.engine import Engine
from waldiez.engine.engines import (
    ENGINES,
    LABELS,
    EngineName,
    core_engine,
    engine_of,
    on_core,
    refusal,
    unsupported_on,
)
from waldiez.engine.langgraph import LangGraphEngine


def test_the_engine_chosen_wins_then_the_flows_then_the_native() -> None:
    raw = read(REVIEW)
    assert engine_of(waldiez.load(raw).flow) == "wactorz"
    raw["engine"] = "ag2"
    flow = waldiez.load(raw).flow
    assert (engine_of(flow), engine_of(flow, "wactorz")) == ("ag2", "wactorz")
    assert ENGINES == ("wactorz", "ag2", "langgraph")


def test_every_engine_runs_a_flow_that_asks_an_actor() -> None:
    raw = read(REVIEW)
    put(raw, "participants.helper", {"kind": "agent", "name": "Helper", "actor": "helper"})
    flow = waldiez.load(raw).flow
    for engine in ENGINES:  # their extras are installed
        assert unsupported_on(flow, engine, other_models=True) == []
    assert refusal("ag2") == "this flow needs what the AG2 engine does not run yet"


def test_the_engines_on_the_core_are_run_by_its_class_or_one_of_it() -> None:
    assert [e for e in ENGINES if on_core(e)] == ["wactorz", "langgraph"]
    assert core_engine("wactorz") is Engine
    assert core_engine("langgraph") is LangGraphEngine


def test_every_engine_refuses_what_people_and_models_cannot_be() -> None:
    raw = read(REVIEW)
    put(raw, "models.fast", {"provider": "openai", "model": "gpt-5"})
    put(raw, "participants.writer.model", "fast")
    flow = waldiez.load(raw).flow
    for engine in ENGINES:
        found = [p.pointer for p in unsupported_on(flow, engine)]
        assert "/participants/writer" in found


@pytest.mark.parametrize("engine", ["ag2", "langgraph"])
def test_an_engine_whose_extra_is_not_installed_says_so(
    engine: EngineName, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = importlib.util.find_spec

    def find_spec(name: str) -> ModuleSpec | None:
        return None if name == engine else real(name)

    monkeypatch.setattr(importlib.util, "find_spec", find_spec)
    flow = waldiez.load(REVIEW).flow
    missing = [str(p) for p in unsupported_on(flow, engine, other_models=True)]
    needs = f'the {LABELS[engine]} engine needs its extra: pip install "waldiez[{engine}]"'
    assert missing == [f"/engine: {needs}"]
    assert unsupported_on(flow, "wactorz", other_models=True) == []
