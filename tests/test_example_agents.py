# SPDX-License-Identifier: Apache-2.0
"""The examples' own wactorz agents, asked as a flow's `agent` participant asks them."""

import importlib.util
import json
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest
import wactorz
from pydantic import JsonValue

from scripts.notebooks import EXAMPLES
from tests.conftest import obj

Ask = Callable[[dict[str, JsonValue]], dict[str, JsonValue] | None]
#: How wet the beds are at first.
BEDS: dict[str, JsonValue] = {"tomatoes": 18, "lettuce": 55, "basil": 31}


@pytest.fixture(name="ask")
def greenhouse_agent(tmp_path: Path) -> Ask:
    """The gardener example's greenhouse, its state kept in ``tmp_path``."""
    return greenhouse_at(tmp_path)


def greenhouse_at(path: Path) -> Ask:
    """The gardener example's greenhouse, its state kept in ``path``."""
    spec = importlib.util.spec_from_file_location(
        "greenhouse", EXAMPLES / "gardener" / "greenhouse.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    function = cast("Callable[..., dict[str, JsonValue] | None]", module.greenhouse)
    declared = wactorz.spec_of(function)
    assert declared is not None
    assert declared.name == "greenhouse"
    me = declared.build(persistence_dir=str(path))
    return lambda message: function(message, me)


def order(water: str, litres: int) -> dict[str, JsonValue]:
    """The gardener's turn, as its reply's text."""
    return {"text": json.dumps({"water": water, "litres": litres, "say": "So."})}


def test_the_greenhouse_says_how_it_is_and_waters_nothing_unless_told(ask: Ask) -> None:
    assert ask({"text": "How are the beds?"}) == {"done": "nothing watered", "moisture": BEDS}
    assert ask(order("", 0)) == {"done": "nothing watered", "moisture": BEDS}


def test_the_greenhouse_waters_a_bed_and_remembers_it(ask: Ask) -> None:
    beds = {**BEDS, "basil": 51}
    assert ask(order("basil", 5)) == {"done": "basil given 5 litres", "moisture": beds}
    assert ask({"text": "And now?"}) == {"done": "nothing watered", "moisture": beds}


def test_the_greenhouse_gives_no_more_than_its_own_most(ask: Ask) -> None:
    told = {"done": "tomatoes given 10 litres", "moisture": {**BEDS, "tomatoes": 58}}
    assert ask(order("tomatoes", 500)) == told


@pytest.mark.parametrize(("bed", "litres"), [("roses", 5), ("basil", 0), ("basil", -3)])
def test_the_greenhouse_says_why_it_watered_nothing(ask: Ask, bed: str, litres: int) -> None:
    told = obj(ask(order(bed, litres)))
    assert str(told["done"]).startswith("nothing watered: the beds are tomatoes, lettuce, basil")
    assert told["moisture"] == BEDS


def test_a_sensor_says_how_wet_a_bed_is_and_nonsense_is_left_out(ask: Ask) -> None:
    assert ask({"bed": "lettuce", "moisture": 30}) is None
    assert ask({"bed": "lettuce", "moisture": 300}) is None
    assert obj(ask({"text": "?"}))["moisture"] == {**BEDS, "lettuce": 30}
