# SPDX-License-Identifier: Apache-2.0
"""Reading a `.waldiez` file into a `Flow`, or saying everything wrong with it.

In order: the file is JSON; it is the new format (a top-level ``schema``) and
not a 0.7 file; it has the shape the JSON Schema for its version says; its
parts refer to each other correctly (`checks`); and, when it is to run on
the flow runner, nothing in it is refused there (`data_path`). Every problem
of the first failing stage is reported together, so a person fixes them in
one go rather than one per attempt.
"""

import json
import os
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Literal, cast

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from jsonschema.protocols import Validator
from packaging.version import InvalidVersion, Version
from pydantic import JsonValue
from pydantic import ValidationError as ModelError

from waldiez._version import __version__

from .checks import check
from .data_path import DataPathPolicy, Installed, installed, refusals
from .errors import FlowError, LegacyFlowError, Problem, UnsupportedSchemaError, pointer
from .model import Flow, JsonObject
from .values import strict_json

#: What pydantic calls its own limit on how deep a value may be; before 2.13, the second.
PYDANTIC_TOO_DEEP = frozenset({"recursion_depth_exceeded", "recursion_loop"})
#: The schema versions this waldiez reads.
SUPPORTED_SCHEMAS: tuple[int, ...] = (1,)

#: Where a flow is going: an export (code, chosen by a person) or the flow
#: runner (data, possibly written by a model). See `data_path`.
DeployPath = Literal["export", "data"]

#: What `load` reads: parsed JSON, a path, or JSON text.
Source = Mapping[str, JsonValue] | str | os.PathLike[str]


@dataclass(frozen=True)
class Loaded:
    """A flow that passed, with what the loader had to say about it."""

    flow: Flow
    warnings: list[Problem] = field(default_factory=list[Problem])


@cache
def json_schema(version: int = 1) -> JsonObject:
    """The JSON Schema of a flow format version, as shipped with this package."""
    path = resources.files("waldiez.flow").joinpath(f"schema/flow-{version}.json")
    return cast("JsonObject", json.loads(path.read_text("utf-8")))


@cache
def _validator(version: int) -> Validator:
    return Draft202012Validator(json_schema(version))


def load(
    source: Source,
    *,
    path: DeployPath = "export",
    policy: DataPathPolicy | None = None,
    is_installed: Installed = installed,
) -> Loaded:
    """Read a flow, check it whole, and return it with its warnings.

    ``source`` is the flow's JSON already parsed (a mapping), a file path
    (`os.PathLike`, or a `str` that does not start with ``{`` or ``[``), or the
    JSON text. ``path="data"`` adds the flow runner's refusals, judged by
    ``policy``. Raises `FlowError` (or one of its kinds) listing every problem
    found.
    """
    try:
        flow = _shape(_read(source))
        problems = check(flow)
        if path == "data":
            problems += refusals(flow, policy, is_installed)
    except RecursionError:
        raise FlowError.too_deep() from None
    if any(p.severity == "error" for p in problems):
        raise FlowError(problems)
    return Loaded(flow, [p for p in problems if p.severity == "warning"])


def _read(source: Source) -> JsonValue:
    if isinstance(source, Mapping):
        try:  # what a file cannot hold: an infinity, nesting without end
            _ = json.dumps(dict(source), allow_nan=False, default=str)
        except (ValueError, RecursionError) as problem:
            raise FlowError.not_json(str(problem)) from problem
        return dict(source)
    if isinstance(source, str) and source.lstrip()[:1] in {"{", "["}:
        text = source
    else:
        try:
            text = Path(source).read_text("utf-8-sig")  # Windows editors mark a file's start
        except UnicodeDecodeError:
            raise FlowError.not_text() from None
    try:
        return strict_json(text)
    except ValueError as problem:
        raise FlowError.not_json(str(problem)) from problem


def _shape(data: JsonValue) -> Flow:
    if not isinstance(data, dict):
        raise FlowError.not_an_object()
    if "schema" not in data:
        if data.get("type") != "flow" and "data" not in data:  # what every 0.7 file has
            raise FlowError.no_schema()
        version = data.get("version")
        raise LegacyFlowError(version if isinstance(version, str) else None)
    version = data["schema"]
    if isinstance(version, bool) or version not in SUPPORTED_SCHEMAS:
        raise UnsupportedSchemaError(version, SUPPORTED_SCHEMAS)
    problems = [
        Problem(pointer(e.absolute_path), e.message)
        for top in _validator(SUPPORTED_SCHEMAS[0]).iter_errors(data)
        for e in _explain(top)
    ]
    if problems != []:
        raise FlowError(_unique(problems), _summary(data.get("version")))
    try:
        return Flow.model_validate(data)
    except ModelError as problem:
        if any(e["type"] in PYDANTIC_TOO_DEEP for e in problem.errors()):
            raise FlowError.too_deep() from None  # pydantic's own limit, met first on Windows
        # What the schema cannot say: that a package's requirement reads as one, say.
        raise FlowError(
            [Problem(pointer(err["loc"]), err["msg"]) for err in problem.errors()]
        ) from problem


def _summary(written_by: JsonValue) -> str:
    """What a file of the wrong shape is, which one from a newer waldiez may be for its keys."""
    try:
        newer = isinstance(written_by, str) and Version(written_by) > Version(__version__)
    except InvalidVersion:
        newer = False
    if not newer:
        return "invalid flow"
    return (
        f"invalid flow for waldiez {__version__}: waldiez {written_by} wrote it, which may know"
        " more than this one (pip install --upgrade waldiez)"
    )


def _explain(error: ValidationError) -> Iterator[ValidationError]:
    """The errors that say what is wrong, rather than "not valid under any of".

    The format's tagged objects (tools, participants, conditions, targets) are
    a ``oneOf`` over their ``kind``, and a schedule over its ``type``. When one
    branch's tag matches, that branch's own errors are the useful ones;
    otherwise the error stands. A tagged object that is not an object at all is
    said by the type error beside it alone. An untagged ``oneOf`` (a string or a
    list of them) is explained the same way, by the one branch of the value's type.
    """
    if error.validator == "oneOf" and not isinstance(error.instance, dict) and _tagged(error):
        return  # its "not of type 'object'" beside it says it
    if error.validator != "oneOf" or error.context == []:
        yield error
        return
    branches: dict[str | int, list[ValidationError]] = {}
    for sub in error.context:
        branches.setdefault(sub.schema_path[0], []).append(sub)
    matching = [errors for errors in branches.values() if not any(map(_ruled_out, errors))]
    if len(matching) == 1:
        for sub in matching[0]:
            yield from _explain(sub)
    else:
        yield error


def _tagged(error: ValidationError) -> bool:
    schema = error.schema
    return isinstance(schema, dict) and schema.get("type") == "object"


def _ruled_out(error: ValidationError) -> bool:
    """A branch's error saying the value is not that branch's: its tag, or its type."""
    where = list(error.relative_path)
    wrong_tag = error.validator in {"const", "enum"} and where in (["kind"], ["type"])
    return wrong_tag or (error.validator == "type" and where == [])


def _unique(problems: list[Problem]) -> list[Problem]:
    return list(dict.fromkeys(problems))


__all__ = ["SUPPORTED_SCHEMAS", "DeployPath", "Loaded", "Source", "json_schema", "load"]
