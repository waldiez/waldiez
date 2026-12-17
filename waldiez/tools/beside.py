# SPDX-License-Identifier: Apache-2.0
"""The Python files beside a flow: its module tools', and those they import from there.

A tool's module imports another beside the flow relatively (``from .helpers
import up``), as a module of one package does (`waldiez.tools.load`).
"""

import ast
import sys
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


def imports_beside(folder: Path, module: Path) -> bool:
    """Whether ``module`` imports another from the top of ``folder``."""
    return next(_imported(folder, module), None) is not None


def imports_package(module: Path, package: str) -> bool:
    """Whether ``module``, a file or a package, imports the installed ``package``."""
    return any(package in _top_names(node) for _, tree in _trees(module) for node in ast.walk(tree))


def packages_needed(folder: Path, module: Path) -> list[str]:
    """The packages ``module`` of ``folder`` does not run without, as it imports them.

    Not Python's own, those beside it, nor those it can do without: what it imports for
    its types alone, or in a ``try`` that says what to do when they are missing.
    """
    found = {name for _, tree in _trees(module) for name in _needed(tree)}
    return sorted(
        name for name in found - sys.stdlib_module_names if module_beside(folder, name) is None
    )


def _needed(node: ast.AST) -> Iterator[str]:
    """The top-level names imported in ``node`` whatever happens."""
    yield from _top_names(node)
    if isinstance(node, ast.Try) and any(_catches_missing(h) for h in node.handlers):
        return
    inside = ast.iter_child_nodes(node)
    if isinstance(node, ast.If) and "TYPE_CHECKING" in ast.unparse(node.test):
        inside = iter(node.orelse)
    for child in inside:
        yield from _needed(child)


def _catches_missing(handler: ast.ExceptHandler) -> bool:
    """Whether ``handler`` deals with a package that is not there."""
    caught = "Exception" if handler.type is None else ast.unparse(handler.type)
    return any(name in caught for name in ("ImportError", "ModuleNotFoundError", "Exception"))


def _top_names(node: ast.AST) -> list[str]:
    """The top-level names ``node`` imports, when it is an import of installed modules."""
    if isinstance(node, ast.Import):
        return [alias.name.partition(".")[0] for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module is not None:
        return [node.module.partition(".")[0]]
    return []


def _trees(module: Path) -> Iterator[tuple[Path, ast.Module]]:
    """Each file of ``module``, a file or a package, read as Python."""
    for file in sorted(module.rglob("*.py")) if module.is_dir() else [module]:
        try:
            yield file, ast.parse(file.read_bytes())
        except (SyntaxError, ValueError):  # said when it is imported
            continue


def _imported(folder: Path, module: Path) -> Iterator[str]:
    """The names ``module`` imports from the top of ``folder``."""
    for file, tree in _trees(module):
        # One dot is the file's own package: the folder, for a file directly in it.
        to_the_top = len(file.relative_to(folder).parts)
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


__all__ = [
    "imports_beside",
    "imports_package",
    "missing_modules",
    "module_beside",
    "packages_needed",
    "with_imported",
]
