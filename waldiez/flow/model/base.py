# SPDX-License-Identifier: Apache-2.0
"""The format's shared types: ids, names, JSON, and the two kinds of object."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from packaging.requirements import InvalidRequirement, Requirement
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    model_validator,
)

ProviderName = Literal["system", "anthropic", "openai", "gemini", "nim", "ollama"]
Outcome = Literal["success", "failure"]
#: A JSON object: what the format holds wherever its content is free.
JsonObject = dict[str, JsonValue]
JsonSchema = JsonObject

# The patterns below are the JSON Schema's own (`$defs` of flow-1.json).
#: The id of a model, tool, participant, conversation or transition.
Id = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")]
#: A top-level context key: no dots, so a dotted path reads into its value.
ContextKey = Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")]
#: A key, then fields of its value: ``ticket.category``.
ContextPath = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}(\.[A-Za-z0-9_-]+)*$")
]
#: The wactorz agent's name.
AgentName = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")]
ModuleRef = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_.]*:[A-Za-z_][A-Za-z0-9_]*$")
]
AvatarPart = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z_]{0,15}$")]
#: An environment variable's name: written as it is into an export's ``.env.example``.
VariableName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")]
#: A name, address or topic that means nothing when empty.
NonEmpty = Annotated[str, StringConstraints(min_length=1)]


def _whole_number(value: object) -> object:
    """A float that is a whole number as an int: JSON Schema's integer reads ``3.0`` as 3."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


class NotAnObjectSchemaError(ValueError):
    """A ``response_schema`` that does not describe an object."""

    def __init__(self) -> None:
        """The error saying what a structured reply's schema must be."""
        super().__init__('a response_schema describes an object: its "type" is "object"')


def _object_schema(schema: JsonSchema) -> JsonSchema:
    if schema.get("type") != "object":
        raise NotAnObjectSchemaError
    return schema


class NotARequirementError(ValueError):
    """A package a flow requires that is not a requirement: a pip option, or a line of its own."""

    def __init__(self, spec: str) -> None:
        """The error naming ``spec``, with what a requirement looks like."""
        super().__init__(f"{spec!r} is not a package requirement (PEP 508), such as 'requests>=2'")


def _requirement(spec: str) -> str:
    """``spec`` as one line of a requirements file writes it."""
    try:
        return str(Requirement(spec))
    except InvalidRequirement:
        raise NotARequirementError(spec) from None


#: A package a flow requires, written into the requirements it is installed from: so a
#: requirement alone, never a pip option (an index to install everything from) or a second line.
PackageRequirement = Annotated[str, AfterValidator(_requirement)]

#: The JSON Schema a structured reply matches: always one describing an object,
#: so its fields can be read and routed on.
ResponseSchema = Annotated[JsonSchema, AfterValidator(_object_schema)]

AvatarValue = (
    Annotated[str, StringConstraints(max_length=32, pattern=r"^[#A-Za-z0-9_-]*$")]
    | Annotated[int, BeforeValidator(_whole_number), Field(ge=0, le=9, strict=True)]
)
#: A wactorz avatar (`wactorz.core.avatars`): part name to a short word, a
#: `#colour` or a small number.
Avatar = Annotated[dict[AvatarPart, AvatarValue], Field(max_length=12)]


class UnknownKeyError(ValueError):
    """A key that is neither part of the format nor an `x-` extension."""

    def __init__(self, keys: list[str]) -> None:
        """The error naming the unknown ``keys``."""
        super().__init__(f"unknown keys (only x-<name> extensions may be added): {keys}")


class MissingFieldError(ValueError):
    """A field another field's value makes necessary."""

    def __init__(self, name: str, because: str) -> None:
        """The error for field ``name``, needed ``because`` of another field's value."""
        super().__init__(f"{name!r} is required with {because}")

    @classmethod
    def for_result(cls, source: Literal["participant", "summary"]) -> MissingFieldError:
        """The error for a result ``from`` this source without the field that names it."""
        return cls(source, f"from: {source}")


class Strict(BaseModel):
    """A format object: known keys, plus `x-<name>` extensions and nothing else."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="allow", populate_by_name=True, protected_namespaces=()
    )

    @model_validator(mode="after")
    def _only_extensions(self) -> Strict:
        extra = self.extensions
        unknown = sorted(k for k in extra if not k.startswith("x-"))
        if unknown != []:
            raise UnknownKeyError(unknown)
        return self

    @property
    def extensions(self) -> JsonObject:
        """The object's `x-<name>` keys."""
        # Always a dict with extra="allow"; None only types the other configs.
        extra = self.model_extra if self.model_extra is not None else dict[str, JsonValue]()
        return dict(extra)


class Closed(BaseModel):
    """A format object that takes no extensions (conditions, targets, small parts)."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid", populate_by_name=True, protected_namespaces=()
    )


__all__ = [
    "AgentName",
    "Avatar",
    "AvatarPart",
    "AvatarValue",
    "Closed",
    "ContextKey",
    "ContextPath",
    "Id",
    "JsonObject",
    "JsonSchema",
    "MissingFieldError",
    "ModuleRef",
    "NonEmpty",
    "NotARequirementError",
    "NotAnObjectSchemaError",
    "Outcome",
    "PackageRequirement",
    "ProviderName",
    "ResponseSchema",
    "Strict",
    "UnknownKeyError",
]
