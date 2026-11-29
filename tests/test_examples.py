# SPDX-License-Identifier: Apache-2.0
"""The example flows and the conformance fixtures load, on the paths they are meant for."""

from pathlib import Path

import pytest

import waldiez
from tests.conftest import CONFORMANCE, FLOWS, HERE, messages, node, obj, read
from waldiez.flow import DataPathPolicy
from waldiez.flow.model import JsonObject

#: The actors and models the examples use, as a deployment running them would allow.
EXAMPLE_POLICY = DataPathPolicy(
    actor_allowlist=frozenset({"uptime"}), model_allowlist=frozenset({"anthropic"})
)


def _stem(path: Path) -> str:
    return path.stem


@pytest.mark.parametrize("path", FLOWS, ids=_stem)
def test_example_loads_for_export(path: Path) -> None:
    loaded = waldiez.load(path)
    assert loaded.flow.id != ""
    assert loaded.warnings == []


@pytest.mark.parametrize("path", [p for p in FLOWS if p.stem != "support"], ids=_stem)
def test_example_loads_on_the_data_path(path: Path) -> None:
    _ = waldiez.load(path, path="data", policy=EXAMPLE_POLICY)


def test_support_is_export_only_because_of_its_module_tools() -> None:
    with pytest.raises(waldiez.FlowError) as caught:
        _ = waldiez.load(HERE / "flows" / "support.waldiez", path="data", policy=EXAMPLE_POLICY)
    assert messages(caught.value) == [
        "/tools/lookup_order: a module tool is code: export only, refused by the flow runner",
        "/tools/issue_refund: a module tool is code: export only, refused by the flow runner",
    ]


@pytest.mark.parametrize("path", CONFORMANCE, ids=_stem)
def test_conformance_flow_loads_on_the_data_path(path: Path) -> None:
    fixture = read(path)
    loaded = waldiez.load(obj(fixture["flow"]), path="data")
    assert loaded.warnings == []
    assert node(fixture, "expect.events") != [], "a fixture says what a run must do"


def test_load_accepts_text_a_path_string_and_a_mapping() -> None:
    path = FLOWS[0]
    from_text = waldiez.load(path.read_text("utf-8")).flow
    assert from_text == waldiez.load(str(path)).flow == waldiez.load(read(path)).flow


def test_round_trip_keeps_the_file(review: JsonObject) -> None:
    flow = waldiez.load(review).flow
    assert flow.to_json() == review
    assert waldiez.load(flow.to_json()).flow == flow
