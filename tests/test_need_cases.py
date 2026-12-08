# SPDX-License-Identifier: Apache-2.0
"""The needs cases the editor's port runs too, so the two cannot drift.

``tests/checks/needs.json``: each case is an example flow, edits made to it,
its models' keys (`model_needs`) as ``"<pointer>: <variable> or <variable>"``,
whether a run can call the system's model (`uses_system_model`), and the
wactorz extras its models need (`provider_extras`). The editor's "Run this
flow" says them.
"""

from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from jsonschema import Draft202012Validator
from pydantic import TypeAdapter
from typing_extensions import TypedDict

from tests.test_check_cases import Edit, edited
from waldiez.engine.native import uses_system_model
from waldiez.export.texts import provider_extras
from waldiez.flow import json_schema
from waldiez.flow.model import Flow
from waldiez.flow.needs import model_needs

if TYPE_CHECKING:
    from jsonschema.protocols import Validator

HERE = Path(__file__).parent


class NeedCase(TypedDict):
    """A needs case: an example flow, its edits, and what it needs."""

    name: str
    flow: str
    edits: list[Edit]
    needs: list[str]
    system_model: bool
    extras: list[str]


CASES = TypeAdapter(list[NeedCase]).validate_json((HERE / "checks" / "needs.json").read_bytes())


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_each_case_needs_what_it_says(case: NeedCase) -> None:
    doc = edited(
        {"name": case["name"], "flow": case["flow"], "edits": case["edits"], "problems": []}
    )
    validator = cast("Validator", Draft202012Validator(json_schema(1)))
    assert list(validator.iter_errors(doc)) == []
    flow = Flow.model_validate(doc)
    assert [str(n) for n in model_needs(flow)] == case["needs"]
    assert uses_system_model(flow) is case["system_model"]
    assert provider_extras(flow) == case["extras"]
