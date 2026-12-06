# SPDX-License-Identifier: Apache-2.0
"""The check cases the editor's port of the checks runs too, so the two cannot drift.

``tests/checks/cases.json``: each case is an example flow, edits made to it, and
every problem `check` finds, in order, as ``"<severity> <pointer>: <message>"``.
A line ending in ``…`` is matched up to there: what follows is the JSON Schema
library's own words, which the two languages' libraries put differently.
"""

import copy
import runpy
import sys
from pathlib import Path
from typing import TYPE_CHECKING, NotRequired, cast

import pytest
from jsonschema import Draft202012Validator
from pydantic import JsonValue, TypeAdapter
from typing_extensions import TypedDict

from scripts import metaschema
from tests.conftest import append, drop, put
from waldiez.flow import check, json_schema
from waldiez.flow.model import Flow
from waldiez.flow.values import strict_json

if TYPE_CHECKING:
    from jsonschema.protocols import Validator

HERE = Path(__file__).parent


class Edit(TypedDict):
    """One change to a case's flow, at a dotted path: put a value, append one, or drop a key."""

    put: NotRequired[str]
    append: NotRequired[str]
    drop: NotRequired[str]
    value: NotRequired[JsonValue]


class Case(TypedDict):
    """A check case: an example flow, the edits made to it, and every problem found."""

    name: str
    flow: str
    edits: list[Edit]
    problems: list[str]


CASES = TypeAdapter(list[Case]).validate_json((HERE / "checks" / "cases.json").read_bytes())


def edited(case: Case) -> JsonValue:
    """The case's flow with its edits made."""
    doc = strict_json((HERE / "flows" / case["flow"]).read_text("utf-8"))
    for edit in case["edits"]:
        value = copy.deepcopy(edit.get("value"))
        if "put" in edit:
            put(doc, edit["put"], value)
        elif "append" in edit:
            append(doc, edit["append"], value)
        else:
            drop(doc, edit.get("drop", ""))
    return doc


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_each_case_finds_its_problems(case: Case) -> None:
    doc = edited(case)
    validator = cast("Validator", Draft202012Validator(json_schema(1)))
    assert list(validator.iter_errors(doc)) == []
    found = [f"{p.severity} {p}" for p in check(Flow.model_validate(doc))]
    assert len(found) == len(case["problems"]), found
    for line, want in zip(found, case["problems"], strict=True):
        if want.endswith("…"):
            assert line.startswith(want[:-1]), line
        else:
            assert line == want


def test_every_edit_kind_is_a_case() -> None:
    kinds = {key for c in CASES for e in c["edits"] for key in e if key != "value"}
    assert kinds == {"put", "append", "drop"}


def test_the_editors_metaschema_is_the_locked_one() -> None:
    written = metaschema.OUT.read_text("utf-8")
    assert written == metaschema.build(), "run: python -m scripts.metaschema"


def test_writing_the_metaschema(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out = tmp_path / "meta.json"
    monkeypatch.setattr(metaschema, "OUT", out)
    assert metaschema.main([]) == 0
    assert out.read_text("utf-8") == metaschema.build()


def test_the_metaschema_is_written_as_a_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "meta.json"
    monkeypatch.setattr(sys, "argv", ["scripts.metaschema", str(out)])
    # Run afresh, as `python -m` would: not the copy this test file imported.
    monkeypatch.delitem(sys.modules, "scripts.metaschema")
    with pytest.raises(SystemExit) as ended:
        _ = runpy.run_module("scripts.metaschema", run_name="__main__")
    assert ended.value.code == 0
    assert out.read_text("utf-8") == metaschema.build()
