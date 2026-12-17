# SPDX-License-Identifier: Apache-2.0
"""A flow's functions as LangChain's own tools."""

import inspect
from collections.abc import Callable
from typing import cast

from langchain_core.tools import BaseTool, StructuredTool


def tool(
    function: Callable[..., object], *, name: str | None = None, description: str | None = None
) -> BaseTool:
    """``function`` as a tool; its own name, and its docstring, by default."""
    called = cast("str", getattr(function, "__name__", "tool")) if name is None else name
    doc = inspect.getdoc(function) if description is None else description
    later = inspect.iscoroutinefunction(function)
    return StructuredTool.from_function(
        func=None if later else function,
        coroutine=function if later else None,
        name=called,
        description=called if doc is None else doc,
    )


__all__ = ["tool"]
