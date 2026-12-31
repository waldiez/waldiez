# SPDX-License-Identifier: Apache-2.0
"""The modules an exported folder imports, which a tool's own file must not be named as.

waldiez imports a flow's files as a package of its own, so a ``calendar.py`` beside the
flow hides nothing there. An exported folder is the first place Python looks, and all it
imports would find that file in place of Python's ``calendar``.
"""

import importlib.metadata
import sys

from packaging.requirements import Requirement
from packaging.utils import NormalizedName, canonicalize_name


def hides(module: str, required: set[str]) -> bool:
    """Whether a file named ``module`` hides one of Python's, or of the ``required`` packages'.

    Theirs too: told from what is installed here.
    """
    if module in sys.stdlib_module_names:
        return True
    providing = importlib.metadata.packages_distributions().get(module, [])
    if providing == []:
        return False
    return not _all_of(required).isdisjoint(canonicalize_name(name) for name in providing)


def _all_of(required: set[str]) -> set[NormalizedName]:
    """``required``, and all that those installed require."""
    found: set[NormalizedName] = set()
    left = [canonicalize_name(name) for name in required]
    while left != []:
        package = left.pop()
        if package in found:
            continue
        found.add(package)
        try:
            needs = importlib.metadata.requires(package)
        except importlib.metadata.PackageNotFoundError:
            continue
        left += [canonicalize_name(Requirement(n).name) for n in ([] if needs is None else needs)]
    return found


__all__ = ["hides"]
