# SPDX-License-Identifier: Apache-2.0
"""The ``workflow`` package of an exported folder: what waldiez keeps of it, for one framework.

It is kept as the modules every folder has, and a package of each framework's own
(`waldiez.export._workflow`). A folder's has the two side by side, so each module imports
the others as its neighbours.
"""

from pathlib import Path

#: The package, in a folder; and where it is kept.
WORKFLOW = "workflow"
KEPT = Path(__file__).resolve().with_name("_workflow")


def workflow_files(framework: str, without: list[str]) -> dict[str, str]:
    """The text of each file of ``framework``'s ``workflow`` package, but those ``without``."""
    kept = [path for path in sorted(KEPT.glob("*.py")) if path.name != "__init__.py"]
    kept += sorted((KEPT / framework).glob("*.py"))
    package = f"waldiez.export.{KEPT.name}"
    files: dict[str, str] = {}
    for path in kept:
        text = path.read_text("utf-8")
        for module in (f"{package}.{framework}.", f"{package}."):
            text = text.replace(f"from {module}", "from .")
        if path.name not in without:
            files[f"{WORKFLOW}/{path.name}"] = text.replace(f"from {package} ", "from . ")
    return files


__all__ = ["WORKFLOW", "workflow_files"]
