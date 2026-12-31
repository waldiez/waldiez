# SPDX-License-Identifier: Apache-2.0
"""Tools as every engine sees them: what a model is offered, and calling it.

The engine defines this port and `waldiez.tools` implements it (a Python
function, an MCP server's tools), so the engine never depends on how a tool
is found or connected. The names `ENGINE_TOOL_NAMES` are the engine's own
(handing off, finishing), which no tool offered beside them may take.
"""

import asyncio
from collections.abc import Mapping
from typing import Protocol

from pydantic import JsonValue, ValidationError

#: The engine-made tool that hands the turn to another participant.
HANDOFF_TOOL = "handoff"
#: The engine-made tool that ends the conversation.
FINISH_TOOL = "finish"
#: The names the engine gives its own tools.
ENGINE_TOOL_NAMES = frozenset({HANDOFF_TOOL, FINISH_TOOL})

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
    def raised(cls, problem: BaseException) -> "ToolError":
        """The error for a tool that raised ``problem``."""
        return cls(f"{type(problem).__name__}: {problem}")

    @classmethod
    def cancelled(cls) -> "ToolError":
        """The error for a tool that was cancelled from within, the run going on."""
        return cls("it was cancelled before it returned")

    @classmethod
    def not_json(cls, value: object) -> "ToolError":
        """The error for a return value that is not JSON."""
        kind = type(value).__name__
        return cls(f"it returned a {kind} that is not JSON (as bytes, NaN and Infinity are not)")


def being_cancelled() -> bool:
    """Whether the task running now was itself cancelled, not only something it waited for."""
    task = asyncio.current_task()
    return task is not None and task.cancelling() > 0


class Toolset(Protocol):
    """One of a flow's tools as the engine uses it: one function, or an MCP server's."""

    @property
    def specs(self) -> list[ToolSpec]:
        """What the model is offered: one entry per callable name."""
        ...

    async def call(self, name: str, arguments: Mapping[str, object]) -> JsonValue:
        """Call ``name`` (one of `specs`) with ``arguments``; `ToolError` if it fails."""
        ...


__all__ = [
    "ENGINE_TOOL_NAMES",
    "FINISH_TOOL",
    "HANDOFF_TOOL",
    "ToolError",
    "ToolSpec",
    "Toolset",
    "being_cancelled",
]
