# SPDX-License-Identifier: Apache-2.0
"""The Python files beside a flow: its module tools', and those they import from there.

A tool's module imports another beside the flow relatively (``from .helpers
import up``), as a module of one package does (`waldiez.tools.load`).
"""

import ast
from collections.abc import Iterator
from pathlib import Path

from waldiez.flow.errors import Problem
from waldiez.flow.model import Flow, ModuleTool


def module_beside(folder: Path, name: str) -> Path | None:
    """The package or the file that is the top-level module ``name`` in ``folder``."""
    package, file = folder / name, folder / f"{name}.py"
    if (package / "__init__.py").is_file():
        return package
    return file if file.is_file() else None


def with_imported(folder: Path, modules: list[Path]) -> list[Path]:
    """``modules`` of ``folder``, then those beside them that they import, and so on."""
    found = list(dict.fromkeys(modules))
    for module in found:  # it grows as more are found
        for name in _imported(folder, module):
            beside = module_beside(folder, name)
            if beside is not None and beside not in found:
                found.append(beside)
    return found


def _imported(folder: Path, module: Path) -> Iterator[str]:
    """The names ``module`` imports from the top of ``folder``."""
    for file in sorted(module.rglob("*.py")) if module.is_dir() else [module]:
        # One dot is the file's own package: the folder, for a file directly in it.
        to_the_top = len(file.relative_to(folder).parts)
        try:
            tree = ast.parse(file.read_bytes())
        except (SyntaxError, ValueError):  # said when it is imported
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == to_the_top:
                if node.module is None:
                    yield from (alias.name for alias in node.names)
                else:
                    yield node.module.partition(".")[0]


def missing_modules(flow: Flow, folder: Path) -> list[Problem]:
    """A warning for each module tool whose file is not in ``folder``."""
    found: list[Problem] = []
    for tid, tool in flow.tools.items():
        if isinstance(tool, ModuleTool):
            top = tool.ref.partition(":")[0].partition(".")[0]
            if module_beside(folder, top) is None:
                why = f"it needs {top}.py beside the flow, and there is none in {folder}"
                found.append(Problem(f"/tools/{tid}/ref", why, "warning"))
    return found


__all__ = ["missing_modules", "module_beside", "with_imported"]
