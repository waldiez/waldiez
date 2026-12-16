# SPDX-License-Identifier: Apache-2.0
"""Which engine runs a flow, and what each refuses of it."""

import importlib.util
from importlib.machinery import ModuleSpec

import pytest

import waldiez
from tests.conftest import put, read
from tests.test_agent import REVIEW
from waldiez.engine.engines import (
    AG2_EXTRA,
    ENGINES,
    engine_of,
    refusal,
    unsupported_on,
)


def test_the_engine_chosen_wins_then_the_flows_then_the_native() -> None:
    raw = read(REVIEW)
    assert engine_of(waldiez.load(raw).flow) == "wactorz"
    raw["engine"] = "ag2"
    flow = waldiez.load(raw).flow
    assert (engine_of(flow), engine_of(flow, "wactorz")) == ("ag2", "wactorz")
    assert ENGINES == ("wactorz", "ag2", "langgraph")


def test_each_engine_refuses_what_it_does_not_run() -> None:
    raw = read(REVIEW)
    put(
        raw,
        "conversations.review.routing.default",
        {"kind": "choose", "among": ["writer"], "by": {"random": True}},
    )
    flow = waldiez.load(raw).flow
    assert unsupported_on(flow, "wactorz", other_models=True) == []
    on_ag2 = [str(p) for p in unsupported_on(flow, "ag2", other_models=True)]
    chosen = "/conversations/review/routing/default"
    assert on_ag2 == [f"{chosen}: the AG2 engine does not run choosing the next speaker yet"]
    on_langgraph = [str(p) for p in unsupported_on(flow, "langgraph", other_models=True)]
    assert on_langgraph == ["/engine: the LangGraph engine is not built yet"]
    assert refusal("ag2") == "this flow needs what the AG2 engine does not run yet"


def test_every_engine_refuses_what_people_and_models_cannot_be(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = read(REVIEW)
    put(raw, "models.fast", {"provider": "openai", "model": "gpt-5"})
    put(raw, "participants.writer.model", "fast")
    flow = waldiez.load(raw).flow
    for engine in ENGINES:
        found = [p.pointer for p in unsupported_on(flow, engine)]
        assert "/participants/writer" in found
    real = importlib.util.find_spec

    def find_spec(name: str) -> ModuleSpec | None:
        return None if name == "ag2" else real(name)

    monkeypatch.setattr(importlib.util, "find_spec", find_spec)
    missing = [str(p) for p in unsupported_on(flow, "ag2", other_models=True)]
    assert missing == [f"/engine: the AG2 engine needs its extra: {AG2_EXTRA}"]
