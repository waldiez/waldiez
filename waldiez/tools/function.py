# SPDX-License-Identifier: Apache-2.0
"""A Python function as a tool: what the model is told about it, and calling it.

A registered or a module tool is a plain function, sync or async. Its
signature becomes the JSON Schema of its arguments, its docstring's first
paragraph its description (unless the flow gives one), and the arguments a
model sends are checked against the signature before the function runs. A
sync function runs in a worker thread, so a slow one never stalls the actor.

Whatever goes wrong in a call (arguments that do not fit, the function
raising, a return value that is not JSON) is a `ToolError`, which the engine
sends back to the model as the call's result rather than ending the run.
"""

import asyncio
import inspect
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, ClassVar, Protocol, cast

from pydantic import BaseModel, ConfigDict, JsonValue, ValidationError, create_model
from pydantic_core import PydanticSerializationError, to_jsonable_python

#: A tool as wactorz providers take it: ``name``, ``description``, ``parameters``.
ToolSpec = dict[str, object]


class ToolError(Exception):
    """A tool call that did not produce a result; the message says why, for the model."""

    @classmethod
    def no_such_tool(cls, name: str) -> "ToolError":
        """The error for a call to a name this toolset does not offer."""
        return cls(f"there is no tool {name!r} here")

    @classmethod
    def arguments(cls, problem: ValidationError) -> "ToolError":
        """The error for arguments that do not fit the signature, one problem each."""
        lines: list[str] = []
        for error in problem.errors(include_url=False, include_input=False):
            where = ".".join(str(part) for part in error["loc"])
            lines.append(f"{where if where != '' else 'arguments'}: {error['msg']}")
        return cls("the arguments do not fit: " + "; ".join(lines))

    @classmethod
    def raised(cls, problem: Exception) -> "ToolError":
        """The error for a tool that raised ``problem``."""
        return cls(f"{type(problem).__name__}: {problem}")

    @classmethod
    def not_json(cls, value: object) -> "ToolError":
        """The error for a return value that is not JSON."""
        return cls(f"it returned a {type(value).__name__}, which is not JSON")


class Toolset(Protocol):
    """One of a flow's tools as the engine uses it: one function, or an MCP server's."""

    @property
    def specs(self) -> list[ToolSpec]:
        """What the model is offered: one entry per callable name."""
        ...

    async def call(self, name: str, arguments: Mapping[str, object]) -> JsonValue:
        """Call ``name`` (one of `specs`) with ``arguments``; `ToolError` if it fails."""
        ...


class SignatureError(TypeError):
    """A function whose signature cannot be offered to a model."""

    def __init__(self, function: str, why: str) -> None:
        """The error for ``function``, and why."""
        super().__init__(f"{function} cannot be a tool: {why}")


class _Arguments(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")


#: `create_model`, as this module calls it: field definitions only.
_make_model = cast("Callable[..., type[BaseModel]]", create_model)


@dataclass(frozen=True)
class FunctionTool:
    """A function offered to a model under ``name``."""

    name: str
    description: str
    function: Callable[..., object]
    arguments: type[BaseModel]

    @classmethod
    def of(
        cls, function: Callable[..., object], name: str, description: str | None = None
    ) -> "FunctionTool":
        """``function`` as the tool ``name``; its docstring describes it unless ``description``."""
        label = getattr(function, "__qualname__", repr(function))
        try:
            signature = inspect.signature(function)
        except (TypeError, ValueError) as problem:
            raise SignatureError(label, "its signature cannot be read") from problem
        fields: dict[str, tuple[object, object]] = {}
        for param in signature.parameters.values():
            if param.kind in {param.VAR_POSITIONAL, param.VAR_KEYWORD}:
                raise SignatureError(label, f"*{param.name} takes no named arguments")
            if param.kind == param.POSITIONAL_ONLY:
                raise SignatureError(label, f"{param.name} is positional-only")
            annotation = cast("object", param.annotation)
            default = cast("object", param.default)
            fields[param.name] = (
                Any if annotation is param.empty else annotation,
                ... if default is param.empty else default,
            )
        try:
            arguments = _make_model(f"{name}_arguments", __base__=_Arguments, **fields)
            _ = arguments.model_json_schema()
        except Exception as problem:  # noqa: BLE001  # pydantic raises several kinds here
            raise SignatureError(label, f"its arguments have no JSON Schema ({problem})") from None
        if description is None:
            doc = inspect.getdoc(function)
            first = "" if doc is None else doc.split("\n\n", 1)[0].replace("\n", " ").strip()
            description = name if first == "" else first
        return cls(name, description, function, arguments)

    @property
    def specs(self) -> list[ToolSpec]:
        """The one entry the model is offered."""
        schema = cast("dict[str, object]", self.arguments.model_json_schema())
        _ = schema.pop("title", None)
        for prop in cast("dict[str, dict[str, object]]", schema.get("properties", {})).values():
            _ = prop.pop("title", None)
        return [{"name": self.name, "description": self.description, "parameters": schema}]

    async def call(self, name: str, arguments: Mapping[str, object]) -> JsonValue:
        """The function's return value for ``arguments``, as JSON."""
        if name != self.name:
            raise ToolError.no_such_tool(name)
        try:
            parsed = self.arguments.model_validate(dict(arguments))
        except ValidationError as problem:
            raise ToolError.arguments(problem) from None
        kwargs = {key: cast("object", getattr(parsed, key)) for key in type(parsed).model_fields}
        result: object
        try:
            if inspect.iscoroutinefunction(self.function):
                result = await cast("Callable[..., Awaitable[object]]", self.function)(**kwargs)
            else:
                result = await asyncio.to_thread(self.function, **kwargs)
                if inspect.isawaitable(result):
                    result = await cast("Awaitable[object]", result)
        except Exception as problem:  # a tool's failure is the model's to read
            raise ToolError.raised(problem) from problem
        try:
            return cast("JsonValue", to_jsonable_python(result))
        except PydanticSerializationError:
            raise ToolError.not_json(result) from None


__all__ = ["FunctionTool", "SignatureError", "ToolError", "ToolSpec", "Toolset"]
