# SPDX-License-Identifier: Apache-2.0
"""The flow's own modules, imported as one package.

For those that import one another relatively (``from .helpers import up``), which
a plain import of a file in the script's folder does not allow.
"""

import importlib
import importlib.machinery
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

#: The package they are imported as.
PACKAGE = "beside_the_flow"
#: The folder they are in: the one this package is in.
FOLDER = Path(__file__).resolve().parent.parent


def beside(name: str) -> ModuleType:
    """The flow's module ``name``."""
    if PACKAGE not in sys.modules:
        spec = importlib.machinery.ModuleSpec(PACKAGE, None, is_package=True)
        spec.submodule_search_locations = [str(FOLDER)]
        sys.modules[PACKAGE] = importlib.util.module_from_spec(spec)
    return importlib.import_module(f"{PACKAGE}.{name}")


__all__ = ["beside"]
