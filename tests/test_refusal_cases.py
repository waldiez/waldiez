# SPDX-License-Identifier: Apache-2.0
"""The refusal cases the editor's port of the data path runs too, so the two cannot drift.

``tests/checks/refusals.json``: each case is an example flow, edits made to it,
the policy it is judged by (`DataPathPolicy`'s fields, a list for a set and
null for any, read as the deployment's variables would be; the default where
it sets none), and every refusal, in order, as
``"<pointer>: <message>"``. Packages are not among them: the editor cannot know
what is installed where the flow runner runs.
"""

from pathlib import Path
from typing import TYPE_CHECKING, NotRequired, cast

import pytest
from jsonschema import Draft202012Validator
from pydantic import JsonValue, TypeAdapter
from typing_extensions import TypedDict

from tests.test_check_cases import Edit, edited
from waldiez.flow import json_schema
from waldiez.flow.data_path import refusals
from waldiez.flow.model import Flow
from waldiez.flow.policy import ENV_VARS, DataPathPolicy

if TYPE_CHECKING:
    from jsonschema.protocols import Validator

HERE = Path(__file__).parent


class RefusalCase(TypedDict):
    """A refusal case: an example flow, its edits, the policy, and every refusal."""

    name: str
    flow: str
    edits: list[Edit]
    policy: NotRequired[dict[str, JsonValue]]
    problems: list[str]


CASES = TypeAdapter(list[RefusalCase]).validate_json(
    (HERE / "checks" / "refusals.json").read_bytes()
)


def setting(value: JsonValue) -> str:
    """A policy field's value as its environment variable says it."""
    if isinstance(value, list):
        return ",".join(str(v) for v in value)
    if value is None:
        return "*"
    return str(value)


def policy_of(case: RefusalCase) -> DataPathPolicy:
    """The policy a case is judged by, read as a deployment's settings."""
    fields = case.get("policy", {})
    environ = {ENV_VARS[key]: setting(value) for key, value in fields.items()}
    if fields.get("min_schedule_s", 0) is None:
        environ[ENV_VARS["min_schedule_s"]] = "none"
    return DataPathPolicy.from_env(environ)


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_each_case_is_refused_what_it_says(case: RefusalCase) -> None:
    doc = edited(
        {"name": case["name"], "flow": case["flow"], "edits": case["edits"], "problems": []}
    )
    validator = cast("Validator", Draft202012Validator(json_schema(1)))
    assert list(validator.iter_errors(doc)) == []
    found = refusals(Flow.model_validate(doc), policy_of(case), is_installed=lambda _r: True)
    assert [f"{p.pointer}: {p.message}" for p in found] == case["problems"]
