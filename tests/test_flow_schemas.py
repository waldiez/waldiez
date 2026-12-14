# SPDX-License-Identifier: Apache-2.0
"""A flow's JSON Schemas: matched without fetching, reading or going round for ever.

What is said of each reference is in the cases both languages run
(``tests/checks``); here, that nothing is reached, whoever asks.
"""

import json
from pathlib import Path

import pytest
from referencing.exceptions import Unresolvable

import waldiez
from tests.conftest import put
from waldiez.flow import FlowError
from waldiez.flow.loader import DeployPath
from waldiez.flow.model import JsonObject
from waldiez.flow.replies import reply_problems
from waldiez.flow.schemas import validator


@pytest.mark.parametrize("path", ["data", "export"])
def test_a_file_named_by_a_schema_is_never_read(
    review: JsonObject, tmp_path: Path, path: DeployPath
) -> None:
    secret = tmp_path / "secret.json"
    _ = secret.write_text(json.dumps({"const": "TOPSECRET"}), "utf-8")
    put(review, "agent.input_schema", {"$ref": secret.as_uri()})
    put(review, "agent.schedule", {"type": "interval", "seconds": 900})
    with pytest.raises(FlowError, match="names a place in its own schema") as refused:
        _ = waldiez.load(review, path=path)
    assert "TOPSECRET" not in str(refused.value)


def test_matching_looks_nowhere_else_even_if_asked_to(tmp_path: Path) -> None:
    anything = tmp_path / "anything.json"
    _ = anything.write_text("{}", "utf-8")
    with pytest.raises(Unresolvable):
        _ = reply_problems({"$ref": anything.as_uri()}, {})


def test_a_tree_is_matched_by_a_schema_that_contains_itself() -> None:
    tree: JsonObject = {"type": "object", "properties": {"under": {"$ref": "#"}}}
    assert list(validator(tree).iter_errors({"under": {"under": {}}})) == []
    assert reply_problems(tree, {"under": {"under": 1}}) == [
        "at /under/under: 1 is not of type 'object'"
    ]


def test_a_huge_schema_is_not_matched_before_it_is_refused(review: JsonObject) -> None:
    # Matching it first would take hours.
    levels: JsonObject = {
        f"d{i}": {"allOf": [{"$ref": f"#/$defs/d{i + 1}"} for _ in range(10)]} for i in range(12)
    }
    schema: JsonObject = {"$ref": "#/$defs/d0", "$defs": {**levels, "d12": {"type": "object"}}}
    put(review, "agent.input_schema", schema)
    put(review, "agent.schedule", {"type": "interval", "seconds": 900})
    with pytest.raises(FlowError, match="a schema this large"):
        _ = waldiez.load(review, path="data")
