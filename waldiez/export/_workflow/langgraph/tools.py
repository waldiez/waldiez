# SPDX-License-Identifier: Apache-2.0
"""A flow's functions as LangChain's own tools."""

import inspect
from collections.abc import Callable
from typing import cast

from langchain_core.tools import BaseTool
from typing_extensions import override

from waldiez.export._workflow.parts import arguments, call, described, held_to_its_types, in_json
from waldiez.export._workflow.templates import as_text


class FunctionTool(BaseTool):
    """A function, called with what a model gives and nothing else, its result told as JSON.

    LangChain's own ``StructuredTool`` keeps arguments named ``config``, ``callbacks`` or
    ``run_manager`` for itself, and tells a result that is no text as Python writes it.
    """

    function: Callable[..., object]

    @override
    def _run(self, **given: object) -> str:  # pyrefly: ignore[bad-override]  # by name, always
        if inspect.iscoroutinefunction(self.function):
            problem = f"{self.name} is async: ask its agent with ainvoke"
            raise NotImplementedError(problem)
        return as_text(in_json(held_to_its_types(self.function)(**given)))

    @override
    async def _arun(self, **given: object) -> str:  # pyrefly: ignore[bad-override]  # as above
        return as_text(await call(self.function, given))


def tool(
    function: Callable[..., object], *, name: str | None = None, description: str | None = None
) -> BaseTool:
    """``function`` as a tool; its own name, and the first lines of its docstring, by default."""
    called = cast("str", getattr(function, "__name__", "tool")) if name is None else name
    said = described(function) if description is None else description
    return FunctionTool(
        name=called,
        description=called if said == "" else said,
        args_schema=arguments(function),
        function=function,
    )


__all__ = ["FunctionTool", "tool"]
